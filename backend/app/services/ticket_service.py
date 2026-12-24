"""Manage ticket access, classification, SLA reads, and atomic workflow changes."""

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models import (
    AssetStatus, Ticket, TicketCategory, TicketComment, TicketHistory, TicketPriority, TicketStatus,
    User, UserRole,
)
from app.repositories import asset_repo, ticket_repo
from app.services.audit_service import record_activity, record_ticket_change
from app.services.sla_engine import SLAResult, calculate_sla as compute_sla_summary
from app.services.ticket_classifier import classify_ticket
from app.services.ws_manager import OperationalEvent, emit_after_commit
from app.utils.exceptions import (
    ConflictError, DatabaseUnavailableError, ForbiddenError, NotFoundError, ValidationError,
)
from app.utils.logger import get_logger


STAFF_ROLES = (UserRole.ADMIN, UserRole.SUPPORT)
STATUS_TRANSITIONS = {
    TicketStatus.OPEN: (TicketStatus.IN_PROGRESS, TicketStatus.CLOSED),
    TicketStatus.IN_PROGRESS: (TicketStatus.RESOLVED,),
    TicketStatus.RESOLVED: (TicketStatus.IN_PROGRESS, TicketStatus.CLOSED),
    TicketStatus.CLOSED: (),
}


@dataclass(frozen=True)
class TicketRead:
    """Pair a persisted ticket with its computed SLA summary."""

    ticket: Ticket
    sla_summary: SLAResult


@contextmanager
def _transaction(db: Session) -> Iterator[None]:
    """Commit the Session's transaction once or roll back the entire write."""
    try:
        yield
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        get_logger().error("Ticket database operation failed.")
        raise DatabaseUnavailableError() from exc
    except Exception:
        db.rollback()
        raise


def _require_staff(actor: User) -> None:
    """Require an active support or administrator account."""
    if not actor.is_active or actor.role not in STAFF_ROLES:
        raise ForbiddenError("Only active support staff or administrators may perform this action.")


def _require_access(ticket: Ticket, actor: User) -> None:
    """Allow administrators, the assigned support agent, or the requester."""
    allowed = (
        actor.role == UserRole.ADMIN
        or (actor.role == UserRole.SUPPORT and ticket.assignee_id == actor.id)
        or (actor.role == UserRole.EMPLOYEE and ticket.requester_id == actor.id)
    )
    if not actor.is_active or not allowed:
        raise ForbiddenError("You do not have access to this ticket.")


def _require_ticket(db: Session, ticket_id: int, *, for_update: bool = False) -> Ticket:
    """Find a ticket or raise a sanitized not-found error."""
    ticket = ticket_repo.get_by_id(db, ticket_id, for_update=for_update)
    if ticket is None:
        raise NotFoundError("Ticket not found.")
    return ticket


def _require_active_user(db: Session, user_id: int, *, for_update: bool = False) -> User:
    """Resolve an active user, optionally locking the account before assignment."""
    statement = select(User).where(User.id == user_id).execution_options(populate_existing=True)
    if for_update:
        statement = statement.with_for_update()
    user = db.scalar(statement)
    if user is None:
        raise NotFoundError("User not found.")
    if not user.is_active:
        raise ValidationError("User is inactive.")
    return user


def _require_assignee(db: Session, assignee_id: int) -> None:
    """Validate an active staff assignee and retain its row lock until commit."""
    assignee = _require_active_user(db, assignee_id, for_update=True)
    if assignee.role not in STAFF_ROLES:
        raise ValidationError("Ticket assignee must be support staff or an administrator.")


def _validate_ticket_asset(db: Session, asset_id: int, requester: User) -> None:
    """Lock a linked asset and verify employee ownership before creation."""
    asset = asset_repo.get_by_id(db, asset_id, for_update=True)
    if asset is None:
        raise NotFoundError("Asset not found.")
    if requester.role == UserRole.EMPLOYEE:
        assignment = asset_repo.get_active_assignment(db, asset_id)
        if assignment is None or assignment.user_id != requester.id:
            raise ForbiddenError("You do not have access to this asset.")
    if asset.status == AssetStatus.RETIRED:
        raise ValidationError("Retired assets cannot be linked to new tickets.")


def _with_sla(ticket: Ticket, *, now: datetime) -> TicketRead:
    """Attach the existing SLA calculation to a ticket read."""
    summary = compute_sla_summary(
        ticket.priority, ticket.created_at, ticket.status, ticket.resolved_at, now=now,
    )
    return TicketRead(ticket=ticket, sla_summary=summary)


def get_ticket(db: Session, ticket_id: int, actor: User) -> TicketRead:
    """Return an authorized ticket and its SLA summary."""
    try:
        ticket = _require_ticket(db, ticket_id)
        _require_access(ticket, actor)
        return _with_sla(ticket, now=datetime.now(UTC))
    except SQLAlchemyError as exc:
        get_logger().error("Ticket detail lookup failed.")
        raise DatabaseUnavailableError() from exc


def list_tickets(  # pylint: disable=too-many-arguments
    db: Session, actor: User, *, status: TicketStatus | None = None,
    priority: TicketPriority | None = None, category: TicketCategory | None = None,
    requester_id: int | None = None, assignee_id: int | None = None,
    limit: int = 50, offset: int = 0,
) -> list[TicketRead]:
    """Return a filtered page with SLA summaries and role-specific ownership enforced."""
    if not actor.is_active:
        raise ForbiddenError("Inactive users cannot access tickets.")
    if actor.role == UserRole.EMPLOYEE:
        if requester_id is not None and requester_id != actor.id:
            raise ForbiddenError("Employees may only view their own tickets.")
        requester_id = actor.id
    if actor.role == UserRole.SUPPORT:
        if assignee_id is not None and assignee_id != actor.id:
            raise ForbiddenError("Support agents may only view their assigned tickets.")
        assignee_id = actor.id
    if limit < 1 or offset < 0:
        raise ValidationError("Ticket pagination requires a positive limit and nonnegative offset.")
    try:
        tickets = ticket_repo.list_tickets(
            db, status=status, priority=priority, category=category, requester_id=requester_id,
            assignee_id=assignee_id, limit=limit, offset=offset,
        )
        now = datetime.now(UTC)
        return [_with_sla(ticket, now=now) for ticket in tickets]
    except SQLAlchemyError as exc:
        get_logger().error("Ticket list lookup failed.")
        raise DatabaseUnavailableError() from exc


def list_ticket_comments(db: Session, ticket_id: int, actor: User) -> Sequence[TicketComment]:
    """Return authorized comments, hiding internal messages from employees."""
    try:
        ticket = _require_ticket(db, ticket_id)
        _require_access(ticket, actor)
        comments = ticket_repo.list_comments(db, ticket_id)
        if actor.role == UserRole.EMPLOYEE:
            return [comment for comment in comments if not comment.is_internal]
        return comments
    except SQLAlchemyError as exc:
        get_logger().error("Ticket comments lookup failed.")
        raise DatabaseUnavailableError() from exc


def list_ticket_history(
    db: Session, ticket_id: int, actor: User, offset: int, limit: int,
) -> Sequence[TicketHistory]:
    """Return field changes only to a user currently authorized for the ticket."""
    try:
        _require_access(_require_ticket(db, ticket_id), actor)
        return db.scalars(select(TicketHistory).where(TicketHistory.ticket_id == ticket_id)
                          .order_by(TicketHistory.id).offset(offset).limit(limit)).all()
    except SQLAlchemyError as exc:
        get_logger().error("Ticket history lookup failed.")
        raise DatabaseUnavailableError() from exc


def create_ticket(  # pylint: disable=too-many-arguments
    db: Session, requester_id: int, title: str, description: str, *,
    category: TicketCategory | None = None, priority: TicketPriority | None = None,
    asset_id: int | None = None, assignee_id: int | None = None,
) -> Ticket:
    """Validate references and persist a new classified, open ticket."""
    with _transaction(db):
        if not title.strip() or not description.strip():
            raise ValidationError("Ticket title and description must not be blank.")
        requester = _require_active_user(db, requester_id)
        if asset_id is not None:
            _validate_ticket_asset(db, asset_id, requester)
        if assignee_id is not None:
            _require_assignee(db, assignee_id)
        if category is None or priority is None:
            inferred_category, inferred_priority = classify_ticket(title, description)
            category = inferred_category if category is None else category
            priority = inferred_priority if priority is None else priority

        now = datetime.now(UTC)
        ticket = Ticket(
            title=title, description=description, category=category, priority=priority,
            status=TicketStatus.OPEN, requester_id=requester_id, asset_id=asset_id,
            assignee_id=assignee_id, created_at=now, updated_at=now,
        )
        db.add(ticket)
        db.flush()
        record_ticket_change(db, ticket.id, requester_id, "created",
                             old_value=None, new_value="OPEN")
        record_ticket_change(db, ticket.id, requester_id, "priority",
                             old_value=None, new_value=ticket.priority.value)
        record_activity(db, requester_id, "create_ticket", "ticket", ticket.id)
        event = OperationalEvent(
            "ticket.created", ticket_id=ticket.id, recipient_user_id=ticket.requester_id,
            assignee_id=ticket.assignee_id,
            data={"status": ticket.status.value},
        )
    emit_after_commit(event)
    return ticket


def transition_status(db: Session, ticket_id: int, new_status: TicketStatus, actor: User) -> Ticket:
    """Perform an authorized workflow transition under a ticket row lock."""
    with _transaction(db):
        _require_staff(actor)
        ticket = _require_ticket(db, ticket_id, for_update=True)
        _require_access(ticket, actor)
        if new_status not in STATUS_TRANSITIONS[ticket.status]:
            raise ValidationError("Invalid ticket status transition.")
        if new_status == TicketStatus.CLOSED and actor.role != UserRole.ADMIN:
            raise ForbiddenError("Only administrators may close tickets.")

        previous_status = ticket.status
        now = datetime.now(UTC)
        if new_status == TicketStatus.RESOLVED:
            ticket.resolved_at = now
        elif new_status == TicketStatus.IN_PROGRESS:
            ticket.resolved_at = None
            ticket.closed_at = None
        elif new_status == TicketStatus.CLOSED:
            # Direct closure stops the SLA clock; preserve an earlier resolution.
            ticket.resolved_at = ticket.resolved_at or now
            ticket.closed_at = now
        ticket.status = new_status
        ticket.updated_at = now
        db.flush()
        record_ticket_change(db, ticket.id, actor.id, "status",
                             old_value=previous_status.value, new_value=new_status.value)
        record_activity(db, actor.id, "update_ticket_status", "ticket", ticket.id)
        event = OperationalEvent(
            "ticket.status_changed", ticket_id=ticket.id, recipient_user_id=ticket.requester_id,
            assignee_id=ticket.assignee_id,
            data={"status": ticket.status.value},
        )
    emit_after_commit(event)
    return ticket


def assign_ticket(db: Session, ticket_id: int, assignee_id: int, actor: User) -> Ticket:
    """Assign or reassign a ticket to active support staff or an administrator."""
    with _transaction(db):
        _require_staff(actor)
        ticket = _require_ticket(db, ticket_id, for_update=True)
        _require_access(ticket, actor)
        _require_assignee(db, assignee_id)
        previous_assignee_id = ticket.assignee_id
        ticket.assignee_id = assignee_id
        ticket.updated_at = datetime.now(UTC)
        db.flush()
        record_ticket_change(
            db, ticket.id, actor.id, "assignee_id",
            old_value=str(previous_assignee_id) if previous_assignee_id is not None else None,
            new_value=str(assignee_id),
        )
        record_activity(db, actor.id, "assign_ticket", "ticket", ticket.id)
        event = OperationalEvent(
            "ticket.assigned", ticket_id=ticket.id, recipient_user_id=ticket.requester_id,
            assignee_id=ticket.assignee_id, previous_assignee_id=previous_assignee_id,
            data={"assignee_id": ticket.assignee_id},
        )
    emit_after_commit(event)
    return ticket


def update_priority(db: Session, ticket_id: int, priority: TicketPriority, actor: User) -> Ticket:
    """Update an active ticket's priority while retaining its original SLA start."""
    with _transaction(db):
        if not actor.is_active or actor.role != UserRole.ADMIN:
            raise ForbiddenError("Only administrators may change ticket priority.")
        ticket = _require_ticket(db, ticket_id, for_update=True)
        if ticket.status in (TicketStatus.RESOLVED, TicketStatus.CLOSED):
            raise ConflictError("Resolved or closed tickets cannot change priority.")
        previous = ticket.priority
        ticket.priority = priority
        ticket.updated_at = datetime.now(UTC)
        db.flush()
        record_ticket_change(db, ticket.id, actor.id, "priority",
                             old_value=previous.value, new_value=priority.value)
        record_activity(db, actor.id, "update_ticket_priority", "ticket", ticket.id)
        event = OperationalEvent(
            "ticket.priority_changed", ticket_id=ticket.id, recipient_user_id=ticket.requester_id,
            assignee_id=ticket.assignee_id, data={"priority": priority.value},
        )
    emit_after_commit(event)
    return ticket


def add_ticket_comment(
    db: Session, ticket_id: int, actor: User, body: str, is_internal: bool = False,
) -> TicketComment:
    """Persist an authorized public or staff-only comment atomically."""
    with _transaction(db):
        ticket = _require_ticket(db, ticket_id, for_update=True)
        _require_access(ticket, actor)
        if is_internal and actor.role not in STAFF_ROLES:
            raise ForbiddenError("Only support staff and administrators may add internal comments.")
        if not body.strip():
            raise ValidationError("Ticket comment body must not be blank.")
        comment = ticket_repo.add_comment(db, ticket_id, actor.id, body, is_internal)
        record_activity(db, actor.id, "add_comment", "ticket", ticket.id)
        event = OperationalEvent(
            "ticket.comment_added", ticket_id=ticket.id, recipient_user_id=ticket.requester_id,
            assignee_id=ticket.assignee_id,
            is_internal=comment.is_internal, data={"comment_id": comment.id},
        )
    emit_after_commit(event)
    return comment
