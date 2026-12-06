"""End-to-end conversational turn service combining memory, LangGraph orchestrator, and tracing."""

import json
import time
from typing import Any
from uuid import uuid4

from sqlalchemy.orm import Session

from app.agents.orchestrator import ConciergeOrchestrator
from app.services.llm_client import LLMClient
from app.services.memory_service import (
    append_message,
    get_or_create_conversation,
    get_recent_messages,
    update_conversation_context,
)
from app.services.trace_service import record_agent_trace


def process_chat_turn(
    db: Session,
    message: str,
    conversation_id: str | None = None,
    customer_id: str | None = None,
    llm_client: LLMClient | None = None,
) -> dict[str, Any]:
    """Run one chat turn with persistent memory, orchestrator execution, and structured trace."""
    conv_id = conversation_id.strip() if conversation_id and conversation_id.strip() else f"conv-{uuid4().hex[:10]}"
    conv = get_or_create_conversation(db, conv_id, customer_id=customer_id)
    history = get_recent_messages(db, conv_id, limit=10)

    append_message(db, conv_id, role="user", content=message)

    start = time.perf_counter()
    orch = ConciergeOrchestrator(db=db, llm_client=llm_client)
    state = orch.run(
        message=message,
        customer_id=conv.customer_id or customer_id,
        conversation_id=conv_id,
        preferred_area=conv.preferred_area,
        active_intent=conv.active_intent,
        history_context=history,
    )
    duration_ms = (time.perf_counter() - start) * 1000.0

    completed = state.get("completed_intents", [])
    primary_agent = (
        state["agent_outputs"][-1]["agent_name"]
        if state.get("agent_outputs")
        else "orchestrator"
    )
    if len(completed) > 1:
        primary_agent = "orchestrator(multi-agent)"

    updated_conv = update_conversation_context(
        db,
        conv=conv,
        message=message,
        new_area=state.get("preferred_area"),
        active_intent=state.get("active_intent"),
    )

    reply = state.get("final_reply", "")
    llm_mode = state.get("llm_mode", "fallback")
    append_message(
        db,
        conv_id,
        role="assistant",
        content=reply,
        agent_name=primary_agent,
        llm_mode=llm_mode,
    )

    errors = state.get("errors", [])
    status = "completed_with_warnings" if errors else "success"
    trace = record_agent_trace(
        db=db,
        conversation_id=conv_id,
        agent_name=primary_agent,
        handoffs=state.get("handoffs", []),
        tool_calls=state.get("tool_calls", []),
        status=status,
        duration_ms=duration_ms,
        errors=errors,
        llm_mode=llm_mode,
    )

    return {
        "conversation_id": conv_id,
        "trace_id": trace.trace_id,
        "customer_id": updated_conv.customer_id,
        "reply": reply,
        "llm_mode": llm_mode,
        "preferred_area": updated_conv.preferred_area,
        "preferences": json.loads(updated_conv.preferences_json),
        "completed_intents": completed,
        "handoffs": state.get("handoffs", []),
        "tool_calls": state.get("tool_calls", []),
        "pending_confirmations": state.get("pending_confirmations", []),
        "errors": errors,
    }
