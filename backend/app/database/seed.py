"""Create development starter accounts once per unique email."""

from contextlib import contextmanager
from hashlib import pbkdf2_hmac
from secrets import token_bytes, token_urlsafe

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.sql.functions import count

from app.config import get_settings
from app.database.connection import get_db
from app.models import User, UserRole
from app.utils.exceptions import DatabaseUnavailableError, ForbiddenError
from app.utils.logger import get_logger


STARTER_ACCOUNTS = (
    ("Starter Admin", "admin@example.test", UserRole.ADMIN),
    ("Starter Support", "support@example.test", UserRole.SUPPORT),
    ("Starter Employee", "employee@example.test", UserRole.EMPLOYEE),
)
PBKDF2_ITERATIONS = 600_000


def hash_password(password: str) -> str:
    """Derive a salted PBKDF2-SHA256 hash with stored algorithm parameters."""
    salt = token_bytes(16)
    digest = pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def seed_users() -> None:
    """Insert missing starter accounts atomically and report the total count."""
    if get_settings().app_env != "DEV":
        raise ForbiddenError("Starter accounts can only be seeded in DEV.")

    created_credentials = []
    logger = get_logger()
    try:
        with contextmanager(get_db)() as session:
            with session.begin():
                for full_name, email, role in STARTER_ACCOUNTS:
                    password = token_urlsafe(18)
                    statement = insert(User).values(
                        full_name=full_name,
                        email=email,
                        password_hash=hash_password(password),
                        role=role,
                    ).on_conflict_do_nothing(index_elements=[User.email]).returning(User.id)
                    if session.scalar(statement) is not None:
                        created_credentials.append((email, password))
                total = session.scalar(select(count()).select_from(User))
    except SQLAlchemyError as exc:
        logger.error("Starter account seed failed.")
        raise DatabaseUnavailableError("Starter account seed failed.") from exc

    logger.info(
        "Starter accounts seeded: created=%d total_users=%d", len(created_credentials), total
    )
    for email, password in created_credentials:
        # Display one-time development credentials directly in CLI output.
        print(f"DEV credential: {email} / {password}")


if __name__ == "__main__":
    seed_users()
