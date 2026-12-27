from __future__ import annotations

from uuid import UUID

from fastapi import Depends, Header
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from backend.app.core.database import get_db
from backend.app.core.exceptions import AppError
from backend.app.core.security import decode_access_token
from backend.app.models.entities import User


def extract_bearer_token(authorization: str | None) -> str:
    if not authorization:
        raise AppError("Missing Authorization header.", status_code=401, code="UNAUTHORIZED")
    parts = authorization.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise AppError(
            "Invalid Authorization header format. Expected Bearer token.",
            status_code=401,
            code="INVALID_TOKEN",
        )
    return parts[1].strip()


def get_current_user(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    token = extract_bearer_token(authorization)
    user_id: UUID = decode_access_token(token)
    user = db.scalar(
        select(User)
        .options(joinedload(User.profile), joinedload(User.cart))
        .where(User.id == user_id)
    )
    if user is None or user.profile is None:
        raise AppError("Authenticated user not found.", status_code=401, code="INVALID_TOKEN")
    return user
