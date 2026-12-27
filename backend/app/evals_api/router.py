from __future__ import annotations

import secrets
import uuid

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.core.database import get_db
from backend.app.core.exceptions import AppError
from backend.app.core.rate_limit import enforce_rate_limit, get_client_ip
from backend.app.core.security import create_access_token, hash_password, utc_now
from backend.app.models.entities import Cart, User, UserProfile
from backend.app.safety.rules import (
    city_center_coords,
    normalize_allergens,
    normalize_city,
    normalize_diet,
)
from backend.app.schemas.auth import EvalTokenRequest, EvalTokenResponse

router = APIRouter(prefix="/api/eval", tags=["eval"])


@router.post("/token", response_model=EvalTokenResponse)
def create_eval_token(
    request: Request,
    payload: EvalTokenRequest,
    db: Session = Depends(get_db),
) -> EvalTokenResponse:
    """Create a fresh isolated normal user account for automated evaluation.

    Zero elevated privileges and zero bypassed guardrails.
    """
    enforce_rate_limit(
        "eval_token",
        get_client_ip(request),
        limit=settings.rate_limit_eval_token_per_min,
    )
    diet = normalize_diet(payload.diet)
    allergens = normalize_allergens(payload.allergens)
    city = normalize_city(payload.city)

    if (payload.lat is None) != (payload.lng is None):
        raise AppError(
            "Both lat and lng must be provided together, or omit both for city-center coordinates.",
            status_code=422,
            code="INVALID_COORDINATES",
        )
    if payload.lat is not None and payload.lng is not None:
        lat, lng = payload.lat, payload.lng
    else:
        lat, lng = city_center_coords(city)

    user_id = uuid.uuid4()
    user = User(
        id=user_id,
        email=f"eval-{user_id}@eval.twiggy-genie.local",
        password_hash=hash_password(secrets.token_urlsafe(32)),
        is_eval=True,
    )
    profile = UserProfile(
        user_id=user_id,
        name=f"Eval User {str(user_id)[:8]}",
        city=city,
        address_text=f"{city} City Center",
        lat=lat,
        lng=lng,
        diet=diet,
        allergens=allergens,
        default_budget=payload.budget,
        updated_at=utc_now(),
    )
    cart = Cart(user_id=user_id, version=1)

    db.add(user)
    db.flush()
    db.add(profile)
    db.add(cart)
    db.commit()

    token = create_access_token(user_id)
    return EvalTokenResponse(token=token)
