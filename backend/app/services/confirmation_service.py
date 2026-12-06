"""Server-side confirmation gate for bookings and simulated wallet payments."""

import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.models import Booking, Conversation, Customer, PendingConfirmation, Provider
from app.tools.booking_tools import create_booking
from app.tools.provider_tools import check_availability
from app.tools.wallet_tools import charge_wallet, check_wallet_balance


def _ensure_conversation(db: Session, conversation_id: str, customer_id: str | None = None) -> None:
    conv = db.scalar(select(Conversation).where(Conversation.conversation_id == conversation_id))
    if not conv:
        db.add(Conversation(conversation_id=conversation_id, customer_id=customer_id))
        db.flush()


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def create_pending_booking_confirmation(
    db: Session,
    conversation_id: str,
    customer_id: str,
    provider_id: str,
    date: str,
    slot: str,
    area: str,
    quoted_price_pkr: int | None = None,
) -> dict[str, Any]:
    """Validate slot availability and store a PendingConfirmation record in SQLite."""
    customer = db.scalar(select(Customer).where(Customer.customer_id == customer_id.strip()))
    if not customer:
        return {"success": False, "error": f"Customer '{customer_id}' not found."}

    provider = db.scalar(select(Provider).where(Provider.provider_id == provider_id.strip()))
    if not provider:
        return {"success": False, "error": f"Provider '{provider_id}' not found."}

    avail = check_availability(db, provider_id=provider_id, date=date, slot=slot)
    if not avail.get("requested_available"):
        return {
            "success": False,
            "error": f"Slot {date} {slot} is not available for {provider.provider_name} ({provider_id}).",
            "available_slots": avail.get("available_slots", [])[:5],
        }

    areas = [a.strip().lower() for a in provider.areas_served.split(";") if a.strip()]
    if area.strip().lower() not in areas:
        return {
            "success": False,
            "error": f"{provider.provider_name} serves {provider.areas_served}, not '{area}'.",
        }

    _ensure_conversation(db, conversation_id, customer_id)

    price = quoted_price_pkr if quoted_price_pkr is not None else provider.service.min_price_pkr
    payload = {
        "customer_id": customer_id.strip(),
        "provider_id": provider.provider_id,
        "provider_name": provider.provider_name,
        "service_id": provider.service_id,
        "service_name": provider.service.service_name,
        "date": date.strip(),
        "slot": slot.strip(),
        "area": area.strip(),
        "quoted_price_pkr": price,
    }
    raw_key = f"booking:{conversation_id}:{customer_id}:{provider.provider_id}:{date}:{slot}"
    idem_key = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()[:40]

    existing = db.scalar(
        select(PendingConfirmation).where(
            PendingConfirmation.idempotency_key == idem_key,
            PendingConfirmation.status == "pending",
        )
    )
    if existing:
        return {
            "success": True,
            "confirmation_id": existing.confirmation_id,
            "action_type": existing.action_type,
            "summary": json.loads(existing.payload_json),
            "already_pending": True,
        }

    if db.scalar(select(PendingConfirmation).where(PendingConfirmation.idempotency_key == idem_key)):
        idem_key = f"{idem_key[:30]}-{uuid4().hex[:8]}"

    ttl = get_settings().confirmation_ttl_minutes
    conf_id = f"CONF-{uuid4().hex[:8].upper()}"
    record = PendingConfirmation(
        confirmation_id=conf_id,
        conversation_id=conversation_id,
        customer_id=customer_id.strip(),
        action_type="create_booking",
        payload_json=json.dumps(payload),
        idempotency_key=idem_key,
        status="pending",
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=ttl),
    )
    db.add(record)
    db.commit()
    return {
        "success": True,
        "confirmation_id": conf_id,
        "action_type": "create_booking",
        "summary": payload,
        "already_pending": False,
    }


def create_pending_payment_confirmation(
    db: Session,
    conversation_id: str,
    customer_id: str,
    amount_pkr: int,
    booking_id: str | None = None,
    description: str = "Simulated Sahulat Wallet payment",
) -> dict[str, Any]:
    """Validate wallet balance and session limit, then store a PendingConfirmation for payment."""
    if amount_pkr <= 0:
        return {"success": False, "error": "Payment amount must be greater than PKR 0."}

    cid = customer_id.strip()
    wallet_info = check_wallet_balance(db, cid, conversation_id=conversation_id)
    if not wallet_info["found"]:
        return {"success": False, "error": wallet_info["error"]}

    if amount_pkr > wallet_info["remaining_session_limit_pkr"]:
        return {
            "success": False,
            "error": (
                f"PKR {amount_pkr} exceeds remaining session spending limit "
                f"(PKR {wallet_info['remaining_session_limit_pkr']} remaining of PKR {wallet_info['session_limit_pkr']})."
            ),
        }

    if amount_pkr > wallet_info["balance_pkr"]:
        return {
            "success": False,
            "error": (
                f"Insufficient wallet balance: PKR {wallet_info['balance_pkr']} available, "
                f"PKR {amount_pkr} requested."
            ),
        }

    bid = booking_id.strip() if booking_id else None
    if bid:
        booking = db.scalar(select(Booking).where(Booking.booking_id == bid))
        if not booking:
            return {"success": False, "error": f"Booking '{bid}' not found."}
        if booking.customer_id != cid:
            return {"success": False, "error": "Booking does not belong to this customer."}
        if booking.status == "Cancelled":
            return {"success": False, "error": f"Cannot pay for cancelled booking '{bid}'."}

    _ensure_conversation(db, conversation_id, cid)

    payload = {
        "customer_id": cid,
        "wallet_id": wallet_info["wallet_id"],
        "booking_id": bid,
        "amount_pkr": amount_pkr,
        "current_balance_pkr": wallet_info["balance_pkr"],
        "balance_after_pkr": wallet_info["balance_pkr"] - amount_pkr,
        "description": description,
    }
    raw_key = f"payment:{conversation_id}:{cid}:{bid or 'direct'}:{amount_pkr}"
    idem_key = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()[:40]

    existing = db.scalar(
        select(PendingConfirmation).where(
            PendingConfirmation.idempotency_key == idem_key,
            PendingConfirmation.status == "pending",
        )
    )
    if existing:
        return {
            "success": True,
            "confirmation_id": existing.confirmation_id,
            "action_type": existing.action_type,
            "summary": json.loads(existing.payload_json),
            "already_pending": True,
        }

    if db.scalar(select(PendingConfirmation).where(PendingConfirmation.idempotency_key == idem_key)):
        idem_key = f"{idem_key[:30]}-{uuid4().hex[:8]}"

    ttl = get_settings().confirmation_ttl_minutes
    conf_id = f"CONF-{uuid4().hex[:8].upper()}"
    record = PendingConfirmation(
        confirmation_id=conf_id,
        conversation_id=conversation_id,
        customer_id=cid,
        action_type="charge_wallet",
        payload_json=json.dumps(payload),
        idempotency_key=idem_key,
        status="pending",
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=ttl),
    )
    db.add(record)
    db.commit()
    return {
        "success": True,
        "confirmation_id": conf_id,
        "action_type": "charge_wallet",
        "summary": payload,
        "already_pending": False,
    }


def confirm_pending_action(
    db: Session,
    confirmation_id: str,
    customer_id: str | None = None,
) -> dict[str, Any]:
    """
    Validate and execute a pending booking or wallet charge server-side.

    Prevents duplicate execution, expired confirmations, and cross-customer authorization.
    """
    cid_filter = customer_id.strip() if customer_id else None
    record = db.scalar(
        select(PendingConfirmation).where(PendingConfirmation.confirmation_id == confirmation_id.strip())
    )
    if not record:
        return {"success": False, "error": f"Confirmation '{confirmation_id}' not found."}

    if cid_filter and record.customer_id != cid_filter:
        return {"success": False, "error": "Unauthorized: confirmation belongs to a different customer."}

    if record.status != "pending":
        return {
            "success": False,
            "error": f"Confirmation '{record.confirmation_id}' is already '{record.status}' and cannot be executed again.",
        }

    now = datetime.now(timezone.utc)
    if _as_utc(record.expires_at) < now:
        record.status = "expired"
        db.commit()
        return {"success": False, "error": f"Confirmation '{record.confirmation_id}' has expired."}

    payload = json.loads(record.payload_json)
    if record.action_type == "create_booking":
        res = create_booking(
            db=db,
            customer_id=payload["customer_id"],
            provider_id=payload["provider_id"],
            date=payload["date"],
            slot=payload["slot"],
            area=payload["area"],
            quoted_price_pkr=payload.get("quoted_price_pkr"),
        )
    elif record.action_type == "charge_wallet":
        res = charge_wallet(
            db=db,
            customer_id=payload["customer_id"],
            amount_pkr=int(payload["amount_pkr"]),
            booking_id=payload.get("booking_id"),
            conversation_id=record.conversation_id,
            idempotency_key=f"conf:{record.confirmation_id}",
            description=payload.get("description", "Confirmed Sahulat Wallet payment"),
        )
    else:
        return {"success": False, "error": f"Unsupported confirmation action '{record.action_type}'."}

    if not res.get("success"):
        return res

    record.status = "confirmed"
    record.confirmed_at = now
    record.result_json = json.dumps(res)
    db.commit()
    db.refresh(record)

    return {
        "success": True,
        "confirmation_id": record.confirmation_id,
        "action_type": record.action_type,
        "status": record.status,
        "result": res,
    }
