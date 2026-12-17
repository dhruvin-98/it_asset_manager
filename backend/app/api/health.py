"""Readiness endpoint backed by a PostgreSQL query."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import settings
from app.database.connection import get_db
from app.utils.exceptions import DatabaseConnectionError

router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("/health")
def health_check(db: Annotated[Session, Depends(get_db)]) -> dict[str, str]:
    """Report API readiness only after PostgreSQL responds."""
    try:
        db.execute(text("SELECT 1")).scalar_one()
    except SQLAlchemyError as exc:
        logger.warning("Database readiness query failed", exc_info=True)
        raise DatabaseConnectionError from exc

    return {"status": "ok", "database": "connected", "env": settings.app_env}
