"""Define support ticket, comment, and SLA request and response schemas."""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.models import Ticket, TicketCategory, TicketPriority, TicketStatus
from app.services.sla_engine import SLAResult, SLAStatus


NonEmptyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
RecordId = Annotated[int, Field(gt=0, le=2_147_483_647)]


class TicketCreateRequest(BaseModel):
    """Accept a support request and optional classification and asset link."""

    model_config = ConfigDict(extra="forbid")

    title: NonEmptyText
    description: NonEmptyText
    category: TicketCategory | None = None
    priority: TicketPriority | None = None
    asset_id: RecordId | None = None


class TicketStatusUpdateRequest(BaseModel):
    """Accept the requested workflow status."""

    model_config = ConfigDict(extra="forbid")

    status: TicketStatus


class TicketAssignRequest(BaseModel):
    """Accept the intended staff assignee."""

    model_config = ConfigDict(extra="forbid")

    assignee_id: RecordId


class TicketCommentCreateRequest(BaseModel):
    """Accept a comment body and optional internal visibility flag."""

    model_config = ConfigDict(extra="forbid")

    body: NonEmptyText
    is_internal: bool = False


class SlaSummaryResponse(BaseModel):
    """Expose the computed SLA measurements and outcome."""

    model_config = ConfigDict(from_attributes=True)

    due_at: datetime = Field(description="UTC deadline for the ticket's SLA target.")
    elapsed_hours: float
    remaining_hours: float = Field(description="Hours until the deadline, negative when overdue.")
    is_breached: bool
    sla_status: SLAStatus


class TicketCommentResponse(BaseModel):
    """Serialize an authorized ticket comment."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    ticket_id: int
    author_id: int
    body: str
    is_internal: bool
    created_at: datetime


class TicketPriorityUpdateRequest(BaseModel):
    """Accept an administrator's validated priority override."""

    model_config = ConfigDict(extra="forbid")
    priority: TicketPriority


class TicketHistoryResponse(BaseModel):
    """Expose authorized ticket field changes."""

    model_config = ConfigDict(from_attributes=True)
    id: int
    ticket_id: int
    actor_id: int
    field_changed: str
    old_value: str | None
    new_value: str | None
    created_at: datetime


class _TicketFields(BaseModel):
    """Serialize the persistent fields of a ticket."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    description: str
    category: TicketCategory
    priority: TicketPriority
    status: TicketStatus
    requester_id: int
    assignee_id: int | None
    asset_id: int | None
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None
    closed_at: datetime | None


class TicketResponse(_TicketFields):
    """Expose a ticket together with its computed SLA summary."""

    sla: SlaSummaryResponse

    @classmethod
    def from_ticket(cls, ticket: Ticket, summary: SLAResult) -> "TicketResponse":
        """Combine the ORM fields and the separately calculated SLA result."""
        return cls(
            **_TicketFields.model_validate(ticket).model_dump(),
            sla=SlaSummaryResponse.model_validate(summary),
        )
