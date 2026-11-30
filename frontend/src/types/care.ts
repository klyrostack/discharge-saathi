/**
 * Strict TypeScript mirrors of Backend Pydantic schemas (`app/db/models.py`,
 * `app/schemas/api.py`, `app/schemas/safety.py`, `app/services/vision_service.py`).
 */

export type PreferredLanguage = "hinglish" | "urdu" | "hindi" | "english";
export type LanguageMode = "auto" | PreferredLanguage;

export type CarePlanSourceType = "seeded_demo" | "uploaded_discharge";
export type FoodInstruction = "before_meal" | "after_meal" | "bedtime" | "anytime";
export type DoseSlot = "morning" | "afternoon" | "night" | "sos";
export type DoseStatus = "taken" | "blocked_double_dose" | "skipped";
export type DoseSource = "voice" | "pill_camera" | "seeded_demo" | "manual_caregiver";
export type AlertSeverity = "info" | "warning" | "critical";
export type AlertType =
  | "dose_taken"
  | "double_dose_blocked"
  | "vital_red_flag"
  | "unknown_drug";

export type IntentKind =
  | "check_dose"
  | "confirm_take"
  | "check_history"
  | "report_vital"
  | "report_symptom"
  | "ask_schedule"
  | "device_help"
  | "uncertain";

export type VerdictCode =
  | "ALLOW_AND_LOG_DOSE"
  | "DOSE_INFO_ALREADY_TAKEN"
  | "BLOCK_DOUBLE_DOSE"
  | "WARN_WRONG_TIME_SLOT"
  | "VITAL_CRITICAL_RED_FLAG"
  | "VITAL_WARNING_DEVICE_GUIDE"
  | "VITAL_NORMAL"
  | "UNKNOWN_MEDICATION_REFUSE"
  | "GENERAL_SCHEDULE_SUMMARY"
  | "NEED_CLARIFICATION";

export interface PatientRead {
  id: string;
  created_at: string;
  display_name: string;
  age: number;
  preferred_language: PreferredLanguage;
  caregiver_name: string;
  caregiver_phone_masked: string;
  condition_summary: string;
}

/** Alias referenced by Frontend Architecture & Feature specs. */
export type PatientProfile = PatientRead;

export interface CarePlanRead {
  id: string;
  created_at: string;
  patient_id: string;
  discharge_date: string;
  hospital_note_summary: string;
  source_type: CarePlanSourceType;
  is_active: boolean;
  red_flag_symptoms: string[];
}

export interface MedicationRuleRead {
  id: string;
  care_plan_id: string;
  drug_name: string;
  generic_name: string;
  aliases: string[];
  visual_description: string;
  dose_slots: DoseSlot[];
  food_instruction: FoodInstruction;
  min_interval_hours: number;
  dosage_text: string;
  purpose_simple: string;
}

/** Alias referenced by Frontend Feature 1 spec. */
export type MedicationRule = MedicationRuleRead;

export interface DeviceRuleRead {
  id: string;
  care_plan_id: string;
  device_name: string;
  aliases: string[];
  normal_range_text: string;
  warning_threshold: Record<string, unknown>;
  critical_threshold: Record<string, unknown>;
  action_instruction_en: string;
  action_instruction_hinglish: string;
}

export interface DoseLogRead {
  id: string;
  patient_id: string;
  medication_rule_id: string;
  slot: DoseSlot;
  status: DoseStatus;
  source: DoseSource;
  note_en: string;
  logged_at_utc: string;
}

/** Alias referenced by Frontend Feature 1 spec. */
export type DoseLogEntry = DoseLogRead;

export interface AlertEventRead {
  id: string;
  created_at: string;
  patient_id: string;
  severity: AlertSeverity;
  alert_type: AlertType;
  summary_en: string;
  patient_message: string;
  whatsapp_dispatched: boolean;
}

/** Alias referenced by Frontend Feature 1 spec. */
export type AlertEvent = AlertEventRead;

export interface VitalReading {
  spo2: number | null;
  bp_sys: number | null;
  bp_dia: number | null;
  blood_sugar: number | null;
}

export interface VoiceAuditLogRead {
  id: string;
  created_at: string;
  patient_id: string;
  detected_language: string;
  raw_transcript: string;
  extracted_intent_json: Record<string, unknown>;
  rule_verdict_code: string;
  latency_ms: number;
  stt_provider: string;
  tts_provider: string;
}

export type MedicationScheduleStatus = "taken" | "due_now" | "upcoming";

export interface MedicationScheduleItem {
  medication: MedicationRuleRead;
  status: MedicationScheduleStatus;
  taken_at_utc: string | null;
  taken_at_ist_label: string | null;
  blocked_attempt_count: number;
  locked_until_utc: string | null;
}

export interface WhatsAppSummary {
  patient_id: string;
  patient_name: string;
  summary_text: string;
  wa_me_url: string;
  has_critical_alerts: boolean;
  generated_at_ist: string;
}

export interface DashboardSnapshot {
  patient: PatientRead;
  active_care_plan: CarePlanRead | null;
  current_ist_slot: DoseSlot;
  medication_schedule: MedicationScheduleItem[];
  device_rules: DeviceRuleRead[];
  alerts: AlertEventRead[];
  latest_voice_audit: VoiceAuditLogRead | null;
  whatsapp_summary: WhatsAppSummary | null;
}

export interface HealthResponse {
  status: "ok" | "degraded";
  database: "ok" | "error";
  providers: Record<string, boolean>;
}

export interface ApiErrorPayload {
  error: string;
  code: string;
}

export interface MedicationRuleInput {
  id?: string | null;
  drug_name: string;
  generic_name: string;
  aliases: string[];
  visual_description: string;
  dose_slots: DoseSlot[];
  food_instruction: FoodInstruction;
  min_interval_hours: number;
  dosage_text: string;
  purpose_simple: string;
}

export interface DeviceRuleInput {
  id?: string | null;
  device_name: string;
  aliases: string[];
  normal_range_text: string;
  warning_threshold: Record<string, unknown>;
  critical_threshold: Record<string, unknown>;
  action_instruction_en: string;
  action_instruction_hinglish: string;
}

export interface CarePlanUpsertRequest {
  id?: string | null;
  discharge_date: string;
  hospital_note_summary: string;
  source_type?: CarePlanSourceType;
  red_flag_symptoms: string[];
  medications: MedicationRuleInput[];
  devices: DeviceRuleInput[];
}

export interface IntentExtraction {
  intent: IntentKind;
  medication_query: string | null;
  requested_slot: DoseSlot | null;
  symptoms: string[];
  vitals: VitalReading;
  device_query: string | null;
  language: string;
  raw_utterance: string;
  confidence: number;
  user_self_corrected: boolean;
  extractor_provider: string;
  extractor_latency_ms: number;
}

export interface SafetyDecision {
  verdict_code: VerdictCode;
  is_safe: boolean;
  should_log_dose: boolean;
  should_log_blocked_attempt: boolean;
  matched_med: MedicationRuleRead | null;
  blocked_reason_en: string | null;
  last_taken_ist_str: string | null;
  device_instruction: string | null;
  escalate_caregiver: boolean;
  call_108: boolean;
  facts_for_composer: Record<string, unknown>;
}

export interface VoiceTraceTelemetry {
  stt_ms: number;
  intent_ms: number;
  safety_ms: number;
  tts_ms: number;
  total_ms: number;
  providers_used: Record<string, string>;
}

export interface VoiceTurnResponse {
  transcript: string;
  detected_language: string;
  intent: IntentExtraction;
  safety_decision: SafetyDecision;
  patient_reply_text: string;
  caregiver_summary_en: string;
  audio_base64: string | null;
  audio_mime_type: string | null;
  voice_trace: VoiceTraceTelemetry;
  dashboard: DashboardSnapshot;
}

export interface ParsedMedication {
  drug_name: string;
  generic_name: string;
  aliases: string[];
  visual_description: string;
  dose_slots: DoseSlot[];
  food_instruction: FoodInstruction;
  min_interval_hours: number;
  dosage_text: string;
  purpose_simple: string;
  source_quote: string;
  needs_verification: boolean;
}

export interface ParsedDeviceRule {
  device_name: string;
  aliases: string[];
  normal_range_text: string;
  warning_threshold: Record<string, unknown>;
  critical_threshold: Record<string, unknown>;
  action_instruction_en: string;
  action_instruction_hinglish: string;
  source_quote: string;
}

export interface ParsedDischargePlan {
  patient_name: string | null;
  condition_summary: string;
  medications: ParsedMedication[];
  device_rules: ParsedDeviceRule[];
  red_flag_symptoms: string[];
  provider: string;
  latency_ms: number;
  needs_verification: boolean;
}

export interface VisionIdentification {
  item_type: "medication_strip" | "medical_device" | "unclear";
  detected_name: string | null;
  detected_reading: VitalReading;
  confidence: number;
  visual_cues: string;
}

export interface PillCheckResponse {
  identification: VisionIdentification;
  verdict_code: string;
  safety_decision: SafetyDecision | null;
  patient_message_hinglish: string;
  patient_message_en: string;
  caregiver_alert_logged: boolean;
  provider: string;
  latency_ms: number;
}
