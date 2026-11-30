"""Idempotent realistic Indian demo patient seeder and reset helper."""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlmodel import Session, delete, select

from app.db.models import (
    AlertEvent,
    CarePlan,
    DeviceRule,
    DoseLog,
    MedicationRule,
    Patient,
    VoiceAuditLog,
)

IST = ZoneInfo("Asia/Kolkata")
DEMO_PATIENT_ID = "demo-ramesh-68"
DEMO_CARE_PLAN_ID = "plan-ramesh-68-demo"

_DEMO_MED_SPECS: tuple[dict, ...] = (
    {
        "id": "med-ramesh-telma-h",
        "drug_name": "Telma-H 40mg",
        "generic_name": "Telmisartan + Hydrochlorothiazide",
        "aliases": [
            "telma",
            "telma h",
            "bp ki goli",
            "blood pressure pill",
            "neeli goli",
            "blue strip",
            "subah wali goli",
        ],
        "visual_description": 'Blue-and-white blister strip ("neeli goli")',
        "dose_slots": ["morning"],
        "food_instruction": "after_meal",
        "min_interval_hours": 20.0,
        "dosage_text": "1 tablet",
        "purpose_simple": "Blood Pressure",
    },
    {
        "id": "med-ramesh-ecosprin-75",
        "drug_name": "Ecosprin 75mg",
        "generic_name": "Aspirin",
        "aliases": [
            "ecosprin",
            "aspirin",
            "khoon patla karne ki goli",
            "heart pill",
            "dopahar wali goli",
            "safed choti goli",
        ],
        "visual_description": "White small strip",
        "dose_slots": ["afternoon"],
        "food_instruction": "after_meal",
        "min_interval_hours": 20.0,
        "dosage_text": "1 tablet",
        "purpose_simple": "Heart / Blood Thinner",
    },
    {
        "id": "med-ramesh-glycomet-gp1",
        "drug_name": "Glycomet-GP 1",
        "generic_name": "Glimepiride + Metformin",
        "aliases": [
            "glycomet",
            "metformin",
            "sugar ki goli",
            "diabetes pill",
            "peeli goli",
            "raat wali goli",
        ],
        "visual_description": "Yellow/cream strip",
        "dose_slots": ["night"],
        "food_instruction": "after_meal",
        "min_interval_hours": 18.0,
        "dosage_text": "1 tablet",
        "purpose_simple": "Blood Sugar / Diabetes",
    },
    {
        "id": "med-ramesh-dolo-650",
        "drug_name": "Dolo 650mg",
        "generic_name": "Paracetamol",
        "aliases": [
            "dolo",
            "paracetamol",
            "bukhar ki goli",
            "dard ki goli",
        ],
        "visual_description": "White strip",
        "dose_slots": ["sos"],
        "food_instruction": "after_meal",
        "min_interval_hours": 6.0,
        "dosage_text": "1 tablet",
        "purpose_simple": "Fever / Pain (SOS)",
    },
)

_DEMO_DEVICE_SPECS: tuple[dict, ...] = (
    {
        "id": "dev-ramesh-oximeter",
        "device_name": "Pulse Oximeter / Oxygen Concentrator",
        "aliases": [
            "oxygen concentrator",
            "oxygen machine",
            "pulse oximeter",
            "oxygen meter",
            "saans machine",
            "oximeter",
            "spo2",
        ],
        "normal_range_text": "SpO2 >= 94%",
        "warning_threshold": {"metric": "spo2", "operator": "<", "value": 92},
        "critical_threshold": {"metric": "spo2", "operator": "<", "value": 90},
        "action_instruction_en": (
            "Start Oxygen Concentrator at 3 LPM, sit upright, and notify family/108 immediately."
        ),
        "action_instruction_hinglish": (
            "Oxygen concentrator ko 3 LPM par chalu karein, seedhe baithein, "
            "aur turant family/108 ko batayein."
        ),
    },
    {
        "id": "dev-ramesh-bp-monitor",
        "device_name": "BP Monitor",
        "aliases": [
            "bp monitor",
            "bp machine",
            "blood pressure machine",
            "bp meter",
            "pressure monitor",
        ],
        "normal_range_text": "BP 90/60 - 139/89 mmHg",
        "warning_threshold": {"metric": "bp", "systolic_gte": 140, "diastolic_gte": 90},
        "critical_threshold": {
            "metric": "bp",
            "systolic_gte": 160,
            "diastolic_gte": 100,
            "systolic_lt": 90,
        },
        "action_instruction_en": (
            "Sit quietly for 5 minutes and recheck; if >= 160/100 or < 90 systolic, "
            "alert family and seek medical care."
        ),
        "action_instruction_hinglish": (
            "5 minute shaant baithkar dobara BP check karein; agar 160/100 se zyada "
            "ya 90 se kam ho toh turant family aur doctor ko batayein."
        ),
    },
    {
        "id": "dev-ramesh-glucometer",
        "device_name": "Glucometer",
        "aliases": [
            "glucometer",
            "sugar machine",
            "sugar meter",
            "blood sugar meter",
            "glucose meter",
        ],
        "normal_range_text": "Blood Sugar 80 - 180 mg/dL",
        "warning_threshold": {"metric": "blood_sugar", "gte": 250},
        "critical_threshold": {"metric": "blood_sugar", "lt": 70, "gte": 300},
        "action_instruction_en": (
            "If sugar < 70 mg/dL, take sugar water or glucose immediately; "
            "if >= 250 mg/dL, alert caregiver and consult doctor."
        ),
        "action_instruction_hinglish": (
            "Turant meetha paani/glucose lein agar sugar 70 se kam ho; "
            "agar 250 ya zyada ho toh family ko alert karein."
        ),
    },
)


def today_ist_at_utc(
    hour: int,
    minute: int,
    *,
    reference_utc: datetime | None = None,
) -> datetime:
    """Return today's IST clock time (Asia/Kolkata) converted to timezone-aware UTC."""
    base_utc = reference_utc or datetime.now(timezone.utc)
    if base_utc.tzinfo is None:
        base_utc = base_utc.replace(tzinfo=timezone.utc)
    now_ist = base_utc.astimezone(IST)
    ist_dt = datetime(now_ist.year, now_ist.month, now_ist.day, hour, minute, tzinfo=IST)
    return ist_dt.astimezone(timezone.utc)


def _ensure_baseline_entities(
    session: Session,
    *,
    reference_utc: datetime | None = None,
) -> Patient:
    """Create missing baseline patient, care plan, medications, and device rules."""
    base_utc = reference_utc or datetime.now(timezone.utc)
    discharge_date = (base_utc.astimezone(IST).date() - timedelta(days=3)).isoformat()

    patient = session.get(Patient, DEMO_PATIENT_ID)
    if patient is None:
        patient = Patient(
            id=DEMO_PATIENT_ID,
            display_name="Ramesh Sharma",
            age=68,
            preferred_language="hinglish",
            caregiver_name="Son (Aarav)",
            caregiver_phone_masked="******4321",
            condition_summary="Post-Angioplasty + Type-2 Diabetes + Mild COPD",
        )
        session.add(patient)
        session.flush()

    care_plan = session.get(CarePlan, DEMO_CARE_PLAN_ID)
    if care_plan is None:
        other_active = session.exec(
            select(CarePlan).where(
                CarePlan.patient_id == DEMO_PATIENT_ID,
                CarePlan.is_active == True,  # noqa: E712
            )
        ).all()
        for plan in other_active:
            plan.is_active = False
            session.add(plan)
        if other_active:
            session.flush()

        care_plan = CarePlan(
            id=DEMO_CARE_PLAN_ID,
            patient_id=DEMO_PATIENT_ID,
            discharge_date=discharge_date,
            hospital_note_summary=(
                "Post-Angioplasty, Type-2 Diabetes & Mild COPD home care plan: "
                "Telma-H 40mg morning, Ecosprin 75mg afternoon, Glycomet-GP 1 night, "
                "Dolo 650mg SOS. Oxygen concentrator 3 LPM if SpO2 < 92%."
            ),
            source_type="seeded_demo",
            is_active=True,
            red_flag_symptoms=[
                "chest pain",
                "severe breathlessness",
                "unconscious",
                "sudden weakness",
            ],
        )
        session.add(care_plan)
        session.flush()

    for med_spec in _DEMO_MED_SPECS:
        if session.get(MedicationRule, med_spec["id"]) is None:
            session.add(MedicationRule(care_plan_id=DEMO_CARE_PLAN_ID, **med_spec))

    for dev_spec in _DEMO_DEVICE_SPECS:
        if session.get(DeviceRule, dev_spec["id"]) is None:
            session.add(DeviceRule(care_plan_id=DEMO_CARE_PLAN_ID, **dev_spec))

    session.flush()
    return patient


def _insert_baseline_morning_dose(
    session: Session,
    *,
    reference_utc: datetime | None = None,
) -> DoseLog:
    """Insert the 08:10 AM IST baseline Telma-H morning dose log."""
    dose_log = DoseLog(
        patient_id=DEMO_PATIENT_ID,
        medication_rule_id="med-ramesh-telma-h",
        slot="morning",
        status="taken",
        source="seeded_demo",
        logged_at_utc=today_ist_at_utc(8, 10, reference_utc=reference_utc),
        note_en="Telma-H 40mg taken at 08:10 AM IST (post-breakfast)",
    )
    session.add(dose_log)
    return dose_log


def seed_demo_patient(
    session: Session,
    *,
    reference_utc: datetime | None = None,
) -> Patient:
    """Idempotently seed the demo Indian patient, care plan, rules, and 08:10 AM dose."""
    existing = session.get(Patient, DEMO_PATIENT_ID)
    if existing is not None:
        return existing

    patient = _ensure_baseline_entities(session, reference_utc=reference_utc)
    _insert_baseline_morning_dose(session, reference_utc=reference_utc)
    session.commit()
    session.refresh(patient)
    return patient


def reset_demo_patient(
    session: Session,
    *,
    reference_utc: datetime | None = None,
) -> Patient:
    """Reset only demo-ramesh-68 logs/alerts to the clean 08:10 AM IST baseline."""
    patient = _ensure_baseline_entities(session, reference_utc=reference_utc)

    # Deactivate any non-baseline care plans on demo-ramesh-68 without deleting them.
    other_active = session.exec(
        select(CarePlan).where(
            CarePlan.patient_id == DEMO_PATIENT_ID,
            CarePlan.id != DEMO_CARE_PLAN_ID,
            CarePlan.is_active == True,  # noqa: E712
        )
    ).all()
    for plan in other_active:
        plan.is_active = False
        session.add(plan)
    if other_active:
        session.flush()

    demo_plan = session.get(CarePlan, DEMO_CARE_PLAN_ID)
    if demo_plan is not None and not demo_plan.is_active:
        demo_plan.is_active = True
        session.add(demo_plan)
        session.flush()

    session.exec(delete(DoseLog).where(DoseLog.patient_id == DEMO_PATIENT_ID))
    session.exec(delete(AlertEvent).where(AlertEvent.patient_id == DEMO_PATIENT_ID))
    session.exec(delete(VoiceAuditLog).where(VoiceAuditLog.patient_id == DEMO_PATIENT_ID))
    session.flush()

    _insert_baseline_morning_dose(session, reference_utc=reference_utc)
    session.commit()
    session.expire_all()
    return session.get(Patient, DEMO_PATIENT_ID) or patient
