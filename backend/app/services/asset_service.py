"""Validate asset specifications and manage atomic inventory transitions."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from json import dumps
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.models import AssetAssignment, AssetCategory, AssetModel, AssetStatus, User
from app.repositories import asset_repo
from app.schemas.asset import (
    AssetAssignRequest, AssetCreateRequest, AssetReturnRequest, AssetUpdateRequest,
)
from app.services.asset_oop import AssetSpec, Keyboard, Laptop, Monitor, Mouse, Printer
from app.services.audit_service import record_activity
from app.utils.exceptions import (
    ConflictError, DatabaseUnavailableError, NotFoundError, ValidationError,
)
from app.utils.logger import get_logger


ASSET_TYPES = {
    AssetCategory.LAPTOP: Laptop,
    AssetCategory.MONITOR: Monitor,
    AssetCategory.KEYBOARD: Keyboard,
    AssetCategory.MOUSE: Mouse,
    AssetCategory.PRINTER: Printer,
}


@contextmanager
def _transaction(db: Session) -> Iterator[None]:
    """Commit the request session or roll back all changes on failure."""
    try:
        yield
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        if constraint in {"ix_assets_asset_tag", "assets_serial_number_key"}:
            raise ConflictError("Asset tag or serial number already exists.") from exc
        if constraint == "uq_asset_assignments_active_asset":
            raise ConflictError("Asset already has an active assignment.") from exc
        get_logger().error("Asset database constraint failed.")
        raise DatabaseUnavailableError() from exc
    except SQLAlchemyError as exc:
        db.rollback()
        get_logger().error("Asset transaction failed.")
        raise DatabaseUnavailableError() from exc
    except Exception:
        db.rollback()
        raise


def _validate_specs(asset: AssetModel, specs: dict[str, Any]) -> None:
    """Validate JSON-compatible specifications using the asset's domain subclass."""
    try:
        dumps(specs, allow_nan=False)
    except (ValueError, TypeError) as exc:
        raise ValidationError("Asset specifications must be valid JSON.") from exc
    ASSET_TYPES[asset.category](
        asset.asset_tag, asset.serial_number, AssetSpec(specs), asset.status.value
    )


def _locked_asset(db: Session, asset_id: int) -> AssetModel:
    """Lock the inventory row before inspecting or changing assignment state."""
    asset = asset_repo.get_by_id(db, asset_id, for_update=True)
    if asset is None:
        raise NotFoundError("Asset not found.")
    return asset


def _active_assignment(db: Session, asset_id: int) -> AssetAssignment:
    """Require an unreturned assignment for reassignment or return."""
    assignment = asset_repo.get_active_assignment(db, asset_id)
    if assignment is None:
        raise ConflictError("Asset has no active assignment.")
    return assignment


def _require_active_user(db: Session, user_id: int) -> None:
    """Ensure the intended assignee exists and stays active through commit."""
    user = db.scalar(select(User).where(User.id == user_id).with_for_update().execution_options(
        populate_existing=True
    ))
    if user is None:
        raise NotFoundError("User not found.")
    if not user.is_active:
        raise ConflictError("User is inactive.")


def _new_assignment(
    db: Session, asset: AssetModel, request: AssetAssignRequest, assigned_by_id: int
) -> AssetAssignment:
    """Add an open assignment and synchronize the asset status."""
    assignment = AssetAssignment(
        asset_id=asset.id, user_id=request.user_id, assigned_by_id=assigned_by_id,
        assigned_at=datetime.now(UTC), notes=request.notes,
    )
    db.add(assignment)
    asset.status = AssetStatus.ASSIGNED
    db.flush()
    return assignment


def create_asset(
    db: Session, request: AssetCreateRequest, actor_id: int | None = None,
) -> AssetModel:
    """Validate and persist a new available asset, enforcing unique identity."""
    asset = AssetModel(
        asset_tag=request.asset_tag, serial_number=request.serial_number, name=request.name,
        category=request.category, status=AssetStatus.AVAILABLE, specs_json=request.specs,
    )
    with _transaction(db):
        _validate_specs(asset, request.specs)
        db.add(asset)
        db.flush()
        record_activity(db, actor_id, "create_asset", "asset", asset.id)
    return asset


def update_asset(
    db: Session, asset_id: int, request: AssetUpdateRequest, actor_id: int | None = None,
) -> AssetModel:
    """Update allowed fields while keeping status consistent with assignment history."""
    with _transaction(db):
        asset = _locked_asset(db, asset_id)
        if request.specs is not None:
            _validate_specs(asset, request.specs)
            asset.specs_json = request.specs
        if request.name is not None:
            asset.name = request.name
        if request.status is not None:
            has_assignment = asset_repo.get_active_assignment(db, asset_id) is not None
            if (request.status == AssetStatus.ASSIGNED) != has_assignment:
                raise ConflictError(
                    "Use assignment or return operations to change assignment status."
                )
            asset.status = request.status
        db.flush()
        record_activity(db, actor_id, "update_asset", "asset", asset_id)
    return asset


def assign_asset(
    db: Session, asset_id: int, request: AssetAssignRequest, assigned_by_id: int
) -> AssetAssignment:
    """Assign an eligible unassigned asset to an active user."""
    with _transaction(db):
        asset = _locked_asset(db, asset_id)
        if asset.status in (AssetStatus.RETIRED, AssetStatus.LOST):
            raise ConflictError("Retired or lost assets cannot be assigned.")
        if asset_repo.get_active_assignment(db, asset_id) is not None:
            raise ConflictError("Asset already has an active assignment.")
        _require_active_user(db, request.user_id)
        assignment = _new_assignment(db, asset, request, assigned_by_id)
        record_activity(db, assigned_by_id, "assign_asset", "asset", asset_id)
    return assignment


def reassign_asset(
    db: Session, asset_id: int, request: AssetAssignRequest, assigned_by_id: int
) -> AssetAssignment:
    """Close the current assignment and open a new one in the same transaction."""
    with _transaction(db):
        asset = _locked_asset(db, asset_id)
        if asset.status in (AssetStatus.RETIRED, AssetStatus.LOST):
            raise ConflictError("Retired or lost assets cannot be reassigned.")
        old_assignment = _active_assignment(db, asset_id)
        if old_assignment.user_id == request.user_id:
            raise ConflictError("Asset is already assigned to this user.")
        _require_active_user(db, request.user_id)
        old_assignment.returned_at = datetime.now(UTC)
        db.flush()  # Release the partial unique index entry before inserting its replacement.
        assignment = _new_assignment(db, asset, request, assigned_by_id)
        record_activity(db, assigned_by_id, "reassign_asset", "asset", asset_id)
    return assignment


def return_asset(
    db: Session, asset_id: int, request: AssetReturnRequest, actor_id: int | None = None,
) -> AssetAssignment:
    """Close the active assignment and set the requested post-return status."""
    with _transaction(db):
        asset = _locked_asset(db, asset_id)
        assignment = _active_assignment(db, asset_id)
        assignment.returned_at = datetime.now(UTC)
        if request.notes is not None:
            return_note = f"Return: {request.notes}"
            assignment.notes = (
                f"{assignment.notes}\n{return_note}" if assignment.notes else return_note
            )
        asset.status = request.status
        db.flush()
        record_activity(db, actor_id, "return_asset", "asset", asset_id)
    return assignment
