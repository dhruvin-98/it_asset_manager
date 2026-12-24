"""Expose authenticated asset inventory and role-protected lifecycle actions."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status as http_status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models import AssetCategory, AssetStatus, User, UserRole
from app.repositories import asset_repo
from app.schemas.asset import (
    AssetAssignRequest, AssetAssignmentResponse, AssetCreateRequest, AssetDetailResponse,
    AssetResponse, AssetReturnRequest, AssetUpdateRequest,
)
from app.services import asset_service
from app.utils.auth_deps import get_current_user, log_activity, require_roles
from app.utils.exceptions import DatabaseUnavailableError, ForbiddenError, NotFoundError
from app.utils.logger import get_logger


router = APIRouter(prefix="/assets", tags=["Assets"])

CurrentUser = Annotated[User, Depends(get_current_user)]
AdminUser = Annotated[User, Depends(require_roles(UserRole.ADMIN))]
StaffUser = Annotated[User, Depends(require_roles(UserRole.ADMIN, UserRole.SUPPORT))]
AssetId = Annotated[int, Path(ge=1, le=2_147_483_647)]
DbSession = Annotated[Session, Depends(get_db)]


@router.get("")
def list_assets(  # pylint: disable=too-many-arguments
    db: DbSession, current_user: CurrentUser, *,
    category: AssetCategory | None = None, status: AssetStatus | None = None,
    offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
) -> list[AssetResponse]:
    """Return a page of assets matching optional inventory filters."""
    try:
        assets = asset_repo.list_assets(
            db, category=category, status=status, offset=offset, limit=limit,
            assigned_user_id=current_user.id if current_user.role == UserRole.EMPLOYEE else None,
        )
    except SQLAlchemyError as exc:
        get_logger().error("Asset list lookup failed.")
        raise DatabaseUnavailableError() from exc
    return [AssetResponse.model_validate(asset) for asset in assets]


@router.get("/{asset_id}")
def get_asset(asset_id: AssetId, current_user: CurrentUser, db: DbSession) -> AssetDetailResponse:
    """Return asset details, its active assignment and history count."""
    try:
        asset = asset_repo.get_by_id(db, asset_id)
        if asset is None:
            raise NotFoundError("Asset not found.")
        history = _visible_history(db, asset_id, current_user)
    except SQLAlchemyError as exc:
        get_logger().error("Asset detail lookup failed.")
        raise DatabaseUnavailableError() from exc
    active = next((assignment for assignment in history if assignment.returned_at is None), None)
    return AssetDetailResponse(
        **AssetResponse.model_validate(asset).model_dump(),
        active_assignment=AssetAssignmentResponse.model_validate(active) if active else None,
        history_count=len(history),
    )


@router.post("", status_code=http_status.HTTP_201_CREATED)
@log_activity
def create_asset(
    request: AssetCreateRequest, current_user: AdminUser, db: DbSession
) -> AssetResponse:
    """Create a validated inventory asset as an administrator."""
    return AssetResponse.model_validate(asset_service.create_asset(db, request, current_user.id))


@router.put("/{asset_id}")
@log_activity
def update_asset(
    asset_id: AssetId, request: AssetUpdateRequest, current_user: AdminUser, db: DbSession
) -> AssetResponse:
    """Apply an administrator's partial inventory update."""
    asset = asset_service.update_asset(db, asset_id, request, current_user.id)
    return AssetResponse.model_validate(asset)


@router.post("/{asset_id}/assign")
@log_activity
def assign_asset(
    asset_id: AssetId, request: AssetAssignRequest, current_user: StaffUser, db: DbSession
) -> AssetAssignmentResponse:
    """Assign an asset to an active user."""
    assignment = asset_service.assign_asset(db, asset_id, request, current_user.id)
    return AssetAssignmentResponse.model_validate(assignment)


@router.post("/{asset_id}/reassign")
@log_activity
def reassign_asset(
    asset_id: AssetId, request: AssetAssignRequest, current_user: StaffUser, db: DbSession
) -> AssetAssignmentResponse:
    """Transfer an assigned asset to another active user."""
    assignment = asset_service.reassign_asset(db, asset_id, request, current_user.id)
    return AssetAssignmentResponse.model_validate(assignment)


@router.post("/{asset_id}/return")
@log_activity
def return_asset(
    asset_id: AssetId, current_user: StaffUser, db: DbSession,
    request: AssetReturnRequest | None = None,
) -> AssetAssignmentResponse:
    """Return an assigned asset and record its next status."""
    assignment = asset_service.return_asset(
        db, asset_id, request or AssetReturnRequest(), current_user.id,
    )
    return AssetAssignmentResponse.model_validate(assignment)


@router.get("/{asset_id}/history")
def get_history(
    asset_id: AssetId, current_user: CurrentUser, db: DbSession
) -> list[AssetAssignmentResponse]:
    """Return an existing asset's complete assignment history in chronological order."""
    try:
        if asset_repo.get_by_id(db, asset_id) is None:
            raise NotFoundError("Asset not found.")
        history = _visible_history(db, asset_id, current_user)
    except SQLAlchemyError as exc:
        get_logger().error("Asset history lookup failed.")
        raise DatabaseUnavailableError() from exc
    return [AssetAssignmentResponse.model_validate(assignment) for assignment in history]


def _visible_history(db: Session, asset_id: int, actor: User):
    """Allow employees only their own history for a currently assigned asset."""
    history = asset_repo.list_assignment_history(db, asset_id)
    if actor.role == UserRole.EMPLOYEE:
        if not any(item.returned_at is None and item.user_id == actor.id for item in history):
            raise ForbiddenError("You do not have access to this asset.")
        return [item for item in history if item.user_id == actor.id]
    return history
