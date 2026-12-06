"""End-to-end conversational turn service combining memory, LangGraph orchestrator, and tracing."""

import json
import time
from typing import Any
from uuid import uuid4

from sqlalchemy.orm import Session

from app.agents.orchestrator import ConciergeOrchestrator
from app.services.llm_client import LLMClient
from app.services.memory_service import (
    _parse_prefs,
    append_message,
    get_or_create_conversation,
    get_recent_messages,
    get_user_memories,
    update_conversation_context,
)
from app.services.observability_service import record_observability_event
from app.services.trace_service import record_agent_trace


def process_chat_turn(
    db: Session,
    message: str,
    conversation_id: str | None = None,
    customer_id: str | None = None,
    preferred_language: str | None = None,
    llm_client: LLMClient | None = None,
) -> dict[str, Any]:
    """Run one chat turn with persistent memory, orchestrator execution, and structured trace."""
    conv_id = conversation_id.strip() if conversation_id and conversation_id.strip() else f"conv-{uuid4().hex[:10]}"
    conv = get_or_create_conversation(db, conv_id, customer_id=customer_id)
    history = get_recent_messages(db, conv_id, limit=10)
    effective_cid = conv.customer_id or customer_id
    conv_prefs = _parse_prefs(conv.preferences_json)
    user_memories = get_user_memories(db, effective_cid) if effective_cid else []

    append_message(db, conv_id, role="user", content=message)

    start = time.perf_counter()
    orch = ConciergeOrchestrator(db=db, llm_client=llm_client)
    starting_language = preferred_language or conv_prefs.get("preferred_language", "English")
    state = orch.run(
        message=message,
        customer_id=effective_cid,
        conversation_id=conv_id,
        preferred_area=conv.preferred_area,
        preferred_language=starting_language,
        language_override=preferred_language,
        user_memories=user_memories,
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
        explicit_language=preferred_language,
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

    scenario_label = f"chat:{'+'.join(completed) if completed else 'general'}"
    model_used = state.get("model_used")
    agent_or_model = f"{primary_agent} / {model_used or llm_mode}"
    record_observability_event(
        db=db,
        scenario_name=scenario_label,
        event_type="agent_turn",
        agent_or_model=agent_or_model,
        duration_ms=duration_ms,
        success=not errors,
        fallback_used=(llm_mode == "fallback"),
        prompt_tokens=state.get("prompt_tokens"),
        completion_tokens=state.get("completion_tokens"),
        total_tokens=state.get("total_tokens"),
        model_name=model_used,
        error_type=state.get("llm_error_type") or ("AgentWarning" if errors else None),
    )
    if state.get("llm_error_type"):
        record_observability_event(
            db=db,
            scenario_name=scenario_label,
            event_type="llm_error",
            agent_or_model=agent_or_model,
            duration_ms=duration_ms,
            success=False,
            fallback_used=True,
            error_type=state["llm_error_type"],
        )

    prefs_out = json.loads(updated_conv.preferences_json)
    return {
        "conversation_id": conv_id,
        "trace_id": trace.trace_id,
        "customer_id": updated_conv.customer_id,
        "reply": reply,
        "llm_mode": llm_mode,
        "preferred_area": updated_conv.preferred_area,
        "preferred_language": prefs_out.get("preferred_language", "English"),
        "preferences": prefs_out,
        "completed_intents": completed,
        "handoffs": state.get("handoffs", []),
        "tool_calls": state.get("tool_calls", []),
        "pending_confirmations": state.get("pending_confirmations", []),
        "tickets_created": state.get("tickets_created", []),
        "duration_ms": round(duration_ms, 2),
        "errors": errors,
    }
