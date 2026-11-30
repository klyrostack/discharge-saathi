"""Backend API Pydantic request and response contracts."""

from typing import Annotated, Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.db.models import (
    CarePlanSourceType,
    DoseSlot,
    FoodInstruction,
)
from app.db.repository import DashboardSnapshot
from app.schemas.safety import IntentExtraction, SafetyDecision

NonBlankShortStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]


class HealthResponse(BaseModel):
    """Health and AI provider availability status (boolean flags only, never keys)."""

    status: Literal["ok", "degraded"]
    database: Literal["ok", "error"]
    providers: dict[str, bool]


class ErrorResponse(BaseModel):
    """Sanitized JSON error payload."""

    error: str
    code: str


class MedicationRuleInput(BaseModel):
    """Medication rule payload submitted when saving/activating a CarePlan."""

    model_config = ConfigDict(str_strip_whitespace=True)

    id: Optional[str] = Field(default=None, min_length=1, max_length=64)
    drug_name: str = Field(min_length=1, max_length=160)
    generic_name: str = Field(min_length=1, max_length=200)
    aliases: list[NonBlankShortStr] = Field(default_factory=list, max_length=50)
    visual_description: str = Field(min_length=1, max_length=300)
    dose_slots: list[DoseSlot] = Field(min_length=1, max_length=4)
    food_instruction: FoodInstruction
    min_interval_hours: float = Field(ge=1.0, le=168.0)
    dosage_text: str = Field(min_length=1, max_length=120)
    purpose_simple: str = Field(min_length=1, max_length=160)

    @field_validator("dose_slots")
    @classmethod
    def _unique_slots(cls, slots: list[DoseSlot]) -> list[DoseSlot]:
        if len(set(slots)) != len(slots):
            raise ValueError("Duplicate dose slots are not allowed")
        return slots


class DeviceRuleInput(BaseModel):
    """Home device / vital monitoring rule payload for a CarePlan."""

    model_config = ConfigDict(str_strip_whitespace=True)

    id: Optional[str] = Field(default=None, min_length=1, max_length=64)
    device_name: str = Field(min_length=1, max_length=160)
    aliases: list[NonBlankShortStr] = Field(default_factory=list, max_length=50)
    normal_range_text: str = Field(min_length=1, max_length=160)
    warning_threshold: dict[str, Any] = Field(default_factory=dict)
    critical_threshold: dict[str, Any] = Field(default_factory=dict)
    action_instruction_en: str = Field(min_length=1, max_length=500)
    action_instruction_hinglish: str = Field(min_length=1, max_length=500)


class CarePlanUpsertRequest(BaseModel):
    """Confirmed or edited CarePlan submission to activate for a patient."""

    model_config = ConfigDict(str_strip_whitespace=True)

    id: Optional[str] = Field(default=None, min_length=1, max_length=64)
    discharge_date: str = Field(min_length=1, max_length=32)
    hospital_note_summary: str = Field(min_length=1, max_length=2000)
    source_type: CarePlanSourceType = CarePlanSourceType.UPLOADED_DISCHARGE
    red_flag_symptoms: list[NonBlankShortStr] = Field(default_factory=list, max_length=50)
    medications: list[MedicationRuleInput] = Field(default_factory=list)
    devices: list[DeviceRuleInput] = Field(default_factory=list)


class VoiceTraceTelemetry(BaseModel):
    """Per-stage latency and provider audit telemetry for the Judge Voice Trace panel."""

    stt_ms: int = Field(ge=0)
    intent_ms: int = Field(ge=0)
    safety_ms: int = Field(ge=0)
    tts_ms: int = Field(ge=0)
    total_ms: int = Field(ge=0)
    providers_used: dict[str, str]


class VoiceTurnResponse(BaseModel):
    """End-to-end voice turn result combining safety, spoken audio, and caregiver dashboard."""

    model_config = ConfigDict(from_attributes=True)

    transcript: str
    detected_language: str
    intent: IntentExtraction
    safety_decision: SafetyDecision
    patient_reply_text: str
    caregiver_summary_en: str
    audio_base64: Optional[str] = None
    audio_mime_type: Optional[str] = None
    voice_trace: VoiceTraceTelemetry
    dashboard: DashboardSnapshot


__all__ = [
    "CarePlanUpsertRequest",
    "DashboardSnapshot",
    "DeviceRuleInput",
    "ErrorResponse",
    "HealthResponse",
    "MedicationRuleInput",
    "VoiceTraceTelemetry",
    "VoiceTurnResponse",
]
