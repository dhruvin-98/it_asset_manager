"""Expose authenticated ticket and comment endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status as http_status
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models import Ticket, TicketCategory, TicketPriority, TicketStatus, User, UserRole
from app.schemas.ticket import (
    TicketAssignRequest, TicketCommentCreateRequest, TicketCommentResponse,
    TicketCreateRequest, TicketHistoryResponse, TicketPriorityUpdateRequest,
    TicketResponse, TicketStatusUpdateRequest,
)
from app.services import ticket_service
from app.services.sla_engine import calculate_sla
from app.utils.auth_deps import get_current_user, log_activity, require_roles


router = APIRouter(prefix="/tickets", tags=["Tickets"])

CurrentUser = Annotated[User, Depends(get_current_user)]
EmployeeUser = Annotated[User, Depends(require_roles(UserRole.EMPLOYEE))]
AdminUser = Annotated[User, Depends(require_roles(UserRole.ADMIN))]
StaffUser = Annotated[User, Depends(require_roles(UserRole.ADMIN, UserRole.SUPPORT))]
TicketId = Annotated[int, Path(ge=1, le=2_147_483_647)]
DbSession = Annotated[Session, Depends(get_db)]


def _mutation_response(ticket: Ticket) -> TicketResponse:
    """Serialize the ticket returned by a successful transactional write."""
    summary = calculate_sla(ticket.priority, ticket.created_at, ticket.status, ticket.resolved_at)
    return TicketResponse.from_ticket(ticket, summary)


@router.post("", status_code=http_status.HTTP_201_CREATED)
@log_activity
def create_ticket(
    request: TicketCreateRequest, current_user: EmployeeUser, db: DbSession,
) -> TicketResponse:
    """Create a ticket for the authenticated requester."""
    ticket = ticket_service.create_ticket(
        db, current_user.id, request.title, request.description,
        category=request.category, priority=request.priority, asset_id=request.asset_id,
    )
    return _mutation_response(ticket)


@router.get("")
def list_tickets(  # pylint: disable=too-many-arguments
    current_user: CurrentUser, db: DbSession, *, status: TicketStatus | None = None,
    priority: TicketPriority | None = None, category: TicketCategory | None = None,
    assignee_id: Annotated[int | None, Query(ge=1, le=2_147_483_647)] = None,
    offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[TicketResponse]:
    """Return a filtered page restricted to the authenticated user's access."""
    tickets = ticket_service.list_tickets(
        db, current_user, status=status, priority=priority, category=category,
        assignee_id=assignee_id, offset=offset, limit=limit,
    )
    return [TicketResponse.from_ticket(item.ticket, item.sla_summary) for item in tickets]


@router.get("/{ticket_id}")
def get_ticket(ticket_id: TicketId, current_user: CurrentUser, db: DbSession) -> TicketResponse:
    """Return an authorized ticket and its SLA summary."""
    result = ticket_service.get_ticket(db, ticket_id, current_user)
    return TicketResponse.from_ticket(result.ticket, result.sla_summary)


@router.patch("/{ticket_id}/status")
@log_activity
def update_ticket_status(
    ticket_id: TicketId, request: TicketStatusUpdateRequest, current_user: StaffUser, db: DbSession,
) -> TicketResponse:
    """Apply an authorized ticket workflow transition."""
    ticket = ticket_service.transition_status(db, ticket_id, request.status, current_user)
    return _mutation_response(ticket)


@router.patch("/{ticket_id}/assign")
@log_activity
def assign_ticket(
    ticket_id: TicketId, request: TicketAssignRequest, current_user: StaffUser, db: DbSession,
) -> TicketResponse:
    """Assign a ticket to an eligible staff member."""
    ticket = ticket_service.assign_ticket(db, ticket_id, request.assignee_id, current_user)
    return _mutation_response(ticket)


@router.patch("/{ticket_id}/priority")
@log_activity
def update_ticket_priority(
    ticket_id: TicketId, request: TicketPriorityUpdateRequest,
    current_user: AdminUser, db: DbSession,
) -> TicketResponse:
    """Override priority and calculate the deadline from the original creation time."""
    ticket = ticket_service.update_priority(db, ticket_id, request.priority, current_user)
    return _mutation_response(ticket)


@router.get("/{ticket_id}/history")
def list_history(
    ticket_id: TicketId, current_user: CurrentUser, db: DbSession,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[TicketHistoryResponse]:
    """Return paginated field changes within the caller's ticket scope."""
    history = ticket_service.list_ticket_history(db, ticket_id, current_user, offset, limit)
    return [TicketHistoryResponse.model_validate(item) for item in history]


@router.get("/{ticket_id}/comments")
def list_comments(
    ticket_id: TicketId, current_user: CurrentUser, db: DbSession,
) -> list[TicketCommentResponse]:
    """Return comments visible to the authenticated user."""
    comments = ticket_service.list_ticket_comments(db, ticket_id, current_user)
    return [TicketCommentResponse.model_validate(comment) for comment in comments]


@router.post("/{ticket_id}/comments", status_code=http_status.HTTP_201_CREATED)
@log_activity
def add_comment(
    ticket_id: TicketId, request: TicketCommentCreateRequest,
    current_user: CurrentUser, db: DbSession,
) -> TicketCommentResponse:
    """Add an authorized comment from the authenticated user."""
    comment = ticket_service.add_ticket_comment(
        db, ticket_id, current_user, request.body, request.is_internal,
    )
    return TicketCommentResponse.model_validate(comment)
