"""Task 8 tests: simulated wallet, spending limits, confirmation gates, and duplicate prevention."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.agents.orchestrator import ConciergeOrchestrator
from app.core.config import get_settings
from app.database.loader import ingest_clean_dataset
from app.database.models import Booking, PendingConfirmation, Transaction
from app.database.session import init_db
from app.services.confirmation_service import (
    confirm_pending_action,
    create_pending_booking_confirmation,
    create_pending_payment_confirmation,
)
from app.services.llm_client import LLMClient
from app.tools.booking_tools import cancel_booking
from app.tools.provider_tools import check_availability, search_providers
from app.tools.wallet_tools import charge_wallet, check_wallet_balance, get_wallet_transactions


@pytest.fixture()
def seeded_db(tmp_path):
    db_file = tmp_path / "wallet_guardrails_test.db"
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


def test_booking_confirmation_and_duplicate_prevention(seeded_db):
    """Verify bookings only commit on server-side confirmation and cannot be confirmed twice."""
    prov = search_providers(seeded_db, category="Home Services", area="DHA", verified_only=True, limit=1)[0]
    slot = check_availability(seeded_db, prov["provider_id"])["available_slots"][0]

    prep = create_pending_booking_confirmation(
        seeded_db,
        conversation_id="conv-guard-1",
        customer_id="C00001",
        provider_id=prov["provider_id"],
        date=slot["date"],
        slot=slot["slot"],
        area="DHA",
    )
    assert prep["success"] is True
    conf_id = prep["confirmation_id"]

    # Wrong customer cannot confirm
    wrong_cust = confirm_pending_action(seeded_db, conf_id, customer_id="C00002")
    assert wrong_cust["success"] is False
    assert "unauthorized" in wrong_cust["error"].lower()

    # Valid confirmation commits the booking
    confirmed = confirm_pending_action(seeded_db, conf_id, customer_id="C00001")
    assert confirmed["success"] is True
    booking_id = confirmed["result"]["booking"]["booking_id"]
    assert seeded_db.scalar(select(Booking).where(Booking.booking_id == booking_id)) is not None

    # Second confirmation on same ID must be rejected
    dup_confirm = confirm_pending_action(seeded_db, conf_id, customer_id="C00001")
    assert dup_confirm["success"] is False
    assert "already 'confirmed'" in dup_confirm["error"].lower()


def test_wallet_payment_confirmation_limits_and_duplicates(seeded_db):
    """Verify wallet balance checks, session spending limit enforcement, and atomic deduction."""
    bal = check_wallet_balance(seeded_db, "C00001", conversation_id="conv-pay-1")
    assert bal["found"] is True
    assert bal["balance_pkr"] == 20000
    assert bal["session_limit_pkr"] == 15000

    # Book a real live service first
    prov = search_providers(seeded_db, category="Home Services", area="DHA", limit=1)[0]
    slot = check_availability(seeded_db, prov["provider_id"])["available_slots"][0]
    b_prep = create_pending_booking_confirmation(
        seeded_db, "conv-pay-1", "C00001", prov["provider_id"], slot["date"], slot["slot"], "DHA"
    )
    b_res = confirm_pending_action(seeded_db, b_prep["confirmation_id"], customer_id="C00001")
    booking_id = b_res["result"]["booking"]["booking_id"]

    # Prepare wallet payment -> balance must NOT change yet
    p_prep = create_pending_payment_confirmation(
        seeded_db,
        conversation_id="conv-pay-1",
        customer_id="C00001",
        amount_pkr=3000,
        booking_id=booking_id,
    )
    assert p_prep["success"] is True
    assert check_wallet_balance(seeded_db, "C00001")["balance_pkr"] == 20000

    # Confirm payment -> deducts balance and saves transaction
    p_conf = confirm_pending_action(seeded_db, p_prep["confirmation_id"], customer_id="C00001")
    assert p_conf["success"] is True
    assert p_conf["result"]["transaction"]["balance_after_pkr"] == 17000
    assert check_wallet_balance(seeded_db, "C00001", "conv-pay-1")["session_spent_pkr"] == 3000

    # Duplicate confirmation blocked
    assert confirm_pending_action(seeded_db, p_prep["confirmation_id"])["success"] is False

    # Paying for the same booking again must be rejected
    dup_booking_pay = charge_wallet(
        seeded_db, customer_id="C00001", amount_pkr=3000, booking_id=booking_id, conversation_id="conv-pay-1"
    )
    assert dup_booking_pay["success"] is False
    assert "already been paid" in dup_booking_pay["error"].lower()

    # Session spending limit enforcement (remaining is 15000 - 3000 = 12000)
    over_limit = create_pending_payment_confirmation(
        seeded_db, conversation_id="conv-pay-1", customer_id="C00001", amount_pkr=13000
    )
    assert over_limit["success"] is False
    assert "session spending limit" in over_limit["error"].lower()

    # Negative/zero amount rejected
    assert create_pending_payment_confirmation(seeded_db, "conv-pay-1", "C00001", 0)["success"] is False

    # Transactions list recorded cleanly
    txs = get_wallet_transactions(seeded_db, customer_id="C00001")
    assert len(txs) == 1
    assert txs[0]["amount_pkr"] == 3000


def test_expired_confirmation_and_cancelled_booking_payment_blocked(seeded_db):
    """Verify expired confirmations and payments for cancelled bookings are blocked server-side."""
    prov = search_providers(seeded_db, category="Home Services", area="DHA", limit=1)[0]
    slot = check_availability(seeded_db, prov["provider_id"])["available_slots"][0]

    prep = create_pending_booking_confirmation(
        seeded_db, "conv-exp-1", "C00001", prov["provider_id"], slot["date"], slot["slot"], "DHA"
    )
    conf = seeded_db.scalar(
        select(PendingConfirmation).where(PendingConfirmation.confirmation_id == prep["confirmation_id"])
    )
    conf.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    seeded_db.commit()

    res = confirm_pending_action(seeded_db, prep["confirmation_id"], customer_id="C00001")
    assert res["success"] is False
    assert "expired" in res["error"].lower()

    # Cancelled booking cannot be paid
    prep2 = create_pending_booking_confirmation(
        seeded_db, "conv-exp-2", "C00001", prov["provider_id"], slot["date"], slot["slot"], "DHA"
    )
    b2 = confirm_pending_action(seeded_db, prep2["confirmation_id"], customer_id="C00001")
    bid2 = b2["result"]["booking"]["booking_id"]
    cancel_booking(seeded_db, bid2, customer_id="C00001")
    pay_cancelled = create_pending_payment_confirmation(
        seeded_db, "conv-exp-2", "C00001", amount_pkr=1000, booking_id=bid2
    )
    assert pay_cancelled["success"] is False
    assert "cancelled" in pay_cancelled["error"].lower()


def test_orchestrator_wallet_never_deducts_without_confirmation(seeded_db):
    """Verify chat orchestrator prepares PendingConfirmation and never deducts wallet directly."""
    orch = ConciergeOrchestrator(db=seeded_db, llm_client=LLMClient(api_key=""))

    bal_res = orch.run("Check my wallet balance", customer_id="C00001", conversation_id="conv-w-orch")
    assert "PKR 20000" in bal_res["final_reply"]

    pay_res = orch.run("Pay PKR 2500 from my wallet", customer_id="C00001", conversation_id="conv-w-orch")
    assert len(pay_res["pending_confirmations"]) == 1
    assert check_wallet_balance(seeded_db, "C00001")["balance_pkr"] == 20000

    conf_id = pay_res["pending_confirmations"][0]["confirmation_id"]
    confirmed = confirm_pending_action(seeded_db, conf_id, customer_id="C00001")
    assert confirmed["success"] is True
    assert check_wallet_balance(seeded_db, "C00001")["balance_pkr"] == 17500
