"""Manage SQLAlchemy engine and database session lifecycles."""

from collections.abc import Generator
from functools import lru_cache

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings
from app.utils.exceptions import DatabaseUnavailableError
from app.utils.logger import get_logger


class Base(DeclarativeBase):  # pylint: disable=too-few-public-methods
    """Shared declarative base for application ORM models."""


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    """Create the shared engine on first use."""
    return create_engine(
        get_settings().database_url.get_secret_value(),
        pool_pre_ping=True,
        hide_parameters=True,
    )


SessionLocal = sessionmaker(autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """Yield a database session and close it when the caller finishes."""
    session = SessionLocal(bind=get_engine())
    try:
        yield session
    finally:
        session.close()


def check_db_connection() -> None:
    """Confirm the database is reachable or raise a sanitized error."""
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        get_logger().error("Database connectivity check failed.")
        raise DatabaseUnavailableError() from exc
