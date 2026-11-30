"""Tests for Database Feature 2: Demo Patient Seeder, IST Reset & Multilingual Lexicon."""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from sqlmodel import Session, select

from app.db import (
    DEMO_CARE_PLAN_ID,
    DEMO_PATIENT_ID,
    AlertEvent,
    CarePlan,
    DeviceRule,
    DoseLog,
    MedicationRule,
    Patient,
    VoiceAuditLog,
    create_db_engine,
    init_db,
    match_device,
    match_medication,
    match_red_flag_symptoms,
    normalize_asr_text,
    reset_demo_patient,
    resolve_medication_mention,
    seed_demo_patient,
    today_ist_at_utc,
)

IST = ZoneInfo("Asia/Kolkata")


@pytest.fixture()
def session():
    engine = create_db_engine("sqlite:///:memory:")
    init_db(engine)
    with Session(engine) as db_session:
        yield db_session
    engine.dispose()


def test_seed_demo_patient_is_idempotent_and_complete(session: Session) -> None:
    p1 = seed_demo_patient(session)
    p2 = seed_demo_patient(session)

    assert p1.id == DEMO_PATIENT_ID
    assert p2.id == DEMO_PATIENT_ID
    assert p1.display_name == "Ramesh Sharma"
    assert p1.age == 68
    assert p1.caregiver_phone_masked == "******4321"

    patients = session.exec(select(Patient)).all()
    plans = session.exec(select(CarePlan)).all()
    meds = session.exec(select(MedicationRule)).all()
    devices = session.exec(select(DeviceRule)).all()
    logs = session.exec(select(DoseLog)).all()

    assert len(patients) == 1
    assert len(plans) == 1
    assert plans[0].id == DEMO_CARE_PLAN_ID
    assert plans[0].is_active is True
    assert len(meds) == 4
    assert {m.drug_name for m in meds} == {
        "Telma-H 40mg",
        "Ecosprin 75mg",
        "Glycomet-GP 1",
        "Dolo 650mg",
    }
    dolo = next(m for m in meds if m.drug_name == "Dolo 650mg")
    assert dolo.dose_slots == ["sos"]
    assert dolo.min_interval_hours == 6.0

    assert len(devices) == 3
    assert {d.device_name for d in devices} == {
        "Pulse Oximeter / Oxygen Concentrator",
        "BP Monitor",
        "Glucometer",
    }

    assert len(logs) == 1
    assert logs[0].medication_rule_id == "med-ramesh-telma-h"
    assert logs[0].slot == "morning"
    assert logs[0].status == "taken"
    assert logs[0].source == "seeded_demo"


def test_today_ist_at_utc_handles_ist_midnight_boundary() -> None:
    # 2026-11-30 20:00 UTC == 2026-12-01 01:30 IST (already Dec 1 in India!)
    late_utc = datetime(2026, 11, 30, 20, 0, 0, tzinfo=timezone.utc)
    morning_utc = today_ist_at_utc(8, 10, reference_utc=late_utc)

    assert morning_utc.tzinfo == timezone.utc
    morning_ist = morning_utc.astimezone(IST)
    assert (morning_ist.year, morning_ist.month, morning_ist.day) == (2026, 12, 1)
    assert (morning_ist.hour, morning_ist.minute) == (8, 10)
    # 08:10 IST == 02:40 UTC
    assert morning_utc == datetime(2026, 12, 1, 2, 40, 0, tzinfo=timezone.utc)


def test_reset_demo_patient_clears_demo_logs_only_and_preserves_custom_patients(
    session: Session,
) -> None:
    seed_demo_patient(session)

    # Extra activity on demo patient
    session.add(
        DoseLog(
            patient_id=DEMO_PATIENT_ID,
            medication_rule_id="med-ramesh-dolo-650",
            slot="sos",
            status="taken",
            source="voice",
            note_en="Took Dolo for headache",
        )
    )
    session.add(
        AlertEvent(
            patient_id=DEMO_PATIENT_ID,
            severity="critical",
            alert_type="vital_red_flag",
            summary_en="SpO2 89%",
            patient_message="Use oxygen 3 LPM",
        )
    )
    session.add(
        VoiceAuditLog(
            patient_id=DEMO_PATIENT_ID,
            detected_language="hinglish",
            raw_transcript="Oxygen meter 89 dikha raha hai",
            extracted_intent_json={"spo2": 89},
            rule_verdict_code="VITAL_RED_FLAG",
            latency_ms=300,
            stt_provider="groq",
            tts_provider="sarvam",
        )
    )

    # Separate custom uploaded patient & plan that reset MUST NEVER touch
    custom_patient = Patient(
        id="custom-sita-72",
        display_name="Sita Devi",
        age=72,
        preferred_language="hindi",
        caregiver_name="Priya",
        caregiver_phone_masked="******9876",
        condition_summary="Post-Knee Surgery",
    )
    session.add(custom_patient)
    session.flush()
    custom_plan = CarePlan(
        id="plan-custom-sita",
        patient_id=custom_patient.id,
        discharge_date="2026-11-29",
        hospital_note_summary="Custom uploaded discharge plan.",
        source_type="uploaded_discharge",
        is_active=True,
        red_flag_symptoms=["high fever"],
    )
    session.add(custom_plan)
    session.flush()
    custom_med = MedicationRule(
        id="med-custom-pan-d",
        care_plan_id=custom_plan.id,
        drug_name="Pan-D",
        generic_name="Pantoprazole + Domperidone",
        aliases=["gas ki goli"],
        visual_description="Blue capsule strip",
        dose_slots=["morning"],
        food_instruction="before_meal",
        min_interval_hours=20.0,
        dosage_text="1 capsule",
        purpose_simple="Acidity",
    )
    session.add(custom_med)
    session.flush()
    session.add(
        DoseLog(
            patient_id=custom_patient.id,
            medication_rule_id=custom_med.id,
            slot="morning",
            status="taken",
            source="manual_caregiver",
            note_en="Custom patient dose",
        )
    )
    session.commit()

    ref_utc = datetime(2026, 11, 30, 10, 0, 0, tzinfo=timezone.utc)
    reset_demo_patient(session, reference_utc=ref_utc)

    demo_logs = session.exec(
        select(DoseLog).where(DoseLog.patient_id == DEMO_PATIENT_ID)
    ).all()
    demo_alerts = session.exec(
        select(AlertEvent).where(AlertEvent.patient_id == DEMO_PATIENT_ID)
    ).all()
    demo_audits = session.exec(
        select(VoiceAuditLog).where(VoiceAuditLog.patient_id == DEMO_PATIENT_ID)
    ).all()

    assert len(demo_logs) == 1
    assert demo_logs[0].medication_rule_id == "med-ramesh-telma-h"
    assert demo_logs[0].logged_at_utc == today_ist_at_utc(8, 10, reference_utc=ref_utc)
    assert demo_alerts == []
    assert demo_audits == []

    # Custom patient plan & logs are completely intact
    assert session.get(CarePlan, "plan-custom-sita") is not None
    assert session.get(CarePlan, "plan-custom-sita").is_active is True
    custom_logs = session.exec(
        select(DoseLog).where(DoseLog.patient_id == custom_patient.id)
    ).all()
    assert len(custom_logs) == 1


@pytest.mark.parametrize(
    ("query", "expected_drug"),
    [
        ("neeli goli", "Telma-H 40mg"),
        ("neeli wali", "Telma-H 40mg"),
        ("telma age", "Telma-H 40mg"),
        ("talma", "Telma-H 40mg"),
        ("bp ki dawai", "Telma-H 40mg"),
        ("Subah wali BP ki goli le li thi kya? Yeh neeli goli abhi kha lu?", "Telma-H 40mg"),
        ("ecospring", "Ecosprin 75mg"),
        ("khoon patla karne ki dawai", "Ecosprin 75mg"),
        ("sugar wali", "Glycomet-GP 1"),
        ("peeli goli", "Glycomet-GP 1"),
        ("metformine", "Glycomet-GP 1"),
        ("dolo che so pachas", "Dolo 650mg"),
        ("bukhar ki dawai", "Dolo 650mg"),
        ("नीली गोली", "Telma-H 40mg"),
        ("شوگر کی دوائی", "Glycomet-GP 1"),
    ],
)
def test_lexicon_resolves_messy_hinglish_urdu_hindi_mentions(
    session: Session, query: str, expected_drug: str
) -> None:
    seed_demo_patient(session)
    meds = session.exec(
        select(MedicationRule).where(MedicationRule.care_plan_id == DEMO_CARE_PLAN_ID)
    ).all()

    matched = match_medication(query, meds)
    assert matched is not None
    assert matched.drug_name == expected_drug


def test_lexicon_handles_self_correction_and_rejects_unknown_drugs(session: Session) -> None:
    seed_demo_patient(session)
    meds = session.exec(
        select(MedicationRule).where(MedicationRule.care_plan_id == DEMO_CARE_PLAN_ID)
    ).all()
    devices = session.exec(
        select(DeviceRule).where(DeviceRule.care_plan_id == DEMO_CARE_PLAN_ID)
    ).all()

    # Mid-sentence self-correction: later explicit mention wins
    corrected = resolve_medication_mention(
        "Telma-H 40mg nahi, mujhe Dolo 650 leni hai", meds
    )
    assert corrected is not None
    assert corrected.item.drug_name == "Dolo 650mg"

    corrected_slot = match_medication("Subah wali goli nahi, raat wali goli", meds)
    assert corrected_slot is not None
    assert corrected_slot.drug_name == "Glycomet-GP 1"

    # Anti-hallucination: unknown drugs & generic filler must NEVER match
    for unknown_query in (
        "",
        "   ",
        "koi bhi dawai de do",
        "goli",
        "Crocin kha lu kya?",
        "Amlodipine 5mg leni hai",
        "Azithromycin 500",
        "Atorvastatin",
    ):
        assert match_medication(unknown_query, meds) is None

    # Device resolution & red-flag symptoms
    assert match_device("saans ki machine 3 lpm", devices).device_name == (
        "Pulse Oximeter / Oxygen Concentrator"
    )
    assert match_device("sugar meter 260 dikha raha hai", devices).device_name == "Glucometer"
    assert match_device("bp machine 165/100", devices).device_name == "BP Monitor"

    assert "severe breathlessness" in match_red_flag_symptoms("Saans phool rahi hai")
    assert "chest pain" in match_red_flag_symptoms("Seene mein dard aur chakkar aa raha hai")
    assert "severe breathlessness" in match_red_flag_symptoms("سانس پھول رہی ہے")
    assert "telma h" in normalize_asr_text("Telma Age 40mg")


def test_four_slots_sos_persistence_and_reset_preserves_uploaded_demo_plan(
    session: Session,
) -> None:
    seed_demo_patient(session)

    # Verify 4-slot MedicationRule + DoseLog(slot="sos") persist cleanly
    all_slots_med = MedicationRule(
        care_plan_id=DEMO_CARE_PLAN_ID,
        drug_name="Multi-Slot Test",
        generic_name="Test Salt",
        aliases=[],
        visual_description="White strip",
        dose_slots=["morning", "afternoon", "night", "sos"],
        food_instruction="anytime",
        min_interval_hours=4.0,
        dosage_text="1 tab",
        purpose_simple="Test",
    )
    session.add(all_slots_med)
    session.flush()
    sos_log = DoseLog(
        patient_id=DEMO_PATIENT_ID,
        medication_rule_id="med-ramesh-dolo-650",
        slot="sos",
        status="taken",
        source="voice",
        note_en="SOS fever dose",
    )
    session.add(sos_log)

    # Simulate an uploaded CarePlan temporarily replacing the active plan on demo-ramesh-68
    demo_plan = session.get(CarePlan, DEMO_CARE_PLAN_ID)
    assert demo_plan is not None
    demo_plan.is_active = False
    session.add(demo_plan)
    session.flush()

    uploaded_plan = CarePlan(
        id="plan-uploaded-on-demo",
        patient_id=DEMO_PATIENT_ID,
        discharge_date="2026-11-30",
        hospital_note_summary="Uploaded override plan.",
        source_type="uploaded_discharge",
        is_active=True,
        red_flag_symptoms=[],
    )
    session.add(uploaded_plan)
    session.commit()

    reset_demo_patient(session)

    restored_demo = session.get(CarePlan, DEMO_CARE_PLAN_ID)
    preserved_uploaded = session.get(CarePlan, "plan-uploaded-on-demo")
    assert restored_demo is not None and restored_demo.is_active is True
    assert preserved_uploaded is not None and preserved_uploaded.is_active is False
