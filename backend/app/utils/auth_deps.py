"""Provide authentication, role authorization, and action decorators."""

from functools import wraps
from inspect import iscoroutinefunction
from time import perf_counter
from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models import User, UserRole
from app.utils.exceptions import DatabaseUnavailableError, ForbiddenError, UnauthorizedError
from app.utils.logger import get_logger
from app.utils.security import decode_access_token


bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    """Return the active database user identified by the bearer token."""
    if credentials is None:
        raise UnauthorizedError()
    payload = decode_access_token(credentials.credentials)
    try:
        user_id = int(payload["sub"])
    except ValueError as exc:
        raise UnauthorizedError() from exc
    if not 0 < user_id <= 2_147_483_647:
        raise UnauthorizedError()
    try:
        user = db.scalar(select(User).where(User.id == user_id, User.is_active.is_(True)))
    except SQLAlchemyError as exc:
        get_logger().error("Current user lookup failed.")
        raise DatabaseUnavailableError() from exc
    if user is None:
        raise UnauthorizedError()
    return user


def require_roles(*allowed_roles: UserRole):
    """Build a dependency that permits only the supplied database roles."""
    def check_role(current_user: Annotated[User, Depends(get_current_user)]) -> User:
        if current_user.role not in allowed_roles:
            raise ForbiddenError()
        return current_user

    return check_role


def log_activity(function):
    """Log action start and completion for synchronous or async functions."""
    if iscoroutinefunction(function):
        @wraps(function)
        async def async_wrapper(*args, **kwargs):
            logger = get_logger()
            logger.info("Action started: %s", function.__qualname__)
            try:
                return await function(*args, **kwargs)
            finally:
                logger.info("Action finished: %s", function.__qualname__)

        return async_wrapper

    @wraps(function)
    def wrapper(*args, **kwargs):
        logger = get_logger()
        logger.info("Action started: %s", function.__qualname__)
        try:
            return function(*args, **kwargs)
        finally:
            logger.info("Action finished: %s", function.__qualname__)

    return wrapper


def measure_execution_time(function):
    """Log elapsed milliseconds for synchronous or async functions."""
    if iscoroutinefunction(function):
        @wraps(function)
        async def async_wrapper(*args, **kwargs):
            started = perf_counter()
            try:
                return await function(*args, **kwargs)
            finally:
                get_logger().info(
                    "Action duration: %s elapsed_ms=%.2f",
                    function.__qualname__, (perf_counter() - started) * 1000,
                )

        return async_wrapper

    @wraps(function)
    def wrapper(*args, **kwargs):
        started = perf_counter()
        try:
            return function(*args, **kwargs)
        finally:
            get_logger().info(
                "Action duration: %s elapsed_ms=%.2f",
                function.__qualname__, (perf_counter() - started) * 1000,
            )

    return wrapper
