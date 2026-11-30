"""Tests for Database Feature 3: Repository Queries, Dose-Window Ledger & Transactions."""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from sqlmodel import Session, select

from app.db import (
    DEMO_CARE_PLAN_ID,
    DEMO_PATIENT_ID,
    AlertEvent,
    AlertSeverity,
    AlertType,
    CarePlan,
    CarePlanCreate,
    DeviceRuleCreate,
    DoseLog,
    DoseSlot,
    DoseSource,
    DoseStatus,
    MedicationRule,
    MedicationRuleCreate,
    Patient,
    VoiceAuditLog,
    VoiceAuditLogCreate,
    create_db_engine,
    current_ist_slot,
    get_active_care_plan,
    get_dashboard_snapshot,
    get_recent_taken_dose,
    get_today_schedule_status,
    init_db,
    ist_today_bounds,
    list_alert_events,
    record_dose_decision,
    replace_active_care_plan,
    seed_demo_patient,
)

IST = ZoneInfo("Asia/Kolkata")


@pytest.fixture()
def session():
    engine = create_db_engine("sqlite:///:memory:")
    init_db(engine)
    with Session(engine) as db_session:
        yield db_session
    engine.dispose()


def test_ist_today_bounds_and_slot_boundaries() -> None:
    cases = [
        (datetime(2026, 11, 30, 0, 1, tzinfo=IST), DoseSlot.NIGHT),
        (datetime(2026, 11, 30, 4, 59, tzinfo=IST), DoseSlot.NIGHT),
        (datetime(2026, 11, 30, 5, 0, tzinfo=IST), DoseSlot.MORNING),
        (datetime(2026, 11, 30, 11, 59, tzinfo=IST), DoseSlot.MORNING),
        (datetime(2026, 11, 30, 12, 0, tzinfo=IST), DoseSlot.AFTERNOON),
        (datetime(2026, 11, 30, 16, 59, tzinfo=IST), DoseSlot.AFTERNOON),
        (datetime(2026, 11, 30, 17, 0, tzinfo=IST), DoseSlot.NIGHT),
        (datetime(2026, 11, 30, 23, 59, tzinfo=IST), DoseSlot.NIGHT),
    ]
    for ist_dt, expected_slot in cases:
        assert current_ist_slot(ist_dt.astimezone(timezone.utc)) == expected_slot

    before_midnight_utc = datetime(2026, 11, 30, 23, 59, tzinfo=IST).astimezone(timezone.utc)
    after_midnight_utc = datetime(2026, 12, 1, 0, 1, tzinfo=IST).astimezone(timezone.utc)

    start1, end1 = ist_today_bounds(before_midnight_utc)
    start2, end2 = ist_today_bounds(after_midnight_utc)

    assert start1 == datetime(2026, 11, 29, 18, 30, tzinfo=timezone.utc)
    assert end1 == datetime(2026, 11, 30, 18, 30, tzinfo=timezone.utc)
    assert start2 == end1
    assert end2 == datetime(2026, 12, 1, 18, 30, tzinfo=timezone.utc)


def test_cross_midnight_recent_dose_lockout_and_schedule_status(session: Session) -> None:
    day1_ref = datetime(2026, 11, 30, 14, 55, tzinfo=IST).astimezone(timezone.utc)
    seed_demo_patient(session, reference_utc=day1_ref)

    # At 2:55 PM IST on Day 1: Telma-H taken (8:10 AM), Ecosprin due_now, Glycomet/Dolo upcoming
    schedule_afternoon = get_today_schedule_status(
        session, DEMO_PATIENT_ID, reference_utc=day1_ref
    )
    by_name = {item.medication.drug_name: item for item in schedule_afternoon}
    assert by_name["Telma-H 40mg"].status == "taken"
    assert by_name["Telma-H 40mg"].taken_at_ist_label == "08:10 AM IST"
    assert by_name["Ecosprin 75mg"].status == "due_now"
    assert by_name["Glycomet-GP 1"].status == "upcoming"
    assert by_name["Dolo 650mg"].status == "upcoming"

    # Log Glycomet-GP 1 (min_interval_hours=18.0) at 11:30 PM IST on Nov 30
    night_taken_utc = datetime(2026, 11, 30, 23, 30, tzinfo=IST).astimezone(timezone.utc)
    record_dose_decision(
        session,
        patient_id=DEMO_PATIENT_ID,
        medication_rule_id="med-ramesh-glycomet-gp1",
        slot=DoseSlot.NIGHT,
        status=DoseStatus.TAKEN,
        source=DoseSource.VOICE,
        note_en="Glycomet-GP 1 taken at 11:30 PM IST",
        logged_at_utc=night_taken_utc,
    )

    # Check at 12:15 AM IST on Dec 1 (45 mins later, across midnight!)
    after_midnight_utc = datetime(2026, 12, 1, 0, 15, tzinfo=IST).astimezone(timezone.utc)
    recent_glycomet = get_recent_taken_dose(
        session,
        DEMO_PATIENT_ID,
        "med-ramesh-glycomet-gp1",
        18.0,
        reference_utc=after_midnight_utc,
    )
    assert recent_glycomet is not None
    assert recent_glycomet.logged_at_utc == night_taken_utc

    predawn_schedule = {
        item.medication.drug_name: item
        for item in get_today_schedule_status(
            session, DEMO_PATIENT_ID, reference_utc=after_midnight_utc
        )
    }
    assert predawn_schedule["Glycomet-GP 1"].status == "taken"
    assert predawn_schedule["Telma-H 40mg"].status == "taken"  # 16h05m < 20h interval
    # Un-taken Ecosprin at 12:15 AM pre-dawn must be upcoming, NOT due_now!
    assert predawn_schedule["Ecosprin 75mg"].status == "upcoming"

    # After 18+ hours (6:00 PM IST Dec 1), Glycomet lockout expires and becomes due_now again
    evening_day2_utc = datetime(2026, 12, 1, 18, 0, tzinfo=IST).astimezone(timezone.utc)
    assert (
        get_recent_taken_dose(
            session,
            DEMO_PATIENT_ID,
            "med-ramesh-glycomet-gp1",
            18.0,
            reference_utc=evening_day2_utc,
        )
        is None
    )
    evening_schedule = {
        item.medication.drug_name: item
        for item in get_today_schedule_status(
            session, DEMO_PATIENT_ID, reference_utc=evening_day2_utc
        )
    }
    assert evening_schedule["Glycomet-GP 1"].status == "due_now"


def test_twice_daily_medication_schedule_transitions(session: Session) -> None:
    day_utc = datetime(2026, 11, 30, 8, 10, tzinfo=IST).astimezone(timezone.utc)
    seed_demo_patient(session, reference_utc=day_utc)

    twice_med = MedicationRule(
        id="med-twice-daily",
        care_plan_id=DEMO_CARE_PLAN_ID,
        drug_name="Pan-D",
        generic_name="Pantoprazole",
        aliases=["pan d"],
        visual_description="Capsule strip",
        dose_slots=["morning", "night"],
        food_instruction="before_meal",
        min_interval_hours=10.0,
        dosage_text="1 capsule",
        purpose_simple="Acidity",
    )
    session.add(twice_med)
    session.commit()

    record_dose_decision(
        session,
        patient_id=DEMO_PATIENT_ID,
        medication_rule_id="med-twice-daily",
        slot=DoseSlot.MORNING,
        status=DoseStatus.TAKEN,
        source=DoseSource.VOICE,
        note_en="Morning Pan-D",
        logged_at_utc=day_utc,
    )

    night_utc = datetime(2026, 11, 30, 20, 0, tzinfo=IST).astimezone(timezone.utc)  # +11h50m > 10h
    schedule = {
        item.medication.drug_name: item
        for item in get_today_schedule_status(session, DEMO_PATIENT_ID, reference_utc=night_utc)
    }
    assert schedule["Pan-D"].status == "due_now"


def test_record_dose_decision_double_tap_guard_and_atomic_rollback(session: Session) -> None:
    afternoon_utc = datetime(2026, 11, 30, 14, 55, tzinfo=IST).astimezone(timezone.utc)
    seed_demo_patient(session, reference_utc=afternoon_utc)

    # Attempt to record Telma-H as 'taken' again within 20h -> deterministically overridden!
    decision = record_dose_decision(
        session,
        patient_id=DEMO_PATIENT_ID,
        medication_rule_id="med-ramesh-telma-h",
        slot=DoseSlot.AFTERNOON,
        status=DoseStatus.TAKEN,
        source=DoseSource.VOICE,
        logged_at_utc=afternoon_utc,
        voice_audit=VoiceAuditLogCreate(
            patient_id=DEMO_PATIENT_ID,
            detected_language="hinglish",
            raw_transcript="Yeh neeli goli abhi kha lu?",
            extracted_intent_json={"intent": "take_dose", "medicine": "Telma-H 40mg"},
            rule_verdict_code="BLOCK_DOUBLE_DOSE",
            latency_ms=280,
            stt_provider="groq_whisper",
            tts_provider="sarvam_bulbul",
        ),
    )
    assert decision.was_double_dose_blocked is True
    assert decision.dose_log is not None
    assert decision.dose_log.status == DoseStatus.BLOCKED_DOUBLE_DOSE.value
    assert decision.alert_event is not None
    assert decision.alert_event.alert_type == AlertType.DOUBLE_DOSE_BLOCKED.value
    assert decision.voice_audit_log is not None

    # Verify rollback on mid-transaction failure leaves zero partial writes!
    before_logs = len(session.exec(select(DoseLog)).all())
    before_alerts = len(session.exec(select(AlertEvent)).all())
    before_audits = len(session.exec(select(VoiceAuditLog)).all())

    with pytest.raises(ValueError, match="voice_audit.patient_id"):
        record_dose_decision(
            session,
            patient_id=DEMO_PATIENT_ID,
            medication_rule_id="med-ramesh-ecosprin-75",
            slot=DoseSlot.AFTERNOON,
            status=DoseStatus.TAKEN,
            source=DoseSource.VOICE,
            note_en="Ecosprin taken",
            logged_at_utc=afternoon_utc,
            alert_severity=AlertSeverity.INFO,
            alert_type=AlertType.DOSE_TAKEN,
            alert_summary_en="Ecosprin taken",
            alert_patient_message="Ecosprin note kar li hai.",
            voice_audit=VoiceAuditLogCreate(
                patient_id="different-patient-causes-failure",
                detected_language="hinglish",
                raw_transcript="Ecosprin le li",
                extracted_intent_json={},
                rule_verdict_code="DOSE_LOGGED",
                latency_ms=100,
                stt_provider="groq",
                tts_provider="edge",
            ),
        )

    assert len(session.exec(select(DoseLog)).all()) == before_logs
    assert len(session.exec(select(AlertEvent)).all()) == before_alerts
    assert len(session.exec(select(VoiceAuditLog)).all()) == before_audits

    # Cross-patient / unknown drug isolation guard
    other_patient = Patient(
        id="other-patient",
        display_name="Other",
        age=60,
        preferred_language="english",
        caregiver_name="Care",
        caregiver_phone_masked="******1234",
        condition_summary="Stable",
    )
    session.add(other_patient)
    session.commit()
    with pytest.raises(ValueError, match="does not belong to active care plan"):
        record_dose_decision(
            session,
            patient_id="other-patient",
            medication_rule_id="med-ramesh-telma-h",
            slot=DoseSlot.MORNING,
            status=DoseStatus.TAKEN,
        )


def test_dashboard_snapshot_and_alert_limit_bounds(session: Session) -> None:
    afternoon_utc = datetime(2026, 11, 30, 14, 55, tzinfo=IST).astimezone(timezone.utc)
    seed_demo_patient(session, reference_utc=afternoon_utc)

    # Record a blocked dose + a vital red flag (no medication_rule_id)
    record_dose_decision(
        session,
        patient_id=DEMO_PATIENT_ID,
        medication_rule_id="med-ramesh-telma-h",
        slot=DoseSlot.AFTERNOON,
        status=DoseStatus.BLOCKED_DOUBLE_DOSE,
        logged_at_utc=afternoon_utc,
    )
    record_dose_decision(
        session,
        patient_id=DEMO_PATIENT_ID,
        logged_at_utc=afternoon_utc + timedelta(minutes=5),
        alert_severity=AlertSeverity.CRITICAL,
        alert_type=AlertType.VITAL_RED_FLAG,
        alert_summary_en="SpO2 89% Critical Red Flag",
        alert_patient_message="Oxygen concentrator 3 LPM par lagayein!",
        voice_audit=VoiceAuditLogCreate(
            patient_id=DEMO_PATIENT_ID,
            detected_language="hinglish",
            raw_transcript="Saans phool rahi hai, oxygen meter 89 dikha raha hai",
            extracted_intent_json={"vital_type": "spo2", "vital_value": 89},
            rule_verdict_code="VITAL_RED_FLAG",
            latency_ms=340,
            stt_provider="groq_whisper",
            tts_provider="sarvam_bulbul",
        ),
    )

    snapshot = get_dashboard_snapshot(session, DEMO_PATIENT_ID, reference_utc=afternoon_utc)
    assert snapshot is not None
    assert snapshot.patient.caregiver_phone_masked == "******4321"
    assert snapshot.active_care_plan is not None
    assert snapshot.current_ist_slot == DoseSlot.AFTERNOON
    assert len(snapshot.medication_schedule) == 4
    telma_sched = next(
        item for item in snapshot.medication_schedule if item.medication.drug_name == "Telma-H 40mg"
    )
    assert telma_sched.status == "taken"
    assert telma_sched.blocked_attempt_count == 1
    assert len(snapshot.device_rules) == 3
    assert len(snapshot.alerts) == 2
    assert snapshot.alerts[0].alert_type == AlertType.VITAL_RED_FLAG
    assert snapshot.latest_voice_audit is not None
    assert snapshot.latest_voice_audit.rule_verdict_code == "VITAL_RED_FLAG"

    assert get_dashboard_snapshot(session, "non-existent") is None
    with pytest.raises(ValueError, match="between 1 and 100"):
        list_alert_events(session, DEMO_PATIENT_ID, limit=101)
    with pytest.raises(ValueError, match="between 1 and 100"):
        list_alert_events(session, DEMO_PATIENT_ID, limit=0)


def test_replace_active_care_plan_transactional_and_rollback(session: Session) -> None:
    seed_demo_patient(session)

    new_plan = replace_active_care_plan(
        session,
        patient_id=DEMO_PATIENT_ID,
        care_plan_in=CarePlanCreate(
            id="plan-uploaded-new",
            patient_id=DEMO_PATIENT_ID,
            discharge_date="2026-11-30",
            hospital_note_summary="Updated cardiology plan.",
            source_type="uploaded_discharge",
            red_flag_symptoms=["chest pain"],
        ),
        medications_in=[
            MedicationRuleCreate(
                id="med-new-atorva",
                care_plan_id="placeholder",
                drug_name="Atorva 20mg",
                generic_name="Atorvastatin",
                aliases=["cholesterol ki goli"],
                visual_description="Pink strip",
                dose_slots=["night"],
                food_instruction="bedtime",
                min_interval_hours=20.0,
                dosage_text="1 tablet",
                purpose_simple="Cholesterol",
            )
        ],
        devices_in=[
            DeviceRuleCreate(
                id="dev-new-bp",
                care_plan_id="placeholder",
                device_name="BP Monitor",
                aliases=["bp machine"],
                normal_range_text="BP < 140/90",
                warning_threshold={"systolic_gte": 140},
                critical_threshold={"systolic_gte": 160},
                action_instruction_en="Rest and recheck.",
                action_instruction_hinglish="Aaram karke dobara check karein.",
            )
        ],
    )

    assert new_plan.id == "plan-uploaded-new"
    assert new_plan.is_active is True
    assert len(new_plan.medication_rules) == 1
    assert new_plan.medication_rules[0].drug_name == "Atorva 20mg"
    assert len(new_plan.device_rules) == 1
    old_plan = session.get(CarePlan, DEMO_CARE_PLAN_ID)
    assert old_plan is not None and old_plan.is_active is False

    # Failed replacement (DB PK collision) must roll back without deactivating plan-uploaded-new!
    session.expunge_all()
    with pytest.raises(Exception):
        replace_active_care_plan(
            session,
            patient_id=DEMO_PATIENT_ID,
            care_plan_in=CarePlanCreate(
                id="plan-broken",
                patient_id=DEMO_PATIENT_ID,
                discharge_date="2026-12-01",
                hospital_note_summary="Broken plan.",
                source_type="uploaded_discharge",
            ),
            medications_in=[
                MedicationRuleCreate(
                    id="med-new-atorva",  # collides with existing PK!
                    care_plan_id="placeholder",
                    drug_name="Dup",
                    generic_name="Dup",
                    aliases=[],
                    visual_description="White",
                    dose_slots=["morning"],
                    food_instruction="anytime",
                    min_interval_hours=12.0,
                    dosage_text="1 tab",
                    purpose_simple="Dup",
                )
            ],
        )

    active_after_fail = get_active_care_plan(session, DEMO_PATIENT_ID)
    assert active_after_fail is not None
    assert active_after_fail.id == "plan-uploaded-new"
    assert session.get(CarePlan, "plan-broken") is None
