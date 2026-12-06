"""Lightweight monitoring and per-scenario latency, token, and cost reporting."""

from collections import defaultdict
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import ObservabilityEvent

# Reference USD pricing per 1M tokens (input, output) for known Groq-hosted models.
# Used strictly for clearly labeled estimates when provider usage metadata is present.
MODEL_PRICING_PER_1M_USD: dict[str, tuple[float, float]] = {
    "llama-3.1-8b-instant": (0.05, 0.08),
    "llama-3.3-70b-versatile": (0.59, 0.79),
    "openai/gpt-oss-20b": (0.075, 0.30),
    "openai/gpt-oss-120b": (0.15, 0.60),
}


def estimate_model_cost_usd(
    model: str | None,
    prompt_tokens: int | None,
    completion_tokens: int | None,
    fallback_used: bool = False,
) -> tuple[float | None, str]:
    """
    Estimate USD cost only when both token usage and model pricing are known.

    Never returns 0.0 merely because usage data or pricing is unavailable.
    """
    if fallback_used or not model:
        return None, "not_applicable_fallback"
    if prompt_tokens is None or completion_tokens is None:
        return None, "unavailable_no_usage"
    pricing = MODEL_PRICING_PER_1M_USD.get(model)
    if not pricing:
        return None, "unavailable_no_pricing"
    in_rate, out_rate = pricing
    cost = (prompt_tokens * in_rate + completion_tokens * out_rate) / 1_000_000.0
    return round(cost, 8), "estimated"


def record_observability_event(
    db: Session,
    scenario_name: str,
    event_type: str,
    agent_or_model: str,
    duration_ms: float,
    success: bool = True,
    fallback_used: bool = False,
    prompt_tokens: int | None = None,
    completion_tokens: int | None = None,
    total_tokens: int | None = None,
    model_name: str | None = None,
    error_type: str | None = None,
) -> ObservabilityEvent:
    """Persist one non-PII observability event for monitoring and scenario reporting."""
    cost_usd, cost_status = estimate_model_cost_usd(
        model=model_name,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        fallback_used=fallback_used,
    )
    event = ObservabilityEvent(
        event_id=f"OBS-{uuid4().hex[:10].upper()}",
        scenario_name=scenario_name[:80],
        event_type=event_type[:30],
        agent_or_model=agent_or_model[:100],
        duration_ms=round(float(duration_ms), 2),
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        estimated_cost_usd=cost_usd,
        cost_status=cost_status,
        success=success,
        fallback_used=fallback_used,
        error_type=error_type[:80] if error_type else None,
    )
    db.add(event)
    db.commit()
    db.refresh(event)
    return event


def get_observability_report(db: Session) -> dict[str, Any]:
    """Build per-scenario latency, failure rate, token usage, and estimated cost report."""
    rows = db.scalars(
        select(ObservabilityEvent).where(ObservabilityEvent.event_type == "agent_turn")
    ).all()

    grouped: dict[str, list[ObservabilityEvent]] = defaultdict(list)
    for r in rows:
        grouped[r.scenario_name].append(r)

    scenarios: list[dict[str, Any]] = []
    for scenario_name, items in sorted(grouped.items()):
        total = len(items)
        failures = sum(1 for i in items if not i.success)
        fallbacks = sum(1 for i in items if i.fallback_used)
        avg_lat = round(sum(i.duration_ms for i in items) / total, 2)

        token_items = [i for i in items if i.total_tokens is not None]
        cost_items = [i for i in items if i.estimated_cost_usd is not None]

        total_tokens = sum(int(i.total_tokens) for i in token_items) if token_items else None
        prompt_tokens = (
            sum(int(i.prompt_tokens) for i in token_items if i.prompt_tokens is not None)
            if token_items
            else None
        )
        completion_tokens = (
            sum(int(i.completion_tokens) for i in token_items if i.completion_tokens is not None)
            if token_items
            else None
        )
        estimated_cost = (
            round(sum(float(i.estimated_cost_usd) for i in cost_items), 8)
            if cost_items
            else None
        )

        if cost_items:
            cost_note = "Estimated from provider token usage and reference Groq pricing."
        elif fallbacks == total:
            cost_note = "Deterministic fallback mode used; no LLM API cost incurred."
        else:
            cost_note = "Unavailable (provider token usage or model pricing not reported)."

        scenarios.append(
            {
                "scenario_name": scenario_name,
                "total_requests": total,
                "success_count": total - failures,
                "failure_count": failures,
                "failure_rate": round(failures / total, 4),
                "avg_latency_ms": avg_lat,
                "fallback_count": fallbacks,
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": total_tokens,
                "estimated_cost_usd": estimated_cost,
                "cost_note": cost_note,
            }
        )

    return {
        "total_scenarios": len(scenarios),
        "total_agent_requests": len(rows),
        "scenarios": scenarios,
    }


def get_monitoring_summary(db: Session) -> dict[str, Any]:
    """Return structured API, agent, database, and LLM error counts without PII."""
    rows = db.scalars(select(ObservabilityEvent).order_by(ObservabilityEvent.created_at.desc())).all()
    total = len(rows)
    api_failures = sum(1 for r in rows if r.event_type == "api_request" and not r.success)
    agent_failures = sum(1 for r in rows if r.event_type == "agent_turn" and not r.success)
    db_errors = sum(1 for r in rows if r.event_type == "db_error")
    llm_errors = sum(1 for r in rows if r.event_type == "llm_error")
    avg_duration = round(sum(r.duration_ms for r in rows) / total, 2) if total else 0.0

    recent_errors = [
        {
            "event_id": r.event_id,
            "scenario_name": r.scenario_name,
            "event_type": r.event_type,
            "error_type": r.error_type,
            "duration_ms": r.duration_ms,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
        if (not r.success or r.event_type in ("db_error", "llm_error"))
    ][:15]

    return {
        "total_events": total,
        "api_failures": api_failures,
        "agent_failures": agent_failures,
        "db_errors": db_errors,
        "llm_errors": llm_errors,
        "avg_duration_ms": avg_duration,
        "recent_errors": recent_errors,
    }
