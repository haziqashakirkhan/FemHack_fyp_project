"""Persistent agent execution tracing with automatic PII/secret redaction."""

import json
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging_config import configure_logging, redact_dict
from app.database.models import AgentTrace

logger = configure_logging()


def record_agent_trace(
    db: Session,
    conversation_id: str,
    agent_name: str,
    handoffs: list[dict[str, Any]],
    tool_calls: list[dict[str, Any]],
    status: str,
    duration_ms: float,
    errors: list[str],
    llm_mode: str = "fallback",
) -> AgentTrace:
    """Persist a sanitized AgentTrace record in SQLite."""
    trace_id = f"TRACE-{uuid4().hex[:10].upper()}"
    safe_handoffs = redact_dict(handoffs)
    safe_tools = redact_dict(tool_calls)
    safe_errors = redact_dict(errors)

    trace = AgentTrace(
        trace_id=trace_id,
        conversation_id=conversation_id,
        agent_name=agent_name,
        handoffs_json=json.dumps(safe_handoffs),
        tool_calls_json=json.dumps(safe_tools),
        status=status,
        duration_ms=round(duration_ms, 2),
        errors_json=json.dumps(safe_errors),
        llm_mode=llm_mode,
    )
    db.add(trace)
    db.commit()
    db.refresh(trace)

    logger.info(
        "trace_id=%s conversation_id=%s agent=%s status=%s duration_ms=%.2f llm_mode=%s",
        trace_id,
        conversation_id,
        agent_name,
        status,
        duration_ms,
        llm_mode,
    )
    return trace


def get_traces_for_conversation(db: Session, conversation_id: str) -> list[dict[str, Any]]:
    """Return ordered execution traces for a conversation."""
    rows = db.scalars(
        select(AgentTrace)
        .where(AgentTrace.conversation_id == conversation_id)
        .order_by(AgentTrace.created_at.asc(), AgentTrace.trace_id.asc())
    ).all()
    return [
        {
            "trace_id": t.trace_id,
            "conversation_id": t.conversation_id,
            "agent_name": t.agent_name,
            "handoffs": json.loads(t.handoffs_json),
            "tool_calls": json.loads(t.tool_calls_json),
            "status": t.status,
            "duration_ms": t.duration_ms,
            "errors": json.loads(t.errors_json),
            "llm_mode": t.llm_mode,
            "created_at": t.created_at.isoformat() if t.created_at else None,
        }
        for t in rows
    ]
