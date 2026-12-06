"""Task 2 tests: FastAPI health endpoint, SQLite table creation, and PII log redaction."""

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

from app.core.logging_config import redact_dict, redact_sensitive_text
from app.database.session import Base, get_db, init_db
from app.main import app


def test_health_endpoint_and_tables(tmp_path):
    """Verify /health returns 200, creates all expected tables, and reports llm_mode."""
    db_path = tmp_path / "test_foundation.db"
    test_engine = create_engine(
        f"sqlite:///{db_path.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    TestingSessionLocal = sessionmaker(
        bind=test_engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    init_db(target_engine=test_engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            resp = client.get("/health")
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database_connected"] is True
    assert body["llm_mode"] in ("groq", "fallback")
    assert set(body["table_counts"].keys()) >= {
        "customers",
        "services",
        "providers",
        "provider_availability",
        "bookings",
        "payments",
        "reviews",
        "conversations",
        "pending_confirmations",
        "wallet_accounts",
    }

    table_names = set(inspect(test_engine).get_table_names())
    expected = {
        "customers",
        "services",
        "providers",
        "provider_availability",
        "bookings",
        "payments",
        "reviews",
        "conversations",
        "messages",
        "pending_confirmations",
        "wallet_accounts",
        "transactions",
        "agent_traces",
    }
    assert expected.issubset(table_names)
    Base.metadata.drop_all(bind=test_engine)


def test_pii_and_secret_redaction():
    """Verify emails, Pakistani mobile numbers, and Groq keys are stripped from logs."""
    sample = "User test.user@example.pk phone 0300-1234567 key gsk_abcdefghijklmnop"
    redacted = redact_sensitive_text(sample)
    assert "test.user@example.pk" not in redacted
    assert "0300-1234567" not in redacted
    assert "gsk_abcdefghijklmnop" not in redacted

    d = redact_dict({"email": "a@b.pk", "groq_api_key": "secret123", "area": "DHA"})
    assert d["email"] == "[REDACTED]"
    assert d["groq_api_key"] == "[REDACTED]"
    assert d["area"] == "DHA"
