"""Shared SQLAlchemy engine, metadata, and request-scoped sessions."""

from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


class Base(DeclarativeBase):  # pylint: disable=too-few-public-methods
    """Base for ORM models and Alembic metadata."""


engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    pool_timeout=5,
    connect_args={"connect_timeout": 5},
)
SESSION_FACTORY = sessionmaker(bind=engine, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """Provide a session and close it when the request ends."""
    with SESSION_FACTORY() as session:
        yield session
