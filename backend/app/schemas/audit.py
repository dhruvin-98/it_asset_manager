"""Define bounded activity log queries and sanitized public responses."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ActivityLogQuery(BaseModel):
    """Filter activity events and paginate in reverse chronological order."""

    actor_id: int | None = Field(default=None, ge=1, le=2_147_483_647)
    action: str | None = Field(default=None, max_length=80)
    entity_type: str | None = Field(default=None, max_length=40)
    entity_id: int | None = Field(default=None, ge=1, le=2_147_483_647)
    outcome: Literal["SUCCESS", "FAILURE"] | None = None
    offset: int = Field(default=0, ge=0, le=2_147_483_647)
    limit: int = Field(default=50, ge=1, le=100)


class ActivityLogResponse(BaseModel):
    """Expose only the persisted safe audit fields."""

    model_config = ConfigDict(from_attributes=True)
    id: int
    actor_id: int | None
    action: str
    entity_type: str
    entity_id: int | None
    outcome: str
    details: dict
    created_at: datetime


class ActivityLogPage(BaseModel):
    """A page and total count of matching activity events."""

    items: list[ActivityLogResponse]
    total: int
    offset: int
    limit: int
