"""Expose role-protected user management endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.sql.functions import count

from app.database.connection import get_db
from app.models import User, UserRole
from app.schemas.user import (
    UserCreateRequest, UserListQuery, UserPage, UserResponse, UserRoleUpdateRequest,
    UserStatusUpdateRequest, UserUpdateRequest,
)
from app.services.audit_service import record_activity
from app.utils.auth_deps import get_current_user, log_activity, require_roles
from app.utils.exceptions import (
    AppBaseException, ConflictError, DatabaseUnavailableError, ForbiddenError, NotFoundError,
)
from app.utils.logger import get_logger
from app.utils.security import hash_password


router = APIRouter(prefix="/users", tags=["Users"])
admin_router = APIRouter(prefix="/admin/users", tags=["Admin Users"])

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


def _change_user(  # pylint: disable=too-many-arguments
    db: Session, user_id: int, actor_id: int, changes: dict, *, require_active: bool = False,
    action: str = "update_user",
) -> UserResponse:
    """Serialize administrator changes and prevent removal of the last active admin."""
    try:
        # Lock active administrators in a consistent order before checking the invariant.
        admin_ids = set(db.scalars(
            select(User.id).where(User.role == UserRole.ADMIN, User.is_active.is_(True))
            .order_by(User.id).with_for_update()
        ))
        if actor_id not in admin_ids:
            raise ForbiddenError()
        user = db.get(User, user_id, with_for_update=True, populate_existing=True)
        if user is None:
            raise NotFoundError("User not found.")
        if require_active and not user.is_active:
            raise ConflictError("User is inactive.")
        if user_id == actor_id and changes.get("is_active") is False:
            raise ConflictError("Administrators cannot deactivate their own accounts.")
        if admin_ids == {user_id} and (
            changes.get("role", user.role) != UserRole.ADMIN
            or changes.get("is_active") is False
        ):
            raise ConflictError("At least one active administrator must remain.")
        for field, value in changes.items():
            setattr(user, field, value)
        record_activity(db, actor_id, action, "user", user_id)
    except SQLAlchemyError as exc:
        db.rollback()
        get_logger().error("User update lookup failed.")
        raise DatabaseUnavailableError() from exc
    except AppBaseException:
        db.rollback()
        raise
    return _save_user(db, user)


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


@admin_router.get("")
def list_admin_users(
    _current_user: AdminUser,
    db: DbSession,
    query: Annotated[UserListQuery, Query()],
) -> UserPage:
    """Return a filtered, paginated list of accounts to administrators."""
    statement = select(User)
    if query.role is not None:
        statement = statement.where(User.role == query.role)
    if query.is_active is not None:
        statement = statement.where(User.is_active.is_(query.is_active))
    try:
        total = db.scalar(select(count()).select_from(statement.subquery()))
        users = db.scalars(
            statement.order_by(User.id).offset(query.offset).limit(query.limit)
        ).all()
    except SQLAlchemyError as exc:
        get_logger().error("Admin user list lookup failed.")
        raise DatabaseUnavailableError() from exc
    return UserPage(
        items=[UserResponse.model_validate(user) for user in users],
        total=total, offset=query.offset, limit=query.limit,
    )


@admin_router.patch("/{user_id}/role")
@log_activity
def update_user_role(
    user_id: UserId, request: UserRoleUpdateRequest, current_user: AdminUser, db: DbSession,
) -> UserResponse:
    """Update the role of an active account."""
    return _change_user(db, user_id, current_user.id, {"role": request.role},
                        require_active=True, action="update_user_role")


@admin_router.patch("/{user_id}/status")
@log_activity
def update_user_status(
    user_id: UserId, request: UserStatusUpdateRequest, current_user: AdminUser, db: DbSession,
) -> UserResponse:
    """Activate or deactivate another account subject to administrator safeguards."""
    return _change_user(db, user_id, current_user.id, {"is_active": request.is_active},
                        action="update_user_status")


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
    request: UserCreateRequest, current_user: AdminUser, db: DbSession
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
    record_activity(db, current_user.id, "create_user", "user", user.id)
    return _save_user(db, user)


@router.put("/{user_id}")
@log_activity
def update_user(
    user_id: UserId, request: UserUpdateRequest, current_user: AdminUser, db: DbSession
) -> UserResponse:
    """Update only the supplied account fields."""
    return _change_user(db, user_id, current_user.id, request.model_dump(exclude_unset=True))


@router.delete("/{user_id}")
@log_activity
def delete_user(user_id: UserId, current_user: AdminUser, db: DbSession) -> UserResponse:
    """Deactivate an account while retaining its database record."""
    return _change_user(db, user_id, current_user.id, {"is_active": False}, action="delete_user")
