"""Define asset inventory and assignment request and response schemas."""

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.models import AssetCategory, AssetStatus


NonEmptyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class AssetCreateRequest(BaseModel):
    """Accept identity and category-specific specifications for a new asset."""

    asset_tag: NonEmptyText
    serial_number: NonEmptyText
    name: NonEmptyText
    category: AssetCategory
    specs: dict[str, Any] = Field(default_factory=dict)


class AssetUpdateRequest(BaseModel):
    """Accept partial changes to asset details or status."""

    model_config = ConfigDict(extra="forbid")

    name: NonEmptyText | None = None
    status: AssetStatus | None = None
    specs: dict[str, Any] | None = None

    @model_validator(mode="after")
    def reject_null_fields(self) -> "AssetUpdateRequest":
        """Permit omitted fields while rejecting explicit null updates."""
        if any(value is None for value in self.model_dump(exclude_unset=True).values()):
            raise ValueError("Updated fields cannot be null.")
        return self


class AssetAssignRequest(BaseModel):
    """Identify the intended assignee and optional assignment notes."""

    user_id: int = Field(gt=0, le=2_147_483_647)
    notes: str | None = None


class AssetReturnRequest(BaseModel):
    """Accept return notes and the asset's post-return status."""

    notes: str | None = None
    status: Literal[
        AssetStatus.AVAILABLE, AssetStatus.MAINTENANCE, AssetStatus.RETIRED, AssetStatus.LOST
    ] = AssetStatus.AVAILABLE


class AssetResponse(BaseModel):
    """Serialize an ORM asset using public inventory field names."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    asset_tag: str
    serial_number: str
    name: str
    category: AssetCategory
    status: AssetStatus
    specs: dict[str, Any] = Field(validation_alias=AliasChoices("specs_json", "specs"))
    created_at: datetime
    updated_at: datetime


class AssetAssignmentResponse(BaseModel):
    """Serialize an assignment, including its optional return timestamp."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    asset_id: int
    user_id: int
    assigned_by_id: int
    assigned_at: datetime
    returned_at: datetime | None
    notes: str | None


class AssetDetailResponse(AssetResponse):
    """Include the active assignment and total assignment history count."""

    active_assignment: AssetAssignmentResponse | None
    history_count: int
