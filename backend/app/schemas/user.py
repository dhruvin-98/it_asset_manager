"""Define administrative user creation and partial update schemas."""

from typing import Annotated

from pydantic import (
    BaseModel, ConfigDict, Field, SecretStr, StrictBool, StringConstraints, model_validator,
)

from app.models import UserRole
from app.schemas.auth import RegisterRequest, UserResponse


__all__ = [
    "UserCreateRequest", "UserUpdateRequest", "UserResponse", "UserListQuery", "UserPage",
    "UserRoleUpdateRequest", "UserStatusUpdateRequest",
]


class UserCreateRequest(RegisterRequest):
    """Accept account details and an optional administrator-selected role."""

    password: SecretStr = Field(min_length=8)
    role: UserRole = UserRole.EMPLOYEE


class UserUpdateRequest(BaseModel):
    """Allow partial changes to a user's name, role, and active status."""

    model_config = ConfigDict(extra="forbid")

    full_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)] | None = None
    role: UserRole | None = None
    is_active: bool | None = None

    @model_validator(mode="after")
    def reject_null_fields(self) -> "UserUpdateRequest":
        """Distinguish omitted fields from explicit null values."""
        if any(value is None for value in self.model_dump(exclude_unset=True).values()):
            raise ValueError("Updated fields cannot be null.")
        return self


class UserListQuery(BaseModel):
    """Validate account filters and bounded pagination."""

    role: UserRole | None = None
    is_active: bool | None = None
    offset: int = Field(default=0, ge=0, le=2_147_483_647)
    limit: int = Field(default=100, ge=1, le=100)


class UserPage(BaseModel):
    """Return a filtered page of public accounts and its pagination metadata."""

    items: list[UserResponse]
    total: int
    offset: int
    limit: int


class UserRoleUpdateRequest(BaseModel):
    """Require one valid application role for an administrative change."""

    model_config = ConfigDict(extra="forbid")

    role: UserRole


class UserStatusUpdateRequest(BaseModel):
    """Require an explicit boolean account status."""

    model_config = ConfigDict(extra="forbid")

    is_active: StrictBool
