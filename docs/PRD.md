# Product Requirements Document (PRD) — Sahulat AI Concierge Backend

**Event:** FemHack 2026 × Saylani IT  
**Scope:** Backend-only multi-agent AI concierge powered by FastAPI, LangGraph, Groq API, and SQLite/SQLAlchemy, grounded in the official synthetic `Sahulat_Data_Pack/clean/` dataset.

---

## 1. Product Vision & Goals

Sahulat is a Pakistani household services platform (Karachi focus in the supplied dataset). Instead of forcing users to browse separate menus for home maintenance, healthcare appointments, policy rules, and wallet payments, Sahulat AI Concierge provides **one unified conversational backend** that:

1. **Discovers and books home services** (e.g., AC Repair, Electrician, Plumber, Deep Cleaning, Carpenter, Pest Control) using real provider and slot records.
2. **Discovers and books healthcare appointments** (GP Consultation, Lab Test at Home, Physiotherapy Session, Dental Check-up) while strictly avoiding medical diagnoses.
3. **Answers policy and support questions via RAG**, grounded strictly in `sahulat_policies_faq.md`.
4. **Handles simulated wallet payments** with server-side balance checks, session spending limits, and explicit user confirmation.
5. **Remembers conversation context** (e.g., user's area, preferred language/gender preference, active booking flow) across turns and restarts in SQLite.
6. **Retrieves booking history** across both historical dataset records (`bookings.csv`) and newly created runtime bookings.

---

## 2. Target Users & Synthetic Personas

- **Demo Customers:** Loaded from `Sahulat_Data_Pack/clean/customers.csv` (1,200 synthetic Karachi profiles across 12 areas: Clifton, DHA, FB Area, Gulistan-e-Johar, Gulshan-e-Iqbal, Korangi, Lyari, Malir, Nazimabad, North Nazimabad, PECHS, Saddar; preferred languages: English, Urdu, Roman Urdu).
- **API Consumers:** Frontend/mobile clients, automated evaluation harnesses, or judges interacting via REST endpoints (`/api/chat`, `/api/bookings`, `/api/providers`, `/api/wallet`, `/api/traces/{conversation_id}`, etc.).

---

## 3. Dataset Inventory & Relationships (`Sahulat_Data_Pack/clean/`)

> **Rule:** `Sahulat_Data_Pack/messy/` (`bookings_messy.csv`, `customers_messy.csv`, `payments_messy.csv`) contains intentionally corrupted records and MUST remain strictly separated from the production backend. Original source files are read-only.

### 3.1 Observed File Schemas & Row Counts

| File | Rows | Exact Columns | Notes |
|---|---:|---|---|
| `services.csv` | 17 | `service_id`, `category`, `service_name`, `min_price_pkr`, `max_price_pkr` | 4 categories: `Home Services` (6), `Health` (4), `Bills & Top-ups` (4), `Education` (3). Zero nulls, zero duplicates. |
| `providers.csv` | 180 | `provider_id`, `provider_name`, `service_id`, `category`, `areas_served`, `rating_avg`, `years_experience`, `verified`, `joined_date` | `areas_served` is semicolon-delimited (e.g., `PECHS;Clifton;DHA;North Nazimabad`). Zero nulls, zero duplicates. |
| `providers.json` | 180 | Same 9 fields as `providers.csv` + `service_name`, `min_price_pkr`, `max_price_pkr` | Verified 1:1 parity with `providers.csv` joined to `services.csv` on `service_id`. |
| `provider_availability.csv` | 3,166 | `provider_id`, `date`, `slot` | Dates: `2026-12-06` through `2026-12-12` (7 days). Slots: `09:00`, `11:00`, `13:00`, `15:00`, `17:00`, `19:00`. 11–25 slots per provider. Zero duplicates. |
| `customers.csv` | 1,200 | `customer_id`, `full_name`, `gender`, `email`, `phone`, `area`, `city`, `signup_date`, `preferred_language` | All `city = 'Karachi'`. Zero nulls, zero duplicates. |
| `bookings.csv` | 8,073 | `booking_id`, `customer_id`, `provider_id`, `service_id`, `area`, `booked_at`, `scheduled_for`, `status`, `quoted_price_pkr`, `channel` | `scheduled_for` spans `2025-01-01` to `2026-12-05`. Statuses: `Completed` (4,082), `Pending` (1,015), `In Progress` (1,006), `Cancelled` (991), `No-show` (979). Channels: `App`, `Web`, `AI Assistant`. |
| `payments.csv` | 5,088 | `payment_id`, `booking_id`, `method`, `amount_pkr`, `paid_at`, `is_flagged_fraud` | Methods: `Easypaisa`, `Card`, `JazzCash`, `Cash on Service`, `Raast`, `Sahulat Wallet`. 59 rows (~1.16%) have `is_flagged_fraud = 1`. |
| `reviews.csv` | 2,274 | `review_id`, `booking_id`, `rating`, `comment`, `reviewed_at` | Ratings 1–5; comments in English and Roman Urdu. |
| `sahulat_policies_faq.md` | 26 lines | Markdown sections: `Refunds`, `Cancellations & rescheduling`, `Pricing`, `Payments`, `Safety`, `Support hours & escalation` | Source of truth for Policy & Support RAG. |
| `bookings_lookup.xlsx` | 60 rows | `booking_id`, `customer_id`, `provider_id`, `service_id`, `area`, `booked_at`, `scheduled_for`, `status`, `quoted_price_pkr`, `channel`, `service_name`, `refund_eligible` | Reference subset for order verification. |
| `customer_requests.xlsx` | 40 rows | `Customer Name`, `Email`, `Booking ID`, `Subject`, `Message`, `Date` | Sample realistic & noisy support prompts for testing. |

### 3.2 Relational Model (Entity-Relationship Summary)

- `services.service_id` (PK) ──▶ `providers.service_id` (1:N) & `bookings.service_id` (1:N)
- `providers.provider_id` (PK) ──▶ `provider_availability.provider_id` (1:N) & `bookings.provider_id` (1:N)
- `customers.customer_id` (PK) ──▶ `bookings.customer_id` (1:N) & `wallets.customer_id` (1:1 runtime)
- `bookings.booking_id` (PK) ──▶ `payments.booking_id` (1:0..1) & `reviews.booking_id` (1:0..1)
- Runtime tables in SQLite:
  - `conversations` ──▶ `messages` (1:N), `pending_confirmations` (1:N), `agent_traces` (1:N)
  - `bookings` (imported historical records marked `is_historical=True` + new runtime bookings with `is_historical=False` and slot tracking)
  - `wallets` ──▶ `transactions` (1:N, linked optionally to `booking_id`)

All referential integrity checks across the clean CSVs passed with **0 orphan keys**.

---

## 4. Functional Requirements

### 4.1 Multi-Agent System (LangGraph)
1. **Orchestrator Agent:** Classifies user intent, extracts entities (service, area, date, customer_id), routes to one or more specialists, handles multi-intent turns (e.g., "Book an electrician in DHA and tell me your cancellation fee"), and maintains shared conversation state.
2. **Home Services Agent:** Handles Home Services (`S001–S006`, plus general service discovery for Bills/Education if queried), searches real providers by service/name/area, checks `provider_availability`, prepares pending bookings, and processes cancellations.
3. **Health Appointments Agent:** Handles Health services (`S007–S010`: GP Consultation, Lab Test at Home, Physiotherapy Session, Dental Check-up), checks real slots, prepares/cancels appointments, and **refuses medical diagnoses/prescriptions** with a safe disclaimer.
4. **Policy & Support Agent:** Retrieves relevant sections from `sahulat_policies_faq.md` via RAG and generates grounded answers. Clearly states when a policy topic is not covered in the FAQ.

### 4.2 Core Backend Tools
- `search_providers(query, category, area, service_name, verified_only, min_rating)`
- `check_availability(provider_id, date, slot)`
- `create_booking(...)` — executed **only** after server-side validation of an explicit `PendingConfirmation`
- `cancel_booking(booking_id, customer_id, reason)`
- `get_booking_history(customer_id, booking_id, status)`
- `retrieve_policy(question, top_k)`
- `check_wallet_balance(customer_id)`
- `charge_wallet(customer_id, amount_pkr, booking_id, idempotency_key)` — executed **only** after server-side confirmation & limit checks

### 4.3 Safety, Guardrails & Simulated Wallet
- **Two-step confirmation (Human-in-the-Loop):** Booking creation and wallet charges create a `PendingConfirmation` record in SQLite (`status='pending'`, expiry timestamp, payload hash). Execution happens only when `POST /api/confirmations/{confirmation_id}/confirm` (or an explicit server-verified confirmation flow) validates it server-side.
- **LLM text is never authorization:** Even if the LLM outputs "Booking confirmed", no DB write happens without tool/endpoint server-side validation.
- **Duplicate prevention:** Unique constraint / active booking check on `(provider_id, scheduled_for, scheduled_slot)` for non-cancelled bookings, plus idempotency keys on confirmations and transactions.
- **Wallet guardrails:** Simulated PKR balance per customer, per-transaction / per-session spending limit enforced server-side inside atomic SQLite transactions.
- **PII & logging hygiene:** Never log API keys, email addresses, or phone numbers in application logs or `agent_traces`.
- **Fallback mode:** System runs deterministically without `GROQ_API_KEY` for offline pytest & evaluation, explicitly tagging responses with `llm_mode: "fallback"` vs `llm_mode: "groq"`.

---

## 5. REST API Surface

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/health` | Service, DB, dataset, and LLM configuration health check |
| `POST` | `/api/chat` | Conversational turn routed through LangGraph orchestrator |
| `GET` | `/api/conversations/{conversation_id}` | Full conversation metadata, remembered preferences, and messages |
| `GET` | `/api/bookings` | Filterable booking list (historical + new) |
| `GET` | `/api/bookings/{booking_id}` | Single booking details + payment/review info |
| `POST` | `/api/bookings/{booking_id}/cancel` | Cancel an eligible booking |
| `POST` | `/api/confirmations/{confirmation_id}/confirm` | Server-side confirmation to commit pending booking or wallet charge |
| `GET` | `/api/providers` | Search/filter providers with pricing & review summaries |
| `GET` | `/api/wallet` | Simulated wallet balance & spending limit status |
| `GET` | `/api/transactions` | Wallet transaction history |
| `GET` | `/api/traces/{conversation_id}` | Agent execution traces, handoffs, tool calls, timings, and errors |

---

## 6. Non-Functional Requirements & Acceptance Criteria

- **Persistence:** Conversations, preferences, new bookings, confirmations, wallet balances, transactions, and traces survive FastAPI/uvicorn restarts via SQLite.
- **Testability:** Full Pytest suite covering DB import, tools, agents, RAG, LangGraph routing, guardrails, API endpoints, and a 10-scenario evaluation suite with real measured pass rates.
- **Simplicity & Explainability:** Modular `backend/app/` layout with clear separation of routes, schemas, agents, tools, services, and database models.
