"""Define administrative user creation and partial update schemas."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

from app.models import UserRole
from app.schemas.auth import RegisterRequest, UserResponse


__all__ = ["UserCreateRequest", "UserUpdateRequest", "UserResponse"]


class UserCreateRequest(RegisterRequest):
    """Accept account details and an optional administrator-selected role."""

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
