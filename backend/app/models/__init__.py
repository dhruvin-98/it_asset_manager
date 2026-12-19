"""Expose ORM models and register them with the shared metadata."""

from app.models.user import User, UserRole

__all__ = ["User", "UserRole"]
