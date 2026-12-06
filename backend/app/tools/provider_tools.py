"""Database-backed tools for service discovery, provider search, reviews, and slot availability."""

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.database.models import (
    Booking,
    Provider,
    ProviderAvailability,
    Review,
    Service,
)


def _areas_list(areas_served: str) -> list[str]:
    return [a.strip() for a in areas_served.split(";") if a.strip()]


def _area_matches(areas_served: str, target_area: str) -> bool:
    target = target_area.strip().lower()
    return any(a.lower() == target for a in _areas_list(areas_served))


def list_services(db: Session, category: str | None = None) -> list[dict[str, Any]]:
    """Return all services from services.csv/SQLite, optionally filtered by category."""
    stmt = select(Service).order_by(Service.service_id)
    if category:
        stmt = stmt.where(func.lower(Service.category) == category.strip().lower())
    services = db.scalars(stmt).all()
    return [
        {
            "service_id": s.service_id,
            "category": s.category,
            "service_name": s.service_name,
            "min_price_pkr": s.min_price_pkr,
            "max_price_pkr": s.max_price_pkr,
        }
        for s in services
    ]


def search_providers(
    db: Session,
    query: str | None = None,
    category: str | None = None,
    service_name: str | None = None,
    area: str | None = None,
    verified_only: bool = False,
    min_rating: float | None = None,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """
    Search real providers from SQLite by name, category, service, area, verification, or rating.

    Includes pricing from Service and review counts from Review/Booking.
    """
    stmt = select(Provider).options(joinedload(Provider.service))

    if category:
        stmt = stmt.where(func.lower(Provider.category) == category.strip().lower())
    if verified_only:
        stmt = stmt.where(Provider.verified.is_(True))
    if min_rating is not None:
        stmt = stmt.where(Provider.rating_avg >= min_rating)

    stmt = stmt.order_by(Provider.rating_avg.desc(), Provider.years_experience.desc())
    candidates = db.scalars(stmt).all()

    q_lower = query.strip().lower() if query and query.strip() else None
    srv_lower = service_name.strip().lower() if service_name and service_name.strip() else None

    matched: list[Provider] = []
    for p in candidates:
        svc_name = p.service.service_name if p.service else ""
        if area and not _area_matches(p.areas_served, area):
            continue
        if srv_lower and srv_lower not in svc_name.lower():
            continue
        if q_lower and not (
            q_lower in p.provider_name.lower()
            or q_lower in svc_name.lower()
            or q_lower in p.category.lower()
        ):
            continue
        matched.append(p)
        if len(matched) >= limit:
            break

    if not matched:
        return []

    provider_ids = [p.provider_id for p in matched]
    review_stats_rows = db.execute(
        select(
            Booking.provider_id,
            func.count(Review.review_id),
            func.avg(Review.rating),
        )
        .join(Review, Review.booking_id == Booking.booking_id)
        .where(Booking.provider_id.in_(provider_ids))
        .group_by(Booking.provider_id)
    ).all()
    review_stats = {
        pid: {"review_count": int(cnt), "review_avg": round(float(avg), 2)}
        for pid, cnt, avg in review_stats_rows
    }

    results: list[dict[str, Any]] = []
    for p in matched:
        stats = review_stats.get(p.provider_id, {"review_count": 0, "review_avg": None})
        results.append(
            {
                "provider_id": p.provider_id,
                "provider_name": p.provider_name,
                "service_id": p.service_id,
                "service_name": p.service.service_name if p.service else None,
                "category": p.category,
                "areas_served": _areas_list(p.areas_served),
                "rating_avg": p.rating_avg,
                "years_experience": p.years_experience,
                "verified": p.verified,
                "min_price_pkr": p.service.min_price_pkr if p.service else None,
                "max_price_pkr": p.service.max_price_pkr if p.service else None,
                "review_count": stats["review_count"],
                "historical_review_avg": stats["review_avg"],
            }
        )
    return results


def get_provider_details(db: Session, provider_id: str, review_limit: int = 5) -> dict[str, Any] | None:
    """Return full details, pricing, and recent actual reviews for one provider."""
    provider = db.scalar(
        select(Provider)
        .options(joinedload(Provider.service))
        .where(Provider.provider_id == provider_id.strip())
    )
    if not provider:
        return None

    reviews_rows = db.execute(
        select(Review.review_id, Review.rating, Review.comment, Review.reviewed_at)
        .join(Booking, Booking.booking_id == Review.booking_id)
        .where(Booking.provider_id == provider.provider_id)
        .order_by(Review.reviewed_at.desc())
        .limit(review_limit)
    ).all()

    return {
        "provider_id": provider.provider_id,
        "provider_name": provider.provider_name,
        "service_id": provider.service_id,
        "service_name": provider.service.service_name if provider.service else None,
        "category": provider.category,
        "areas_served": _areas_list(provider.areas_served),
        "rating_avg": provider.rating_avg,
        "years_experience": provider.years_experience,
        "verified": provider.verified,
        "joined_date": provider.joined_date,
        "min_price_pkr": provider.service.min_price_pkr if provider.service else None,
        "max_price_pkr": provider.service.max_price_pkr if provider.service else None,
        "recent_reviews": [
            {
                "review_id": r.review_id,
                "rating": r.rating,
                "comment": r.comment,
                "reviewed_at": r.reviewed_at,
            }
            for r in reviews_rows
        ],
    }


def check_availability(
    db: Session,
    provider_id: str,
    date: str | None = None,
    slot: str | None = None,
) -> dict[str, Any]:
    """
    Check real unbooked slots for a provider from provider_availability.

    Never invents slots. Returns available dates/slots and exact match status when date & slot given.
    """
    pid = provider_id.strip()
    provider = db.scalar(select(Provider).where(Provider.provider_id == pid))
    if not provider:
        return {
            "found": False,
            "provider_id": pid,
            "error": f"Provider '{pid}' not found.",
            "available_slots": [],
            "requested_available": False,
        }

    stmt = (
        select(ProviderAvailability)
        .where(
            ProviderAvailability.provider_id == pid,
            ProviderAvailability.is_booked.is_(False),
        )
        .order_by(ProviderAvailability.date, ProviderAvailability.slot)
    )
    if date:
        stmt = stmt.where(ProviderAvailability.date == date.strip())
    if slot:
        stmt = stmt.where(ProviderAvailability.slot == slot.strip())

    open_rows = db.scalars(stmt).all()
    available_slots = [{"date": r.date, "slot": r.slot} for r in open_rows]

    dates_map: dict[str, list[str]] = {}
    for r in open_rows:
        dates_map.setdefault(r.date, []).append(r.slot)

    requested_available = None
    if date and slot:
        requested_available = len(available_slots) > 0

    return {
        "found": True,
        "provider_id": provider.provider_id,
        "provider_name": provider.provider_name,
        "available_dates": sorted(dates_map.keys()),
        "slots_by_date": dates_map,
        "available_slots": available_slots,
        "requested_available": requested_available,
    }
