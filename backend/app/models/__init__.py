"""Expose ORM models and register them with the shared metadata."""

from app.models.asset import AssetAssignment, AssetCategory, AssetModel, AssetStatus
from app.models.user import User, UserRole

__all__ = ["AssetAssignment", "AssetCategory", "AssetModel", "AssetStatus", "User", "UserRole"]
