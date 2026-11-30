"""Tests for Backend Feature 3: Deterministic Safety Rules Engine (Zero Hallucination)."""

from datetime import datetime, timedelta, timezone
import sys
from zoneinfo import ZoneInfo

import pytest
from sqlmodel import Session, select

from app.db import (
    DEMO_PATIENT_ID,
    DoseLog,
    DoseSlot,
    DoseSource,
    DoseStatus,
    VitalReading,
    create_db_engine,
    get_active_care_plan,
    init_db,
    seed_demo_patient,
)
from app.schemas.safety import IntentExtraction, IntentKind, VerdictCode
from app.services import safety_engine
from app.services.safety_engine import evaluate_care_turn

IST = ZoneInfo("Asia/Kolkata")


def _ist_utc(hour: int, minute: int, day: int = 30) -> datetime:
    return datetime(2026, 11, day, hour, minute, tzinfo=IST).astimezone(timezone.utc)


@pytest.fixture()
def demo_state():
    engine = create_db_engine("sqlite:///:memory:")
    init_db(engine)
    ref_utc = _ist_utc(14, 55)
    with Session(engine) as session:
        seed_demo_patient(session, reference_utc=ref_utc)
        plan = get_active_care_plan(session, DEMO_PATIENT_ID)
        assert plan is not None
        # Materialize relationships and recent doses cleanly
        _ = list(plan.medication_rules)
        _ = list(plan.device_rules)
        doses = list(session.exec(select(DoseLog)).all())
        yield plan, doses
    engine.dispose()


def test_safety_engine_has_zero_llm_or_http_dependencies() -> None:
    module_source_globals = set(vars(safety_engine).keys())
    forbidden = {"httpx", "groq", "genai", "openai", "requests"}
    assert forbidden.isdisjoint(module_source_globals)
    assert "httpx" not in sys.modules or "httpx" not in safety_engine.__dict__


def test_double_dose_block_telma_h_and_history_check(demo_state) -> None:
    plan, doses = demo_state
    now_afternoon = _ist_utc(14, 55)

    # Hero demo moment: Telma-H taken at 08:10 AM IST, asked again at 02:55 PM IST -> BLOCK
    decision = evaluate_care_turn(
        IntentExtraction(
            intent=IntentKind.CHECK_DOSE,
            medication_query="neeli goli",
            language="hinglish",
            raw_utterance="Subah wali BP ki goli le li thi kya? Yeh neeli goli abhi kha lu?",
        ),
        plan,
        doses,
        now_afternoon,
    )
    assert decision.verdict_code == VerdictCode.BLOCK_DOUBLE_DOSE
    assert decision.is_safe is False
    assert decision.should_log_dose is False
    assert decision.should_log_blocked_attempt is True
    assert decision.escalate_caregiver is True
    assert decision.matched_med is not None
    assert decision.matched_med.drug_name == "Telma-H 40mg"
    assert decision.last_taken_ist_str == "08:10 AM"
    assert "Ecosprin 75mg" in decision.facts_for_composer["next_due_meds"]

    # History-only check returns DOSE_INFO_ALREADY_TAKEN (still blocks taking!)
    history_decision = evaluate_care_turn(
        IntentExtraction(
            intent=IntentKind.CHECK_HISTORY,
            medication_query="telma age",
            language="hinglish",
        ),
        plan,
        doses,
        now_afternoon,
    )
    assert history_decision.verdict_code == VerdictCode.DOSE_INFO_ALREADY_TAKEN
    assert history_decision.is_safe is False
    assert history_decision.should_log_dose is False
    assert history_decision.should_log_blocked_attempt is False


def test_allow_and_log_dose_and_sos_interval_lockout(demo_state) -> None:
    plan, doses = demo_state
    now_afternoon = _ist_utc(14, 55)

    # Asking about Ecosprin 75mg in afternoon -> safe to take, not auto-logged until confirm_take
    ask_ecosprin = evaluate_care_turn(
        IntentExtraction(
            intent=IntentKind.CHECK_DOSE,
            medication_query="ecospring",
            language="hinglish",
        ),
        plan,
        doses,
        now_afternoon,
    )
    assert ask_ecosprin.verdict_code == VerdictCode.ALLOW_AND_LOG_DOSE
    assert ask_ecosprin.is_safe is True
    assert ask_ecosprin.should_log_dose is False
    assert ask_ecosprin.matched_med is not None
    assert ask_ecosprin.matched_med.drug_name == "Ecosprin 75mg"

    # Confirming taking Ecosprin -> should_log_dose = True
    confirm_ecosprin = evaluate_care_turn(
        IntentExtraction(
            intent=IntentKind.CONFIRM_TAKE,
            medication_query="Ecosprin 75mg",
            language="english",
        ),
        plan,
        doses,
        now_afternoon,
    )
    assert confirm_ecosprin.verdict_code == VerdictCode.ALLOW_AND_LOG_DOSE
    assert confirm_ecosprin.is_safe is True
    assert confirm_ecosprin.should_log_dose is True

    # SOS drug Dolo 650mg: allowed first time, blocked within 6h min interval (3h later!)
    dolo_first = evaluate_care_turn(
        IntentExtraction(
            intent=IntentKind.CONFIRM_TAKE,
            medication_query="dolo che so pachas",
        ),
        plan,
        doses,
        now_afternoon,
    )
    assert dolo_first.verdict_code == VerdictCode.ALLOW_AND_LOG_DOSE
    assert dolo_first.should_log_dose is True

    doses_with_dolo = [
        *doses,
        DoseLog(
            patient_id=DEMO_PATIENT_ID,
            medication_rule_id="med-ramesh-dolo-650",
            slot=DoseSlot.SOS.value,
            status=DoseStatus.TAKEN.value,
            source=DoseSource.VOICE.value,
            logged_at_utc=now_afternoon,
            note_en="Dolo 650mg taken",
        ),
    ]
    dolo_repeat_3h = evaluate_care_turn(
        IntentExtraction(
            intent=IntentKind.CHECK_DOSE,
            medication_query="dolo",
        ),
        plan,
        doses_with_dolo,
        now_afternoon + timedelta(hours=3),
    )
    assert dolo_repeat_3h.verdict_code == VerdictCode.BLOCK_DOUBLE_DOSE
    assert dolo_repeat_3h.is_safe is False
    assert dolo_repeat_3h.should_log_blocked_attempt is True

    # After 6+ hours, Dolo SOS is eligible again
    dolo_after_7h = evaluate_care_turn(
        IntentExtraction(
            intent=IntentKind.CHECK_DOSE,
            medication_query="dolo",
        ),
        plan,
        doses_with_dolo,
        now_afternoon + timedelta(hours=7),
    )
    assert dolo_after_7h.verdict_code == VerdictCode.ALLOW_AND_LOG_DOSE


def test_wrong_time_slot_and_unknown_medication_refusal(demo_state) -> None:
    plan, doses = demo_state
    now_morning = _ist_utc(9, 0)

    # Asking for night-only Glycomet at 9:00 AM IST -> WARN_WRONG_TIME_SLOT
    wrong_slot = evaluate_care_turn(
        IntentExtraction(
            intent=IntentKind.CHECK_DOSE,
            medication_query="sugar wali",
        ),
        plan,
        doses,
        now_morning,
    )
    assert wrong_slot.verdict_code == VerdictCode.WARN_WRONG_TIME_SLOT
    assert wrong_slot.is_safe is False
    assert wrong_slot.should_log_dose is False
    assert wrong_slot.matched_med is not None
    assert wrong_slot.matched_med.drug_name == "Glycomet-GP 1"

    # Asking for Azithromycin (not in care plan) -> UNKNOWN_MEDICATION_REFUSE
    unknown_med = evaluate_care_turn(
        IntentExtraction(
            intent=IntentKind.CHECK_DOSE,
            medication_query="Azithromycin 500",
        ),
        plan,
        doses,
        _ist_utc(14, 55),
    )
    assert unknown_med.verdict_code == VerdictCode.UNKNOWN_MEDICATION_REFUSE
    assert unknown_med.is_safe is False
    assert unknown_med.should_log_dose is False
    assert unknown_med.escalate_caregiver is True
    assert unknown_med.matched_med is None


def test_vital_critical_warning_normal_and_partial_bp(demo_state) -> None:
    plan, doses = demo_state
    now_afternoon = _ist_utc(14, 55)

    # SpO2 89 -> Critical Red Flag
    spo2_crit = evaluate_care_turn(
        IntentExtraction(
            intent=IntentKind.REPORT_VITAL,
            vitals=VitalReading(spo2=89),
            raw_utterance="Saans phool rahi hai, oxygen meter 89 dikha raha hai",
        ),
        plan,
        doses,
        now_afternoon,
    )
    assert spo2_crit.verdict_code == VerdictCode.VITAL_CRITICAL_RED_FLAG
    assert spo2_crit.is_safe is False
    assert spo2_crit.escalate_caregiver is True
    assert spo2_crit.call_108 is True
    assert spo2_crit.device_instruction is not None
    assert "3 LPM" in spo2_crit.device_instruction

    # SpO2 91 -> Warning Device Guide
    spo2_warn = evaluate_care_turn(
        IntentExtraction(
            intent=IntentKind.REPORT_VITAL,
            vitals=VitalReading(spo2=91),
        ),
        plan,
        doses,
        now_afternoon,
    )
    assert spo2_warn.verdict_code == VerdictCode.VITAL_WARNING_DEVICE_GUIDE
    assert spo2_warn.is_safe is False
    assert spo2_warn.escalate_caregiver is True
    assert spo2_warn.call_108 is False
    assert "3 LPM" in (spo2_warn.device_instruction or "")

    # Sugar 62 -> Hypoglycemia Critical Red Flag
    sugar_low = evaluate_care_turn(
        IntentExtraction(
            intent=IntentKind.REPORT_VITAL,
            vitals=VitalReading(blood_sugar=62),
        ),
        plan,
        doses,
        now_afternoon,
    )
    assert sugar_low.verdict_code == VerdictCode.VITAL_CRITICAL_RED_FLAG
    assert sugar_low.call_108 is True
    assert "glucose" in (sugar_low.device_instruction or "").lower()

    # Partial BP (systolic only = 172, diastolic = None) -> Critical without TypeError
    partial_bp_crit = evaluate_care_turn(
        IntentExtraction(
            intent=IntentKind.REPORT_VITAL,
            vitals=VitalReading(bp_sys=172, bp_dia=None),
        ),
        plan,
        doses,
        now_afternoon,
    )
    assert partial_bp_crit.verdict_code == VerdictCode.VITAL_CRITICAL_RED_FLAG
    assert partial_bp_crit.call_108 is True

    # Normal BP & SpO2 -> VITAL_NORMAL
    normal_vitals = evaluate_care_turn(
        IntentExtraction(
            intent=IntentKind.REPORT_VITAL,
            vitals=VitalReading(spo2=97, bp_sys=120, bp_dia=80),
        ),
        plan,
        doses,
        now_afternoon,
    )
    assert normal_vitals.verdict_code == VerdictCode.VITAL_NORMAL
    assert normal_vitals.is_safe is True
    assert normal_vitals.escalate_caregiver is False


def test_combined_symptom_vital_medication_and_schedule_clarification(demo_state) -> None:
    plan, doses = demo_state
    now_afternoon = _ist_utc(14, 55)

    # Combined: medication + red-flag symptom ("chakkar") + warning vital (sugar 260)
    combined = evaluate_care_turn(
        IntentExtraction(
            intent=IntentKind.CHECK_DOSE,
            medication_query="BP ki goli",
            symptoms=["chakkar"],
            vitals=VitalReading(blood_sugar=260),
            raw_utterance="Subah wali BP ki goli kha li thi kya, abhi chakkar aa raha hai aur sugar 260 hai",
        ),
        plan,
        doses,
        now_afternoon,
    )
    assert combined.verdict_code == VerdictCode.VITAL_CRITICAL_RED_FLAG
    assert combined.call_108 is True
    assert combined.should_log_dose is False
    assert combined.facts_for_composer["secondary_med_name"] == "Telma-H 40mg"
    assert combined.facts_for_composer["secondary_med_already_taken"] is True
    assert combined.facts_for_composer["vitals"]["blood_sugar"] == 260

    # General schedule summary
    schedule = evaluate_care_turn(
        IntentExtraction(intent=IntentKind.ASK_SCHEDULE),
        plan,
        doses,
        now_afternoon,
    )
    assert schedule.verdict_code == VerdictCode.GENERAL_SCHEDULE_SUMMARY
    assert schedule.is_safe is True
    assert schedule.facts_for_composer["due_meds_now"] == ["Ecosprin 75mg"]
    assert schedule.facts_for_composer["taken_today"] == ["Telma-H 40mg"]

    # Ambiguous / unclear input -> NEED_CLARIFICATION
    unclear = evaluate_care_turn(
        IntentExtraction(intent=IntentKind.UNCERTAIN),
        plan,
        doses,
        now_afternoon,
    )
    assert unclear.verdict_code == VerdictCode.NEED_CLARIFICATION
    assert unclear.should_log_dose is False

    # Ambiguous pill question without drug name -> NEED_CLARIFICATION (never guess)
    no_drug_name = evaluate_care_turn(
        IntentExtraction(intent=IntentKind.CHECK_DOSE, medication_query=None),
        plan,
        doses,
        now_afternoon,
    )
    assert no_drug_name.verdict_code == VerdictCode.NEED_CLARIFICATION
    assert no_drug_name.should_log_dose is False

    # Missing care_plan still catches red flags first
    no_plan_crit = evaluate_care_turn(
        IntentExtraction(intent=IntentKind.REPORT_VITAL, vitals=VitalReading(spo2=86)),
        None,
        [],
        now_afternoon,
    )
    assert no_plan_crit.verdict_code == VerdictCode.VITAL_CRITICAL_RED_FLAG
