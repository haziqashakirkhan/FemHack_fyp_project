"""Pydantic v2 request and response schemas for all Sahulat REST API endpoints."""

from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator


class ChatRequest(BaseModel):
    """Input payload for POST /api/chat."""

    message: str = Field(..., min_length=1, max_length=2000)
    conversation_id: Optional[str] = Field(default=None, max_length=64)
    customer_id: Optional[str] = Field(default=None, max_length=20)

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
    preferences: dict[str, Any] = Field(default_factory=dict)
    completed_intents: list[str] = Field(default_factory=list)
    handoffs: list[dict[str, Any]] = Field(default_factory=list)
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    pending_confirmations: list[dict[str, Any]] = Field(default_factory=list)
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
