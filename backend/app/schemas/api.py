"""Pydantic v2 request and response schemas for all Sahulat REST API endpoints."""

from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator


class ChatRequest(BaseModel):
    """Input payload for POST /api/chat."""

    message: str = Field(..., min_length=1, max_length=2000)
    conversation_id: Optional[str] = Field(default=None, max_length=64)
    customer_id: Optional[str] = Field(default=None, max_length=20)
    preferred_language: Optional[str] = Field(default=None, max_length=30)

    @field_validator("preferred_language")
    @classmethod
    def normalize_language(cls, v: Optional[str]) -> Optional[str]:
        if not v:
            return None
        cleaned = v.strip()
        if not cleaned or cleaned.lower() == "auto":
            return None
        allowed = {"english": "English", "roman urdu": "Roman Urdu", "urdu": "Urdu", "mixed": "Mixed"}
        canonical = allowed.get(cleaned.lower())
        if not canonical:
            raise ValueError("preferred_language must be one of: Auto, English, Roman Urdu, Urdu, Mixed")
        return canonical

    @field_validator("message")
    @classmethod
    def message_must_not_be_blank(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("message must not be blank")
        return cleaned


class ChatResponse(BaseModel):
    """Structured response returned by POST /api/chat."""

    conversation_id: str
    trace_id: str
    customer_id: Optional[str] = None
    reply: str
    llm_mode: str
    preferred_area: Optional[str] = None
    preferred_language: str = "English"
    preferences: dict[str, Any] = Field(default_factory=dict)
    completed_intents: list[str] = Field(default_factory=list)
    handoffs: list[dict[str, Any]] = Field(default_factory=list)
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    pending_confirmations: list[dict[str, Any]] = Field(default_factory=list)
    tickets_created: list[dict[str, Any]] = Field(default_factory=list)
    duration_ms: Optional[float] = None
    errors: list[str] = Field(default_factory=list)


class CancelBookingRequest(BaseModel):
    """Optional payload for POST /api/bookings/{booking_id}/cancel."""

    customer_id: Optional[str] = Field(default=None, max_length=20)
    reason: str = Field(default="Cancelled by customer", min_length=1, max_length=300)


class ConfirmActionRequest(BaseModel):
    """Optional payload for POST /api/confirmations/{confirmation_id}/confirm."""

    customer_id: Optional[str] = Field(default=None, max_length=20)


class WalletResponse(BaseModel):
    """Simulated wallet status for GET /api/wallet."""

    wallet_id: str
    customer_id: str
    balance_pkr: int
    session_limit_pkr: int
    session_spent_pkr: int
    remaining_session_limit_pkr: int


class MemoryUpsertRequest(BaseModel):
    """Create or update a persistent user memory entry."""

    memory_key: str = Field(..., min_length=1, max_length=64)
    memory_value: str = Field(..., min_length=1, max_length=500)
    category: str = Field(default="preference", max_length=30)


class MemoryUpdateRequest(BaseModel):
    """Update an existing persistent memory value."""

    memory_value: str = Field(..., min_length=1, max_length=500)


class TicketCreateRequest(BaseModel):
    """Create a human-in-the-loop support ticket."""

    issue_summary: str = Field(..., min_length=3, max_length=500)
    category: str = Field(default="complaint", max_length=40)
    booking_id: Optional[str] = Field(default=None, max_length=30)
    conversation_id: Optional[str] = Field(default=None, max_length=64)


class TicketStatusUpdateRequest(BaseModel):
    """Support staff status update for an escalation ticket."""

    status: str = Field(..., pattern="^(Open|In Review|Resolved)$")
    staff_note: Optional[str] = Field(default=None, max_length=500)
