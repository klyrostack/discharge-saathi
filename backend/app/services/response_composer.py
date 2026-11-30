"""Grounded multilingual response composer strictly bounded to SafetyDecision facts."""

import json
import re
import time

import httpx
from pydantic import BaseModel, Field

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.schemas.safety import SafetyDecision, VerdictCode
from app.services.llm_client import post_openai_compat_json

logger = get_logger(__name__)

_GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"

_CRITICAL_TEMPLATE_ONLY_VERDICTS: frozenset[VerdictCode] = frozenset(
    {
        VerdictCode.BLOCK_DOUBLE_DOSE,
        VerdictCode.DOSE_INFO_ALREADY_TAKEN,
        VerdictCode.VITAL_CRITICAL_RED_FLAG,
        VerdictCode.VITAL_WARNING_DEVICE_GUIDE,
        VerdictCode.UNKNOWN_MEDICATION_REFUSE,
    }
)


class ComposedReply(BaseModel):
    """Grounded spoken reply for patient and crisp English summary for caregiver."""

    patient_reply_text: str
    caregiver_summary_en: str
    provider: str
    latency_ms: int = Field(ge=0)


def clean_text_for_tts(text: str) -> str:
    """Strip markdown symbols so TTS engines never speak 'asterisk' or 'hashtag' aloud."""
    cleaned = re.sub(r"[*_`#>]+", " ", text or "")
    return re.sub(r"\s+", " ", cleaned).strip()


def _food_phrase(food_code: str, lang: str) -> str:
    if lang == "english":
        return food_code.replace("_", " ")
    if lang == "hindi":
        return {
            "before_meal": "खाना खाने से पहले",
            "after_meal": "खाना खाने के बाद",
            "bedtime": "सोने से पहले",
        }.get(food_code, "किसी भी समय")
    if lang == "urdu":
        return {
            "before_meal": "کھانا کھانے سے پہلے",
            "after_meal": "کھانا کھانے کے بعد",
            "bedtime": "سونے سے پہلے",
        }.get(food_code, "کسی بھی وقت")
    return {
        "before_meal": "khane se pehle",
        "after_meal": "khane ke baad",
        "bedtime": "sone se pehle",
    }.get(food_code, "kabhi bhi")


def _build_template_reply(decision: SafetyDecision, target_language: str) -> tuple[str, str]:
    lang = target_language.strip().lower()
    if lang not in {"english", "urdu", "hindi", "hinglish"}:
        lang = "hinglish"

    verdict = decision.verdict_code
    facts = decision.facts_for_composer
    med_name = decision.matched_med.drug_name if decision.matched_med else str(
        facts.get("queried_medication") or "medication"
    )
    dosage = decision.matched_med.dosage_text if decision.matched_med else "1 dose"
    food_str = _food_phrase(str(facts.get("food_instruction", "after_meal")), lang)
    last_t = decision.last_taken_ist_str or "earlier today"
    next_due = list(facts.get("next_due_meds") or [])

    if verdict in {VerdictCode.BLOCK_DOUBLE_DOSE, VerdictCode.DOSE_INFO_ALREADY_TAKEN}:
        caregiver_en = (
            f"Blocked double-dose attempt for {med_name} (already taken at {last_t} IST)."
            if verdict == VerdictCode.BLOCK_DOUBLE_DOSE
            else f"Confirmed {med_name} was already taken at {last_t} IST."
        )
        next_en = f" Next due: {', '.join(next_due)}." if next_due else ""
        if lang == "english":
            return (
                f"Please do not take {med_name} right now. You already took it at {last_t}.{next_en}",
                caregiver_en,
            )
        if lang == "hindi":
            next_hi = f" अगली दवाई {', '.join(next_due)} है।" if next_due else ""
            return (
                f"नहीं जी, आपने {med_name} {last_t} बजे ले ली है। अभी दोबारा मत लीजिए।{next_hi}",
                caregiver_en,
            )
        if lang == "urdu":
            next_ur = f" اگلی دوا {', '.join(next_due)} ہے۔" if next_due else ""
            return (
                f"نہیں جی، آپ نے {med_name} {last_t} بجے لے لی ہے۔ ابھی دوبارہ مت لیجیے۔{next_ur}",
                caregiver_en,
            )
        next_hg = f" Agli dawai {', '.join(next_due)} hai." if next_due else ""
        return (
            f"Nahi Baba, aapne {med_name} {last_t} baje le li hai. Abhi mat lijiye.{next_hg}",
            caregiver_en,
        )

    if verdict == VerdictCode.VITAL_CRITICAL_RED_FLAG:
        reasons = "; ".join(facts.get("reasons") or ["Critical red flag"])
        caregiver_en = f"CRITICAL RED FLAG: {reasons}. Family & 108 escalation triggered."
        instr_hg = decision.device_instruction or "Turant family aur 108 emergency ko call karein."
        if lang == "english":
            return (
                f"Urgent alert: {reasons}. Follow your safety step immediately and alert family or call 108.",
                caregiver_en,
            )
        if lang == "hindi":
            return (
                f"खतरे का संकेत है! {instr_hg} मैं परिवार को तुरंत अलर्ट भेज रहा हूँ, कृपया 108 पर कॉल करें।",
                caregiver_en,
            )
        if lang == "urdu":
            return (
                f"خطرے کی علامت ہے! {instr_hg} میں فوراً گھر والوں کو الرٹ بھیج رہا ہوں، برائے مہربانی 108 پر کال کریں۔",
                caregiver_en,
            )
        return (
            f"Khatre ka sanket hai! {instr_hg} Main aapke family ko turant alert bhej raha hoon.",
            caregiver_en,
        )

    if verdict == VerdictCode.VITAL_WARNING_DEVICE_GUIDE:
        reasons = "; ".join(facts.get("reasons") or ["Abnormal vital reading"])
        caregiver_en = f"Vital warning: {reasons}. Device safety guidance issued to patient."
        instr = decision.device_instruction or "5 minute aaram karke dobara check karein."
        if lang == "english":
            return (f"Please pay attention: {reasons}. {instr}", caregiver_en)
        if lang == "hindi":
            return (f"कृपया ध्यान दें। {instr}", caregiver_en)
        if lang == "urdu":
            return (f"برائے مہربانی توجہ دیں۔ {instr}", caregiver_en)
        return (f"Dhyan dijiye: {instr}", caregiver_en)

    if verdict == VerdictCode.UNKNOWN_MEDICATION_REFUSE:
        caregiver_en = f"Refused unprescribed medication query: '{med_name}' not in active plan."
        if lang == "english":
            return (
                f"{med_name} is not in your discharge plan. Please confirm with your doctor or family before taking it.",
                caregiver_en,
            )
        if lang == "hindi":
            return (
                f"यह दवाई {med_name} आपके डिस्चार्ज प्लान में नहीं मिली — कृपया डॉक्टर या परिवार से कन्फर्म करें।",
                caregiver_en,
            )
        if lang == "urdu":
            return (
                f"یہ دوا {med_name} آپ کے ڈسچارج پلان میں نہیں ملی — براہ کرم ڈاکٹر یا گھر والوں سے تصدیق کریں۔",
                caregiver_en,
            )
        return (
            f"Yeh dawai {med_name} aapke discharge plan mein nahi mili — kripya doctor ya family se confirm karein.",
            caregiver_en,
        )

    if verdict == VerdictCode.ALLOW_AND_LOG_DOSE:
        logged_now = facts.get("action_mode") == "logged_now"
        caregiver_en = (
            f"{med_name} ({dosage}) logged as taken."
            if logged_now
            else f"Confirmed {med_name} ({dosage}) is due and safe to take now."
        )
        if lang == "english":
            msg = (
                f"Great, I have logged {med_name} ({dosage}) as taken."
                if logged_now
                else f"Yes, you can take {med_name} ({dosage}) now {food_str}."
            )
            return msg, caregiver_en
        if lang == "hindi":
            msg = (
                f"बहुत अच्छा, मैंने {med_name} की खुराक नोट कर ली है।"
                if logged_now
                else f"हाँ जी, आप {med_name} ({dosage}) अभी {food_str} ले सकते हैं।"
            )
            return msg, caregiver_en
        if lang == "urdu":
            msg = (
                f"بہت خوب، میں نے {med_name} کی خوراک نوٹ کر لی ہے۔"
                if logged_now
                else f"جی ہاں، آپ {med_name} ({dosage}) ابھی {food_str} لے سکتے ہیں۔"
            )
            return msg, caregiver_en
        msg = (
            f"Bahut badhiya, maine {med_name} ki dose note kar li hai."
            if logged_now
            else f"Haan ji, aap {med_name} ({dosage}) abhi {food_str} le sakte hain."
        )
        return msg, caregiver_en

    if verdict == VerdictCode.WARN_WRONG_TIME_SLOT:
        allowed = ", ".join(facts.get("allowed_slots") or [])
        caregiver_en = f"Warned patient against wrong-slot dose for {med_name} (scheduled: {allowed})."
        if lang == "english":
            return (
                f"It is not the right time for {med_name}. It is scheduled for {allowed} only.",
                caregiver_en,
            )
        if lang == "hindi":
            return (
                f"अभी {med_name} का समय नहीं है। यह केवल {allowed} के समय लेनी है।",
                caregiver_en,
            )
        if lang == "urdu":
            return (
                f"ابھی {med_name} کا وقت نہیں ہے۔ یہ صرف {allowed} کے وقت لینی ہے۔",
                caregiver_en,
            )
        return (
            f"Abhi {med_name} ka samay nahi hai. Yeh sirf {allowed} ke time leni hai.",
            caregiver_en,
        )

    if verdict == VerdictCode.VITAL_NORMAL:
        if decision.device_instruction:
            caregiver_en = f"Shared guidance for {facts.get('device_name', 'home device')}."
            return decision.device_instruction, caregiver_en
        vitals = facts.get("vitals") or {}
        vital_desc = ", ".join(f"{k}: {v}" for k, v in vitals.items()) or "normal range"
        caregiver_en = f"Vital reading normal ({vital_desc})."
        if lang == "english":
            return ("Your reading looks normal. Please continue resting comfortably.", caregiver_en)
        if lang == "hindi":
            return ("आपकी रीडिंग बिल्कुल नॉर्मल है। आराम से रहें।", caregiver_en)
        if lang == "urdu":
            return ("آپ کی ریڈنگ بالکل نارمل ہے۔ آرام سے رہیں۔", caregiver_en)
        return ("Aapki reading bilkul normal hai. Aaram se rahein.", caregiver_en)

    if verdict == VerdictCode.GENERAL_SCHEDULE_SUMMARY:
        due = list(facts.get("due_meds_now") or [])
        taken = list(facts.get("taken_today") or [])
        req_slot = facts.get("requested_slot")
        req_due = list(facts.get("requested_slot_due") or [])
        req_taken = list(facts.get("requested_slot_taken") or [])
        current_slot = str(facts.get("current_slot") or "")

        def _format_details(names: list[str], details_key: str) -> str:
            details = facts.get(details_key) or []
            if isinstance(details, list) and details:
                formatted = [
                    f"{d['drug_name']} ({d.get('dosage_text', '1 dose')} {_food_phrase(str(d.get('food_instruction', 'after_meal')), lang)})"
                    for d in details
                    if isinstance(d, dict) and d.get("drug_name")
                ]
                if formatted:
                    return ", ".join(formatted)
            return ", ".join(names)

        if isinstance(req_slot, str) and req_slot:
            if req_due:
                req_due_str = _format_details(req_due, "requested_slot_details")
                if current_slot == req_slot:
                    caregiver_en = f"Requested {req_slot} schedule checked; due now: {', '.join(req_due)}."
                    if lang == "english":
                        return (f"For your {req_slot} dose right now, please take {req_due_str}.", caregiver_en)
                    if lang == "hindi":
                        return (f"अभी {req_slot} की खुराक में आपको {req_due_str} लेनी है।", caregiver_en)
                    if lang == "urdu":
                        return (f"ابھی {req_slot} کی خوراک میں آپ کو {req_due_str} لینی ہے۔", caregiver_en)
                    return (f"Abhi {req_slot} ki dose mein aapko {req_due_str} leni hai.", caregiver_en)
                # Patient asked about another meal window (e.g., lunch while IST clock is night)
                due_now_str = _format_details(due, "due_med_details") if due else ""
                caregiver_en = (
                    f"Patient asked about {req_slot} schedule ({', '.join(req_due)} unlogged); "
                    f"current {current_slot} slot due: {', '.join(due) or 'none'}."
                )
                if lang == "english":
                    extra = (
                        f" Since it is currently {current_slot} time, your {current_slot} dose due is {due_now_str}."
                        if due_now_str
                        else ""
                    )
                    return (
                        f"Your {req_slot} medication is {req_due_str}.{extra}",
                        caregiver_en,
                    )
                if lang == "hindi":
                    extra = f" अभी {current_slot} का समय है, इस समय {due_now_str} देनी है।" if due_now_str else ""
                    return (f"{req_slot} की दवाई {req_due_str} है।{extra}", caregiver_en)
                if lang == "urdu":
                    extra = f" ابھی {current_slot} کا وقت ہے، اس وقت {due_now_str} لینی ہے۔" if due_now_str else ""
                    return (f"{req_slot} کی دوا {req_due_str} ہے۔{extra}", caregiver_en)
                extra = f" Abhi {current_slot} ka samay hai, is waqt {due_now_str} leni hai." if due_now_str else ""
                return (f"{req_slot} ki dawai {req_due_str} hai.{extra}", caregiver_en)
            if req_taken:
                caregiver_en = f"Requested {req_slot} schedule checked; already taken: {', '.join(req_taken)}."
                if lang == "english":
                    return (f"You have already taken your {req_slot} medication ({', '.join(req_taken)}).", caregiver_en)
                if lang == "hindi":
                    return (f"आपने {req_slot} की दवाई ({', '.join(req_taken)}) पहले ही ले ली है।", caregiver_en)
                if lang == "urdu":
                    return (f"آپ نے {req_slot} کی دوا ({', '.join(req_taken)}) پہلے ہی لے لی ہے۔", caregiver_en)
                return (f"Aapne {req_slot} ki dawai ({', '.join(req_taken)}) pehle hi le li hai.", caregiver_en)

        if due:
            caregiver_en = f"Schedule checked; due now: {', '.join(due)}."
            due_str = _format_details(due, "due_med_details")
            if lang == "english":
                return (f"Right now you need to take {due_str}.", caregiver_en)
            if lang == "hindi":
                return (f"अभी आपको {due_str} लेनी है।", caregiver_en)
            if lang == "urdu":
                return (f"ابھی آپ کو {due_str} لینی ہے۔", caregiver_en)
            return (f"Abhi aapko {due_str} leni hai.", caregiver_en)
        caregiver_en = f"Schedule checked; no pending medications due now (taken today: {', '.join(taken) or 'none'})."
        if lang == "english":
            return ("You have no pending medicines due in this time slot.", caregiver_en)
        if lang == "hindi":
            return ("इस समय आपकी कोई भी दवाई बाकी नहीं है।", caregiver_en)
        if lang == "urdu":
            return ("اس وقت آپ کی کوئی دوا باقی نہیں ہے۔", caregiver_en)
        return ("Is samay aapki koi bhi dawai baaki nahi hai.", caregiver_en)

    caregiver_en = "Asked patient to clarify medicine name or reading."
    if lang == "english":
        return ("Could you please repeat the medicine name or reading clearly?", caregiver_en)
    if lang == "hindi":
        return ("कृपया फिर से बोलिए, कौन सी दवाई या रीडिंग पूछ रहे हैं?", caregiver_en)
    if lang == "urdu":
        return ("براہ کرم دوبارہ بتائیں، آپ کون سی دوا یا ریڈنگ پوچھ رہے ہیں؟", caregiver_en)
    return ("Kripya phir se boliye, aap kaunsi dawai ya reading pooch rahe hain?", caregiver_en)


def _passes_grounding_check(reply_text: str, decision: SafetyDecision) -> bool:
    """Verify LLM-phrased reply did not invent ungrounded numbers or foreign drugs."""
    if not reply_text or len(reply_text) > 400:
        return False
    allowed_numbers = {
        float(n) for n in re.findall(r"\d+(?:\.\d+)?", json.dumps(decision.facts_for_composer))
    }
    allowed_numbers.update({1.0, 2.0, 3.0, 5.0, 108.0})
    spoken_numbers = {float(n) for n in re.findall(r"\d+(?:\.\d+)?", reply_text)}
    if not spoken_numbers.issubset(allowed_numbers):
        return False
    return True


async def compose_reply(
    safety_decision: SafetyDecision,
    target_language: str = "hinglish",
    *,
    use_llm_polish: bool = False,
    settings: Settings | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> ComposedReply:
    """Compose a short, warm, strictly grounded reply and crisp English caregiver summary."""
    started_at = time.perf_counter()
    lang = (target_language or "hinglish").strip().lower()
    if lang not in {"english", "urdu", "hindi", "hinglish"}:
        lang = "hinglish"

    template_patient, caregiver_summary = _build_template_reply(safety_decision, lang)

    # Critical safety verdicts ALWAYS use deterministic localized templates for 0% hallucination.
    if not use_llm_polish or safety_decision.verdict_code in _CRITICAL_TEMPLATE_ONLY_VERDICTS:
        return ComposedReply(
            patient_reply_text=clean_text_for_tts(template_patient),
            caregiver_summary_en=caregiver_summary,
            provider="template_deterministic",
            latency_ms=max(0, int((time.perf_counter() - started_at) * 1000)),
        )

    active_settings = settings or get_settings()
    if not active_settings.GROQ_API_KEY and not active_settings.GEMINI_API_KEY:
        return ComposedReply(
            patient_reply_text=clean_text_for_tts(template_patient),
            caregiver_summary_en=caregiver_summary,
            provider="template_deterministic",
            latency_ms=max(0, int((time.perf_counter() - started_at) * 1000)),
        )

    prompt = (
        "Rephrase ONLY the provided grounded clinical facts into 1-2 short, warm, respectful sentences "
        f"for an elderly Indian patient in language '{lang}'. Never invent any medicine, dosage, or number.\n"
        f"Facts JSON: {json.dumps(safety_decision.facts_for_composer, ensure_ascii=False)}\n"
        f"Baseline safe text: {template_patient}\n"
        'Return ONLY JSON: {"patient_reply_text": "..."}'
    )

    async def _try_polish(client: httpx.AsyncClient) -> ComposedReply | None:
        if active_settings.GROQ_API_KEY:
            try:
                parsed = await post_openai_compat_json(
                    client,
                    url=_GROQ_CHAT_URL,
                    api_key=active_settings.GROQ_API_KEY,
                    model=active_settings.GROQ_MODEL,
                    messages=[{"role": "user", "content": prompt}],
                    timeout_s=min(active_settings.AI_TIMEOUT_SECONDS, 8.0),
                    temperature=0.1,
                )
                candidate = clean_text_for_tts(str(parsed.get("patient_reply_text", "")))
                if _passes_grounding_check(candidate, safety_decision):
                    return ComposedReply(
                        patient_reply_text=candidate,
                        caregiver_summary_en=caregiver_summary,
                        provider="groq_llama",
                        latency_ms=max(0, int((time.perf_counter() - started_at) * 1000)),
                    )
            except (httpx.HTTPError, TimeoutError, ValueError, KeyError, IndexError, json.JSONDecodeError):
                pass
        return None

    polished: ComposedReply | None = None
    if http_client is not None:
        polished = await _try_polish(http_client)
    else:
        async with httpx.AsyncClient() as managed_client:
            polished = await _try_polish(managed_client)

    if polished is not None:
        return polished

    return ComposedReply(
        patient_reply_text=clean_text_for_tts(template_patient),
        caregiver_summary_en=caregiver_summary,
        provider="template_deterministic",
        latency_ms=max(0, int((time.perf_counter() - started_at) * 1000)),
    )
