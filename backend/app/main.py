"""FastAPI application entrypoint for Sahulat AI Concierge."""

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging_config import configure_logging
from app.database.loader import ensure_dataset_seeded
from app.database.session import SessionLocal, get_db, init_db
from app.routes import router as api_router
from app.schemas.health import HealthResponse

settings = get_settings()
logger = configure_logging(settings.log_level)
_initialized = False


def _ensure_initialized() -> None:
    """Idempotently initialize tables and seed clean datasets once per process."""
    global _initialized
    if _initialized:
        return
    if settings.is_production and settings.normalized_database_url.startswith("sqlite"):
        logger.warning("Running in production with SQLite; configure hosted PostgreSQL DATABASE_URL for persistence.")
    init_db()
    with SessionLocal() as db:
        ensure_dataset_seeded(db, settings.resolved_data_dir)
    _initialized = True


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize database tables and seed clean Sahulat datasets if empty."""
    logger.info("Starting %s in %s mode (llm_mode=%s)", settings.app_name, settings.environment, settings.llm_mode)
    _ensure_initialized()
    yield
    logger.info("Shutting down %s", settings.app_name)


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="Multi-agent AI concierge API for Sahulat (FemHack 2026 x Saylani IT).",
    lifespan=lifespan,
)

allowed_origins = settings.allowed_cors_origins
if settings.is_production and not allowed_origins:
    logger.warning("No non-wildcard CORS origins configured for production; set FRONTEND_URL or CORS_ORIGINS.")

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)


@app.get("/health", response_model=HealthResponse, tags=["System"])
def health_check(db: Session = Depends(get_db)) -> HealthResponse:
    """Verify API availability, database connectivity, and row counts."""
    _ensure_initialized()
    db_ok = True
    counts: dict[str, int] = {}
    tables = [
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
    ]
    try:
        db.execute(text("SELECT 1"))
        for table in tables:
            val = db.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar_one()
            counts[table] = int(val)
    except Exception as exc:
        logger.error("Health check database failure: %s", exc)
        db_ok = False

    return HealthResponse(
        status="ok" if db_ok else "degraded",
        app_name=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        database_connected=db_ok,
        llm_mode=settings.llm_mode,
        table_counts=counts,
    )
