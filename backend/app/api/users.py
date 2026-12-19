"""Expose role-protected user management endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models import User, UserRole
from app.schemas.user import UserCreateRequest, UserResponse, UserUpdateRequest
from app.utils.auth_deps import get_current_user, log_activity, require_roles
from app.utils.exceptions import (
    ConflictError, DatabaseUnavailableError, ForbiddenError, NotFoundError,
)
from app.utils.logger import get_logger
from app.utils.security import hash_password


router = APIRouter(prefix="/users", tags=["Users"])

AdminUser = Annotated[User, Depends(require_roles(UserRole.ADMIN))]
StaffUser = Annotated[User, Depends(require_roles(UserRole.ADMIN, UserRole.SUPPORT))]
UserId = Annotated[int, Path(ge=1, le=2_147_483_647)]
DbSession = Annotated[Session, Depends(get_db)]


def _get_user(db: Session, user_id: int) -> User:
    """Load a user or raise a sanitized not-found error."""
    try:
        user = db.get(User, user_id)
    except SQLAlchemyError as exc:
        get_logger().error("User lookup failed.")
        raise DatabaseUnavailableError() from exc
    if user is None:
        raise NotFoundError("User not found.")
    return user


def _save_user(db: Session, user: User) -> UserResponse:
    """Commit account changes and return the public representation."""
    try:
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        get_logger().error("User changes could not be committed.")
        raise DatabaseUnavailableError() from exc
    return UserResponse.model_validate(user)


@router.get("")
def list_users(
    _current_user: StaffUser,
    db: DbSession,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
) -> list[UserResponse]:
    """Return a page of accounts to administrators and support staff."""
    try:
        users = db.scalars(select(User).order_by(User.id).offset(offset).limit(limit)).all()
    except SQLAlchemyError as exc:
        get_logger().error("User list lookup failed.")
        raise DatabaseUnavailableError() from exc
    return [UserResponse.model_validate(user) for user in users]


@router.get("/{user_id}")
def get_user(
    user_id: UserId,
    current_user: Annotated[User, Depends(get_current_user)],
    db: DbSession,
) -> UserResponse:
    """Allow staff to view any account and employees to view themselves."""
    if current_user.role == UserRole.EMPLOYEE and current_user.id != user_id:
        raise ForbiddenError()
    return UserResponse.model_validate(_get_user(db, user_id))


@router.post("", status_code=status.HTTP_201_CREATED)
@log_activity
def create_user(
    request: UserCreateRequest, _current_user: AdminUser, db: DbSession
) -> UserResponse:
    """Create a user with an administrator-selected role."""
    statement = insert(User).values(
        full_name=request.full_name,
        email=request.email,
        password_hash=hash_password(request.password.get_secret_value()),
        role=request.role,
    ).on_conflict_do_nothing(index_elements=[User.email]).returning(User)
    try:
        user = db.scalar(statement)
    except SQLAlchemyError as exc:
        db.rollback()
        get_logger().error("User creation failed.")
        raise DatabaseUnavailableError() from exc
    if user is None:
        db.rollback()
        raise ConflictError("An account with this email already exists.")
    return _save_user(db, user)


@router.put("/{user_id}")
@log_activity
def update_user(
    user_id: UserId, request: UserUpdateRequest, current_user: AdminUser, db: DbSession
) -> UserResponse:
    """Update only the supplied account fields."""
    changes = request.model_dump(exclude_unset=True)
    if user_id == current_user.id and changes.get("is_active") is False:
        raise ConflictError("Administrators cannot deactivate their own accounts.")
    user = _get_user(db, user_id)
    for field, value in changes.items():
        setattr(user, field, value)
    return _save_user(db, user)


@router.delete("/{user_id}")
@log_activity
def delete_user(user_id: UserId, current_user: AdminUser, db: DbSession) -> UserResponse:
    """Deactivate an account while retaining its database record."""
    if user_id == current_user.id:
        raise ConflictError("Administrators cannot deactivate their own accounts.")
    user = _get_user(db, user_id)
    user.is_active = False
    return _save_user(db, user)
