"""Tests for Database Feature 1: Core Schema & PostgreSQL-compatible SQLite engine."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

from pydantic import ValidationError
import pytest
from sqlalchemy import inspect, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.schema import CreateIndex, CreateTable
from sqlmodel import Session, SQLModel, select

from app.db import (
    AlertEvent,
    AlertEventCreate,
    AlertEventRead,
    CarePlan,
    CarePlanCreate,
    CarePlanRead,
    DeviceRule,
    DeviceRuleCreate,
    DeviceRuleRead,
    DoseLog,
    DoseLogCreate,
    DoseLogRead,
    MedicationRule,
    MedicationRuleCreate,
    MedicationRuleRead,
    Patient,
    PatientCreate,
    PatientRead,
    VoiceAuditLog,
    VoiceAuditLogCreate,
    VoiceAuditLogRead,
    create_db_engine,
    get_session,
    init_db,
    reset_engine,
)


@pytest.fixture()
def memory_engine():
    engine = create_db_engine("sqlite:///:memory:")
    init_db(engine)
    yield engine
    engine.dispose()


@pytest.fixture()
def file_engine(tmp_path: Path):
    db_path = tmp_path / "test_dischargesaathi.db"
    engine = create_db_engine(f"sqlite:///{db_path}")
    init_db(engine)
    yield engine
    engine.dispose()


def _seed_patient_and_plan(session: Session) -> tuple[Patient, CarePlan, MedicationRule, DeviceRule]:
    patient = Patient(
        id="demo-ramesh-68",
        display_name="Ramesh Sharma",
        age=68,
        preferred_language="hinglish",
        caregiver_name="Amit Sharma",
        caregiver_phone_masked="******4321",
        condition_summary="Post-Angioplasty + Type-2 Diabetes + Mild COPD",
    )
    session.add(patient)
    session.flush()

    care_plan = CarePlan(
        id="plan-ramesh-1",
        patient_id=patient.id,
        discharge_date="2026-11-25",
        hospital_note_summary="Take BP pill at 8 AM; 3 LPM oxygen if SpO2 < 92%.",
        source_type="seeded_demo",
        is_active=True,
        red_flag_symptoms=["chest pain", "severe breathlessness", "unconscious"],
    )
    session.add(care_plan)
    session.flush()

    med = MedicationRule(
        id="med-telma-h",
        care_plan_id=care_plan.id,
        drug_name="Telma-H 40mg",
        generic_name="Telmisartan + Hydrochlorothiazide",
        aliases=["telma", "bp ki goli", "blue strip", "neeli goli"],
        visual_description="Blue-and-white blister strip",
        dose_slots=["morning"],
        food_instruction="after_meal",
        min_interval_hours=20.0,
        dosage_text="1 tablet",
        purpose_simple="Blood Pressure",
    )
    device = DeviceRule(
        id="dev-oximeter",
        care_plan_id=care_plan.id,
        device_name="Pulse Oximeter",
        aliases=["oxygen meter", "spo2", "finger meter"],
        normal_range_text="SpO2 >= 94%",
        warning_threshold={"metric": "spo2", "operator": "<", "value": 92},
        critical_threshold={"metric": "spo2", "operator": "<", "value": 90},
        action_instruction_en="Set Oxygen Concentrator to 3 LPM and sit upright.",
        action_instruction_hinglish="Oxygen machine ko 3 LPM par set karein aur seedhe baithein",
    )
    session.add(med)
    session.add(device)
    session.commit()
    return patient, care_plan, med, device


def test_tables_indexes_and_sqlite_pragmas(file_engine) -> None:
    inspector = inspect(file_engine)
    table_names = set(inspector.get_table_names())
    assert table_names == {
        "patients",
        "care_plans",
        "medication_rules",
        "device_rules",
        "dose_logs",
        "alert_events",
        "voice_audit_logs",
    }

    with file_engine.connect() as conn:
        fk_enabled = conn.execute(text("PRAGMA foreign_keys;")).scalar_one()
        journal_mode = conn.execute(text("PRAGMA journal_mode;")).scalar_one()
        assert fk_enabled == 1
        assert str(journal_mode).lower() == "wal"

    dose_indexes = {idx["name"] for idx in inspector.get_indexes("dose_logs")}
    assert "ix_dose_logs_patient_id" in dose_indexes
    assert "ix_dose_logs_medication_rule_id" in dose_indexes
    assert "ix_dose_logs_logged_at_utc" in dose_indexes
    assert "ix_dose_logs_patient_logged" in dose_indexes

    plan_indexes = {idx["name"] for idx in inspector.get_indexes("care_plans")}
    assert "uq_one_active_care_plan_per_patient" in plan_indexes


def test_full_relational_and_json_roundtrip(memory_engine) -> None:
    with Session(memory_engine) as session:
        patient, care_plan, med, device = _seed_patient_and_plan(session)

        dose_log = DoseLog(
            patient_id=patient.id,
            medication_rule_id=med.id,
            slot="morning",
            status="taken",
            source="voice",
            note_en="Telma-H 40mg taken at 8:10 AM IST",
        )
        alert = AlertEvent(
            patient_id=patient.id,
            severity="warning",
            alert_type="double_dose_blocked",
            summary_en="Blocked repeat Telma-H 40mg attempt in afternoon",
            patient_message="Nahi Baba, aapne Telma-H subah le li hai.",
            whatsapp_dispatched=False,
        )
        audit = VoiceAuditLog(
            patient_id=patient.id,
            detected_language="hinglish",
            raw_transcript="Subah wali BP ki goli le li thi kya? Sugar 260 hai.",
            extracted_intent_json={
                "intent": "check_or_take_dose",
                "medicine_mentioned": "BP ki goli",
                "vital_type": "blood_sugar",
                "vital_value": 260,
            },
            rule_verdict_code="BLOCK_DOUBLE_DOSE",
            latency_ms=420,
            stt_provider="groq_whisper",
            tts_provider="sarvam_bulbul",
        )
        session.add_all([dose_log, alert, audit])
        session.commit()

    with Session(memory_engine) as session:
        loaded_patient = session.exec(
            select(Patient).where(Patient.id == "demo-ramesh-68")
        ).one()
        assert loaded_patient.display_name == "Ramesh Sharma"
        assert loaded_patient.created_at.tzinfo == timezone.utc
        assert len(loaded_patient.care_plans) == 1
        assert loaded_patient.care_plans[0].red_flag_symptoms == [
            "chest pain",
            "severe breathlessness",
            "unconscious",
        ]
        loaded_med = loaded_patient.care_plans[0].medication_rules[0]
        assert loaded_med.aliases == ["telma", "bp ki goli", "blue strip", "neeli goli"]
        assert loaded_med.dose_slots == ["morning"]
        assert len(loaded_med.dose_logs) == 1

        loaded_device = loaded_patient.care_plans[0].device_rules[0]
        assert loaded_device.warning_threshold == {"metric": "spo2", "operator": "<", "value": 92}
        assert loaded_device.critical_threshold == {"metric": "spo2", "operator": "<", "value": 90}

        assert len(loaded_patient.alert_events) == 1
        assert loaded_patient.alert_events[0].alert_type == "double_dose_blocked"
        assert len(loaded_patient.voice_audit_logs) == 1
        assert loaded_patient.voice_audit_logs[0].extracted_intent_json["vital_value"] == 260


def test_utc_datetime_roundtrip_normalizes_ist_to_utc(memory_engine) -> None:
    ist = timezone(timedelta(hours=5, minutes=30))
    ist_time = datetime(2026, 11, 30, 8, 10, 0, tzinfo=ist)

    with Session(memory_engine) as session:
        patient, _, med, _ = _seed_patient_and_plan(session)
        log = DoseLog(
            patient_id=patient.id,
            medication_rule_id=med.id,
            slot="morning",
            status="taken",
            source="seeded_demo",
            logged_at_utc=ist_time,
            note_en="Morning dose",
        )
        session.add(log)
        session.commit()
        log_id = log.id

    with Session(memory_engine) as session:
        loaded = session.get(DoseLog, log_id)
        assert loaded is not None
        assert loaded.logged_at_utc.tzinfo == timezone.utc
        assert loaded.logged_at_utc == datetime(2026, 11, 30, 2, 40, 0, tzinfo=timezone.utc)


def test_foreign_key_enforcement_prevents_orphan_logs(memory_engine) -> None:
    with Session(memory_engine) as session:
        orphan_alert = AlertEvent(
            patient_id="missing-patient",
            severity="critical",
            alert_type="vital_red_flag",
            summary_en="SpO2 dropped",
            patient_message="Use oxygen",
        )
        session.add(orphan_alert)
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

    with Session(memory_engine) as session:
        patient, _, med, _ = _seed_patient_and_plan(session)
        orphan_dose = DoseLog(
            patient_id=patient.id,
            medication_rule_id="missing-med",
            slot="morning",
            status="taken",
            source="voice",
            note_en="Orphan test",
        )
        session.add(orphan_dose)
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Prevent deleting patient when child care plan / med exists
        session.delete(patient)
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()


def test_only_one_active_care_plan_per_patient(memory_engine) -> None:
    with Session(memory_engine) as session:
        patient, _, _, _ = _seed_patient_and_plan(session)

        inactive_plan = CarePlan(
            patient_id=patient.id,
            discharge_date="2026-10-01",
            hospital_note_summary="Older archived discharge plan.",
            source_type="uploaded_discharge",
            is_active=False,
            red_flag_symptoms=[],
        )
        session.add(inactive_plan)
        session.commit()

        second_active = CarePlan(
            patient_id=patient.id,
            discharge_date="2026-11-30",
            hospital_note_summary="Duplicate active plan.",
            source_type="uploaded_discharge",
            is_active=True,
            red_flag_symptoms=[],
        )
        session.add(second_active)
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()


def test_enum_bounds_and_db_check_constraints(memory_engine) -> None:
    # ORM-level rejection
    with pytest.raises(ValueError, match="preferred_language"):
        Patient(
            display_name="Test",
            age=60,
            preferred_language="klingon",
            caregiver_name="Son",
            caregiver_phone_masked="******1111",
            condition_summary="Stable",
        )

    with pytest.raises(ValueError, match="min_interval_hours"):
        MedicationRule(
            care_plan_id="cp-1",
            drug_name="Telma",
            generic_name="Telmisartan",
            aliases=[],
            visual_description="Blue strip",
            dose_slots=["morning"],
            food_instruction="after_meal",
            min_interval_hours=0.0,
            dosage_text="1 tab",
            purpose_simple="BP",
        )

    with pytest.raises(ValueError, match="Duplicate dose slot"):
        MedicationRule(
            care_plan_id="cp-1",
            drug_name="Telma",
            generic_name="Telmisartan",
            aliases=[],
            visual_description="Blue strip",
            dose_slots=["morning", "morning"],
            food_instruction="after_meal",
            min_interval_hours=12.0,
            dosage_text="1 tab",
            purpose_simple="BP",
        )

    # DB-level CHECK constraint rejection via bound parameters
    with Session(memory_engine) as session:
        patient, _, med, _ = _seed_patient_and_plan(session)
        with pytest.raises(IntegrityError):
            session.execute(
                text(
                    """
                    INSERT INTO dose_logs
                    (id, patient_id, medication_rule_id, slot, status, source, logged_at_utc, note_en)
                    VALUES (:id, :pid, :mid, :slot, :status, :source, :ts, :note)
                    """
                ),
                {
                    "id": "bad-sql-row",
                    "pid": patient.id,
                    "mid": med.id,
                    "slot": "midnight",
                    "status": "taken",
                    "source": "voice",
                    "ts": "2026-11-30 10:00:00",
                    "note": "bypass test",
                },
            )
            session.commit()
        session.rollback()


def test_privacy_and_audit_log_safeguards() -> None:
    with pytest.raises(ValidationError):
        PatientCreate(
            display_name="Ramesh",
            age=68,
            preferred_language="hinglish",
            caregiver_name="Amit",
            caregiver_phone_masked="9876543210",
            condition_summary="Stable",
        )

    with pytest.raises(ValidationError):
        PatientCreate(
            display_name="   ",
            age=68,
            preferred_language="hinglish",
            caregiver_name="Amit",
            caregiver_phone_masked="+91-******4321",
            condition_summary="Stable",
        )

    with pytest.raises(ValueError, match="raw audio"):
        VoiceAuditLog(
            patient_id="p1",
            detected_language="hinglish",
            raw_transcript="data:audio/webm;base64,GkXfo59ChoEBQveBAULygQRC84EIQoKEd2VibQ==",
            extracted_intent_json={},
            rule_verdict_code="EMPTY_AUDIO",
            latency_ms=100,
            stt_provider="groq",
            tts_provider="sarvam",
        )

    with pytest.raises(ValueError, match="Aadhaar or phone"):
        VoiceAuditLog(
            patient_id="p1",
            detected_language="hinglish",
            raw_transcript="Mera Aadhaar 1234 5678 9012 hai",
            extracted_intent_json={},
            rule_verdict_code="UNKNOWN",
            latency_ms=100,
            stt_provider="groq",
            tts_provider="sarvam",
        )

    with pytest.raises(ValueError, match="Aadhaar or phone"):
        VoiceAuditLog(
            patient_id="p1",
            detected_language="hinglish",
            raw_transcript="Mere bete ko 9876543210 pe call karo",
            extracted_intent_json={},
            rule_verdict_code="UNKNOWN",
            latency_ms=100,
            stt_provider="groq",
            tts_provider="sarvam",
        )

    # Empty audio transcript & medical readings MUST be permitted
    empty_audit = VoiceAuditLog(
        patient_id="p1",
        detected_language="unknown",
        raw_transcript="",
        extracted_intent_json={},
        rule_verdict_code="NO_SPEECH",
        latency_ms=95,
        stt_provider="groq_whisper",
        tts_provider="edge_tts",
    )
    assert empty_audit.raw_transcript == ""

    vitals_audit = VoiceAuditLog(
        patient_id="p1",
        detected_language="hinglish",
        raw_transcript="BP 165/100 hai, sugar 260 aur SpO2 89 dikha raha hai",
        extracted_intent_json={"spo2": 89},
        rule_verdict_code="VITAL_RED_FLAG",
        latency_ms=350,
        stt_provider="groq_whisper",
        tts_provider="sarvam_bulbul",
    )
    assert "SpO2 89" in vitals_audit.raw_transcript


def test_pydantic_create_and_read_schema_roundtrip(memory_engine) -> None:
    p_in = PatientCreate(
        id=None,
        display_name="  Sita Devi  ",
        age=72,
        preferred_language="hindi",
        caregiver_name="Priya",
        caregiver_phone_masked="******9876",
        condition_summary="Post-Knee Surgery",
    )
    p_orm = Patient.model_validate(p_in)
    assert p_orm.id
    assert p_orm.display_name == "Sita Devi"

    cp_in = CarePlanCreate(
        patient_id=p_orm.id,
        discharge_date="2026-11-28",
        hospital_note_summary="Take Dolo if pain.",
        source_type="uploaded_discharge",
        red_flag_symptoms=["high fever"],
    )
    cp_orm = CarePlan.model_validate(cp_in)

    med_in = MedicationRuleCreate(
        care_plan_id=cp_orm.id,
        drug_name="Dolo 650",
        generic_name="Paracetamol",
        aliases=["dolo", "bukhar ki goli"],
        visual_description="White tablet strip",
        dose_slots=["morning", "night"],
        food_instruction="after_meal",
        min_interval_hours=6.0,
        dosage_text="1 tablet",
        purpose_simple="Fever / Pain",
    )
    med_orm = MedicationRule.model_validate(med_in)

    dev_in = DeviceRuleCreate(
        care_plan_id=cp_orm.id,
        device_name="BP Monitor",
        aliases=["bp machine"],
        normal_range_text="BP < 140/90",
        warning_threshold={"systolic_gte": 140},
        critical_threshold={"systolic_gte": 160},
        action_instruction_en="Rest 15 minutes and recheck.",
        action_instruction_hinglish="15 minute aaram karke dobara check karein.",
    )
    dev_orm = DeviceRule.model_validate(dev_in)

    dose_in = DoseLogCreate(
        patient_id=p_orm.id,
        medication_rule_id=med_orm.id,
        slot="morning",
        status="taken",
        source="manual_caregiver",
    )
    dose_orm = DoseLog.model_validate(dose_in)

    alert_in = AlertEventCreate(
        patient_id=p_orm.id,
        severity="info",
        alert_type="dose_taken",
        summary_en="Dolo 650 taken",
        patient_message="Dawai note kar li hai.",
    )
    alert_orm = AlertEvent.model_validate(alert_in)

    audit_in = VoiceAuditLogCreate(
        patient_id=p_orm.id,
        detected_language="hindi",
        raw_transcript="Dolo le li",
        extracted_intent_json={"intent": "mark_taken"},
        rule_verdict_code="DOSE_LOGGED",
        latency_ms=210,
        stt_provider="groq_whisper",
        tts_provider="sarvam_bulbul",
    )
    audit_orm = VoiceAuditLog.model_validate(audit_in)

    with Session(memory_engine) as session:
        session.add_all([p_orm, cp_orm, med_orm, dev_orm, dose_orm, alert_orm, audit_orm])
        session.commit()
        for obj in (p_orm, cp_orm, med_orm, dev_orm, dose_orm, alert_orm, audit_orm):
            session.refresh(obj)

        assert PatientRead.model_validate(p_orm).id == p_orm.id
        assert CarePlanRead.model_validate(cp_orm).patient_id == p_orm.id
        assert MedicationRuleRead.model_validate(med_orm).dose_slots == ["morning", "night"]
        assert DeviceRuleRead.model_validate(dev_orm).device_name == "BP Monitor"
        assert DoseLogRead.model_validate(dose_orm).note_en == ""
        assert AlertEventRead.model_validate(alert_orm).whatsapp_dispatched is False
        assert VoiceAuditLogRead.model_validate(audit_orm).latency_ms == 210


def test_settings_database_url_and_get_session(tmp_path: Path, monkeypatch) -> None:
    db_file = tmp_path / "env_configured.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    reset_engine()

    try:
        engine = init_db()
        assert str(db_file) in str(engine.url)
        gen = get_session()
        session = next(gen)
        try:
            assert session.exec(select(Patient)).all() == []
        finally:
            gen.close()
        assert db_file.exists()
    finally:
        reset_engine()


def test_postgresql_ddl_compilation_compatibility() -> None:
    pg_dialect = postgresql.dialect()
    compiled_tables = [
        str(CreateTable(table).compile(dialect=pg_dialect))
        for table in SQLModel.metadata.sorted_tables
    ]
    compiled_indexes = [
        str(CreateIndex(index).compile(dialect=pg_dialect))
        for table in SQLModel.metadata.sorted_tables
        for index in table.indexes
    ]

    joined_ddl = "\n".join(compiled_tables + compiled_indexes)
    assert "TIMESTAMP WITH TIME ZONE" in joined_ddl
    assert "CREATE UNIQUE INDEX uq_one_active_care_plan_per_patient" in joined_ddl
    assert "WHERE is_active = true" in joined_ddl
    assert "AUTOINCREMENT" not in joined_ddl
