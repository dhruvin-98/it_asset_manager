"""Provide database queries for asset inventory and assignment history."""

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AssetAssignment, AssetCategory, AssetModel, AssetStatus


def get_by_id(db: Session, asset_id: int, *, for_update: bool = False) -> AssetModel | None:
    """Find an asset, optionally locking its row for lifecycle changes."""
    statement = select(AssetModel).where(AssetModel.id == asset_id)
    if for_update:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    return db.scalar(statement)


def get_by_tag(db: Session, asset_tag: str) -> AssetModel | None:
    """Find the inventory asset identified by its unique tag."""
    return db.scalar(select(AssetModel).where(AssetModel.asset_tag == asset_tag))


def list_assets(  # pylint: disable=too-many-arguments
    db: Session, *, category: AssetCategory | None = None, status: AssetStatus | None = None,
    offset: int = 0, limit: int = 100, assigned_user_id: int | None = None,
) -> Sequence[AssetModel]:
    """Find assets with optional category/status filters and stable pagination."""
    statement = select(AssetModel).order_by(AssetModel.id)
    if category is not None:
        statement = statement.where(AssetModel.category == category)
    if status is not None:
        statement = statement.where(AssetModel.status == status)
    if assigned_user_id is not None:
        statement = statement.where(select(AssetAssignment.id).where(
            AssetAssignment.asset_id == AssetModel.id,
            AssetAssignment.user_id == assigned_user_id,
            AssetAssignment.returned_at.is_(None),
        ).exists())
    return db.scalars(statement.offset(offset).limit(limit)).all()


def get_active_assignment(db: Session, asset_id: int) -> AssetAssignment | None:
    """Find the asset's unreturned assignment, if any."""
    return db.scalar(select(AssetAssignment).where(
        AssetAssignment.asset_id == asset_id, AssetAssignment.returned_at.is_(None)
    ))


def list_assignment_history(db: Session, asset_id: int) -> Sequence[AssetAssignment]:
    """Return assignment history from oldest to newest."""
    statement = select(AssetAssignment).where(AssetAssignment.asset_id == asset_id).order_by(
        AssetAssignment.assigned_at, AssetAssignment.id
    )
    return db.scalars(statement).all()
