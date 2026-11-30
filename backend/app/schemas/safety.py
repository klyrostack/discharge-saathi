"""Pydantic schemas for grounded intent extraction and deterministic safety verdicts."""

from enum import StrEnum
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.db.models import DoseSlot, MedicationRuleRead, VitalReading


class IntentKind(StrEnum):
    """Canonical structured intents extracted from patient speech."""

    CHECK_DOSE = "check_dose"
    CONFIRM_TAKE = "confirm_take"
    CHECK_HISTORY = "check_history"
    REPORT_VITAL = "report_vital"
    REPORT_SYMPTOM = "report_symptom"
    ASK_SCHEDULE = "ask_schedule"
    DEVICE_HELP = "device_help"
    UNCERTAIN = "uncertain"


class VerdictCode(StrEnum):
    """Deterministic clinical safety verdicts (never overridden by LLM)."""

    ALLOW_AND_LOG_DOSE = "ALLOW_AND_LOG_DOSE"
    DOSE_INFO_ALREADY_TAKEN = "DOSE_INFO_ALREADY_TAKEN"
    BLOCK_DOUBLE_DOSE = "BLOCK_DOUBLE_DOSE"
    WARN_WRONG_TIME_SLOT = "WARN_WRONG_TIME_SLOT"
    VITAL_CRITICAL_RED_FLAG = "VITAL_CRITICAL_RED_FLAG"
    VITAL_WARNING_DEVICE_GUIDE = "VITAL_WARNING_DEVICE_GUIDE"
    VITAL_NORMAL = "VITAL_NORMAL"
    UNKNOWN_MEDICATION_REFUSE = "UNKNOWN_MEDICATION_REFUSE"
    GENERAL_SCHEDULE_SUMMARY = "GENERAL_SCHEDULE_SUMMARY"
    NEED_CLARIFICATION = "NEED_CLARIFICATION"


class IntentExtraction(BaseModel):
    """Untrusted structured extraction from spoken Hinglish/Urdu/Hindi/English."""

    model_config = ConfigDict(str_strip_whitespace=True)

    intent: IntentKind = IntentKind.UNCERTAIN
    medication_query: Optional[str] = Field(default=None, max_length=200)
    requested_slot: Optional[DoseSlot] = None
    symptoms: list[str] = Field(default_factory=list, max_length=20)
    vitals: VitalReading = Field(default_factory=VitalReading)
    device_query: Optional[str] = Field(default=None, max_length=160)
    language: str = Field(default="hinglish", max_length=32)
    raw_utterance: str = Field(default="", max_length=2000)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    user_self_corrected: bool = False
    extractor_provider: str = Field(default="deterministic", max_length=64)
    extractor_latency_ms: int = Field(default=0, ge=0)


class SafetyDecision(BaseModel):
    """Deterministic clinical output controlling DB writes, alerts, and response facts."""

    model_config = ConfigDict(from_attributes=True)

    verdict_code: VerdictCode
    is_safe: bool
    should_log_dose: bool = False
    should_log_blocked_attempt: bool = False
    matched_med: Optional[MedicationRuleRead] = None
    blocked_reason_en: Optional[str] = None
    last_taken_ist_str: Optional[str] = None
    device_instruction: Optional[str] = None
    escalate_caregiver: bool = False
    call_108: bool = False
    facts_for_composer: dict[str, Any] = Field(default_factory=dict)


SafetyVerdict = SafetyDecision
