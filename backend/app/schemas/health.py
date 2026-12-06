"""Pydantic schemas for health and system status."""

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Response returned by GET /health."""

    status: str
    app_name: str
    version: str
    environment: str
    database_connected: bool
    llm_mode: str
    table_counts: dict[str, int]
