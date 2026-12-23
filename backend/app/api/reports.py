"""Expose staff-only analytics and downloadable CSV reports."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models import UserRole
from app.services import report_service
from app.utils.auth_deps import require_roles


router = APIRouter(
    prefix="/reports",
    tags=["Reports"],
    dependencies=[Depends(require_roles(UserRole.ADMIN, UserRole.SUPPORT))],
)


@router.get("/summary")
def get_summary(db: Annotated[Session, Depends(get_db)]) -> dict:
    """Return ticket and asset analytics for staff."""
    return report_service.get_summary(db)


@router.get("/tickets.csv", response_class=Response)
def export_tickets(db: Annotated[Session, Depends(get_db)]) -> Response:
    """Download all tickets as a CSV attachment."""
    return Response(
        content=report_service.export_tickets_csv(db),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="tickets.csv"'},
    )


@router.get("/assets.csv", response_class=Response)
def export_assets(db: Annotated[Session, Depends(get_db)]) -> Response:
    """Download all assets as a CSV attachment."""
    return Response(
        content=report_service.export_assets_csv(db),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="assets.csv"'},
    )
