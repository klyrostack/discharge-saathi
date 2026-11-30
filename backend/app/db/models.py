"""Core SQLModel ORM tables and Pydantic schemas for DischargeSaathi."""

from datetime import datetime, timezone
from enum import StrEnum
import re
from typing import Any, Optional
from uuid import uuid4

from pydantic import ConfigDict, field_validator
from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    TypeDecorator,
    text,
)
from sqlalchemy.orm import validates
from sqlmodel import Field, Relationship, SQLModel

from app.db.privacy import contains_raw_pii


# ---------------------------------------------------------------------------
# Portable Types & Helpers
# ---------------------------------------------------------------------------


def utc_now() -> datetime:
    """Return the current timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    """Generate a portable string UUID primary key."""
    return str(uuid4())


def ensure_utc_datetime(value: datetime) -> datetime:
    """Normalize any datetime to timezone-aware UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


class UTCDateTime(TypeDecorator):
    """Store UTC timestamps portably across SQLite and PostgreSQL."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is None:
            return None
        return ensure_utc_datetime(value)

    def process_result_value(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is None:
            return None
        return ensure_utc_datetime(value)


# ---------------------------------------------------------------------------
# Controlled Vocabularies (Enums)
# ---------------------------------------------------------------------------


class PreferredLanguage(StrEnum):
    HINGLISH = "hinglish"
    URDU = "urdu"
    HINDI = "hindi"
    ENGLISH = "english"


class CarePlanSourceType(StrEnum):
    SEEDED_DEMO = "seeded_demo"
    UPLOADED_DISCHARGE = "uploaded_discharge"


class FoodInstruction(StrEnum):
    BEFORE_MEAL = "before_meal"
    AFTER_MEAL = "after_meal"
    BEDTIME = "bedtime"
    ANYTIME = "anytime"


class DoseSlot(StrEnum):
    MORNING = "morning"
    AFTERNOON = "afternoon"
    NIGHT = "night"
    SOS = "sos"


class DoseStatus(StrEnum):
    TAKEN = "taken"
    BLOCKED_DOUBLE_DOSE = "blocked_double_dose"
    SKIPPED = "skipped"


class DoseSource(StrEnum):
    VOICE = "voice"
    PILL_CAMERA = "pill_camera"
    SEEDED_DEMO = "seeded_demo"
    MANUAL_CAREGIVER = "manual_caregiver"


class AlertSeverity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class AlertType(StrEnum):
    DOSE_TAKEN = "dose_taken"
    DOUBLE_DOSE_BLOCKED = "double_dose_blocked"
    VITAL_RED_FLAG = "vital_red_flag"
    UNKNOWN_DRUG = "unknown_drug"


# ---------------------------------------------------------------------------
# Shared Validation Helpers
# ---------------------------------------------------------------------------

_CONSECUTIVE_DIGITS_RE = re.compile(r"\d{6,}")
_MASK_CHAR_RE = re.compile(r"[*xX]")

VITAL_NUMERIC_BOUNDS: dict[str, tuple[float, float]] = {
    "spo2": (40.0, 100.0),
    "bp_sys": (40.0, 280.0),
    "bp_dia": (20.0, 200.0),
    "blood_sugar": (20.0, 800.0),
}
_VITAL_METRIC_ALIASES: dict[str, str] = {
    "spo2": "spo2",
    "oxygen": "spo2",
    "bp_sys": "bp_sys",
    "systolic": "bp_sys",
    "bp_dia": "bp_dia",
    "diastolic": "bp_dia",
    "blood_sugar": "blood_sugar",
    "sugar": "blood_sugar",
    "glucose": "blood_sugar",
}


def _require_non_blank(value: str, field_name: str, max_length: int) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} must not be empty")
    if len(cleaned) > max_length:
        raise ValueError(f"{field_name} must be at most {max_length} characters")
    return cleaned


def _require_optional_bounded_text(value: str, field_name: str, max_length: int) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string")
    cleaned = value.strip()
    if len(cleaned) > max_length:
        raise ValueError(f"{field_name} must be at most {max_length} characters")
    return cleaned


def _validate_id_or_generate(value: str | None) -> str:
    if value is None:
        return new_uuid()
    return _require_non_blank(value, "id", 64)


def _validate_enum(value: str | StrEnum, enum_cls: type[StrEnum], field_name: str) -> str:
    raw = value.value if isinstance(value, StrEnum) else value
    try:
        return enum_cls(raw).value
    except ValueError as exc:
        allowed = ", ".join(member.value for member in enum_cls)
        raise ValueError(f"{field_name} must be one of: {allowed}") from exc


def _validate_masked_phone(value: str) -> str:
    cleaned = _require_non_blank(value, "caregiver_phone_masked", 32)
    digit_count = sum(ch.isdigit() for ch in cleaned)
    has_mask = bool(_MASK_CHAR_RE.search(cleaned))
    if _CONSECUTIVE_DIGITS_RE.search(cleaned) or (digit_count >= 7 and not has_mask):
        raise ValueError("caregiver_phone_masked must mask full phone digits (e.g., ******4321)")
    return cleaned


def _validate_string_list(
    items: list[str],
    field_name: str,
    *,
    max_items: int = 50,
    max_item_length: int = 160,
    allow_empty: bool = True,
) -> list[str]:
    if not isinstance(items, list):
        raise ValueError(f"{field_name} must be a list of strings")
    if not allow_empty and not items:
        raise ValueError(f"{field_name} must contain at least one item")
    if len(items) > max_items:
        raise ValueError(f"{field_name} must contain at most {max_items} items")
    return [_require_non_blank(item, f"{field_name}[]", max_item_length) for item in items]


def _validate_dose_slots(slots: list[str]) -> list[str]:
    cleaned = _validate_string_list(
        slots,
        "dose_slots",
        max_items=4,
        max_item_length=20,
        allow_empty=False,
    )
    seen: set[str] = set()
    validated: list[str] = []
    for slot in cleaned:
        valid_slot = _validate_enum(slot, DoseSlot, "dose_slots[]")
        if valid_slot in seen:
            raise ValueError(f"Duplicate dose slot: {valid_slot}")
        seen.add(valid_slot)
        validated.append(valid_slot)
    return validated


def validate_vital_value(metric: str, value: float) -> float:
    """Validate vital numeric readings against clinical sanity bounds."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{metric} must be numeric")
    canonical = _VITAL_METRIC_ALIASES.get(metric.strip().lower())
    if canonical is None:
        raise ValueError(f"Unsupported vital metric: {metric}")
    low, high = VITAL_NUMERIC_BOUNDS[canonical]
    numeric = float(value)
    if not (low <= numeric <= high):
        raise ValueError(f"{canonical} reading {numeric} is outside sanity bounds ({low}..{high})")
    return numeric


def _validate_dict(value: dict[str, Any], field_name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{field_name} must be a dictionary")
    return dict(value)


_STRICT_VITAL_KEYS: frozenset[str] = frozenset({"spo2", "bp_sys", "bp_dia", "blood_sugar"})


def _check_nested_intent(node: Any) -> None:
    if isinstance(node, str):
        if contains_raw_pii(node):
            raise ValueError("extracted_intent_json must not contain unredacted PII")
        return
    if isinstance(node, list):
        for item in node:
            _check_nested_intent(item)
        return
    if isinstance(node, dict):
        for key, val in node.items():
            if val is not None:
                if key in _STRICT_VITAL_KEYS or (
                    key in _VITAL_METRIC_ALIASES
                    and isinstance(val, (int, float))
                    and not isinstance(val, bool)
                ):
                    validate_vital_value(key, val)
            _check_nested_intent(val)
        vital_type = node.get("vital_type")
        vital_value = node.get("vital_value")
        if (
            isinstance(vital_type, str)
            and vital_type.strip().lower() in _VITAL_METRIC_ALIASES
            and vital_value is not None
        ):
            validate_vital_value(vital_type, vital_value)


def _validate_intent_json(value: dict[str, Any]) -> dict[str, Any]:
    cleaned = _validate_dict(value, "extracted_intent_json")
    _check_nested_intent(cleaned)
    return cleaned


def _validate_transcript(value: str) -> str:
    cleaned = _require_optional_bounded_text(value, "raw_transcript", 2000)
    if cleaned.lower().startswith("data:audio/"):
        raise ValueError("raw_transcript must not contain raw audio blobs")
    if contains_raw_pii(cleaned):
        raise ValueError(
            "raw_transcript must be scrubbed of Aadhaar or phone/email PII before logging"
        )
    return cleaned


# ---------------------------------------------------------------------------
# Pydantic / SQLModel Schemas (Separated from ORM Table Classes)
# ---------------------------------------------------------------------------


class _SchemaBase(SQLModel):
    model_config = ConfigDict(str_strip_whitespace=True)


class _CreateIdMixin(_SchemaBase):
    id: str = Field(default_factory=new_uuid, min_length=1, max_length=64)

    @field_validator("id", mode="before")
    @classmethod
    def _v_id(cls, v: str | None) -> str:
        return new_uuid() if v is None else v


class _ReadSchemaBase(_SchemaBase):
    model_config = ConfigDict(str_strip_whitespace=True, from_attributes=True)


class PatientBase(_SchemaBase):
    display_name: str = Field(min_length=1, max_length=120)
    age: int = Field(ge=0, le=130)
    preferred_language: PreferredLanguage
    caregiver_name: str = Field(min_length=1, max_length=120)
    caregiver_phone_masked: str = Field(min_length=1, max_length=32)
    condition_summary: str = Field(min_length=1, max_length=500)

    @field_validator("caregiver_phone_masked")
    @classmethod
    def _v_phone(cls, v: str) -> str:
        return _validate_masked_phone(v)


class PatientCreate(_CreateIdMixin, PatientBase):
    pass


class PatientRead(_ReadSchemaBase, PatientBase):
    id: str
    created_at: datetime


class CarePlanBase(_SchemaBase):
    patient_id: str = Field(min_length=1, max_length=64)
    discharge_date: str = Field(min_length=1, max_length=32)
    hospital_note_summary: str = Field(min_length=1, max_length=2000)
    source_type: CarePlanSourceType
    is_active: bool = True
    red_flag_symptoms: list[str] = Field(default_factory=list)

    @field_validator("red_flag_symptoms")
    @classmethod
    def _v_red_flags(cls, v: list[str]) -> list[str]:
        return _validate_string_list(v, "red_flag_symptoms")


class CarePlanCreate(_CreateIdMixin, CarePlanBase):
    pass


class CarePlanRead(_ReadSchemaBase, CarePlanBase):
    id: str
    created_at: datetime


class MedicationRuleBase(_SchemaBase):
    care_plan_id: str = Field(min_length=1, max_length=64)
    drug_name: str = Field(min_length=1, max_length=160)
    generic_name: str = Field(min_length=1, max_length=200)
    aliases: list[str] = Field(default_factory=list)
    visual_description: str = Field(min_length=1, max_length=300)
    dose_slots: list[str] = Field(min_length=1)
    food_instruction: FoodInstruction
    min_interval_hours: float = Field(ge=1.0, le=168.0)
    dosage_text: str = Field(min_length=1, max_length=120)
    purpose_simple: str = Field(min_length=1, max_length=160)

    @field_validator("aliases")
    @classmethod
    def _v_aliases(cls, v: list[str]) -> list[str]:
        return _validate_string_list(v, "aliases")

    @field_validator("dose_slots")
    @classmethod
    def _v_slots(cls, v: list[str]) -> list[str]:
        return _validate_dose_slots(v)


class MedicationRuleCreate(_CreateIdMixin, MedicationRuleBase):
    pass


class MedicationRuleRead(_ReadSchemaBase, MedicationRuleBase):
    id: str


class DeviceRuleBase(_SchemaBase):
    care_plan_id: str = Field(min_length=1, max_length=64)
    device_name: str = Field(min_length=1, max_length=160)
    aliases: list[str] = Field(default_factory=list)
    normal_range_text: str = Field(min_length=1, max_length=160)
    warning_threshold: dict[str, Any] = Field(default_factory=dict)
    critical_threshold: dict[str, Any] = Field(default_factory=dict)
    action_instruction_en: str = Field(min_length=1, max_length=500)
    action_instruction_hinglish: str = Field(min_length=1, max_length=500)

    @field_validator("aliases")
    @classmethod
    def _v_aliases(cls, v: list[str]) -> list[str]:
        return _validate_string_list(v, "aliases")

    @field_validator("warning_threshold", "critical_threshold")
    @classmethod
    def _v_threshold(cls, v: dict[str, Any]) -> dict[str, Any]:
        return _validate_dict(v, "threshold")


class DeviceRuleCreate(_CreateIdMixin, DeviceRuleBase):
    pass


class DeviceRuleRead(_ReadSchemaBase, DeviceRuleBase):
    id: str


class DoseLogBase(_SchemaBase):
    patient_id: str = Field(min_length=1, max_length=64)
    medication_rule_id: str = Field(min_length=1, max_length=64)
    slot: DoseSlot
    status: DoseStatus
    source: DoseSource
    note_en: str = Field(default="", max_length=500)


class DoseLogCreate(_CreateIdMixin, DoseLogBase):
    logged_at_utc: datetime = Field(default_factory=utc_now)

    @field_validator("logged_at_utc", mode="before")
    @classmethod
    def _v_logged_at(cls, v: datetime | None) -> datetime:
        return utc_now() if v is None else v


class DoseLogRead(_ReadSchemaBase, DoseLogBase):
    id: str
    logged_at_utc: datetime


class AlertEventBase(_SchemaBase):
    patient_id: str = Field(min_length=1, max_length=64)
    severity: AlertSeverity
    alert_type: AlertType
    summary_en: str = Field(min_length=1, max_length=500)
    patient_message: str = Field(min_length=1, max_length=1000)
    whatsapp_dispatched: bool = False


class AlertEventCreate(_CreateIdMixin, AlertEventBase):
    pass


class AlertEventRead(_ReadSchemaBase, AlertEventBase):
    id: str
    created_at: datetime


class VoiceAuditLogBase(_SchemaBase):
    patient_id: str = Field(min_length=1, max_length=64)
    detected_language: str = Field(min_length=1, max_length=32)
    raw_transcript: str = Field(default="", max_length=2000)
    extracted_intent_json: dict[str, Any] = Field(default_factory=dict)
    rule_verdict_code: str = Field(min_length=1, max_length=64)
    latency_ms: int = Field(ge=0)
    stt_provider: str = Field(min_length=1, max_length=64)
    tts_provider: str = Field(min_length=1, max_length=64)

    @field_validator("raw_transcript")
    @classmethod
    def _v_transcript(cls, v: str) -> str:
        return _validate_transcript(v)

    @field_validator("extracted_intent_json")
    @classmethod
    def _v_intent(cls, v: dict[str, Any]) -> dict[str, Any]:
        return _validate_intent_json(v)


class VitalReading(_SchemaBase):
    """Validated vital sign reading enforcing clinical sanity bounds."""

    spo2: Optional[float] = Field(default=None, ge=40.0, le=100.0)
    bp_sys: Optional[float] = Field(default=None, ge=40.0, le=280.0)
    bp_dia: Optional[float] = Field(default=None, ge=20.0, le=200.0)
    blood_sugar: Optional[float] = Field(default=None, ge=20.0, le=800.0)


class VoiceAuditLogCreate(_CreateIdMixin, VoiceAuditLogBase):
    pass


class VoiceAuditLogRead(_ReadSchemaBase, VoiceAuditLogBase):
    id: str
    created_at: datetime


# ---------------------------------------------------------------------------
# ORM Table Models
# ---------------------------------------------------------------------------


class Patient(SQLModel, table=True):
    __tablename__ = "patients"
    __table_args__ = (
        CheckConstraint("age >= 0 AND age <= 130", name="ck_patients_age_range"),
        CheckConstraint(
            "preferred_language IN ('hinglish', 'urdu', 'hindi', 'english')",
            name="ck_patients_preferred_language",
        ),
    )

    id: str = Field(
        default_factory=new_uuid,
        sa_column=Column(String(64), primary_key=True, nullable=False),
    )
    display_name: str = Field(sa_column=Column(String(120), nullable=False))
    age: int = Field(sa_column=Column(Integer, nullable=False))
    preferred_language: str = Field(sa_column=Column(String(20), nullable=False))
    caregiver_name: str = Field(sa_column=Column(String(120), nullable=False))
    caregiver_phone_masked: str = Field(sa_column=Column(String(32), nullable=False))
    condition_summary: str = Field(sa_column=Column(String(500), nullable=False))
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(UTCDateTime(), nullable=False),
    )

    care_plans: list["CarePlan"] = Relationship(
        back_populates="patient",
        sa_relationship_kwargs={"passive_deletes": "all"},
    )
    dose_logs: list["DoseLog"] = Relationship(
        back_populates="patient",
        sa_relationship_kwargs={"passive_deletes": "all"},
    )
    alert_events: list["AlertEvent"] = Relationship(
        back_populates="patient",
        sa_relationship_kwargs={"passive_deletes": "all"},
    )
    voice_audit_logs: list["VoiceAuditLog"] = Relationship(
        back_populates="patient",
        sa_relationship_kwargs={"passive_deletes": "all"},
    )

    @validates("id")
    def _validate_id(self, _key: str, value: str | None) -> str:
        return _validate_id_or_generate(value)

    @validates("display_name", "caregiver_name")
    def _validate_names(self, key: str, value: str) -> str:
        return _require_non_blank(value, key, 120)

    @validates("condition_summary")
    def _validate_condition_summary(self, key: str, value: str) -> str:
        return _require_non_blank(value, key, 500)

    @validates("age")
    def _validate_age(self, _key: str, value: int) -> int:
        if not isinstance(value, int) or isinstance(value, bool) or not (0 <= value <= 130):
            raise ValueError("age must be an integer between 0 and 130")
        return value

    @validates("preferred_language")
    def _validate_language(self, key: str, value: str) -> str:
        return _validate_enum(value, PreferredLanguage, key)

    @validates("caregiver_phone_masked")
    def _validate_phone(self, _key: str, value: str) -> str:
        return _validate_masked_phone(value)

    @validates("created_at")
    def _validate_created_at(self, _key: str, value: datetime | None) -> datetime:
        return ensure_utc_datetime(value) if value is not None else utc_now()


class CarePlan(SQLModel, table=True):
    __tablename__ = "care_plans"
    __table_args__ = (
        CheckConstraint(
            "source_type IN ('seeded_demo', 'uploaded_discharge')",
            name="ck_care_plans_source_type",
        ),
        Index(
            "uq_one_active_care_plan_per_patient",
            "patient_id",
            unique=True,
            sqlite_where=text("is_active = 1"),
            postgresql_where=text("is_active = true"),
        ),
    )

    id: str = Field(
        default_factory=new_uuid,
        sa_column=Column(String(64), primary_key=True, nullable=False),
    )
    patient_id: str = Field(
        sa_column=Column(
            String(64),
            ForeignKey("patients.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        )
    )
    discharge_date: str = Field(sa_column=Column(String(32), nullable=False))
    hospital_note_summary: str = Field(sa_column=Column(String(2000), nullable=False))
    source_type: str = Field(sa_column=Column(String(32), nullable=False))
    is_active: bool = Field(
        default=True,
        sa_column=Column(Boolean, nullable=False, default=True),
    )
    red_flag_symptoms: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSON, nullable=False),
    )
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(UTCDateTime(), nullable=False),
    )

    patient: Optional[Patient] = Relationship(back_populates="care_plans")
    medication_rules: list["MedicationRule"] = Relationship(
        back_populates="care_plan",
        sa_relationship_kwargs={"passive_deletes": "all"},
    )
    device_rules: list["DeviceRule"] = Relationship(
        back_populates="care_plan",
        sa_relationship_kwargs={"passive_deletes": "all"},
    )

    @validates("id")
    def _validate_id(self, _key: str, value: str | None) -> str:
        return _validate_id_or_generate(value)

    @validates("patient_id")
    def _validate_patient_id(self, key: str, value: str) -> str:
        return _require_non_blank(value, key, 64)

    @validates("discharge_date")
    def _validate_discharge_date(self, key: str, value: str) -> str:
        return _require_non_blank(value, key, 32)

    @validates("hospital_note_summary")
    def _validate_note_summary(self, key: str, value: str) -> str:
        return _require_non_blank(value, key, 2000)

    @validates("source_type")
    def _validate_source_type(self, key: str, value: str) -> str:
        return _validate_enum(value, CarePlanSourceType, key)

    @validates("red_flag_symptoms")
    def _validate_red_flags(self, key: str, value: list[str]) -> list[str]:
        return _validate_string_list(value, key)

    @validates("created_at")
    def _validate_created_at(self, _key: str, value: datetime | None) -> datetime:
        return ensure_utc_datetime(value) if value is not None else utc_now()


class MedicationRule(SQLModel, table=True):
    __tablename__ = "medication_rules"
    __table_args__ = (
        CheckConstraint(
            "food_instruction IN ('before_meal', 'after_meal', 'bedtime', 'anytime')",
            name="ck_medication_rules_food_instruction",
        ),
        CheckConstraint(
            "min_interval_hours >= 1.0 AND min_interval_hours <= 168.0",
            name="ck_medication_rules_min_interval_hours",
        ),
    )

    id: str = Field(
        default_factory=new_uuid,
        sa_column=Column(String(64), primary_key=True, nullable=False),
    )
    care_plan_id: str = Field(
        sa_column=Column(
            String(64),
            ForeignKey("care_plans.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        )
    )
    drug_name: str = Field(sa_column=Column(String(160), nullable=False))
    generic_name: str = Field(sa_column=Column(String(200), nullable=False))
    aliases: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSON, nullable=False),
    )
    visual_description: str = Field(sa_column=Column(String(300), nullable=False))
    dose_slots: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSON, nullable=False),
    )
    food_instruction: str = Field(sa_column=Column(String(24), nullable=False))
    min_interval_hours: float = Field(sa_column=Column(Float, nullable=False))
    dosage_text: str = Field(sa_column=Column(String(120), nullable=False))
    purpose_simple: str = Field(sa_column=Column(String(160), nullable=False))

    care_plan: Optional[CarePlan] = Relationship(back_populates="medication_rules")
    dose_logs: list["DoseLog"] = Relationship(
        back_populates="medication_rule",
        sa_relationship_kwargs={"passive_deletes": "all"},
    )

    @validates("id")
    def _validate_id(self, _key: str, value: str | None) -> str:
        return _validate_id_or_generate(value)

    @validates("care_plan_id")
    def _validate_care_plan_id(self, key: str, value: str) -> str:
        return _require_non_blank(value, key, 64)

    @validates("drug_name", "purpose_simple")
    def _validate_short_text(self, key: str, value: str) -> str:
        return _require_non_blank(value, key, 160)

    @validates("generic_name")
    def _validate_generic(self, key: str, value: str) -> str:
        return _require_non_blank(value, key, 200)

    @validates("visual_description")
    def _validate_visual(self, key: str, value: str) -> str:
        return _require_non_blank(value, key, 300)

    @validates("dosage_text")
    def _validate_dosage(self, key: str, value: str) -> str:
        return _require_non_blank(value, key, 120)

    @validates("aliases")
    def _validate_aliases(self, key: str, value: list[str]) -> list[str]:
        return _validate_string_list(value, key)

    @validates("dose_slots")
    def _validate_slots(self, _key: str, value: list[str]) -> list[str]:
        return _validate_dose_slots(value)

    @validates("food_instruction")
    def _validate_food(self, key: str, value: str) -> str:
        return _validate_enum(value, FoodInstruction, key)

    @validates("min_interval_hours")
    def _validate_interval(self, _key: str, value: float) -> float:
        if (
            not isinstance(value, (int, float))
            or isinstance(value, bool)
            or not (1.0 <= float(value) <= 168.0)
        ):
            raise ValueError("min_interval_hours must be between 1.0 and 168.0")
        return float(value)


class DeviceRule(SQLModel, table=True):
    __tablename__ = "device_rules"

    id: str = Field(
        default_factory=new_uuid,
        sa_column=Column(String(64), primary_key=True, nullable=False),
    )
    care_plan_id: str = Field(
        sa_column=Column(
            String(64),
            ForeignKey("care_plans.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        )
    )
    device_name: str = Field(sa_column=Column(String(160), nullable=False))
    aliases: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSON, nullable=False),
    )
    normal_range_text: str = Field(sa_column=Column(String(160), nullable=False))
    warning_threshold: dict[str, Any] = Field(
        default_factory=dict,
        sa_column=Column(JSON, nullable=False),
    )
    critical_threshold: dict[str, Any] = Field(
        default_factory=dict,
        sa_column=Column(JSON, nullable=False),
    )
    action_instruction_en: str = Field(sa_column=Column(String(500), nullable=False))
    action_instruction_hinglish: str = Field(sa_column=Column(String(500), nullable=False))

    care_plan: Optional[CarePlan] = Relationship(back_populates="device_rules")

    @validates("id")
    def _validate_id(self, _key: str, value: str | None) -> str:
        return _validate_id_or_generate(value)

    @validates("care_plan_id")
    def _validate_care_plan_id(self, key: str, value: str) -> str:
        return _require_non_blank(value, key, 64)

    @validates("device_name", "normal_range_text")
    def _validate_device_fields(self, key: str, value: str) -> str:
        return _require_non_blank(value, key, 160)

    @validates("action_instruction_en", "action_instruction_hinglish")
    def _validate_instructions(self, key: str, value: str) -> str:
        return _require_non_blank(value, key, 500)

    @validates("aliases")
    def _validate_aliases(self, key: str, value: list[str]) -> list[str]:
        return _validate_string_list(value, key)

    @validates("warning_threshold", "critical_threshold")
    def _validate_thresholds(self, key: str, value: dict[str, Any]) -> dict[str, Any]:
        return _validate_dict(value, key)


class DoseLog(SQLModel, table=True):
    __tablename__ = "dose_logs"
    __table_args__ = (
        CheckConstraint(
            "slot IN ('morning', 'afternoon', 'night', 'sos')",
            name="ck_dose_logs_slot",
        ),
        CheckConstraint(
            "status IN ('taken', 'blocked_double_dose', 'skipped')",
            name="ck_dose_logs_status",
        ),
        CheckConstraint(
            "source IN ('voice', 'pill_camera', 'seeded_demo', 'manual_caregiver')",
            name="ck_dose_logs_source",
        ),
        Index("ix_dose_logs_patient_logged", "patient_id", "logged_at_utc"),
    )

    id: str = Field(
        default_factory=new_uuid,
        sa_column=Column(String(64), primary_key=True, nullable=False),
    )
    patient_id: str = Field(
        sa_column=Column(
            String(64),
            ForeignKey("patients.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        )
    )
    medication_rule_id: str = Field(
        sa_column=Column(
            String(64),
            ForeignKey("medication_rules.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        )
    )
    slot: str = Field(sa_column=Column(String(20), nullable=False))
    status: str = Field(sa_column=Column(String(32), nullable=False))
    source: str = Field(sa_column=Column(String(32), nullable=False))
    logged_at_utc: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(UTCDateTime(), nullable=False, index=True),
    )
    note_en: str = Field(default="", sa_column=Column(String(500), nullable=False))

    patient: Optional[Patient] = Relationship(back_populates="dose_logs")
    medication_rule: Optional[MedicationRule] = Relationship(back_populates="dose_logs")

    @validates("id")
    def _validate_id(self, _key: str, value: str | None) -> str:
        return _validate_id_or_generate(value)

    @validates("patient_id", "medication_rule_id")
    def _validate_fk(self, key: str, value: str) -> str:
        return _require_non_blank(value, key, 64)

    @validates("slot")
    def _validate_slot(self, key: str, value: str) -> str:
        return _validate_enum(value, DoseSlot, key)

    @validates("status")
    def _validate_status(self, key: str, value: str) -> str:
        return _validate_enum(value, DoseStatus, key)

    @validates("source")
    def _validate_source(self, key: str, value: str) -> str:
        return _validate_enum(value, DoseSource, key)

    @validates("logged_at_utc")
    def _validate_logged_at(self, _key: str, value: datetime | None) -> datetime:
        return ensure_utc_datetime(value) if value is not None else utc_now()

    @validates("note_en")
    def _validate_note(self, key: str, value: str) -> str:
        return _require_optional_bounded_text(value, key, 500)


class AlertEvent(SQLModel, table=True):
    __tablename__ = "alert_events"
    __table_args__ = (
        CheckConstraint(
            "severity IN ('info', 'warning', 'critical')",
            name="ck_alert_events_severity",
        ),
        CheckConstraint(
            "alert_type IN ('dose_taken', 'double_dose_blocked', 'vital_red_flag', 'unknown_drug')",
            name="ck_alert_events_alert_type",
        ),
        Index("ix_alert_events_patient_created", "patient_id", "created_at"),
    )

    id: str = Field(
        default_factory=new_uuid,
        sa_column=Column(String(64), primary_key=True, nullable=False),
    )
    patient_id: str = Field(
        sa_column=Column(
            String(64),
            ForeignKey("patients.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        )
    )
    severity: str = Field(sa_column=Column(String(20), nullable=False))
    alert_type: str = Field(sa_column=Column(String(32), nullable=False))
    summary_en: str = Field(sa_column=Column(String(500), nullable=False))
    patient_message: str = Field(sa_column=Column(String(1000), nullable=False))
    whatsapp_dispatched: bool = Field(
        default=False,
        sa_column=Column(Boolean, nullable=False, default=False),
    )
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(UTCDateTime(), nullable=False, index=True),
    )

    patient: Optional[Patient] = Relationship(back_populates="alert_events")

    @validates("id")
    def _validate_id(self, _key: str, value: str | None) -> str:
        return _validate_id_or_generate(value)

    @validates("patient_id")
    def _validate_fk(self, key: str, value: str) -> str:
        return _require_non_blank(value, key, 64)

    @validates("severity")
    def _validate_severity(self, key: str, value: str) -> str:
        return _validate_enum(value, AlertSeverity, key)

    @validates("alert_type")
    def _validate_alert_type(self, key: str, value: str) -> str:
        return _validate_enum(value, AlertType, key)

    @validates("summary_en")
    def _validate_summary(self, key: str, value: str) -> str:
        return _require_non_blank(value, key, 500)

    @validates("patient_message")
    def _validate_patient_message(self, key: str, value: str) -> str:
        return _require_non_blank(value, key, 1000)

    @validates("created_at")
    def _validate_created_at(self, _key: str, value: datetime | None) -> datetime:
        return ensure_utc_datetime(value) if value is not None else utc_now()


class VoiceAuditLog(SQLModel, table=True):
    __tablename__ = "voice_audit_logs"
    __table_args__ = (
        CheckConstraint("latency_ms >= 0", name="ck_voice_audit_logs_latency_ms"),
        Index("ix_voice_audit_logs_patient_created", "patient_id", "created_at"),
    )

    id: str = Field(
        default_factory=new_uuid,
        sa_column=Column(String(64), primary_key=True, nullable=False),
    )
    patient_id: str = Field(
        sa_column=Column(
            String(64),
            ForeignKey("patients.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        )
    )
    detected_language: str = Field(sa_column=Column(String(32), nullable=False))
    raw_transcript: str = Field(default="", sa_column=Column(String(2000), nullable=False))
    extracted_intent_json: dict[str, Any] = Field(
        default_factory=dict,
        sa_column=Column(JSON, nullable=False),
    )
    rule_verdict_code: str = Field(sa_column=Column(String(64), nullable=False))
    latency_ms: int = Field(sa_column=Column(Integer, nullable=False))
    stt_provider: str = Field(sa_column=Column(String(64), nullable=False))
    tts_provider: str = Field(sa_column=Column(String(64), nullable=False))
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(UTCDateTime(), nullable=False, index=True),
    )

    patient: Optional[Patient] = Relationship(back_populates="voice_audit_logs")

    @validates("id")
    def _validate_id(self, _key: str, value: str | None) -> str:
        return _validate_id_or_generate(value)

    @validates("patient_id")
    def _validate_fk(self, key: str, value: str) -> str:
        return _require_non_blank(value, key, 64)

    @validates("detected_language")
    def _validate_lang(self, key: str, value: str) -> str:
        return _require_non_blank(value, key, 32)

    @validates("raw_transcript")
    def _validate_raw_transcript(self, _key: str, value: str) -> str:
        return _validate_transcript(value)

    @validates("rule_verdict_code", "stt_provider", "tts_provider")
    def _validate_code_fields(self, key: str, value: str) -> str:
        return _require_non_blank(value, key, 64)

    @validates("extracted_intent_json")
    def _validate_intent_json_col(self, _key: str, value: dict[str, Any]) -> dict[str, Any]:
        return _validate_intent_json(value)

    @validates("latency_ms")
    def _validate_latency(self, _key: str, value: int) -> int:
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise ValueError("latency_ms must be a non-negative integer")
        return value

    @validates("created_at")
    def _validate_created_at(self, _key: str, value: datetime | None) -> datetime:
        return ensure_utc_datetime(value) if value is not None else utc_now()
