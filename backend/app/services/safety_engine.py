"""100% deterministic, zero-LLM, zero-network clinical safety rules engine."""

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

from app.db.lexicon import (
    match_device,
    match_red_flag_symptoms,
    normalize_asr_text,
    resolve_medication_mention,
)
from app.db.models import (
    CarePlan,
    DeviceRule,
    DoseLog,
    DoseSlot,
    DoseStatus,
    MedicationRule,
    MedicationRuleRead,
    VitalReading,
    ensure_utc_datetime,
)
from app.db.repository import current_ist_slot, ist_today_bounds
from app.db.seed import IST
from app.schemas.safety import (
    IntentExtraction,
    IntentKind,
    SafetyDecision,
    VerdictCode,
)

_CORE_EMERGENCY_SYMPTOMS: frozenset[str] = frozenset(
    {"chest pain", "severe breathlessness", "unconscious", "sudden weakness"}
)

_DEFAULT_OXYGEN_INSTRUCTION_HINGLISH = (
    "Oxygen concentrator ko 3 LPM par chalu karein, seedhe baithein, "
    "aur turant family/108 ko batayein."
)
_DEFAULT_BP_INSTRUCTION_HINGLISH = (
    "5 minute shaant baithkar dobara BP check karein; agar 160/100 se zyada "
    "ya 90 se kam ho toh turant family aur doctor ko batayein."
)
_DEFAULT_SUGAR_LOW_HINGLISH = (
    "Turant meetha paani ya glucose lein, aur family/doctor ko turant batayein."
)
_DEFAULT_SUGAR_HIGH_HINGLISH = (
    "Sugar ka level kaafi zyada hai; paani piyein aur turant family aur doctor ko batayein."
)


def _format_ist_time(dt_utc: datetime) -> str:
    return ensure_utc_datetime(dt_utc).astimezone(IST).strftime("%I:%M %p")


def _format_ist_time_full(dt_utc: datetime) -> str:
    return ensure_utc_datetime(dt_utc).astimezone(IST).strftime("%I:%M %p IST")


def _has_any_vital(vitals: VitalReading) -> bool:
    return any(
        val is not None
        for val in (vitals.spo2, vitals.bp_sys, vitals.bp_dia, vitals.blood_sugar)
    )


def _find_recent_taken_dose(
    med: MedicationRule,
    recent_doses: Sequence[DoseLog],
    now_utc: datetime,
) -> DoseLog | None:
    cutoff_utc = now_utc - timedelta(hours=med.min_interval_hours)
    candidates = [
        log
        for log in recent_doses
        if log.medication_rule_id == med.id
        and log.status == DoseStatus.TAKEN.value
        and cutoff_utc <= ensure_utc_datetime(log.logged_at_utc) <= now_utc
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda log: ensure_utc_datetime(log.logged_at_utc))


def _compute_due_and_taken_lists(
    meds: Sequence[MedicationRule],
    recent_doses: Sequence[DoseLog],
    now_utc: datetime,
) -> tuple[list[str], list[str], list[str], DoseSlot]:
    slot = current_ist_slot(now_utc)
    start_utc, end_utc = ist_today_bounds(now_utc)
    due_now: list[str] = []
    taken_today: list[str] = []
    upcoming: list[str] = []

    for med in sorted(meds, key=lambda m: m.id):
        recent = _find_recent_taken_dose(med, recent_doses, now_utc)
        today_logs = [
            log
            for log in recent_doses
            if log.medication_rule_id == med.id
            and log.status == DoseStatus.TAKEN.value
            and start_utc <= ensure_utc_datetime(log.logged_at_utc) < end_utc
        ]
        if recent is not None or (
            today_logs and slot.value in {log.slot for log in today_logs}
        ):
            taken_today.append(med.drug_name)
        elif slot.value in med.dose_slots:
            due_now.append(med.drug_name)
        elif med.dose_slots != [DoseSlot.SOS.value]:
            upcoming.append(med.drug_name)

    return due_now, taken_today, upcoming, slot


def _find_device_rule(device_rules: Sequence[DeviceRule], metric: str) -> DeviceRule | None:
    for dev in device_rules:
        warn_metric = str(dev.warning_threshold.get("metric", "")).lower()
        crit_metric = str(dev.critical_threshold.get("metric", "")).lower()
        if metric in {warn_metric, crit_metric}:
            return dev
    return None


def _matches_numeric_rule(value: float, rule: dict[str, Any]) -> bool:
    if not rule:
        return False
    op = rule.get("operator")
    threshold = rule.get("value")
    if isinstance(threshold, (int, float)) and isinstance(op, str):
        t = float(threshold)
        if op == "<" and value < t:
            return True
        if op == "<=" and value <= t:
            return True
        if op == ">" and value > t:
            return True
        if op == ">=" and value >= t:
            return True
    lt_val = rule.get("lt")
    gte_val = rule.get("gte")
    if isinstance(lt_val, (int, float)) and value < float(lt_val):
        return True
    if isinstance(gte_val, (int, float)) and value >= float(gte_val):
        return True
    return False


def _matches_bp_rule(
    bp_sys: float | None,
    bp_dia: float | None,
    rule: dict[str, Any],
) -> bool:
    if not rule:
        return False
    sys_gte = rule.get("systolic_gte")
    sys_lt = rule.get("systolic_lt")
    dia_gte = rule.get("diastolic_gte")
    if bp_sys is not None:
        if isinstance(sys_gte, (int, float)) and bp_sys >= float(sys_gte):
            return True
        if isinstance(sys_lt, (int, float)) and bp_sys < float(sys_lt):
            return True
    if bp_dia is not None and isinstance(dia_gte, (int, float)) and bp_dia >= float(dia_gte):
        return True
    return False


def _evaluate_vitals(
    vitals: VitalReading,
    device_rules: Sequence[DeviceRule],
) -> tuple[str, list[str], str | None, dict[str, Any]]:
    """Return (severity: 'critical'|'warning'|'normal'|'none', reasons, instruction, vital_facts)."""
    if not _has_any_vital(vitals):
        return "none", [], None, {}

    critical_reasons: list[str] = []
    warning_reasons: list[str] = []
    instructions: list[str] = []
    facts: dict[str, Any] = {}

    if vitals.spo2 is not None:
        facts["spo2"] = vitals.spo2
        ox_rule = _find_device_rule(device_rules, "spo2")
        crit_hit = (
            _matches_numeric_rule(vitals.spo2, ox_rule.critical_threshold)
            if ox_rule
            else False
        ) or vitals.spo2 < 90.0
        warn_hit = (
            _matches_numeric_rule(vitals.spo2, ox_rule.warning_threshold)
            if ox_rule
            else False
        ) or vitals.spo2 < 92.0
        if crit_hit:
            critical_reasons.append(f"Critical low SpO2 ({vitals.spo2:g}%)")
            instructions.append(
                ox_rule.action_instruction_hinglish
                if ox_rule
                else _DEFAULT_OXYGEN_INSTRUCTION_HINGLISH
            )
        elif warn_hit:
            warning_reasons.append(f"Low SpO2 ({vitals.spo2:g}%)")
            instructions.append(
                ox_rule.action_instruction_hinglish
                if ox_rule
                else _DEFAULT_OXYGEN_INSTRUCTION_HINGLISH
            )

    if vitals.bp_sys is not None or vitals.bp_dia is not None:
        if vitals.bp_sys is not None:
            facts["bp_sys"] = vitals.bp_sys
        if vitals.bp_dia is not None:
            facts["bp_dia"] = vitals.bp_dia
        bp_label = f"{vitals.bp_sys:g}/{vitals.bp_dia:g}" if (
            vitals.bp_sys is not None and vitals.bp_dia is not None
        ) else (
            f"systolic {vitals.bp_sys:g}" if vitals.bp_sys is not None else f"diastolic {vitals.bp_dia:g}"
        )
        bp_rule = _find_device_rule(device_rules, "bp")
        crit_hit = (
            _matches_bp_rule(vitals.bp_sys, vitals.bp_dia, bp_rule.critical_threshold)
            if bp_rule
            else False
        ) or (
            (vitals.bp_sys is not None and (vitals.bp_sys >= 160.0 or vitals.bp_sys < 90.0))
            or (vitals.bp_dia is not None and vitals.bp_dia >= 100.0)
        )
        warn_hit = (
            _matches_bp_rule(vitals.bp_sys, vitals.bp_dia, bp_rule.warning_threshold)
            if bp_rule
            else False
        ) or (
            (vitals.bp_sys is not None and vitals.bp_sys >= 140.0)
            or (vitals.bp_dia is not None and vitals.bp_dia >= 90.0)
        )
        if crit_hit:
            critical_reasons.append(f"Critical BP ({bp_label} mmHg)")
            instructions.append(
                bp_rule.action_instruction_hinglish
                if bp_rule
                else _DEFAULT_BP_INSTRUCTION_HINGLISH
            )
        elif warn_hit:
            warning_reasons.append(f"Elevated BP ({bp_label} mmHg)")
            instructions.append(
                bp_rule.action_instruction_hinglish
                if bp_rule
                else _DEFAULT_BP_INSTRUCTION_HINGLISH
            )

    if vitals.blood_sugar is not None:
        facts["blood_sugar"] = vitals.blood_sugar
        sugar_rule = _find_device_rule(device_rules, "blood_sugar")
        crit_hit = (
            _matches_numeric_rule(vitals.blood_sugar, sugar_rule.critical_threshold)
            if sugar_rule
            else False
        ) or (vitals.blood_sugar < 70.0 or vitals.blood_sugar >= 300.0)
        warn_hit = (
            _matches_numeric_rule(vitals.blood_sugar, sugar_rule.warning_threshold)
            if sugar_rule
            else False
        ) or (vitals.blood_sugar >= 250.0)
        if crit_hit:
            label = "Hypoglycemia" if vitals.blood_sugar < 70.0 else "Severe Hyperglycemia"
            critical_reasons.append(f"Critical Blood Sugar ({label}: {vitals.blood_sugar:g} mg/dL)")
            if vitals.blood_sugar < 70.0:
                instructions.append(_DEFAULT_SUGAR_LOW_HINGLISH)
            else:
                rule_instr = sugar_rule.action_instruction_hinglish if sugar_rule else ""
                is_mixed_hypo_rule = "meetha" in rule_instr.lower() or "< 70" in rule_instr
                instructions.append(
                    _DEFAULT_SUGAR_HIGH_HINGLISH
                    if (not rule_instr or is_mixed_hypo_rule)
                    else rule_instr
                )
        elif warn_hit:
            warning_reasons.append(f"High Blood Sugar ({vitals.blood_sugar:g} mg/dL)")
            rule_instr = sugar_rule.action_instruction_hinglish if sugar_rule else ""
            is_mixed_hypo_rule = "meetha" in rule_instr.lower() or "< 70" in rule_instr
            instructions.append(
                _DEFAULT_SUGAR_HIGH_HINGLISH
                if (not rule_instr or is_mixed_hypo_rule)
                else rule_instr
            )

    unique_instructions = " ".join(dict.fromkeys(instructions)) if instructions else None
    if critical_reasons:
        return "critical", critical_reasons + warning_reasons, unique_instructions, facts
    if warning_reasons:
        return "warning", warning_reasons, unique_instructions, facts
    return "normal", [], unique_instructions, facts


def _detect_red_flag_symptoms(
    intent: IntentExtraction,
    care_plan_red_flags: Sequence[str],
) -> list[str]:
    combined_text = " ".join(
        part for part in [*intent.symptoms, intent.raw_utterance] if part
    ).strip()
    detected = match_red_flag_symptoms(combined_text, care_plan_red_flags)

    # Also catch direct normalized overlap with care_plan.red_flag_symptoms
    norm_symptoms = [normalize_asr_text(s) for s in intent.symptoms if s.strip()]
    for plan_flag in care_plan_red_flags:
        norm_flag = normalize_asr_text(plan_flag)
        if not norm_flag:
            continue
        if any(norm_flag in s or s in norm_flag for s in norm_symptoms if s):
            if plan_flag not in detected:
                detected.append(plan_flag)

    # Filter to emergency red flags or symptoms explicitly listed in the care plan
    plan_flag_norms = {normalize_asr_text(f) for f in care_plan_red_flags}
    return [
        sym
        for sym in detected
        if sym in _CORE_EMERGENCY_SYMPTOMS or normalize_asr_text(sym) in plan_flag_norms
    ]


def evaluate_care_turn(
    intent: IntentExtraction,
    care_plan: CarePlan | None,
    recent_doses: Sequence[DoseLog],
    now_utc: datetime,
) -> SafetyDecision:
    """Evaluate a patient turn strictly deterministically with zero LLM overrides."""
    eval_utc = ensure_utc_datetime(now_utc)
    meds = list(care_plan.medication_rules) if care_plan is not None else []
    devices = list(care_plan.device_rules) if care_plan is not None else []
    plan_red_flags = list(care_plan.red_flag_symptoms) if care_plan is not None else []

    due_now, taken_today, upcoming, slot = _compute_due_and_taken_lists(
        meds, recent_doses, eval_utc
    )

    # Rule 1: Red-flag symptoms & critical vitals ALWAYS take highest priority.
    matched_red_flags = _detect_red_flag_symptoms(intent, plan_red_flags)
    vital_severity, vital_reasons, vital_instruction, vital_facts = _evaluate_vitals(
        intent.vitals, devices
    )

    # Secondary medication context if patient combined symptom/vital + medication query
    med_context: dict[str, Any] = {}
    if intent.medication_query and meds:
        med_match = resolve_medication_mention(intent.medication_query, meds)
        if med_match is not None:
            m = med_match.item
            recent_for_m = _find_recent_taken_dose(m, recent_doses, eval_utc)
            med_context = {
                "secondary_med_name": m.drug_name,
                "secondary_med_already_taken": recent_for_m is not None,
                "secondary_med_last_taken_ist": (
                    _format_ist_time_full(recent_for_m.logged_at_utc)
                    if recent_for_m
                    else None
                ),
            }
        else:
            med_context = {"secondary_unknown_medication": intent.medication_query}

    if matched_red_flags or vital_severity == "critical":
        reasons = [
            *(f"Red-flag symptom: {sym}" for sym in matched_red_flags),
            *vital_reasons,
        ]
        # Attach oxygen concentrator guidance if breathlessness reported without SpO2
        instruction = vital_instruction
        if instruction is None and "severe breathlessness" in matched_red_flags:
            ox_rule = _find_device_rule(devices, "spo2")
            instruction = (
                ox_rule.action_instruction_hinglish
                if ox_rule
                else _DEFAULT_OXYGEN_INSTRUCTION_HINGLISH
            )
        return SafetyDecision(
            verdict_code=VerdictCode.VITAL_CRITICAL_RED_FLAG,
            is_safe=False,
            should_log_dose=False,
            should_log_blocked_attempt=False,
            blocked_reason_en="; ".join(reasons),
            device_instruction=instruction,
            escalate_caregiver=True,
            call_108=True,
            facts_for_composer={
                "red_flag_symptoms": matched_red_flags,
                "vitals": vital_facts,
                "reasons": reasons,
                "device_instruction": instruction,
                "current_slot": slot.value,
                **med_context,
            },
        )

    # Rule 2: Warning vitals trigger device guidance + caregiver alert.
    if vital_severity == "warning":
        return SafetyDecision(
            verdict_code=VerdictCode.VITAL_WARNING_DEVICE_GUIDE,
            is_safe=False,
            should_log_dose=False,
            blocked_reason_en="; ".join(vital_reasons),
            device_instruction=vital_instruction,
            escalate_caregiver=True,
            call_108=False,
            facts_for_composer={
                "vitals": vital_facts,
                "reasons": vital_reasons,
                "device_instruction": vital_instruction,
                "current_slot": slot.value,
                **med_context,
            },
        )

    if care_plan is None:
        return SafetyDecision(
            verdict_code=VerdictCode.NEED_CLARIFICATION,
            is_safe=True,
            facts_for_composer={
                "reason": "no_active_care_plan",
                "current_slot": slot.value,
            },
        )

    # Rule 3: Medication matching, double-dose lockout, and slot checks.
    med_intent_requested = bool(intent.medication_query) or intent.intent in {
        IntentKind.CHECK_DOSE,
        IntentKind.CONFIRM_TAKE,
        IntentKind.CHECK_HISTORY,
    }
    if med_intent_requested:
        if not intent.medication_query or not intent.medication_query.strip():
            if intent.requested_slot is not None:
                req_slot = intent.requested_slot
                req_slot_meds = [m for m in meds if req_slot.value in m.dose_slots]
                req_slot_due = [
                    m.drug_name
                    for m in req_slot_meds
                    if _find_recent_taken_dose(m, recent_doses, eval_utc) is None
                ]
                req_slot_taken = [
                    m.drug_name
                    for m in req_slot_meds
                    if _find_recent_taken_dose(m, recent_doses, eval_utc) is not None
                ]
                return SafetyDecision(
                    verdict_code=VerdictCode.GENERAL_SCHEDULE_SUMMARY,
                    is_safe=True,
                    should_log_dose=False,
                    facts_for_composer={
                        "current_slot": slot.value,
                        "due_meds_now": due_now,
                        "taken_today": taken_today,
                        "upcoming_meds": upcoming,
                        "requested_slot": req_slot.value,
                        "requested_slot_due": req_slot_due,
                        "requested_slot_taken": req_slot_taken,
                        "requested_slot_details": [
                            {
                                "drug_name": m.drug_name,
                                "dosage_text": m.dosage_text,
                                "food_instruction": m.food_instruction,
                            }
                            for m in req_slot_meds
                            if m.drug_name in req_slot_due
                        ],
                    },
                )
            return SafetyDecision(
                verdict_code=VerdictCode.NEED_CLARIFICATION,
                is_safe=True,
                facts_for_composer={
                    "reason": "medication_not_specified",
                    "current_slot": slot.value,
                    "due_meds_now": due_now,
                    "taken_today": taken_today,
                },
            )

        matched = resolve_medication_mention(intent.medication_query, meds)
        if matched is None:
            return SafetyDecision(
                verdict_code=VerdictCode.UNKNOWN_MEDICATION_REFUSE,
                is_safe=False,
                should_log_dose=False,
                blocked_reason_en=(
                    f"Medication '{intent.medication_query}' is not in the patient's active discharge plan."
                ),
                escalate_caregiver=True,
                call_108=False,
                facts_for_composer={
                    "queried_medication": intent.medication_query,
                    "active_medications": [m.drug_name for m in meds],
                    "due_meds_now": due_now,
                    "current_slot": slot.value,
                    "refusal_hinglish": (
                        "Yeh dawai aapke discharge plan mein nahi mili — "
                        "kripya doctor ya family se confirm karein."
                    ),
                },
            )

        med = matched.item
        med_read = MedicationRuleRead.model_validate(med)
        recent_taken = _find_recent_taken_dose(med, recent_doses, eval_utc)

        if recent_taken is not None:
            taken_ist = _format_ist_time(recent_taken.logged_at_utc)
            taken_ist_full = _format_ist_time_full(recent_taken.logged_at_utc)
            next_safe_utc = ensure_utc_datetime(recent_taken.logged_at_utc) + timedelta(
                hours=med.min_interval_hours
            )
            next_safe_ist = _format_ist_time_full(next_safe_utc)
            is_history_only = intent.intent == IntentKind.CHECK_HISTORY
            verdict = (
                VerdictCode.DOSE_INFO_ALREADY_TAKEN
                if is_history_only
                else VerdictCode.BLOCK_DOUBLE_DOSE
            )
            return SafetyDecision(
                verdict_code=verdict,
                is_safe=False,
                should_log_dose=False,
                should_log_blocked_attempt=not is_history_only,
                matched_med=med_read,
                blocked_reason_en=(
                    f"{med.drug_name} already taken at {taken_ist_full} "
                    f"(minimum interval {med.min_interval_hours:g}h)."
                ),
                last_taken_ist_str=taken_ist,
                escalate_caregiver=not is_history_only,
                call_108=False,
                facts_for_composer={
                    "drug_name": med.drug_name,
                    "dosage_text": med.dosage_text,
                    "visual_description": med.visual_description,
                    "food_instruction": med.food_instruction,
                    "last_taken_ist": taken_ist,
                    "last_taken_ist_full": taken_ist_full,
                    "next_safe_ist": next_safe_ist,
                    "min_interval_hours": med.min_interval_hours,
                    "next_due_meds": due_now,
                    "upcoming_meds": upcoming,
                    "current_slot": slot.value,
                    "vitals": vital_facts,
                },
            )

        # Not taken recently -> check whether current IST slot permits this medication.
        is_sos = DoseSlot.SOS.value in med.dose_slots
        slot_allowed = is_sos or (slot.value in med.dose_slots)
        if not slot_allowed:
            return SafetyDecision(
                verdict_code=VerdictCode.WARN_WRONG_TIME_SLOT,
                is_safe=False,
                should_log_dose=False,
                matched_med=med_read,
                blocked_reason_en=(
                    f"{med.drug_name} is scheduled for {', '.join(med.dose_slots)}, "
                    f"not the current {slot.value} window."
                ),
                escalate_caregiver=False,
                call_108=False,
                facts_for_composer={
                    "drug_name": med.drug_name,
                    "dosage_text": med.dosage_text,
                    "allowed_slots": med.dose_slots,
                    "current_slot": slot.value,
                    "food_instruction": med.food_instruction,
                    "due_meds_now": due_now,
                    "vitals": vital_facts,
                },
            )

        should_log = intent.intent == IntentKind.CONFIRM_TAKE
        return SafetyDecision(
            verdict_code=VerdictCode.ALLOW_AND_LOG_DOSE,
            is_safe=True,
            should_log_dose=should_log,
            matched_med=med_read,
            escalate_caregiver=False,
            call_108=False,
            facts_for_composer={
                "drug_name": med.drug_name,
                "generic_name": med.generic_name,
                "dosage_text": med.dosage_text,
                "visual_description": med.visual_description,
                "food_instruction": med.food_instruction,
                "purpose_simple": med.purpose_simple,
                "current_slot": DoseSlot.SOS.value if is_sos else slot.value,
                "action_mode": "logged_now" if should_log else "safe_to_take",
                "vitals": vital_facts,
            },
        )

    # Rule 2b: Normal vitals or device help when no medication check is pending.
    if vital_severity == "normal":
        return SafetyDecision(
            verdict_code=VerdictCode.VITAL_NORMAL,
            is_safe=True,
            should_log_dose=False,
            escalate_caregiver=False,
            call_108=False,
            facts_for_composer={
                "vitals": vital_facts,
                "current_slot": slot.value,
                "due_meds_now": due_now,
            },
        )

    if intent.intent == IntentKind.DEVICE_HELP and intent.device_query:
        dev = match_device(intent.device_query, devices)
        if dev is not None:
            return SafetyDecision(
                verdict_code=VerdictCode.VITAL_NORMAL,
                is_safe=True,
                device_instruction=dev.action_instruction_hinglish,
                facts_for_composer={
                    "device_name": dev.device_name,
                    "normal_range_text": dev.normal_range_text,
                    "device_instruction": dev.action_instruction_hinglish,
                    "device_instruction_en": dev.action_instruction_en,
                    "current_slot": slot.value,
                },
            )

    # Rule 4: Daily schedule summary.
    if intent.intent == IntentKind.ASK_SCHEDULE:
        facts: dict[str, Any] = {
            "current_slot": slot.value,
            "due_meds_now": due_now,
            "taken_today": taken_today,
            "upcoming_meds": upcoming,
            "due_med_details": [
                {
                    "drug_name": m.drug_name,
                    "dosage_text": m.dosage_text,
                    "food_instruction": m.food_instruction,
                }
                for m in meds
                if m.drug_name in due_now
            ],
        }
        if intent.requested_slot is not None:
            req_slot = intent.requested_slot
            req_slot_meds = [m for m in meds if req_slot.value in m.dose_slots]
            req_slot_due = [
                m.drug_name
                for m in req_slot_meds
                if _find_recent_taken_dose(m, recent_doses, eval_utc) is None
            ]
            req_slot_taken = [
                m.drug_name
                for m in req_slot_meds
                if _find_recent_taken_dose(m, recent_doses, eval_utc) is not None
            ]
            facts["requested_slot"] = req_slot.value
            facts["requested_slot_due"] = req_slot_due
            facts["requested_slot_taken"] = req_slot_taken
            facts["requested_slot_details"] = [
                {
                    "drug_name": m.drug_name,
                    "dosage_text": m.dosage_text,
                    "food_instruction": m.food_instruction,
                }
                for m in req_slot_meds
                if m.drug_name in req_slot_due
            ]

        return SafetyDecision(
            verdict_code=VerdictCode.GENERAL_SCHEDULE_SUMMARY,
            is_safe=True,
            should_log_dose=False,
            facts_for_composer=facts,
        )

    return SafetyDecision(
        verdict_code=VerdictCode.NEED_CLARIFICATION,
        is_safe=True,
        facts_for_composer={
            "reason": "unclear_intent",
            "current_slot": slot.value,
            "due_meds_now": due_now,
        },
    )
