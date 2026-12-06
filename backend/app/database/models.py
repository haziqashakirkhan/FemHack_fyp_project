"""SQLAlchemy ORM models for Sahulat dataset entities and runtime concierge state."""

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base


def utc_now() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# Dataset Models (mapped 1:1 to Sahulat_Data_Pack/clean/ schemas)
# ---------------------------------------------------------------------------

class Customer(Base):
    """Customer profile from customers.csv."""

    __tablename__ = "customers"

    customer_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    gender: Mapped[str] = mapped_column(String(10), nullable=False)
    email: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    phone: Mapped[str] = mapped_column(String(30), nullable=False)
    area: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    city: Mapped[str] = mapped_column(String(60), nullable=False, default="Karachi")
    signup_date: Mapped[str] = mapped_column(String(20), nullable=False)
    preferred_language: Mapped[str] = mapped_column(String(30), nullable=False)

    bookings: Mapped[list["Booking"]] = relationship(back_populates="customer")
    wallet: Mapped[Optional["WalletAccount"]] = relationship(back_populates="customer", uselist=False)


class Service(Base):
    """Service catalogue item from services.csv."""

    __tablename__ = "services"

    service_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    category: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    service_name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    min_price_pkr: Mapped[int] = mapped_column(Integer, nullable=False)
    max_price_pkr: Mapped[int] = mapped_column(Integer, nullable=False)

    providers: Mapped[list["Provider"]] = relationship(back_populates="service")
    bookings: Mapped[list["Booking"]] = relationship(back_populates="service")


class Provider(Base):
    """Service provider from providers.csv / providers.json."""

    __tablename__ = "providers"

    provider_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    provider_name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    service_id: Mapped[str] = mapped_column(
        String(20), ForeignKey("services.service_id"), nullable=False, index=True
    )
    category: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    areas_served: Mapped[str] = mapped_column(Text, nullable=False)
    rating_avg: Mapped[float] = mapped_column(Float, nullable=False)
    years_experience: Mapped[int] = mapped_column(Integer, nullable=False)
    verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    joined_date: Mapped[str] = mapped_column(String(20), nullable=False)

    service: Mapped["Service"] = relationship(back_populates="providers")
    availability_slots: Mapped[list["ProviderAvailability"]] = relationship(back_populates="provider")
    bookings: Mapped[list["Booking"]] = relationship(back_populates="provider")


class ProviderAvailability(Base):
    """Available time slots from provider_availability.csv with live booking lock."""

    __tablename__ = "provider_availability"
    __table_args__ = (
        UniqueConstraint("provider_id", "date", "slot", name="uq_provider_date_slot"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    provider_id: Mapped[str] = mapped_column(
        String(20), ForeignKey("providers.provider_id"), nullable=False, index=True
    )
    date: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    slot: Mapped[str] = mapped_column(String(10), nullable=False)
    is_booked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    provider: Mapped["Provider"] = relationship(back_populates="availability_slots")


class Booking(Base):
    """Historical bookings from bookings.csv and new runtime bookings."""

    __tablename__ = "bookings"
    __table_args__ = (
        Index(
            "ix_unique_active_live_slot",
            "provider_id",
            "scheduled_for",
            "scheduled_slot",
            unique=True,
            sqlite_where=text("scheduled_slot IS NOT NULL AND status != 'Cancelled'"),
            postgresql_where=text("scheduled_slot IS NOT NULL AND status != 'Cancelled'"),
        ),
    )

    booking_id: Mapped[str] = mapped_column(String(30), primary_key=True)
    customer_id: Mapped[str] = mapped_column(
        String(20), ForeignKey("customers.customer_id"), nullable=False, index=True
    )
    provider_id: Mapped[str] = mapped_column(
        String(20), ForeignKey("providers.provider_id"), nullable=False, index=True
    )
    service_id: Mapped[str] = mapped_column(
        String(20), ForeignKey("services.service_id"), nullable=False, index=True
    )
    area: Mapped[str] = mapped_column(String(80), nullable=False)
    booked_at: Mapped[str] = mapped_column(String(30), nullable=False)
    scheduled_for: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    scheduled_slot: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    quoted_price_pkr: Mapped[int] = mapped_column(Integer, nullable=False)
    channel: Mapped[str] = mapped_column(String(30), nullable=False, default="AI Assistant")
    is_historical: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    cancellation_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    customer: Mapped["Customer"] = relationship(back_populates="bookings")
    provider: Mapped["Provider"] = relationship(back_populates="bookings")
    service: Mapped["Service"] = relationship(back_populates="bookings")
    payment: Mapped[Optional["Payment"]] = relationship(back_populates="booking", uselist=False)
    review: Mapped[Optional["Review"]] = relationship(back_populates="booking", uselist=False)


class Payment(Base):
    """Historical payment records from payments.csv."""

    __tablename__ = "payments"

    payment_id: Mapped[str] = mapped_column(String(30), primary_key=True)
    booking_id: Mapped[str] = mapped_column(
        String(30), ForeignKey("bookings.booking_id"), nullable=False, unique=True
    )
    method: Mapped[str] = mapped_column(String(40), nullable=False)
    amount_pkr: Mapped[int] = mapped_column(Integer, nullable=False)
    paid_at: Mapped[str] = mapped_column(String(30), nullable=False)
    is_flagged_fraud: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    booking: Mapped["Booking"] = relationship(back_populates="payment")


class Review(Base):
    """Historical customer reviews from reviews.csv."""

    __tablename__ = "reviews"

    review_id: Mapped[str] = mapped_column(String(30), primary_key=True)
    booking_id: Mapped[str] = mapped_column(
        String(30), ForeignKey("bookings.booking_id"), nullable=False, unique=True
    )
    rating: Mapped[int] = mapped_column(Integer, nullable=False)
    comment: Mapped[str] = mapped_column(Text, nullable=False)
    reviewed_at: Mapped[str] = mapped_column(String(20), nullable=False)

    booking: Mapped["Booking"] = relationship(back_populates="review")


# ---------------------------------------------------------------------------
# Runtime Concierge Models (Memory, Guardrails, Wallet, Tracing)
# ---------------------------------------------------------------------------

class Conversation(Base):
    """Persistent conversation state and remembered user preferences."""

    __tablename__ = "conversations"

    conversation_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    customer_id: Mapped[Optional[str]] = mapped_column(
        String(20), ForeignKey("customers.customer_id"), nullable=True, index=True
    )
    preferred_area: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    preferences_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    active_intent: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    messages: Mapped[list["Message"]] = relationship(
        back_populates="conversation", order_by="Message.id"
    )
    confirmations: Mapped[list["PendingConfirmation"]] = relationship(back_populates="conversation")
    traces: Mapped[list["AgentTrace"]] = relationship(back_populates="conversation")


class Message(Base):
    """Individual user or assistant messages inside a conversation."""

    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("conversations.conversation_id"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)  # user | assistant | system
    content: Mapped[str] = mapped_column(Text, nullable=False)
    agent_name: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    llm_mode: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    conversation: Mapped["Conversation"] = relationship(back_populates="messages")


class PendingConfirmation(Base):
    """Server-side confirmation gate before creating bookings or charging wallet."""

    __tablename__ = "pending_confirmations"

    confirmation_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("conversations.conversation_id"), nullable=False, index=True
    )
    customer_id: Mapped[str] = mapped_column(
        String(20), ForeignKey("customers.customer_id"), nullable=False, index=True
    )
    action_type: Mapped[str] = mapped_column(String(40), nullable=False)  # create_booking | charge_wallet
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    result_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    confirmed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    conversation: Mapped["Conversation"] = relationship(back_populates="confirmations")


class WalletAccount(Base):
    """Simulated PKR wallet account per customer."""

    __tablename__ = "wallet_accounts"

    wallet_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    customer_id: Mapped[str] = mapped_column(
        String(20), ForeignKey("customers.customer_id"), nullable=False, unique=True
    )
    balance_pkr: Mapped[int] = mapped_column(Integer, nullable=False, default=20000)
    session_limit_pkr: Mapped[int] = mapped_column(Integer, nullable=False, default=15000)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    customer: Mapped["Customer"] = relationship(back_populates="wallet")
    transactions: Mapped[list["Transaction"]] = relationship(back_populates="wallet")


class Transaction(Base):
    """Simulated wallet ledger transactions."""

    __tablename__ = "transactions"

    transaction_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    wallet_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("wallet_accounts.wallet_id"), nullable=False, index=True
    )
    customer_id: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    booking_id: Mapped[Optional[str]] = mapped_column(String(30), nullable=True, index=True)
    conversation_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    tx_type: Mapped[str] = mapped_column(String(30), nullable=False)  # debit | refund | topup
    amount_pkr: Mapped[int] = mapped_column(Integer, nullable=False)
    balance_after_pkr: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="completed")
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    wallet: Mapped["WalletAccount"] = relationship(back_populates="transactions")


class AgentTrace(Base):
    """Structured execution trace for LangGraph agent routing and tool calls."""

    __tablename__ = "agent_traces"

    trace_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("conversations.conversation_id"), nullable=False, index=True
    )
    agent_name: Mapped[str] = mapped_column(String(60), nullable=False)
    handoffs_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    tool_calls_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="success")
    duration_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    errors_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    llm_mode: Mapped[str] = mapped_column(String(20), nullable=False, default="fallback")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    conversation: Mapped["Conversation"] = relationship(back_populates="traces")


class UserAccount(Base):
    """Registered customer authentication account linked to a Customer profile."""

    __tablename__ = "user_accounts"

    user_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    customer_id: Mapped[str] = mapped_column(
        String(20), ForeignKey("customers.customer_id"), nullable=False, unique=True
    )
    email: Mapped[str] = mapped_column(String(160), nullable=False, unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    area: Mapped[str] = mapped_column(String(80), nullable=False, default="DHA")
    preferred_language: Mapped[str] = mapped_column(String(30), nullable=False, default="English")
    password_hash: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class AuthSession(Base):
    """Persistent Bearer session token stored in SQLite (survives server restarts)."""

    __tablename__ = "auth_sessions"

    session_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    user_id: Mapped[str] = mapped_column(
        String(40), ForeignKey("user_accounts.user_id"), nullable=False, index=True
    )
    customer_id: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class UserMemory(Base):
    """Persistent cross-session user memory isolated per authenticated customer."""

    __tablename__ = "user_memories"
    __table_args__ = (
        UniqueConstraint("customer_id", "memory_key", name="uq_customer_memory_key"),
    )

    memory_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    customer_id: Mapped[str] = mapped_column(
        String(20), ForeignKey("customers.customer_id"), nullable=False, index=True
    )
    memory_key: Mapped[str] = mapped_column(String(64), nullable=False)
    memory_value: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(30), nullable=False, default="preference")
    source_conversation_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )


class SupportTicket(Base):
    """Human-in-the-loop escalation ticket for unresolved complaints or payment issues."""

    __tablename__ = "support_tickets"

    ticket_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    customer_id: Mapped[str] = mapped_column(
        String(20), ForeignKey("customers.customer_id"), nullable=False, index=True
    )
    conversation_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    booking_id: Mapped[Optional[str]] = mapped_column(String(30), nullable=True, index=True)
    category: Mapped[str] = mapped_column(String(40), nullable=False, default="complaint")
    issue_summary: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="Open", index=True)
    staff_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )


class ObservabilityEvent(Base):
    """Lightweight per-scenario latency, token usage, cost, and error monitoring record."""

    __tablename__ = "observability_events"

    event_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    scenario_name: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    agent_or_model: Mapped[str] = mapped_column(String(100), nullable=False)
    duration_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    prompt_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    completion_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    total_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    estimated_cost_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    cost_status: Mapped[str] = mapped_column(
        String(40), nullable=False, default="unavailable_no_usage"
    )
    success: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    fallback_used: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    error_type: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
