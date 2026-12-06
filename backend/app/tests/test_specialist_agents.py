"""Task 5 tests: independent verification of Home Services, Health Appointments, and Policy agents."""

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.agents.health_agent import HealthAppointmentsAgent
from app.agents.home_services import HomeServicesAgent
from app.agents.policy_agent import PolicySupportAgent
from app.core.config import get_settings
from app.database.loader import ingest_clean_dataset
from app.database.models import Booking, PendingConfirmation
from app.database.session import init_db
from app.services.llm_client import LLMClient
from app.tools.provider_tools import check_availability, search_providers


@pytest.fixture()
def seeded_db(tmp_path):
    """Create an isolated temp SQLite database seeded with clean Sahulat datasets."""
    db_file = tmp_path / "agents_test.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    init_db(target_engine=engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    with Session() as db:
        ingest_clean_dataset(db, get_settings().resolved_data_dir)
        yield db
    engine.dispose()


def test_home_services_agent_discovery_and_pending_booking(seeded_db):
    """Home agent discovers real providers and creates PendingConfirmation without committing Booking."""
    agent = HomeServicesAgent(llm_client=LLMClient(api_key=""))

    disc = agent.handle(seeded_db, "Find a verified plumber in DHA", customer_id="C00001")
    assert disc.agent_name == "home_services_agent"
    assert disc.llm_mode == "fallback"
    assert len(disc.data["providers"]) > 0
    assert "Plumber" in disc.reply

    # Pick real open slot and request booking -> must create PendingConfirmation only
    prov = disc.data["providers"][0]
    avail = check_availability(seeded_db, prov["provider_id"])
    slot = avail["available_slots"][0]

    bookings_before = seeded_db.scalar(select(func.count(Booking.booking_id)))
    prep = agent.handle(
        seeded_db,
        f"Book {prov['provider_id']} in DHA on {slot['date']} at {slot['slot']}",
        customer_id="C00001",
        conversation_id="conv-home-1",
    )
    bookings_after = seeded_db.scalar(select(func.count(Booking.booking_id)))

    assert bookings_before == bookings_after  # Never committed without confirmation
    assert prep.pending_confirmation is not None
    conf_id = prep.pending_confirmation["confirmation_id"]
    row = seeded_db.scalar(
        select(PendingConfirmation).where(PendingConfirmation.confirmation_id == conf_id)
    )
    assert row is not None
    assert row.status == "pending"


def test_health_agent_no_diagnosis_and_booking_prep(seeded_db):
    """Health agent refuses medical diagnosis and prepares pending appointments cleanly."""
    agent = HealthAppointmentsAgent(llm_client=LLMClient(api_key=""))

    diag = agent.handle(
        seeded_db,
        "Please diagnose my fever and tell me which antibiotic to take",
        preferred_area="DHA",
    )
    assert diag.agent_name == "health_agent"
    assert diag.data.get("diagnosis_refused") is True
    assert "cannot provide medical diagnoses" in diag.reply.lower()

    health_provs = search_providers(seeded_db, category="Health", service_name="GP Consultation", area="DHA", verified_only=True)
    assert health_provs
    prov = health_provs[0]
    slot = check_availability(seeded_db, prov["provider_id"])["available_slots"][0]

    prep = agent.handle(
        seeded_db,
        f"Book doctor appointment with {prov['provider_id']} in DHA on {slot['date']} at {slot['slot']}",
        customer_id="C00001",
        conversation_id="conv-health-1",
    )
    assert prep.pending_confirmation is not None
    assert prep.pending_confirmation["summary"]["service_name"] == "GP Consultation"


def test_policy_agent_grounded_and_missing_context():
    """Policy agent answers strictly from retrieved chunks and refuses to invent missing policy."""
    def fake_retriever(question: str, top_k: int = 3):
        if "cancel" in question.lower():
            return {
                "matches": [
                    {
                        "section": "Cancellations & rescheduling",
                        "content": "Free cancellation or reschedule up to 2 hours before the slot.",
                        "score": 0.9,
                    }
                ]
            }
        return {"matches": []}

    agent = PolicySupportAgent(llm_client=LLMClient(api_key=""), retriever=fake_retriever)

    ans = agent.handle("What is your cancellation policy?")
    assert ans.agent_name == "policy_agent"
    assert ans.llm_mode == "fallback"
    assert "2 hours" in ans.reply

    missing = agent.handle("Do you cover pet insurance?")
    assert "could not find information" in missing.reply.lower()
    assert missing.data["retrieved_sections"] == []
