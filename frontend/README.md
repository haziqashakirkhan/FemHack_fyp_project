# Sahulat AI Concierge — Frontend (FemHack 2026 × Saylani IT)

Editorial, green-and-white web application for **Sahulat AI Concierge**, built with **React**, **TypeScript**, **Vite**, **Framer Motion**, and **Lucide Icons**, connected directly to the FastAPI backend.

## Design System

- **Palette:** Warm Ivory (`#F4F3EC`), Soft Sage (`#DCE6D9`), Muted Green (`#A7BBA7`), Forest Green (`#244B3A`), Deep Evergreen (`#173729`), Soft Charcoal (`#303B34`), Muted Gold (`#B9A477`), and Subtle Mint Glow (`#9CCDB0`).
- **Typography:** `DM Serif Display` for editorial headings and `DM Sans` for UI copy (`tokens.css`).
- **Motion:** Respects `prefers-reduced-motion` (`MotionConfig reducedMotion="user"` + CSS media query).

## Setup & Run

1. Start the FastAPI backend (in a separate terminal):
   ```bash
   cd backend
   uvicorn app.main:app --reload --port 8000
   ```
2. Install & start the frontend:
   ```bash
   cd frontend
   npm install
   npm run dev
   ```
   Open `http://localhost:5173`. Vite proxies `/api/*` and `/health` to `http://127.0.0.1:8000`.

## Build Check

```bash
cd frontend
npm run build
```

## Isolated API Layer (`src/api/sahulatApi.ts`)

Connects to all 11 backend endpoints:
- `GET /health`
- `POST /api/chat`
- `GET /api/conversations/{conversation_id}`
- `GET /api/providers`
- `GET /api/bookings`, `GET /api/bookings/{booking_id}`, `POST /api/bookings/{booking_id}/cancel`
- `POST /api/confirmations/{confirmation_id}/confirm`
- `GET /api/wallet`, `GET /api/transactions`
- `GET /api/traces/{conversation_id}`

> **Note:** Standalone `GET /api/providers/{id}/availability` is not exposed as a separate REST route in the backend; availability checks are executed through `POST /api/chat` (`check_availability`) so zero slots are ever fabricated.
