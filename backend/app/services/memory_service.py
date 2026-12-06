"""Persistent conversation memory and user preference management in SQLite."""

import json
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.base import extract_area
from app.database.models import Conversation, Customer, Message, UserAccount, UserMemory
from app.services.language_service import detect_language
from app.tools.booking_tools import get_booking_history


def _parse_prefs(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def extract_preferences_from_message(
    message: str,
    current_prefs: dict[str, Any],
    explicit_language: str | None = None,
) -> dict[str, Any]:
    """Update structured user preferences (female provider, verified only, language) from text."""
    updated = dict(current_prefs)
    lowered = message.lower()

    if any(kw in lowered for kw in ("female provider", "female doctor", "lady doctor", "female cleaner", "female staff")):
        updated["female_provider"] = True
    if "verified" in lowered:
        updated["verified_only"] = True

    if explicit_language:
        updated["preferred_language"] = explicit_language
    else:
        fallback_lang = str(current_prefs.get("preferred_language") or "English")
        detected_lang = detect_language(message, fallback_language=fallback_lang)
        if detected_lang:
            updated["preferred_language"] = detected_lang

    return updated


def upsert_user_memory(
    db: Session,
    customer_id: str,
    memory_key: str,
    memory_value: str,
    category: str = "preference",
    source_conversation_id: str | None = None,
) -> UserMemory:
    """Create or update a persistent memory entry scoped strictly to customer_id."""
    clean_key = memory_key.strip()[:64]
    existing = db.scalar(
        select(UserMemory).where(
            UserMemory.customer_id == customer_id,
            UserMemory.memory_key == clean_key,
        )
    )
    if existing:
        existing.memory_value = memory_value.strip()
        existing.category = category
        if source_conversation_id:
            existing.source_conversation_id = source_conversation_id
        db.commit()
        db.refresh(existing)
        return existing

    mem = UserMemory(
        memory_id=f"MEM-{uuid4().hex[:10].upper()}",
        customer_id=customer_id,
        memory_key=clean_key,
        memory_value=memory_value.strip(),
        category=category,
        source_conversation_id=source_conversation_id,
    )
    db.add(mem)
    db.commit()
    db.refresh(mem)
    return mem


def get_user_memories(db: Session, customer_id: str) -> list[dict[str, Any]]:
    """Return all persistent memories belonging strictly to customer_id."""
    rows = db.scalars(
        select(UserMemory)
        .where(UserMemory.customer_id == customer_id)
        .order_by(UserMemory.updated_at.desc(), UserMemory.memory_id.asc())
    ).all()
    return [
        {
            "memory_id": m.memory_id,
            "memory_key": m.memory_key,
            "memory_value": m.memory_value,
            "category": m.category,
            "source_conversation_id": m.source_conversation_id,
            "created_at": m.created_at.isoformat() if m.created_at else None,
            "updated_at": m.updated_at.isoformat() if m.updated_at else None,
        }
        for m in rows
    ]


def get_user_memory_map(db: Session, customer_id: str) -> dict[str, str]:
    """Return a key->value dict of persistent memories for customer_id."""
    rows = db.scalars(select(UserMemory).where(UserMemory.customer_id == customer_id)).all()
    return {r.memory_key: r.memory_value for r in rows}


def update_user_memory(
    db: Session,
    customer_id: str,
    memory_id: str,
    memory_value: str,
) -> dict[str, Any] | None:
    """Update a persistent memory only if it belongs to customer_id."""
    mem = db.scalar(
        select(UserMemory).where(
            UserMemory.memory_id == memory_id,
            UserMemory.customer_id == customer_id,
        )
    )
    if not mem:
        return None
    mem.memory_value = memory_value.strip()
    db.commit()
    db.refresh(mem)
    return {
        "memory_id": mem.memory_id,
        "memory_key": mem.memory_key,
        "memory_value": mem.memory_value,
        "category": mem.category,
        "source_conversation_id": mem.source_conversation_id,
        "updated_at": mem.updated_at.isoformat() if mem.updated_at else None,
    }


def delete_user_memory(db: Session, customer_id: str, memory_id: str) -> bool:
    """Delete an outdated or irrelevant memory only if it belongs to customer_id."""
    mem = db.scalar(
        select(UserMemory).where(
            UserMemory.memory_id == memory_id,
            UserMemory.customer_id == customer_id,
        )
    )
    if not mem:
        return False
    db.delete(mem)
    db.commit()
    return True


def get_cross_session_context(db: Session, customer_id: str) -> dict[str, Any]:
    """Retrieve persistent preferences and recent bookings across sessions for customer_id."""
    memories = get_user_memories(db, customer_id)
    recent_bookings = get_booking_history(db, customer_id=customer_id, limit=5)
    return {
        "memories": memories,
        "recent_bookings": recent_bookings,
    }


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
            # Hydrate cross-session memories stored from previous conversations
            mem_map = get_user_memory_map(db, valid_cid)
            if mem_map.get("preferred_area"):
                default_area = mem_map["preferred_area"]
            if mem_map.get("preferred_language"):
                prefs["preferred_language"] = mem_map["preferred_language"]
            if mem_map.get("female_provider") == "true":
                prefs["female_provider"] = True
            if mem_map.get("verified_only") == "true":
                prefs["verified_only"] = True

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
    explicit_language: str | None = None,
) -> Conversation:
    """Persist updated preferred_area, preferences_json, and active_intent."""
    prefs = extract_preferences_from_message(
        message,
        _parse_prefs(conv.preferences_json),
        explicit_language=explicit_language,
    )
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

    # Persist learned preferences into cross-session UserMemory
    if conv.customer_id:
        if conv.preferred_area:
            upsert_user_memory(
                db,
                conv.customer_id,
                "preferred_area",
                conv.preferred_area,
                category="preference",
                source_conversation_id=conv.conversation_id,
            )
        if prefs.get("preferred_language"):
            lang = str(prefs["preferred_language"])
            upsert_user_memory(
                db,
                conv.customer_id,
                "preferred_language",
                lang,
                category="preference",
                source_conversation_id=conv.conversation_id,
            )
            acct = db.scalar(select(UserAccount).where(UserAccount.customer_id == conv.customer_id))
            if acct and acct.preferred_language != lang:
                acct.preferred_language = lang
                db.commit()
        if prefs.get("female_provider"):
            upsert_user_memory(
                db,
                conv.customer_id,
                "female_provider",
                "true",
                category="preference",
                source_conversation_id=conv.conversation_id,
            )
        if prefs.get("verified_only"):
            upsert_user_memory(
                db,
                conv.customer_id,
                "verified_only",
                "true",
                category="preference",
                source_conversation_id=conv.conversation_id,
            )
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
