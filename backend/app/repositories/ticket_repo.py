"""Provide Session-based ticket and comment queries."""

from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Ticket, TicketCategory, TicketComment, TicketPriority, TicketStatus


def get_by_id(db: Session, ticket_id: int, *, for_update: bool = False) -> Ticket | None:
    """Find a ticket, optionally locking its row for workflow changes."""
    statement = select(Ticket).where(Ticket.id == ticket_id)
    if for_update:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    return db.scalar(statement)


def list_tickets(  # pylint: disable=too-many-arguments
    db: Session, *, status: TicketStatus | None = None, priority: TicketPriority | None = None,
    category: TicketCategory | None = None, requester_id: int | None = None,
    assignee_id: int | None = None, limit: int = 50, offset: int = 0,
) -> Sequence[Ticket]:
    """Return tickets matching optional filters with stable pagination."""
    statement = select(Ticket).order_by(Ticket.id)
    if status is not None:
        statement = statement.where(Ticket.status == status)
    if priority is not None:
        statement = statement.where(Ticket.priority == priority)
    if category is not None:
        statement = statement.where(Ticket.category == category)
    if requester_id is not None:
        statement = statement.where(Ticket.requester_id == requester_id)
    if assignee_id is not None:
        statement = statement.where(Ticket.assignee_id == assignee_id)
    return db.scalars(statement.offset(offset).limit(limit)).all()


def list_comments(db: Session, ticket_id: int) -> Sequence[TicketComment]:
    """Return a ticket's comments in chronological order."""
    statement = select(TicketComment).where(TicketComment.ticket_id == ticket_id).order_by(
        TicketComment.created_at, TicketComment.id
    )
    return db.scalars(statement).all()


def add_comment(
    db: Session, ticket_id: int, author_id: int, body: str, is_internal: bool = False,
) -> TicketComment:
    """Insert a comment within the caller's transaction."""
    comment = TicketComment(
        ticket_id=ticket_id, author_id=author_id, body=body,
        is_internal=is_internal, created_at=datetime.now(UTC),
    )
    db.add(comment)
    db.flush()
    return comment
