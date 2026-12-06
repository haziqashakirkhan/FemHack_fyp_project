"""Persistent conversation memory and user preference management in SQLite."""

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.base import extract_area
from app.database.models import Conversation, Customer, Message
from app.tools.booking_tools import get_booking_history


def _parse_prefs(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def extract_preferences_from_message(message: str, current_prefs: dict[str, Any]) -> dict[str, Any]:
    """Update structured user preferences (female provider, verified only, language) from text."""
    updated = dict(current_prefs)
    lowered = message.lower()

    if any(kw in lowered for kw in ("female provider", "female doctor", "lady doctor", "female cleaner", "female staff")):
        updated["female_provider"] = True
    if "verified" in lowered:
        updated["verified_only"] = True
    if "roman urdu" in lowered:
        updated["preferred_language"] = "Roman Urdu"
    elif "urdu" in lowered:
        updated["preferred_language"] = "Urdu"
    elif "english" in lowered:
        updated["preferred_language"] = "English"

    return updated


def get_or_create_conversation(
    db: Session,
    conversation_id: str,
    customer_id: str | None = None,
) -> Conversation:
    """Fetch an existing Conversation or create one, hydrating defaults from Customer profile."""
    cid = customer_id.strip() if customer_id and customer_id.strip() else None
    conv = db.scalar(select(Conversation).where(Conversation.conversation_id == conversation_id))
    if conv:
        if cid and not conv.customer_id:
            if db.scalar(select(Customer).where(Customer.customer_id == cid)):
                conv.customer_id = cid
                db.commit()
                db.refresh(conv)
        return conv

    default_area = None
    prefs: dict[str, Any] = {}
    valid_cid = None
    if cid:
        cust = db.scalar(select(Customer).where(Customer.customer_id == cid))
        if cust:
            valid_cid = cust.customer_id
            default_area = cust.area
            prefs["customer_default_area"] = cust.area
            prefs["preferred_language"] = cust.preferred_language

    conv = Conversation(
        conversation_id=conversation_id,
        customer_id=valid_cid,
        preferred_area=default_area,
        preferences_json=json.dumps(prefs),
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return conv


def update_conversation_context(
    db: Session,
    conv: Conversation,
    message: str,
    new_area: str | None = None,
    active_intent: str | None = None,
) -> Conversation:
    """Persist updated preferred_area, preferences_json, and active_intent."""
    prefs = extract_preferences_from_message(message, _parse_prefs(conv.preferences_json))
    explicit_area = extract_area(message)
    if explicit_area:
        conv.preferred_area = explicit_area
    elif new_area:
        conv.preferred_area = new_area

    conv.preferences_json = json.dumps(prefs)
    if active_intent:
        conv.active_intent = active_intent
    db.commit()
    db.refresh(conv)
    return conv


def append_message(
    db: Session,
    conversation_id: str,
    role: str,
    content: str,
    agent_name: str | None = None,
    llm_mode: str | None = None,
) -> Message:
    """Persist one conversation message to SQLite."""
    msg = Message(
        conversation_id=conversation_id,
        role=role,
        content=content,
        agent_name=agent_name,
        llm_mode=llm_mode,
    )
    db.add(msg)
    db.commit()
    db.refresh(msg)
    return msg


def get_recent_messages(db: Session, conversation_id: str, limit: int = 10) -> list[dict[str, str]]:
    """Return recent messages for context carryover."""
    rows = db.scalars(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.id.desc())
        .limit(limit)
    ).all()
    return [
        {"role": m.role, "content": m.content, "agent_name": m.agent_name or ""}
        for m in reversed(rows)
    ]


def get_conversation_detail(db: Session, conversation_id: str) -> dict[str, Any] | None:
    """Return persisted conversation metadata, preferences, messages, and booking history."""
    conv = db.scalar(select(Conversation).where(Conversation.conversation_id == conversation_id))
    if not conv:
        return None

    messages = db.scalars(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.id.asc())
    ).all()

    history = (
        get_booking_history(db, customer_id=conv.customer_id, limit=10)
        if conv.customer_id
        else []
    )

    return {
        "conversation_id": conv.conversation_id,
        "customer_id": conv.customer_id,
        "preferred_area": conv.preferred_area,
        "preferences": _parse_prefs(conv.preferences_json),
        "active_intent": conv.active_intent,
        "created_at": conv.created_at.isoformat() if conv.created_at else None,
        "updated_at": conv.updated_at.isoformat() if conv.updated_at else None,
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "agent_name": m.agent_name,
                "llm_mode": m.llm_mode,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in messages
        ],
        "booking_history": history,
    }
