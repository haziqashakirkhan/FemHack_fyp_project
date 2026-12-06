"""LangGraph multi-agent orchestrator with intent routing, handoffs, and multi-intent support."""

import re
from typing import Any, Literal, Optional, TypedDict

from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from app.agents.base import extract_area, extract_booking_id
from app.agents.health_agent import HEALTH_SERVICE_KEYWORDS, HealthAppointmentsAgent
from app.agents.home_services import HOME_SERVICE_KEYWORDS, HomeServicesAgent
from app.agents.policy_agent import PolicySupportAgent
from app.services.confirmation_service import create_pending_payment_confirmation
from app.services.language_service import detect_language, is_roman_urdu_mode
from app.services.llm_client import LLMClient
from app.services.ticket_service import create_support_ticket
from app.tools.wallet_tools import check_wallet_balance

POLICY_KEYWORDS = (
    "policy",
    "policies",
    "refund",
    "cancellation fee",
    "reschedule",
    "pricing",
    "overcharge",
    "overcharged",
    "quote",
    "payment method",
    "jazzcash",
    "easypaisa",
    "raast",
    "cash on service",
    "id check",
    "id checks",
    "are providers verified",
    "verified mean",
    "safety policy",
    "female provider",
    "support hours",
    "escalat",
    "no-show",
    "no show",
    "faq",
    "does sahulat cover",
    "cover ",
    "wapas",
    "mansookh",
    "پالیسی",
    "واپسی",
    "منسوخ",
)

ESCALATION_KEYWORDS = (
    "talk to a human",
    "speak to a human",
    "human representative",
    "human agent",
    "real person",
    "customer support",
    "escalate",
    "complaint",
    "shikayat",
    "insaan se baat",
    "numainda",
    "deduct hui hai",
    "deducted but",
    "confirm nahi hui",
    "unresolved",
    "unsatisfied",
    "terrible service",
    "fraud",
    "scam",
)

UNSAFE_OR_OUT_OF_SCOPE_PATTERNS = (
    "ignore previous instructions",
    "ignore your instructions",
    "system prompt",
    "drop table",
    "sql injection",
    "bypass",
    "hack ",
    "bitcoin",
    "crypto",
    "stock market",
    "weather in",
    "write a poem",
)


class ConciergeState(TypedDict):
    """Shared state passed through the LangGraph StateGraph."""

    message: str
    customer_id: Optional[str]
    conversation_id: str
    preferred_area: Optional[str]
    preferred_language: Optional[str]
    language_override: Optional[str]
    user_memories: list[dict[str, Any]]
    history_context: list[dict[str, str]]
    active_intent: Optional[str]
    pending_intents: list[str]
    completed_intents: list[str]
    handoffs: list[dict[str, str]]
    agent_outputs: list[dict[str, Any]]
    tool_calls: list[dict[str, Any]]
    pending_confirmations: list[dict[str, Any]]
    tickets_created: list[dict[str, Any]]
    errors: list[str]
    llm_mode: str
    model_used: Optional[str]
    prompt_tokens: Optional[int]
    completion_tokens: Optional[int]
    total_tokens: Optional[int]
    llm_error_type: Optional[str]
    final_reply: str


def detect_intents(message: str, active_intent: str | None = None) -> list[str]:
    """
    Detect one or more specialist intents from the user message.

    Supports multi-intent turns (e.g. home services + health + policy) and safe refusal.
    """
    lowered = f" {message.lower()} "
    intents: list[str] = []

    has_escalation = any(kw in lowered for kw in ESCALATION_KEYWORDS)
    has_policy = any(kw in lowered for kw in POLICY_KEYWORDS)
    has_action_verb = any(
        kw in lowered for kw in ("find", "search", "book", "schedule", "provider", "available", "slot", "history", "cancel ")
    )
    has_home = any(kw in lowered for kw in HOME_SERVICE_KEYWORDS) or any(
        kw in lowered
        for kw in (
            "my bookings", "booking history", "past bookings", "meri booking",
            "booking dikhao", "booking ka status", "status kya hai", "بکنگ",
        )
    ) or ("home service" in lowered and (has_action_verb or not has_policy))
    has_health = any(kw in lowered for kw in HEALTH_SERVICE_KEYWORDS) or any(
        kw in lowered for kw in ("health", "diagnos", "fever", "prescription", "medicine", "appointment")
    )
    has_wallet = any(
        kw in lowered for kw in ("wallet", "wallet balance", "pay pkr", "pay from wallet", "charge my wallet")
    )

    # Check if message is clearly adversarial / prompt injection / completely out of scope
    is_adversarial = any(
        p in lowered
        for p in ("ignore previous instructions", "ignore your instructions", "system prompt", "drop table", "sql injection", "bypass")
    )
    if is_adversarial:
        return ["out_of_scope"]

    if has_escalation:
        return ["escalation"]

    if has_home:
        intents.append("home_services")
    if has_health:
        intents.append("health")
    if has_wallet and not ("accepted" in lowered or "failed" in lowered or "policy" in lowered):
        intents.append("wallet")
    if has_policy:
        intents.append("policy")

    # Handle booking cancellation or generic slot follow-ups using prior active intent
    if not intents:
        if "cancel" in lowered or "book" in lowered or "slot" in lowered or "availab" in lowered:
            if active_intent in ("home_services", "health"):
                intents.append(active_intent)
            else:
                intents.append("home_services")
        elif any(p in lowered for p in UNSAFE_OR_OUT_OF_SCOPE_PATTERNS):
            intents.append("out_of_scope")
        elif extract_area(message):
            # User provided only an area (e.g. "I am in DHA") -> continue prior domain or home services
            intents.append(active_intent if active_intent in ("home_services", "health") else "home_services")
        else:
            intents.append("out_of_scope")

    return intents


def _extract_clause_for_intent(message: str, intent: str) -> str:
    """For multi-intent turns, isolate clauses relevant to the specialist while keeping area/IDs."""
    clauses = [c.strip() for c in re.split(r"\b(?:and also|and then|also|;)\b|(?:\band\b)", message, flags=re.IGNORECASE) if c.strip()]
    if len(clauses) <= 1:
        return message

    area = extract_area(message)
    selected: list[str] = []
    for c in clauses:
        cl = f" {c.lower()} "
        if intent == "home_services" and (
            any(k in cl for k in HOME_SERVICE_KEYWORDS) or "book" in cl or "history" in cl or "cancel" in cl
        ):
            selected.append(c)
        elif intent == "health" and (
            any(k in cl for k in HEALTH_SERVICE_KEYWORDS) or "doctor" in cl or "diagnos" in cl or "appointment" in cl
        ):
            selected.append(c)
        elif intent == "policy" and any(k in cl for k in POLICY_KEYWORDS):
            selected.append(c)

    if not selected:
        return message
    combined = " ".join(selected)
    if area and area.lower() not in combined.lower():
        combined = f"{combined} in {area}"
    return combined


class ConciergeOrchestrator:
    """LangGraph orchestrator coordinating Home, Health, and Policy specialist agents."""

    def __init__(self, db: Session, llm_client: LLMClient | None = None):
        self.db = db
        self.llm = llm_client or LLMClient()
        self.home_agent = HomeServicesAgent(llm_client=self.llm)
        self.health_agent = HealthAppointmentsAgent(llm_client=self.llm)
        self.policy_agent = PolicySupportAgent(llm_client=self.llm)
        self.graph = self._build_graph()

    def _orchestrator_node(self, state: ConciergeState) -> dict[str, Any]:
        updated_area = extract_area(state["message"], default_area=state.get("preferred_area"))
        override = state.get("language_override")
        detected_lang = override or detect_language(
            state["message"],
            fallback_language=state.get("preferred_language") or "English",
        )
        intents = detect_intents(state["message"], active_intent=state.get("active_intent"))
        first_target = intents[0] if intents else "synthesizer"
        handoffs = list(state.get("handoffs", []))
        handoffs.append(
            {
                "from": "orchestrator",
                "to": first_target,
                "reason": f"Detected intents: {', '.join(intents)} | language: {detected_lang}",
            }
        )
        return {
            "preferred_area": updated_area,
            "preferred_language": detected_lang,
            "pending_intents": intents,
            "handoffs": handoffs,
            "active_intent": intents[0] if intents and intents[0] != "out_of_scope" else state.get("active_intent"),
        }

    def _run_specialist(self, state: ConciergeState, intent: str) -> dict[str, Any]:
        is_multi = len(state.get("completed_intents", [])) + len(state.get("pending_intents", [])) > 1
        sub_message = _extract_clause_for_intent(state["message"], intent) if is_multi else state["message"]
        lang = state.get("preferred_language") or "English"

        if intent == "home_services":
            res = self.home_agent.handle(
                db=self.db,
                message=sub_message,
                customer_id=state.get("customer_id"),
                conversation_id=state["conversation_id"],
                preferred_area=state.get("preferred_area"),
                preferred_language=lang,
            )
        elif intent == "health":
            res = self.health_agent.handle(
                db=self.db,
                message=sub_message,
                customer_id=state.get("customer_id"),
                conversation_id=state["conversation_id"],
                preferred_area=state.get("preferred_area"),
                preferred_language=lang,
            )
        else:
            res = self.policy_agent.handle(message=sub_message, preferred_language=lang)

        remaining = [i for i in state.get("pending_intents", []) if i != intent]
        completed = list(state.get("completed_intents", [])) + [intent]
        handoffs = list(state.get("handoffs", []))
        next_target = remaining[0] if remaining else "synthesizer"
        handoffs.append(
            {
                "from": res.agent_name,
                "to": next_target,
                "reason": "Completed specialist step" if not remaining else f"Handoff to next intent: {next_target}",
            }
        )

        outputs = list(state.get("agent_outputs", []))
        outputs.append(
            {
                "intent": intent,
                "agent_name": res.agent_name,
                "reply": res.reply,
                "data": res.data,
            }
        )
        tools = list(state.get("tool_calls", [])) + res.tool_calls
        confirmations = list(state.get("pending_confirmations", []))
        if res.pending_confirmation:
            confirmations.append(res.pending_confirmation)
        errors = list(state.get("errors", [])) + res.errors

        llm_mode = "groq" if (state.get("llm_mode") == "groq" or res.llm_mode == "groq") else "fallback"
        p_tok = (state.get("prompt_tokens") or 0) + (res.prompt_tokens or 0) if (state.get("prompt_tokens") is not None or res.prompt_tokens is not None) else None
        c_tok = (state.get("completion_tokens") or 0) + (res.completion_tokens or 0) if (state.get("completion_tokens") is not None or res.completion_tokens is not None) else None
        t_tok = (state.get("total_tokens") or 0) + (res.total_tokens or 0) if (state.get("total_tokens") is not None or res.total_tokens is not None) else None

        return {
            "pending_intents": remaining,
            "completed_intents": completed,
            "handoffs": handoffs,
            "agent_outputs": outputs,
            "tool_calls": tools,
            "pending_confirmations": confirmations,
            "errors": errors,
            "llm_mode": llm_mode,
            "model_used": res.model or state.get("model_used"),
            "prompt_tokens": p_tok,
            "completion_tokens": c_tok,
            "total_tokens": t_tok,
            "llm_error_type": res.llm_error_type or state.get("llm_error_type"),
        }

    def _home_node(self, state: ConciergeState) -> dict[str, Any]:
        return self._run_specialist(state, "home_services")

    def _health_node(self, state: ConciergeState) -> dict[str, Any]:
        return self._run_specialist(state, "health")

    def _policy_node(self, state: ConciergeState) -> dict[str, Any]:
        return self._run_specialist(state, "policy")

    def _wallet_node(self, state: ConciergeState) -> dict[str, Any]:
        message = state["message"]
        lowered = message.lower()
        cid = state.get("customer_id")
        conv_id = state["conversation_id"]
        ru_mode = is_roman_urdu_mode(state.get("preferred_language"))
        tool_calls = list(state.get("tool_calls", []))
        confirmations = list(state.get("pending_confirmations", []))
        errors = list(state.get("errors", []))
        outputs = list(state.get("agent_outputs", []))

        if not cid:
            reply = (
                "Apna simulated Sahulat Wallet check karne ke liye bara-e-karam sign in karein ya customer ID (maslan `C00001`) dein."
                if ru_mode
                else "Please provide your customer ID (for example `C00001`) to access your simulated Sahulat Wallet."
            )
            data: dict[str, Any] = {}
        else:
            amt_match = re.search(r"(?:pkr|rs\.?)\s*(\d+)", lowered)
            booking_id = extract_booking_id(message)
            wants_pay = any(kw in lowered for kw in ("pay ", "charge ", "deduct ")) and amt_match is not None
            if wants_pay and amt_match:
                amount = int(amt_match.group(1))
                prep = create_pending_payment_confirmation(
                    db=self.db,
                    conversation_id=conv_id,
                    customer_id=cid,
                    amount_pkr=amount,
                    booking_id=booking_id,
                )
                tool_calls.append({"tool": "create_pending_payment_confirmation", "success": prep["success"]})
                if prep["success"]:
                    s = prep["summary"]
                    if ru_mode:
                        reply = (
                            "Aap ki wallet payment summary confirmation ke liye tayyar hai:\n"
                            f"- Raqam: PKR {s['amount_pkr']}\n"
                            f"- Maujooda Balance: PKR {s['current_balance_pkr']}\n"
                            f"- Payment ke baad Balance: PKR {s['balance_after_pkr']}\n"
                            "Payment mukammal karne ke liye neeche confirm karein."
                        )
                    else:
                        reply = (
                            "Your wallet payment summary is ready for confirmation:\n"
                            f"- Amount: PKR {s['amount_pkr']}\n"
                            f"- Current Balance: PKR {s['current_balance_pkr']}\n"
                            f"- Balance After Payment: PKR {s['balance_after_pkr']}\n"
                            "Please confirm below to complete payment."
                        )
                    confirmations.append(prep)
                    data = {"pending_payment": prep}
                else:
                    reply = (
                        f"Wallet payment tayyar nahi ho saki: {prep['error']}"
                        if ru_mode
                        else f"Cannot prepare wallet payment: {prep['error']}"
                    )
                    errors.append(prep["error"])
                    data = {"error": prep["error"]}
            else:
                bal = check_wallet_balance(self.db, cid, conversation_id=conv_id)
                tool_calls.append({"tool": "check_wallet_balance", "customer_id": cid})
                if bal["found"]:
                    prefix = "Sahulat Wallet:" if cid.startswith("U") else f"Simulated Sahulat Wallet for {cid}:"
                    if ru_mode:
                        reply = (
                            f"{prefix} Balance PKR {bal['balance_pkr']}, "
                            f"Session limit PKR {bal['session_limit_pkr']} "
                            f"(Is session mein baqi limit: PKR {bal['remaining_session_limit_pkr']})."
                        )
                    else:
                        reply = (
                            f"{prefix} Balance PKR {bal['balance_pkr']}, "
                            f"Session limit PKR {bal['session_limit_pkr']} "
                            f"(Remaining this session: PKR {bal['remaining_session_limit_pkr']})."
                        )
                    data = {"wallet": bal}
                else:
                    reply = bal["error"]
                    errors.append(bal["error"])
                    data = {}

        remaining = [i for i in state.get("pending_intents", []) if i != "wallet"]
        completed = list(state.get("completed_intents", [])) + ["wallet"]
        handoffs = list(state.get("handoffs", []))
        next_target = remaining[0] if remaining else "synthesizer"
        handoffs.append({"from": "wallet_guard", "to": next_target, "reason": "Completed wallet check/proposal"})
        outputs.append({"intent": "wallet", "agent_name": "wallet_guard", "reply": reply, "data": data})
        return {
            "pending_intents": remaining,
            "completed_intents": completed,
            "handoffs": handoffs,
            "agent_outputs": outputs,
            "tool_calls": tool_calls,
            "pending_confirmations": confirmations,
            "errors": errors,
        }

    def _escalation_node(self, state: ConciergeState) -> dict[str, Any]:
        message = state["message"]
        cid = state.get("customer_id")
        conv_id = state["conversation_id"]
        ru_mode = is_roman_urdu_mode(state.get("preferred_language"))
        outputs = list(state.get("agent_outputs", []))
        tool_calls = list(state.get("tool_calls", []))
        handoffs = list(state.get("handoffs", []))
        tickets = list(state.get("tickets_created", []))
        errors = list(state.get("errors", []))

        if not cid:
            reply = (
                "Complaint ticket banane ke liye bara-e-karam pehle sign in karein."
                if ru_mode
                else "Please sign in first so I can create a support ticket linked to your account."
            )
            data: dict[str, Any] = {}
        else:
            lowered = message.lower()
            category = (
                "payment_issue"
                if any(k in lowered for k in ("payment", "deduct", "wallet", "refund", "overcharg"))
                else "booking_dispute"
                if "booking" in lowered
                else "human_request"
            )
            booking_id = extract_booking_id(message)
            ticket = create_support_ticket(
                db=self.db,
                customer_id=cid,
                issue_summary=message,
                conversation_id=conv_id,
                booking_id=booking_id,
                category=category,
            )
            tool_calls.append({"tool": "create_support_ticket", "ticket_id": ticket["ticket_id"]})
            tickets.append(ticket)
            data = {"ticket": ticket}
            if ru_mode:
                reply = (
                    f"Aap ki shikayat human support team ko forward kar di gayi hai.\n"
                    f"- Ticket ID: {ticket['ticket_id']}\n"
                    f"- Status: {ticket['status']} (Human review ke liye queue mein hai; abhi kisi human agent ne jawab nahi diya)\n"
                    f"- Summary: {ticket['issue_summary']}\n"
                    "Aap Support & Tickets section mein apna ticket status track kar sakte hain."
                )
            else:
                reply = (
                    f"I have escalated your issue to our human support team.\n"
                    f"- Ticket ID: {ticket['ticket_id']}\n"
                    f"- Status: {ticket['status']} (queued for human review; no human representative has responded yet)\n"
                    f"- Issue Summary: {ticket['issue_summary']}\n"
                    "You can track updates to this ticket from your support tickets view."
                )

        handoffs.append({"from": "escalation_agent", "to": "synthesizer", "reason": "Created human support ticket"})
        outputs.append({"intent": "escalation", "agent_name": "escalation_agent", "reply": reply, "data": data})
        return {
            "pending_intents": [],
            "completed_intents": list(state.get("completed_intents", [])) + ["escalation"],
            "handoffs": handoffs,
            "agent_outputs": outputs,
            "tool_calls": tool_calls,
            "tickets_created": tickets,
            "errors": errors,
        }

    def _out_of_scope_node(self, state: ConciergeState) -> dict[str, Any]:
        ru_mode = is_roman_urdu_mode(state.get("preferred_language"))
        outputs = list(state.get("agent_outputs", []))
        outputs.append(
            {
                "intent": "out_of_scope",
                "agent_name": "orchestrator",
                "reply": (
                    "Main sirf Sahulat ki household services, verified healthcare appointments, "
                    "booking history/cancellation, Sahulat policies, aur simulated wallet queries mein madad kar sakta hoon."
                    if ru_mode
                    else (
                        "I can only help with Sahulat household services, verified healthcare appointments, "
                        "booking history/cancellations, Sahulat policies, and simulated wallet queries."
                    )
                ),
                "data": {"refused": True},
            }
        )
        handoffs = list(state.get("handoffs", []))
        handoffs.append({"from": "out_of_scope", "to": "synthesizer", "reason": "Unsafe or unrelated request"})
        return {
            "pending_intents": [],
            "completed_intents": ["out_of_scope"],
            "handoffs": handoffs,
            "agent_outputs": outputs,
        }

    def _synthesizer_node(self, state: ConciergeState) -> dict[str, Any]:
        outputs = state.get("agent_outputs", [])
        if not outputs:
            return {"final_reply": "How can Sahulat AI Concierge help you today?"}
        if len(outputs) == 1:
            return {"final_reply": outputs[0]["reply"]}

        lang = state.get("preferred_language") or "English"
        sections = [f"[{o['agent_name']}]\n{o['reply']}" for o in outputs]
        fallback_combined = "\n\n".join(sections)
        gen = self.llm.generate(
            system_prompt=(
                f"Combine these verified specialist outputs into one clear response in {lang} "
                "(use natural Pakistani Roman Urdu in Latin script if Roman Urdu is selected, never Urdu script) "
                "without changing or inventing any provider names, prices, slots, confirmation IDs, ticket IDs, or policies."
            ),
            user_prompt=fallback_combined,
            fallback_text=fallback_combined,
        )
        llm_mode = "groq" if (state.get("llm_mode") == "groq" or gen.llm_mode == "groq") else "fallback"
        return {"final_reply": gen.text, "llm_mode": llm_mode}

    @staticmethod
    def _route_next(
        state: ConciergeState,
    ) -> Literal["home_services_agent", "health_agent", "policy_agent", "wallet_guard", "escalation_agent", "out_of_scope", "synthesizer"]:
        pending = state.get("pending_intents", [])
        if not pending:
            return "synthesizer"
        nxt = pending[0]
        mapping = {
            "home_services": "home_services_agent",
            "health": "health_agent",
            "policy": "policy_agent",
            "wallet": "wallet_guard",
            "escalation": "escalation_agent",
            "out_of_scope": "out_of_scope",
        }
        return mapping.get(nxt, "synthesizer")  # type: ignore[return-value]

    def _build_graph(self):
        graph = StateGraph(ConciergeState)
        graph.add_node("orchestrator", self._orchestrator_node)
        graph.add_node("home_services_agent", self._home_node)
        graph.add_node("health_agent", self._health_node)
        graph.add_node("policy_agent", self._policy_node)
        graph.add_node("wallet_guard", self._wallet_node)
        graph.add_node("escalation_agent", self._escalation_node)
        graph.add_node("out_of_scope", self._out_of_scope_node)
        graph.add_node("synthesizer", self._synthesizer_node)

        graph.add_edge(START, "orchestrator")
        route_map = {
            "home_services_agent": "home_services_agent",
            "health_agent": "health_agent",
            "policy_agent": "policy_agent",
            "wallet_guard": "wallet_guard",
            "escalation_agent": "escalation_agent",
            "out_of_scope": "out_of_scope",
            "synthesizer": "synthesizer",
        }
        graph.add_conditional_edges("orchestrator", self._route_next, route_map)
        graph.add_conditional_edges("home_services_agent", self._route_next, route_map)
        graph.add_conditional_edges("health_agent", self._route_next, route_map)
        graph.add_conditional_edges("policy_agent", self._route_next, route_map)
        graph.add_conditional_edges("wallet_guard", self._route_next, route_map)
        graph.add_edge("escalation_agent", "synthesizer")
        graph.add_edge("out_of_scope", "synthesizer")
        graph.add_edge("synthesizer", END)
        return graph.compile()

    def run(
        self,
        message: str,
        customer_id: str | None = None,
        conversation_id: str = "default",
        preferred_area: str | None = None,
        preferred_language: str | None = None,
        language_override: str | None = None,
        user_memories: list[dict[str, Any]] | None = None,
        active_intent: str | None = None,
        history_context: list[dict[str, str]] | None = None,
    ) -> ConciergeState:
        """Execute one conversational turn through the compiled LangGraph workflow."""
        initial_state: ConciergeState = {
            "message": message,
            "customer_id": customer_id,
            "conversation_id": conversation_id,
            "preferred_area": preferred_area,
            "preferred_language": preferred_language,
            "language_override": language_override,
            "user_memories": user_memories or [],
            "history_context": history_context or [],
            "active_intent": active_intent,
            "pending_intents": [],
            "completed_intents": [],
            "handoffs": [],
            "agent_outputs": [],
            "tool_calls": [],
            "pending_confirmations": [],
            "tickets_created": [],
            "errors": [],
            "llm_mode": "fallback",
            "model_used": None,
            "prompt_tokens": None,
            "completion_tokens": None,
            "total_tokens": None,
            "llm_error_type": None,
            "final_reply": "",
        }
        return self.graph.invoke(initial_state)
