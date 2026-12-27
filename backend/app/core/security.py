from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import jwt
from pwdlib import PasswordHash

from backend.app.core.config import settings
from backend.app.core.exceptions import AppError

password_hasher = PasswordHash.recommended()


def utc_now() -> datetime:
    return datetime.now(UTC)


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return password_hasher.verify(plain_password, hashed_password)
    except Exception:
        return False


def create_access_token(user_id: UUID, expires_minutes: int | None = None) -> str:
    now = utc_now()
    expire_delta = timedelta(
        minutes=expires_minutes if expires_minutes is not None else settings.access_token_expire_minutes
    )
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "iat": int(now.timestamp()),
        "exp": int((now + expire_delta).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> UUID:
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "exp"]},
        )
        sub = payload.get("sub")
        if not isinstance(sub, str):
            raise ValueError("Missing subject claim")
        return UUID(sub)
    except (jwt.PyJWTError, ValueError) as exc:
        raise AppError(
            "Invalid or expired authentication token.",
            status_code=401,
            code="INVALID_TOKEN",
        ) from exc
