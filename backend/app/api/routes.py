"""Core FastAPI routes for health, dashboard, care-plan activation, and demo reset."""

from datetime import datetime, timedelta
import time
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.core.config import Settings, get_settings
from app.core.security import ALLOWED_AUDIO_MIME_TYPES, enforce_rate_limit, validate_upload
from app.db import (
    AlertSeverity,
    AlertType,
    CarePlan,
    CarePlanCreate,
    DEMO_PATIENT_ID,
    DeviceRuleCreate,
    DoseLog,
    DoseSource,
    DoseStatus,
    MedicationRuleCreate,
    Patient,
    VoiceAuditLogCreate,
    WhatsAppSummary,
    check_db_health,
    get_active_care_plan,
    get_dashboard_snapshot,
    get_session,
    ist_today_bounds,
    record_dose_decision,
    replace_active_care_plan,
    reset_demo_patient,
    scrub_dict_pii,
    scrub_pii,
    utc_now,
)
from app.schemas.api import (
    CarePlanUpsertRequest,
    DashboardSnapshot,
    HealthResponse,
    VoiceTraceTelemetry,
    VoiceTurnResponse,
)
from app.schemas.safety import VerdictCode
from app.services.caregiver_service import attach_whatsapp_summary
from app.services.intent_service import extract_intent
from app.services.response_composer import compose_reply
from app.services.safety_engine import evaluate_care_turn
from app.services.stt_service import infer_detected_language, transcribe_audio
from app.services.tts_service import synthesize_speech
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


def _load_recent_doses(
    session: Session,
    patient_id: str,
    active_plan: CarePlan | None,
    now_utc,
) -> list[DoseLog]:
    today_start, _ = ist_today_bounds(now_utc)
    max_interval = (
        max((m.min_interval_hours for m in active_plan.medication_rules), default=24.0)
        if active_plan is not None
        else 24.0
    )
    window_start = min(today_start, now_utc - timedelta(hours=max_interval))
    return list(
        session.exec(
            select(DoseLog).where(
                DoseLog.patient_id == patient_id,
                DoseLog.logged_at_utc >= window_start,
            )
        ).all()
    )


def _snapshot_or_404(
    session: Session,
    patient_id: str,
    *,
    reference_utc: datetime | None = None,
) -> DashboardSnapshot:
    ref = reference_utc if reference_utc is not None else utc_now()
    snapshot = get_dashboard_snapshot(session, patient_id, reference_utc=ref)
    if snapshot is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Patient '{patient_id}' not found",
        )
    return attach_whatsapp_summary(snapshot, now_utc=ref)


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
    return _snapshot_or_404(session, patient_id)


@router.get("/patients/{patient_id}/whatsapp-summary", response_model=WhatsAppSummary)
def get_patient_whatsapp_summary(
    patient_id: str,
    session: Session = Depends(get_session),
) -> WhatsAppSummary:
    """Generate a clean English + Hindi WhatsApp share brief for the caregiver."""
    snapshot = _snapshot_or_404(session, patient_id)
    assert snapshot.whatsapp_summary is not None
    return snapshot.whatsapp_summary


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

    return _snapshot_or_404(session, patient_id)


@router.post(
    "/demo/reset",
    response_model=DashboardSnapshot,
    dependencies=[Depends(enforce_rate_limit)],
)
def reset_demo(session: Session = Depends(get_session)) -> DashboardSnapshot:
    """Reset demo patient Ramesh Sharma to the clean 08:10 AM Telma-H baseline."""
    reset_demo_patient(session)
    return _snapshot_or_404(session, DEMO_PATIENT_ID)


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
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.message,
            headers={"X-Error-Code": exc.code},
        ) from exc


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
    recent_doses = _load_recent_doses(session, patient_id, active_plan, now_utc)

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
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.message,
            headers={"X-Error-Code": exc.code},
        ) from exc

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


@router.post(
    "/voice-turn",
    response_model=VoiceTurnResponse,
    dependencies=[Depends(enforce_rate_limit)],
)
async def handle_voice_turn(
    patient_id: str = Form(default=DEMO_PATIENT_ID),
    language_hint: str = Form(default="auto"),
    text_query: Optional[str] = Form(default=None),
    file: Optional[UploadFile] = File(default=None),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> VoiceTurnResponse:
    """Orchestrate STT -> PII scrub -> intent -> deterministic safety -> DB log -> reply -> TTS."""
    turn_started = time.perf_counter()
    patient = session.get(Patient, patient_id)
    if patient is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Patient '{patient_id}' not found",
        )

    clean_text_input = scrub_pii(text_query or "").strip()
    if file is None and not clean_text_input:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Either an audio file or a non-empty text_query must be provided",
        )

    active_plan = get_active_care_plan(session, patient_id)
    extra_vocab = [m.drug_name for m in active_plan.medication_rules] if active_plan else []

    if file is not None:
        validated_audio = await validate_upload(
            file,
            ALLOWED_AUDIO_MIME_TYPES,
            max_mb=settings.MAX_UPLOAD_MB,
        )
        stt_res = await transcribe_audio(
            validated_audio.data,
            filename=validated_audio.filename,
            language_hint=language_hint,
            content_type=validated_audio.content_type,
            extra_vocab=extra_vocab,
            settings=settings,
        )
        if stt_res.error_code == "STT_UNAVAILABLE":
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=stt_res.error_message or "Voice transcription unavailable. Please retry.",
                headers={"X-Error-Code": "STT_UNAVAILABLE"},
            )
        transcript = stt_res.transcript
        stt_ms = stt_res.latency_ms
        stt_provider = stt_res.provider
        detected_lang = stt_res.detected_language
    else:
        transcript = clean_text_input
        stt_ms = 0
        stt_provider = "text_sample"
        detected_lang = infer_detected_language(transcript, language_hint)

    now_utc = utc_now()
    recent_doses = _load_recent_doses(session, patient_id, active_plan, now_utc)

    intent = await extract_intent(
        transcript,
        active_plan,
        language_hint=detected_lang if detected_lang != "unknown" else language_hint,
        settings=settings,
    )

    safety_started = time.perf_counter()
    decision = evaluate_care_turn(intent, active_plan, recent_doses, now_utc)
    safety_ms = max(0, int((time.perf_counter() - safety_started) * 1000))

    reply_language = (
        intent.language
        if intent.language in {"english", "urdu", "hindi", "hinglish"}
        else (patient.preferred_language or "hinglish")
    )
    composed = await compose_reply(
        decision,
        target_language=reply_language,
        settings=settings,
    )
    tts_res = await synthesize_speech(
        composed.patient_reply_text,
        language=reply_language,
        settings=settings,
    )

    # Map deterministic verdict to atomic DB dose + alert + voice audit persistence.
    dose_med_id: str | None = None
    dose_status: DoseStatus | None = None
    alert_severity: AlertSeverity | None = None
    alert_type: AlertType | None = None

    if decision.verdict_code == VerdictCode.ALLOW_AND_LOG_DOSE and decision.should_log_dose and decision.matched_med:
        dose_med_id = decision.matched_med.id
        dose_status = DoseStatus.TAKEN
        alert_severity = AlertSeverity.INFO
        alert_type = AlertType.DOSE_TAKEN
    elif decision.verdict_code == VerdictCode.BLOCK_DOUBLE_DOSE and decision.matched_med:
        dose_med_id = decision.matched_med.id
        dose_status = DoseStatus.BLOCKED_DOUBLE_DOSE
        alert_severity = AlertSeverity.WARNING
        alert_type = AlertType.DOUBLE_DOSE_BLOCKED
    elif decision.verdict_code == VerdictCode.VITAL_CRITICAL_RED_FLAG:
        alert_severity = AlertSeverity.CRITICAL
        alert_type = AlertType.VITAL_RED_FLAG
    elif decision.verdict_code == VerdictCode.VITAL_WARNING_DEVICE_GUIDE:
        alert_severity = AlertSeverity.WARNING
        alert_type = AlertType.VITAL_RED_FLAG
    elif decision.verdict_code == VerdictCode.UNKNOWN_MEDICATION_REFUSE:
        alert_severity = AlertSeverity.WARNING
        alert_type = AlertType.UNKNOWN_DRUG

    total_ms = max(0, int((time.perf_counter() - turn_started) * 1000))
    scrubbed_intent_dict = scrub_dict_pii(intent.model_dump(mode="json"))

    record_dose_decision(
        session,
        patient_id=patient_id,
        medication_rule_id=dose_med_id,
        status=dose_status,
        source=DoseSource.VOICE,
        note_en=composed.caregiver_summary_en,
        logged_at_utc=now_utc,
        alert_severity=alert_severity,
        alert_type=alert_type,
        alert_summary_en=composed.caregiver_summary_en if alert_type else None,
        alert_patient_message=composed.patient_reply_text if alert_type else None,
        voice_audit=VoiceAuditLogCreate(
            patient_id=patient_id,
            detected_language=reply_language,
            raw_transcript=transcript,
            extracted_intent_json=scrubbed_intent_dict,
            rule_verdict_code=decision.verdict_code.value,
            latency_ms=total_ms,
            stt_provider=stt_provider,
            tts_provider=tts_res.provider,
        ),
    )

    refreshed_dash = _snapshot_or_404(session, patient_id, reference_utc=now_utc)

    return VoiceTurnResponse(
        transcript=transcript,
        detected_language=reply_language,
        intent=intent,
        safety_decision=decision,
        patient_reply_text=composed.patient_reply_text,
        caregiver_summary_en=composed.caregiver_summary_en,
        audio_base64=tts_res.audio_base64,
        audio_mime_type=tts_res.mime_type,
        voice_trace=VoiceTraceTelemetry(
            stt_ms=stt_ms,
            intent_ms=intent.extractor_latency_ms,
            safety_ms=safety_ms,
            tts_ms=tts_res.latency_ms,
            total_ms=total_ms,
            providers_used={
                "stt": stt_provider,
                "intent": intent.extractor_provider,
                "composer": composed.provider,
                "tts": tts_res.provider,
            },
        ),
        dashboard=refreshed_dash,
    )
