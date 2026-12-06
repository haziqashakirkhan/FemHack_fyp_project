# Sahulat AI Concierge

**Multi-agent AI concierge for trusted Pakistani home services, non-diagnostic healthcare appointment scheduling, grounded policy support, and human-confirmed PKR wallet transactions.**

---

## 1. Project Overview

**Sahulat AI Concierge** is a full-stack, multi-agent service platform designed for urban Pakistani households (seeded with synthetic Karachi service data across Gulshan-e-Iqbal, DHA, Clifton, PECHS, Bahadurabad, Nazimabad, and more). Users interact through an editorial React + TypeScript web interface or REST API to discover verified providers, check real-time slot availability, prepare bookings, verify platform policies in English, Roman Urdu, or Urdu, and manage a simulated PKR wallet—with strict server-side confirmation before any booking or wallet debit is finalized.

---

## 2. Problem Statement

Local service marketplaces often suffer from three trust and usability gaps:
1. **Unverified & fragmented discovery:** Users struggle to filter providers by area, service category, verification status, and historical ratings.
2. **Unsafe AI automation:** Naive chatbots can hallucinate availability slots, give unsafe medical diagnoses, or trigger financial/booking actions without explicit user consent.
3. **Ungrounded policy answers:** Support bots frequently invent refund windows or payment rules instead of citing documented platform policies.

Sahulat AI Concierge solves these by pairing a **LangGraph multi-agent orchestrator** with deterministic SQLAlchemy tools, **TF-IDF section RAG**, **server-side confirmation tokens**, and **strict per-user data isolation**.

---

## 3. Key Features

- **Multi-Agent Intent Routing & Multi-Intent Handoffs:** Handles single or combined requests (e.g., booking an electrician + checking cancellation policy) in a single turn via LangGraph `StateGraph`.
- **Verified Home Services & Healthcare Scheduling:** Searches `180` seeded providers across `17` services and `3,166` real availability slots (`provider_availability`), enforcing non-diagnostic guardrails in the Health Appointments Agent.
- **Grounded Policy & Support RAG:** Retrieves top matching sections from `Sahulat_Data_Pack/clean/sahulat_policies_faq.md` with English, Roman Urdu, and Urdu synonym expansion and refuses out-of-scope policy queries.
- **Human-in-the-Loop Confirmation Guardrails:** Bookings (`BLIVE-...`) and PKR wallet payments require explicit confirmation via `POST /api/confirmations/{confirmation_id}/confirm` and enforce session spending limits and duplicate-slot locks.
- **Authentication & User Isolation:** Token-based authentication (`bcrypt` password hashing + HMAC-signed session tokens) isolating conversations, bookings, confirmations, wallet balances, transactions, and execution traces per customer.
- **Observability & Persistent Memory:** Stores conversation history, remembered user preferences (preferred area), and sanitized agent execution traces (with automatic PII and API key redaction in logs).
- **Editorial Web Frontend:** React + TypeScript + Vite interface with Framer Motion animations, live booking management, provider browsing, wallet ledger, and inline trace inspection.

---

## 4. Architecture Diagram

```mermaid
flowchart TD
    User["User (React + TypeScript + Vite)"] -->|"HTTPS / REST (VITE_API_BASE_URL)"| API["FastAPI REST Layer (/health, /api/*)"]

    API --> Auth["Auth & User Isolation (bcrypt + Session Tokens)"]
    API --> Guard["Server-Side Confirmation & Wallet Guardrails"]
    API --> Memory["Persistent Memory & Trace Logger (PII-Redacted)"]
    API --> Graph["LangGraph ConciergeOrchestrator"]

    subgraph LG["LangGraph StateGraph"]
        Orch["orchestrator (Intent Detection & Routing)"]
        Home["home_services_agent"]
        Health["health_agent (No Diagnosis)"]
        Policy["policy_agent"]
        Wallet["wallet_guard"]
        OOS["out_of_scope"]
        Synth["synthesizer"]

        Orch --> Home
        Orch --> Health
        Orch --> Policy
        Orch --> Wallet
        Orch --> OOS
        Home --> Synth
        Health --> Synth
        Policy --> Synth
        Wallet --> Synth
        OOS --> Synth
    end

    Graph --> LG
    Home --> Tools["Provider / Availability / Booking Tools"]
    Health --> Tools
    Policy --> RAG["PolicyRAGService (TF-IDF + Lexical Overlap)"]
    Guard --> WalletTools["Atomic PKR Wallet & Ledger"]

    Tools --> DB[("SQLAlchemy (SQLite Local / PostgreSQL Prod)")]
    WalletTools --> DB
    Memory --> DB
    Orch -.-> LLM["Groq API (ChatGroq) + Explicit Fallback"]
```

---

## 5. Technology Stack

| Layer | Technologies |
|---|---|
| **Frontend** | React 18, TypeScript, Vite, Framer Motion, Lucide React |
| **Backend API** | FastAPI, Uvicorn, Pydantic v2, `pydantic-settings` |
| **Agent Orchestration** | LangGraph (`StateGraph`), `langchain-core`, `langchain-groq`, Groq SDK |
| **RAG & Retrieval** | `scikit-learn` (`TfidfVectorizer`, `cosine_similarity`) + lexical overlap & Urdu/Roman Urdu synonym expansion |
| **Database & ORM** | SQLAlchemy 2.0, SQLite (local development), PostgreSQL + `psycopg2-binary` (production) |
| **Security** | `bcrypt` password hashing, HMAC-signed session tokens, PII/secret log redaction |
| **Testing & Deployment** | `pytest`, `httpx`, Vercel (`@vercel/python` + Vite static SPA) |

---

## 6. Multi-Agent Architecture & LangGraph Workflow

The core conversational engine lives in [`backend/app/agents/orchestrator.py`](backend/app/agents/orchestrator.py) and uses a compiled LangGraph `StateGraph` over `ConciergeState`:

1. **`orchestrator` node:** Inspects the user's message (including English, Roman Urdu, and Urdu keywords), detects one or more intents (`home_services`, `health`, `policy`, `wallet`, or `out_of_scope` for prompt-injection/off-topic requests), and populates `pending_intents`.
2. **Conditional routing (`_route_next`):** Dispatches sequentially through each queued intent so multi-intent turns execute cleanly with recorded handoffs:
   - **`home_services_agent`** ([`home_services.py`](backend/app/agents/home_services.py)): Searches verified providers, inspects real availability slots, retrieves booking history, and stages pending bookings/cancellations.
   - **`health_agent`** ([`health_agent.py`](backend/app/agents/health_agent.py)): Handles doctor/clinic appointment discovery and scheduling while strictly refusing medical diagnosis or prescriptions.
   - **`policy_agent`** ([`policy_agent.py`](backend/app/agents/policy_agent.py)): Queries `PolicyRAGService` for grounded answers and refuses unsupported policy questions.
   - **`wallet_guard`:** Reads simulated PKR wallet balance or stages a pending payment confirmation without ever debiting funds autonomously.
   - **`out_of_scope`:** Safely declines adversarial or non-Sahulat requests.
3. **`synthesizer` node:** Combines specialist outputs into a single coherent response (using Groq when available, or deterministic fallback synthesis without altering verified IDs, prices, or slots).

---

## 7. RAG Implementation & Retrieval Approach

Policy retrieval is implemented in [`backend/app/services/policy_rag.py`](backend/app/services/policy_rag.py) over `Sahulat_Data_Pack/clean/sahulat_policies_faq.md`:

- **Section Chunking:** Splits the Markdown document by `## ` headings into structured `PolicySection` chunks (`load_policy_sections`).
- **Multilingual Query Expansion:** Expands Roman Urdu and Urdu policy terms (e.g., `wapas`, `mansookh`, `واپسی`, `منسوخ`, `ادائیگی`, `فیس`) into English policy keywords via `URDU_POLICY_SYNONYMS`.
- **Hybrid Scoring:** Computes TF-IDF cosine similarity (`TfidfVectorizer(ngram_range=(1, 2))`) combined with a normalized lexical token-overlap bonus (with lightweight plural normalization).
- **Grounded Refusal Threshold:** Candidates below `min_score = 0.20` or with zero vector/lexical match are filtered out, returning `[]` so the Policy Agent states when information is unavailable rather than hallucinating.

---

## 8. Repository Structure

```text
sahulat-ai-concierge/
├── backend/
│   ├── api/                    # Vercel Python serverless entrypoint (index.py)
│   ├── app/
│   │   ├── agents/             # LangGraph orchestrator + specialist agents
│   │   ├── core/               # Settings, environment config, PII-redacted logging
│   │   ├── database/           # SQLAlchemy models, session builder, dataset loader
│   │   ├── schemas/            # Pydantic request/response schemas
│   │   ├── services/           # Auth, chat, confirmations, LLM, memory, RAG, traces
│   │   ├── tests/              # Pytest unit, integration, security & workflow suite
│   │   ├── tools/              # Provider, booking, policy, and wallet tools
│   │   ├── evaluation.py       # 10-scenario end-to-end evaluation runner
│   │   ├── main.py             # FastAPI app & CORS/lifespan setup
│   │   └── routes.py           # Authenticated & public REST endpoints
│   ├── .env.example
│   ├── README.md
│   ├── requirements.txt
│   ├── TEST_REPORT.md
│   └── vercel.json
├── frontend/
│   ├── src/
│   │   ├── api/                # Typed FastAPI client (sahulatApi.ts) & types
│   │   ├── components/         # Auth pages, concierge chat, bookings, wallet UI
│   │   └── styles/             # Design tokens, global & section styles
│   ├── .env.example
│   ├── package.json
│   ├── README.md
│   └── vercel.json
├── Sahulat_Data_Pack/
│   ├── clean/                  # Seeded synthetic datasets & policy FAQ
│   ├── messy/                  # Raw dirty dataset samples (excluded from seeding)
│   └── README.md
├── docs/
│   ├── DECISIONS.md
│   └── PRD.md
├── .gitignore
└── README.md
```

---

## 9. Local Setup & Verification

### Backend

```bash
cd backend
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS / Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload --port 8000
```

Run tests and evaluation:

```bash
cd backend
pytest -v
python -m app.evaluation
```

### Frontend

```bash
cd frontend
npm install
cp .env.example .env
npm run dev
```

Open `http://localhost:5173`. Production build check:

```bash
cd frontend
npm run build
```

---

## 10. Documentation

- [Product Requirements Document](docs/PRD.md)
- [Architecture & Design Decisions](docs/DECISIONS.md)
- [Backend Setup & API Reference](backend/README.md)
- [Frontend Setup & Design System](frontend/README.md)
- [Dataset Documentation](Sahulat_Data_Pack/README.md)
- [Backend Test Report](backend/TEST_REPORT.md)
