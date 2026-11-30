"""Core FastAPI routes for health, dashboard, care-plan activation, and demo reset."""

from datetime import timedelta

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.core.config import Settings, get_settings
from app.core.security import enforce_rate_limit, validate_upload
from app.db import (
    AlertSeverity,
    AlertType,
    CarePlanCreate,
    DEMO_PATIENT_ID,
    DeviceRuleCreate,
    DoseLog,
    DoseSource,
    DoseStatus,
    MedicationRuleCreate,
    Patient,
    check_db_health,
    get_active_care_plan,
    get_dashboard_snapshot,
    get_session,
    ist_today_bounds,
    record_dose_decision,
    replace_active_care_plan,
    reset_demo_patient,
    utc_now,
)
from app.schemas.api import CarePlanUpsertRequest, DashboardSnapshot, HealthResponse
from app.schemas.safety import VerdictCode
from app.services.vision_service import (
    ALLOWED_DISCHARGE_MIME_TYPES,
    ALLOWED_IMAGE_MIME_TYPES,
    ParsedDischargePlan,
    PillCheckResponse,
    VisionServiceError,
    identify_pill_or_device,
    parse_discharge_document,
)

router = APIRouter(prefix="/api", tags=["core"])


@router.get("/health", response_model=HealthResponse)
def health_check(
    response: Response,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> HealthResponse:
    """Fast DB connectivity and provider-readiness probe (never exposes secrets)."""
    db_ok = check_db_health(session)
    if not db_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthResponse(
        status="ok" if db_ok else "degraded",
        database="ok" if db_ok else "error",
        providers=settings.provider_status(),
    )


@router.get("/patients/{patient_id}/dashboard", response_model=DashboardSnapshot)
def get_patient_dashboard(
    patient_id: str,
    session: Session = Depends(get_session),
) -> DashboardSnapshot:
    """Return patient summary, active schedule status, alerts, and latest voice audit."""
    snapshot = get_dashboard_snapshot(session, patient_id)
    if snapshot is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Patient '{patient_id}' not found",
        )
    return snapshot


@router.post(
    "/patients/{patient_id}/care-plan",
    response_model=DashboardSnapshot,
    dependencies=[Depends(enforce_rate_limit)],
)
def activate_patient_care_plan(
    patient_id: str,
    payload: CarePlanUpsertRequest,
    session: Session = Depends(get_session),
) -> DashboardSnapshot:
    """Validate and atomically activate a confirmed or edited care plan for a patient."""
    if session.get(Patient, patient_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Patient '{patient_id}' not found",
        )

    plan_create = CarePlanCreate(
        id=payload.id,
        patient_id=patient_id,
        discharge_date=payload.discharge_date,
        hospital_note_summary=payload.hospital_note_summary,
        source_type=payload.source_type,
        is_active=True,
        red_flag_symptoms=payload.red_flag_symptoms,
    )
    meds_create = [
        MedicationRuleCreate(
            id=med.id,
            care_plan_id="pending",
            drug_name=med.drug_name,
            generic_name=med.generic_name,
            aliases=med.aliases,
            visual_description=med.visual_description,
            dose_slots=[slot.value for slot in med.dose_slots],
            food_instruction=med.food_instruction,
            min_interval_hours=med.min_interval_hours,
            dosage_text=med.dosage_text,
            purpose_simple=med.purpose_simple,
        )
        for med in payload.medications
    ]
    devices_create = [
        DeviceRuleCreate(
            id=dev.id,
            care_plan_id="pending",
            device_name=dev.device_name,
            aliases=dev.aliases,
            normal_range_text=dev.normal_range_text,
            warning_threshold=dev.warning_threshold,
            critical_threshold=dev.critical_threshold,
            action_instruction_en=dev.action_instruction_en,
            action_instruction_hinglish=dev.action_instruction_hinglish,
        )
        for dev in payload.devices
    ]

    try:
        replace_active_care_plan(
            session,
            patient_id=patient_id,
            care_plan_in=plan_create,
            medications_in=meds_create,
            devices_in=devices_create,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Duplicate identifier or conflicting care-plan constraint",
        ) from exc

    snapshot = get_dashboard_snapshot(session, patient_id)
    if snapshot is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Patient '{patient_id}' not found",
        )
    return snapshot


@router.post(
    "/demo/reset",
    response_model=DashboardSnapshot,
    dependencies=[Depends(enforce_rate_limit)],
)
def reset_demo(session: Session = Depends(get_session)) -> DashboardSnapshot:
    """Reset demo patient Ramesh Sharma to the clean 08:10 AM Telma-H baseline."""
    reset_demo_patient(session)
    snapshot = get_dashboard_snapshot(session, DEMO_PATIENT_ID)
    if snapshot is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to reload seeded demo patient",
        )
    return snapshot


@router.post(
    "/parse-discharge",
    response_model=ParsedDischargePlan,
    dependencies=[Depends(enforce_rate_limit)],
)
async def parse_discharge(
    file: UploadFile = File(...),
    settings: Settings = Depends(get_settings),
) -> ParsedDischargePlan:
    """Parse an uploaded hospital discharge image or PDF into structured CarePlan rules."""
    validated = await validate_upload(
        file,
        ALLOWED_DISCHARGE_MIME_TYPES,
        max_mb=settings.MAX_UPLOAD_MB,
    )
    try:
        return await parse_discharge_document(
            validated.data,
            validated.content_type,
            settings=settings,
        )
    except VisionServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post(
    "/check-pill",
    response_model=PillCheckResponse,
    dependencies=[Depends(enforce_rate_limit)],
)
async def check_pill_strip(
    file: UploadFile = File(...),
    patient_id: str = Form(default=DEMO_PATIENT_ID),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> PillCheckResponse:
    """Identify a pill strip or device display photo and run deterministic safety checks."""
    if session.get(Patient, patient_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Patient '{patient_id}' not found",
        )

    validated = await validate_upload(
        file,
        ALLOWED_IMAGE_MIME_TYPES,
        max_mb=settings.MAX_UPLOAD_MB,
    )

    now_utc = utc_now()
    active_plan = get_active_care_plan(session, patient_id)
    today_start, _ = ist_today_bounds(now_utc)
    max_interval = (
        max((m.min_interval_hours for m in active_plan.medication_rules), default=24.0)
        if active_plan is not None
        else 24.0
    )
    window_start = min(today_start, now_utc - timedelta(hours=max_interval))
    recent_doses = list(
        session.exec(
            select(DoseLog).where(
                DoseLog.patient_id == patient_id,
                DoseLog.logged_at_utc >= window_start,
            )
        ).all()
    )

    try:
        result = await identify_pill_or_device(
            validated.data,
            validated.content_type,
            active_plan,
            recent_doses=recent_doses,
            now_utc=now_utc,
            settings=settings,
        )
    except VisionServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    decision = result.safety_decision
    if decision is not None and (decision.should_log_blocked_attempt or decision.escalate_caregiver):
        alert_type: AlertType | None = None
        severity: AlertSeverity | None = None
        if decision.verdict_code == VerdictCode.BLOCK_DOUBLE_DOSE:
            alert_type = AlertType.DOUBLE_DOSE_BLOCKED
            severity = AlertSeverity.WARNING
        elif decision.verdict_code == VerdictCode.VITAL_CRITICAL_RED_FLAG:
            alert_type = AlertType.VITAL_RED_FLAG
            severity = AlertSeverity.CRITICAL
        elif decision.verdict_code == VerdictCode.VITAL_WARNING_DEVICE_GUIDE:
            alert_type = AlertType.VITAL_RED_FLAG
            severity = AlertSeverity.WARNING
        elif decision.verdict_code == VerdictCode.UNKNOWN_MEDICATION_REFUSE:
            alert_type = AlertType.UNKNOWN_DRUG
            severity = AlertSeverity.WARNING

        if alert_type is not None:
            record_dose_decision(
                session,
                patient_id=patient_id,
                medication_rule_id=(
                    decision.matched_med.id
                    if decision.should_log_blocked_attempt and decision.matched_med is not None
                    else None
                ),
                status=(
                    DoseStatus.BLOCKED_DOUBLE_DOSE
                    if decision.should_log_blocked_attempt and decision.matched_med is not None
                    else None
                ),
                source=DoseSource.PILL_CAMERA,
                note_en=decision.blocked_reason_en or result.patient_message_en,
                logged_at_utc=now_utc,
                alert_severity=severity,
                alert_type=alert_type,
                alert_summary_en=decision.blocked_reason_en or result.patient_message_en,
                alert_patient_message=result.patient_message_hinglish,
            )
            result.caregiver_alert_logged = True

    return result
