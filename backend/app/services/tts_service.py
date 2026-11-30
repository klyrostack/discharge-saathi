"""Multi-tier Indian TTS service (Sarvam Bulbul -> edge-tts -> browser SpeechSynthesis fallback)."""

import asyncio
import base64
import time
from typing import Optional

import httpx
from pydantic import BaseModel, Field

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.services.response_composer import clean_text_for_tts

try:
    import edge_tts  # type: ignore[import-untyped]
except ImportError:  # pragma: no cover - optional when offline
    edge_tts = None

logger = get_logger(__name__)

_SARVAM_TTS_URL = "https://api.sarvam.ai/text-to-speech"

_EDGE_VOICE_MAP: dict[str, str] = {
    "hindi": "hi-IN-SwaraNeural",
    "hinglish": "hi-IN-SwaraNeural",
    "urdu": "ur-PK-UzmaNeural",
    "english": "en-IN-NeerjaNeural",
}


class TTSResult(BaseModel):
    """Audio synthesis output; audio_base64=None cleanly triggers browser SpeechSynthesis."""

    audio_base64: Optional[str] = None
    mime_type: Optional[str] = None
    provider: str
    latency_ms: int = Field(ge=0)


async def _synthesize_sarvam(
    client: httpx.AsyncClient,
    text: str,
    language: str,
    api_key: str,
) -> str:
    target_lang = "en-IN" if language == "english" else "hi-IN"
    response = await client.post(
        _SARVAM_TTS_URL,
        headers={
            "api-subscription-key": api_key,
            "Content-Type": "application/json",
        },
        json={
            "inputs": [text[:500]],
            "target_language_code": target_lang,
            "speaker": "anushka",
            "pace": 0.92,
            "model": "bulbul:v2",
        },
        timeout=httpx.Timeout(10.0),
    )
    response.raise_for_status()
    payload = response.json()
    audios = payload.get("audios") or []
    if not audios or not isinstance(audios[0], str):
        raise ValueError("Missing audio payload from Sarvam Bulbul")
    return audios[0]


async def _synthesize_edge_tts(text: str, language: str) -> bytes:
    if edge_tts is None:
        raise RuntimeError("edge-tts package is not installed")
    voice = _EDGE_VOICE_MAP.get(language, "hi-IN-SwaraNeural")
    communicate = edge_tts.Communicate(text, voice, rate="-8%")
    chunks: list[bytes] = []
    async for chunk in communicate.stream():
        if chunk.get("type") == "audio" and isinstance(chunk.get("data"), (bytes, bytearray)):
            chunks.append(bytes(chunk["data"]))
    if not chunks:
        raise ValueError("edge-tts produced zero audio bytes")
    return b"".join(chunks)


async def synthesize_speech(
    text: str,
    language: str = "hinglish",
    *,
    settings: Settings | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> TTSResult:
    """Synthesize speech with automatic fallback; never fails the HTTP request."""
    started_at = time.perf_counter()
    clean_text = clean_text_for_tts(text)
    if not clean_text:
        return TTSResult(
            audio_base64=None,
            mime_type=None,
            provider="browser_fallback",
            latency_ms=max(0, int((time.perf_counter() - started_at) * 1000)),
        )

    lang = (language or "hinglish").strip().lower()
    if lang not in _EDGE_VOICE_MAP:
        lang = "hinglish"

    active_settings = settings or get_settings()

    # Tier 1: Sarvam Bulbul (best-in-class Indian voice when key configured; skip pure Urdu script for ur-PK edge voice)
    if active_settings.SARVAM_API_KEY and lang != "urdu":
        try:
            if http_client is not None:
                audio_b64 = await _synthesize_sarvam(
                    http_client, clean_text, lang, active_settings.SARVAM_API_KEY
                )
            else:
                async with httpx.AsyncClient() as managed_client:
                    audio_b64 = await _synthesize_sarvam(
                        managed_client, clean_text, lang, active_settings.SARVAM_API_KEY
                    )
            return TTSResult(
                audio_base64=audio_b64,
                mime_type="audio/wav",
                provider="sarvam_bulbul",
                latency_ms=max(0, int((time.perf_counter() - started_at) * 1000)),
            )
        except (httpx.HTTPError, TimeoutError, ValueError, KeyError, IndexError) as exc:
            logger.warning("Sarvam TTS failed (%s); falling back to edge-tts", type(exc).__name__)

    # Tier 2: Free edge-tts fallback (with strict timeout)
    try:
        audio_bytes = await asyncio.wait_for(_synthesize_edge_tts(clean_text, lang), timeout=8.0)
        return TTSResult(
            audio_base64=base64.b64encode(audio_bytes).decode("ascii"),
            mime_type="audio/mpeg",
            provider="edge_tts",
            latency_ms=max(0, int((time.perf_counter() - started_at) * 1000)),
        )
    except Exception as exc:
        logger.warning("edge-tts unavailable (%s); returning browser fallback", type(exc).__name__)

    # Tier 3: Never block voice turn; let frontend use browser SpeechSynthesis
    return TTSResult(
        audio_base64=None,
        mime_type=None,
        provider="browser_fallback",
        latency_ms=max(0, int((time.perf_counter() - started_at) * 1000)),
    )
