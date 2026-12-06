"""Database-backed tools for creating, cancelling, and querying bookings."""

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.database.models import (
    Booking,
    Customer,
    Provider,
    ProviderAvailability,
    Service,
)
from app.tools.provider_tools import _area_matches


def _generate_booking_id() -> str:
    return f"BLIVE-{uuid4().hex[:8].upper()}"


def create_booking(
    db: Session,
    customer_id: str,
    provider_id: str,
    date: str,
    slot: str,
    area: str,
    quoted_price_pkr: int | None = None,
    channel: str = "AI Assistant",
) -> dict[str, Any]:
    """
    Create a persistent live booking in SQLite and lock the provider slot atomically.

    Never overwrites historical bookings and refuses unavailable or out-of-area slots.
    """
    cid = customer_id.strip()
    pid = provider_id.strip()
    target_date = date.strip()
    target_slot = slot.strip()
    target_area = area.strip()

    customer = db.scalar(select(Customer).where(Customer.customer_id == cid))
    if not customer:
        return {"success": False, "error": f"Customer '{cid}' not found."}

    provider = db.scalar(
        select(Provider).options(joinedload(Provider.service)).where(Provider.provider_id == pid)
    )
    if not provider:
        return {"success": False, "error": f"Provider '{pid}' not found."}

    if not _area_matches(provider.areas_served, target_area):
        return {
            "success": False,
            "error": f"Provider '{provider.provider_name}' does not serve '{target_area}'.",
        }

    service: Service | None = provider.service
    if service is None:
        return {"success": False, "error": f"Service '{provider.service_id}' not found."}

    price = quoted_price_pkr if quoted_price_pkr is not None else service.min_price_pkr
    if price < service.min_price_pkr or price > service.max_price_pkr:
        return {
            "success": False,
            "error": (
                f"Quoted price PKR {price} is outside service range "
                f"PKR {service.min_price_pkr}-{service.max_price_pkr}."
            ),
        }

    avail = db.scalar(
        select(ProviderAvailability).where(
            ProviderAvailability.provider_id == pid,
            ProviderAvailability.date == target_date,
            ProviderAvailability.slot == target_slot,
        )
    )
    if not avail or avail.is_booked:
        return {
            "success": False,
            "error": f"Slot {target_date} {target_slot} is not available for provider '{pid}'.",
        }

    existing_active = db.scalar(
        select(Booking).where(
            Booking.provider_id == pid,
            Booking.scheduled_for == target_date,
            Booking.scheduled_slot == target_slot,
            Booking.status != "Cancelled",
        )
    )
    if existing_active:
        return {
            "success": False,
            "error": f"Slot {target_date} {target_slot} already has an active booking.",
        }

    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    booking_id = _generate_booking_id()
    new_booking = Booking(
        booking_id=booking_id,
        customer_id=cid,
        provider_id=pid,
        service_id=service.service_id,
        area=target_area,
        booked_at=now_str,
        scheduled_for=target_date,
        scheduled_slot=target_slot,
        status="Confirmed",
        quoted_price_pkr=price,
        channel=channel,
        is_historical=False,
    )

    try:
        avail.is_booked = True
        db.add(new_booking)
        db.commit()
        db.refresh(new_booking)
    except IntegrityError:
        db.rollback()
        return {
            "success": False,
            "error": "Booking conflict detected while saving slot.",
        }

    return {
        "success": True,
        "booking": {
            "booking_id": new_booking.booking_id,
            "customer_id": new_booking.customer_id,
            "provider_id": new_booking.provider_id,
            "provider_name": provider.provider_name,
            "service_id": service.service_id,
            "service_name": service.service_name,
            "category": service.category,
            "area": new_booking.area,
            "scheduled_for": new_booking.scheduled_for,
            "scheduled_slot": new_booking.scheduled_slot,
            "status": new_booking.status,
            "quoted_price_pkr": new_booking.quoted_price_pkr,
            "booked_at": new_booking.booked_at,
            "is_historical": new_booking.is_historical,
        },
    }


def cancel_booking(
    db: Session,
    booking_id: str,
    customer_id: str | None = None,
    reason: str = "Cancelled by customer",
) -> dict[str, Any]:
    """
    Cancel a live booking and release its slot in provider_availability.

    Historical bookings imported from bookings.csv are strictly read-only.
    """
    bid = booking_id.strip()
    booking = db.scalar(select(Booking).where(Booking.booking_id == bid))
    if not booking:
        return {"success": False, "error": f"Booking '{bid}' not found."}

    if customer_id and booking.customer_id != customer_id.strip():
        return {"success": False, "error": "Booking does not belong to the specified customer."}

    if booking.is_historical:
        return {
            "success": False,
            "error": f"Historical booking '{bid}' is read-only and cannot be overwritten.",
        }

    if booking.status == "Cancelled":
        return {"success": False, "error": f"Booking '{bid}' is already cancelled."}

    if booking.status in ("Completed", "No-show"):
        return {
            "success": False,
            "error": f"Booking '{bid}' with status '{booking.status}' cannot be cancelled.",
        }

    booking.status = "Cancelled"
    booking.cancellation_reason = reason.strip() or "Cancelled by customer"

    if booking.scheduled_slot:
        avail = db.scalar(
            select(ProviderAvailability).where(
                ProviderAvailability.provider_id == booking.provider_id,
                ProviderAvailability.date == booking.scheduled_for,
                ProviderAvailability.slot == booking.scheduled_slot,
            )
        )
        if avail:
            avail.is_booked = False

    db.commit()
    db.refresh(booking)

    return {
        "success": True,
        "booking_id": booking.booking_id,
        "status": booking.status,
        "cancellation_reason": booking.cancellation_reason,
        "slot_released": bool(booking.scheduled_slot),
    }


def get_booking_history(
    db: Session,
    customer_id: str | None = None,
    booking_id: str | None = None,
    status: str | None = None,
    include_historical: bool = True,
    limit: int = 20,
) -> list[dict[str, Any]]:
    """Retrieve historical and live bookings with provider, service, payment, and review summaries."""
    stmt = (
        select(Booking)
        .options(
            joinedload(Booking.provider),
            joinedload(Booking.service),
            joinedload(Booking.customer),
            joinedload(Booking.payment),
            joinedload(Booking.review),
        )
        .order_by(Booking.booked_at.desc(), Booking.booking_id.desc())
    )

    if customer_id:
        stmt = stmt.where(Booking.customer_id == customer_id.strip())
    if booking_id:
        stmt = stmt.where(Booking.booking_id == booking_id.strip())
    if status:
        stmt = stmt.where(Booking.status == status.strip())
    if not include_historical:
        stmt = stmt.where(Booking.is_historical.is_(False))

    rows = db.scalars(stmt.limit(limit)).all()
    results: list[dict[str, Any]] = []
    for b in rows:
        results.append(
            {
                "booking_id": b.booking_id,
                "customer_id": b.customer_id,
                "customer_name": b.customer.full_name if b.customer else None,
                "provider_id": b.provider_id,
                "provider_name": b.provider.provider_name if b.provider else None,
                "service_id": b.service_id,
                "service_name": b.service.service_name if b.service else None,
                "category": b.service.category if b.service else None,
                "area": b.area,
                "booked_at": b.booked_at,
                "scheduled_for": b.scheduled_for,
                "scheduled_slot": b.scheduled_slot,
                "status": b.status,
                "quoted_price_pkr": b.quoted_price_pkr,
                "channel": b.channel,
                "is_historical": b.is_historical,
                "cancellation_reason": b.cancellation_reason,
                "payment": (
                    {
                        "payment_id": b.payment.payment_id,
                        "method": b.payment.method,
                        "amount_pkr": b.payment.amount_pkr,
                        "is_flagged_fraud": bool(b.payment.is_flagged_fraud),
                    }
                    if b.payment
                    else None
                ),
                "review": (
                    {
                        "review_id": b.review.review_id,
                        "rating": b.review.rating,
                        "comment": b.review.comment,
                    }
                    if b.review
                    else None
                ),
            }
        )
    return results
