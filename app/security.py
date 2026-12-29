import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.config import get_settings

ALGORITHM = "HS256"
_hasher = PasswordHasher()
# Verified when the email is unknown, so response time does not reveal which emails exist.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


@dataclass(frozen=True)
class AccessToken:
    user_id: int
    csrf_token: str


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        matches = _hasher.verify(password_hash or _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return matches and password_hash is not None


def create_access_token(user_id: int, now: datetime | None = None) -> tuple[str, str]:
    """Return the signed JWT and the CSRF token bound to it."""
    settings = get_settings()
    issued_at = now or datetime.now(UTC)
    csrf_token = secrets.token_urlsafe(32)
    claims = {
        "sub": str(user_id),
        "csrf": csrf_token,
        "iat": issued_at,
        "exp": issued_at + timedelta(minutes=settings.access_token_minutes),
    }
    token = jwt.encode(claims, settings.jwt_secret.get_secret_value(), algorithm=ALGORITHM)
    return token, csrf_token


def decode_access_token(token: str) -> AccessToken | None:
    try:
        claims = jwt.decode(
            token,
            get_settings().jwt_secret.get_secret_value(),
            algorithms=[ALGORITHM],
            options={"require": ["sub", "csrf", "exp"]},
        )
        return AccessToken(user_id=int(claims["sub"]), csrf_token=claims["csrf"])
    except (jwt.InvalidTokenError, ValueError):
        return None
