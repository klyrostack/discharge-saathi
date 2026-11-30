"""Tests for Backend Feature 5: Multilingual Intent, Composer, TTS & /api/voice-turn."""

import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
import httpx
from sqlmodel import Session

from app.core.config import Settings
from app.core.security import rate_limiter
from app.db import (
    CarePlan,
    DEMO_PATIENT_ID,
    create_db_engine,
    get_active_care_plan,
    init_db,
    reset_engine,
    seed_demo_patient,
)
from app.main import create_app
from app.schemas.safety import IntentKind, SafetyDecision, VerdictCode
from app.services.intent_service import extract_intent, extract_vitals_deterministic
from app.services.response_composer import clean_text_for_tts, compose_reply
from app.services.stt_service import STTResult
from app.services.tts_service import synthesize_speech

IST = ZoneInfo("Asia/Kolkata")
_VALID_WEBM = b"\x1a\x45\xdf\xa3" + (b"\x00" * 1500)


def test_deterministic_vitals_and_code_switched_self_correction() -> None:
    vitals = extract_vitals_deterministic("Mera BP 165 by 100 aa raha hai aur sugar 260 hai")
    assert vitals.bp_sys == 165.0
    assert vitals.bp_dia == 100.0
    assert vitals.blood_sugar == 260.0

    engine = create_db_engine("sqlite:///:memory:")
    init_db(engine)
    with Session(engine) as session:
        seed_demo_patient(session)
        plan = get_active_care_plan(session, DEMO_PATIENT_ID)

        # Self-correction offline deterministic: "Telma nahi, Ecosprin leni hai?"
        corrected = asyncio.run(
            extract_intent(
                "Telma nahi, Ecosprin leni hai?",
                plan,
                settings=Settings(),
            )
        )
        assert corrected.user_self_corrected is True
        assert corrected.medication_query == "Ecosprin 75mg"
        assert corrected.intent == IntentKind.CHECK_DOSE

        # "Mera BP 165 by 100 aa raha hai aur thoda chakkar bhi hai" -> NOT false Telma-H match!
        bp_chakkar = asyncio.run(
            extract_intent(
                "Mera BP 165 by 100 aa raha hai aur thoda chakkar bhi hai",
                plan,
                settings=Settings(),
            )
        )
        assert bp_chakkar.medication_query is None
        assert bp_chakkar.vitals.bp_sys == 165.0
        assert bp_chakkar.vitals.bp_dia == 100.0
        assert "sudden weakness" in bp_chakkar.symptoms

    engine.dispose()


def test_intent_llm_fallback_and_response_composer_grounding() -> None:
    engine = create_db_engine("sqlite:///:memory:")
    init_db(engine)
    with Session(engine) as session:
        seed_demo_patient(session)
        plan = get_active_care_plan(session, DEMO_PATIENT_ID)

        # Groq 429 -> falls back cleanly to Gemini Flash
        def handler(request: httpx.Request) -> httpx.Response:
            if "groq.com" in str(request.url):
                return httpx.Response(429, json={"error": "rate limit"})
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {
                                        "text": '{"intent":"check_dose","medication_query":"Glycomet-GP 1","reported_vitals":{},"symptoms":[],"detected_language":"hinglish","user_self_corrected":true,"confidence":0.95}'
                                    }
                                ]
                            }
                        }
                    ]
                },
            )

        settings = Settings(GROQ_API_KEY="gsk_test", GEMINI_API_KEY="gem_test")

        async def _run_intent():
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                return await extract_intent(
                    "Nahi nahi raat wali nahi, sugar ki goli",
                    plan,
                    settings=settings,
                    http_client=client,
                )

        res = asyncio.run(_run_intent())
        assert res.extractor_provider == "gemini_flash"
        assert res.medication_query == "Glycomet-GP 1"
        assert res.user_self_corrected is True

    engine.dispose()

    # Composer rejects LLM-hallucinated number not present in SafetyDecision facts
    decision = SafetyDecision(
        verdict_code=VerdictCode.GENERAL_SCHEDULE_SUMMARY,
        is_safe=True,
        facts_for_composer={"due_meds_now": ["Ecosprin 75mg"], "taken_today": ["Telma-H 40mg"]},
    )

    def hallu_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": '{"patient_reply_text": "Take 500mg Ecosprin 4 times now!"}'
                        }
                    }
                ]
            },
        )

    async def _run_compose():
        async with httpx.AsyncClient(transport=httpx.MockTransport(hallu_handler)) as client:
            return await compose_reply(
                decision,
                "english",
                use_llm_polish=True,
                settings=Settings(GROQ_API_KEY="gsk_test"),
                http_client=client,
            )

    composed = asyncio.run(_run_compose())
    # Must fall back to deterministic template instead of hallucinated 500mg / 4 times!
    assert composed.provider == "template_deterministic"
    assert "500mg" not in composed.patient_reply_text
    assert clean_text_for_tts("**Telma-H** #1 _alert_") == "Telma-H 1 alert"


def test_tts_sarvam_to_edge_to_browser_fallback(monkeypatch) -> None:
    # 1. Sarvam success
    def sarvam_ok(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"audios": ["UklGRiQAAABXQVZF"]})

    async def _run_sarvam():
        async with httpx.AsyncClient(transport=httpx.MockTransport(sarvam_ok)) as client:
            return await synthesize_speech(
                "**Nahi Baba**, mat lijiye!",
                "hinglish",
                settings=Settings(SARVAM_API_KEY="sarvam_test"),
                http_client=client,
            )

    s_res = asyncio.run(_run_sarvam())
    assert s_res.provider == "sarvam_bulbul"
    assert s_res.audio_base64 == "UklGRiQAAABXQVZF"
    assert s_res.mime_type == "audio/wav"

    # 2. Sarvam times out -> falls back to edge-tts
    def sarvam_timeout(req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=req)

    async def fake_edge(_text: str, _lang: str) -> bytes:
        return b"ID3FAKE_MP3_BYTES"

    monkeypatch.setattr("app.services.tts_service._synthesize_edge_tts", fake_edge)

    async def _run_edge():
        async with httpx.AsyncClient(transport=httpx.MockTransport(sarvam_timeout)) as client:
            return await synthesize_speech(
                "Aapki reading normal hai.",
                "hinglish",
                settings=Settings(SARVAM_API_KEY="sarvam_test"),
                http_client=client,
            )

    e_res = asyncio.run(_run_edge())
    assert e_res.provider == "edge_tts"
    assert e_res.mime_type == "audio/mpeg"
    assert e_res.audio_base64 is not None

    # 3. Edge TTS also times out -> clean audio_base64=None browser fallback
    async def broken_edge(_text: str, _lang: str) -> bytes:
        raise TimeoutError("edge timed out")

    monkeypatch.setattr("app.services.tts_service._synthesize_edge_tts", broken_edge)
    b_res = asyncio.run(
        synthesize_speech("Test fallback", "urdu", settings=Settings())
    )
    assert b_res.audio_base64 is None
    assert b_res.provider == "browser_fallback"


def test_voice_turn_end_to_end_all_required_scenarios(
    tmp_path: Path, monkeypatch
) -> None:
    db_file = tmp_path / "voice_pipeline.db"
    rate_limiter.reset()
    reset_engine()
    app_settings = Settings(DATABASE_URL=f"sqlite:///{db_file}")

    # Pin clock at 02:55 PM IST so Telma-H (08:10 AM) blocks & Ecosprin (afternoon) is due!
    afternoon_utc = datetime(2026, 11, 30, 14, 55, tzinfo=IST).astimezone(timezone.utc)
    monkeypatch.setattr("app.api.routes.utc_now", lambda: afternoon_utc)

    # Mock STT output per scenario
    next_stt = {"transcript": "", "language": "hinglish"}

    async def fake_transcribe_audio(*_args, **_kwargs) -> STTResult:
        return STTResult(
            transcript=next_stt["transcript"],
            detected_language=next_stt["language"],
            provider="groq_whisper",
            latency_ms=85,
        )

    async def broken_edge(_text: str, _lang: str) -> bytes:
        raise TimeoutError("simulated tts timeout")

    monkeypatch.setattr("app.api.routes.transcribe_audio", fake_transcribe_audio)
    monkeypatch.setattr("app.services.tts_service._synthesize_edge_tts", broken_edge)

    app = create_app(app_settings)
    with TestClient(app) as client:
        # 1. Hinglish double-dose question (Telma-H) -> BLOCK_DOUBLE_DOSE + Hindi/Hinglish reply + Caregiver alert
        next_stt.update(
            {
                "transcript": "Subah wali BP ki goli le li thi kya? Yeh neeli goli abhi kha lu?",
                "language": "hinglish",
            }
        )
        r1 = client.post(
            "/api/voice-turn",
            data={"patient_id": DEMO_PATIENT_ID, "language_hint": "hinglish"},
            files={"file": ("voice.webm", _VALID_WEBM, "audio/webm")},
        )
        assert r1.status_code == 200
        b1 = r1.json()
        assert b1["safety_decision"]["verdict_code"] == "BLOCK_DOUBLE_DOSE"
        assert "08:10 AM" in b1["patient_reply_text"]
        assert "Blocked double-dose attempt for Telma-H 40mg" in b1["caregiver_summary_en"]
        assert b1["audio_base64"] is None  # TTS timeout fallback returns 200 cleanly
        assert b1["voice_trace"]["providers_used"]["tts"] == "browser_fallback"
        assert any(a["alert_type"] == "double_dose_blocked" for a in b1["dashboard"]["alerts"])

        # 2. Pure Urdu/Hinglish critical oxygen (89%) -> VITAL_CRITICAL_RED_FLAG + 3 LPM + call_108=True
        next_stt.update(
            {
                "transcript": "میرا آکسیجن میٹر 89 دکھا رہا ہے اور سانس پھول رہی ہے",
                "language": "urdu",
            }
        )
        r2 = client.post(
            "/api/voice-turn",
            data={"patient_id": DEMO_PATIENT_ID, "language_hint": "urdu"},
            files={"file": ("urdu.webm", _VALID_WEBM, "audio/webm")},
        )
        assert r2.status_code == 200
        b2 = r2.json()
        assert b2["safety_decision"]["verdict_code"] == "VITAL_CRITICAL_RED_FLAG"
        assert b2["safety_decision"]["call_108"] is True
        assert "3 LPM" in b2["patient_reply_text"]
        assert any(a["alert_type"] == "vital_red_flag" for a in b2["dashboard"]["alerts"])

        # 3. Pure English afternoon query (Ecosprin) -> ALLOW_AND_LOG_DOSE
        next_stt.update(
            {
                "transcript": "Can I take Ecosprin 75mg now?",
                "language": "english",
            }
        )
        r3 = client.post(
            "/api/voice-turn",
            data={"patient_id": DEMO_PATIENT_ID, "language_hint": "english"},
            files={"file": ("en.webm", _VALID_WEBM, "audio/webm")},
        )
        assert r3.status_code == 200
        b3 = r3.json()
        assert b3["safety_decision"]["verdict_code"] == "ALLOW_AND_LOG_DOSE"
        assert "Ecosprin 75mg" in b3["patient_reply_text"]

        # 4. Unknown drug (Azithromycin) -> UNKNOWN_MEDICATION_REFUSE
        next_stt.update(
            {
                "transcript": "Can I take Azithromycin 500 right now?",
                "language": "english",
            }
        )
        r4 = client.post(
            "/api/voice-turn",
            data={"patient_id": DEMO_PATIENT_ID, "language_hint": "english"},
            files={"file": ("unknown.webm", _VALID_WEBM, "audio/webm")},
        )
        assert r4.status_code == 200
        b4 = r4.json()
        assert b4["safety_decision"]["verdict_code"] == "UNKNOWN_MEDICATION_REFUSE"
        assert b4["safety_decision"]["is_safe"] is False
        assert any(a["alert_type"] == "unknown_drug" for a in b4["dashboard"]["alerts"])

    rate_limiter.reset()
    reset_engine()


def test_lunch_schedule_query_never_hallucinates_unknown_drug_even_with_bad_llm_output(
    tmp_path: Path, monkeypatch
) -> None:
    db_file = tmp_path / "schedule_regression.db"
    rate_limiter.reset()
    reset_engine()
    app_settings = Settings(DATABASE_URL=f"sqlite:///{db_file}")

    # Pin clock at 07:15 PM IST (Night slot) while testing lunch sample clip!
    night_utc = datetime(2026, 11, 30, 19, 15, tzinfo=IST).astimezone(timezone.utc)
    monkeypatch.setattr("app.api.routes.utc_now", lambda: night_utc)

    # Simulate an LLM hallucinating "Finished Lunch Which" as medication_query
    def bad_groq_handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "intent": "check_dose",
                                    "medication_query": "Finished Lunch Which",
                                    "requested_slot": None,
                                    "reported_vitals": {},
                                    "symptoms": [],
                                    "detected_language": "english",
                                    "confidence": 0.91,
                                }
                            )
                        }
                    }
                ]
            },
        )

    plan = CarePlan(
        patient_id=DEMO_PATIENT_ID,
        discharge_date="2026-11-27",
        hospital_note_summary="Test",
        source_type="seeded_demo",
        red_flag_symptoms=[],
        medication_rules=[],
        device_rules=[],
    )

    async def _run_intent():
        async with httpx.AsyncClient(transport=httpx.MockTransport(bad_groq_handler)) as client:
            return await extract_intent(
                "I just finished my lunch, which tablet should I take now?",
                plan,
                language_hint="auto",
                settings=Settings(GROQ_API_KEY="groq_test"),
                http_client=client,
            )

    repaired = asyncio.run(_run_intent())
    assert repaired.intent == IntentKind.ASK_SCHEDULE
    assert repaired.medication_query is None
    assert repaired.requested_slot is not None and repaired.requested_slot.value == "afternoon"

    # Also verify Hindi & Urdu numerals + script vital extraction deterministically
    v_hindi = extract_vitals_deterministic("सांस फूल रही है, ऑक्सीजन मीटर 89 दिखा रहा है।")
    assert v_hindi.spo2 == 89.0
    v_urdu = extract_vitals_deterministic("میرا سر چکر کھا رہا ہے اور شوگر ۲۶۰ آ رہی ہے")
    assert v_urdu.blood_sugar == 260.0

    # End-to-end API route check with text_query during Night slot
    async def broken_edge(_text: str, _lang: str) -> bytes:
        raise TimeoutError("skip edge network in offline test")

    monkeypatch.setattr("app.services.tts_service._synthesize_edge_tts", broken_edge)
    app = create_app(app_settings)
    with TestClient(app) as client:
        res = client.post(
            "/api/voice-turn",
            data={
                "patient_id": DEMO_PATIENT_ID,
                "language_hint": "auto",
                "text_query": "I just finished my lunch, which tablet should I take now?",
            },
        )
        assert res.status_code == 200
        body = res.json()
        assert body["intent"]["intent"] == "ask_schedule"
        assert body["intent"]["medication_query"] is None
        assert body["safety_decision"]["verdict_code"] == "GENERAL_SCHEDULE_SUMMARY"
        assert "Ecosprin 75mg" in body["patient_reply_text"]
        assert "Glycomet-GP 1" in body["patient_reply_text"]

    rate_limiter.reset()
    reset_engine()
