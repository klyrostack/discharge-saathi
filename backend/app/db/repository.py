"""Transactional repository queries and deterministic dose-window ledger."""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional

from pydantic import ConfigDict
from sqlalchemy.orm import selectinload
from sqlmodel import Session, SQLModel, select

from app.db.models import (
    AlertEvent,
    AlertEventCreate,
    AlertEventRead,
    AlertSeverity,
    AlertType,
    CarePlan,
    CarePlanCreate,
    CarePlanRead,
    DeviceRule,
    DeviceRuleCreate,
    DeviceRuleRead,
    DoseLog,
    DoseSlot,
    DoseSource,
    DoseStatus,
    MedicationRule,
    MedicationRuleCreate,
    MedicationRuleRead,
    Patient,
    PatientRead,
    VoiceAuditLog,
    VoiceAuditLogCreate,
    VoiceAuditLogRead,
    ensure_utc_datetime,
    utc_now,
)
from app.db.seed import IST

_SLOT_ORDER: dict[str, int] = {
    DoseSlot.MORNING.value: 0,
    DoseSlot.AFTERNOON.value: 1,
    DoseSlot.NIGHT.value: 2,
}

ScheduleStatusKind = Literal["taken", "due_now", "upcoming"]


class MedicationScheduleItem(SQLModel):
    """Deterministic daily schedule state for one prescribed medication."""

    model_config = ConfigDict(from_attributes=True)

    medication: MedicationRuleRead
    status: ScheduleStatusKind
    taken_at_utc: Optional[datetime] = None
    taken_at_ist_label: Optional[str] = None
    blocked_attempt_count: int = 0
    locked_until_utc: Optional[datetime] = None


class WhatsAppSummary(SQLModel):
    """Concise English + Hindi caregiver summary formatted for wa.me sharing."""

    patient_id: str
    patient_name: str
    summary_text: str
    wa_me_url: str
    has_critical_alerts: bool = False
    generated_at_ist: str


class DashboardSnapshot(SQLModel):
    """Caregiver dashboard feed payload built in minimal DB queries."""

    model_config = ConfigDict(from_attributes=True)

    patient: PatientRead
    active_care_plan: Optional[CarePlanRead] = None
    current_ist_slot: DoseSlot
    medication_schedule: list[MedicationScheduleItem]
    device_rules: list[DeviceRuleRead]
    alerts: list[AlertEventRead]
    latest_voice_audit: Optional[VoiceAuditLogRead] = None
    whatsapp_summary: Optional[WhatsAppSummary] = None


@dataclass(frozen=True)
class RecordedDecision:
    """Result returned by atomic record_dose_decision."""

    dose_log: Optional[DoseLog]
    alert_event: Optional[AlertEvent]
    voice_audit_log: Optional[VoiceAuditLog]
    was_double_dose_blocked: bool = False


def ist_today_bounds(reference_utc: datetime | None = None) -> tuple[datetime, datetime]:
    """Return [start_utc, next_midnight_utc) for today's date in Asia/Kolkata (IST)."""
    base_utc = ensure_utc_datetime(reference_utc) if reference_utc is not None else utc_now()
    now_ist = base_utc.astimezone(IST)
    start_ist = datetime(now_ist.year, now_ist.month, now_ist.day, 0, 0, 0, tzinfo=IST)
    end_ist = start_ist + timedelta(days=1)
    return start_ist.astimezone(timezone.utc), end_ist.astimezone(timezone.utc)


def current_ist_slot(reference_utc: datetime | None = None) -> DoseSlot:
    """Determine the current Indian dose window in Asia/Kolkata (IST)."""
    base_utc = ensure_utc_datetime(reference_utc) if reference_utc is not None else utc_now()
    hour = base_utc.astimezone(IST).hour
    if 5 <= hour < 12:
        return DoseSlot.MORNING
    if 12 <= hour < 17:
        return DoseSlot.AFTERNOON
    return DoseSlot.NIGHT


def _format_ist_time(dt_utc: datetime) -> str:
    return ensure_utc_datetime(dt_utc).astimezone(IST).strftime("%I:%M %p IST")


def get_active_care_plan(session: Session, patient_id: str) -> CarePlan | None:
    """Fetch the patient's active CarePlan with medication and device rules eagerly loaded."""
    stmt = (
        select(CarePlan)
        .where(
            CarePlan.patient_id == patient_id,
            CarePlan.is_active == True,  # noqa: E712
        )
        .options(
            selectinload(CarePlan.medication_rules),
            selectinload(CarePlan.device_rules),
        )
    )
    return session.exec(stmt).first()


def get_recent_taken_dose(
    session: Session,
    patient_id: str,
    medication_rule_id: str,
    min_interval_hours: float,
    *,
    reference_utc: datetime | None = None,
) -> DoseLog | None:
    """Return the most recent 'taken' DoseLog within min_interval_hours using UTC delta."""
    if min_interval_hours <= 0:
        raise ValueError("min_interval_hours must be greater than 0")
    base_utc = ensure_utc_datetime(reference_utc) if reference_utc is not None else utc_now()
    cutoff_utc = base_utc - timedelta(hours=min_interval_hours)
    stmt = (
        select(DoseLog)
        .where(
            DoseLog.patient_id == patient_id,
            DoseLog.medication_rule_id == medication_rule_id,
            DoseLog.status == DoseStatus.TAKEN.value,
            DoseLog.logged_at_utc >= cutoff_utc,
            DoseLog.logged_at_utc <= base_utc,
        )
        .order_by(DoseLog.logged_at_utc.desc())
    )
    return session.exec(stmt).first()


def _compute_medication_status(
    med: MedicationRule,
    *,
    slot: DoseSlot,
    is_predawn: bool,
    today_taken: list[DoseLog],
    today_blocked_count: int,
    recent_taken: DoseLog | None,
) -> MedicationScheduleItem:
    med_read = MedicationRuleRead.model_validate(med)
    is_sos_only = med.dose_slots == [DoseSlot.SOS.value]

    if recent_taken is not None:
        locked_until = recent_taken.logged_at_utc + timedelta(hours=med.min_interval_hours)
        return MedicationScheduleItem(
            medication=med_read,
            status="taken",
            taken_at_utc=recent_taken.logged_at_utc,
            taken_at_ist_label=_format_ist_time(recent_taken.logged_at_utc),
            blocked_attempt_count=today_blocked_count,
            locked_until_utc=locked_until,
        )

    if is_sos_only:
        return MedicationScheduleItem(
            medication=med_read,
            status="upcoming",
            taken_at_utc=today_taken[0].logged_at_utc if today_taken else None,
            taken_at_ist_label=_format_ist_time(today_taken[0].logged_at_utc)
            if today_taken
            else None,
            blocked_attempt_count=today_blocked_count,
        )

    taken_slots_today = {log.slot for log in today_taken}
    current_slot_val = slot.value

    if current_slot_val in med.dose_slots and current_slot_val not in taken_slots_today:
        status: ScheduleStatusKind = "due_now"
    elif is_predawn:
        # Between 00:00 and 04:59 IST, morning/afternoon doses are upcoming later today.
        status = "taken" if today_taken else "upcoming"
    elif any(
        s in _SLOT_ORDER
        and s not in taken_slots_today
        and _SLOT_ORDER[s] > _SLOT_ORDER[current_slot_val]
        for s in med.dose_slots
    ):
        status = "upcoming"
    elif today_taken:
        status = "taken"
    else:
        status = "due_now"

    latest_today = today_taken[0] if today_taken else None
    return MedicationScheduleItem(
        medication=med_read,
        status=status,
        taken_at_utc=latest_today.logged_at_utc if latest_today else None,
        taken_at_ist_label=_format_ist_time(latest_today.logged_at_utc)
        if latest_today
        else None,
        blocked_attempt_count=today_blocked_count,
    )


def _build_schedule_from_plan(
    session: Session,
    patient_id: str,
    care_plan: CarePlan | None,
    *,
    reference_utc: datetime | None = None,
) -> list[MedicationScheduleItem]:
    if care_plan is None or not care_plan.medication_rules:
        return []

    base_utc = ensure_utc_datetime(reference_utc) if reference_utc is not None else utc_now()
    today_start_utc, today_end_utc = ist_today_bounds(base_utc)
    slot = current_ist_slot(base_utc)

    max_interval = max(med.min_interval_hours for med in care_plan.medication_rules)
    window_start_utc = min(today_start_utc, base_utc - timedelta(hours=max_interval))

    # Single query fetches all logs needed for both today's counts and cross-midnight intervals.
    logs = session.exec(
        select(DoseLog)
        .where(
            DoseLog.patient_id == patient_id,
            DoseLog.logged_at_utc >= window_start_utc,
            DoseLog.logged_at_utc <= max(today_end_utc, base_utc),
        )
        .order_by(DoseLog.logged_at_utc.desc())
    ).all()

    today_taken_by_med: dict[str, list[DoseLog]] = defaultdict(list)
    today_blocked_by_med: dict[str, int] = defaultdict(int)
    recent_taken_by_med: dict[str, DoseLog] = {}

    cutoff_by_med = {
        med.id: base_utc - timedelta(hours=med.min_interval_hours)
        for med in care_plan.medication_rules
    }

    for log in logs:
        med_id = log.medication_rule_id
        if today_start_utc <= log.logged_at_utc < today_end_utc:
            if log.status == DoseStatus.TAKEN.value:
                today_taken_by_med[med_id].append(log)
            elif log.status == DoseStatus.BLOCKED_DOUBLE_DOSE.value:
                today_blocked_by_med[med_id] += 1

        cutoff = cutoff_by_med.get(med_id)
        if (
            cutoff is not None
            and log.status == DoseStatus.TAKEN.value
            and cutoff <= log.logged_at_utc <= base_utc
            and med_id not in recent_taken_by_med
        ):
            recent_taken_by_med[med_id] = log

    sorted_meds = sorted(care_plan.medication_rules, key=lambda m: m.id)
    is_predawn = base_utc.astimezone(IST).hour < 5
    return [
        _compute_medication_status(
            med,
            slot=slot,
            is_predawn=is_predawn,
            today_taken=today_taken_by_med[med.id],
            today_blocked_count=today_blocked_by_med[med.id],
            recent_taken=recent_taken_by_med.get(med.id),
        )
        for med in sorted_meds
    ]


def get_today_schedule_status(
    session: Session,
    patient_id: str,
    *,
    reference_utc: datetime | None = None,
) -> list[MedicationScheduleItem]:
    """Return deterministic today-in-IST schedule state for every active medication."""
    care_plan = get_active_care_plan(session, patient_id)
    return _build_schedule_from_plan(session, patient_id, care_plan, reference_utc=reference_utc)


def list_alert_events(
    session: Session,
    patient_id: str,
    *,
    limit: int = 50,
) -> list[AlertEvent]:
    """Return newest-first AlertEvents for a patient with strict bounded limit (1..100)."""
    if not (1 <= limit <= 100):
        raise ValueError("limit must be between 1 and 100")
    stmt = (
        select(AlertEvent)
        .where(AlertEvent.patient_id == patient_id)
        .order_by(AlertEvent.created_at.desc())
        .limit(limit)
    )
    return list(session.exec(stmt).all())


def record_dose_decision(
    session: Session,
    *,
    patient_id: str,
    medication_rule_id: str | None = None,
    slot: DoseSlot | str | None = None,
    status: DoseStatus | str | None = None,
    source: DoseSource | str = DoseSource.VOICE,
    note_en: str = "",
    logged_at_utc: datetime | None = None,
    alert_severity: AlertSeverity | str | None = None,
    alert_type: AlertType | str | None = None,
    alert_summary_en: str | None = None,
    alert_patient_message: str | None = None,
    whatsapp_dispatched: bool = False,
    voice_audit: VoiceAuditLogCreate | None = None,
) -> RecordedDecision:
    """Atomically log DoseLog, AlertEvent, and VoiceAuditLog with double-tap protection."""
    try:
        if session.get(Patient, patient_id) is None:
            raise ValueError(f"Unknown patient_id: {patient_id}")

        event_utc = (
            ensure_utc_datetime(logged_at_utc) if logged_at_utc is not None else utc_now()
        )
        was_double_dose_blocked = False
        dose_log: DoseLog | None = None

        if medication_rule_id is not None:
            med_rule = session.get(MedicationRule, medication_rule_id)
            if med_rule is None:
                raise ValueError(f"Unknown medication_rule_id: {medication_rule_id}")
            med_plan = session.get(CarePlan, med_rule.care_plan_id)
            if med_plan is None or med_plan.patient_id != patient_id or not med_plan.is_active:
                raise ValueError(
                    f"medication_rule_id {medication_rule_id} does not belong to active care plan for {patient_id}"
                )

            effective_slot = (
                slot.value
                if isinstance(slot, DoseSlot)
                else (slot or current_ist_slot(event_utc).value)
            )
            requested_status = status.value if isinstance(status, DoseStatus) else status
            if requested_status is None:
                raise ValueError("status is required when medication_rule_id is provided")

            # Race-condition / double-tap guard immediately before inserting a 'taken' row.
            if requested_status == DoseStatus.TAKEN.value:
                recent = get_recent_taken_dose(
                    session,
                    patient_id,
                    medication_rule_id,
                    med_rule.min_interval_hours,
                    reference_utc=event_utc,
                )
                if recent is not None:
                    requested_status = DoseStatus.BLOCKED_DOUBLE_DOSE.value
                    was_double_dose_blocked = True
                    alert_severity = AlertSeverity.WARNING
                    alert_type = AlertType.DOUBLE_DOSE_BLOCKED
                    alert_summary_en = (
                        alert_summary_en
                        or f"Blocked repeat {med_rule.drug_name} dose within "
                        f"{med_rule.min_interval_hours:g}h interval"
                    )
                    alert_patient_message = (
                        alert_patient_message
                        or f"Aap {med_rule.drug_name} pehle hi le chuke hain. Abhi dobara mat lijiye."
                    )
                    note_en = (
                        f"Auto-blocked double dose (previous taken at "
                        f"{_format_ist_time(recent.logged_at_utc)})"
                    )

            source_val = source.value if isinstance(source, DoseSource) else source
            dose_log = DoseLog(
                patient_id=patient_id,
                medication_rule_id=medication_rule_id,
                slot=effective_slot,
                status=requested_status,
                source=source_val,
                logged_at_utc=event_utc,
                note_en=note_en,
            )
            session.add(dose_log)

            if requested_status == DoseStatus.BLOCKED_DOUBLE_DOSE.value:
                was_double_dose_blocked = True
                if alert_type is None:
                    alert_type = AlertType.DOUBLE_DOSE_BLOCKED
                if alert_severity is None:
                    alert_severity = AlertSeverity.WARNING
                if not alert_summary_en:
                    alert_summary_en = f"Blocked double-dose attempt for {med_rule.drug_name}"
                if not alert_patient_message:
                    alert_patient_message = (
                        f"Aapne {med_rule.drug_name} pehle le li hai, abhi mat lijiye."
                    )

        alert_event: AlertEvent | None = None
        if alert_type is not None:
            if not alert_summary_en or not alert_patient_message:
                raise ValueError(
                    "alert_summary_en and alert_patient_message are required when creating an AlertEvent"
                )
            resolved_severity = alert_severity or AlertSeverity.WARNING
            alert_payload = AlertEventCreate(
                patient_id=patient_id,
                severity=resolved_severity,
                alert_type=alert_type,
                summary_en=alert_summary_en,
                patient_message=alert_patient_message,
                whatsapp_dispatched=whatsapp_dispatched,
            )
            alert_event = AlertEvent.model_validate(alert_payload)
            alert_event.created_at = event_utc
            session.add(alert_event)

        audit_row: VoiceAuditLog | None = None
        if voice_audit is not None:
            if voice_audit.patient_id != patient_id:
                raise ValueError("voice_audit.patient_id must match patient_id")
            audit_row = VoiceAuditLog.model_validate(voice_audit)
            audit_row.created_at = event_utc
            session.add(audit_row)

        session.commit()
        if dose_log is not None:
            session.refresh(dose_log)
        if alert_event is not None:
            session.refresh(alert_event)
        if audit_row is not None:
            session.refresh(audit_row)

        return RecordedDecision(
            dose_log=dose_log,
            alert_event=alert_event,
            voice_audit_log=audit_row,
            was_double_dose_blocked=was_double_dose_blocked,
        )
    except Exception:
        session.rollback()
        raise


def get_dashboard_snapshot(
    session: Session,
    patient_id: str,
    *,
    alert_limit: int = 50,
    reference_utc: datetime | None = None,
) -> DashboardSnapshot | None:
    """Return patient summary, today's schedule status, bounded alerts, and latest voice audit."""
    patient = session.get(Patient, patient_id)
    if patient is None:
        return None

    care_plan = get_active_care_plan(session, patient_id)
    schedule = _build_schedule_from_plan(
        session,
        patient_id,
        care_plan,
        reference_utc=reference_utc,
    )
    alerts = list_alert_events(session, patient_id, limit=alert_limit)
    latest_audit = session.exec(
        select(VoiceAuditLog)
        .where(VoiceAuditLog.patient_id == patient_id)
        .order_by(VoiceAuditLog.created_at.desc())
        .limit(1)
    ).first()

    device_rules = (
        [
            DeviceRuleRead.model_validate(dev)
            for dev in sorted(care_plan.device_rules, key=lambda d: d.id)
        ]
        if care_plan is not None
        else []
    )

    return DashboardSnapshot(
        patient=PatientRead.model_validate(patient),
        active_care_plan=CarePlanRead.model_validate(care_plan) if care_plan is not None else None,
        current_ist_slot=current_ist_slot(reference_utc),
        medication_schedule=schedule,
        device_rules=device_rules,
        alerts=[AlertEventRead.model_validate(alert) for alert in alerts],
        latest_voice_audit=VoiceAuditLogRead.model_validate(latest_audit)
        if latest_audit is not None
        else None,
    )


def replace_active_care_plan(
    session: Session,
    *,
    patient_id: str,
    care_plan_in: CarePlanCreate,
    medications_in: Sequence[MedicationRuleCreate],
    devices_in: Sequence[DeviceRuleCreate] = (),
) -> CarePlan:
    """Transactionally deactivate prior plans and activate a newly confirmed care plan."""
    try:
        if session.get(Patient, patient_id) is None:
            raise ValueError(f"Unknown patient_id: {patient_id}")
        if care_plan_in.patient_id != patient_id:
            raise ValueError("care_plan_in.patient_id must match patient_id")

        existing_active = session.exec(
            select(CarePlan).where(
                CarePlan.patient_id == patient_id,
                CarePlan.is_active == True,  # noqa: E712
            )
        ).all()
        for old_plan in existing_active:
            old_plan.is_active = False
            session.add(old_plan)
        if existing_active:
            # Flush deactivation before insert to satisfy uq_one_active_care_plan_per_patient.
            session.flush()

        new_plan = CarePlan.model_validate(care_plan_in.model_copy(update={"is_active": True}))
        session.add(new_plan)
        session.flush()

        for med_in in medications_in:
            med_payload = med_in.model_copy(update={"care_plan_id": new_plan.id})
            session.add(MedicationRule.model_validate(med_payload))

        for dev_in in devices_in:
            dev_payload = dev_in.model_copy(update={"care_plan_id": new_plan.id})
            session.add(DeviceRule.model_validate(dev_payload))

        session.commit()
        return get_active_care_plan(session, patient_id) or new_plan
    except Exception:
        session.rollback()
        raise
