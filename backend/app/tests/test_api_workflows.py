"""Task 10 & Security Tests: REST API workflows, authentication enforcement, and public endpoints."""

import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.database.loader import ingest_clean_dataset
from app.database.session import get_db, init_db
from app.main import app


@pytest.fixture()
def api_client(tmp_path, monkeypatch):
    """Provide a FastAPI TestClient wired to a clean, seeded temporary SQLite DB in fallback mode."""
    monkeypatch.setenv("GROQ_API_KEY", "")
    get_settings.cache_clear()

    db_file = tmp_path / "api_integration.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    init_db(target_engine=engine)
    TestingSessionLocal = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    with TestingSessionLocal() as db:
        ingest_clean_dataset(db, get_settings().resolved_data_dir)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
        get_settings.cache_clear()
        engine.dispose()


def _register_and_headers(client: TestClient, full_name: str, email: str) -> dict[str, str]:
    reg = client.post(
        "/api/auth/register",
        json={
            "full_name": full_name,
            "email": email,
            "password": "SecurePassword123!",
            "area": "DHA",
        },
    )
    assert reg.status_code == 201
    return {"Authorization": f"Bearer {reg.json()['token']}"}


def test_public_vs_unauthenticated_endpoints(api_client):
    """Verify public endpoints work without auth, while all user-scoped endpoints return 401."""
    # Public endpoints succeed without Authorization header
    assert api_client.get("/health").status_code == 200
    assert api_client.get("/api/providers", params={"area": "DHA", "limit": 2}).status_code == 200

    cors_resp = api_client.options(
        "/api/chat",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"},
    )
    assert cors_resp.status_code == 200
    assert cors_resp.headers.get("access-control-allow-origin") == "http://localhost:5173"

    # All user-scoped endpoints must reject unauthenticated requests with 401
    assert api_client.post("/api/chat", json={"message": "Hi"}).status_code == 401
    assert api_client.get("/api/conversations/any-conv").status_code == 401
    assert api_client.get("/api/bookings").status_code == 401
    assert api_client.get("/api/bookings/B000004").status_code == 401
    assert api_client.post("/api/bookings/B000004/cancel", json={}).status_code == 401
    assert api_client.post("/api/confirmations/CONF-123/confirm", json={}).status_code == 401
    assert api_client.get("/api/wallet").status_code == 401
    assert api_client.get("/api/wallet", params={"customer_id": "C00001"}).status_code == 401
    assert api_client.get("/api/transactions").status_code == 401
    assert api_client.get("/api/traces/any-conv").status_code == 401
    assert api_client.get("/api/auth/me").status_code == 401
    assert api_client.get("/api/auth/conversations").status_code == 401


def test_vercel_entrypoint_and_production_settings():
    """Verify Vercel api/index.py exports FastAPI app, postgres:// normalizes, and '*' is stripped in prod."""
    from api.index import app as vercel_app
    from app.core.config import Settings, normalize_database_url

    assert vercel_app is app
    assert normalize_database_url("postgres://user:pass@host:5432/db") == "postgresql://user:pass@host:5432/db"

    prod = Settings(
        environment="production",
        cors_origins="*,https://sahulat.vercel.app/",
        frontend_url="https://app.sahulat.pk/",
    )
    assert "*" not in prod.allowed_cors_origins
    assert prod.allowed_cors_origins == ["https://sahulat.vercel.app", "https://app.sahulat.pk"]


def test_validation_and_error_responses(api_client):
    """Verify Pydantic validation (422) and resource not-found handling (404) for authenticated users."""
    headers = _register_and_headers(api_client, "Test User", "val@example.pk")

    blank_chat = api_client.post("/api/chat", headers=headers, json={"message": "   "})
    assert blank_chat.status_code == 422

    spoof_chat = api_client.post("/api/chat", headers=headers, json={"message": "Hi", "customer_id": "C00001"})
    assert spoof_chat.status_code == 403

    assert api_client.get("/api/conversations/nonexistent-conv", headers=headers).status_code == 404
    assert api_client.get("/api/traces/nonexistent-conv", headers=headers).status_code == 404
    assert api_client.get("/api/bookings/B999999", headers=headers).status_code == 404


def test_complete_authenticated_booking_payment_cancel_and_trace_workflow(api_client):
    """Exercise authenticated discovery, pending booking, confirmation, wallet payment, cancel, and traces."""
    headers_a = _register_and_headers(api_client, "Ayesha Workflow", "ayesha.wf@example.pk")
    headers_b = _register_and_headers(api_client, "Bilal Workflow", "bilal.wf@example.pk")

    # 1. Health & public providers discovery
    health = api_client.get("/health")
    assert health.status_code == 200
    assert health.json()["table_counts"]["services"] == 17

    plumber_list = api_client.get(
        "/api/providers",
        params={"category": "Home Services", "service_name": "Plumber", "area": "DHA", "verified_only": True},
    ).json()["providers"]
    assert len(plumber_list) > 0
    pid = plumber_list[0]["provider_id"]

    # 2. Authenticated chat turns
    conv_id = "conv-e2e-auth-100"
    chat1 = api_client.post(
        "/api/chat",
        headers=headers_a,
        json={"conversation_id": conv_id, "message": "Find a verified plumber in DHA"},
    )
    assert chat1.status_code == 200
    assert chat1.json()["preferred_area"] == "DHA"

    avail_chat = api_client.post(
        "/api/chat",
        headers=headers_a,
        json={"conversation_id": conv_id, "message": f"Check available slots for {pid}"},
    )
    assert avail_chat.status_code == 200
    m = re.search(r"(2026-12-\d{2})\s+(\d{2}:\d{2})", avail_chat.json()["reply"])
    assert m is not None
    target_date, target_slot = m.group(1), m.group(2)

    prep_chat = api_client.post(
        "/api/chat",
        headers=headers_a,
        json={"conversation_id": conv_id, "message": f"Book {pid} in DHA on {target_date} at {target_slot}"},
    )
    assert prep_chat.status_code == 200
    booking_conf_id = prep_chat.json()["pending_confirmations"][0]["confirmation_id"]

    # Cross-user confirmation blocked (403)
    assert api_client.post(f"/api/confirmations/{booking_conf_id}/confirm", headers=headers_b, json={}).status_code == 403

    # Valid confirmation commits the booking
    ok_confirm = api_client.post(f"/api/confirmations/{booking_conf_id}/confirm", headers=headers_a, json={})
    assert ok_confirm.status_code == 200
    booking_id = ok_confirm.json()["result"]["booking"]["booking_id"]

    # Double-confirmation blocked (409)
    assert api_client.post(f"/api/confirmations/{booking_conf_id}/confirm", headers=headers_a, json={}).status_code == 409

    # 3. Verify GET /api/bookings & cross-user isolation
    assert api_client.get(f"/api/bookings/{booking_id}", headers=headers_a).status_code == 200
    assert api_client.get(f"/api/bookings/{booking_id}", headers=headers_b).status_code == 403

    b_list = api_client.get("/api/bookings", headers=headers_a).json()["bookings"]
    assert any(b["booking_id"] == booking_id for b in b_list)

    # 4. Simulated wallet payment -> confirm -> verify balance & transactions
    w_before = api_client.get("/api/wallet", headers=headers_a, params={"conversation_id": conv_id})
    assert w_before.status_code == 200
    assert w_before.json()["balance_pkr"] == 20000

    pay_chat = api_client.post(
        "/api/chat",
        headers=headers_a,
        json={"conversation_id": conv_id, "message": f"Pay PKR 1500 from my wallet for {booking_id}"},
    )
    assert pay_chat.status_code == 200
    pay_conf_id = pay_chat.json()["pending_confirmations"][0]["confirmation_id"]

    pay_confirm = api_client.post(f"/api/confirmations/{pay_conf_id}/confirm", headers=headers_a, json={})
    assert pay_confirm.status_code == 200
    assert pay_confirm.json()["result"]["transaction"]["balance_after_pkr"] == 18500

    tx_list = api_client.get("/api/transactions", headers=headers_a, params={"booking_id": booking_id})
    assert tx_list.status_code == 200
    assert tx_list.json()["count"] == 1

    # 5. Cancel live booking (User B blocked 403; User A succeeds 200)
    assert api_client.post(f"/api/bookings/{booking_id}/cancel", headers=headers_b, json={}).status_code == 403
    cancel_live = api_client.post(
        f"/api/bookings/{booking_id}/cancel",
        headers=headers_a,
        json={"reason": "No longer needed"},
    )
    assert cancel_live.status_code == 200
    assert cancel_live.json()["status"] == "Cancelled"

    # 6. Verify conversation detail and execution traces (User B blocked 403)
    assert api_client.get(f"/api/conversations/{conv_id}", headers=headers_a).status_code == 200
    assert api_client.get(f"/api/conversations/{conv_id}", headers=headers_b).status_code == 403
    assert api_client.get(f"/api/traces/{conv_id}", headers=headers_a).json()["count"] == 4
    assert api_client.get(f"/api/traces/{conv_id}", headers=headers_b).status_code == 403
