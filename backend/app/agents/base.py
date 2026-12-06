"""Shared parsing helpers and structured result types for specialist agents."""

import re
from dataclasses import dataclass, field
from typing import Any, Optional

KNOWN_AREAS = (
    "North Nazimabad",
    "Gulistan-e-Johar",
    "Gulshan-e-Iqbal",
    "FB Area",
    "Clifton",
    "Nazimabad",
    "Korangi",
    "Saddar",
    "PECHS",
    "Malir",
    "Lyari",
    "DHA",
)

DATE_RE = re.compile(r"\b(202\d-\d{2}-\d{2})\b")
SLOT_RE = re.compile(r"\b(09:00|11:00|13:00|15:00|17:00|19:00|\d{1,2}:\d{2})\b")
PROVIDER_ID_RE = re.compile(r"\b(P\d{4})\b", re.IGNORECASE)
BOOKING_ID_RE = re.compile(r"\b(BLIVE-[A-Z0-9]+|B\d{6})\b", re.IGNORECASE)


@dataclass
class AgentResult:
    """Standard structured output returned by every specialist agent."""

    agent_name: str
    reply: str
    llm_mode: str = "fallback"
    model: Optional[str] = None
    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    total_tokens: Optional[int] = None
    llm_error_type: Optional[str] = None
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    pending_confirmation: Optional[dict[str, Any]] = None
    data: dict[str, Any] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


AREA_ALIASES = {
    "gulshan": "Gulshan-e-Iqbal",
    "johar": "Gulistan-e-Johar",
}


def extract_area(text: str, default_area: str | None = None) -> str | None:
    """Extract a known Karachi area from text (checking longer names first)."""
    lowered = text.lower()
    for area in KNOWN_AREAS:
        if area.lower() in lowered:
            return area
    for alias, canonical in AREA_ALIASES.items():
        if re.search(rf"\b{re.escape(alias)}\b", lowered):
            return canonical
    return default_area


def extract_date(text: str) -> str | None:
    match = DATE_RE.search(text)
    return match.group(1) if match else None


def extract_slot(text: str) -> str | None:
    match = SLOT_RE.search(text)
    if not match:
        return None
    raw = match.group(1)
    if len(raw) == 4 and raw[1] == ":":
        raw = "0" + raw
    return raw


def extract_provider_id(text: str) -> str | None:
    match = PROVIDER_ID_RE.search(text)
    return match.group(1).upper() if match else None


def extract_booking_id(text: str) -> str | None:
    match = BOOKING_ID_RE.search(text)
    return match.group(1).upper() if match else None
