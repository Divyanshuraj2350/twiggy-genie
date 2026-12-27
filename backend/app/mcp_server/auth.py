from __future__ import annotations

import logging
from uuid import UUID

import anyio
import jwt
from mcp.server.auth.provider import AccessToken, TokenVerifier
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from backend.app.core.config import settings
from backend.app.core.database import SessionLocal
from backend.app.core.exceptions import AppError
from backend.app.core.security import decode_access_token
from backend.app.models.entities import User

logger = logging.getLogger(__name__)


def _verify_user_exists(user_id: UUID) -> bool:
    with SessionLocal() as db:
        found = db.scalar(select(User.id).where(User.id == user_id))
        return found is not None


class TwiggyJWTTokenVerifier(TokenVerifier):
    """Verify bearer JWTs using the existing Phase 2 HS256 auth logic.

    Never logs raw bearer tokens or credentials.
    """

    async def verify_token(self, token: str) -> AccessToken | None:
        if not token or not token.strip():
            return None
        try:
            user_id = decode_access_token(token.strip())
            # Decode exp claim cleanly for AccessToken metadata (already validated above).
            payload = jwt.decode(
                token.strip(),
                settings.jwt_secret,
                algorithms=[settings.jwt_algorithm],
                options={"verify_exp": True, "require": ["sub", "exp"]},
            )
            exp = int(payload["exp"])
        except (AppError, jwt.PyJWTError, ValueError, KeyError):
            return None

        try:
            exists = await anyio.to_thread.run_sync(_verify_user_exists, user_id)
        except Exception:
            logger.warning("Database error while verifying MCP bearer token subject.")
            return None

        if not exists:
            return None

        return AccessToken(
            token=token.strip(),
            client_id=str(user_id),
            scopes=[],
            expires_at=exp,
            subject=str(user_id),
        )


def load_authenticated_user(db: Session, user_id: UUID) -> User:
    user = db.scalar(
        select(User)
        .options(joinedload(User.profile), joinedload(User.cart))
        .where(User.id == user_id)
    )
    if user is None or user.profile is None:
        raise AppError("Authenticated user not found.", status_code=401, code="INVALID_TOKEN")
    return user
