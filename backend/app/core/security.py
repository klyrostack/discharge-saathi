"""Upload magic-byte validation, sliding-window rate limiting, and prompt delimiters."""

from collections import defaultdict, deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass
import re
import threading
import time

from fastapi import Depends, HTTPException, Request, UploadFile, status

from app.core.config import Settings, get_settings
from app.db.privacy import scrub_pii

_MIME_ALIASES: dict[str, str] = {
    "image/jpg": "image/jpeg",
    "audio/x-wav": "audio/wav",
    "audio/wave": "audio/wav",
    "audio/mp3": "audio/mpeg",
    "audio/m4a": "audio/mp4",
    "audio/x-m4a": "audio/mp4",
    "video/mp4": "audio/mp4",
    "video/webm": "audio/webm",
}

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


@dataclass(frozen=True)
class ValidatedUpload:
    """Result of streaming size and magic-byte upload validation."""

    filename: str
    content_type: str
    data: bytes
    size_bytes: int


def normalize_mime_type(raw_content_type: str | None) -> str:
    """Strip codec parameters (e.g., ';codecs=opus') and normalize common aliases."""
    if not raw_content_type:
        return ""
    base = raw_content_type.split(";", 1)[0].strip().lower()
    return _MIME_ALIASES.get(base, base)


def _matches_magic_bytes(data: bytes, canonical_mime: str) -> bool:
    if canonical_mime == "application/pdf":
        return data.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"%PDF")
    if canonical_mime == "image/jpeg":
        return data.startswith(b"\xff\xd8\xff")
    if canonical_mime == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if canonical_mime == "image/webp":
        return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    if canonical_mime == "audio/webm":
        return data.startswith(b"\x1a\x45\xdf\xa3")
    if canonical_mime == "audio/wav":
        return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WAVE"
    if canonical_mime == "audio/ogg":
        return data.startswith(b"OggS")
    if canonical_mime == "audio/mpeg":
        if data.startswith(b"ID3"):
            return True
        return (
            len(data) >= 2
            and data[0] == 0xFF
            and (data[1] & 0xE0) == 0xE0
            and (data[1] & 0x06) != 0x00
            and (len(data) < 3 or (data[2] & 0xF0) != 0xF0)
        )
    if canonical_mime == "audio/mp4":
        return len(data) >= 12 and data[4:8] == b"ftyp"
    return False


_EXTENSION_TO_MIME: dict[str, str] = {
    ".webm": "audio/webm",
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".mp4": "audio/mp4",
    ".m4a": "audio/mp4",
    ".ogg": "audio/ogg",
    ".opus": "audio/ogg",
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}

ALLOWED_AUDIO_MIME_TYPES: frozenset[str] = frozenset(
    {
        "audio/webm",
        "audio/wav",
        "audio/mpeg",
        "audio/mp4",
        "audio/ogg",
    }
)


def infer_mime_from_filename(filename: str | None) -> str:
    """Infer canonical MIME type from file extension when content-type is omitted."""
    if not filename:
        return ""
    lowered = filename.strip().lower()
    for ext, mime in _EXTENSION_TO_MIME.items():
        if lowered.endswith(ext):
            return mime
    return ""


def validate_audio_bytes(
    data: bytes,
    *,
    filename: str = "audio.webm",
    content_type: str | None = None,
    max_mb: int = 10,
) -> str:
    """Validate audio payload size, declared/inferred MIME type, and magic bytes."""
    max_bytes = max_mb * 1024 * 1024
    if len(data) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"Audio exceeds maximum allowed size of {max_mb} MB",
        )
    if not data:
        return normalize_mime_type(content_type) or infer_mime_from_filename(filename) or "audio/webm"

    canonical_mime = normalize_mime_type(content_type) or infer_mime_from_filename(filename)
    if canonical_mime not in ALLOWED_AUDIO_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported audio type: {content_type or filename}",
        )
    if not _matches_magic_bytes(data, canonical_mime):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Audio signature does not match declared audio format",
        )
    return canonical_mime


async def validate_upload(
    file: UploadFile,
    allowed_types: Iterable[str],
    max_mb: int = 10,
) -> ValidatedUpload:
    """Read upload stream safely up to max_mb and verify both MIME type and magic bytes."""
    canonical_allowed = {normalize_mime_type(mime) for mime in allowed_types}
    canonical_mime = normalize_mime_type(file.content_type)
    if canonical_mime not in canonical_allowed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type: {file.content_type or 'unknown'}",
        )

    max_bytes = max_mb * 1024 * 1024
    chunks: list[bytes] = []
    total_size = 0

    while True:
        chunk = await file.read(64 * 1024)
        if not chunk:
            break
        total_size += len(chunk)
        if total_size > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"File exceeds maximum allowed size of {max_mb} MB",
            )
        chunks.append(chunk)

    data = b"".join(chunks)
    if not data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty",
        )

    if not _matches_magic_bytes(data, canonical_mime):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File signature does not match declared content type",
        )

    safe_name = (file.filename or "upload").strip()[:120] or "upload"
    return ValidatedUpload(
        filename=safe_name,
        content_type=canonical_mime,
        data=data,
        size_bytes=total_size,
    )


class SlidingWindowRateLimiter:
    """Lightweight thread-safe IP sliding-window rate limiter."""

    def __init__(self, *, window_seconds: float = 60.0, max_buckets: int = 2048) -> None:
        self.window_seconds = window_seconds
        self.max_buckets = max_buckets
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def reset(self) -> None:
        """Clear all tracked client hit timestamps (primarily for isolated tests)."""
        with self._lock:
            self._hits.clear()

    def check(self, key: str, max_requests: int, *, now: float | None = None) -> tuple[bool, int]:
        """Record request if allowed; return (allowed, retry_after_seconds)."""
        current = time.monotonic() if now is None else now
        cutoff = current - self.window_seconds

        with self._lock:
            if len(self._hits) >= self.max_buckets and key not in self._hits:
                stale_keys = [
                    k for k, dq in self._hits.items() if not dq or dq[-1] <= cutoff
                ]
                for stale in stale_keys:
                    del self._hits[stale]
                if len(self._hits) >= self.max_buckets:
                    oldest_key = next(iter(self._hits))
                    del self._hits[oldest_key]

            timestamps = self._hits[key]
            while timestamps and timestamps[0] <= cutoff:
                timestamps.popleft()

            if len(timestamps) >= max_requests:
                retry_after = max(1, int(self.window_seconds - (current - timestamps[0])) + 1)
                return False, retry_after

            timestamps.append(current)
            return True, 0


rate_limiter = SlidingWindowRateLimiter()


def extract_client_ip(request: Request, *, trust_proxy_headers: bool = False) -> str:
    """Extract client IP safely, trusting X-Forwarded-For only when configured."""
    if trust_proxy_headers:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            first_ip = forwarded.split(",", 1)[0].strip()
            if first_ip:
                return first_ip
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def make_rate_limit_dependency(
    *,
    limiter: SlidingWindowRateLimiter | None = None,
    limit_override: int | None = None,
) -> Callable[[Request, Settings], None]:
    """Build a configurable rate-limit dependency for routes or tests."""
    active_limiter = limiter or rate_limiter

    def _dependency(
        request: Request,
        settings: Settings = Depends(get_settings),
    ) -> None:
        max_req = limit_override if limit_override is not None else settings.RATE_LIMIT_PER_MINUTE
        client_ip = extract_client_ip(
            request,
            trust_proxy_headers=settings.TRUST_PROXY_HEADERS,
        )
        allowed, retry_after = active_limiter.check(client_ip, max_req)
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded. Please wait before retrying.",
                headers={"Retry-After": str(retry_after)},
            )

    return _dependency


enforce_rate_limit = make_rate_limit_dependency()


def wrap_untrusted_text(text: str, *, tag: str = "untrusted_input", max_chars: int = 8000) -> str:
    """Scrub PII, strip control chars, escape tag delimiters, and fence untrusted text."""
    safe_tag = re.sub(r"[^a-zA-Z0-9_]", "_", tag).strip("_") or "untrusted_input"
    cleaned = _CONTROL_CHARS_RE.sub("", text or "")
    cleaned = scrub_pii(cleaned).strip()[:max_chars]
    # Escape angle brackets so injected OCR/ASR text cannot break out of XML fence.
    escaped = cleaned.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return f"<{safe_tag}>\n{escaped}\n</{safe_tag}>"
