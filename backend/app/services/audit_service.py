"""Append safe audit metadata within the caller's database transaction."""

from sqlalchemy.orm import Session

from app.models import ActivityLog, TicketHistory


def record_activity(  # pylint: disable=too-many-arguments
    db: Session, actor_id: int | None, action: str, entity_type: str,
    entity_id: int | None = None, *, outcome: str = "SUCCESS", error_code: str | None = None,
) -> None:
    """Store identifiers and fixed codes only, never request bodies or credentials."""
    db.add(ActivityLog(
        actor_id=actor_id, action=action, entity_type=entity_type, entity_id=entity_id,
        outcome=outcome, details={"error_code": error_code} if error_code else {},
    ))


def record_ticket_change(  # pylint: disable=too-many-arguments
    db: Session, ticket_id: int, actor_id: int, field: str,
    *, old_value: str | None, new_value: str | None,
) -> None:
    """Record a changed field without committing or including sensitive ticket text."""
    db.add(TicketHistory(ticket_id=ticket_id, actor_id=actor_id, field_changed=field,
                         old_value=old_value, new_value=new_value))
