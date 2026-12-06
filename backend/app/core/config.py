"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent


def normalize_database_url(url: str) -> str:
    """Normalize hosted PostgreSQL URLs (postgres:// -> postgresql://) for SQLAlchemy 2.0."""
    cleaned = url.strip()
    if cleaned.startswith("postgres://"):
        return "postgresql://" + cleaned[len("postgres://") :]
    return cleaned


class Settings(BaseSettings):
    """Central settings for the Sahulat AI Concierge backend."""

    app_name: str = "Sahulat AI Concierge"
    app_version: str = "0.1.0"
    environment: str = "development"
    log_level: str = "INFO"

    database_url: str = f"sqlite:///{(BACKEND_DIR / 'app' / 'data' / 'sahulat.db').as_posix()}"
    data_pack_dir: str = str(REPO_ROOT / "Sahulat_Data_Pack" / "clean")

    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-20b"
    support_staff_key: str = ""
    frontend_url: str = ""
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000"

    default_wallet_balance_pkr: int = 20000
    session_spending_limit_pkr: int = 15000
    confirmation_ttl_minutes: int = 15

    model_config = SettingsConfigDict(
        env_file=(str(REPO_ROOT / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def normalized_database_url(self) -> str:
        return normalize_database_url(self.database_url)

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() == "production"

    @property
    def allowed_cors_origins(self) -> list[str]:
        """Return explicit CORS origins, never allowing wildcard '*' in production."""
        raw = [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]
        if self.frontend_url.strip():
            raw.append(self.frontend_url.strip().rstrip("/"))
        deduped = list(dict.fromkeys(raw))
        if self.is_production:
            return [o for o in deduped if o != "*"]
        return deduped or ["http://localhost:5173"]

    @property
    def llm_mode(self) -> str:
        """Return 'groq' when an API key is configured, otherwise 'fallback'."""
        return "groq" if self.groq_api_key.strip() else "fallback"

    @property
    def resolved_data_dir(self) -> Path:
        """Resolve the clean dataset path safely whether relative or absolute."""
        p = Path(self.data_pack_dir)
        if not p.is_absolute():
            p = (BACKEND_DIR / p).resolve()
        if p.exists():
            return p
        fallback = BACKEND_DIR / "Sahulat_Data_Pack" / "clean"
        return fallback if fallback.exists() else p


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
