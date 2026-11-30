"""Tests for Database Feature 4: PII Scrubbing, Sanity Bounds & Postgres Portability."""

from pydantic import ValidationError
import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import Session

from app.db import (
    MedicationRule,
    MedicationRuleCreate,
    VitalReading,
    VoiceAuditLog,
    VoiceAuditLogCreate,
    build_engine_options,
    check_db_health,
    contains_raw_pii,
    create_db_engine,
    init_db,
    is_postgres_url,
    is_sqlite_url,
    mask_phone_number,
    normalize_database_url,
    scrub_dict_pii,
    scrub_pii,
    validate_vital_value,
)


def test_scrub_pii_redacts_aadhaar_phones_emails_and_preserves_clinical_numbers() -> None:
    raw = (
        "Patient Ramesh took Telma-H 40mg and Dolo 650 on 2026-11-30. "
        "SpO2 89, BP 155/95. Aadhaar 1234 5678 9012, alt 1234-5678-9012, "
        "raw 987654321098. Call +91 9876543210, +919876543210, 98765-43210, "
        "or 09876543210. Email ramesh.sharma@example.in."
    )
    scrubbed = scrub_pii(raw)

    assert "Telma-H 40mg" in scrubbed
    assert "Dolo 650" in scrubbed
    assert "2026-11-30" in scrubbed
    assert "SpO2 89" in scrubbed
    assert "BP 155/95" in scrubbed

    assert "1234 5678 9012" not in scrubbed
    assert "1234-5678-9012" not in scrubbed
    assert "987654321098" not in scrubbed
    assert "9876543210" not in scrubbed
    assert "98765-43210" not in scrubbed
    assert "ramesh.sharma@example.in" not in scrubbed

    assert scrubbed.count("[REDACTED_ID]") == 3
    assert scrubbed.count("[REDACTED_PHONE]") == 4
    assert scrubbed.count("[REDACTED_EMAIL]") == 1
    assert contains_raw_pii(scrubbed) is False
    assert contains_raw_pii("Telma-H 40mg, Dolo 650, SpO2 89, BP 155/95") is False
    assert contains_raw_pii("+91 98765-43210") is True


def test_mask_phone_and_scrub_dict_pii() -> None:
    assert mask_phone_number("+91 9876543210") == "******3210"
    assert mask_phone_number("98765-43210") == "******3210"
    with pytest.raises(ValueError):
        mask_phone_number("123")

    nested = {
        "transcript": "Call 98765-43210 or email son@care.in",
        "details": ["Aadhaar 1234-5678-9012", "SpO2 91"],
        "spo2": 91,
    }
    cleaned = scrub_dict_pii(nested)
    assert cleaned == {
        "transcript": "Call [REDACTED_PHONE] or email [REDACTED_EMAIL]",
        "details": ["Aadhaar [REDACTED_ID]", "SpO2 91"],
        "spo2": 91,
    }


def test_strict_medication_interval_and_vital_numeric_sanity_bounds() -> None:
    # min_interval_hours must be >= 1.0 and <= 168.0
    with pytest.raises(ValidationError):
        MedicationRuleCreate(
            care_plan_id="cp-1",
            drug_name="Test Med",
            generic_name="Salt",
            aliases=[],
            visual_description="White strip",
            dose_slots=["morning"],
            food_instruction="after_meal",
            min_interval_hours=0.5,
            dosage_text="1 tab",
            purpose_simple="Test",
        )

    with pytest.raises(ValueError, match="between 1.0 and 168.0"):
        MedicationRule(
            care_plan_id="cp-1",
            drug_name="Test Med",
            generic_name="Salt",
            aliases=[],
            visual_description="White strip",
            dose_slots=["morning"],
            food_instruction="after_meal",
            min_interval_hours=0.5,
            dosage_text="1 tab",
            purpose_simple="Test",
        )

    # VitalReading and validate_vital_value bounds
    valid_reading = VitalReading(spo2=89, bp_sys=165, bp_dia=100, blood_sugar=260)
    assert valid_reading.spo2 == 89

    for kwargs in (
        {"spo2": 39},
        {"spo2": 101},
        {"bp_sys": 35},
        {"bp_sys": 285},
        {"bp_dia": 15},
        {"bp_dia": 210},
        {"blood_sugar": 15},
        {"blood_sugar": 850},
    ):
        with pytest.raises(ValidationError):
            VitalReading(**kwargs)

    assert validate_vital_value("spo2", 92) == 92.0
    with pytest.raises(ValueError, match="outside sanity bounds"):
        validate_vital_value("spo2", 120)

    # VoiceAuditLog rejects absurd vitals or nested unredacted PII
    with pytest.raises(ValidationError):
        VoiceAuditLogCreate(
            patient_id="p1",
            detected_language="hinglish",
            raw_transcript="SpO2 150 dikha raha hai",
            extracted_intent_json={"vital_type": "spo2", "vital_value": 150},
            rule_verdict_code="INVALID",
            latency_ms=100,
            stt_provider="groq",
            tts_provider="sarvam",
        )

    with pytest.raises(ValueError, match="unredacted PII"):
        VoiceAuditLog(
            patient_id="p1",
            detected_language="hinglish",
            raw_transcript="Contact shared",
            extracted_intent_json={"email": "patient@example.com"},
            rule_verdict_code="INFO",
            latency_ms=100,
            stt_provider="groq",
            tts_provider="sarvam",
        )

    # Textual device/med references under 'oxygen' or 'sugar' keys do not crash
    valid_audit = VoiceAuditLog(
        patient_id="p1",
        detected_language="hinglish",
        raw_transcript="Oxygen machine aur sugar ki goli",
        extracted_intent_json={"oxygen": "3 LPM", "sugar": "Glycomet-GP 1"},
        rule_verdict_code="DEVICE_GUIDE",
        latency_ms=110,
        stt_provider="groq",
        tts_provider="sarvam",
    )
    assert valid_audit.extracted_intent_json["oxygen"] == "3 LPM"


def test_engine_url_portability_and_health_probe() -> None:
    assert normalize_database_url("postgres://u:p@host:5432/db") == "postgresql://u:p@host:5432/db"
    assert is_sqlite_url("sqlite:///./dischargesaathi.db") is True
    assert is_postgres_url("postgresql+psycopg://u:p@host:5432/db") is True
    assert is_postgres_url("postgres://u:p@host:5432/db") is True

    sqlite_file_opts = build_engine_options("sqlite:///./dischargesaathi.db")
    assert sqlite_file_opts["connect_args"] == {"check_same_thread": False}
    assert "pool_size" not in sqlite_file_opts

    sqlite_mem_opts = build_engine_options("sqlite:///:memory:")
    assert sqlite_mem_opts["poolclass"] is StaticPool

    pg_opts = build_engine_options("postgresql+psycopg://user:pass@localhost:5432/dischargesaathi")
    assert pg_opts["pool_pre_ping"] is True
    assert pg_opts["pool_size"] == 5
    assert pg_opts["max_overflow"] == 10
    assert "connect_args" not in pg_opts

    engine = create_db_engine("sqlite:///:memory:")
    init_db(engine)
    with Session(engine) as session:
        assert check_db_health(session) is True

    class _BrokenSession:
        def exec(self, *_args, **_kwargs):
            raise RuntimeError("connection refused")

    assert check_db_health(_BrokenSession()) is False  # type: ignore[arg-type]
    engine.dispose()
