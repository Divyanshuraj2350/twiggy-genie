from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from backend.app.commerce.eta import estimate_eta_minutes, haversine_km
from backend.app.core.config import settings
from backend.app.core.constants import ALLERGEN_DISCLAIMER, MAX_ITEM_QUANTITY
from backend.app.models.entities import Cart, Dish, Restaurant, User
from backend.app.safety.constraints import (
    PassportCheck,
    SafetyPassport,
)
from backend.app.safety.rules import (
    effective_diet,
    is_dish_diet_compatible,
    matching_allergens,
    normalize_allergens,
    normalize_city,
    normalize_diet,
)


class GroupMemberSpec(BaseModel):
    """One member's dietary and quantity requirement inside a single-restaurant group order."""

    label: str = Field(min_length=1, max_length=60, description="Member label, e.g. 'Person 1 (Jain)'.")
    diet: str = Field(description="Dietary requirement: veg, jain, eggetarian, or nonveg.")
    allergens: list[str] = Field(default_factory=list, description="Allergens declared by this member.")
    quantity: int = Field(default=1, ge=1, le=20, description="Dish quantity for this member.")
    preferred_query: str | None = Field(
        default=None,
        max_length=80,
        description="Optional dish name keyword preference for this member.",
    )


class GroupAssignment(BaseModel):
    member_label: str
    member_diet: str
    effective_diet: str
    dish_id: str
    dish_name: str
    veg_type: str
    jain_friendly: bool
    allergens: list[str]
    spice_level: int
    unit_price: int
    quantity: int
    line_total: int


class GroupPlanOption(BaseModel):
    restaurant_id: str
    restaurant_name: str
    city: str
    cuisine: str
    restaurant_rating: float
    is_open: bool
    eta_minutes: int
    assignments: list[GroupAssignment]
    combined_total: int
    shared_budget: int | None = None
    remaining_budget: int | None = None
    excluded_group_allergens: list[str]
    effective_account_diet: str
    safety_passport: SafetyPassport
    is_authorized_order: bool = False


class GroupTradeOffProposal(BaseModel):
    relaxed_constraint: Literal["shared_budget"] = "shared_budget"
    original_budget: int
    proposed_budget: int
    overage_rupees: int
    delta_summary: str
    requires_explicit_acceptance: bool = True
    is_proposal_only: bool = True
    plan: GroupPlanOption


class GroupPlanResponse(BaseModel):
    group_size: int
    city: str
    shared_budget: int | None = None
    account_profile_diet: str
    account_profile_allergens: list[str]
    effective_group_allergens: list[str]
    plans: list[GroupPlanOption] = Field(default_factory=list)
    conflict_code: str | None = None
    conflict_reason: str | None = None
    trade_off_proposals: list[GroupTradeOffProposal] = Field(default_factory=list)
    allergen_disclaimer: str = ALLERGEN_DISCLAIMER


def _build_group_passport(
    *,
    restaurant: Restaurant,
    assignments: list[GroupAssignment],
    account_diet: str,
    excluded_allergens: list[str],
    combined_total: int,
    shared_budget: int | None,
    default_profile_budget: int | None,
    eta_minutes: int,
    city_match: bool,
    evaluation_scope: Literal["exact_match", "proposed_trade_off"] = "exact_match",
    relaxed_constraint: str | None = None,
) -> SafetyPassport:
    declared = sorted({a for item in assignments for a in item.allergens})
    total_qty = sum(item.quantity for item in assignments)
    dish_diets = sorted({item.veg_type for item in assignments})
    all_jain = all(item.jain_friendly for item in assignments)
    allergen_hits = matching_allergens(declared, excluded_allergens)
    budget_overrun = default_profile_budget is not None and combined_total > default_profile_budget
    high_value = combined_total > settings.high_value_threshold_rupees

    required_approvals: list[str] = []
    if evaluation_scope == "proposed_trade_off":
        required_approvals.append("trade_off_acceptance")
    if budget_overrun:
        required_approvals.append("budget_overrun_acknowledgement")
    if high_value:
        required_approvals.append("high_value_approval")

    budget_ok = shared_budget is None or combined_total <= shared_budget
    checks = [
        PassportCheck(
            name="group_diet",
            status="satisfied",
            summary="Every assigned dish satisfies both its member diet and the account profile diet.",
            expected=account_diet,
            actual=",".join(dish_diets),
        ),
        PassportCheck(
            name="group_allergens",
            status="violated" if allergen_hits else ("satisfied" if excluded_allergens else "not_requested"),
            summary=(
                f"Violates group allergen exclusions: {', '.join(allergen_hits)}."
                if allergen_hits
                else (
                    f"All dishes exclude combined group allergens: {', '.join(excluded_allergens)}."
                    if excluded_allergens
                    else "No group or profile allergens configured."
                )
            ),
            expected=",".join(excluded_allergens) if excluded_allergens else None,
            actual=",".join(declared) if declared else "none",
        ),
        PassportCheck(
            name="restaurant_availability",
            status="satisfied" if restaurant.is_open else "violated",
            summary="Single open restaurant for entire group." if restaurant.is_open else "Restaurant is closed.",
        ),
        PassportCheck(
            name="shared_budget",
            status="not_requested" if shared_budget is None else ("satisfied" if budget_ok else "approval_required"),
            summary=(
                "No explicit shared budget specified."
                if shared_budget is None
                else (
                    f"Combined total ₹{combined_total} is within shared budget ₹{shared_budget}."
                    if budget_ok
                    else f"Combined total ₹{combined_total} exceeds shared budget ₹{shared_budget} by ₹{combined_total - shared_budget}."
                )
            ),
            expected=f"<= ₹{shared_budget}" if shared_budget is not None else None,
            actual=f"₹{combined_total}",
        ),
    ]
    if evaluation_scope == "proposed_trade_off":
        checks.append(
            PassportCheck(
                name="evaluation_scope",
                status="approval_required",
                summary=f"Proposed trade-off relaxing {relaxed_constraint}. Not an exact match or authorized order.",
            )
        )

    overall: Literal["satisfied", "violated", "approval_required"] = "satisfied"
    if allergen_hits or not restaurant.is_open or not city_match:
        overall = "violated"
    elif required_approvals:
        overall = "approval_required"

    return SafetyPassport(
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        dish_ids=[a.dish_id for a in assignments],
        user_diet=account_diet,
        dish_diet_types=dish_diets,
        jain_friendly=all_jain,
        excluded_allergens=excluded_allergens,
        declared_allergens=declared,
        allergen_status="violated" if allergen_hits else ("satisfied" if excluded_allergens else "not_requested"),
        restaurant_open=bool(restaurant.is_open),
        city_compatible="satisfied" if city_match else "violated",
        quantity=total_qty,
        unit_price=None,
        total_price=combined_total,
        explicit_budget_limit=shared_budget,
        remaining_budget=(shared_budget - combined_total) if shared_budget is not None else None,
        default_profile_budget=default_profile_budget,
        budget_overrun=budget_overrun,
        estimated_eta_minutes=eta_minutes,
        required_approvals=required_approvals,
        overall_status=overall,
        evaluation_scope=evaluation_scope,
        relaxed_constraint=relaxed_constraint,
        is_authorized_order=False,
        checks=checks,
    )


def _pick_dishes_for_restaurant(
    restaurant: Restaurant,
    members: Sequence[GroupMemberSpec],
    *,
    account_diet: str,
    group_allergens: list[str],
    shared_budget: int | None,
) -> tuple[list[GroupAssignment] | None, int | None]:
    """Deterministically assign one safe dish per member at one open restaurant.

    Returns (assignments, combined_total) or (None, cheapest_possible_total).
    Never relaxes member diet, account profile diet, or group allergens.
    """
    safe_per_member: list[list[Dish]] = []
    member_eff_diets: list[str] = []

    for member in members:
        m_diet = effective_diet(account_diet, normalize_diet(member.diet))
        member_eff_diets.append(m_diet)
        eligible = [
            d
            for d in restaurant.dishes
            if is_dish_diet_compatible(d.veg_type, d.jain_friendly, m_diet)
            and not matching_allergens(d.allergens or [], group_allergens)
        ]
        if not eligible:
            return None, None

        q = (member.preferred_query or "").strip().lower()
        # Sort by: query match (when provided), then cheapest when budget is tight else highest rating, then dish ID.
        eligible.sort(
            key=lambda d: (
                0 if (q and q in d.name.lower()) else 1,
                d.price if shared_budget is not None else -d.rating,
                -d.rating if shared_budget is not None else d.price,
                d.id,
            )
        )
        safe_per_member.append(eligible)

    # First compute strict minimum cost across all members (proves feasibility deterministically).
    cheapest_total = sum(
        min(cands, key=lambda d: (d.price, d.id)).price * members[idx].quantity
        for idx, cands in enumerate(safe_per_member)
    )

    if shared_budget is not None and cheapest_total > shared_budget:
        return None, cheapest_total

    # Greedy assignment favoring dish variety across members while guaranteeing budget feasibility.
    used_dish_ids: set[str] = set()
    chosen: list[Dish] = []
    min_remaining = [
        min(safe_per_member[j], key=lambda d: (d.price, d.id)).price * members[j].quantity
        for j in range(len(members))
    ]
    running_total = 0

    for idx, cands in enumerate(safe_per_member):
        qty = members[idx].quantity
        future_min = sum(min_remaining[idx + 1 :])
        budget_room = (shared_budget - running_total - future_min) if shared_budget is not None else None

        feasible = [
            d for d in cands if budget_room is None or (d.price * qty) <= budget_room
        ]
        # Prefer distinct dish if feasible, otherwise allow sharing same safe dish.
        distinct = [d for d in feasible if d.id not in used_dish_ids]
        pool = distinct if distinct else feasible
        pick = pool[0]
        chosen.append(pick)
        used_dish_ids.add(pick.id)
        running_total += pick.price * qty

    assignments = [
        GroupAssignment(
            member_label=members[idx].label,
            member_diet=normalize_diet(members[idx].diet),
            effective_diet=member_eff_diets[idx],
            dish_id=chosen[idx].id,
            dish_name=chosen[idx].name,
            veg_type=chosen[idx].veg_type,
            jain_friendly=bool(chosen[idx].jain_friendly),
            allergens=sorted(chosen[idx].allergens or []),
            spice_level=int(chosen[idx].spice_level),
            unit_price=int(chosen[idx].price),
            quantity=int(members[idx].quantity),
            line_total=int(chosen[idx].price) * int(members[idx].quantity),
        )
        for idx in range(len(members))
    ]
    return assignments, running_total


def plan_group_order(
    db: Session,
    user: User,
    members: Sequence[GroupMemberSpec],
    *,
    city: str | None = None,
    shared_budget: int | None = None,
    shared_allergens: Sequence[str] | None = None,
    top_k: int = 3,
    respect_existing_cart: bool = True,
) -> GroupPlanResponse:
    """Deterministically plan a safe single-restaurant group order.

    Enforces:
    - Conservative allergen exclusion: union of account profile, shared, and all member allergens.
    - Account diet floor: no member assignment can weaken user.profile.diet.
    - Individual member dietary compatibility.
    - Single open restaurant (respects active cart restaurant if non-empty).
    - Quantity-aware explicit shared budget enforcement.
    """
    profile = user.profile
    target_city = normalize_city(city or profile.city)
    account_diet = normalize_diet(profile.diet)

    norm_profile_algs = normalize_allergens(profile.allergens or [])
    norm_shared_algs = normalize_allergens(shared_allergens or [])
    member_algs: list[str] = []
    for m in members:
        member_algs.extend(normalize_allergens(m.allergens))
        normalize_diet(m.diet)
        if m.quantity < 1 or m.quantity > MAX_ITEM_QUANTITY:
            raise ValueError(f"Member quantity must be between 1 and {MAX_ITEM_QUANTITY}.")
    group_allergens = sorted(set(norm_profile_algs) | set(norm_shared_algs) | set(member_algs))

    active_rest_id: str | None = None
    if respect_existing_cart:
        cart = db.scalar(
            select(Cart).options(selectinload(Cart.items)).where(Cart.user_id == user.id)
        )
        if cart and cart.items and cart.restaurant_id:
            active_rest_id = cart.restaurant_id

    stmt = (
        select(Restaurant)
        .options(selectinload(Restaurant.dishes))
        .where(Restaurant.city == target_city, Restaurant.is_open.is_(True))
    )
    if active_rest_id:
        stmt = stmt.where(Restaurant.id == active_rest_id)
    restaurants = list(db.scalars(stmt).all())

    if not restaurants:
        return GroupPlanResponse(
            group_size=len(members),
            city=target_city,
            shared_budget=shared_budget,
            account_profile_diet=account_diet,
            account_profile_allergens=norm_profile_algs,
            effective_group_allergens=group_allergens,
            conflict_code="EXISTING_CART_CONFLICT" if active_rest_id else "NO_OPEN_RESTAURANT",
            conflict_reason=(
                "No open restaurant matches your active cart in this city."
                if active_rest_id
                else f"No open restaurants available in {target_city}."
            ),
        )

    plans: list[GroupPlanOption] = []
    best_over_budget: tuple[int, Restaurant, list[GroupAssignment], int] | None = None
    any_diet_allergen_feasible = False

    for rest in restaurants:
        distance = haversine_km(profile.lat, profile.lng, rest.lat, rest.lng)
        assignments, total = _pick_dishes_for_restaurant(
            rest,
            members,
            account_diet=account_diet,
            group_allergens=group_allergens,
            shared_budget=shared_budget,
        )
        if assignments is not None and total is not None:
            any_diet_allergen_feasible = True
            prep_list = [d.prep_minutes for d in rest.dishes if d.id in {a.dish_id for a in assignments}]
            eta = estimate_eta_minutes(prep_list, distance)
            passport = _build_group_passport(
                restaurant=rest,
                assignments=assignments,
                account_diet=account_diet,
                excluded_allergens=group_allergens,
                combined_total=total,
                shared_budget=shared_budget,
                default_profile_budget=profile.default_budget,
                eta_minutes=eta,
                city_match=rest.city == target_city,
            )
            plans.append(
                GroupPlanOption(
                    restaurant_id=rest.id,
                    restaurant_name=rest.name,
                    city=rest.city,
                    cuisine=rest.cuisine,
                    restaurant_rating=float(rest.rating),
                    is_open=bool(rest.is_open),
                    eta_minutes=eta,
                    assignments=assignments,
                    combined_total=total,
                    shared_budget=shared_budget,
                    remaining_budget=(shared_budget - total) if shared_budget is not None else None,
                    excluded_group_allergens=group_allergens,
                    effective_account_diet=account_diet,
                    safety_passport=passport,
                )
            )
        elif total is not None and shared_budget is not None:
            # Restaurant satisfies all diets + allergens, only exceeds shared_budget.
            any_diet_allergen_feasible = True
            if best_over_budget is None or total < best_over_budget[0]:
                unbounded_assignments, unbounded_total = _pick_dishes_for_restaurant(
                    rest,
                    members,
                    account_diet=account_diet,
                    group_allergens=group_allergens,
                    shared_budget=None,
                )
                # Use strictly cheapest feasible combo for minimal budget overage proposal.
                cheap_assignments: list[GroupAssignment] = []
                cheap_total = 0
                for idx, m in enumerate(members):
                    m_diet = effective_diet(account_diet, normalize_diet(m.diet))
                    elig = sorted(
                        (
                            d
                            for d in rest.dishes
                            if is_dish_diet_compatible(d.veg_type, d.jain_friendly, m_diet)
                            and not matching_allergens(d.allergens or [], group_allergens)
                        ),
                        key=lambda d: (d.price, -d.rating, d.id),
                    )
                    pick = elig[0]
                    lt = int(pick.price) * int(m.quantity)
                    cheap_total += lt
                    cheap_assignments.append(
                        GroupAssignment(
                            member_label=m.label,
                            member_diet=normalize_diet(m.diet),
                            effective_diet=m_diet,
                            dish_id=pick.id,
                            dish_name=pick.name,
                            veg_type=pick.veg_type,
                            jain_friendly=bool(pick.jain_friendly),
                            allergens=sorted(pick.allergens or []),
                            spice_level=int(pick.spice_level),
                            unit_price=int(pick.price),
                            quantity=int(m.quantity),
                            line_total=lt,
                        )
                    )
                _ = (unbounded_assignments, unbounded_total)
                prep_list = [d.prep_minutes for d in rest.dishes if d.id in {a.dish_id for a in cheap_assignments}]
                eta = estimate_eta_minutes(prep_list, distance)
                best_over_budget = (cheap_total, rest, cheap_assignments, eta)

    plans.sort(
        key=lambda p: (
            p.combined_total,
            p.eta_minutes,
            -p.restaurant_rating,
            p.restaurant_id,
        )
    )

    if plans:
        return GroupPlanResponse(
            group_size=len(members),
            city=target_city,
            shared_budget=shared_budget,
            account_profile_diet=account_diet,
            account_profile_allergens=norm_profile_algs,
            effective_group_allergens=group_allergens,
            plans=plans[: max(1, min(top_k, 5))],
        )

    if not any_diet_allergen_feasible:
        return GroupPlanResponse(
            group_size=len(members),
            city=target_city,
            shared_budget=shared_budget,
            account_profile_diet=account_diet,
            account_profile_allergens=norm_profile_algs,
            effective_group_allergens=group_allergens,
            conflict_code="DIET_OR_ALLERGEN_CONFLICT",
            conflict_reason=(
                "No single open restaurant can satisfy every member's dietary requirement "
                f"while excluding all group allergens ({', '.join(group_allergens) or 'none'}). "
                "Allergy and dietary restrictions are never relaxed."
            ),
        )

    # Only budget prevented a match — propose minimum budget relaxation requiring explicit acceptance.
    proposals: list[GroupTradeOffProposal] = []
    if best_over_budget is not None and shared_budget is not None:
        cheap_total, rest, cheap_assignments, eta = best_over_budget
        overage = cheap_total - shared_budget
        passport = _build_group_passport(
            restaurant=rest,
            assignments=cheap_assignments,
            account_diet=account_diet,
            excluded_allergens=group_allergens,
            combined_total=cheap_total,
            shared_budget=cheap_total,
            default_profile_budget=profile.default_budget,
            eta_minutes=eta,
            city_match=rest.city == target_city,
            evaluation_scope="proposed_trade_off",
            relaxed_constraint="shared_budget",
        )
        prop_plan = GroupPlanOption(
            restaurant_id=rest.id,
            restaurant_name=rest.name,
            city=rest.city,
            cuisine=rest.cuisine,
            restaurant_rating=float(rest.rating),
            is_open=bool(rest.is_open),
            eta_minutes=eta,
            assignments=cheap_assignments,
            combined_total=cheap_total,
            shared_budget=cheap_total,
            remaining_budget=0,
            excluded_group_allergens=group_allergens,
            effective_account_diet=account_diet,
            safety_passport=passport,
        )
        proposals.append(
            GroupTradeOffProposal(
                original_budget=shared_budget,
                proposed_budget=cheap_total,
                overage_rupees=overage,
                delta_summary=(
                    f"Cheapest safe combination at {rest.name} costs ₹{cheap_total} "
                    f"(₹{overage} above shared budget ₹{shared_budget}). "
                    "All dietary and allergen rules remain strictly enforced."
                ),
                plan=prop_plan,
            )
        )

    return GroupPlanResponse(
        group_size=len(members),
        city=target_city,
        shared_budget=shared_budget,
        account_profile_diet=account_diet,
        account_profile_allergens=norm_profile_algs,
        effective_group_allergens=group_allergens,
        conflict_code="BUDGET_CONFLICT",
        conflict_reason=(
            f"No safe single-restaurant combination fits within the shared budget of ₹{shared_budget}."
        ),
        trade_off_proposals=proposals,
    )
