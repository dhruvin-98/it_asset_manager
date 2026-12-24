"""Expose authentication endpoints for administrator-provisioned accounts."""

from datetime import UTC, datetime
from secrets import token_urlsafe
from typing import Annotated

from fastapi import APIRouter, Depends, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models import RevokedToken, User
from app.schemas.auth import LoginRequest, TokenResponse, UserResponse
from app.services.audit_service import record_activity
from app.utils.auth_deps import bearer_scheme, get_current_user, log_activity
from app.utils.exceptions import DatabaseUnavailableError, ForbiddenError, UnauthorizedError
from app.utils.logger import get_logger
from app.utils.security import (
    create_access_token, decode_access_token, hash_password, verify_password,
)


router = APIRouter(prefix="/auth", tags=["Auth"])
DUMMY_PASSWORD_HASH = hash_password(token_urlsafe(32))


@router.post("/register", status_code=status.HTTP_403_FORBIDDEN, deprecated=True)
def register() -> None:
    """Reject legacy public registration; administrators provision accounts via POST /users."""
    raise ForbiddenError("Public registration is disabled. Contact your administrator.")


@router.post("/login")
@log_activity
def login(request: LoginRequest, db: Annotated[Session, Depends(get_db)]) -> TokenResponse:
    """Authenticate an active account and issue a signed access token."""
    try:
        user = db.scalar(select(User).where(User.email == request.email))
    except SQLAlchemyError as exc:
        get_logger().error("Account login lookup failed.")
        raise DatabaseUnavailableError() from exc

    # Perform the password derivation even when the email is unknown.
    stored_hash = user.password_hash if user is not None else DUMMY_PASSWORD_HASH
    password_valid = verify_password(request.password.get_secret_value(), stored_hash)
    if user is None or not password_valid or not user.is_active:
        raise UnauthorizedError("Invalid email or password.")

    record_activity(db, user.id, "login", "auth", user.id)
    _commit_auth(db)
    return TokenResponse(
        access_token=create_access_token(str(user.id), user.role.value),
        user=UserResponse.model_validate(user),
    )


@router.get("/me")
def me(current_user: Annotated[User, Depends(get_current_user)]) -> UserResponse:
    """Return the authenticated user's public account details."""
    return UserResponse.model_validate(current_user)


@router.post("/logout")
@log_activity
def logout(
    current_user: Annotated[User, Depends(get_current_user)],
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(bearer_scheme)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    """Revoke this token identifier until its expiry and audit the logout."""
    payload = decode_access_token(credentials.credentials)
    try:
        db.execute(delete(RevokedToken).where(RevokedToken.expires_at <= datetime.now(UTC)))
        db.execute(insert(RevokedToken).values(
            jti=payload["jti"], expires_at=datetime.fromtimestamp(payload["exp"], UTC),
        ).on_conflict_do_nothing(index_elements=[RevokedToken.jti]))
    except SQLAlchemyError as exc:
        db.rollback()
        raise DatabaseUnavailableError() from exc
    record_activity(db, current_user.id, "logout", "auth", current_user.id)
    _commit_auth(db)
    return {"message": "Logout confirmed."}


def _commit_auth(db: Session) -> None:
    """Persist authentication audit and revocation changes safely."""
    try:
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        get_logger().error("Authentication activity could not be committed.")
        raise DatabaseUnavailableError() from exc
