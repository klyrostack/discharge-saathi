"""Caregiver WhatsApp brief formatter for DischargeSaathi."""

from datetime import datetime
from urllib.parse import quote

from app.db.models import AlertSeverity, AlertType, ensure_utc_datetime, utc_now
from app.db.privacy import scrub_pii
from app.db.repository import DashboardSnapshot, WhatsAppSummary
from app.db.seed import IST


def _fmt_ist(dt_utc: datetime) -> str:
    return ensure_utc_datetime(dt_utc).astimezone(IST).strftime("%I:%M %p IST")


def build_whatsapp_summary(
    snapshot: DashboardSnapshot,
    *,
    now_utc: datetime | None = None,
) -> WhatsAppSummary:
    """Build a crisp English + Hindi caregiver brief and safe wa.me share URL."""
    ref_utc = ensure_utc_datetime(now_utc) if now_utc is not None else utc_now()
    generated_ist = _fmt_ist(ref_utc)

    taken_lines = [
        f"✅ {item.medication.drug_name} at {item.taken_at_ist_label or 'earlier today'}"
        for item in snapshot.medication_schedule
        if item.status == "taken"
    ]
    due_names = [
        item.medication.drug_name
        for item in snapshot.medication_schedule
        if item.status == "due_now"
    ]

    blocked_lines = [
        f"⛔ {alert.summary_en} ({_fmt_ist(alert.created_at)})"
        for alert in snapshot.alerts
        if alert.alert_type == AlertType.DOUBLE_DOSE_BLOCKED
    ]
    red_flag_lines = [
        f"🚨 {alert.summary_en} ({_fmt_ist(alert.created_at)})"
        for alert in snapshot.alerts
        if alert.alert_type in {AlertType.VITAL_RED_FLAG, AlertType.UNKNOWN_DRUG}
    ]
    has_critical = any(
        alert.severity == AlertSeverity.CRITICAL for alert in snapshot.alerts
    )

    lines: list[str] = [
        f"*DischargeSaathi Care Update* ({generated_ist})",
        f"Patient: {snapshot.patient.display_name} ({snapshot.patient.age}y) — {snapshot.patient.condition_summary}",
        "",
        "Doses Taken Today:",
        *(taken_lines if taken_lines else ["- None logged yet today"]),
    ]

    if blocked_lines:
        lines.extend(["", "Blocked Double-Dose Attempts:", *blocked_lines[:5]])

    if red_flag_lines:
        lines.extend(["", "Safety & Vital Alerts:", *red_flag_lines[:5]])

    next_due_text = ", ".join(due_names) if due_names else "None pending right now"
    closing_hindi = (
        "Turant patient se baat karein / doctor ko dikhayein!"
        if has_critical
        else "Sabhi dawaiyan samay par track ho rahi hain."
    )
    lines.extend(
        [
            "",
            f"Next Due ({snapshot.current_ist_slot.value}): {next_due_text}",
            f"Hindi Note: {closing_hindi}",
        ]
    )

    safe_text = scrub_pii("\n".join(lines))
    wa_url = f"https://wa.me/?text={quote(safe_text)}"
    return WhatsAppSummary(
        patient_id=snapshot.patient.id,
        patient_name=snapshot.patient.display_name,
        summary_text=safe_text,
        wa_me_url=wa_url,
        has_critical_alerts=has_critical,
        generated_at_ist=generated_ist,
    )


def attach_whatsapp_summary(
    snapshot: DashboardSnapshot,
    *,
    now_utc: datetime | None = None,
) -> DashboardSnapshot:
    """Populate whatsapp_summary onto a DashboardSnapshot cleanly."""
    snapshot.whatsapp_summary = build_whatsapp_summary(snapshot, now_utc=now_utc)
    return snapshot
