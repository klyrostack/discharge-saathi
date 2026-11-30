"""Pure-Python Hinglish/Urdu/Hindi Indian drug, device, and symptom alias lexicon."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
import re
from typing import Generic, TypeVar
import unicodedata

from app.db.models import DeviceRule, MedicationRule

T = TypeVar("T")

_PUNCTUATION_RE = re.compile(r"[^\w\s\u0600-\u06FF\u0900-\u097F]+", re.UNICODE)
_ALPHA_DIGIT_BOUNDARY_RE = re.compile(r"([a-z])(\d)")
_DOSAGE_UNIT_RE = re.compile(r"(\d)(mg|mcg|ml|iu)\b")
_MULTI_SPACE_RE = re.compile(r"\s+")

# Common Devanagari / Urdu script medical, symptom & color terms -> Romanized Hinglish.
_SCRIPT_REPLACEMENTS: tuple[tuple[str, str], ...] = (
    # Hindi (Devanagari)
    ("गोलियां", "goli"),
    ("गोली", "goli"),
    ("दवाई", "dawai"),
    ("दवा", "dawa"),
    ("नीली", "neeli"),
    ("पीली", "peeli"),
    ("सफेद", "safed"),
    ("सफ़ेद", "safed"),
    ("बीपी", "bp"),
    ("शुगर", "sugar"),
    ("डायबिटीज", "diabetes"),
    ("बुखार", "bukhar"),
    ("दर्द", "dard"),
    ("खून", "khoon"),
    ("पतला", "patla"),
    ("दिल", "heart"),
    ("सुबह", "subah"),
    ("दोपहर", "dopahar"),
    ("रात", "raat"),
    ("खाना", "khana"),
    ("नाश्ता", "nashta"),
    ("सांस", "saans"),
    ("फूल", "phool"),
    ("ऑक्सीजन", "oxygen"),
    ("सीने", "seene"),
    ("चक्कर", "chakkar"),
    ("बेहोश", "behosh"),
    ("में", "mein"),
    # Urdu (Perso-Arabic)
    ("نیلی", "neeli"),
    ("پیلی", "peeli"),
    ("سفید", "safed"),
    ("گولی", "goli"),
    ("دوائی", "dawai"),
    ("دوا", "dawa"),
    ("بی پی", "bp"),
    ("شوگر", "sugar"),
    ("بخار", "bukhar"),
    ("درد", "dard"),
    ("خون", "khoon"),
    ("پتلا", "patla"),
    ("دل", "heart"),
    ("صبح", "subah"),
    ("دوپہر", "dopahar"),
    ("رات", "raat"),
    ("کھانا", "khana"),
    ("ناشتہ", "nashta"),
    ("سانس", "saans"),
    ("پھول", "phool"),
    ("آکسیجن", "oxygen"),
    ("سینے", "seene"),
    ("چکر", "chakkar"),
    ("بے ہوش", "behosh"),
    ("میں", "mein"),
)

# High-frequency Indian ASR phonetic mishearings and Hinglish synonym normalizations.
_PHRASE_NORMALIZATIONS: tuple[tuple[str, str], ...] = (
    ("telma age", "telma h"),
    ("tell my age", "telma h"),
    ("telma 8", "telma h"),
    ("telma eight", "telma h"),
    ("tell ma", "telma"),
    ("telmaach", "telma h"),
    ("talma", "telma"),
    ("telmaa", "telma"),
    ("eco spring", "ecosprin"),
    ("ecospring", "ecosprin"),
    ("iko sprin", "ecosprin"),
    ("ecospreen", "ecosprin"),
    ("eko sprin", "ecosprin"),
    ("asprin", "aspirin"),
    ("aspreen", "aspirin"),
    ("glyco met", "glycomet"),
    ("glaicomet", "glycomet"),
    ("glai comet", "glycomet"),
    ("glycomet gp one", "glycomet gp 1"),
    ("metformine", "metformin"),
    ("met farmin", "metformin"),
    ("che so pachas", "650"),
    ("chhe sau pachas", "650"),
    ("chhe so pachas", "650"),
    ("six fifty", "650"),
    ("dawai", "goli"),
    ("dawa", "goli"),
    ("goliyaan", "goli"),
    ("goliya", "goli"),
    ("tablet", "goli"),
    ("tablets", "goli"),
    ("capsule", "goli"),
    ("pill", "goli"),
    ("oxymeter", "oximeter"),
    ("saans full", "saans phool"),
    ("sans full", "saans phool"),
    ("saans ki machine", "oxygen machine"),
    ("saans machine", "oxygen machine"),
)

# Generic Hinglish/English conversational words that must NOT drive false drug matches alone.
_GENERIC_FILLER_TOKENS: frozenset[str] = frozenset(
    {
        "abhi",
        "aur",
        "bhi",
        "can",
        "check",
        "did",
        "dose",
        "for",
        "goli",
        "hai",
        "hain",
        "have",
        "i",
        "ka",
        "kar",
        "karne",
        "ke",
        "kha",
        "khaa",
        "khani",
        "khaani",
        "khayi",
        "ki",
        "ko",
        "koi",
        "kya",
        "le",
        "lein",
        "lena",
        "leni",
        "li",
        "liya",
        "liye",
        "lo",
        "lu",
        "main",
        "maine",
        "medicine",
        "mein",
        "mere",
        "meri",
        "nahi",
        "or",
        "pe",
        "please",
        "right",
        "se",
        "should",
        "strip",
        "tablet",
        "tablets",
        "take",
        "taken",
        "lunch",
        "dinner",
        "breakfast",
        "meal",
        "finished",
        "tha",
        "thi",
        "this",
        "to",
        "wala",
        "wali",
        "waali",
        "wo",
        "woh",
        "ya",
        "yeh",
    }
)

# Slot/time-only words are weaker than explicit brand, generic, color, or condition words.
_WEAK_CONTEXT_TOKENS: frozenset[str] = frozenset(
    {"subah", "dopahar", "raat", "morning", "afternoon", "night", "strip"}
)

_SYMPTOM_ALIASES: dict[str, tuple[str, ...]] = {
    "chest pain": (
        "chest pain",
        "seene mein dard",
        "chaati mein dard",
        "dil mein dard",
        "chest tightness",
        "seene mein bhaari",
    ),
    "severe breathlessness": (
        "severe breathlessness",
        "breathlessness",
        "breathless",
        "saans phool",
        "saans nahi aa",
        "saans lene mein dikkat",
        "saans atak",
        "dam ghut",
    ),
    "unconscious": (
        "unconscious",
        "behosh",
        "behoshi",
        "faint",
        "fainting",
        "gir gaye",
    ),
    "sudden weakness": (
        "sudden weakness",
        "kamzori",
        "haath pair sun",
        "chakkar",
        "giddiness",
        "dizzy",
    ),
}


@dataclass(frozen=True)
class LexiconMatch(Generic[T]):
    """Resolved match from a messy transcript/mention to a canonical care-plan entry."""

    item: T
    matched_alias: str
    score: float
    match_kind: str


_DIGIT_TRANSLATION = str.maketrans(
    "०१२३४५६७८९۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩",
    "012345678901234567890123456789",
)


def normalize_indic_digits(text: str) -> str:
    """Convert Devanagari and Perso-Arabic digits into ASCII 0-9 while preserving punctuation."""
    return text.translate(_DIGIT_TRANSLATION) if text else ""


def normalize_asr_text(text: str) -> str:
    """Normalize multilingual Hinglish/Urdu/Hindi ASR text into clean Romanized tokens."""
    if not text:
        return ""
    cleaned = unicodedata.normalize("NFKC", normalize_indic_digits(text)).lower().strip()
    for src, dst in _SCRIPT_REPLACEMENTS:
        cleaned = cleaned.replace(src, f" {dst} ")
    cleaned = _PUNCTUATION_RE.sub(" ", cleaned)
    cleaned = _ALPHA_DIGIT_BOUNDARY_RE.sub(r"\1 \2", cleaned)
    cleaned = _DOSAGE_UNIT_RE.sub(r"\1 \2", cleaned)
    cleaned = _MULTI_SPACE_RE.sub(" ", cleaned).strip()
    for src, dst in _PHRASE_NORMALIZATIONS:
        cleaned = re.sub(rf"\b{re.escape(src)}\b", dst, cleaned)
    return _MULTI_SPACE_RE.sub(" ", cleaned).strip()


def _meaningful_tokens(normalized_text: str) -> list[str]:
    return [tok for tok in normalized_text.split() if tok not in _GENERIC_FILLER_TOKENS]


def _score_candidate(
    norm_query: str,
    query_tokens: list[str],
    candidate_phrase: str,
    *,
    is_primary: bool,
) -> tuple[float, str, int]:
    """Return (score, match_kind, last_char_position) for candidate phrase in query."""
    norm_cand = normalize_asr_text(candidate_phrase)
    if not norm_cand:
        return 0.0, "none", -1

    if norm_query == norm_cand:
        return (1.0 if is_primary else 0.99), "exact", 0

    # Full candidate phrase inside a longer spoken sentence.
    phrase_matches = list(re.finditer(rf"\b{re.escape(norm_cand)}\b", norm_query))
    if len(norm_cand) >= 4 and phrase_matches:
        last_pos = phrase_matches[-1].start()
        cand_specific = [
            t for t in _meaningful_tokens(norm_cand) if t not in _WEAK_CONTEXT_TOKENS
        ]
        if is_primary or cand_specific:
            return 0.95, "phrase_in_query", last_pos
        # Slot-only alias like "subah wali goli" ranks below specific drug/purpose aliases.
        return 0.90, "slot_phrase_in_query", last_pos

    cand_tokens = _meaningful_tokens(norm_cand)
    specific_query = [t for t in query_tokens if t not in _WEAK_CONTEXT_TOKENS]
    specific_cand = [t for t in cand_tokens if t not in _WEAK_CONTEXT_TOKENS]

    # Specific token overlap (e.g. "neeli" in "neeli wali", "sugar" in "sugar wali").
    if specific_query and specific_cand:
        shared = set(specific_query) & set(specific_cand)
        if shared:
            longest_shared = max(len(t) for t in shared)
            has_med_context = any(
                w in norm_query.split()
                for w in ("goli", "wali", "medicine", "strip", "dose", "dawa", "dawai")
            )
            if longest_shared >= 4 or ("bp" in shared and has_med_context):
                coverage = len(shared) / max(len(specific_cand), 1)
                base = 0.87 if is_primary else 0.84
                last_pos = max(norm_query.rfind(tok) for tok in shared)
                return round(base + 0.06 * min(coverage, 1.0), 4), "token_overlap", last_pos

    # Fuzzy matching for ASR misspellings (strict >= 0.82 to prevent unknown-drug guesses).
    best_fuzzy = 0.0
    best_pos = -1
    if len(norm_query) >= 4 and len(norm_cand) >= 4:
        ratio = SequenceMatcher(None, norm_query, norm_cand).ratio()
        if ratio >= 0.82:
            best_fuzzy = ratio
            best_pos = 0

    for idx, q_tok in enumerate(specific_query):
        if len(q_tok) < 4:
            continue
        for c_tok in specific_cand:
            if len(c_tok) < 4:
                continue
            tok_ratio = SequenceMatcher(None, q_tok, c_tok).ratio()
            if tok_ratio >= 0.82 and tok_ratio >= best_fuzzy:
                best_fuzzy = tok_ratio
                best_pos = norm_query.rfind(q_tok) + idx

    if best_fuzzy >= 0.82:
        return round(best_fuzzy, 4), "fuzzy", best_pos

    return 0.0, "none", -1


def _resolve_best_match(
    query: str,
    entries: Sequence[T],
    candidate_extractor: Callable[[T], Sequence[tuple[str, bool]]],
    *,
    min_score: float = 0.80,
) -> LexiconMatch[T] | None:
    norm_query = normalize_asr_text(query)
    if not norm_query:
        return None
    query_tokens = _meaningful_tokens(norm_query)
    if not query_tokens:
        return None

    best_match: LexiconMatch[T] | None = None
    best_rank: tuple[float, int] = (-1.0, -1)

    for entry in entries:
        for candidate, is_primary in candidate_extractor(entry):
            score, kind, last_pos = _score_candidate(
                norm_query,
                query_tokens,
                candidate,
                is_primary=is_primary,
            )
            if score < min_score:
                continue
            # Prefer higher score; on ties (e.g., mid-sentence self-correction), prefer later mention.
            rank = (round(score, 3), last_pos)
            if rank > best_rank:
                best_rank = rank
                best_match = LexiconMatch(
                    item=entry,
                    matched_alias=candidate,
                    score=score,
                    match_kind=kind,
                )
    return best_match


def resolve_medication_mention(
    query: str,
    medication_rules: Sequence[MedicationRule],
    *,
    min_score: float = 0.80,
) -> LexiconMatch[MedicationRule] | None:
    """Resolve a messy Hinglish/Urdu/English drug mention against active MedicationRules."""
    return _resolve_best_match(
        query,
        medication_rules,
        lambda med: [
            (med.drug_name, True),
            (med.generic_name, True),
            *((alias, False) for alias in med.aliases),
        ],
        min_score=min_score,
    )


def match_medication(
    query: str,
    medication_rules: Sequence[MedicationRule],
    *,
    min_score: float = 0.80,
) -> MedicationRule | None:
    """Return the matched MedicationRule or None when the drug is not in the active plan."""
    match = resolve_medication_mention(query, medication_rules, min_score=min_score)
    return match.item if match is not None else None


def resolve_device_mention(
    query: str,
    device_rules: Sequence[DeviceRule],
    *,
    min_score: float = 0.80,
) -> LexiconMatch[DeviceRule] | None:
    """Resolve a messy home-equipment mention against active DeviceRules."""
    return _resolve_best_match(
        query,
        device_rules,
        lambda dev: [
            (dev.device_name, True),
            *((alias, False) for alias in dev.aliases),
        ],
        min_score=min_score,
    )


def match_device(
    query: str,
    device_rules: Sequence[DeviceRule],
    *,
    min_score: float = 0.80,
) -> DeviceRule | None:
    """Return the matched DeviceRule or None if no home device matches."""
    match = resolve_device_mention(query, device_rules, min_score=min_score)
    return match.item if match is not None else None


def match_red_flag_symptoms(
    text: str,
    extra_symptoms: Sequence[str] = (),
) -> list[str]:
    """Detect canonical red-flag symptoms from English/Hinglish/Urdu/Hindi speech."""
    norm_text = normalize_asr_text(text)
    if not norm_text:
        return []

    detected: list[str] = []
    for canonical, phrases in _SYMPTOM_ALIASES.items():
        for phrase in phrases:
            norm_phrase = normalize_asr_text(phrase)
            if norm_phrase and norm_phrase in norm_text:
                detected.append(canonical)
                break

    for symptom in extra_symptoms:
        norm_sym = normalize_asr_text(symptom)
        if norm_sym and norm_sym in norm_text and symptom not in detected:
            detected.append(symptom)

    return detected


_DRUG_ALIAS_ENRICHMENTS: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (
        ("telma", "telmisartan"),
        ("telma", "bp ki goli", "neeli goli", "blood pressure pill"),
    ),
    (
        ("ecosprin", "aspirin", "clopidogrel", "ecosprin av"),
        ("ecosprin", "khoon patla karne ki goli", "heart pill"),
    ),
    (
        ("glycomet", "metformin", "glimepiride", "sitagliptin"),
        ("glycomet", "metformin", "sugar ki goli", "diabetes pill"),
    ),
    (
        ("glargine", "insulin", "lantus", "mixtard"),
        ("insulin", "sugar injection", "raat ka injection"),
    ),
    (
        ("dolo", "paracetamol", "crocin", "calpol"),
        ("dolo", "paracetamol", "bukhar ki goli", "dard ki goli"),
    ),
    (
        ("atorva", "atorvastatin", "rosuvastatin", "rosuvas"),
        ("cholesterol ki goli", "heart pill", "raat wali goli"),
    ),
    (
        ("pan", "pantoprazole", "rabeprazole", "omeprazole", "pan d"),
        ("gas ki goli", "acidity pill", "khali pet wali goli"),
    ),
)

_PURPOSE_ALIAS_ENRICHMENTS: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (("blood pressure", "hypertension", "bp"), ("bp ki goli", "blood pressure pill")),
    (("diabetes", "sugar", "glucose"), ("sugar ki goli", "diabetes pill")),
    (("fever", "pain", "bukhar", "dard"), ("bukhar ki goli", "dard ki goli")),
    (("heart", "cardiac", "thinner", "angioplasty"), ("heart pill", "khoon patla karne ki goli")),
    (("acidity", "gastric", "ulcer", "reflux"), ("gas ki goli", "acidity pill")),
)


def suggest_indian_drug_aliases(
    drug_name: str,
    generic_name: str = "",
    purpose_simple: str = "",
    existing_aliases: Sequence[str] = (),
) -> list[str]:
    """Enrich extracted medication names with Indian Hinglish/Urdu aliases."""
    haystack = normalize_asr_text(f"{drug_name} {generic_name}")
    purpose_norm = normalize_asr_text(purpose_simple)

    merged: list[str] = []
    seen: set[str] = set()

    def _add(alias: str) -> None:
        cleaned = alias.strip()
        key = cleaned.lower()
        if cleaned and len(cleaned) <= 160 and key not in seen:
            seen.add(key)
            merged.append(cleaned)

    for alias in existing_aliases:
        _add(alias)

    base_token = normalize_asr_text(drug_name).split()
    if base_token:
        _add(base_token[0])

    for triggers, aliases in _DRUG_ALIAS_ENRICHMENTS:
        if any(re.search(rf"\b{re.escape(trig)}\b", haystack) for trig in triggers):
            for alias in aliases:
                _add(alias)

    for triggers, aliases in _PURPOSE_ALIAS_ENRICHMENTS:
        if any(re.search(rf"\b{re.escape(trig)}\b", purpose_norm) for trig in triggers):
            for alias in aliases:
                _add(alias)

    return merged[:20]
