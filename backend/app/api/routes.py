"""Core FastAPI routes for health, dashboard, care-plan activation, and demo reset."""

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

from app.core.config import Settings, get_settings
from app.core.security import enforce_rate_limit
from app.db import (
    CarePlanCreate,
    DEMO_PATIENT_ID,
    DeviceRuleCreate,
    MedicationRuleCreate,
    Patient,
    check_db_health,
    get_dashboard_snapshot,
    get_session,
    replace_active_care_plan,
    reset_demo_patient,
)
from app.schemas.api import CarePlanUpsertRequest, DashboardSnapshot, HealthResponse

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
