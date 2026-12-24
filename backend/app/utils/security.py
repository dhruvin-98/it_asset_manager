"""Provide shared password hashing and signed access token utilities."""

from datetime import UTC, datetime, timedelta
from hashlib import pbkdf2_hmac
from hmac import compare_digest
from secrets import token_bytes
from uuid import uuid4

import jwt

from app.config import get_settings
from app.utils.exceptions import UnauthorizedError


PBKDF2_ITERATIONS = 600_000
ACCESS_TOKEN_LIFETIME = timedelta(minutes=30)
JWT_ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    """Derive a salted PBKDF2-SHA256 hash with stored algorithm parameters."""
    salt = token_bytes(16)
    digest = pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(plain: str, hashed: str) -> bool:
    """Verify a password against the stored seed-compatible hash format."""
    try:
        algorithm, iterations, salt_hex, digest_hex = hashed.split("$")
        if algorithm != "pbkdf2_sha256" or iterations != str(PBKDF2_ITERATIONS):
            return False
        salt = bytes.fromhex(salt_hex)
        expected_digest = bytes.fromhex(digest_hex)
    except ValueError:
        return False

    if len(salt) != 16 or len(expected_digest) != 32:
        return False
    digest = pbkdf2_hmac("sha256", plain.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return compare_digest(digest, expected_digest)


def create_access_token(subject: str, role: str) -> str:
    """Sign a short-lived token containing a user ID and role."""
    issued_at = datetime.now(UTC)
    payload = {
        "sub": subject,
        "role": role,
        "iat": issued_at,
        "exp": issued_at + ACCESS_TOKEN_LIFETIME,
        "jti": str(uuid4()),
    }
    return jwt.encode(
        payload, get_settings().secret_key.get_secret_value(), algorithm=JWT_ALGORITHM
    )


def decode_access_token(token: str) -> dict:
    """Validate signature, expiration, and required access token claims."""
    try:
        payload = jwt.decode(
            token,
            get_settings().secret_key.get_secret_value(),
            algorithms=[JWT_ALGORITHM],
            options={"require": ["sub", "role", "iat", "exp", "jti"]},
        )
    except (jwt.InvalidTokenError, TypeError, ValueError, OverflowError) as exc:
        raise UnauthorizedError() from exc
    if (not payload["sub"] or not isinstance(payload["role"], str) or not payload["role"]
            or not isinstance(payload["jti"], str) or not 0 < len(payload["jti"]) <= 36):
        raise UnauthorizedError()
    return payload
