"""Expose staff-only analytics and downloadable CSV reports."""

from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models import User, UserRole
from app.services import report_service
from app.utils.auth_deps import require_roles


StaffUser = Annotated[User, Depends(require_roles(UserRole.ADMIN, UserRole.SUPPORT))]

router = APIRouter(
    prefix="/reports",
    tags=["Reports"],
)


@router.get("/summary")
def get_summary(db: Annotated[Session, Depends(get_db)], current_user: StaffUser) -> dict:
    """Return ticket and asset analytics for staff."""
    assignee_id = current_user.id if current_user.role == UserRole.SUPPORT else None
    return report_service.get_summary(db, assignee_id=assignee_id)


@router.get("/tickets.csv", response_class=StreamingResponse)
def export_tickets(
    db: Annotated[Session, Depends(get_db)], current_user: StaffUser,
) -> StreamingResponse:
    """Download authorized tickets as a CSV attachment."""
    assignee_id = current_user.id if current_user.role == UserRole.SUPPORT else None
    return StreamingResponse(
        content=report_service.export_tickets_csv(db, assignee_id=assignee_id),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="tickets.csv"'},
    )


@router.get("/assets.csv", response_class=StreamingResponse)
def export_assets(
    db: Annotated[Session, Depends(get_db)], _current_user: StaffUser,
) -> StreamingResponse:
    """Download all assets as a CSV attachment."""
    return StreamingResponse(
        content=report_service.export_assets_csv(db),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="assets.csv"'},
    )
