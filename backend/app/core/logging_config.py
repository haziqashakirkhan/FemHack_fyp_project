"""Structured logging configuration with PII and secret redaction."""

import logging
import re
from typing import Any

EMAIL_RE = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
PHONE_RE = re.compile(r"\b03\d{2}-?\d{7}\b")
GROQ_KEY_RE = re.compile(r"gsk_[A-Za-z0-9]{10,}")


def redact_sensitive_text(text: str) -> str:
    """Mask email addresses, Pakistani mobile numbers, and API keys."""
    if not text:
        return text
    masked = GROQ_KEY_RE.sub("[REDACTED_API_KEY]", text)
    masked = EMAIL_RE.sub("[REDACTED_EMAIL]", masked)
    masked = PHONE_RE.sub("[REDACTED_PHONE]", masked)
    return masked


def redact_dict(data: Any) -> Any:
    """Recursively redact sensitive strings inside dicts and lists."""
    if isinstance(data, dict):
        sanitized = {}
        for k, v in data.items():
            lower_k = str(k).lower()
            if any(secret in lower_k for secret in ("api_key", "password", "secret", "token")):
                sanitized[k] = "[REDACTED]"
            elif lower_k in ("email", "phone"):
                sanitized[k] = "[REDACTED]"
            else:
                sanitized[k] = redact_dict(v)
        return sanitized
    if isinstance(data, list):
        return [redact_dict(item) for item in data]
    if isinstance(data, str):
        return redact_sensitive_text(data)
    return data


class PIIRedactingFilter(logging.Filter):
    """Logging filter that strips PII and API keys from log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_sensitive_text(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    redact_sensitive_text(a) if isinstance(a, str) else a for a in record.args
                )
            elif isinstance(record.args, dict):
                record.args = redact_dict(record.args)
        return True


def configure_logging(level: str = "INFO") -> logging.Logger:
    """Configure root logger once with a redacting formatter/filter."""
    root = logging.getLogger("sahulat")
    if not root.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter(
            "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
        )
        handler.setFormatter(formatter)
        handler.addFilter(PIIRedactingFilter())
        root.addHandler(handler)
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    return root
