"""Validate and import Sahulat_Data_Pack/clean/ into SQLite while preserving IDs and relations."""

import csv
import json
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging_config import configure_logging
from app.database.models import (
    Booking,
    Customer,
    Payment,
    Provider,
    ProviderAvailability,
    Review,
    Service,
)
from app.database.session import SessionLocal, init_db

logger = configure_logging()

EXPECTED_FILES = (
    "customers.csv",
    "services.csv",
    "providers.csv",
    "providers.json",
    "provider_availability.csv",
    "bookings.csv",
    "payments.csv",
    "reviews.csv",
    "sahulat_policies_faq.md",
    "bookings_lookup.xlsx",
    "customer_requests.xlsx",
)

EXPECTED_COLUMNS: dict[str, tuple[str, ...]] = {
    "services.csv": ("service_id", "category", "service_name", "min_price_pkr", "max_price_pkr"),
    "customers.csv": (
        "customer_id",
        "full_name",
        "gender",
        "email",
        "phone",
        "area",
        "city",
        "signup_date",
        "preferred_language",
    ),
    "providers.csv": (
        "provider_id",
        "provider_name",
        "service_id",
        "category",
        "areas_served",
        "rating_avg",
        "years_experience",
        "verified",
        "joined_date",
    ),
    "provider_availability.csv": ("provider_id", "date", "slot"),
    "bookings.csv": (
        "booking_id",
        "customer_id",
        "provider_id",
        "service_id",
        "area",
        "booked_at",
        "scheduled_for",
        "status",
        "quoted_price_pkr",
        "channel",
    ),
    "payments.csv": ("payment_id", "booking_id", "method", "amount_pkr", "paid_at", "is_flagged_fraud"),
    "reviews.csv": ("review_id", "booking_id", "rating", "comment", "reviewed_at"),
}


@dataclass
class IngestionReport:
    """Summary of dataset validation and SQLite import results."""

    data_dir: str
    files_verified: list[str] = field(default_factory=list)
    excel_sheets: dict[str, int] = field(default_factory=dict)
    inserted: dict[str, int] = field(default_factory=dict)
    skipped_duplicates: dict[str, int] = field(default_factory=dict)
    skipped_invalid: dict[str, int] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


def read_xlsx_rows(path: Path) -> tuple[list[str], list[list[str]]]:
    """Read header and rows from the first sheet of an .xlsx file."""
    try:
        import openpyxl  # type: ignore

        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        ws = wb.active
        all_rows = [["" if v is None else str(v) for v in row] for row in ws.iter_rows(values_only=True)]
        wb.close()
        if not all_rows:
            return [], []
        return all_rows[0], all_rows[1:]
    except ImportError:
        with zipfile.ZipFile(path) as zf:
            ns_uri = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
            ns = {"m": ns_uri}
            sst: list[str] = []
            if "xl/sharedStrings.xml" in zf.namelist():
                sst_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in sst_root.findall("m:si", ns):
                    sst.append("".join(t.text or "" for t in si.iter(f"{{{ns_uri}}}t")))
            ws_root = ET.fromstring(zf.read("xl/worksheets/sheet1.xml"))
            parsed: list[list[str]] = []
            for row_el in ws_root.findall(".//m:sheetData/m:row", ns):
                vals: list[str] = []
                for cell in row_el.findall("m:c", ns):
                    cell_type = cell.attrib.get("t")
                    val_el = cell.find("m:v", ns)
                    val = val_el.text if val_el is not None and val_el.text is not None else ""
                    if cell_type == "s" and val != "":
                        val = sst[int(val)]
                    vals.append(val)
                parsed.append(vals)
            if not parsed:
                return [], []
            return parsed[0], parsed[1:]


def _parse_bool(value: Any) -> bool:
    return str(value).strip().lower() in ("true", "1", "yes")


def _read_csv_rows(path: Path, expected_cols: tuple[str, ...]) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None:
            raise ValueError(f"CSV file {path.name} is empty or missing header")
        missing_cols = set(expected_cols) - set(reader.fieldnames)
        if missing_cols:
            raise ValueError(f"CSV file {path.name} missing columns: {sorted(missing_cols)}")
        return list(reader)


def validate_clean_dataset(data_dir: Path) -> IngestionReport:
    """Verify required files, CSV columns, JSON parity, and Excel workbooks exist and parse."""
    if not data_dir.exists():
        raise FileNotFoundError(f"Clean dataset directory not found: {data_dir}")

    report = IngestionReport(data_dir=str(data_dir))
    for filename in EXPECTED_FILES:
        file_path = data_dir / filename
        if not file_path.exists():
            raise FileNotFoundError(f"Missing expected clean dataset file: {file_path}")
        report.files_verified.append(filename)

    for csv_name, cols in EXPECTED_COLUMNS.items():
        _read_csv_rows(data_dir / csv_name, cols)

    with (data_dir / "providers.json").open("r", encoding="utf-8") as f:
        providers_json = json.load(f)
    if not isinstance(providers_json, list) or not providers_json:
        raise ValueError("providers.json must be a non-empty JSON list")

    for xlsx_name in ("bookings_lookup.xlsx", "customer_requests.xlsx"):
        header, rows = read_xlsx_rows(data_dir / xlsx_name)
        if not header or not rows:
            raise ValueError(f"Excel file {xlsx_name} has no data rows")
        report.excel_sheets[xlsx_name] = len(rows)

    return report


def ingest_clean_dataset(db: Session, data_dir: Path | None = None) -> IngestionReport:
    """
    Idempotently import clean Sahulat datasets into SQLite.

    Preserves original IDs, skips missing/duplicate records defensively,
    marks imported bookings as `is_historical=True`, and never modifies source files.
    """
    target_dir = data_dir or get_settings().resolved_data_dir
    report = validate_clean_dataset(target_dir)

    # 1. Services
    existing_services = set(db.scalars(select(Service.service_id)).all())
    services_to_add: list[Service] = []
    seen_services = set(existing_services)
    dup_srv = inv_srv = 0
    for row in _read_csv_rows(target_dir / "services.csv", EXPECTED_COLUMNS["services.csv"]):
        sid = (row.get("service_id") or "").strip()
        if not sid or not (row.get("service_name") or "").strip():
            inv_srv += 1
            continue
        if sid in seen_services:
            dup_srv += 1
            continue
        try:
            min_p = int(row["min_price_pkr"])
            max_p = int(row["max_price_pkr"])
        except (TypeError, ValueError):
            inv_srv += 1
            continue
        seen_services.add(sid)
        services_to_add.append(
            Service(
                service_id=sid,
                category=row["category"].strip(),
                service_name=row["service_name"].strip(),
                min_price_pkr=min_p,
                max_price_pkr=max_p,
            )
        )
    if services_to_add:
        db.add_all(services_to_add)
        db.flush()
    report.inserted["services"] = len(services_to_add)
    report.skipped_duplicates["services"] = dup_srv
    report.skipped_invalid["services"] = inv_srv

    # 2. Customers
    existing_customers = set(db.scalars(select(Customer.customer_id)).all())
    existing_emails = set(db.scalars(select(Customer.email)).all())
    customers_to_add: list[Customer] = []
    seen_cust = set(existing_customers)
    seen_emails = set(existing_emails)
    dup_cust = inv_cust = 0
    for row in _read_csv_rows(target_dir / "customers.csv", EXPECTED_COLUMNS["customers.csv"]):
        cid = (row.get("customer_id") or "").strip()
        email = (row.get("email") or "").strip()
        if not cid or not (row.get("full_name") or "").strip() or not email:
            inv_cust += 1
            continue
        if cid in seen_cust or email in seen_emails:
            dup_cust += 1
            continue
        seen_cust.add(cid)
        seen_emails.add(email)
        customers_to_add.append(
            Customer(
                customer_id=cid,
                full_name=row["full_name"].strip(),
                gender=row["gender"].strip(),
                email=email,
                phone=row["phone"].strip(),
                area=row["area"].strip(),
                city=row["city"].strip() or "Karachi",
                signup_date=row["signup_date"].strip(),
                preferred_language=row["preferred_language"].strip(),
            )
        )
    if customers_to_add:
        db.add_all(customers_to_add)
        db.flush()
    report.inserted["customers"] = len(customers_to_add)
    report.skipped_duplicates["customers"] = dup_cust
    report.skipped_invalid["customers"] = inv_cust

    # 3. Providers (cross-validated with providers.json)
    with (target_dir / "providers.json").open("r", encoding="utf-8") as f:
        json_map = {item["provider_id"]: item for item in json.load(f) if "provider_id" in item}

    existing_providers = set(db.scalars(select(Provider.provider_id)).all())
    providers_to_add: list[Provider] = []
    seen_prov = set(existing_providers)
    dup_prov = inv_prov = 0
    for row in _read_csv_rows(target_dir / "providers.csv", EXPECTED_COLUMNS["providers.csv"]):
        pid = (row.get("provider_id") or "").strip()
        sid = (row.get("service_id") or "").strip()
        if not pid or sid not in seen_services or not (row.get("provider_name") or "").strip():
            inv_prov += 1
            continue
        if pid in seen_prov:
            dup_prov += 1
            continue
        try:
            rating = float(row["rating_avg"])
            exp = int(row["years_experience"])
        except (TypeError, ValueError):
            inv_prov += 1
            continue
        if pid not in json_map:
            report.warnings.append(f"Provider {pid} missing in providers.json")
        seen_prov.add(pid)
        providers_to_add.append(
            Provider(
                provider_id=pid,
                provider_name=row["provider_name"].strip(),
                service_id=sid,
                category=row["category"].strip(),
                areas_served=row["areas_served"].strip(),
                rating_avg=rating,
                years_experience=exp,
                verified=_parse_bool(row["verified"]),
                joined_date=row["joined_date"].strip(),
            )
        )
    if providers_to_add:
        db.add_all(providers_to_add)
        db.flush()
    report.inserted["providers"] = len(providers_to_add)
    report.skipped_duplicates["providers"] = dup_prov
    report.skipped_invalid["providers"] = inv_prov

    # 4. Provider Availability
    existing_slots = set(
        db.execute(
            select(ProviderAvailability.provider_id, ProviderAvailability.date, ProviderAvailability.slot)
        ).all()
    )
    slots_to_add: list[ProviderAvailability] = []
    seen_slots = set(existing_slots)
    dup_slot = inv_slot = 0
    for row in _read_csv_rows(
        target_dir / "provider_availability.csv", EXPECTED_COLUMNS["provider_availability.csv"]
    ):
        pid = (row.get("provider_id") or "").strip()
        dt = (row.get("date") or "").strip()
        slot = (row.get("slot") or "").strip()
        if pid not in seen_prov or not dt or not slot:
            inv_slot += 1
            continue
        key = (pid, dt, slot)
        if key in seen_slots:
            dup_slot += 1
            continue
        seen_slots.add(key)
        slots_to_add.append(
            ProviderAvailability(provider_id=pid, date=dt, slot=slot, is_booked=False)
        )
    if slots_to_add:
        db.add_all(slots_to_add)
        db.flush()
    report.inserted["provider_availability"] = len(slots_to_add)
    report.skipped_duplicates["provider_availability"] = dup_slot
    report.skipped_invalid["provider_availability"] = inv_slot

    # 5. Historical Bookings (always marked is_historical=True)
    existing_bookings = set(db.scalars(select(Booking.booking_id)).all())
    bookings_to_add: list[Booking] = []
    seen_bookings = set(existing_bookings)
    dup_bk = inv_bk = 0
    for row in _read_csv_rows(target_dir / "bookings.csv", EXPECTED_COLUMNS["bookings.csv"]):
        bid = (row.get("booking_id") or "").strip()
        cid = (row.get("customer_id") or "").strip()
        pid = (row.get("provider_id") or "").strip()
        sid = (row.get("service_id") or "").strip()
        if not bid or cid not in seen_cust or pid not in seen_prov or sid not in seen_services:
            inv_bk += 1
            continue
        if bid in seen_bookings:
            dup_bk += 1
            continue
        try:
            price = int(row["quoted_price_pkr"])
        except (TypeError, ValueError):
            inv_bk += 1
            continue
        seen_bookings.add(bid)
        bookings_to_add.append(
            Booking(
                booking_id=bid,
                customer_id=cid,
                provider_id=pid,
                service_id=sid,
                area=row["area"].strip(),
                booked_at=row["booked_at"].strip(),
                scheduled_for=row["scheduled_for"].strip(),
                scheduled_slot=None,
                status=row["status"].strip(),
                quoted_price_pkr=price,
                channel=row["channel"].strip(),
                is_historical=True,
            )
        )
    if bookings_to_add:
        db.add_all(bookings_to_add)
        db.flush()
    report.inserted["bookings"] = len(bookings_to_add)
    report.skipped_duplicates["bookings"] = dup_bk
    report.skipped_invalid["bookings"] = inv_bk

    # 6. Historical Payments
    existing_payments = set(db.scalars(select(Payment.payment_id)).all())
    existing_paid_bookings = set(db.scalars(select(Payment.booking_id)).all())
    payments_to_add: list[Payment] = []
    seen_pay = set(existing_payments)
    seen_pay_bk = set(existing_paid_bookings)
    dup_pay = inv_pay = 0
    for row in _read_csv_rows(target_dir / "payments.csv", EXPECTED_COLUMNS["payments.csv"]):
        pay_id = (row.get("payment_id") or "").strip()
        bid = (row.get("booking_id") or "").strip()
        if not pay_id or bid not in seen_bookings:
            inv_pay += 1
            continue
        if pay_id in seen_pay or bid in seen_pay_bk:
            dup_pay += 1
            continue
        try:
            amt = int(row["amount_pkr"])
            fraud = int(row["is_flagged_fraud"])
        except (TypeError, ValueError):
            inv_pay += 1
            continue
        seen_pay.add(pay_id)
        seen_pay_bk.add(bid)
        payments_to_add.append(
            Payment(
                payment_id=pay_id,
                booking_id=bid,
                method=row["method"].strip(),
                amount_pkr=amt,
                paid_at=row["paid_at"].strip(),
                is_flagged_fraud=fraud,
            )
        )
    if payments_to_add:
        db.add_all(payments_to_add)
        db.flush()
    report.inserted["payments"] = len(payments_to_add)
    report.skipped_duplicates["payments"] = dup_pay
    report.skipped_invalid["payments"] = inv_pay

    # 7. Historical Reviews
    existing_reviews = set(db.scalars(select(Review.review_id)).all())
    existing_rev_bookings = set(db.scalars(select(Review.booking_id)).all())
    reviews_to_add: list[Review] = []
    seen_rev = set(existing_reviews)
    seen_rev_bk = set(existing_rev_bookings)
    dup_rev = inv_rev = 0
    for row in _read_csv_rows(target_dir / "reviews.csv", EXPECTED_COLUMNS["reviews.csv"]):
        rid = (row.get("review_id") or "").strip()
        bid = (row.get("booking_id") or "").strip()
        comment = (row.get("comment") or "").strip()
        if not rid or bid not in seen_bookings or not comment:
            inv_rev += 1
            continue
        if rid in seen_rev or bid in seen_rev_bk:
            dup_rev += 1
            continue
        try:
            rating = int(row["rating"])
        except (TypeError, ValueError):
            inv_rev += 1
            continue
        seen_rev.add(rid)
        seen_rev_bk.add(bid)
        reviews_to_add.append(
            Review(
                review_id=rid,
                booking_id=bid,
                rating=rating,
                comment=comment,
                reviewed_at=row["reviewed_at"].strip(),
            )
        )
    if reviews_to_add:
        db.add_all(reviews_to_add)
        db.flush()
    report.inserted["reviews"] = len(reviews_to_add)
    report.skipped_duplicates["reviews"] = dup_rev
    report.skipped_invalid["reviews"] = inv_rev

    db.commit()
    logger.info("Dataset ingestion complete: inserted=%s", report.inserted)
    return report


def ensure_dataset_seeded(db: Session, data_dir: Path | None = None) -> IngestionReport | None:
    """Seed clean datasets once when the services table is empty (safe under cold-start races)."""
    from sqlalchemy.exc import IntegrityError

    service_count = db.scalar(select(func.count(Service.service_id))) or 0
    if service_count > 0:
        return None
    target_dir = data_dir or get_settings().resolved_data_dir
    if not target_dir.exists():
        logger.warning("Dataset directory does not exist; skipping auto-seed: %s", target_dir)
        return None
    try:
        return ingest_clean_dataset(db, target_dir)
    except IntegrityError:
        db.rollback()
        logger.info("Concurrent dataset seed detected; skipping duplicate seed.")
        return None


if __name__ == "__main__":
    init_db()
    with SessionLocal() as session:
        res = ingest_clean_dataset(session)
        print("Inserted:", res.inserted)
        print("Excel rows verified:", res.excel_sheets)
        print("Skipped duplicates:", res.skipped_duplicates)
        print("Skipped invalid:", res.skipped_invalid)
