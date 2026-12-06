"""Human-in-the-loop support ticket creation and status management."""

from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging_config import configure_logging
from app.database.models import SupportTicket

logger = configure_logging()

VALID_TICKET_STATUSES = ("Open", "In Review", "Resolved")


def _serialize_ticket(ticket: SupportTicket) -> dict[str, Any]:
    return {
        "ticket_id": ticket.ticket_id,
        "customer_id": ticket.customer_id,
        "conversation_id": ticket.conversation_id,
        "booking_id": ticket.booking_id,
        "category": ticket.category,
        "issue_summary": ticket.issue_summary,
        "status": ticket.status,
        "staff_note": ticket.staff_note,
        "created_at": ticket.created_at.isoformat() if ticket.created_at else None,
        "updated_at": ticket.updated_at.isoformat() if ticket.updated_at else None,
    }


def create_support_ticket(
    db: Session,
    customer_id: str,
    issue_summary: str,
    conversation_id: str | None = None,
    booking_id: str | None = None,
    category: str = "complaint",
) -> dict[str, Any]:
    """Create a persistent human escalation support ticket with status='Open'."""
    ticket_id = f"TCK-{uuid4().hex[:8].upper()}"
    summary = " ".join(issue_summary.strip().split())[:500] or "Customer requested human support."
    ticket = SupportTicket(
        ticket_id=ticket_id,
        customer_id=customer_id,
        conversation_id=conversation_id,
        booking_id=booking_id,
        category=category,
        issue_summary=summary,
        status="Open",
    )
    db.add(ticket)
    db.commit()
    db.refresh(ticket)
    logger.info(
        "support_ticket_created ticket_id=%s category=%s status=%s",
        ticket_id,
        category,
        ticket.status,
    )
    return _serialize_ticket(ticket)


def list_user_tickets(db: Session, customer_id: str) -> list[dict[str, Any]]:
    """List support tickets strictly belonging to customer_id."""
    rows = db.scalars(
        select(SupportTicket)
        .where(SupportTicket.customer_id == customer_id)
        .order_by(SupportTicket.created_at.desc(), SupportTicket.ticket_id.asc())
    ).all()
    return [_serialize_ticket(r) for r in rows]


def get_ticket_for_user(db: Session, ticket_id: str, customer_id: str) -> dict[str, Any] | None:
    """Fetch a single support ticket only if owned by customer_id."""
    ticket = db.scalar(
        select(SupportTicket).where(
            SupportTicket.ticket_id == ticket_id,
            SupportTicket.customer_id == customer_id,
        )
    )
    return _serialize_ticket(ticket) if ticket else None


def list_all_tickets_staff(db: Session, status_filter: str | None = None) -> list[dict[str, Any]]:
    """List support tickets for human support staff review."""
    stmt = select(SupportTicket).order_by(SupportTicket.created_at.desc())
    if status_filter and status_filter in VALID_TICKET_STATUSES:
        stmt = stmt.where(SupportTicket.status == status_filter)
    rows = db.scalars(stmt).all()
    return [_serialize_ticket(r) for r in rows]


def update_ticket_status(
    db: Session,
    ticket_id: str,
    new_status: str,
    staff_note: str | None = None,
) -> dict[str, Any] | None:
    """Update support ticket status ('Open' | 'In Review' | 'Resolved') by human staff."""
    if new_status not in VALID_TICKET_STATUSES:
        raise ValueError(f"Invalid ticket status '{new_status}'. Allowed: {VALID_TICKET_STATUSES}")
    ticket = db.scalar(select(SupportTicket).where(SupportTicket.ticket_id == ticket_id))
    if not ticket:
        return None
    ticket.status = new_status
    if staff_note is not None:
        ticket.staff_note = staff_note.strip()[:500]
    db.commit()
    db.refresh(ticket)
    logger.info("support_ticket_updated ticket_id=%s status=%s", ticket_id, new_status)
    return _serialize_ticket(ticket)
