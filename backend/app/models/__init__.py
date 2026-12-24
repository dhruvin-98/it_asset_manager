"""Expose ORM models and register them with the shared metadata."""

from app.models.asset import AssetAssignment, AssetCategory, AssetModel, AssetStatus
from app.models.audit import ActivityLog, RevokedToken, TicketHistory
from app.models.ticket import Ticket, TicketCategory, TicketComment, TicketPriority, TicketStatus
from app.models.user import User, UserRole

__all__ = [
    "AssetAssignment", "AssetCategory", "AssetModel", "AssetStatus",
    "Ticket", "TicketCategory", "TicketComment", "TicketPriority", "TicketStatus",
    "User", "UserRole",
    "ActivityLog", "RevokedToken", "TicketHistory",
]
