"""Structured JSON logging with secret and PII redaction."""

from datetime import datetime, timezone
import json
import logging
import re

from app.core.config import get_settings
from app.db.privacy import scrub_pii

_SECRET_PATTERN_RE = re.compile(
    r"(?i)(?:bearer\s+[a-z0-9._\-]+|(?:gsk_|AIza|sk-or-v1-|sk-)[A-Za-z0-9_\-]{8,})"
)


def redact_secrets_and_pii(message: str) -> str:
    """Scrub API keys, configured secret values, bearer tokens, and PII from log lines."""
    if not message:
        return message
    scrubbed = _SECRET_PATTERN_RE.sub("[REDACTED_SECRET]", message)
    try:
        settings = get_settings()
        for secret in (
            settings.GROQ_API_KEY,
            settings.GEMINI_API_KEY,
            settings.SARVAM_API_KEY,
            settings.OPENROUTER_API_KEY,
        ):
            if secret and len(secret) >= 6:
                scrubbed = scrubbed.replace(secret, "[REDACTED_SECRET]")
    except Exception:
        pass
    return scrub_pii(scrubbed)


class StructuredJsonFormatter(logging.Formatter):
    """Emit single-line JSON log records safe for production observability."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_secrets_and_pii(record.getMessage()),
        }
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: int = logging.INFO) -> None:
    """Configure root logger once with structured JSON output."""
    root = logging.getLogger()
    root.setLevel(level)
    if not any(isinstance(h.formatter, StructuredJsonFormatter) for h in root.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(StructuredJsonFormatter())
        root.handlers.clear()
        root.addHandler(handler)


def get_logger(name: str) -> logging.Logger:
    """Return a module logger under the configured JSON logging format."""
    configure_logging()
    return logging.getLogger(name)
