"""Tests for registration, login, logout, session persistence, user isolation, and Urdu support."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.database.loader import ingest_clean_dataset
from app.database.models import UserAccount
from app.database.session import get_db, init_db
from app.main import app


@pytest.fixture()
def auth_client(tmp_path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "")
    get_settings.cache_clear()

    db_file = tmp_path / "auth_isolation.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    init_db(target_engine=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    with SessionLocal() as db:
        ingest_clean_dataset(db, get_settings().resolved_data_dir)

    def override_get_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            yield client, db_file, SessionLocal
    finally:
        app.dependency_overrides.clear()
        get_settings.cache_clear()
        engine.dispose()


def test_register_login_logout_and_restart_persistence(auth_client):
    """Verify secure registration, hashed password, login, logout, and restart session persistence."""
    client, db_file, SessionLocal = auth_client

    # Register Ayesha
    reg = client.post(
        "/api/auth/register",
        json={
            "full_name": "Ayesha Siddiqui",
            "email": "ayesha@example.pk",
            "password": "StrongPassword123",
            "area": "DHA",
            "preferred_language": "English",
        },
    )
    assert reg.status_code == 201
    reg_body = reg.json()
    assert reg_body["user"]["full_name"] == "Ayesha Siddiqui"
    assert "customer_id" not in reg_body["user"]
    token1 = reg_body["token"]

    # Password must be hashed in SQLite
    with SessionLocal() as db:
        acc = db.scalar(select(UserAccount).where(UserAccount.email == "ayesha@example.pk"))
        assert acc is not None
        assert acc.password_hash != "StrongPassword123"
        assert acc.password_hash.startswith("$2")

    # Duplicate email blocked
    dup = client.post(
        "/api/auth/register",
        json={
            "full_name": "Ayesha Two",
            "email": "ayesha@example.pk",
            "password": "AnotherPassword123",
        },
    )
    assert dup.status_code == 409

    # Wrong password rejected
    bad_login = client.post(
        "/api/auth/login",
        json={"email": "ayesha@example.pk", "password": "WrongPassword"},
    )
    assert bad_login.status_code == 401

    # Valid login returns fresh session token
    ok_login = client.post(
        "/api/auth/login",
        json={"email": "ayesha@example.pk", "password": "StrongPassword123"},
    )
    assert ok_login.status_code == 200
    token2 = ok_login.json()["token"]

    # Simulate restart with fresh SQLAlchemy engine on same SQLite file
    fresh_engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    FreshSession = sessionmaker(bind=fresh_engine, autoflush=False, autocommit=False, expire_on_commit=False)

    def override_fresh_db():
        db = FreshSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_fresh_db
    try:
        me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token2}"})
        assert me.status_code == 200
        assert me.json()["full_name"] == "Ayesha Siddiqui"

        # Logout revokes token2
        out = client.post("/api/auth/logout", headers={"Authorization": f"Bearer {token2}"})
        assert out.status_code == 200
        after_out = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token2}"})
        assert after_out.status_code == 401

        # token1 still works until logged out
        assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {token1}"}).status_code == 200
    finally:
        fresh_engine.dispose()


def test_user_isolation_bookings_conversations_and_wallet(auth_client):
    """Verify users see empty initial state and cannot access another user's records."""
    client, _, _ = auth_client

    reg_a = client.post(
        "/api/auth/register",
        json={"full_name": "Ayesha Khan", "email": "a@example.pk", "password": "Password123!", "area": "DHA"},
    ).json()
    headers_a = {"Authorization": f"Bearer {reg_a['token']}"}

    reg_b = client.post(
        "/api/auth/register",
        json={"full_name": "Bilal Raza", "email": "b@example.pk", "password": "Password123!", "area": "Clifton"},
    ).json()
    headers_b = {"Authorization": f"Bearer {reg_b['token']}"}

    # Newly registered users start with 0 bookings and 0 transactions
    assert client.get("/api/bookings", headers=headers_a).json()["count"] == 0
    assert client.get("/api/transactions", headers=headers_a).json()["count"] == 0

    # User A searches and books a real slot
    provs = client.get("/api/providers", params={"category": "Home Services", "area": "DHA", "verified_only": True}).json()["providers"]
    pid = provs[0]["provider_id"]
    slots_res = client.post(
        "/api/chat",
        headers=headers_a,
        json={"conversation_id": "conv-a-1", "message": f"Check available slots for {pid}"},
    ).json()
    import re
    m = re.search(r"(2026-12-\d{2})\s+(\d{2}:\d{2})", slots_res["reply"])
    assert m is not None
    d, s = m.group(1), m.group(2)

    prep = client.post(
        "/api/chat",
        headers=headers_a,
        json={"conversation_id": "conv-a-1", "message": f"Book {pid} in DHA on {d} at {s}"},
    ).json()
    conf_id = prep["pending_confirmations"][0]["confirmation_id"]

    # User B cannot confirm User A's booking
    assert client.post(f"/api/confirmations/{conf_id}/confirm", headers=headers_b, json={}).status_code == 403

    # User A confirms booking
    conf_ok = client.post(f"/api/confirmations/{conf_id}/confirm", headers=headers_a, json={})
    assert conf_ok.status_code == 200
    booking_id = conf_ok.json()["result"]["booking"]["booking_id"]

    # User A sees 1 booking; User B still sees 0 bookings
    assert client.get("/api/bookings", headers=headers_a).json()["count"] == 1
    assert client.get("/api/bookings", headers=headers_b).json()["count"] == 0

    # User B cannot read or cancel User A's booking, conversation, traces, wallet, or transactions
    assert client.get(f"/api/bookings/{booking_id}", headers=headers_b).status_code == 403
    assert client.post(f"/api/bookings/{booking_id}/cancel", headers=headers_b, json={}).status_code == 403
    assert client.get("/api/conversations/conv-a-1", headers=headers_b).status_code == 403
    assert client.get("/api/traces/conv-a-1", headers=headers_b).status_code == 403
    assert client.post("/api/chat", headers=headers_b, json={"conversation_id": "conv-a-1", "message": "Hi"}).status_code == 403
    assert client.get("/api/wallet", headers=headers_b, params={"customer_id": "C00001"}).status_code == 403
    assert client.get("/api/transactions", headers=headers_b, params={"customer_id": "C00001"}).status_code == 403
    assert client.get("/api/bookings", headers=headers_b, params={"customer_id": "C00001"}).status_code == 403

    # User A's conversation list contains only conv-a-1
    convs_a = client.get("/api/auth/conversations", headers=headers_a).json()
    convs_b = client.get("/api/auth/conversations", headers=headers_b).json()
    assert convs_a["count"] == 1
    assert convs_b["count"] == 0


def test_urdu_and_roman_urdu_chat_routing(auth_client):
    """Verify Roman Urdu and Urdu script queries route accurately to specialists."""
    client, _, _ = auth_client
    reg = client.post(
        "/api/auth/register",
        json={"full_name": "Zainab Ali", "email": "zainab@example.pk", "password": "Password123!", "area": "DHA"},
    ).json()
    headers = {"Authorization": f"Bearer {reg['token']}"}

    r1 = client.post("/api/chat", headers=headers, json={"message": "Mujhe DHA mein bijli wala chahiye"})
    assert r1.status_code == 200
    assert "home_services" in r1.json()["completed_intents"]
    assert "Electrician" in r1.json()["reply"]

    r2 = client.post("/api/chat", headers=headers, json={"message": "منسوخی کی پالیسی بتائیں"})
    assert r2.status_code == 200
    assert "policy" in r2.json()["completed_intents"]
    assert "2 hours" in r2.json()["reply"] or "PKR 200" in r2.json()["reply"]
