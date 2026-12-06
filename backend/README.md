# Sahulat AI Concierge — Backend (FemHack 2026 × Saylani IT)

Backend-only multi-agent AI concierge built with **FastAPI**, **LangGraph**, **Groq API**, **SQLite / SQLAlchemy**, and **Pydantic**, grounded in the official synthetic `Sahulat_Data_Pack/clean/` dataset.

---

## Architecture Diagram

```mermaid
flowchart TD
    Client["REST Client / Swagger UI"] --> API["FastAPI REST Layer (/health, /api/*)"]
    API --> Memory["Persistent Memory & Tracing (SQLite)"]
    API --> Guard["Server-Side Confirmation & Wallet Guardrails"]
    API --> LG["LangGraph ConciergeOrchestrator"]

    LG --> Orch["Orchestrator Node (Intent Routing + Multi-Intent)"]
    Orch --> Home["Home Services Agent"]
    Orch --> Health["Health Appointments Agent (No Diagnosis)"]
    Orch --> Policy["Policy & Support Agent"]
    Orch --> WalletNode["Wallet Guard Node"]
    Home --> Synth["Response Synthesizer"]
    Health --> Synth
    Policy --> Synth
    WalletNode --> Synth

    Home --> Tools["Provider / Availability / Booking Tools"]
    Health --> Tools
    Policy --> RAG["TF-IDF Section RAG (sahulat_policies_faq.md)"]
    Guard --> Wallet["Atomic Simulated PKR Wallet + Transactions"]

    Tools --> DB[("SQLite (sahulat.db)")]
    Wallet --> DB
    Memory --> DB
    Orch -.-> LLM["Groq API (ChatGroq) / Explicit Fallback"]
```

---

## Dataset Integration (`Sahulat_Data_Pack/clean/`)

- Automatically validated and idempotently seeded into SQLite on startup (`services`: 17, `customers`: 1,200, `providers`: 180, `provider_availability`: 3,166, historical `bookings`: 8,073, `payments`: 5,088, `reviews`: 2,274).
- Historical bookings (`is_historical=True`) are strictly read-only; new bookings (`BLIVE-...`, `is_historical=False`) and slot locks are persisted in SQLite.
- `Sahulat_Data_Pack/messy/` is strictly excluded.

---

## Python Environment Setup

From the `backend/` directory:

```bash
# 1. Create and activate a virtual environment
python -m venv .venv

# Windows (PowerShell)
.venv\Scripts\Activate.ps1

# macOS / Linux
# source .venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure environment variables
cp .env.example .env
# Optional: set GROQ_API_KEY in .env (without it, llm_mode="fallback" is used transparently)
```

---

## Run the API Server

From `backend/`:

```bash
uvicorn app.main:app --reload --port 8000
```

Interactive Swagger docs: `http://127.0.0.1:8000/docs`

### Available Endpoints

- `GET /health` — Service, SQLite, table counts, and `llm_mode` status
- `POST /api/chat` — Conversational turn via LangGraph orchestrator
- `GET /api/conversations/{conversation_id}` — Messages, remembered area/preferences, and booking history
- `GET /api/bookings` — Filterable historical + live bookings
- `GET /api/bookings/{booking_id}` — Single booking with payment and review details
- `POST /api/bookings/{booking_id}/cancel` — Cancel a live booking and release its slot
- `POST /api/confirmations/{confirmation_id}/confirm` — Server-side confirmation for pending bookings & wallet charges
- `GET /api/providers` — Search providers by name, category, service, area, verification, or rating
- `GET /api/wallet` — Simulated PKR wallet balance & remaining session spending limit
- `GET /api/transactions` — Simulated wallet transaction ledger
- `GET /api/traces/{conversation_id}` — Sanitized agent execution traces, handoffs, tool calls, and timings

---

## Run Tests & 10-Scenario Evaluation

From `backend/`:

```bash
# Run full unit, integration, and API workflow test suite
pytest -v

# Run standalone 10-scenario evaluation benchmark
python -m app.evaluation
```

See [TEST_REPORT.md](TEST_REPORT.md) for the full observed test breakdown and `10/10 (100.0%)` evaluation results.
