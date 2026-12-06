# Technical Decisions Log (DECISIONS.md) — Sahulat AI Concierge

This document records architectural and engineering decisions made for the Sahulat AI Concierge backend, grounded in the inspected `Sahulat_Data_Pack/` files and project constraints.

---

## ADR-001: Keep Clean Data Separate & Preserve Historical Records in SQLite
- **Context:** `Sahulat_Data_Pack/clean/` contains 11 verified files with 0 nulls and 0 orphan foreign keys, whereas `Sahulat_Data_Pack/messy/` contains intentionally corrupted data (duplicates, inconsistent spellings, negative prices, orphan IDs, text amounts).
- **Decision:** Only ingest `Sahulat_Data_Pack/clean/` into SQLite on startup/seed. Never modify source files in `Sahulat_Data_Pack/`. Mark imported rows from `bookings.csv` with `is_historical = True` and never overwrite them. New bookings created by users get `is_historical = False` and new unique IDs (`BNEW-...` or sequential after `B008073` — specifically `B100001+` or `B_LIVE_...` to avoid any collision with `B000001–B008073`).
- **Rationale:** Guarantees clean separation between historical benchmark data and live runtime state while preserving referential integrity across `customers`, `services`, `providers`, `bookings`, `payments`, and `reviews`.

## ADR-002: Combine `providers.csv` and `providers.json` / `services.csv` as Provider Read Model
- **Context:** Inspection showed `providers.json` (180 records) is an exact 1:1 enrichment of `providers.csv` joined with `services.csv` (`service_name`, `min_price_pkr`, `max_price_pkr`). Note that `providers.csv` stores `areas_served` as a semicolon-separated string (e.g., `"PECHS;Clifton;DHA;North Nazimabad"`).
- **Decision:** Store normalized `services` and `providers` tables in SQLite (preserving `areas_served` and indexing/normalizing area matching in queries), and cross-validate against `providers.json` during ingestion.
- **Rationale:** Enables fast SQL filtering by `category`, `service_id`, `provider_name`, `verified`, `rating_avg`, and `area` while exposing real `min_price_pkr` / `max_price_pkr` from `services.csv`/`providers.json`.

## ADR-003: Slot Availability Tracking Without Overwriting Source CSV
- **Context:** `provider_availability.csv` holds 3,166 slots for `2026-12-06` to `2026-12-12` (`09:00`, `11:00`, `13:00`, `15:00`, `17:00`, `19:00`). Historical `bookings.csv` has `scheduled_for` only up to `2026-12-05` (no slot column).
- **Decision:** Import `provider_availability.csv` into a `provider_availability` SQLite table with an `is_booked` boolean flag (initially `False`). When a new booking is confirmed, mark `(provider_id, date, slot)` as `is_booked = True` inside the same database transaction, and release it (`is_booked = False`) if that booking is cancelled.
- **Rationale:** Prevents double-booking and ensures slots are never fabricated, while keeping `provider_availability.csv` untouched.

## ADR-004: FastAPI + SQLAlchemy 2.0 + SQLite
- **Context:** Required stack is FastAPI, SQLite, SQLAlchemy, Pydantic.
- **Decision:** Use SQLAlchemy 2.0 ORM with SQLite (`check_same_thread=False` + explicit transaction boundaries for wallet & booking commits) and Pydantic v2 schemas for request/response validation.
- **Rationale:** Zero external database setup, survives restarts on disk (`backend/app/data/sahulat.db`), and supports atomic transactions (`with db.begin():`) for simulated wallet deductions and slot locking.

## ADR-005: LangGraph Multi-Agent Orchestration with Explicit State & Deterministic Fallback
- **Context:** Required architecture has 4 agents (Orchestrator, Home Services, Health Appointments, Policy & Support) using LangGraph and Groq API, while remaining testable without an API key.
- **Decision:** Build a typed LangGraph `StateGraph` (`ConciergeState`) with:
  - An `orchestrator` node that determines intent(s) (single or multi-intent queue) and extracts context (area, service, date, slot, customer_id).
  - Specialist nodes (`home_services_agent`, `health_agent`, `policy_agent`) that invoke backend tools and append structured outputs + trace events.
  - A `synthesizer` / final response builder that combines multi-intent outputs cleanly.
  - LLM client abstraction (`GroqClient`) that uses `ChatGroq` / `groq` SDK when `GROQ_API_KEY` is configured, and switches cleanly to a clearly labeled deterministic rule/template fallback (`llm_mode="fallback"`) when `GROQ_API_KEY` is absent or tests disable live calls.
- **Rationale:** Satisfies strict rule #3 ("Never generate fake AI responses as real LLM results") by tagging every response and trace with `llm_mode` (`groq` vs `fallback`), while keeping `pytest` fast, reproducible, and free of network flakiness.

## ADR-006: Lightweight Section-Based RAG Over `sahulat_policies_faq.md`
- **Context:** `sahulat_policies_faq.md` is a concise 26-line Markdown document with 6 clear `##` sections (`Refunds`, `Cancellations & rescheduling`, `Pricing`, `Payments`, `Safety`, `Support hours & escalation`).
- **Decision:** Parse `sahulat_policies_faq.md` by Markdown `##` headings into structured policy chunks (`section_title`, `content`, `keywords`), index them with TF-IDF / normalized keyword + lexical similarity (zero heavy model download required at runtime), retrieve top-k sections above a relevance threshold, and return `"Not covered in Sahulat policy FAQ"` when similarity falls below threshold.
- **Rationale:** For a 6-section policy document, section-level chunking + thresholded TF-IDF retrieval is transparent, instant, offline-safe, avoids splitting bullets mid-rule, and reliably rejects out-of-FAQ questions without hallucination.

## ADR-007: Server-Side Pending Confirmation Gate & Idempotent Simulated Wallet
- **Context:** Prompt requires strict safety: never create a booking or charge the wallet without explicit user confirmation, enforce spending limits server-side, prevent duplicates, and never treat LLM text as authorization.
- **Decision:** Implement a `PendingConfirmation` table storing `confirmation_id`, `conversation_id`, `customer_id`, `action_type` (`create_booking` | `charge_wallet`), `payload_json`, `idempotency_key`, `status` (`pending` | `confirmed` | `cancelled` | `expired`), and `expires_at`.
  - Specialist agents can only **propose** an action by creating a `PendingConfirmation` row and returning the `confirmation_id` + summary to the user.
  - Execution happens exclusively inside a deterministic server-side service invoked by `POST /api/confirmations/{confirmation_id}/confirm` (or an explicit unambiguous confirmation turn matched to the active `pending_confirmation_id` in server state, still validated by the exact same server-side confirmation service).
  - Wallet accounts start with a configurable default simulated balance (e.g., PKR 20,000) and a server-enforced session/per-request spending limit (e.g., PKR 15,000), updated inside an atomic DB transaction.
- **Rationale:** Guarantees no prompt injection or LLM hallucination can bypass balance, limit, slot, or confirmation checks.

## ADR-008: Structured Tracing & PII Redaction Policy
- **Context:** Must log and expose traces (`/api/traces/{conversation_id}`) including `trace_id`, `conversation_id`, `agent_name`, `handoffs`, `tool_calls`, `status`, `duration_ms`, and `errors`, while keeping PII and secrets out of logs.
- **Decision:** Persist `AgentTrace` rows per turn/node execution in SQLite and sanitize all log payloads via a central redaction utility (masking emails, phone numbers, and any `GROQ_API_KEY` pattern).
- **Rationale:** Makes multi-agent routing auditable via API and safe for hackathon demos.
