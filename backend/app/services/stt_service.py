"""Multilingual code-switched STT pipeline (Sarvam Saaras -> Groq Whisper -> Gemini Flash)."""

import base64
from collections.abc import Sequence
import json
import re
import time
from typing import Any, Literal, Optional

import httpx
from pydantic import BaseModel, Field

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.core.security import validate_audio_bytes
from app.db.privacy import scrub_pii

logger = get_logger(__name__)

_SARVAM_STT_URL = "https://api.sarvam.ai/speech-to-text"
_GROQ_STT_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
_GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"

MIN_SPEECH_AUDIO_BYTES = 1000

BASE_MEDICAL_VOCAB_PROMPT = (
    "Ramesh, Telma-H, Ecosprin, Glycomet, Metformin, Glargine, Dolo 650, "
    "goli, dawai, subah, dopahar, raat, khana, khane ke baad, khali pet, "
    "BP, sugar, oxygen, SpO2, LPM, chakkar, saans, bukhar, dard, neeli, safed, peeli."
)

# Exact Whisper hallucination strings commonly emitted on pure silence / background hiss.
# Short valid patient utterances like "Haan", "Nahi", "Dolo" must NOT be in this list.
_SILENCE_ARTIFACTS: frozenset[str] = frozenset(
    {
        "thank you",
        "thanks for watching",
        "thank you for watching",
        "please subscribe",
        "subscribe to my channel",
        "you",
        "bye",
        "subtitles by",
        "amara org",
        "mbc",
    }
)

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_URDU_SCRIPT_RE = re.compile(r"[\u0600-\u06FF]")
_ALNUM_OR_INDIC_RE = re.compile(r"[A-Za-z0-9\u0600-\u06FF\u0900-\u097F]")
_HINGLISH_MARKERS: frozenset[str] = frozenset(
    {
        "abhi",
        "aur",
        "baad",
        "baje",
        "bukhar",
        "chakkar",
        "dard",
        "dawa",
        "dawai",
        "dikha",
        "dopahar",
        "goli",
        "haan",
        "hai",
        "hain",
        "kal",
        "kya",
        "kha",
        "khali",
        "khana",
        "khane",
        "khani",
        "ki",
        "ko",
        "le",
        "lena",
        "leni",
        "li",
        "lu",
        "mat",
        "mein",
        "mera",
        "mere",
        "meri",
        "nahi",
        "neeli",
        "paani",
        "peeli",
        "pehle",
        "pet",
        "raat",
        "raha",
        "rahi",
        "saans",
        "safed",
        "seene",
        "subah",
        "tha",
        "thi",
        "wali",
        "yeh",
    }
)


class STTResult(BaseModel):
    """Structured speech-to-text response with latency and provider audit fields."""

    transcript: str
    detected_language: str
    provider: str
    latency_ms: int = Field(ge=0)
    error_code: Optional[str] = None
    error_message: Optional[str] = None


def build_stt_prompt(extra_vocab: Sequence[str] = ()) -> str:
    """Build domain-biased STT prompt without leaking PII."""
    if not extra_vocab:
        return BASE_MEDICAL_VOCAB_PROMPT
    cleaned_extra: list[str] = []
    seen = {term.lower() for term in BASE_MEDICAL_VOCAB_PROMPT.split(", ")}
    for raw in extra_vocab[:15]:
        item = scrub_pii(str(raw)).strip()
        if item and len(item) <= 60 and item.lower() not in seen:
            seen.add(item.lower())
            cleaned_extra.append(item)
    if not cleaned_extra:
        return BASE_MEDICAL_VOCAB_PROMPT
    return f"{BASE_MEDICAL_VOCAB_PROMPT} Extra terms: {', '.join(cleaned_extra)}."


def is_silence_or_artifact(transcript: str) -> bool:
    """Return True if transcript is empty, punctuation-only, or a Whisper silence artifact."""
    stripped = transcript.strip()
    if not stripped or not _ALNUM_OR_INDIC_RE.search(stripped):
        return True
    normalized = re.sub(r"[^\w\s]", "", stripped.lower()).strip()
    return normalized in _SILENCE_ARTIFACTS


def infer_detected_language(transcript: str, provider_lang: str | None = None) -> str:
    """Classify spoken transcript as urdu, hindi, hinglish, english, or unknown."""
    if not transcript.strip():
        return "unknown"
    if _URDU_SCRIPT_RE.search(transcript):
        return "urdu"
    if _DEVANAGARI_RE.search(transcript):
        return "hindi"

    words = {w for w in re.findall(r"[a-z]+", transcript.lower())}
    hinglish_hits = len(words & _HINGLISH_MARKERS)
    if hinglish_hits >= 1:
        return "hinglish"

    lang_norm = (provider_lang or "").strip().lower()
    if lang_norm in {"ur", "urd", "ur-in", "ur-pk", "urdu"}:
        return "urdu"
    if lang_norm in {"hi", "hin", "hi-in", "hindi"}:
        return "hindi"
    if lang_norm in {"en", "eng", "en-in", "en-us", "english"}:
        return "english"
    return "english"


def _postprocess_transcript(
    raw_transcript: str,
    *,
    provider: str,
    provider_lang: str | None,
    started_at: float,
) -> STTResult:
    elapsed_ms = max(0, int((time.perf_counter() - started_at) * 1000))
    if is_silence_or_artifact(raw_transcript):
        return STTResult(
            transcript="",
            detected_language="unknown",
            provider=provider,
            latency_ms=elapsed_ms,
        )
    scrubbed = scrub_pii(raw_transcript).strip()
    detected = infer_detected_language(scrubbed, provider_lang)
    return STTResult(
        transcript=scrubbed,
        detected_language=detected,
        provider=provider,
        latency_ms=elapsed_ms,
    )


async def _transcribe_sarvam(
    client: httpx.AsyncClient,
    audio_bytes: bytes,
    filename: str,
    content_type: str,
    language_hint: str,
    api_key: str,
) -> tuple[str, str | None]:
    lang_map = {
        "english": "en-IN",
        "hindi": "hi-IN",
        "urdu": "ur-IN",
    }
    sarvam_lang = lang_map.get(language_hint, "unknown")
    response = await client.post(
        _SARVAM_STT_URL,
        headers={"api-subscription-key": api_key},
        files={"file": (filename, audio_bytes, content_type)},
        data={
            "model": "saaras:v3",
            "mode": "transcribe",
            "language_code": sarvam_lang,
        },
        timeout=httpx.Timeout(10.0),
    )
    response.raise_for_status()
    payload = response.json()
    return str(payload.get("transcript", "")), payload.get("language_code")


async def _transcribe_groq(
    client: httpx.AsyncClient,
    audio_bytes: bytes,
    filename: str,
    content_type: str,
    language_hint: str,
    prompt: str,
    api_key: str,
) -> tuple[str, str | None]:
    form_data: dict[str, str] = {
        "model": "whisper-large-v3-turbo",
        "prompt": prompt,
        "temperature": "0",
        "response_format": "verbose_json",
    }
    # Omit rigid language parameter for auto/hinglish so mixed Urdu/Hindi/English is preserved.
    if language_hint == "english":
        form_data["language"] = "en"
    elif language_hint == "hindi":
        form_data["language"] = "hi"
    elif language_hint == "urdu":
        form_data["language"] = "ur"

    response = await client.post(
        _GROQ_STT_URL,
        headers={"Authorization": f"Bearer {api_key}"},
        files={"file": (filename, audio_bytes, content_type)},
        data=form_data,
        timeout=httpx.Timeout(12.0),
    )
    response.raise_for_status()
    payload = response.json()
    return str(payload.get("text", "")), payload.get("language")


async def _transcribe_gemini(
    client: httpx.AsyncClient,
    audio_bytes: bytes,
    content_type: str,
    prompt: str,
    api_key: str,
    model_name: str,
    timeout_s: float,
) -> tuple[str, str | None]:
    url = f"{_GEMINI_API_BASE}/{model_name}:generateContent"
    instruction = (
        "Transcribe verbatim in Romanized Hinglish/Urdu or English as spoken; "
        "preserve Indian drug names and numbers exactly; do not invent missing words. "
        f"Domain hints: {prompt} "
        'Return ONLY JSON: {"transcript": "...", "detected_language": "hinglish|urdu|hindi|english"}.'
    )
    body = {
        "contents": [
            {
                "parts": [
                    {"text": instruction},
                    {
                        "inline_data": {
                            "mime_type": content_type,
                            "data": base64.b64encode(audio_bytes).decode("ascii"),
                        }
                    },
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.0,
            "responseMimeType": "application/json",
        },
    }
    response = await client.post(
        url,
        headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
        json=body,
        timeout=httpx.Timeout(timeout_s),
    )
    response.raise_for_status()
    payload = response.json()
    candidates = payload.get("candidates") or []
    parts = (candidates[0].get("content") or {}).get("parts") or [] if candidates else []
    raw_text = "".join(str(p.get("text", "")) for p in parts).strip()
    if not raw_text:
        return "", None
    cleaned_json = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text, flags=re.IGNORECASE).strip()
    try:
        parsed = json.loads(cleaned_json)
        if isinstance(parsed, dict):
            return str(parsed.get("transcript", "")), parsed.get("detected_language")
    except json.JSONDecodeError:
        pass
    return raw_text, None


def _build_provider_order(settings: Settings, language_hint: str) -> list[Literal["sarvam", "groq", "gemini"]]:
    order: list[Literal["sarvam", "groq", "gemini"]] = []
    if settings.SARVAM_API_KEY and language_hint != "english":
        order.append("sarvam")
    if settings.GROQ_API_KEY:
        order.append("groq")
    if settings.GEMINI_API_KEY:
        order.append("gemini")
    if settings.SARVAM_API_KEY and "sarvam" not in order:
        order.append("sarvam")
    return order


async def transcribe_audio(
    audio_bytes: bytes,
    filename: str = "recording.webm",
    language_hint: str = "auto",
    *,
    content_type: str | None = None,
    extra_vocab: Sequence[str] = (),
    settings: Settings | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> STTResult:
    """Transcribe English/Urdu/Hindi/Hinglish audio with validation and automatic fallbacks."""
    started_at = time.perf_counter()
    active_settings = settings or get_settings()

    canonical_mime = validate_audio_bytes(
        audio_bytes,
        filename=filename,
        content_type=content_type,
        max_mb=active_settings.MAX_UPLOAD_MB,
    )
    if len(audio_bytes) < MIN_SPEECH_AUDIO_BYTES:
        return STTResult(
            transcript="",
            detected_language="unknown",
            provider="silence_guard",
            latency_ms=max(0, int((time.perf_counter() - started_at) * 1000)),
        )

    normalized_hint = (language_hint or "auto").strip().lower()
    prompt = build_stt_prompt(extra_vocab)
    providers = _build_provider_order(active_settings, normalized_hint)

    if not providers:
        return STTResult(
            transcript="",
            detected_language="unknown",
            provider="unavailable",
            latency_ms=max(0, int((time.perf_counter() - started_at) * 1000)),
            error_code="STT_UNAVAILABLE",
            error_message="No speech-to-text provider configured. Please speak again or type/select a sample.",
        )

    async def _attempt_all(client: httpx.AsyncClient) -> STTResult:
        for provider in providers:
            try:
                if provider == "sarvam" and active_settings.SARVAM_API_KEY:
                    text, lang = await _transcribe_sarvam(
                        client,
                        audio_bytes,
                        filename,
                        canonical_mime,
                        normalized_hint,
                        active_settings.SARVAM_API_KEY,
                    )
                    return _postprocess_transcript(
                        text,
                        provider="sarvam_saaras",
                        provider_lang=lang,
                        started_at=started_at,
                    )

                if provider == "groq" and active_settings.GROQ_API_KEY:
                    text, lang = await _transcribe_groq(
                        client,
                        audio_bytes,
                        filename,
                        canonical_mime,
                        normalized_hint,
                        prompt,
                        active_settings.GROQ_API_KEY,
                    )
                    return _postprocess_transcript(
                        text,
                        provider="groq_whisper",
                        provider_lang=lang,
                        started_at=started_at,
                    )

                if provider == "gemini" and active_settings.GEMINI_API_KEY:
                    text, lang = await _transcribe_gemini(
                        client,
                        audio_bytes,
                        canonical_mime,
                        prompt,
                        active_settings.GEMINI_API_KEY,
                        active_settings.GEMINI_MODEL,
                        active_settings.AI_TIMEOUT_SECONDS,
                    )
                    return _postprocess_transcript(
                        text,
                        provider="gemini_flash",
                        provider_lang=lang,
                        started_at=started_at,
                    )
            except (httpx.HTTPError, TimeoutError, ValueError, KeyError, IndexError) as exc:
                logger.warning("STT provider %s failed (%s); trying fallback", provider, type(exc).__name__)
                continue

        return STTResult(
            transcript="",
            detected_language="unknown",
            provider="unavailable",
            latency_ms=max(0, int((time.perf_counter() - started_at) * 1000)),
            error_code="STT_UNAVAILABLE",
            error_message="Voice transcription timed out or was rate-limited. Please speak again.",
        )

    if http_client is not None:
        return await _attempt_all(http_client)

    async with httpx.AsyncClient() as managed_client:
        return await _attempt_all(managed_client)
