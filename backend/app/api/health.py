"""Expose the application and database health status."""

from fastapi import APIRouter

from app.config import get_settings
from app.database.connection import check_db_connection


router = APIRouter()


@router.get("/health")
def health() -> dict[str, str]:
    """Return the current environment and database readiness."""
    check_db_connection()
    settings = get_settings()
    return {"status": "ok", "database": "connected", "env": settings.app_env}
