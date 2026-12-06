"""Tests for FemHack stretch goals: cross-session memory, human handoff, observability, and Roman Urdu/English."""

import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.database.loader import ingest_clean_dataset
from app.database.session import get_db, init_db
from app.main import app
from app.services.observability_service import estimate_model_cost_usd


@pytest.fixture()
def api_client(tmp_path, monkeypatch):
    """Provide a FastAPI TestClient wired to a clean, seeded temporary SQLite DB in fallback mode."""
    monkeypatch.setenv("GROQ_API_KEY", "")
    get_settings.cache_clear()

    db_file = tmp_path / "stretch_integration.db"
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


def _register(client, full_name: str, email: str, area: str = "DHA") -> dict[str, str]:
    resp = client.post(
        "/api/auth/register",
        json={
            "full_name": full_name,
            "email": email,
            "password": "StretchPassword123!",
            "area": area,
        },
    )
    assert resp.status_code == 201, resp.text
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def test_cross_session_memory_isolation_and_crud(api_client):
    h1 = _register(api_client, "Hina Memory", "hina.mem@example.pk", area="DHA")
    h2 = _register(api_client, "Kamran Other", "kamran.mem@example.pk", area="Clifton")

    # Session 1: User 1 expresses area & Roman Urdu preference
    r1 = api_client.post(
        "/api/chat",
        headers=h1,
        json={"conversation_id": "mem-sess-1", "message": "Mujhe Gulshan mein electrician chahiye."},
    )
    assert r1.status_code == 200
    assert r1.json()["preferred_area"] == "Gulshan-e-Iqbal"
    assert r1.json()["preferred_language"] in ("Roman Urdu", "Mixed")

    # Session 2 (brand new conversation_id): inherits remembered area & language
    r2 = api_client.post(
        "/api/chat",
        headers=h1,
        json={"conversation_id": "mem-sess-2", "message": "Mujhe plumber chahiye."},
    )
    assert r2.status_code == 200
    assert r2.json()["preferred_area"] == "Gulshan-e-Iqbal"
    assert "Plumber" in r2.json()["reply"]

    # User 1 inspects memories; User 2 cannot see or modify User 1's memories
    m1 = api_client.get("/api/memories", headers=h1)
    assert m1.status_code == 200
    mems = m1.json()["memories"]
    assert any(m["memory_key"] == "preferred_area" and m["memory_value"] == "Gulshan-e-Iqbal" for m in mems)

    m2 = api_client.get("/api/memories", headers=h2)
    assert m2.status_code == 200
    assert not any(m["memory_value"] == "Gulshan-e-Iqbal" for m in m2.json()["memories"])

    # User 1 creates, updates, and deletes a custom memory; User 2 is blocked from touching it
    created = api_client.post(
        "/api/memories",
        headers=h1,
        json={"memory_key": "gate_note", "memory_value": "Call before arrival", "category": "context"},
    )
    assert created.status_code == 201
    mem_id = created.json()["memory_id"]

    blocked_patch = api_client.patch(
        f"/api/memories/{mem_id}",
        headers=h2,
        json={"memory_value": "Tampered"},
    )
    assert blocked_patch.status_code == 404

    ok_patch = api_client.patch(
        f"/api/memories/{mem_id}",
        headers=h1,
        json={"memory_value": "Ring bell twice"},
    )
    assert ok_patch.status_code == 200
    assert ok_patch.json()["memory_value"] == "Ring bell twice"

    ok_del = api_client.delete(f"/api/memories/{mem_id}", headers=h1)
    assert ok_del.status_code == 200
    assert ok_del.json()["deleted_memory_id"] == mem_id


def test_human_complaint_handoff_and_staff_workflow(api_client):
    prev_staff_key = os.environ.get("SUPPORT_STAFF_KEY")
    os.environ["SUPPORT_STAFF_KEY"] = "test-staff-secret-99"
    get_settings.cache_clear()

    try:
        h1 = _register(api_client, "Sadia Ticket", "sadia.tck@example.pk", area="DHA")
        h2 = _register(api_client, "Tariq Other", "tariq.tck@example.pk", area="PECHS")

        # Mixed Roman Urdu + English payment complaint triggers real ticket creation
        chat_res = api_client.post(
            "/api/chat",
            headers=h1,
            json={
                "conversation_id": "tck-sess-1",
                "message": "Meri payment deduct hui hai but booking confirm nahi hui.",
            },
        )
        assert chat_res.status_code == 200
        body = chat_res.json()
        assert "escalation" in body["completed_intents"]
        assert len(body["tickets_created"]) == 1
        ticket = body["tickets_created"][0]
        ticket_id = ticket["ticket_id"]
        assert ticket_id.startswith("TCK-")
        assert ticket["status"] == "Open"
        # Must not falsely claim a human already responded
        assert "Open" in body["reply"]

        # Owner can list & view; another user cannot
        own_list = api_client.get("/api/tickets", headers=h1)
        assert own_list.status_code == 200
        assert any(t["ticket_id"] == ticket_id for t in own_list.json()["tickets"])

        other_view = api_client.get(f"/api/tickets/{ticket_id}", headers=h2)
        assert other_view.status_code == 404

        # Unauthenticated / unauthorized staff update is rejected
        no_staff = api_client.patch(
            f"/api/tickets/{ticket_id}/status",
            json={"status": "In Review", "staff_note": "Checking gateway"},
        )
        assert no_staff.status_code == 403

        # Authorized staff transitions Open -> In Review -> Resolved
        staff_headers = {"X-Support-Staff-Key": "test-staff-secret-99"}
        staff_list = api_client.get("/api/staff/tickets", headers=staff_headers)
        assert staff_list.status_code == 200
        assert any(t["ticket_id"] == ticket_id for t in staff_list.json()["tickets"])

        in_rev = api_client.patch(
            f"/api/tickets/{ticket_id}/status",
            headers=staff_headers,
            json={"status": "In Review", "staff_note": "Verifying ledger"},
        )
        assert in_rev.status_code == 200
        assert in_rev.json()["status"] == "In Review"

        resolved = api_client.patch(
            f"/api/tickets/{ticket_id}/status",
            headers=staff_headers,
            json={"status": "Resolved", "staff_note": "Refund issued"},
        )
        assert resolved.status_code == 200
        assert resolved.json()["status"] == "Resolved"
        assert resolved.json()["staff_note"] == "Refund issued"
    finally:
        if prev_staff_key is None:
            os.environ.pop("SUPPORT_STAFF_KEY", None)
        else:
            os.environ["SUPPORT_STAFF_KEY"] = prev_staff_key
        get_settings.cache_clear()


def test_roman_urdu_english_switching_and_observability_report(api_client):
    h1 = _register(api_client, "Zainab Lang", "zainab.lang@example.pk", area="Clifton")

    # 1. Pure Roman Urdu query
    ru_plumber = api_client.post(
        "/api/chat",
        headers=h1,
        json={"conversation_id": "lang-sess-1", "message": "Mujhe plumber chahiye."},
    )
    assert ru_plumber.status_code == 200
    assert "X-Process-Time-Ms" in ru_plumber.headers
    assert ru_plumber.json()["preferred_language"] == "Roman Urdu"
    assert "Plumber" in ru_plumber.json()["reply"]

    # 2. Mixed Roman Urdu + English booking status query
    ru_status = api_client.post(
        "/api/chat",
        headers=h1,
        json={"conversation_id": "lang-sess-1", "message": "Meri booking ka status kya hai?"},
    )
    assert ru_status.status_code == 200
    assert ru_status.json()["preferred_language"] in ("Roman Urdu", "Mixed")

    # 2. Switch to English in same conversation
    en_req = api_client.post(
        "/api/chat",
        headers=h1,
        json={"conversation_id": "lang-sess-1", "message": "I need an electrician near Gulshan."},
    )
    assert en_req.status_code == 200
    assert en_req.json()["preferred_language"] == "English"
    assert en_req.json()["preferred_area"] == "Gulshan-e-Iqbal"
    assert "Electrician" in en_req.json()["reply"]

    # 3. Verify observability report & monitoring summary
    obs = api_client.get("/api/observability/report", headers=h1)
    assert obs.status_code == 200
    obs_data = obs.json()
    assert obs_data["total_agent_requests"] >= 2
    for row in obs_data["scenarios"]:
        assert row["avg_latency_ms"] >= 0.0
        # Fallback mode must never report fabricated 0.0 LLM cost
        assert row["estimated_cost_usd"] is None

    mon = api_client.get("/api/monitoring/summary", headers=h1)
    assert mon.status_code == 200
    assert mon.json()["total_events"] >= 2


def test_cost_estimator_never_fabricates_missing_usage():
    # Missing usage -> None (never 0.0)
    cost_none, status_none = estimate_model_cost_usd("openai/gpt-oss-20b", None, None, fallback_used=False)
    assert cost_none is None
    assert status_none == "unavailable_no_usage"

    # Unknown model pricing -> None
    cost_unk, status_unk = estimate_model_cost_usd("custom-unknown-model", 100, 50, fallback_used=False)
    assert cost_unk is None
    assert status_unk == "unavailable_no_pricing"

    # Known model + real token counts -> positive estimate
    cost_ok, status_ok = estimate_model_cost_usd("openai/gpt-oss-20b", 1000, 500, fallback_used=False)
    assert cost_ok is not None and cost_ok > 0
    assert status_ok == "estimated"


def test_end_to_end_roman_urdu_examples_and_language_selector(api_client):
    import re

    h1 = _register(api_client, "Bilal Roman", "bilal.ru@example.pk", area="DHA")
    urdu_script_re = re.compile(r"[\u0600-\u06FF]")

    # 1. English example
    r_en = api_client.post(
        "/api/chat",
        headers=h1,
        json={"conversation_id": "ru-e2e-1", "message": "I need an electrician in Gulshan."},
    )
    assert r_en.status_code == 200
    assert r_en.json()["preferred_language"] == "English"
    assert r_en.json()["preferred_area"] == "Gulshan-e-Iqbal"
    assert "Electrician" in r_en.json()["reply"]

    # 2. Roman Urdu provider search
    r_ru_elec = api_client.post(
        "/api/chat",
        headers=h1,
        json={"conversation_id": "ru-e2e-2", "message": "Mujhe Gulshan mein electrician chahiye."},
    )
    assert r_ru_elec.status_code == 200
    assert r_ru_elec.json()["preferred_language"] == "Roman Urdu"
    assert r_ru_elec.json()["preferred_area"] == "Gulshan-e-Iqbal"
    assert "Electrician" in r_ru_elec.json()["reply"]
    assert "yeh hain" in r_ru_elec.json()["reply"]
    assert not urdu_script_re.search(r_ru_elec.json()["reply"])

    # 3. Roman Urdu appointment request
    r_ru_appt = api_client.post(
        "/api/chat",
        headers=h1,
        json={"conversation_id": "ru-e2e-2", "message": "Kal ke liye appointment book kar dein."},
    )
    assert r_ru_appt.status_code == 200
    assert r_ru_appt.json()["preferred_language"] in ("Roman Urdu", "Mixed")
    assert "health_agent" in str(r_ru_appt.json()) or "Healthcare" in r_ru_appt.json()["reply"]
    assert not urdu_script_re.search(r_ru_appt.json()["reply"])

    # 4. Roman Urdu booking cancellation without ID
    r_ru_cancel = api_client.post(
        "/api/chat",
        headers=h1,
        json={"conversation_id": "ru-e2e-2", "message": "Meri booking cancel karni hai."},
    )
    assert r_ru_cancel.status_code == 200
    assert "booking" in r_ru_cancel.json()["reply"].lower()
    assert not urdu_script_re.search(r_ru_cancel.json()["reply"])

    # 5. Roman Urdu policy FAQ (grounded)
    r_ru_policy = api_client.post(
        "/api/chat",
        headers=h1,
        json={"conversation_id": "ru-e2e-2", "message": "Aapki service ki policy kya hai?"},
    )
    assert r_ru_policy.status_code == 200
    assert "Sahulat ki Help Centre policy ke mutabiq" in r_ru_policy.json()["reply"]
    assert not urdu_script_re.search(r_ru_policy.json()["reply"])

    # 6. Explicit UI language selector override (Roman Urdu on English text, then switch back to English)
    r_override_ru = api_client.post(
        "/api/chat",
        headers=h1,
        json={
            "conversation_id": "ru-e2e-3",
            "message": "Find a plumber",
            "preferred_language": "Roman Urdu",
        },
    )
    assert r_override_ru.status_code == 200
    assert r_override_ru.json()["preferred_language"] == "Roman Urdu"
    assert "yeh hain" in r_override_ru.json()["reply"]

    r_override_en = api_client.post(
        "/api/chat",
        headers=h1,
        json={
            "conversation_id": "ru-e2e-3",
            "message": "Find a plumber",
            "preferred_language": "English",
        },
    )
    assert r_override_en.status_code == 200
    assert r_override_en.json()["preferred_language"] == "English"
    assert "Here are verified Home Services providers" in r_override_en.json()["reply"]
