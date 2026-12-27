from __future__ import annotations

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from backend.app.commerce.deps import get_current_user
from backend.app.commerce.service import invalidate_pending_confirmations
from backend.app.core.config import settings
from backend.app.core.database import get_db
from backend.app.core.exceptions import AppError
from backend.app.core.rate_limit import enforce_rate_limit, get_client_ip
from backend.app.core.security import create_access_token, hash_password, utc_now, verify_password
from backend.app.models.entities import Cart, User, UserProfile
from backend.app.safety.rules import (
    city_center_coords,
    normalize_allergens,
    normalize_city,
    normalize_diet,
)
from backend.app.schemas.auth import (
    AuthResponse,
    LoginRequest,
    ProfileResponse,
    ProfileUpdateRequest,
    SignupRequest,
)

router = APIRouter(prefix="/api", tags=["auth", "profile"])


def _to_profile_response(user: User) -> ProfileResponse:
    p = user.profile
    return ProfileResponse(
        user_id=user.id,
        email=user.email,
        name=p.name,
        city=p.city,
        address_text=p.address_text,
        lat=p.lat,
        lng=p.lng,
        diet=p.diet,
        allergens=list(p.allergens),
        default_budget=p.default_budget,
        updated_at=p.updated_at,
    )


@router.post("/auth/signup", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def signup(request: Request, payload: SignupRequest, db: Session = Depends(get_db)) -> AuthResponse:
    enforce_rate_limit("signup", get_client_ip(request), limit=settings.rate_limit_signup_per_min)
    email = payload.email.strip().lower()
    city = normalize_city(payload.city)
    diet = normalize_diet(payload.diet)
    allergens = normalize_allergens(payload.allergens)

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

    existing = db.scalar(select(User.id).where(User.email == email))
    if existing is not None:
        raise AppError("An account with this email already exists.", status_code=409, code="EMAIL_EXISTS")

    user = User(
        email=email,
        password_hash=hash_password(payload.password),
        is_eval=False,
    )
    db.add(user)
    db.flush()

    profile = UserProfile(
        user_id=user.id,
        name=payload.name.strip(),
        city=city,
        address_text=payload.address_text.strip(),
        lat=lat,
        lng=lng,
        diet=diet,
        allergens=allergens,
        default_budget=payload.default_budget,
        updated_at=utc_now(),
    )
    cart = Cart(user_id=user.id, version=1)
    db.add(profile)
    db.add(cart)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            "An account with this email already exists.",
            status_code=409,
            code="EMAIL_EXISTS",
        ) from exc

    reloaded = db.scalar(
        select(User).options(joinedload(User.profile)).where(User.id == user.id)
    )
    assert reloaded is not None
    token = create_access_token(reloaded.id)
    return AuthResponse(token=token, user_id=reloaded.id, profile=_to_profile_response(reloaded))


@router.post("/auth/login", response_model=AuthResponse)
def login(request: Request, payload: LoginRequest, db: Session = Depends(get_db)) -> AuthResponse:
    enforce_rate_limit("login", get_client_ip(request), limit=settings.rate_limit_login_per_min)
    email = payload.email.strip().lower()
    user = db.scalar(
        select(User).options(joinedload(User.profile)).where(User.email == email)
    )
    if user is None or not verify_password(payload.password, user.password_hash):
        raise AppError(
            "Invalid email or password.",
            status_code=401,
            code="INVALID_CREDENTIALS",
        )
    token = create_access_token(user.id)
    return AuthResponse(token=token, user_id=user.id, profile=_to_profile_response(user))


@router.get("/profile", response_model=ProfileResponse)
def get_profile(current_user: User = Depends(get_current_user)) -> ProfileResponse:
    return _to_profile_response(current_user)


@router.put("/profile", response_model=ProfileResponse)
def update_profile(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    if (payload.lat is None) != (payload.lng is None):
        raise AppError(
            "Both lat and lng must be provided together.",
            status_code=422,
            code="INVALID_COORDINATES",
        )

    # Lock cart first to match transaction lock ordering across checkout operations.
    cart = db.scalar(select(Cart).where(Cart.user_id == current_user.id).with_for_update())
    profile = db.scalar(
        select(UserProfile).where(UserProfile.user_id == current_user.id).with_for_update()
    )
    assert profile is not None

    changed = False
    if payload.name is not None:
        profile.name = payload.name.strip()
        changed = True
    if payload.city is not None:
        new_city = normalize_city(payload.city)
        if new_city != profile.city:
            profile.city = new_city
            if payload.lat is None and payload.lng is None:
                profile.lat, profile.lng = city_center_coords(new_city)
            changed = True
    if payload.address_text is not None:
        profile.address_text = payload.address_text.strip()
        changed = True
    if payload.lat is not None and payload.lng is not None:
        profile.lat = payload.lat
        profile.lng = payload.lng
        changed = True
    if payload.diet is not None:
        profile.diet = normalize_diet(payload.diet)
        changed = True
    if payload.allergens is not None:
        profile.allergens = normalize_allergens(payload.allergens)
        changed = True
    if payload.clear_default_budget:
        profile.default_budget = None
        changed = True
    elif payload.default_budget is not None:
        profile.default_budget = payload.default_budget
        changed = True

    if changed:
        profile.updated_at = utc_now()
        if cart is not None:
            invalidate_pending_confirmations(db, cart.id)

    db.commit()

    reloaded = db.scalar(
        select(User).options(joinedload(User.profile)).where(User.id == current_user.id)
    )
    assert reloaded is not None
    return _to_profile_response(reloaded)
