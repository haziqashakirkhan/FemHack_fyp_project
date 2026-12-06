"""FastAPI application entrypoint for Sahulat AI Concierge."""

from contextlib import asynccontextmanager
import time

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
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


@app.middleware("http")
async def monitor_requests_middleware(request: Request, call_next):
    """Track request duration and structured API/DB failures without logging PII or secrets."""
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception as exc:
        duration_ms = (time.perf_counter() - start) * 1000.0
        err_name = type(exc).__name__
        logger.error(
            "api_unhandled_error method=%s path=%s duration_ms=%.2f error=%s",
            request.method,
            request.url.path,
            duration_ms,
            err_name,
        )
        try:
            from app.database.session import SessionLocal
            from app.services.observability_service import record_observability_event

            event_type = "db_error" if isinstance(exc, SQLAlchemyError) else "api_request"
            with SessionLocal() as err_db:
                record_observability_event(
                    err_db,
                    scenario_name=f"api:{request.url.path}",
                    event_type=event_type,
                    agent_or_model="fastapi",
                    duration_ms=duration_ms,
                    success=False,
                    fallback_used=False,
                    error_type=err_name,
                )
        except Exception:
            pass
        raise

    duration_ms = (time.perf_counter() - start) * 1000.0
    response.headers["X-Process-Time-Ms"] = f"{duration_ms:.2f}"
    if response.status_code >= 500:
        logger.error(
            "api_server_error method=%s path=%s status=%d duration_ms=%.2f",
            request.method,
            request.url.path,
            response.status_code,
            duration_ms,
        )
    else:
        logger.info(
            "api_request method=%s path=%s status=%d duration_ms=%.2f",
            request.method,
            request.url.path,
            response.status_code,
            duration_ms,
        )
    return response


app.include_router(api_router)


@app.get("/", tags=["System"])
def root_info() -> dict[str, str]:
    """Root service metadata endpoint so '/' returns a helpful status payload."""
    return {
        "service": settings.app_name,
        "version": settings.app_version,
        "status": "ok",
        "health": "/health",
        "docs": "/docs",
    }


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
        "user_memories",
        "support_tickets",
        "observability_events",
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
