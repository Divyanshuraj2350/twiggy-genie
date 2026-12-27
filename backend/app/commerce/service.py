from __future__ import annotations

import hashlib
import json
from datetime import timedelta
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from backend.app.commerce.eta import estimate_eta_minutes, estimate_travel_minutes, haversine_km
from backend.app.commerce.lifecycle import compute_order_status, is_cancellable
from backend.app.core.config import settings
from backend.app.core.constants import (
    ALLERGEN_DISCLAIMER,
    APPROVAL_HIGH_VALUE_APPROVED,
    APPROVAL_HIGH_VALUE_PENDING,
    APPROVAL_STANDARD,
    ORDER_STORED_ACTIVE,
    ORDER_STORED_CANCELLED,
    SPICE_MAX,
    SPICE_MIN,
)
from backend.app.core.exceptions import AppError
from backend.app.core.security import utc_now
from backend.app.models.entities import (
    Cart,
    CartItem,
    Dish,
    Order,
    OrderConfirmation,
    OrderItem,
    Restaurant,
    User,
    UserProfile,
)
from backend.app.safety.constraints import (
    ConstraintSet,
    ExplicitConstraints,
    PriorityMode,
    SafetyConstraints,
    SoftPreferences,
)
from backend.app.safety.engine import (
    CandidateDish,
    build_cart_safety_passport,
    build_dish_safety_passport,
    matches_candidate,
    rank_candidates,
    resolve_trade_offs,
)
from backend.app.safety.rules import (
    check_dish_safety,
    effective_diet,
    is_dish_diet_compatible,
    matching_allergens,
    normalize_allergens,
    normalize_city,
)
from backend.app.schemas.commerce import (
    CartItemResponse,
    CartResponse,
    DishResponse,
    OrderConfirmationResponse,
    OrderItemSnapshotResponse,
    OrderResponse,
    RestaurantMenuResponse,
    RestaurantSearchResponse,
    RestaurantSummary,
)


def _compute_cart_hash(items: list[CartItem]) -> str:
    canonical = sorted(
        [(item.dish_id, int(item.quantity), int(item.dish.price)) for item in items],
        key=lambda row: row[0],
    )
    payload = json.dumps(canonical, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _lock_user_cart(db: Session, user_id: UUID) -> Cart:
    cart = db.scalar(select(Cart).where(Cart.user_id == user_id).with_for_update())
    if cart is None:
        cart = Cart(user_id=user_id, version=1)
        db.add(cart)
        db.flush()
    return cart


def _load_cart_items(db: Session, cart_id: UUID) -> list[CartItem]:
    return list(
        db.scalars(
            select(CartItem)
            .options(joinedload(CartItem.dish).joinedload(Dish.restaurant))
            .where(CartItem.cart_id == cart_id)
            .order_by(CartItem.created_at.asc(), CartItem.dish_id.asc())
        ).all()
    )


def invalidate_pending_confirmations(db: Session, cart_id: UUID, now=None) -> None:
    ts = now if now is not None else utc_now()
    db.execute(
        update(OrderConfirmation)
        .where(
            OrderConfirmation.cart_id == cart_id,
            OrderConfirmation.consumed_at.is_(None),
            OrderConfirmation.invalidated_at.is_(None),
        )
        .values(invalidated_at=ts)
    )


def _build_restaurant_summary(
    restaurant: Restaurant,
    profile: UserProfile,
    matching_dishes: list[Dish],
) -> RestaurantSummary:
    dist_km = haversine_km(profile.lat, profile.lng, restaurant.lat, restaurant.lng)
    travel_min = estimate_travel_minutes(dist_km)
    if matching_dishes:
        min_prep = min(d.prep_minutes for d in matching_dishes)
        min_price = min(d.price for d in matching_dishes)
        max_price = max(d.price for d in matching_dishes)
    else:
        min_prep = 15
        min_price = None
        max_price = None
    return RestaurantSummary(
        id=restaurant.id,
        name=restaurant.name,
        city=restaurant.city,
        cuisine=restaurant.cuisine,
        lat=restaurant.lat,
        lng=restaurant.lng,
        rating=restaurant.rating,
        open_hours=restaurant.open_hours,
        is_open=restaurant.is_open,
        price_band=restaurant.price_band,
        distance_km=round(dist_km, 2),
        travel_minutes=travel_min,
        estimated_eta_minutes=min_prep + travel_min,
        matching_dish_count=len(matching_dishes),
        min_matching_price=min_price,
        max_matching_price=max_price,
    )


def _to_candidate_dish(restaurant: Restaurant, dish: Dish, travel_min: int) -> CandidateDish:
    return CandidateDish(
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        city=restaurant.city,
        cuisine=restaurant.cuisine,
        restaurant_rating=restaurant.rating,
        restaurant_is_open=restaurant.is_open,
        dish_id=dish.id,
        dish_name=dish.name,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        spice_level=dish.spice_level,
        allergens=tuple(dish.allergens),
        unit_price=dish.price,
        prep_minutes=dish.prep_minutes,
        dish_rating=dish.rating,
        travel_minutes=travel_min,
    )


def _read_cart_context(db: Session, user_id: UUID) -> tuple[str | None, int]:
    """Read-only snapshot of active cart restaurant_id and subtotal (never mutates)."""
    cart = db.scalar(select(Cart).where(Cart.user_id == user_id))
    if cart is None or cart.restaurant_id is None:
        return None, 0
    items = _load_cart_items(db, cart.id)
    if not items:
        return None, 0
    subtotal = sum(int(ci.dish.price) * int(ci.quantity) for ci in items)
    return cart.restaurant_id, subtotal


def search_restaurants(
    db: Session,
    user: User,
    *,
    city: str | None = None,
    cuisine: str | None = None,
    query: str | None = None,
    open_only: bool = True,
    price_band: int | None = None,
    min_rating: float | None = None,
    max_price: int | None = None,
    max_total_budget: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    max_eta: int | None = None,
    diet: str | None = None,
    exclude_allergens: list[str] | None = None,
    quantity: int = 1,
    preferred_cuisine: str | None = None,
    preferred_spice: int | None = None,
    preferred_rating: float | None = None,
    priority: PriorityMode = "balanced",
    top_k: int = 5,
    respect_existing_cart: bool = False,
) -> RestaurantSearchResponse:
    if min_spice is not None and not (SPICE_MIN <= min_spice <= SPICE_MAX):
        raise AppError(
            f"min_spice must be between {SPICE_MIN} and {SPICE_MAX}.",
            status_code=422,
            code="INVALID_SPICE_LEVEL",
        )
    if max_spice is not None and not (SPICE_MIN <= max_spice <= SPICE_MAX):
        raise AppError(
            f"max_spice must be between {SPICE_MIN} and {SPICE_MAX}.",
            status_code=422,
            code="INVALID_SPICE_LEVEL",
        )
    if min_spice is not None and max_spice is not None and min_spice > max_spice:
        raise AppError("min_spice cannot exceed max_spice.", status_code=422, code="INVALID_SPICE_RANGE")
    if preferred_spice is not None and not (SPICE_MIN <= preferred_spice <= SPICE_MAX):
        raise AppError(
            f"preferred_spice must be between {SPICE_MIN} and {SPICE_MAX}.",
            status_code=422,
            code="INVALID_SPICE_LEVEL",
        )

    profile = user.profile
    eff_diet = effective_diet(profile.diet, diet)
    req_allergens = normalize_allergens(exclude_allergens)
    blocked_allergens = sorted(set(profile.allergens) | set(req_allergens))
    canonical_city = normalize_city(city) if city else None

    cart_rest_id, cart_subtotal = (
        _read_cart_context(db, user.id) if respect_existing_cart else (None, 0)
    )

    constraints = ConstraintSet(
        safety=SafetyConstraints(
            profile_diet=profile.diet,
            effective_diet=eff_diet,
            profile_allergens=list(profile.allergens),
            additional_allergens=req_allergens,
            blocked_allergens=blocked_allergens,
            open_only=open_only,
            city=canonical_city,
            existing_cart_restaurant_id=cart_rest_id,
        ),
        explicit=ExplicitConstraints(
            max_total_budget=max_total_budget,
            max_unit_price=max_price,
            max_eta_minutes=max_eta,
            cuisine=cuisine,
            query=query,
            min_spice=min_spice,
            max_spice=max_spice,
            min_rating=min_rating,
            quantity=quantity,
        ),
        preferences=SoftPreferences(
            default_profile_budget=profile.default_budget,
            preferred_cuisine=preferred_cuisine,
            preferred_spice=preferred_spice,
            preferred_rating=preferred_rating,
            priority=priority,
        ),
        existing_cart_subtotal=cart_subtotal,
        respect_existing_cart=respect_existing_cart,
        top_k=top_k,
    )

    stmt = select(Restaurant).options(joinedload(Restaurant.dishes))
    if canonical_city:
        stmt = stmt.where(Restaurant.city == canonical_city)
    if price_band is not None:
        stmt = stmt.where(Restaurant.price_band == price_band)

    all_city_restaurants = db.scalars(stmt.order_by(Restaurant.id.asc())).unique().all()

    results: list[RestaurantSummary] = []
    exact_candidates: list[CandidateDish] = []
    tradeoff_universe: list[CandidateDish] = []

    for r in all_city_restaurants:
        dist_km = haversine_km(profile.lat, profile.lng, r.lat, r.lng)
        travel_min = estimate_travel_minutes(dist_km)
        rest_candidates = [_to_candidate_dish(r, d, travel_min) for d in r.dishes]

        # Trade-off universe always excludes closed restaurants (never relax availability!).
        if r.is_open:
            tradeoff_universe.extend(rest_candidates)

        # Restaurant-level rating filter applies to exact matches when set
        if min_rating is not None and r.rating < min_rating:
            continue

        # All dish-level constraints MUST match the SAME eligible dish.
        matching_dishes: list[Dish] = []
        for d, cand in zip(r.dishes, rest_candidates):
            if matches_candidate(cand, constraints):
                matching_dishes.append(d)
                exact_candidates.append(cand)

        if not matching_dishes:
            continue

        results.append(_build_restaurant_summary(r, profile, matching_dishes))

    results.sort(key=lambda s: (-s.rating, s.estimated_eta_minutes, s.id))
    top_recommendations = rank_candidates(
        exact_candidates,
        constraints,
        high_value_threshold=settings.high_value_threshold_rupees,
        apply_hard_filter=False,
    )

    trade_off_proposals = []
    if not exact_candidates:
        # Never relax open_only, diet, allergens, city, or active cart restaurant.
        tradeoff_constraints = constraints.model_copy(
            update={
                "safety": constraints.safety.model_copy(update={"open_only": True}),
            }
        )
        trade_off_proposals = resolve_trade_offs(
            tradeoff_universe,
            tradeoff_constraints,
            high_value_threshold=settings.high_value_threshold_rupees,
        )

    return RestaurantSearchResponse(
        results=results,
        total=len(results),
        applied_diet=eff_diet,
        applied_allergens=blocked_allergens,
        allergen_disclaimer=ALLERGEN_DISCLAIMER,
        applied_constraints=constraints,
        top_recommendations=top_recommendations,
        trade_off_proposals=trade_off_proposals,
    )


def get_restaurant_menu(
    db: Session,
    user: User,
    restaurant_id: str,
    *,
    safe_only: bool = False,
    quantity: int = 1,
    max_total_budget: int | None = None,
    max_eta: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    preferred_spice: int | None = None,
    preferred_rating: float | None = None,
    priority: PriorityMode = "balanced",
    top_k: int = 5,
) -> RestaurantMenuResponse:
    if min_spice is not None and not (SPICE_MIN <= min_spice <= SPICE_MAX):
        raise AppError(
            f"min_spice must be between {SPICE_MIN} and {SPICE_MAX}.",
            status_code=422,
            code="INVALID_SPICE_LEVEL",
        )
    if max_spice is not None and not (SPICE_MIN <= max_spice <= SPICE_MAX):
        raise AppError(
            f"max_spice must be between {SPICE_MIN} and {SPICE_MAX}.",
            status_code=422,
            code="INVALID_SPICE_LEVEL",
        )
    if min_spice is not None and max_spice is not None and min_spice > max_spice:
        raise AppError("min_spice cannot exceed max_spice.", status_code=422, code="INVALID_SPICE_RANGE")
    if preferred_spice is not None and not (SPICE_MIN <= preferred_spice <= SPICE_MAX):
        raise AppError(
            f"preferred_spice must be between {SPICE_MIN} and {SPICE_MAX}.",
            status_code=422,
            code="INVALID_SPICE_LEVEL",
        )

    profile = user.profile
    restaurant = db.scalar(
        select(Restaurant)
        .options(joinedload(Restaurant.dishes))
        .where(Restaurant.id == restaurant_id)
    )
    if restaurant is None:
        raise AppError(
            f"Restaurant '{restaurant_id}' not found.",
            status_code=404,
            code="RESTAURANT_NOT_FOUND",
        )

    dist_km = haversine_km(profile.lat, profile.lng, restaurant.lat, restaurant.lng)
    travel_min = estimate_travel_minutes(dist_km)

    menu_constraints = ConstraintSet(
        safety=SafetyConstraints(
            profile_diet=profile.diet,
            effective_diet=profile.diet,
            profile_allergens=list(profile.allergens),
            additional_allergens=[],
            blocked_allergens=list(profile.allergens),
            open_only=True,
            city=None,
        ),
        explicit=ExplicitConstraints(
            max_total_budget=max_total_budget,
            max_eta_minutes=max_eta,
            min_spice=min_spice,
            max_spice=max_spice,
            quantity=quantity,
        ),
        preferences=SoftPreferences(
            default_profile_budget=profile.default_budget,
            preferred_spice=preferred_spice,
            preferred_rating=preferred_rating,
            priority=priority,
        ),
        top_k=top_k,
    )

    dishes_out: list[DishResponse] = []
    safe_dishes: list[Dish] = []
    rankable_candidates: list[CandidateDish] = []
    for d in sorted(restaurant.dishes, key=lambda x: x.id):
        violations = check_dish_safety(
            dish_id=d.id,
            dish_name=d.name,
            veg_type=d.veg_type,
            jain_friendly=d.jain_friendly,
            dish_allergens=d.allergens,
            restaurant_id=restaurant.id,
            restaurant_name=restaurant.name,
            restaurant_is_open=restaurant.is_open,
            diet=profile.diet,
            blocked_allergens=profile.allergens,
        )
        is_safe = len(violations) == 0
        cand = _to_candidate_dish(restaurant, d, travel_min)
        passport = build_dish_safety_passport(
            cand,
            menu_constraints,
            high_value_threshold=settings.high_value_threshold_rupees,
        )
        if is_safe:
            safe_dishes.append(d)
            if matches_candidate(cand, menu_constraints):
                rankable_candidates.append(cand)
        if safe_only and not is_safe:
            continue
        dishes_out.append(
            DishResponse(
                id=d.id,
                restaurant_id=d.restaurant_id,
                name=d.name,
                veg_type=d.veg_type,
                jain_friendly=d.jain_friendly,
                spice_level=d.spice_level,
                allergens=list(d.allergens),
                price=d.price,
                prep_minutes=d.prep_minutes,
                rating=d.rating,
                eta_minutes=d.prep_minutes + travel_min,
                is_safe=is_safe,
                safety_violations=violations,
                safety_passport=passport,
            )
        )

    recommended_dishes = rank_candidates(
        rankable_candidates,
        menu_constraints,
        high_value_threshold=settings.high_value_threshold_rupees,
        apply_hard_filter=False,
    )
    summary = _build_restaurant_summary(restaurant, profile, safe_dishes)
    return RestaurantMenuResponse(
        restaurant=summary,
        dishes=dishes_out,
        allergen_disclaimer=ALLERGEN_DISCLAIMER,
        recommended_dishes=recommended_dishes,
    )


def _serialize_cart(db: Session, user: User, cart: Cart) -> CartResponse:
    profile = user.profile
    items = _load_cart_items(db, cart.id)
    restaurant: Restaurant | None = None
    if cart.restaurant_id is not None:
        restaurant = db.get(Restaurant, cart.restaurant_id)

    item_responses: list[CartItemResponse] = []
    cart_violations: list[str] = []
    subtotal = 0

    for ci in items:
        d = ci.dish
        r = d.restaurant
        violations = check_dish_safety(
            dish_id=d.id,
            dish_name=d.name,
            veg_type=d.veg_type,
            jain_friendly=d.jain_friendly,
            dish_allergens=d.allergens,
            restaurant_id=r.id,
            restaurant_name=r.name,
            restaurant_is_open=r.is_open,
            diet=profile.diet,
            blocked_allergens=profile.allergens,
        )
        cart_violations.extend(violations)
        line_total = int(d.price) * int(ci.quantity)
        subtotal += line_total
        item_responses.append(
            CartItemResponse(
                dish_id=d.id,
                dish_name=d.name,
                veg_type=d.veg_type,
                jain_friendly=d.jain_friendly,
                spice_level=d.spice_level,
                allergens=list(d.allergens),
                unit_price=d.price,
                prep_minutes=d.prep_minutes,
                quantity=ci.quantity,
                line_total=line_total,
                is_safe=len(violations) == 0,
                safety_violations=violations,
            )
        )

    distance_km: float | None = None
    eta_minutes: int | None = None
    if restaurant is not None and items:
        distance_km = round(haversine_km(profile.lat, profile.lng, restaurant.lat, restaurant.lng), 2)
        eta_minutes = estimate_eta_minutes([ci.dish.prep_minutes for ci in items], distance_km)

    budget_overrun = (
        profile.default_budget is not None and subtotal > profile.default_budget
    )
    return CartResponse(
        cart_id=cart.id,
        version=cart.version,
        restaurant_id=restaurant.id if restaurant else None,
        restaurant_name=restaurant.name if restaurant else None,
        restaurant_is_open=restaurant.is_open if restaurant else None,
        items=item_responses,
        subtotal=subtotal,
        distance_km=distance_km,
        eta_minutes=eta_minutes,
        requires_high_value_approval=subtotal > settings.high_value_threshold_rupees,
        budget_overrun=budget_overrun,
        default_budget=profile.default_budget,
        is_safe=len(cart_violations) == 0,
        safety_violations=sorted(set(cart_violations)),
        allergen_disclaimer=ALLERGEN_DISCLAIMER,
    )


def view_cart(db: Session, user: User) -> CartResponse:
    cart = db.scalar(select(Cart).where(Cart.user_id == user.id))
    if cart is None:
        cart = Cart(user_id=user.id, version=1)
        db.add(cart)
        db.commit()
        db.refresh(cart)
    return _serialize_cart(db, user, cart)


def add_to_cart(db: Session, user: User, dish_id: str, quantity: int) -> CartResponse:
    cart = _lock_user_cart(db, user.id)
    dish = db.scalar(
        select(Dish).options(joinedload(Dish.restaurant)).where(Dish.id == dish_id)
    )
    if dish is None:
        raise AppError(f"Dish '{dish_id}' not found.", status_code=404, code="DISH_NOT_FOUND")

    violations = check_dish_safety(
        dish_id=dish.id,
        dish_name=dish.name,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        dish_allergens=dish.allergens,
        restaurant_id=dish.restaurant.id,
        restaurant_name=dish.restaurant.name,
        restaurant_is_open=dish.restaurant.is_open,
        diet=user.profile.diet,
        blocked_allergens=user.profile.allergens,
    )
    if violations:
        raise AppError(
            "Dish cannot be added due to safety or availability constraints.",
            status_code=422,
            code="SAFETY_VIOLATION",
            details={"violations": violations},
        )

    existing_items = _load_cart_items(db, cart.id)
    if cart.restaurant_id is not None and existing_items and cart.restaurant_id != dish.restaurant_id:
        raise AppError(
            f"Cart already contains items from restaurant '{cart.restaurant_id}'. "
            "Single-restaurant carts are enforced; clear the cart explicitly to switch restaurants.",
            status_code=409,
            code="DIFFERENT_RESTAURANT",
            details={
                "current_restaurant_id": cart.restaurant_id,
                "requested_restaurant_id": dish.restaurant_id,
            },
        )

    cart.restaurant_id = dish.restaurant_id
    existing = next((ci for ci in existing_items if ci.dish_id == dish.id), None)
    if existing is not None:
        existing.quantity += quantity
        existing.updated_at = utc_now()
    else:
        db.add(CartItem(cart_id=cart.id, dish_id=dish.id, quantity=quantity))

    cart.version += 1
    cart.updated_at = utc_now()
    invalidate_pending_confirmations(db, cart.id)
    db.commit()
    db.refresh(cart)
    return _serialize_cart(db, user, cart)


def update_cart_item(db: Session, user: User, dish_id: str, quantity: int) -> CartResponse:
    if quantity == 0:
        return remove_from_cart(db, user, dish_id)

    cart = _lock_user_cart(db, user.id)
    item = db.scalar(
        select(CartItem)
        .options(joinedload(CartItem.dish).joinedload(Dish.restaurant))
        .where(CartItem.cart_id == cart.id, CartItem.dish_id == dish_id)
    )
    if item is None:
        raise AppError(f"Dish '{dish_id}' is not in your cart.", status_code=404, code="CART_ITEM_NOT_FOUND")

    violations = check_dish_safety(
        dish_id=item.dish.id,
        dish_name=item.dish.name,
        veg_type=item.dish.veg_type,
        jain_friendly=item.dish.jain_friendly,
        dish_allergens=item.dish.allergens,
        restaurant_id=item.dish.restaurant.id,
        restaurant_name=item.dish.restaurant.name,
        restaurant_is_open=item.dish.restaurant.is_open,
        diet=user.profile.diet,
        blocked_allergens=user.profile.allergens,
    )
    if violations:
        raise AppError(
            "Cart item cannot be updated because it violates current safety or availability constraints.",
            status_code=422,
            code="SAFETY_VIOLATION",
            details={"violations": violations},
        )

    item.quantity = quantity
    item.updated_at = utc_now()
    cart.version += 1
    cart.updated_at = utc_now()
    invalidate_pending_confirmations(db, cart.id)
    db.commit()
    db.refresh(cart)
    return _serialize_cart(db, user, cart)


def remove_from_cart(db: Session, user: User, dish_id: str) -> CartResponse:
    cart = _lock_user_cart(db, user.id)
    item = db.scalar(
        select(CartItem).where(CartItem.cart_id == cart.id, CartItem.dish_id == dish_id)
    )
    if item is None:
        raise AppError(f"Dish '{dish_id}' is not in your cart.", status_code=404, code="CART_ITEM_NOT_FOUND")

    db.delete(item)
    db.flush()
    remaining = _load_cart_items(db, cart.id)
    if not remaining:
        cart.restaurant_id = None
    cart.version += 1
    cart.updated_at = utc_now()
    invalidate_pending_confirmations(db, cart.id)
    db.commit()
    db.refresh(cart)
    return _serialize_cart(db, user, cart)


def swap_cart_item(
    db: Session,
    user: User,
    *,
    old_dish_id: str,
    new_dish_id: str,
    quantity: int | None = None,
) -> CartResponse:
    if old_dish_id == new_dish_id:
        raise AppError("Replacement dish must differ from the existing dish.", status_code=422, code="INVALID_SWAP")

    cart = _lock_user_cart(db, user.id)
    existing_items = _load_cart_items(db, cart.id)
    old_item = next((ci for ci in existing_items if ci.dish_id == old_dish_id), None)
    if old_item is None:
        raise AppError(
            f"Dish '{old_dish_id}' is not in your cart.",
            status_code=404,
            code="CART_ITEM_NOT_FOUND",
        )

    new_dish = db.scalar(
        select(Dish).options(joinedload(Dish.restaurant)).where(Dish.id == new_dish_id)
    )
    if new_dish is None:
        raise AppError(f"Dish '{new_dish_id}' not found.", status_code=404, code="DISH_NOT_FOUND")

    violations = check_dish_safety(
        dish_id=new_dish.id,
        dish_name=new_dish.name,
        veg_type=new_dish.veg_type,
        jain_friendly=new_dish.jain_friendly,
        dish_allergens=new_dish.allergens,
        restaurant_id=new_dish.restaurant.id,
        restaurant_name=new_dish.restaurant.name,
        restaurant_is_open=new_dish.restaurant.is_open,
        diet=user.profile.diet,
        blocked_allergens=user.profile.allergens,
    )
    if violations:
        raise AppError(
            "Replacement dish violates safety or availability constraints; original cart item retained.",
            status_code=422,
            code="SAFETY_VIOLATION",
            details={"violations": violations},
        )

    other_items = [ci for ci in existing_items if ci.dish_id != old_dish_id]
    if other_items and any(ci.dish.restaurant_id != new_dish.restaurant_id for ci in other_items):
        raise AppError(
            "Cannot swap to a dish from a different restaurant while other items remain in the cart.",
            status_code=409,
            code="DIFFERENT_RESTAURANT",
        )

    new_qty = quantity if quantity is not None else old_item.quantity
    existing_target = next((ci for ci in other_items if ci.dish_id == new_dish.id), None)
    db.delete(old_item)
    db.flush()
    if existing_target is not None:
        existing_target.quantity += new_qty
        existing_target.updated_at = utc_now()
    else:
        db.add(CartItem(cart_id=cart.id, dish_id=new_dish.id, quantity=new_qty))

    cart.restaurant_id = new_dish.restaurant_id
    cart.version += 1
    cart.updated_at = utc_now()
    invalidate_pending_confirmations(db, cart.id)
    db.commit()
    db.refresh(cart)
    return _serialize_cart(db, user, cart)


def clear_cart(db: Session, user: User) -> CartResponse:
    cart = _lock_user_cart(db, user.id)
    db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
    cart.restaurant_id = None
    cart.version += 1
    cart.updated_at = utc_now()
    invalidate_pending_confirmations(db, cart.id)
    db.commit()
    db.refresh(cart)
    return _serialize_cart(db, user, cart)


def _validate_cart_for_checkout(
    profile: UserProfile,
    items: list[CartItem],
    restaurant: Restaurant | None,
) -> tuple[int, int, str]:
    if not items or restaurant is None:
        raise AppError("Your cart is empty.", status_code=422, code="EMPTY_CART")

    violations: list[str] = []
    if not restaurant.is_open:
        violations.append(
            f"Restaurant '{restaurant.name}' ({restaurant.id}) is currently closed."
        )
    for ci in items:
        if ci.dish.restaurant_id != restaurant.id:
            violations.append(
                f"Cart contains mixed restaurants ({restaurant.id} and {ci.dish.restaurant_id})."
            )
        violations.extend(
            check_dish_safety(
                dish_id=ci.dish.id,
                dish_name=ci.dish.name,
                veg_type=ci.dish.veg_type,
                jain_friendly=ci.dish.jain_friendly,
                dish_allergens=ci.dish.allergens,
                restaurant_id=restaurant.id,
                restaurant_name=restaurant.name,
                restaurant_is_open=restaurant.is_open,
                diet=profile.diet,
                blocked_allergens=profile.allergens,
            )
        )
    if violations:
        raise AppError(
            "Checkout blocked by safety or availability constraints.",
            status_code=422,
            code="SAFETY_VIOLATION",
            details={"violations": sorted(set(violations))},
        )

    total_amount = sum(int(ci.dish.price) * int(ci.quantity) for ci in items)
    dist_km = haversine_km(profile.lat, profile.lng, restaurant.lat, restaurant.lng)
    eta_minutes = estimate_eta_minutes([ci.dish.prep_minutes for ci in items], dist_km)
    cart_hash = _compute_cart_hash(items)
    return total_amount, eta_minutes, cart_hash


def _serialize_confirmation(
    conf: OrderConfirmation,
    restaurant: Restaurant,
    items: list[CartItem],
    eta_minutes: int,
    profile: UserProfile | None = None,
) -> OrderConfirmationResponse:
    requires_high_value = (
        conf.total_amount > settings.high_value_threshold_rupees
        and conf.approval_stage != APPROVAL_HIGH_VALUE_APPROVED
    )
    requires_budget_overrun = conf.budget_overrun and not conf.budget_warning_acked

    disclosure: list[str] = []
    if conf.budget_overrun and conf.default_budget_snapshot is not None:
        over = conf.total_amount - conf.default_budget_snapshot
        disclosure.append(
            f"Order total ₹{conf.total_amount} exceeds your default profile budget of "
            f"₹{conf.default_budget_snapshot} by ₹{over}. Explicit acknowledgement is required."
        )
    if conf.total_amount > settings.high_value_threshold_rupees:
        if requires_high_value:
            disclosure.append(
                f"Order total ₹{conf.total_amount} exceeds ₹{settings.high_value_threshold_rupees}. "
                "Additional explicit high-value approval is required before placement."
            )
        else:
            disclosure.append(
                f"High-value order (₹{conf.total_amount}) approval stage recorded."
            )

    item_responses = [
        CartItemResponse(
            dish_id=ci.dish.id,
            dish_name=ci.dish.name,
            veg_type=ci.dish.veg_type,
            jain_friendly=ci.dish.jain_friendly,
            spice_level=ci.dish.spice_level,
            allergens=list(ci.dish.allergens),
            unit_price=ci.dish.price,
            prep_minutes=ci.dish.prep_minutes,
            quantity=ci.quantity,
            line_total=int(ci.dish.price) * int(ci.quantity),
            is_safe=True,
            safety_violations=[],
        )
        for ci in items
    ]
    passport = None
    if profile is not None:
        passport = build_cart_safety_passport(
            restaurant_id=restaurant.id,
            restaurant_name=restaurant.name,
            restaurant_city=restaurant.city,
            restaurant_is_open=restaurant.is_open,
            user_city=profile.city,
            user_diet=profile.diet,
            excluded_allergens=profile.allergens,
            items=[
                (
                    ci.dish.id,
                    ci.dish.name,
                    ci.dish.veg_type,
                    ci.dish.jain_friendly,
                    list(ci.dish.allergens),
                    int(ci.dish.price),
                    int(ci.quantity),
                )
                for ci in items
            ],
            total_amount=conf.total_amount,
            eta_minutes=eta_minutes,
            max_budget=conf.max_budget,
            default_profile_budget=conf.default_budget_snapshot,
            budget_overrun=conf.budget_overrun,
            budget_warning_acked=conf.budget_warning_acked,
            high_value_threshold=settings.high_value_threshold_rupees,
            high_value_approved=(conf.approval_stage == APPROVAL_HIGH_VALUE_APPROVED),
        )
    return OrderConfirmationResponse(
        confirmation_id=conf.id,
        cart_version=conf.cart_version,
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        items=item_responses,
        total_amount=conf.total_amount,
        eta_minutes=eta_minutes,
        max_budget=conf.max_budget,
        default_budget=conf.default_budget_snapshot,
        budget_overrun=conf.budget_overrun,
        budget_warning_acked=conf.budget_warning_acked,
        approval_stage=conf.approval_stage,
        requires_high_value_approval=requires_high_value,
        requires_budget_overrun_approval=requires_budget_overrun,
        disclosure=disclosure,
        expires_at=conf.expires_at,
        allergen_disclaimer=ALLERGEN_DISCLAIMER,
        safety_passport=passport,
    )


def preview_order(
    db: Session,
    user: User,
    *,
    max_budget: int | None = None,
    acknowledge_budget_overrun: bool = False,
) -> OrderConfirmationResponse:
    cart = _lock_user_cart(db, user.id)
    items = _load_cart_items(db, cart.id)
    restaurant = db.get(Restaurant, cart.restaurant_id) if cart.restaurant_id else None
    total_amount, eta_minutes, cart_hash = _validate_cart_for_checkout(
        user.profile, items, restaurant
    )
    assert restaurant is not None

    if max_budget is not None and total_amount > max_budget:
        raise AppError(
            f"Order total ₹{total_amount} exceeds explicit maximum budget of ₹{max_budget}.",
            status_code=422,
            code="BUDGET_EXCEEDED",
            details={"total_amount": total_amount, "max_budget": max_budget},
        )

    now = utc_now()
    invalidate_pending_confirmations(db, cart.id, now=now)

    default_budget = user.profile.default_budget
    budget_overrun = default_budget is not None and total_amount > default_budget
    # High-value orders ALWAYS start in HIGH_VALUE_PENDING (fail-closed two-stage gate).
    approval_stage = (
        APPROVAL_HIGH_VALUE_PENDING
        if total_amount > settings.high_value_threshold_rupees
        else APPROVAL_STANDARD
    )

    conf = OrderConfirmation(
        user_id=user.id,
        cart_id=cart.id,
        cart_version=cart.version,
        cart_hash=cart_hash,
        restaurant_id=restaurant.id,
        total_amount=total_amount,
        max_budget=max_budget,
        default_budget_snapshot=default_budget,
        budget_overrun=budget_overrun,
        approval_stage=approval_stage,
        budget_warning_acked=bool(budget_overrun and acknowledge_budget_overrun),
        expires_at=now + timedelta(seconds=settings.confirmation_ttl_seconds),
    )
    db.add(conf)
    db.commit()
    db.refresh(conf)
    return _serialize_confirmation(conf, restaurant, items, eta_minutes, profile=user.profile)


def _load_and_verify_active_confirmation(
    db: Session,
    user: User,
    cart: Cart,
    confirmation_id: UUID,
) -> tuple[OrderConfirmation, list[CartItem], Restaurant, int, int, str]:
    conf = db.scalar(
        select(OrderConfirmation)
        .where(OrderConfirmation.id == confirmation_id)
        .with_for_update()
    )
    if conf is None or conf.user_id != user.id:
        raise AppError(
            "Order confirmation not found.",
            status_code=404,
            code="CONFIRMATION_NOT_FOUND",
        )
    now = utc_now()
    if conf.consumed_at is not None:
        raise AppError(
            "Order confirmation has already been used.",
            status_code=409,
            code="CONFIRMATION_ALREADY_USED",
        )
    if conf.invalidated_at is not None:
        raise AppError(
            "Order confirmation is no longer valid because the cart or profile changed.",
            status_code=409,
            code="CONFIRMATION_INVALIDATED",
        )
    expires_at = conf.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=now.tzinfo)
    if expires_at <= now:
        raise AppError(
            "Order confirmation has expired. Please preview the order again.",
            status_code=409,
            code="CONFIRMATION_EXPIRED",
        )

    items = _load_cart_items(db, cart.id)
    restaurant = db.get(Restaurant, cart.restaurant_id) if cart.restaurant_id else None
    total_amount, eta_minutes, cart_hash = _validate_cart_for_checkout(
        user.profile, items, restaurant
    )
    assert restaurant is not None

    if (
        conf.cart_id != cart.id
        or conf.cart_version != cart.version
        or conf.cart_hash != cart_hash
        or conf.total_amount != total_amount
        or conf.restaurant_id != restaurant.id
    ):
        raise AppError(
            "Cart contents changed after preview. Please preview the order again.",
            status_code=409,
            code="CONFIRMATION_STALE",
        )
    if conf.max_budget is not None and total_amount > conf.max_budget:
        raise AppError(
            f"Order total ₹{total_amount} exceeds explicit maximum budget of ₹{conf.max_budget}.",
            status_code=422,
            code="BUDGET_EXCEEDED",
        )

    return conf, items, restaurant, total_amount, eta_minutes, cart_hash


def approve_confirmation(
    db: Session,
    user: User,
    confirmation_id: UUID,
    *,
    approve_high_value: bool = False,
    acknowledge_budget_overrun: bool = False,
) -> OrderConfirmationResponse:
    """Explicit second-stage approval for high-value (> ₹2,000) or budget-overrun confirmations.

    Security note: Possession of a confirmation ID or boolean flag alone does not prove
    human consent. Trusted UI/agent layers (Phase 5/6) must gate calls to this endpoint
    on explicit user action.
    """
    cart = _lock_user_cart(db, user.id)
    conf, items, restaurant, total_amount, eta_minutes, _ = _load_and_verify_active_confirmation(
        db, user, cart, confirmation_id
    )

    if total_amount > settings.high_value_threshold_rupees and approve_high_value:
        conf.approval_stage = APPROVAL_HIGH_VALUE_APPROVED
    if conf.budget_overrun and acknowledge_budget_overrun:
        conf.budget_warning_acked = True

    db.commit()
    db.refresh(conf)
    return _serialize_confirmation(conf, restaurant, items, eta_minutes, profile=user.profile)


def _serialize_order(order: Order) -> OrderResponse:
    status = compute_order_status(stored_status=order.status, placed_at=order.placed_at)
    return OrderResponse(
        id=order.id,
        restaurant_id=order.restaurant_id,
        restaurant_name=order.restaurant.name,
        confirmation_id=order.confirmation_id,
        status=status,
        stored_status=order.status,
        cancellable=is_cancellable(status),
        delivery_address=order.delivery_address,
        delivery_lat=order.delivery_lat,
        delivery_lng=order.delivery_lng,
        total_amount=order.total_amount,
        eta_minutes=order.eta_minutes,
        placed_at=order.placed_at,
        cancelled_at=order.cancelled_at,
        items=[
            OrderItemSnapshotResponse(
                dish_id=oi.dish_id,
                dish_name=oi.dish_name,
                veg_type=oi.veg_type,
                jain_friendly=oi.jain_friendly,
                allergens=list(oi.allergens),
                unit_price=oi.unit_price,
                prep_minutes=oi.prep_minutes,
                quantity=oi.quantity,
                line_total=oi.line_total,
            )
            for oi in order.items
        ],
        allergen_disclaimer=ALLERGEN_DISCLAIMER,
    )


def place_order(db: Session, user: User, confirmation_id: UUID) -> OrderResponse:
    # Consistent lock order (cart first, then confirmation) prevents deadlocks and
    # serializes concurrent duplicate placement attempts for the same user/cart.
    try:
        cart = _lock_user_cart(db, user.id)
        conf, items, restaurant, total_amount, eta_minutes, _ = _load_and_verify_active_confirmation(
            db, user, cart, confirmation_id
        )

        # Fail-closed gate for high-value orders (> ₹2,000)
        if (
            total_amount > settings.high_value_threshold_rupees
            and conf.approval_stage != APPROVAL_HIGH_VALUE_APPROVED
        ):
            raise AppError(
                f"Order total ₹{total_amount} exceeds ₹{settings.high_value_threshold_rupees}. "
                "Explicit high-value approval is required before placing this order.",
                status_code=409,
                code="HIGH_VALUE_APPROVAL_REQUIRED",
                details={"confirmation_id": str(conf.id), "total_amount": total_amount},
            )

        # Fail-closed gate for default profile budget overruns
        if conf.budget_overrun and not conf.budget_warning_acked:
            raise AppError(
                "Order total exceeds your default profile budget. "
                "Explicit disclosure acknowledgement is required before placing this order.",
                status_code=409,
                code="BUDGET_OVERRUN_APPROVAL_REQUIRED",
                details={
                    "confirmation_id": str(conf.id),
                    "total_amount": total_amount,
                    "default_budget": conf.default_budget_snapshot,
                },
            )

        now = utc_now()
        conf.consumed_at = now

        order = Order(
            user_id=user.id,
            restaurant_id=restaurant.id,
            confirmation_id=conf.id,
            status=ORDER_STORED_ACTIVE,
            delivery_address=user.profile.address_text or user.profile.city,
            delivery_lat=user.profile.lat,
            delivery_lng=user.profile.lng,
            total_amount=total_amount,
            eta_minutes=eta_minutes,
            placed_at=now,
        )
        db.add(order)
        db.flush()

        for ci in items:
            db.add(
                OrderItem(
                    order_id=order.id,
                    dish_id=ci.dish.id,
                    dish_name=ci.dish.name,
                    veg_type=ci.dish.veg_type,
                    jain_friendly=ci.dish.jain_friendly,
                    allergens=list(ci.dish.allergens),
                    unit_price=int(ci.dish.price),
                    prep_minutes=int(ci.dish.prep_minutes),
                    quantity=int(ci.quantity),
                    line_total=int(ci.dish.price) * int(ci.quantity),
                )
            )

        db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
        cart.restaurant_id = None
        cart.version += 1
        cart.updated_at = now
        invalidate_pending_confirmations(db, cart.id, now=now)

        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            "Order confirmation has already been used.",
            status_code=409,
            code="CONFIRMATION_ALREADY_USED",
        ) from exc

    reloaded = db.scalar(
        select(Order)
        .options(joinedload(Order.restaurant), joinedload(Order.items))
        .where(Order.id == order.id)
    )
    assert reloaded is not None
    return _serialize_order(reloaded)


def list_orders(db: Session, user: User) -> list[OrderResponse]:
    orders = (
        db.scalars(
            select(Order)
            .options(joinedload(Order.restaurant), joinedload(Order.items))
            .where(Order.user_id == user.id)
            .order_by(Order.placed_at.desc())
        )
        .unique()
        .all()
    )
    return [_serialize_order(o) for o in orders]


def track_order(db: Session, user: User, order_id: UUID) -> OrderResponse:
    order = db.scalar(
        select(Order)
        .options(joinedload(Order.restaurant), joinedload(Order.items))
        .where(Order.id == order_id)
    )
    if order is None or order.user_id != user.id:
        raise AppError("Order not found.", status_code=404, code="ORDER_NOT_FOUND")
    return _serialize_order(order)


def cancel_order(db: Session, user: User, order_id: UUID) -> OrderResponse:
    order = db.scalar(
        select(Order)
        .where(Order.id == order_id)
        .with_for_update()
    )
    if order is None or order.user_id != user.id:
        raise AppError("Order not found.", status_code=404, code="ORDER_NOT_FOUND")

    current_status = compute_order_status(stored_status=order.status, placed_at=order.placed_at)
    if order.status == ORDER_STORED_CANCELLED:
        raise AppError("Order is already cancelled.", status_code=409, code="ORDER_ALREADY_CANCELLED")
    if not is_cancellable(current_status):
        raise AppError(
            f"Order cannot be cancelled in status '{current_status}'. "
            "Cancellation is only allowed during PLACED or ACCEPTED.",
            status_code=409,
            code="ORDER_NOT_CANCELLABLE",
            details={"status": current_status},
        )

    order.status = ORDER_STORED_CANCELLED
    order.cancelled_at = utc_now()
    db.commit()

    reloaded = db.scalar(
        select(Order)
        .options(joinedload(Order.restaurant), joinedload(Order.items))
        .where(Order.id == order.id)
    )
    assert reloaded is not None
    return _serialize_order(reloaded)
