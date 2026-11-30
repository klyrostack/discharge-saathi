"""Tests for Backend Feature 4: Multimodal Discharge Parser & Pill-Strip Vision Check."""

import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
import httpx
import pytest
from sqlmodel import Session, select

from app.core.config import Settings
from app.core.security import rate_limiter
from app.db import (
    AlertEvent,
    DEMO_PATIENT_ID,
    DoseLog,
    DoseSlot,
    FoodInstruction,
    create_db_engine,
    get_active_care_plan,
    init_db,
    reset_engine,
    seed_demo_patient,
)
from app.main import create_app
from app.services import vision_service
from app.services.vision_service import (
    VisionServiceError,
    identify_pill_or_device,
    normalize_indian_schedule,
    parse_discharge_document,
)

IST = ZoneInfo("Asia/Kolkata")
_VALID_PDF = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n"
_VALID_JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF" + (b"\x00" * 128)


def _gemini_payload(inner_json: dict) -> dict:
    return {
        "candidates": [
            {
                "content": {
                    "parts": [{"text": json.dumps(inner_json)}],
                }
            }
        ]
    }


def test_indian_prescription_abbreviations_normalization() -> None:
    slots, food, interval, needs_ver = normalize_indian_schedule(
        timing_code="1-0-1", raw_food="PC"
    )
    assert slots == [DoseSlot.MORNING, DoseSlot.NIGHT]
    assert food == FoodInstruction.AFTER_MEAL
    assert interval == 10.0
    assert needs_ver is False

    for code, expected_slots, expected_interval in (
        ("OD", [DoseSlot.MORNING], 20.0),
        ("1-0-0", [DoseSlot.MORNING], 20.0),
        ("0-1-0", [DoseSlot.AFTERNOON], 20.0),
        ("0-0-1", [DoseSlot.NIGHT], 20.0),
        ("HS", [DoseSlot.NIGHT], 20.0),
        ("BD", [DoseSlot.MORNING, DoseSlot.NIGHT], 10.0),
        ("1-1-1", [DoseSlot.MORNING, DoseSlot.AFTERNOON, DoseSlot.NIGHT], 6.0),
        ("TDS", [DoseSlot.MORNING, DoseSlot.AFTERNOON, DoseSlot.NIGHT], 6.0),
        ("SOS", [DoseSlot.SOS], 6.0),
    ):
        s, _, iv, nv = normalize_indian_schedule(timing_code=code)
        assert s == expected_slots
        assert iv == expected_interval
        assert nv is False

    ambiguous_slots, amb_food, _, amb_ver = normalize_indian_schedule(
        timing_code="illegible", raw_food="AC"
    )
    assert ambiguous_slots == [DoseSlot.MORNING]
    assert amb_food == FoodInstruction.BEFORE_MEAL
    assert amb_ver is True


def test_parse_discharge_document_with_1_0_1_pii_scrub_and_aliases() -> None:
    gemini_json = {
        "patient_name": "Ramesh Sharma +91 9876543210",
        "condition_summary": "Post-Angioplasty + Type-2 Diabetes",
        "medications": [
            {
                "drug_name": "Telma-H 40mg",
                "generic_name": "Telmisartan + Hydrochlorothiazide",
                "timing_code": "OD",
                "dose_slots": [],
                "food_instruction": "PC",
                "dosage_text": "1 tab",
                "purpose_simple": "Blood Pressure",
                "source_quote": "1. Tab Telma-H 40mg OD PC",
                "needs_verification": False,
            },
            {
                "drug_name": "Glycomet 500mg",
                "generic_name": "Metformin",
                "timing_code": "1-0-1",
                "dose_slots": ["1-0-1"],
                "food_instruction": "PC",
                "min_interval_hours": 20.0,  # deterministic engine must override to 10.0!
                "dosage_text": "1 tab",
                "purpose_simple": "Diabetes",
                "source_quote": "2. Tab Glycomet 500mg 1-0-1 after meals",
                "needs_verification": False,
            },
            {
                "drug_name": "Unknown Handwrite",
                "generic_name": "Unclear salt",
                "timing_code": "blurry",
                "dose_slots": [],
                "food_instruction": "anytime",
                "dosage_text": "1 tab",
                "purpose_simple": "Pain",
                "source_quote": "3. [smudged timing]",
                "needs_verification": True,
            },
        ],
        "device_rules": [
            {
                "device_name": "Pulse Oximeter",
                "aliases": ["oxygen meter"],
                "normal_range_text": "SpO2 >= 94%",
                "warning_threshold": {"metric": "spo2", "operator": "<", "value": 92},
                "critical_threshold": {"metric": "spo2", "operator": "<", "value": 90},
                "action_instruction_en": "Use 3 LPM oxygen.",
                "action_instruction_hinglish": "Oxygen 3 LPM par lagayein.",
                "source_quote": "Home O2 3 LPM if SpO2 < 92%",
            }
        ],
        "red_flag_symptoms": ["chest pain", "severe breathlessness"],
    }

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("x-goog-api-key") == "gem_test_key"
        return httpx.Response(200, json=_gemini_payload(gemini_json))

    settings = Settings(GEMINI_API_KEY="gem_test_key")

    async def _run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await parse_discharge_document(
                _VALID_PDF,
                "application/pdf",
                settings=settings,
                http_client=client,
            )

    parsed = asyncio.run(_run())
    assert parsed.provider == "gemini_flash"
    assert "9876543210" not in (parsed.patient_name or "")
    assert "[REDACTED_PHONE]" in (parsed.patient_name or "")
    assert parsed.needs_verification is True
    assert len(parsed.medications) == 3

    telma, glycomet, unclear = parsed.medications
    assert telma.dose_slots == [DoseSlot.MORNING]
    assert "neeli goli" in telma.aliases
    assert "bp ki goli" in telma.aliases
    assert telma.source_quote == "1. Tab Telma-H 40mg OD PC"

    assert glycomet.dose_slots == [DoseSlot.MORNING, DoseSlot.NIGHT]
    assert glycomet.min_interval_hours == 10.0  # deterministic override of LLM 20.0!
    assert "sugar ki goli" in glycomet.aliases

    assert unclear.needs_verification is True


def test_identify_pill_strip_triggers_double_dose_block_and_blurry_refusal() -> None:
    engine = create_db_engine("sqlite:///:memory:")
    init_db(engine)
    afternoon_utc = datetime(2026, 11, 30, 14, 55, tzinfo=IST).astimezone(timezone.utc)
    with Session(engine) as session:
        seed_demo_patient(session, reference_utc=afternoon_utc)
        plan = get_active_care_plan(session, DEMO_PATIENT_ID)
        doses = list(session.exec(select(DoseLog)).all())

        # Case A: Clear Telma-H strip -> safety_engine blocks double dose
        def telma_handler(_req: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json=_gemini_payload(
                    {
                        "item_type": "medication_strip",
                        "detected_name": "Telma-H",
                        "detected_reading": None,
                        "confidence": 0.94,
                        "visual_cues": "Blue-and-white tablet strip",
                    }
                ),
            )

        settings = Settings(GEMINI_API_KEY="gem_test_key")

        async def _run_check():
            async with httpx.AsyncClient(transport=httpx.MockTransport(telma_handler)) as client:
                return await identify_pill_or_device(
                    _VALID_JPEG,
                    "image/jpeg",
                    plan,
                    recent_doses=doses,
                    now_utc=afternoon_utc,
                    settings=settings,
                    http_client=client,
                )

        res = asyncio.run(_run_check())
        assert res.verdict_code == "BLOCK_DOUBLE_DOSE"
        assert res.safety_decision is not None
        assert res.safety_decision.matched_med is not None
        assert res.safety_decision.matched_med.drug_name == "Telma-H 40mg"
        assert "08:10 AM" in res.patient_message_hinglish

        # Case B: Blurry low-confidence (0.35) photo -> UNCERTAIN_BLURRY_IMAGE refusal
        def blurry_handler(_req: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json=_gemini_payload(
                    {
                        "item_type": "medication_strip",
                        "detected_name": "Telma-H",
                        "confidence": 0.35,
                        "visual_cues": "Motion blur",
                    }
                ),
            )

        async def _run_blurry():
            async with httpx.AsyncClient(transport=httpx.MockTransport(blurry_handler)) as client:
                return await identify_pill_or_device(
                    _VALID_JPEG,
                    "image/jpeg",
                    plan,
                    recent_doses=doses,
                    now_utc=afternoon_utc,
                    settings=settings,
                    http_client=client,
                )

        blurry_res = asyncio.run(_run_blurry())
        assert blurry_res.verdict_code == "UNCERTAIN_BLURRY_IMAGE"
        assert blurry_res.safety_decision is None

    engine.dispose()


def test_malformed_llm_json_and_api_routes_integration(
    tmp_path: Path, monkeypatch
) -> None:
    # Malformed JSON must raise clean VisionServiceError (502), never unhandled crash
    def broken_json_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": "NOT VALID JSON {{{"}]}}]},
        )

    settings = Settings(GEMINI_API_KEY="gem_test_key")

    async def _run_bad():
        async with httpx.AsyncClient(transport=httpx.MockTransport(broken_json_handler)) as client:
            await parse_discharge_document(
                _VALID_PDF,
                "application/pdf",
                settings=settings,
                http_client=client,
            )

    with pytest.raises(VisionServiceError) as exc_info:
        asyncio.run(_run_bad())
    assert exc_info.value.status_code == 502
    assert exc_info.value.code == "VISION_PARSE_ERROR"

    # Full HTTP route tests for /api/parse-discharge and /api/check-pill
    db_file = tmp_path / "vision_api.db"
    rate_limiter.reset()
    reset_engine()
    app_settings = Settings(
        DATABASE_URL=f"sqlite:///{db_file}",
        GEMINI_API_KEY="gem_test_key",
    )

    async def fake_parse_doc(file_bytes: bytes, mime_type: str, **_kwargs):
        return await parse_discharge_document(
            file_bytes,
            mime_type,
            settings=app_settings,
            http_client=httpx.AsyncClient(
                transport=httpx.MockTransport(
                    lambda _r: httpx.Response(
                        200,
                        json=_gemini_payload(
                            {
                                "condition_summary": "Post-PTCA",
                                "medications": [
                                    {
                                        "drug_name": "Ecosprin 75mg",
                                        "generic_name": "Aspirin",
                                        "timing_code": "0-1-0",
                                        "food_instruction": "PC",
                                        "source_quote": "Tab Ecosprin 75mg 0-1-0 PC",
                                    }
                                ],
                                "device_rules": [],
                                "red_flag_symptoms": ["chest pain"],
                            }
                        ),
                    )
                )
            ),
        )

    async def fake_check_pill(image_bytes: bytes, mime_type: str, active_plan, **kwargs):
        return await identify_pill_or_device(
            image_bytes,
            mime_type,
            active_plan,
            recent_doses=kwargs.get("recent_doses", ()),
            now_utc=datetime(2026, 11, 30, 14, 55, tzinfo=IST).astimezone(timezone.utc),
            settings=app_settings,
            http_client=httpx.AsyncClient(
                transport=httpx.MockTransport(
                    lambda _r: httpx.Response(
                        200,
                        json=_gemini_payload(
                            {
                                "item_type": "medical_device",
                                "detected_name": "Pulse Oximeter",
                                "detected_reading": {"spo2": 89},
                                "confidence": 0.92,
                                "visual_cues": "OLED reading SpO2 89",
                            }
                        ),
                    )
                )
            ),
        )

    monkeypatch.setattr("app.api.routes.parse_discharge_document", fake_parse_doc)
    monkeypatch.setattr("app.api.routes.identify_pill_or_device", fake_check_pill)

    app = create_app(app_settings)
    with TestClient(app) as client:
        # Bad magic bytes (.exe disguised as .jpg) rejected before vision call
        bad_upload = client.post(
            "/api/parse-discharge",
            files={"file": ("evil.jpg", b"MZ\x90\x00" + b"A" * 100, "image/jpeg")},
        )
        assert bad_upload.status_code == 400

        ok_parse = client.post(
            "/api/parse-discharge",
            files={"file": ("discharge.pdf", _VALID_PDF, "application/pdf")},
        )
        assert ok_parse.status_code == 200
        assert ok_parse.json()["medications"][0]["drug_name"] == "Ecosprin 75mg"

        # Oximeter photo showing SpO2 89 -> critical red flag + logs AlertEvent!
        ok_pill = client.post(
            "/api/check-pill",
            data={"patient_id": DEMO_PATIENT_ID},
            files={"file": ("oximeter.jpg", _VALID_JPEG, "image/jpeg")},
        )
        assert ok_pill.status_code == 200
        pill_body = ok_pill.json()
        assert pill_body["verdict_code"] == "VITAL_CRITICAL_RED_FLAG"
        assert pill_body["caregiver_alert_logged"] is True

        dash = client.get(f"/api/patients/{DEMO_PATIENT_ID}/dashboard").json()
        assert any(a["alert_type"] == "vital_red_flag" for a in dash["alerts"])

    rate_limiter.reset()
    reset_engine()
