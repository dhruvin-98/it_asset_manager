"""Expose the administrator-only activity audit."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.sql.functions import count

from app.database.connection import get_db
from app.models import ActivityLog, User, UserRole
from app.schemas.audit import ActivityLogPage, ActivityLogQuery, ActivityLogResponse
from app.utils.auth_deps import require_roles
from app.utils.exceptions import DatabaseUnavailableError
from app.utils.logger import get_logger


router = APIRouter(prefix="/activity-logs", tags=["Activity Logs"])
AdminUser = Annotated[User, Depends(require_roles(UserRole.ADMIN))]


@router.get("")
def list_activity_logs(
    _current_user: AdminUser, db: Annotated[Session, Depends(get_db)],
    query: Annotated[ActivityLogQuery, Query()],
) -> ActivityLogPage:
    """Return filtered audit rows with a stable descending ordering."""
    statement = select(ActivityLog)
    for key in ("actor_id", "action", "entity_type", "entity_id", "outcome"):
        value = getattr(query, key)
        if value is not None:
            statement = statement.where(getattr(ActivityLog, key) == value)
    try:
        total = db.scalar(select(count()).select_from(statement.subquery()))
        rows = db.scalars(statement.order_by(ActivityLog.id.desc()).offset(query.offset)
                          .limit(query.limit)).all()
    except SQLAlchemyError as exc:
        get_logger().error("Activity log lookup failed.")
        raise DatabaseUnavailableError() from exc
    return ActivityLogPage(items=[ActivityLogResponse.model_validate(row) for row in rows],
                           total=total, offset=query.offset, limit=query.limit)
