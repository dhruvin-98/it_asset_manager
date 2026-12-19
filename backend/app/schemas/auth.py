"""Define authentication request and public response schemas."""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints

from app.models import UserRole


EmailAddress = Annotated[
    str, StringConstraints(strip_whitespace=True, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
]


class RegisterRequest(BaseModel):
    """Accept public registration details."""

    model_config = ConfigDict(extra="ignore")

    full_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    email: EmailAddress
    password: SecretStr = Field(min_length=1)


class LoginRequest(BaseModel):
    """Accept account credentials."""

    email: Annotated[str, StringConstraints(strip_whitespace=True)]
    password: SecretStr


class UserResponse(BaseModel):
    """Expose only the user's public account details."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    email: str
    role: UserRole
    is_active: bool
    created_at: datetime


class TokenResponse(BaseModel):
    """Return a bearer access token and public user details."""

    access_token: str
    token_type: str = "bearer"
    user: UserResponse
