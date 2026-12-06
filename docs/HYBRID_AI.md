# Justified Hybrid AI Architecture — Sahulat AI Concierge

Sahulat AI Concierge deliberately combines **three distinct AI/engineering paradigms** rather than relying on an LLM alone. Each component is assigned to the tasks where it provides the highest reliability, auditability, and safety.

---

## 1. Component Responsibility Matrix

| Task | Component / File | Why This Method Is Appropriate |
|---|---|---|
| Natural-language phrasing, multi-intent synthesis, bilingual tone (English & Roman Urdu) | **LLM (`ChatGroq` via `backend/app/services/llm_client.py`)** | Handles varied user phrasing and produces natural conversational responses in English or Roman Urdu. |
| Intent routing, area/date/slot/ID extraction, multi-intent orchestration | **LangGraph `StateGraph` + Deterministic Parsers (`backend/app/agents/orchestrator.py`, `base.py`)** | Guarantees predictable state transitions, explicit agent handoffs, and safe refusal of prompt injection or medical diagnosis requests. |
| Provider search, real slot availability, booking creation, duplicate-slot locking, cancellation | **Deterministic Python & SQLAlchemy (`backend/app/tools/provider_tools.py`, `booking_tools.py`)** | Zero-hallucination database queries and transactional integrity (`ix_unique_active_live_slot` prevents double-booking). |
| Human-in-the-loop confirmation, wallet balance, session spending limits, idempotent debits | **Deterministic Guardrails (`backend/app/services/confirmation_service.py`, `tools/wallet_tools.py`)** | Financial and booking mutations must never be decided probabilistically by an LLM; server-side confirmation tokens enforce explicit user approval and PKR limits. |
| Policy & FAQ grounded retrieval | **TF-IDF + Lexical Overlap RAG (`backend/app/services/policy_rag.py`)** | Over a compact, structured Markdown FAQ (`sahulat_policies_faq.md`), `TfidfVectorizer(ngram_range=(1, 2))` + Urdu/Roman Urdu synonym expansion + threshold gating (`min_score = 0.20`) is fast, deterministic, zero-cost, and avoids embedding-service latency or drift. *(Note: This is TF-IDF + lexical retrieval, not neural embeddings or a vector database.)* |
| Escalation ticket creation & status tracking | **Deterministic Ticket Service (`backend/app/services/ticket_service.py`)** | Guarantees unique `TCK-...` IDs, persistent `Open` / `In Review` / `Resolved` status in SQL, and prevents the AI from falsely claiming a human has already responded. |

---

## 2. How Hallucinations & Unauthorized Actions Are Prevented

1. **LLM Cannot Override Business Rules:** The LLM only formats or synthesizes already-verified tool outputs (`providers`, `available_slots`, `booking_history`, `retrieved_sections`). It has no direct database write access and cannot bypass `PendingConfirmation` or `session_limit_pkr`.
2. **Threshold-Gated Policy Retrieval:** If `PolicyRAGService.retrieve()` returns `[]` (no section meets `min_score = 0.20`), `PolicySupportAgent` refuses to guess and directs the user to human support.
3. **Medical Diagnosis Guardrail:** `HealthAppointmentsAgent` intercepts diagnostic/prescription requests before any LLM call and refuses medical advice while offering verified doctor appointment scheduling.
4. **Honest Human Handoff:** `escalation_agent` creates a real `SupportTicket` with `status="Open"` and explicitly states that the ticket is queued for human review.

---

## 3. Graceful Degradation When the LLM Is Unavailable

- If `GROQ_API_KEY` is missing, invalid, rate-limited, or times out, `LLMClient.generate()` catches the failure, logs the exception class without exposing secrets, records an `llm_error` observability event, and returns the deterministic `fallback_text` tagged with `llm_mode="fallback"`.
- Every core workflow—provider search, slot checking, booking confirmation, cancellation, policy lookup, Roman Urdu/English replies, wallet payments, persistent memory, and complaint escalation—continues to operate 100% deterministically in fallback mode.
