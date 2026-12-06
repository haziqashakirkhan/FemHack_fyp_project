"""REST API routes for Sahulat AI Concierge with strict authentication and user isolation."""

from typing import Any, Optional

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.models import Conversation, Message, UserAccount
from app.database.session import get_db
from app.schemas.api import (
    CancelBookingRequest,
    ChatRequest,
    ChatResponse,
    ConfirmActionRequest,
    MemoryUpdateRequest,
    MemoryUpsertRequest,
    TicketCreateRequest,
    TicketStatusUpdateRequest,
    WalletResponse,
)
from app.schemas.auth import (
    AuthMessageResponse,
    AuthResponse,
    LoginRequest,
    RegisterRequest,
    UserProfileResponse,
)
from app.services.auth_service import (
    _extract_bearer_token,
    login_user,
    logout_user,
    register_user,
    require_auth_user,
)
from app.services.chat_service import process_chat_turn
from app.services.confirmation_service import confirm_pending_action
from app.services.memory_service import (
    delete_user_memory,
    get_conversation_detail,
    get_cross_session_context,
    update_user_memory,
    upsert_user_memory,
)
from app.services.observability_service import get_monitoring_summary, get_observability_report
from app.services.ticket_service import (
    create_support_ticket,
    get_ticket_for_user,
    list_all_tickets_staff,
    list_user_tickets,
    update_ticket_status,
)
from app.services.trace_service import get_traces_for_conversation
from app.tools.booking_tools import cancel_booking, get_booking_history
from app.tools.provider_tools import search_providers
from app.tools.wallet_tools import check_wallet_balance, get_wallet_transactions

router = APIRouter(prefix="/api", tags=["Sahulat Concierge API"])


def _to_user_profile(user: UserAccount) -> UserProfileResponse:
    return UserProfileResponse(
        full_name=user.full_name,
        email=user.email,
        area=user.area,
        preferred_language=user.preferred_language,
    )


def _enforce_matching_customer_id(provided_id: Optional[str], auth_user: UserAccount, action: str) -> str:
    """Never trust a client-supplied customer_id that differs from the authenticated user."""
    if provided_id and provided_id.strip() != auth_user.customer_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"You cannot {action} for another user.",
        )
    return auth_user.customer_id


# ---------------------------------------------------------------------------
# Public Authentication Endpoints
# ---------------------------------------------------------------------------

@router.post("/auth/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register_endpoint(payload: RegisterRequest, db: Session = Depends(get_db)) -> AuthResponse:
    """Register a new Sahulat member account with hashed password and persistent session."""
    token, user = register_user(
        db=db,
        full_name=payload.full_name,
        email=payload.email,
        password=payload.password,
        phone=payload.phone,
        area=payload.area,
        preferred_language=payload.preferred_language,
    )
    return AuthResponse(token=token, user=_to_user_profile(user))


@router.post("/auth/login", response_model=AuthResponse)
def login_endpoint(payload: LoginRequest, db: Session = Depends(get_db)) -> AuthResponse:
    """Verify credentials and return a persistent Bearer session token."""
    token, user = login_user(db=db, email=payload.email, password=payload.password)
    return AuthResponse(token=token, user=_to_user_profile(user))


@router.post("/auth/logout", response_model=AuthMessageResponse)
def logout_endpoint(
    authorization: Optional[str] = Header(default=None),
    _user: UserAccount = Depends(require_auth_user),
    db: Session = Depends(get_db),
) -> AuthMessageResponse:
    """Revoke the current session token."""
    token = _extract_bearer_token(authorization)
    if token:
        logout_user(db, token)
    return AuthMessageResponse(success=True, message="Signed out successfully.", redirect_to="/login")


@router.get("/auth/me", response_model=UserProfileResponse)
def me_endpoint(user: UserAccount = Depends(require_auth_user)) -> UserProfileResponse:
    """Return the authenticated member's profile without exposing internal IDs."""
    return _to_user_profile(user)


@router.get("/auth/conversations")
def list_my_conversations_endpoint(
    user: UserAccount = Depends(require_auth_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """List persisted conversations belonging strictly to the authenticated user."""
    convs = db.scalars(
        select(Conversation)
        .where(Conversation.customer_id == user.customer_id)
        .order_by(Conversation.updated_at.desc())
        .limit(15)
    ).all()
    items = []
    for c in convs:
        first_user_msg = db.scalar(
            select(Message)
            .where(Message.conversation_id == c.conversation_id, Message.role == "user")
            .order_by(Message.id.asc())
            .limit(1)
        )
        title = (first_user_msg.content[:48] + "...") if first_user_msg and len(first_user_msg.content) > 48 else (
            first_user_msg.content if first_user_msg else "New conversation"
        )
        items.append(
            {
                "conversation_id": c.conversation_id,
                "title": title,
                "preferred_area": c.preferred_area,
                "updated_at": c.updated_at.isoformat() if c.updated_at else None,
            }
        )
    return {"count": len(items), "conversations": items}


# ---------------------------------------------------------------------------
# Public Provider Catalogue (non-sensitive reference data)
# ---------------------------------------------------------------------------

@router.get("/providers")
def list_providers_endpoint(
    query: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    service_name: Optional[str] = Query(default=None),
    area: Optional[str] = Query(default=None),
    verified_only: bool = Query(default=False),
    min_rating: Optional[float] = Query(default=None, ge=0.0, le=5.0),
    limit: int = Query(default=10, ge=1, le=50),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Search public service providers with pricing ranges and review counts."""
    items = search_providers(
        db=db,
        query=query,
        category=category,
        service_name=service_name,
        area=area,
        verified_only=verified_only,
        min_rating=min_rating,
        limit=limit,
    )
    return {"count": len(items), "providers": items}


# ---------------------------------------------------------------------------
# Protected User-Scoped Endpoints (Authentication + Ownership Enforced)
# ---------------------------------------------------------------------------

@router.post("/chat", response_model=ChatResponse)
def chat_endpoint(
    payload: ChatRequest,
    auth_user: UserAccount = Depends(require_auth_user),
    db: Session = Depends(get_db),
) -> ChatResponse:
    """Route an authenticated user's message through the multi-agent concierge."""
    effective_customer_id = _enforce_matching_customer_id(payload.customer_id, auth_user, "send chat")
    if payload.conversation_id:
        existing_conv = db.scalar(
            select(Conversation).where(
                Conversation.conversation_id == payload.conversation_id.strip()
            )
        )
        if existing_conv and existing_conv.customer_id and existing_conv.customer_id != auth_user.customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have access to this conversation.",
            )

    result = process_chat_turn(
        db=db,
        message=payload.message,
        conversation_id=payload.conversation_id,
        customer_id=effective_customer_id,
        preferred_language=payload.preferred_language,
    )
    return ChatResponse(**result)


@router.get("/conversations/{conversation_id}")
def get_conversation_endpoint(
    conversation_id: str,
    auth_user: UserAccount = Depends(require_auth_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Retrieve persisted conversation messages belonging strictly to the authenticated user."""
    detail = get_conversation_detail(db, conversation_id)
    if not detail:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Conversation '{conversation_id}' not found.",
        )
    if detail["customer_id"] != auth_user.customer_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this conversation.",
        )
    return detail


@router.get("/bookings")
def list_bookings_endpoint(
    customer_id: Optional[str] = Query(default=None),
    booking_status: Optional[str] = Query(default=None, alias="status"),
    include_historical: bool = Query(default=True),
    limit: int = Query(default=20, ge=1, le=100),
    auth_user: UserAccount = Depends(require_auth_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """List bookings strictly scoped to the authenticated user."""
    effective_customer_id = _enforce_matching_customer_id(customer_id, auth_user, "view bookings")
    items = get_booking_history(
        db=db,
        customer_id=effective_customer_id,
        status=booking_status,
        include_historical=include_historical,
        limit=limit,
    )
    return {"count": len(items), "bookings": items}


@router.get("/bookings/{booking_id}")
def get_booking_endpoint(
    booking_id: str,
    auth_user: UserAccount = Depends(require_auth_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Retrieve one booking belonging strictly to the authenticated user."""
    rows = get_booking_history(db=db, booking_id=booking_id, limit=1)
    if not rows:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Booking '{booking_id}' not found.",
        )
    if rows[0]["customer_id"] != auth_user.customer_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot view another user's booking.",
        )
    return rows[0]


@router.post("/bookings/{booking_id}/cancel")
def cancel_booking_endpoint(
    booking_id: str,
    payload: CancelBookingRequest = Body(default_factory=CancelBookingRequest),
    auth_user: UserAccount = Depends(require_auth_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Cancel a live booking owned by the authenticated user."""
    effective_customer_id = _enforce_matching_customer_id(payload.customer_id, auth_user, "cancel a booking")
    res = cancel_booking(
        db=db,
        booking_id=booking_id,
        customer_id=effective_customer_id,
        reason=payload.reason,
    )
    if not res["success"]:
        err = res["error"]
        lower_err = err.lower()
        if "not found" in lower_err:
            code = status.HTTP_404_NOT_FOUND
        elif "does not belong" in lower_err:
            code = status.HTTP_403_FORBIDDEN
        else:
            code = status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=err)
    return res


@router.post("/confirmations/{confirmation_id}/confirm")
def confirm_action_endpoint(
    confirmation_id: str,
    payload: ConfirmActionRequest = Body(default_factory=ConfirmActionRequest),
    auth_user: UserAccount = Depends(require_auth_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Execute a pending booking or wallet charge owned by the authenticated user."""
    effective_customer_id = _enforce_matching_customer_id(payload.customer_id, auth_user, "confirm an action")
    res = confirm_pending_action(
        db=db,
        confirmation_id=confirmation_id,
        customer_id=effective_customer_id,
    )
    if not res["success"]:
        err = res["error"]
        lower_err = err.lower()
        if "not found" in lower_err:
            code = status.HTTP_404_NOT_FOUND
        elif "unauthorized" in lower_err:
            code = status.HTTP_403_FORBIDDEN
        else:
            code = status.HTTP_409_CONFLICT
        raise HTTPException(status_code=code, detail=err)
    return res


@router.get("/wallet", response_model=WalletResponse)
def get_wallet_endpoint(
    customer_id: Optional[str] = Query(default=None, min_length=1, max_length=20),
    conversation_id: Optional[str] = Query(default=None),
    auth_user: UserAccount = Depends(require_auth_user),
    db: Session = Depends(get_db),
) -> WalletResponse:
    """Retrieve wallet balance strictly for the authenticated user."""
    effective_customer_id = _enforce_matching_customer_id(customer_id, auth_user, "view wallet")
    res = check_wallet_balance(
        db=db, customer_id=effective_customer_id, conversation_id=conversation_id
    )
    if not res["found"]:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=res["error"])
    return WalletResponse(
        wallet_id=res["wallet_id"],
        customer_id=res["customer_id"],
        balance_pkr=res["balance_pkr"],
        session_limit_pkr=res["session_limit_pkr"],
        session_spent_pkr=res["session_spent_pkr"],
        remaining_session_limit_pkr=res["remaining_session_limit_pkr"],
    )


@router.get("/transactions")
def list_transactions_endpoint(
    customer_id: Optional[str] = Query(default=None),
    booking_id: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    auth_user: UserAccount = Depends(require_auth_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """List wallet transactions strictly for the authenticated user."""
    effective_customer_id = _enforce_matching_customer_id(customer_id, auth_user, "view transactions")
    items = get_wallet_transactions(
        db=db, customer_id=effective_customer_id, booking_id=booking_id, limit=limit
    )
    return {"count": len(items), "transactions": items}


@router.get("/traces/{conversation_id}")
def get_traces_endpoint(
    conversation_id: str,
    auth_user: UserAccount = Depends(require_auth_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Retrieve agent execution traces strictly for the authenticated user's conversation."""
    conv = db.scalar(select(Conversation).where(Conversation.conversation_id == conversation_id))
    if not conv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Conversation '{conversation_id}' not found.",
        )
    if conv.customer_id != auth_user.customer_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this conversation's traces.",
        )
    traces = get_traces_for_conversation(db, conversation_id)
    return {"conversation_id": conversation_id, "count": len(traces), "traces": traces}


# ---------------------------------------------------------------------------
# Persistent Cross-Session Memory Endpoints (User-Isolated)
# ---------------------------------------------------------------------------

@router.get("/memories")
def list_memories_endpoint(
    auth_user: UserAccount = Depends(require_auth_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return persistent memories and recent booking context strictly for the authenticated user."""
    ctx = get_cross_session_context(db, auth_user.customer_id)
    return {
        "count": len(ctx["memories"]),
        "memories": ctx["memories"],
        "recent_bookings": ctx["recent_bookings"],
    }


@router.post("/memories", status_code=status.HTTP_201_CREATED)
def upsert_memory_endpoint(
    payload: MemoryUpsertRequest,
    auth_user: UserAccount = Depends(require_auth_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Create or update a persistent memory for the authenticated user."""
    mem = upsert_user_memory(
        db=db,
        customer_id=auth_user.customer_id,
        memory_key=payload.memory_key,
        memory_value=payload.memory_value,
        category=payload.category,
    )
    return {
        "memory_id": mem.memory_id,
        "memory_key": mem.memory_key,
        "memory_value": mem.memory_value,
        "category": mem.category,
    }


@router.patch("/memories/{memory_id}")
def update_memory_endpoint(
    memory_id: str,
    payload: MemoryUpdateRequest,
    auth_user: UserAccount = Depends(require_auth_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Update a persistent memory owned by the authenticated user."""
    updated = update_user_memory(db, auth_user.customer_id, memory_id, payload.memory_value)
    if not updated:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Memory '{memory_id}' not found for your account.",
        )
    return updated


@router.delete("/memories/{memory_id}")
def delete_memory_endpoint(
    memory_id: str,
    auth_user: UserAccount = Depends(require_auth_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Remove an outdated or irrelevant memory owned by the authenticated user."""
    deleted = delete_user_memory(db, auth_user.customer_id, memory_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Memory '{memory_id}' not found for your account.",
        )
    return {"success": True, "deleted_memory_id": memory_id}


# ---------------------------------------------------------------------------
# Human-in-the-Loop Escalation Ticket Endpoints
# ---------------------------------------------------------------------------

def _require_staff_key(x_support_staff_key: Optional[str]) -> None:
    expected = get_settings().support_staff_key.strip()
    if not expected or not x_support_staff_key or x_support_staff_key.strip() != expected:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Valid support staff credentials are required.",
        )


@router.get("/tickets")
def list_my_tickets_endpoint(
    auth_user: UserAccount = Depends(require_auth_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """List support escalation tickets strictly belonging to the authenticated user."""
    items = list_user_tickets(db, auth_user.customer_id)
    return {"count": len(items), "tickets": items}


@router.post("/tickets", status_code=status.HTTP_201_CREATED)
def create_ticket_endpoint(
    payload: TicketCreateRequest,
    auth_user: UserAccount = Depends(require_auth_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Create a persistent human support escalation ticket for the authenticated user."""
    return create_support_ticket(
        db=db,
        customer_id=auth_user.customer_id,
        issue_summary=payload.issue_summary,
        conversation_id=payload.conversation_id,
        booking_id=payload.booking_id,
        category=payload.category,
    )


@router.get("/tickets/{ticket_id}")
def get_my_ticket_endpoint(
    ticket_id: str,
    auth_user: UserAccount = Depends(require_auth_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Retrieve a support ticket strictly belonging to the authenticated user."""
    ticket = get_ticket_for_user(db, ticket_id, auth_user.customer_id)
    if not ticket:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Support ticket '{ticket_id}' not found for your account.",
        )
    return ticket


@router.get("/staff/tickets")
def staff_list_tickets_endpoint(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    x_support_staff_key: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Allow authorized support staff to inspect all escalation tickets."""
    _require_staff_key(x_support_staff_key)
    items = list_all_tickets_staff(db, status_filter=status_filter)
    return {"count": len(items), "tickets": items}


@router.patch("/tickets/{ticket_id}/status")
def staff_update_ticket_status_endpoint(
    ticket_id: str,
    payload: TicketStatusUpdateRequest,
    x_support_staff_key: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Allow authorized support staff to update ticket status ('Open', 'In Review', 'Resolved')."""
    _require_staff_key(x_support_staff_key)
    try:
        updated = update_ticket_status(db, ticket_id, payload.status, staff_note=payload.staff_note)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if not updated:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Support ticket '{ticket_id}' not found.",
        )
    return updated


# ---------------------------------------------------------------------------
# Monitoring & Per-Scenario Cost/Latency Observability Endpoints
# ---------------------------------------------------------------------------

@router.get("/monitoring/summary")
def monitoring_summary_endpoint(
    _auth_user: UserAccount = Depends(require_auth_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return structured API, agent, database, and LLM error counts without PII."""
    return get_monitoring_summary(db)


@router.get("/observability/report")
def observability_report_endpoint(
    _auth_user: UserAccount = Depends(require_auth_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return per-scenario latency, failure rate, token usage, and estimated cost report."""
    return get_observability_report(db)
