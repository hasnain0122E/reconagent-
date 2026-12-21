"""Password hashing (Argon2) and JWT access tokens."""

import uuid
from datetime import UTC, datetime, timedelta

import jwt
from pwdlib import PasswordHash

from app.config import get_settings

ALGORITHM = "HS256"
MIN_SECRET_BYTES = 32
_hasher = PasswordHash.recommended()  # Argon2id
# Checked when the email is unknown, so both failures take the same time.
_DUMMY_HASH = _hasher.hash("no-such-user")


class InvalidToken(Exception):
    pass


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    ok = _hasher.verify(password, password_hash or _DUMMY_HASH)
    return ok and password_hash is not None


def _secret() -> str:
    secret = get_settings().jwt_secret
    if len(secret.encode()) < MIN_SECRET_BYTES:
        raise RuntimeError(f"JWT_SECRET must be at least {MIN_SECRET_BYTES} bytes")
    return secret


def create_access_token(user_id: uuid.UUID, role: str, expires_in: timedelta | None = None) -> str:
    if expires_in is None:
        expires_in = timedelta(minutes=get_settings().jwt_expire_minutes)
    claims = {"sub": str(user_id), "role": role, "exp": datetime.now(UTC) + expires_in}
    return jwt.encode(claims, _secret(), algorithm=ALGORITHM)


def decode_user_id(token: str) -> uuid.UUID:
    try:
        claims = jwt.decode(
            token, _secret(), algorithms=[ALGORITHM], options={"require": ["exp", "sub"]}
        )
        return uuid.UUID(claims["sub"])
    except (jwt.PyJWTError, ValueError) as exc:
        raise InvalidToken from exc
