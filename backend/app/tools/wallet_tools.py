"""Database-backed tools for simulated PKR wallet operations and spending limit checks."""

from typing import Any
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.models import Booking, Customer, Transaction, WalletAccount


def get_or_create_wallet(db: Session, customer_id: str) -> WalletAccount | None:
    """Fetch a customer's simulated wallet or create one with default limits if customer exists."""
    cid = customer_id.strip()
    customer = db.scalar(select(Customer).where(Customer.customer_id == cid))
    if not customer:
        return None

    wallet = db.scalar(select(WalletAccount).where(WalletAccount.customer_id == cid))
    if wallet:
        return wallet

    settings = get_settings()
    wallet = WalletAccount(
        wallet_id=f"WALLET-{cid}",
        customer_id=cid,
        balance_pkr=settings.default_wallet_balance_pkr,
        session_limit_pkr=settings.session_spending_limit_pkr,
    )
    db.add(wallet)
    db.commit()
    db.refresh(wallet)
    return wallet


def get_session_spent_pkr(db: Session, customer_id: str, conversation_id: str | None) -> int:
    """Compute total simulated PKR debited in a given conversation session."""
    if not conversation_id:
        return 0
    total = db.scalar(
        select(func.coalesce(func.sum(Transaction.amount_pkr), 0)).where(
            Transaction.customer_id == customer_id.strip(),
            Transaction.conversation_id == conversation_id,
            Transaction.tx_type == "debit",
            Transaction.status == "completed",
        )
    )
    return int(total or 0)


def check_wallet_balance(
    db: Session,
    customer_id: str,
    conversation_id: str | None = None,
) -> dict[str, Any]:
    """Return simulated wallet balance, session limit, and remaining session allowance."""
    wallet = get_or_create_wallet(db, customer_id)
    if not wallet:
        return {"found": False, "error": f"Customer '{customer_id}' not found."}

    spent = get_session_spent_pkr(db, wallet.customer_id, conversation_id)
    remaining_limit = max(0, wallet.session_limit_pkr - spent)
    return {
        "found": True,
        "wallet_id": wallet.wallet_id,
        "customer_id": wallet.customer_id,
        "balance_pkr": wallet.balance_pkr,
        "session_limit_pkr": wallet.session_limit_pkr,
        "session_spent_pkr": spent,
        "remaining_session_limit_pkr": remaining_limit,
    }


def get_wallet_transactions(
    db: Session,
    customer_id: str | None = None,
    booking_id: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Retrieve simulated wallet ledger transactions ordered newest first."""
    stmt = select(Transaction).order_by(Transaction.created_at.desc(), Transaction.transaction_id.desc())
    if customer_id:
        stmt = stmt.where(Transaction.customer_id == customer_id.strip())
    if booking_id:
        stmt = stmt.where(Transaction.booking_id == booking_id.strip())
    rows = db.scalars(stmt.limit(limit)).all()
    return [
        {
            "transaction_id": tx.transaction_id,
            "wallet_id": tx.wallet_id,
            "customer_id": tx.customer_id,
            "booking_id": tx.booking_id,
            "conversation_id": tx.conversation_id,
            "tx_type": tx.tx_type,
            "amount_pkr": tx.amount_pkr,
            "balance_after_pkr": tx.balance_after_pkr,
            "status": tx.status,
            "description": tx.description,
            "created_at": tx.created_at.isoformat() if tx.created_at else None,
        }
        for tx in rows
    ]


def charge_wallet(
    db: Session,
    customer_id: str,
    amount_pkr: int,
    booking_id: str | None = None,
    conversation_id: str | None = None,
    idempotency_key: str | None = None,
    description: str = "Simulated Sahulat Wallet payment",
) -> dict[str, Any]:
    """
    Atomically debit simulated PKR from a customer's wallet.

    Enforces positive amount, idempotency, single payment per booking,
    available balance, and per-session spending limit inside an atomic transaction.
    """
    if amount_pkr <= 0:
        return {"success": False, "error": "Payment amount must be greater than PKR 0."}

    cid = customer_id.strip()
    idem_key = idempotency_key or f"tx-{uuid4().hex[:12]}"

    # Idempotency check
    existing_tx = db.scalar(select(Transaction).where(Transaction.idempotency_key == idem_key))
    if existing_tx:
        return {
            "success": False,
            "error": "Duplicate payment request blocked by idempotency key.",
            "existing_transaction_id": existing_tx.transaction_id,
        }

    wallet = get_or_create_wallet(db, cid)
    if not wallet:
        return {"success": False, "error": f"Customer '{cid}' not found."}

    if booking_id:
        bid = booking_id.strip()
        booking = db.scalar(select(Booking).where(Booking.booking_id == bid))
        if not booking:
            return {"success": False, "error": f"Booking '{bid}' not found."}
        if booking.customer_id != cid:
            return {"success": False, "error": "Booking belongs to a different customer."}
        if booking.status == "Cancelled":
            return {"success": False, "error": f"Cannot pay for cancelled booking '{bid}'."}
        already_paid = db.scalar(
            select(Transaction).where(
                Transaction.booking_id == bid,
                Transaction.tx_type == "debit",
                Transaction.status == "completed",
            )
        )
        if already_paid:
            return {
                "success": False,
                "error": f"Booking '{bid}' has already been paid (transaction {already_paid.transaction_id}).",
            }
    else:
        bid = None

    spent_in_session = get_session_spent_pkr(db, cid, conversation_id)
    if spent_in_session + amount_pkr > wallet.session_limit_pkr:
        return {
            "success": False,
            "error": (
                f"Payment of PKR {amount_pkr} exceeds session spending limit "
                f"(spent PKR {spent_in_session} / limit PKR {wallet.session_limit_pkr})."
            ),
        }

    if wallet.balance_pkr < amount_pkr:
        return {
            "success": False,
            "error": (
                f"Insufficient wallet balance: PKR {wallet.balance_pkr} available, "
                f"PKR {amount_pkr} required."
            ),
        }

    new_balance = wallet.balance_pkr - amount_pkr
    tx_id = f"TX-{uuid4().hex[:10].upper()}"
    tx = Transaction(
        transaction_id=tx_id,
        wallet_id=wallet.wallet_id,
        customer_id=cid,
        booking_id=bid,
        conversation_id=conversation_id,
        tx_type="debit",
        amount_pkr=amount_pkr,
        balance_after_pkr=new_balance,
        status="completed",
        idempotency_key=idem_key,
        description=description,
    )

    try:
        wallet.balance_pkr = new_balance
        db.add(tx)
        db.commit()
        db.refresh(tx)
        db.refresh(wallet)
    except IntegrityError:
        db.rollback()
        return {"success": False, "error": "Transaction conflict detected; wallet not charged."}

    return {
        "success": True,
        "transaction": {
            "transaction_id": tx.transaction_id,
            "wallet_id": tx.wallet_id,
            "customer_id": tx.customer_id,
            "booking_id": tx.booking_id,
            "amount_pkr": tx.amount_pkr,
            "balance_after_pkr": tx.balance_after_pkr,
            "status": tx.status,
            "description": tx.description,
        },
    }
