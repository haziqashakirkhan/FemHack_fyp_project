"""Task 4 tests: provider search, availability checking, booking lifecycle, and booking history."""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.database.loader import ingest_clean_dataset
from app.database.session import init_db
from app.tools.booking_tools import cancel_booking, create_booking, get_booking_history
from app.tools.provider_tools import (
    check_availability,
    get_provider_details,
    list_services,
    search_providers,
)


@pytest.fixture()
def seeded_db(tmp_path):
    """Create an isolated temp SQLite database seeded with clean Sahulat datasets."""
    db_file = tmp_path / "tools_test.db"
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


def test_search_providers_and_details(seeded_db):
    """Verify service listing, provider filtering, exact area matching, and reviews."""
    services = list_services(seeded_db, category="Health")
    assert len(services) == 4
    assert {s["service_name"] for s in services} == {
        "GP Consultation",
        "Lab Test at Home",
        "Physiotherapy Session",
        "Dental Check-up",
    }

    dha_home = search_providers(
        seeded_db,
        category="Home Services",
        area="DHA",
        verified_only=True,
        limit=10,
    )
    assert len(dha_home) > 0
    for p in dha_home:
        assert p["category"] == "Home Services"
        assert "DHA" in p["areas_served"]
        assert p["verified"] is True
        assert p["min_price_pkr"] < p["max_price_pkr"]

    # Ensure 'Nazimabad' does not falsely match 'North Nazimabad' only providers
    naz_results = search_providers(seeded_db, area="Nazimabad", limit=50)
    for p in naz_results:
        assert "Nazimabad" in p["areas_served"]

    # Search by provider name
    mahnoor = search_providers(seeded_db, query="Mahnoor Javed", limit=5)
    assert any(p["provider_id"] == "P0001" for p in mahnoor)

    details = get_provider_details(seeded_db, "P0001")
    assert details is not None
    assert details["provider_name"] == "Mahnoor Javed"
    assert details["service_name"] == "Deep Cleaning"
    assert isinstance(details["recent_reviews"], list)


def test_check_availability_real_and_invalid_slots(seeded_db):
    """Verify availability returns real open slots and rejects fabricated slots."""
    avail = check_availability(seeded_db, "P0001")
    assert avail["found"] is True
    assert len(avail["available_slots"]) > 0
    first_slot = avail["available_slots"][0]

    exact = check_availability(seeded_db, "P0001", date=first_slot["date"], slot=first_slot["slot"])
    assert exact["requested_available"] is True

    fake = check_availability(seeded_db, "P0001", date="2026-12-06", slot="23:45")
    assert fake["requested_available"] is False

    missing = check_availability(seeded_db, "P9999")
    assert missing["found"] is False


def test_create_cancel_and_history_lifecycle(seeded_db):
    """Verify booking creation, duplicate slot blocking, cancellation release, and historical safety."""
    providers = search_providers(seeded_db, category="Home Services", area="DHA", limit=1)
    assert providers
    prov = providers[0]
    pid = prov["provider_id"]

    avail = check_availability(seeded_db, pid)
    slot_info = avail["available_slots"][0]
    target_date, target_slot = slot_info["date"], slot_info["slot"]

    # Out-of-area booking must fail
    bad_area = create_booking(
        seeded_db,
        customer_id="C00001",
        provider_id=pid,
        date=target_date,
        slot=target_slot,
        area="NonExistentTown",
    )
    assert bad_area["success"] is False

    # Out-of-range price must fail
    bad_price = create_booking(
        seeded_db,
        customer_id="C00001",
        provider_id=pid,
        date=target_date,
        slot=target_slot,
        area="DHA",
        quoted_price_pkr=1,
    )
    assert bad_price["success"] is False

    # Valid booking succeeds
    created = create_booking(
        seeded_db,
        customer_id="C00001",
        provider_id=pid,
        date=target_date,
        slot=target_slot,
        area="DHA",
        quoted_price_pkr=prov["min_price_pkr"],
    )
    assert created["success"] is True
    booking_id = created["booking"]["booking_id"]
    assert created["booking"]["is_historical"] is False
    assert created["booking"]["status"] == "Confirmed"

    # Duplicate booking on same slot must be blocked
    dup = create_booking(
        seeded_db,
        customer_id="C00002",
        provider_id=pid,
        date=target_date,
        slot=target_slot,
        area="DHA",
    )
    assert dup["success"] is False

    # Check slot is now unavailable
    after_book = check_availability(seeded_db, pid, date=target_date, slot=target_slot)
    assert after_book["requested_available"] is False

    # Booking history shows both historical and live bookings
    live_only = get_booking_history(seeded_db, customer_id="C00001", include_historical=False)
    assert any(b["booking_id"] == booking_id for b in live_only)

    hist_only = get_booking_history(seeded_db, booking_id="B000004")
    assert len(hist_only) == 1
    assert hist_only[0]["is_historical"] is True

    # Historical booking cannot be cancelled/overwritten
    hist_cancel = cancel_booking(seeded_db, "B000004", reason="Test")
    assert hist_cancel["success"] is False

    # Live booking cancellation releases the slot
    cancelled = cancel_booking(seeded_db, booking_id, customer_id="C00001", reason="Schedule changed")
    assert cancelled["success"] is True
    assert cancelled["status"] == "Cancelled"
    assert cancelled["slot_released"] is True

    reopened = check_availability(seeded_db, pid, date=target_date, slot=target_slot)
    assert reopened["requested_available"] is True
