"""Deterministic PII scrubbing and phone masking utilities for DischargeSaathi."""

import re
from typing import Any

# Order matters:
# 1) Explicit country-code / 0-prefixed Indian mobile numbers (so +919876543210 never hits Aadhaar regex)
# 2) 12-digit Aadhaar-like identifiers (plain, spaced, or hyphenated 4-4-4)
# 3) Standalone 10-digit Indian mobile numbers (plain, 5-5 split, or 4-3-3 split)
# 4) Email addresses
_PREFIXED_INDIAN_PHONE_RE = re.compile(
    r"(?:(?<!\d)\+91[\s-]?|(?<!\w)(?:91[\s-]|0))"
    r"(?:[6-9]\d{4}[\s-]?\d{5}|[6-9]\d{3}[\s-]\d{6}|[6-9]\d{3}[\s-]\d{3}[\s-]\d{3})(?!\d)"
)
_AADHAAR_RE = re.compile(r"(?<![\d+])\d{4}[\s-]?\d{4}[\s-]?\d{4}(?!\d)")
_STANDALONE_INDIAN_PHONE_RE = re.compile(
    r"(?<!\d)(?:[6-9]\d{4}[\s-]?\d{5}|[6-9]\d{3}[\s-]\d{6}|[6-9]\d{3}[\s-]\d{3}[\s-]\d{3})(?!\d)"
)
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")


def scrub_pii(text: str) -> str:
    """Deterministically redact Aadhaar numbers, Indian phones, and emails from text."""
    if not text:
        return text
    cleaned = _PREFIXED_INDIAN_PHONE_RE.sub("[REDACTED_PHONE]", text)
    cleaned = _AADHAAR_RE.sub("[REDACTED_ID]", cleaned)
    cleaned = _STANDALONE_INDIAN_PHONE_RE.sub("[REDACTED_PHONE]", cleaned)
    cleaned = _EMAIL_RE.sub("[REDACTED_EMAIL]", cleaned)
    return cleaned


def contains_raw_pii(text: str) -> bool:
    """Return True if text contains unredacted Aadhaar numbers, Indian phones, or emails."""
    if not text:
        return False
    return scrub_pii(text) != text


def mask_phone_number(phone: str) -> str:
    """Return a masked caregiver phone keeping only the last 4 digits (e.g., ******4321)."""
    if not isinstance(phone, str) or not phone.strip():
        raise ValueError("phone must be a non-empty string")
    digits = [ch for ch in phone if ch.isdigit()]
    if len(digits) < 4:
        raise ValueError("phone must contain at least 4 digits")
    last4 = "".join(digits[-4:])
    return f"******{last4}"


def scrub_dict_pii(payload: Any) -> Any:
    """Recursively scrub PII from strings inside nested dict/list JSON payloads."""
    if isinstance(payload, str):
        return scrub_pii(payload)
    if isinstance(payload, list):
        return [scrub_dict_pii(item) for item in payload]
    if isinstance(payload, dict):
        return {key: scrub_dict_pii(value) for key, value in payload.items()}
    return payload
