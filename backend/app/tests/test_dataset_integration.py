"""Task 3 tests: dataset validation, idempotent SQLite ingestion, duplicates/missing handling, and relational queries."""

import json
import shutil
from pathlib import Path

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.database.loader import (
    ingest_clean_dataset,
    read_xlsx_rows,
    validate_clean_dataset,
)
from app.database.models import (
    Booking,
    Customer,
    Payment,
    Provider,
    ProviderAvailability,
    Review,
    Service,
)
from app.database.session import init_db


def _make_temp_session(db_file: Path):
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    init_db(target_engine=engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    return Session, engine


def test_validate_and_ingest_clean_dataset(tmp_path):
    """Verify full clean dataset validation, exact row counts, relationships, and idempotency."""
    data_dir = get_settings().resolved_data_dir
    validation = validate_clean_dataset(data_dir)
    assert len(validation.files_verified) == 11
    assert validation.excel_sheets["bookings_lookup.xlsx"] == 60
    assert validation.excel_sheets["customer_requests.xlsx"] == 40

    header, rows = read_xlsx_rows(data_dir / "customer_requests.xlsx")
    assert header == ["Customer Name", "Email", "Booking ID", "Subject", "Message", "Date"]
    assert len(rows) == 40

    Session, engine = _make_temp_session(tmp_path / "clean_import.db")
    with Session() as db:
        report1 = ingest_clean_dataset(db, data_dir)
        assert report1.inserted == {
            "services": 17,
            "customers": 1200,
            "providers": 180,
            "provider_availability": 3166,
            "bookings": 8073,
            "payments": 5088,
            "reviews": 2274,
        }
        assert all(v == 0 for v in report1.skipped_duplicates.values())
        assert all(v == 0 for v in report1.skipped_invalid.values())

        # Re-running ingestion must be idempotent (0 new inserts)
        report2 = ingest_clean_dataset(db, data_dir)
        assert all(v == 0 for v in report2.inserted.values())

        # Verify preserved IDs and relational joins
        booking = db.scalar(select(Booking).where(Booking.booking_id == "B000004"))
        assert booking is not None
        assert booking.is_historical is True
        assert booking.customer.customer_id == booking.customer_id
        assert booking.provider.provider_id == booking.provider_id
        assert booking.service.service_id == booking.service_id
        assert booking.review is not None
        assert booking.review.review_id == "R000004"

        # Query Home Services providers serving DHA
        dha_providers = db.scalars(
            select(Provider).where(
                Provider.category == "Home Services",
                Provider.areas_served.contains("DHA"),
            )
        ).all()
        assert len(dha_providers) > 0

        # Verify total historical bookings match
        total_hist = db.scalar(select(func.count(Booking.booking_id)).where(Booking.is_historical.is_(True)))
        assert total_hist == 8073

    engine.dispose()


def test_handles_missing_and_duplicate_records_defensively(tmp_path):
    """Verify loader skips duplicate primary keys and rows with missing/invalid required fields."""
    fixture_dir = tmp_path / "synthetic_clean"
    fixture_dir.mkdir()
    real_dir = get_settings().resolved_data_dir

    # Copy non-CSV required files untouched
    for fname in ("sahulat_policies_faq.md", "bookings_lookup.xlsx", "customer_requests.xlsx"):
        shutil.copy(real_dir / fname, fixture_dir / fname)

    (fixture_dir / "services.csv").write_text(
        "service_id,category,service_name,min_price_pkr,max_price_pkr\n"
        "S001,Home Services,AC Repair,2500,6000\n"
        "S001,Home Services,AC Repair Dup,2500,6000\n"
        ",Home Services,Missing ID,100,200\n",
        encoding="utf-8",
    )
    (fixture_dir / "customers.csv").write_text(
        "customer_id,full_name,gender,email,phone,area,city,signup_date,preferred_language\n"
        "C00001,Ali Khan,M,ali@example.pk,0300-1112223,DHA,Karachi,2025-01-01,Urdu\n"
        "C00001,Ali Dup,M,ali2@example.pk,0300-1112223,DHA,Karachi,2025-01-01,Urdu\n"
        "C00002,,F,noname@example.pk,0300-1112224,PECHS,Karachi,2025-01-01,English\n",
        encoding="utf-8",
    )
    (fixture_dir / "providers.csv").write_text(
        "provider_id,provider_name,service_id,category,areas_served,rating_avg,years_experience,verified,joined_date\n"
        "P0001,Usman Tech,S001,Home Services,DHA;PECHS,4.5,5,True,2025-01-02\n"
        "P0002,Orphan Tech,S999,Home Services,DHA,4.2,3,True,2025-01-02\n",
        encoding="utf-8",
    )
    (fixture_dir / "providers.json").write_text(
        json.dumps([{"provider_id": "P0001", "service_id": "S001"}]),
        encoding="utf-8",
    )
    (fixture_dir / "provider_availability.csv").write_text(
        "provider_id,date,slot\n"
        "P0001,2026-12-06,09:00\n"
        "P0001,2026-12-06,09:00\n"
        "P9999,2026-12-06,11:00\n",
        encoding="utf-8",
    )
    (fixture_dir / "bookings.csv").write_text(
        "booking_id,customer_id,provider_id,service_id,area,booked_at,scheduled_for,status,quoted_price_pkr,channel\n"
        "B000001,C00001,P0001,S001,DHA,2025-01-03 10:00:00,2025-01-04,Completed,3500,App\n"
        "B000002,C99999,P0001,S001,DHA,2025-01-03 10:00:00,2025-01-04,Completed,3500,App\n",
        encoding="utf-8",
    )
    (fixture_dir / "payments.csv").write_text(
        "payment_id,booking_id,method,amount_pkr,paid_at,is_flagged_fraud\n"
        "T000001,B000001,JazzCash,3500,2025-01-04 12:00:00,0\n",
        encoding="utf-8",
    )
    (fixture_dir / "reviews.csv").write_text(
        "review_id,booking_id,rating,comment,reviewed_at\n"
        "R000001,B000001,5,Great work,2025-01-05\n",
        encoding="utf-8",
    )

    Session, engine = _make_temp_session(tmp_path / "dirty_fixture.db")
    with Session() as db:
        report = ingest_clean_dataset(db, fixture_dir)
        assert report.inserted == {
            "services": 1,
            "customers": 1,
            "providers": 1,
            "provider_availability": 1,
            "bookings": 1,
            "payments": 1,
            "reviews": 1,
        }
        assert report.skipped_duplicates["services"] == 1
        assert report.skipped_invalid["services"] == 1
        assert report.skipped_duplicates["customers"] == 1
        assert report.skipped_invalid["customers"] == 1
        assert report.skipped_invalid["providers"] == 1
        assert report.skipped_duplicates["provider_availability"] == 1
        assert report.skipped_invalid["provider_availability"] == 1
        assert report.skipped_invalid["bookings"] == 1

    engine.dispose()
