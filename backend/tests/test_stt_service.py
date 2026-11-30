"""Tests for Backend Feature 2: Multilingual Code-Switched STT Pipeline."""

import asyncio
import json
from urllib.parse import parse_qs

from fastapi import HTTPException
import httpx
import pytest

from app.core.config import Settings
from app.db import DEMO_CARE_PLAN_ID, MedicationRule, create_db_engine, init_db, match_medication, seed_demo_patient
from app.services.stt_service import (
    BASE_MEDICAL_VOCAB_PROMPT,
    STTResult,
    build_stt_prompt,
    transcribe_audio,
)
from sqlmodel import Session, select

_VALID_WEBM = b"\x1a\x45\xdf\xa3" + (b"\x00" * 1500)
_VALID_WAV = b"RIFF\x24\x00\x00\x00WAVEfmt " + (b"\x00" * 1500)
_VALID_MP4 = b"\x00\x00\x00\x18ftypM4A " + (b"\x00" * 1500)


def test_groq_primary_success_domain_prompt_and_auto_hinglish_omits_language() -> None:
    captured_requests: list[tuple[str, bytes]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append((str(request.url), request.content))
        assert request.headers.get("authorization") == "Bearer gsk_test_key"
        return httpx.Response(
            200,
            json={
                "text": "Subah wali BP ki goli li thi kya? Call 9876543210",
                "language": "en",
            },
        )

    settings = Settings(GROQ_API_KEY="gsk_test_key")
    async def _run() -> STTResult:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await transcribe_audio(
                _VALID_WEBM,
                filename="voice.webm",
                language_hint="hinglish",
                extra_vocab=["Atorva 20mg"],
                settings=settings,
                http_client=client,
            )

    result = asyncio.run(_run())
    assert result.provider == "groq_whisper"
    assert result.detected_language == "hinglish"
    assert result.error_code is None
    assert "9876543210" not in result.transcript
    assert "[REDACTED_PHONE]" in result.transcript

    url, body_bytes = captured_requests[0]
    assert url == "https://api.groq.com/openai/v1/audio/transcriptions"
    body_text = body_bytes.decode("latin1")
    assert "whisper-large-v3-turbo" in body_text
    assert "Telma-H" in body_text
    assert "Atorva 20mg" in body_text
    # Critical: omit rigid language="en" for hinglish/auto mode
    assert 'name="language"' not in body_text


def test_sarvam_primary_when_configured_and_non_english() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if "sarvam.ai" in str(request.url):
            assert request.headers.get("api-subscription-key") == "sarvam_test_key"
            return httpx.Response(
                200,
                json={"transcript": "صبح والی بی پی گولی لے لی تھی کیا", "language_code": "ur-IN"},
            )
        raise AssertionError("Groq should not be called if Sarvam succeeds")

    settings = Settings(SARVAM_API_KEY="sarvam_test_key", GROQ_API_KEY="gsk_test_key")

    async def _run() -> STTResult:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await transcribe_audio(
                _VALID_WAV,
                filename="voice.wav",
                language_hint="auto",
                settings=settings,
                http_client=client,
            )

    result = asyncio.run(_run())
    assert result.provider == "sarvam_saaras"
    assert result.detected_language == "urdu"
    assert "صبح" in result.transcript


def test_fallback_chain_sarvam_timeout_to_groq_429_to_gemini() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "sarvam.ai" in url:
            calls.append("sarvam")
            raise httpx.ReadTimeout("Sarvam timed out", request=request)
        if "groq.com" in url:
            calls.append("groq")
            return httpx.Response(429, json={"error": "rate_limit"})
        if "generativelanguage.googleapis.com" in url:
            calls.append("gemini")
            # Key must be in header, never query string!
            assert "key=" not in url
            assert request.headers.get("x-goog-api-key") == "gemini_test_key"
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {
                                        "text": '```json\n{"transcript": "I took Dolo 650 after lunch", "detected_language": "english"}\n```'
                                    }
                                ]
                            }
                        }
                    ]
                },
            )
        raise AssertionError(f"Unexpected URL: {url}")

    settings = Settings(
        SARVAM_API_KEY="sarvam_test_key",
        GROQ_API_KEY="gsk_test_key",
        GEMINI_API_KEY="gemini_test_key",
    )

    async def _run() -> STTResult:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await transcribe_audio(
                _VALID_MP4,
                filename="safari_note.m4a",
                language_hint="auto",
                settings=settings,
                http_client=client,
            )

    result = asyncio.run(_run())
    assert calls == ["sarvam", "groq", "gemini"]
    assert result.provider == "gemini_flash"
    assert result.detected_language == "english"
    assert result.transcript == "I took Dolo 650 after lunch"


def test_all_providers_failing_returns_structured_stt_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "upstream down"})

    settings = Settings(GROQ_API_KEY="gsk_test", GEMINI_API_KEY="gem_test")

    async def _run() -> STTResult:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await transcribe_audio(
                _VALID_WEBM,
                filename="voice.webm",
                settings=settings,
                http_client=client,
            )

    result = asyncio.run(_run())
    assert result.transcript == ""
    assert result.provider == "unavailable"
    assert result.error_code == "STT_UNAVAILABLE"
    assert result.error_message


def test_silence_and_whisper_artifact_filtering_preserves_short_valid_words() -> None:
    # < 1000 bytes returns empty without calling any external STT provider
    def fail_if_called(request: httpx.Request) -> httpx.Response:
        raise AssertionError("External STT should not be called for tiny/silent audio")

    settings = Settings(GROQ_API_KEY="gsk_test")
    short_webm = b"\x1a\x45\xdf\xa3" + (b"\x00" * 200)

    async def _run_bytes(payload: bytes) -> STTResult:
        async with httpx.AsyncClient(transport=httpx.MockTransport(fail_if_called)) as client:
            return await transcribe_audio(payload, filename="short.webm", settings=settings, http_client=client)

    silence_res = asyncio.run(_run_bytes(short_webm))
    assert silence_res.transcript == ""
    assert silence_res.provider == "silence_guard"

    # Whisper "Thank you." hallucination -> filtered to empty
    def artifact_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"text": "Thank you.", "language": "en"})

    async def _run_with_text(text: str) -> STTResult:
        def h(_req: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"text": text, "language": "en"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(h)) as client:
            return await transcribe_audio(_VALID_WEBM, filename="voice.webm", settings=settings, http_client=client)

    assert asyncio.run(_run_with_text("Thank you.")).transcript == ""
    assert asyncio.run(_run_with_text("   ...   ")).transcript == ""

    # Short valid utterances MUST NOT be dropped
    haan = asyncio.run(_run_with_text("Haan"))
    assert haan.transcript == "Haan"
    assert haan.detected_language == "hinglish"

    dolo = asyncio.run(_run_with_text("Dolo"))
    assert dolo.transcript == "Dolo"


def test_audio_validation_rejects_disguised_exe_and_oversized_payload() -> None:
    settings = Settings(GROQ_API_KEY="gsk_test", MAX_UPLOAD_MB=1)
    disguised_exe = b"MZ\x90\x00" + (b"A" * 1500)

    with pytest.raises(HTTPException) as bad_exc:
        asyncio.run(transcribe_audio(disguised_exe, filename="voice.webm", settings=settings))
    assert bad_exc.value.status_code == 400

    oversized_wav = b"RIFF\x24\x00\x00\x00WAVE" + (b"\x00" * (1024 * 1024 + 50))
    with pytest.raises(HTTPException) as big_exc:
        asyncio.run(transcribe_audio(oversized_wav, filename="huge.wav", settings=settings))
    assert big_exc.value.status_code == 413


def test_lexicon_maps_whisper_quirk_tell_my_age() -> None:
    engine = create_db_engine("sqlite:///:memory:")
    init_db(engine)
    with Session(engine) as session:
        seed_demo_patient(session)
        meds = session.exec(
            select(MedicationRule).where(MedicationRule.care_plan_id == DEMO_CARE_PLAN_ID)
        ).all()
        matched = match_medication("Did I take tell my age today?", meds)
        assert matched is not None
        assert matched.drug_name == "Telma-H 40mg"
    engine.dispose()

    prompt = build_stt_prompt(["Ramesh +91 9876543210", "Atorva 20mg"])
    assert "9876543210" not in prompt
    assert "Atorva 20mg" in prompt
    assert BASE_MEDICAL_VOCAB_PROMPT in prompt
