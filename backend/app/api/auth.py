"""Expose registration, login, current user, and logout endpoints."""

from secrets import token_urlsafe
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models import User, UserRole
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse, UserResponse
from app.utils.auth_deps import get_current_user, log_activity
from app.utils.exceptions import ConflictError, DatabaseUnavailableError, UnauthorizedError
from app.utils.logger import get_logger
from app.utils.security import create_access_token, hash_password, verify_password


router = APIRouter(prefix="/auth", tags=["Auth"])
DUMMY_PASSWORD_HASH = hash_password(token_urlsafe(32))


@router.post("/register", status_code=status.HTTP_201_CREATED)
@log_activity
def register(request: RegisterRequest, db: Annotated[Session, Depends(get_db)]) -> UserResponse:
    """Register a new employee and reject duplicate emails atomically."""
    statement = insert(User).values(
        full_name=request.full_name,
        email=request.email,
        password_hash=hash_password(request.password.get_secret_value()),
        role=UserRole.EMPLOYEE,
    ).on_conflict_do_nothing(index_elements=[User.email]).returning(User)

    try:
        with db.begin():
            user = db.scalar(statement)
            if user is None:
                raise ConflictError("An account with this email already exists.")
            response = UserResponse.model_validate(user)
    except SQLAlchemyError as exc:
        get_logger().error("Account registration failed.")
        raise DatabaseUnavailableError() from exc
    return response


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
def logout(_current_user: Annotated[User, Depends(get_current_user)]) -> dict[str, str]:
    """Confirm logout and instruct the client to discard its stateless token."""
    return {"message": "Logout confirmed. Discard the access token on the client."}
