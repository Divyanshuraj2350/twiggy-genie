from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from backend.app.core.constants import ALLERGEN_DISCLAIMER
from backend.app.safety.constraints import (
    ComponentScore,
    ConstraintSet,
    PassportCheck,
    PassportScope,
    PassportStatus,
    PriorityMode,
    RankedDishRecommendation,
    SafetyPassport,
    SoftPreferences,
    TradeOffProposal,
)
from backend.app.safety.rules import check_dish_safety, is_dish_diet_compatible, matching_allergens

DEFAULT_WEIGHT_PROFILES: dict[PriorityMode, dict[str, float]] = {
    "balanced": {
        "preference": 0.35,
        "affordability": 0.25,
        "speed": 0.25,
        "rating": 0.15,
    },
    "cheapest": {
        "preference": 0.10,
        "affordability": 0.60,
        "speed": 0.15,
        "rating": 0.15,
    },
    "fastest": {
        "preference": 0.10,
        "affordability": 0.15,
        "speed": 0.60,
        "rating": 0.15,
    },
    "highest_rated": {
        "preference": 0.10,
        "affordability": 0.15,
        "speed": 0.15,
        "rating": 0.60,
    },
}


@dataclass(frozen=True)
class CandidateDish:
    """Immutable snapshot of a restaurant/dish pair for pure deterministic engine evaluation."""

    restaurant_id: str
    restaurant_name: str
    city: str
    cuisine: str
    restaurant_rating: float
    restaurant_is_open: bool
    dish_id: str
    dish_name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: tuple[str, ...]
    unit_price: int
    prep_minutes: int
    dish_rating: float
    travel_minutes: int

    @property
    def eta_minutes(self) -> int:
        return self.prep_minutes + self.travel_minutes


def _has_active_preferences(prefs: SoftPreferences) -> bool:
    return any(
        (
            prefs.preferred_cuisine is not None and bool(prefs.preferred_cuisine.strip()),
            prefs.preferred_spice is not None,
            prefs.preferred_rating is not None,
            prefs.default_profile_budget is not None,
        )
    )


def _compute_preference_score(
    candidate: CandidateDish,
    projected_total: int,
    prefs: SoftPreferences,
) -> tuple[float, list[str]] | None:
    signals: list[float] = []
    notes: list[str] = []

    if prefs.preferred_cuisine is not None and prefs.preferred_cuisine.strip():
        target = prefs.preferred_cuisine.strip().lower()
        cand_cuisine = candidate.cuisine.lower()
        if cand_cuisine == target:
            signals.append(1.0)
            notes.append(f"matches preferred cuisine ({candidate.cuisine})")
        elif target in cand_cuisine:
            signals.append(0.8)
            notes.append(f"partially matches preferred cuisine ({candidate.cuisine})")
        else:
            signals.append(0.0)
            notes.append(f"different cuisine from preferred ({prefs.preferred_cuisine})")

    if prefs.preferred_spice is not None:
        diff = abs(candidate.spice_level - prefs.preferred_spice)
        score = max(0.0, 1.0 - diff / 5.0)
        signals.append(score)
        if diff == 0:
            notes.append(f"exact preferred spice level ({candidate.spice_level})")
        else:
            notes.append(
                f"spice {candidate.spice_level} vs preferred {prefs.preferred_spice}"
            )

    if prefs.preferred_rating is not None:
        if candidate.dish_rating >= prefs.preferred_rating:
            signals.append(1.0)
            notes.append(f"rating {candidate.dish_rating:.1f} meets preferred ≥ {prefs.preferred_rating:.1f}")
        else:
            ratio = max(0.0, candidate.dish_rating / prefs.preferred_rating)
            signals.append(ratio)
            notes.append(f"rating {candidate.dish_rating:.1f} below preferred {prefs.preferred_rating:.1f}")

    if prefs.default_profile_budget is not None:
        if projected_total <= prefs.default_profile_budget:
            signals.append(1.0)
            notes.append(
                f"total ₹{projected_total} within profile budget ₹{prefs.default_profile_budget}"
            )
        else:
            over_ratio = (projected_total - prefs.default_profile_budget) / max(
                prefs.default_profile_budget, 1
            )
            signals.append(max(0.0, 1.0 - over_ratio))
            notes.append(
                f"total ₹{projected_total} exceeds profile budget ₹{prefs.default_profile_budget}"
            )

    if not signals:
        return None
    return sum(signals) / len(signals), notes


def _inverse_minmax(value: float, low: float, high: float) -> float:
    if high == low:
        return 1.0
    return (high - value) / (high - low)


def _minmax(value: float, low: float, high: float) -> float:
    if high == low:
        return 1.0
    return (value - low) / (high - low)


def effective_weights(priority: PriorityMode, preference_active: bool) -> dict[str, float]:
    base = DEFAULT_WEIGHT_PROFILES[priority]
    active = {k: v for k, v in base.items() if k != "preference" or preference_active}
    total = sum(active.values())
    return {k: v / total for k, v in active.items()}


def build_dish_safety_passport(
    candidate: CandidateDish,
    constraints: ConstraintSet,
    *,
    high_value_threshold: int = 2000,
    ignore_explicit_budget: bool = False,
    ignore_explicit_eta: bool = False,
    override_eta_limit: int | None = None,
    override_budget_limit: int | None = None,
    evaluation_scope: PassportScope = "exact_match",
    relaxed_constraint: str | None = None,
) -> SafetyPassport:
    qty = constraints.explicit.quantity
    item_total = candidate.unit_price * qty
    projected_total = item_total + (
        constraints.existing_cart_subtotal if constraints.respect_existing_cart else 0
    )

    safety = constraints.safety
    explicit = constraints.explicit
    default_budget = constraints.preferences.default_profile_budget

    diet_ok = is_dish_diet_compatible(candidate.veg_type, candidate.jain_friendly, safety.effective_diet)
    allergen_conflicts = matching_allergens(candidate.allergens, safety.blocked_allergens)
    if safety.blocked_allergens:
        allergen_status: PassportStatus = "violated" if allergen_conflicts else "satisfied"
    else:
        allergen_status = "not_requested"

    if safety.city is None:
        city_status: PassportStatus = "not_requested"
    else:
        city_status = "satisfied" if candidate.city.lower() == safety.city.lower() else "violated"

    cart_compat_ok = (
        not constraints.respect_existing_cart
        or safety.existing_cart_restaurant_id is None
        or safety.existing_cart_restaurant_id == candidate.restaurant_id
    )

    budget_limit = (
        override_budget_limit
        if override_budget_limit is not None
        else (None if ignore_explicit_budget else explicit.max_total_budget)
    )
    remaining_budget: int | None = None
    budget_status: PassportStatus = "not_requested"
    if budget_limit is not None:
        remaining_budget = budget_limit - projected_total
        budget_status = "satisfied" if projected_total <= budget_limit else "violated"

    eta_limit = (
        override_eta_limit
        if override_eta_limit is not None
        else (None if ignore_explicit_eta else explicit.max_eta_minutes)
    )
    eta_margin: int | None = None
    eta_status: PassportStatus = "not_requested"
    if eta_limit is not None:
        eta_margin = eta_limit - candidate.eta_minutes
        eta_status = "satisfied" if candidate.eta_minutes <= eta_limit else "violated"

    budget_overrun = default_budget is not None and projected_total > default_budget
    required_approvals: list[str] = []
    if projected_total > high_value_threshold:
        required_approvals.append("high_value_approval")
    if budget_overrun:
        required_approvals.append("budget_overrun_acknowledgement")

    checks = [
        PassportCheck(
            name="diet",
            status="satisfied" if diet_ok else "violated",
            summary=(
                f"Dish ({candidate.veg_type}, jain_friendly={candidate.jain_friendly}) "
                f"meets diet '{safety.effective_diet}'."
                if diet_ok
                else f"Dish ({candidate.veg_type}, jain_friendly={candidate.jain_friendly}) "
                f"violates diet '{safety.effective_diet}'."
            ),
            expected=safety.effective_diet,
            actual=f"{candidate.veg_type}" + (" (jain_friendly)" if candidate.jain_friendly else ""),
        ),
        PassportCheck(
            name="allergens",
            status=allergen_status,
            summary=(
                "No allergen exclusions requested; dataset-declared allergens listed."
                if allergen_status == "not_requested"
                else (
                    f"Contains restricted dataset-declared allergen(s): {', '.join(allergen_conflicts)}."
                    if allergen_conflicts
                    else "No dataset-declared overlap with excluded allergens."
                )
            ),
            expected=", ".join(safety.blocked_allergens) if safety.blocked_allergens else None,
            actual=", ".join(candidate.allergens) if candidate.allergens else "none declared",
        ),
        PassportCheck(
            name="restaurant_availability",
            status="satisfied" if candidate.restaurant_is_open else "violated",
            summary=(
                f"{candidate.restaurant_name} is open."
                if candidate.restaurant_is_open
                else f"{candidate.restaurant_name} is closed."
            ),
            expected="open",
            actual="open" if candidate.restaurant_is_open else "closed",
        ),
        PassportCheck(
            name="city_compatibility",
            status=city_status,
            summary=(
                f"Restaurant city is {candidate.city}."
                if city_status != "violated"
                else f"Restaurant city {candidate.city} does not match {safety.city}."
            ),
            expected=safety.city,
            actual=candidate.city,
        ),
        PassportCheck(
            name="explicit_budget",
            status=budget_status,
            summary=(
                "No explicit maximum budget specified."
                if budget_limit is None
                else (
                    f"Projected total ₹{projected_total} within ₹{budget_limit} "
                    f"(₹{remaining_budget} remaining)."
                    if budget_status == "satisfied"
                    else f"Projected total ₹{projected_total} exceeds ₹{budget_limit} "
                    f"by ₹{abs(remaining_budget or 0)}."
                )
            ),
            expected=f"<= ₹{budget_limit}" if budget_limit is not None else None,
            actual=f"₹{projected_total}",
        ),
        PassportCheck(
            name="default_profile_budget",
            status=(
                "not_requested"
                if default_budget is None
                else ("approval_required" if budget_overrun else "satisfied")
            ),
            summary=(
                "No default profile budget configured."
                if default_budget is None
                else (
                    f"Projected total ₹{projected_total} exceeds default profile budget ₹{default_budget}."
                    if budget_overrun
                    else f"Projected total ₹{projected_total} within default profile budget ₹{default_budget}."
                )
            ),
            expected=f"<= ₹{default_budget}" if default_budget is not None else None,
            actual=f"₹{projected_total}",
        ),
        PassportCheck(
            name="delivery_eta",
            status=eta_status,
            summary=(
                f"Estimated ETA is {candidate.eta_minutes} min (no limit requested)."
                if eta_limit is None
                else (
                    f"ETA {candidate.eta_minutes} min within {eta_limit} min "
                    f"({eta_margin} min margin)."
                    if eta_status == "satisfied"
                    else f"ETA {candidate.eta_minutes} min exceeds {eta_limit} min "
                    f"by {abs(eta_margin or 0)} min."
                )
            ),
            expected=f"<= {eta_limit} min" if eta_limit is not None else None,
            actual=f"{candidate.eta_minutes} min",
        ),
    ]

    if constraints.respect_existing_cart and safety.existing_cart_restaurant_id is not None:
        checks.append(
            PassportCheck(
                name="single_restaurant_cart",
                status="satisfied" if cart_compat_ok else "violated",
                summary=(
                    f"Matches active cart restaurant {safety.existing_cart_restaurant_id}."
                    if cart_compat_ok
                    else f"Conflicts with active cart restaurant {safety.existing_cart_restaurant_id}."
                ),
                expected=safety.existing_cart_restaurant_id,
                actual=candidate.restaurant_id,
            )
        )

    if projected_total > high_value_threshold:
        checks.append(
            PassportCheck(
                name="high_value_approval",
                status="approval_required",
                summary=(
                    f"Total ₹{projected_total} exceeds ₹{high_value_threshold}; "
                    "additional explicit approval stage required."
                ),
                expected=f"<= ₹{high_value_threshold} or explicit approval",
                actual=f"₹{projected_total}",
            )
        )

    if evaluation_scope == "proposed_trade_off":
        required_approvals.append("trade_off_acceptance")
        checks.append(
            PassportCheck(
                name="evaluation_scope",
                status="approval_required",
                summary=(
                    f"Evaluated against proposed relaxed constraint '{relaxed_constraint}', "
                    "not original user constraints. Requires explicit user acceptance; "
                    "not an exact match or authorized order."
                ),
                expected="original user constraints",
                actual=f"proposed constraint ({relaxed_constraint})",
            )
        )

    hard_failed = (
        not diet_ok
        or allergen_status == "violated"
        or not candidate.restaurant_is_open
        or city_status == "violated"
        or not cart_compat_ok
        or budget_status == "violated"
        or eta_status == "violated"
    )
    if hard_failed:
        overall: PassportStatus = "violated"
    elif required_approvals or evaluation_scope == "proposed_trade_off":
        overall = "approval_required"
    else:
        overall = "satisfied"

    return SafetyPassport(
        restaurant_id=candidate.restaurant_id,
        restaurant_name=candidate.restaurant_name,
        dish_ids=[candidate.dish_id],
        user_diet=safety.effective_diet,
        dish_diet_types=[candidate.veg_type],
        jain_friendly=candidate.jain_friendly,
        excluded_allergens=list(safety.blocked_allergens),
        declared_allergens=list(candidate.allergens),
        allergen_status=allergen_status,
        restaurant_open=candidate.restaurant_is_open,
        city_compatible=city_status,
        quantity=qty,
        unit_price=candidate.unit_price,
        total_price=projected_total,
        explicit_budget_limit=budget_limit,
        remaining_budget=remaining_budget,
        default_profile_budget=default_budget,
        budget_overrun=budget_overrun,
        estimated_eta_minutes=candidate.eta_minutes,
        requested_eta_limit=eta_limit,
        eta_margin_minutes=eta_margin,
        required_approvals=required_approvals,
        overall_status=overall,
        evaluation_scope=evaluation_scope,
        relaxed_constraint=relaxed_constraint,
        is_authorized_order=False,
        checks=checks,
        allergen_disclaimer=ALLERGEN_DISCLAIMER,
    )


def build_cart_safety_passport(
    *,
    restaurant_id: str,
    restaurant_name: str,
    restaurant_city: str,
    restaurant_is_open: bool,
    user_city: str | None,
    user_diet: str,
    excluded_allergens: Iterable[str],
    items: list[tuple[str, str, str, bool, list[str], int, int]],
    total_amount: int,
    eta_minutes: int,
    max_budget: int | None,
    default_profile_budget: int | None,
    budget_overrun: bool,
    budget_warning_acked: bool,
    high_value_threshold: int = 2000,
    high_value_approved: bool = False,
) -> SafetyPassport:
    """Build SafetyPassport from live cart items: (dish_id, name, veg_type, jain, allergens, unit_price, qty)."""
    blocked = sorted({a.strip().lower() for a in excluded_allergens})
    dish_ids = [row[0] for row in items]
    dish_diet_types = sorted({row[2] for row in items})
    all_jain = bool(items) and all(bool(row[3]) for row in items)
    declared_allergens = sorted({a.strip().lower() for row in items for a in row[4]})
    total_qty = sum(row[6] for row in items)
    unit_price = items[0][5] if len(items) == 1 else None

    violations: list[str] = []
    for dish_id, dish_name, veg_type, jain_friendly, dish_allergens, _, _ in items:
        violations.extend(
            check_dish_safety(
                dish_id=dish_id,
                dish_name=dish_name,
                veg_type=veg_type,
                jain_friendly=jain_friendly,
                dish_allergens=dish_allergens,
                restaurant_id=restaurant_id,
                restaurant_name=restaurant_name,
                restaurant_is_open=restaurant_is_open,
                diet=user_diet,
                blocked_allergens=blocked,
            )
        )

    diet_ok = all(is_dish_diet_compatible(r[2], r[3], user_diet) for r in items)
    allergen_conflicts = matching_allergens(declared_allergens, blocked)
    if blocked:
        allergen_status: PassportStatus = "violated" if allergen_conflicts else "satisfied"
    else:
        allergen_status = "not_requested"

    if user_city is None:
        city_status: PassportStatus = "not_requested"
    else:
        city_status = "satisfied" if restaurant_city.lower() == user_city.lower() else "violated"

    remaining_budget = max_budget - total_amount if max_budget is not None else None
    budget_status: PassportStatus = (
        "not_requested"
        if max_budget is None
        else ("satisfied" if total_amount <= max_budget else "violated")
    )

    required_approvals: list[str] = []
    if total_amount > high_value_threshold and not high_value_approved:
        required_approvals.append("high_value_approval")
    if budget_overrun and not budget_warning_acked:
        required_approvals.append("budget_overrun_acknowledgement")

    checks = [
        PassportCheck(
            name="diet",
            status="satisfied" if diet_ok else "violated",
            summary=(
                f"All {len(items)} cart dish(es) satisfy diet '{user_diet}'."
                if diet_ok
                else f"One or more cart dishes violate diet '{user_diet}'."
            ),
            expected=user_diet,
            actual=", ".join(dish_diet_types),
        ),
        PassportCheck(
            name="allergens",
            status=allergen_status,
            summary=(
                "No allergen exclusions requested; dataset-declared allergens listed."
                if allergen_status == "not_requested"
                else (
                    f"Cart contains restricted dataset-declared allergen(s): {', '.join(allergen_conflicts)}."
                    if allergen_conflicts
                    else "No dataset-declared overlap with excluded allergens."
                )
            ),
            expected=", ".join(blocked) if blocked else None,
            actual=", ".join(declared_allergens) if declared_allergens else "none declared",
        ),
        PassportCheck(
            name="restaurant_availability",
            status="satisfied" if restaurant_is_open else "violated",
            summary=(
                f"{restaurant_name} is open."
                if restaurant_is_open
                else f"{restaurant_name} is closed."
            ),
            expected="open",
            actual="open" if restaurant_is_open else "closed",
        ),
        PassportCheck(
            name="city_compatibility",
            status=city_status,
            summary=f"Restaurant city is {restaurant_city}.",
            expected=user_city,
            actual=restaurant_city,
        ),
        PassportCheck(
            name="explicit_budget",
            status=budget_status,
            summary=(
                "No explicit maximum budget specified."
                if max_budget is None
                else (
                    f"Total ₹{total_amount} within ₹{max_budget} (₹{remaining_budget} remaining)."
                    if budget_status == "satisfied"
                    else f"Total ₹{total_amount} exceeds ₹{max_budget} by ₹{abs(remaining_budget or 0)}."
                )
            ),
            expected=f"<= ₹{max_budget}" if max_budget is not None else None,
            actual=f"₹{total_amount}",
        ),
        PassportCheck(
            name="default_profile_budget",
            status=(
                "not_requested"
                if default_profile_budget is None
                else (
                    "approval_required"
                    if (budget_overrun and not budget_warning_acked)
                    else "satisfied"
                )
            ),
            summary=(
                "No default profile budget configured."
                if default_profile_budget is None
                else (
                    f"Total ₹{total_amount} exceeds default profile budget ₹{default_profile_budget}."
                    if budget_overrun
                    else f"Total ₹{total_amount} within default profile budget ₹{default_profile_budget}."
                )
            ),
            expected=f"<= ₹{default_profile_budget}" if default_profile_budget is not None else None,
            actual=f"₹{total_amount}",
        ),
    ]

    if total_amount > high_value_threshold:
        checks.append(
            PassportCheck(
                name="high_value_approval",
                status="satisfied" if high_value_approved else "approval_required",
                summary=(
                    f"High-value order (₹{total_amount}) approval recorded."
                    if high_value_approved
                    else f"Total ₹{total_amount} exceeds ₹{high_value_threshold}; "
                    "additional explicit approval required."
                ),
                expected=f"<= ₹{high_value_threshold} or explicit approval",
                actual=f"₹{total_amount}",
            )
        )

    if violations or budget_status == "violated" or not restaurant_is_open:
        overall: PassportStatus = "violated"
    elif required_approvals:
        overall = "approval_required"
    else:
        overall = "satisfied"

    return SafetyPassport(
        restaurant_id=restaurant_id,
        restaurant_name=restaurant_name,
        dish_ids=dish_ids,
        user_diet=user_diet,
        dish_diet_types=dish_diet_types,
        jain_friendly=all_jain,
        excluded_allergens=blocked,
        declared_allergens=declared_allergens,
        allergen_status=allergen_status,
        restaurant_open=restaurant_is_open,
        city_compatible=city_status,
        quantity=total_qty,
        unit_price=unit_price,
        total_price=total_amount,
        explicit_budget_limit=max_budget,
        remaining_budget=remaining_budget,
        default_profile_budget=default_profile_budget,
        budget_overrun=budget_overrun,
        estimated_eta_minutes=eta_minutes,
        requested_eta_limit=None,
        eta_margin_minutes=None,
        required_approvals=required_approvals,
        overall_status=overall,
        evaluation_scope="live_cart",
        relaxed_constraint=None,
        is_authorized_order=False,
        checks=checks,
        allergen_disclaimer=ALLERGEN_DISCLAIMER,
    )


def matches_candidate(
    candidate: CandidateDish,
    constraints: ConstraintSet,
    *,
    ignore_budget: bool = False,
    ignore_eta: bool = False,
    ignore_cuisine_query: bool = False,
    ignore_spice: bool = False,
) -> bool:
    """Return True iff the single candidate dish satisfies all active safety + explicit constraints."""
    safety = constraints.safety
    explicit = constraints.explicit

    # Non-relaxable safety checks (NEVER ignored by any flag!)
    if safety.open_only and not candidate.restaurant_is_open:
        return False
    if safety.city and candidate.city.lower() != safety.city.lower():
        return False
    if not is_dish_diet_compatible(candidate.veg_type, candidate.jain_friendly, safety.effective_diet):
        return False
    if matching_allergens(candidate.allergens, safety.blocked_allergens):
        return False
    if (
        constraints.respect_existing_cart
        and safety.existing_cart_restaurant_id is not None
        and safety.existing_cart_restaurant_id != candidate.restaurant_id
    ):
        return False

    # Explicit request constraints (all checked on the SAME dish!)
    qty = explicit.quantity
    item_total = candidate.unit_price * qty
    projected_total = item_total + (
        constraints.existing_cart_subtotal if constraints.respect_existing_cart else 0
    )

    if not ignore_budget:
        if explicit.max_unit_price is not None and candidate.unit_price > explicit.max_unit_price:
            return False
        if explicit.max_total_budget is not None and projected_total > explicit.max_total_budget:
            return False
    if not ignore_eta:
        if explicit.max_eta_minutes is not None and candidate.eta_minutes > explicit.max_eta_minutes:
            return False
    if not ignore_cuisine_query:
        if explicit.cuisine and explicit.cuisine.strip().lower() not in candidate.cuisine.lower():
            return False
        if explicit.query and explicit.query.strip():
            q = explicit.query.strip().lower()
            if (
                q not in candidate.dish_name.lower()
                and q not in candidate.restaurant_name.lower()
                and q not in candidate.cuisine.lower()
            ):
                return False
    if not ignore_spice:
        if explicit.min_spice is not None and candidate.spice_level < explicit.min_spice:
            return False
        if explicit.max_spice is not None and candidate.spice_level > explicit.max_spice:
            return False
    if explicit.min_rating is not None and candidate.dish_rating < explicit.min_rating:
        return False
    return True


def rank_candidates(
    candidates: Iterable[CandidateDish],
    constraints: ConstraintSet,
    *,
    high_value_threshold: int = 2000,
    apply_hard_filter: bool = True,
    ignore_explicit_budget: bool = False,
    ignore_explicit_eta: bool = False,
    override_eta_limit: int | None = None,
    override_budget_limit: int | None = None,
    evaluation_scope: PassportScope = "exact_match",
    relaxed_constraint: str | None = None,
) -> list[RankedDishRecommendation]:
    """Deterministically rank eligible candidates using normalized weighted components."""
    eligible = [
        c
        for c in candidates
        if (not apply_hard_filter or matches_candidate(c, constraints))
    ]
    if not eligible:
        return []

    qty = constraints.explicit.quantity
    cart_offset = constraints.existing_cart_subtotal if constraints.respect_existing_cart else 0
    prefs = constraints.preferences
    pref_active = _has_active_preferences(prefs)
    weights = effective_weights(prefs.priority, pref_active)

    totals = [c.unit_price * qty + cart_offset for c in eligible]
    etas = [c.eta_minutes for c in eligible]
    ratings = [c.dish_rating for c in eligible]

    min_total, max_total = min(totals), max(totals)
    min_eta, max_eta = min(etas), max(etas)
    min_rating, max_rating = min(ratings), max(ratings)

    ranked: list[RankedDishRecommendation] = []
    for cand, projected_total in zip(eligible, totals):
        item_total = cand.unit_price * qty
        components: list[ComponentScore] = []
        explanations: list[str] = []
        weighted_sum = 0.0

        if pref_active:
            pref_result = _compute_preference_score(cand, projected_total, prefs)
            if pref_result is not None:
                raw_pref, pref_notes = pref_result
                w = weights["preference"]
                contrib = raw_pref * w
                weighted_sum += contrib
                exp = "; ".join(pref_notes)
                components.append(
                    ComponentScore(
                        name="preference",
                        raw_score=round(raw_pref, 4),
                        effective_weight=round(w, 4),
                        weighted_contribution=round(contrib, 4),
                        explanation=exp,
                    )
                )
                explanations.append(exp)

        raw_aff = _inverse_minmax(float(projected_total), float(min_total), float(max_total))
        w_aff = weights["affordability"]
        contrib_aff = raw_aff * w_aff
        weighted_sum += contrib_aff
        aff_exp = (
            f"total ₹{projected_total} (all eligible options tied at ₹{min_total})"
            if min_total == max_total
            else f"total ₹{projected_total} across eligible range ₹{min_total}–₹{max_total}"
        )
        components.append(
            ComponentScore(
                name="affordability",
                raw_score=round(raw_aff, 4),
                effective_weight=round(w_aff, 4),
                weighted_contribution=round(contrib_aff, 4),
                explanation=aff_exp,
            )
        )
        explanations.append(aff_exp)

        raw_spd = _inverse_minmax(float(cand.eta_minutes), float(min_eta), float(max_eta))
        w_spd = weights["speed"]
        contrib_spd = raw_spd * w_spd
        weighted_sum += contrib_spd
        spd_exp = (
            f"ETA {cand.eta_minutes} min (all eligible options tied at {min_eta} min)"
            if min_eta == max_eta
            else f"ETA {cand.eta_minutes} min across eligible range {min_eta}–{max_eta} min"
        )
        components.append(
            ComponentScore(
                name="speed",
                raw_score=round(raw_spd, 4),
                effective_weight=round(w_spd, 4),
                weighted_contribution=round(contrib_spd, 4),
                explanation=spd_exp,
            )
        )
        explanations.append(spd_exp)

        raw_rat = _minmax(cand.dish_rating, min_rating, max_rating)
        w_rat = weights["rating"]
        contrib_rat = raw_rat * w_rat
        weighted_sum += contrib_rat
        rat_exp = (
            f"dish rating {cand.dish_rating:.1f} (all eligible options tied at {min_rating:.1f})"
            if min_rating == max_rating
            else f"dish rating {cand.dish_rating:.1f} across eligible range {min_rating:.1f}–{max_rating:.1f}"
        )
        components.append(
            ComponentScore(
                name="rating",
                raw_score=round(raw_rat, 4),
                effective_weight=round(w_rat, 4),
                weighted_contribution=round(contrib_rat, 4),
                explanation=rat_exp,
            )
        )
        explanations.append(rat_exp)

        score = round(100.0 * weighted_sum, 2)
        passport = build_dish_safety_passport(
            cand,
            constraints,
            high_value_threshold=high_value_threshold,
            ignore_explicit_budget=ignore_explicit_budget,
            ignore_explicit_eta=ignore_explicit_eta,
            override_eta_limit=override_eta_limit,
            override_budget_limit=override_budget_limit,
            evaluation_scope=evaluation_scope,
            relaxed_constraint=relaxed_constraint,
        )
        ranked.append(
            RankedDishRecommendation(
                restaurant_id=cand.restaurant_id,
                restaurant_name=cand.restaurant_name,
                city=cand.city,
                cuisine=cand.cuisine,
                dish_id=cand.dish_id,
                dish_name=cand.dish_name,
                veg_type=cand.veg_type,
                jain_friendly=cand.jain_friendly,
                spice_level=cand.spice_level,
                allergens=list(cand.allergens),
                dish_rating=cand.dish_rating,
                restaurant_rating=cand.restaurant_rating,
                quantity=qty,
                unit_price=cand.unit_price,
                item_total_price=item_total,
                projected_total_price=projected_total,
                prep_minutes=cand.prep_minutes,
                travel_minutes=cand.travel_minutes,
                eta_minutes=cand.eta_minutes,
                score=score,
                priority_mode=prefs.priority,
                component_scores=components,
                explanations=explanations,
                safety_passport=passport,
            )
        )

    ranked.sort(
        key=lambda r: (
            -r.score,
            r.projected_total_price,
            r.eta_minutes,
            -r.dish_rating,
            r.dish_id,
        )
    )
    return ranked[: constraints.top_k]


def resolve_trade_offs(
    universe: Iterable[CandidateDish],
    constraints: ConstraintSet,
    *,
    high_value_threshold: int = 2000,
    max_proposals: int = 4,
) -> list[TradeOffProposal]:
    """Propose bounded single-constraint relaxations without ever weakening safety constraints.

    Safety invariants NEVER relaxed:
      - diet & allergen exclusions
      - restaurant is_open
      - city compatibility
      - single-restaurant active cart restriction
    """
    all_candidates = list(universe)
    explicit = constraints.explicit
    qty = explicit.quantity
    cart_offset = constraints.existing_cart_subtotal if constraints.respect_existing_cart else 0
    proposals: list[TradeOffProposal] = []
    seen_dishes: set[str] = set()

    # 1. Relax max_eta_minutes only (keep budget, cuisine/query, spice, rating, safety)
    if explicit.max_eta_minutes is not None:
        pool = [c for c in all_candidates if matches_candidate(c, constraints, ignore_eta=True)]
        pool.sort(key=lambda c: (c.eta_minutes, c.unit_price * qty + cart_offset, -c.dish_rating, c.dish_id))
        if pool:
            best = pool[0]
            delta = best.eta_minutes - explicit.max_eta_minutes
            rec_list = rank_candidates(
                [best],
                constraints,
                high_value_threshold=high_value_threshold,
                apply_hard_filter=False,
                ignore_explicit_eta=True,
                override_eta_limit=best.eta_minutes,
                evaluation_scope="proposed_trade_off",
                relaxed_constraint="max_eta_minutes",
            )
            rec = rec_list[0]
            seen_dishes.add(best.dish_id)
            proposals.append(
                TradeOffProposal(
                    relaxed_constraint="max_eta_minutes",
                    original_value=explicit.max_eta_minutes,
                    proposed_value=best.eta_minutes,
                    delta_summary=f"+{delta} min delivery ETA",
                    explanation=(
                        f"No match within {explicit.max_eta_minutes} min. Increasing the ETA limit "
                        f"to {best.eta_minutes} min (+{delta} min) keeps all safety and budget rules intact."
                    ),
                    recommendation=rec,
                    safety_passport=rec.safety_passport,
                )
            )

    # 2. Relax max_total_budget / max_unit_price only (keep ETA, cuisine/query, spice, rating, safety)
    if explicit.max_total_budget is not None or explicit.max_unit_price is not None:
        pool = [
            c
            for c in all_candidates
            if c.dish_id not in seen_dishes and matches_candidate(c, constraints, ignore_budget=True)
        ]
        pool.sort(key=lambda c: (c.unit_price * qty + cart_offset, c.eta_minutes, -c.dish_rating, c.dish_id))
        if pool:
            best = pool[0]
            projected = best.unit_price * qty + cart_offset
            if explicit.max_total_budget is not None:
                orig_val = explicit.max_total_budget
                prop_val = projected
                delta_rs = projected - explicit.max_total_budget
                cname = "max_total_budget"
                delta_desc = f"+₹{delta_rs} total budget"
                expl = (
                    f"No match within ₹{orig_val}. Increasing the total budget to ₹{prop_val} "
                    f"(+₹{delta_rs}) preserves diet, allergen, and ETA limits."
                )
            else:
                orig_val = explicit.max_unit_price
                prop_val = best.unit_price
                delta_rs = best.unit_price - (explicit.max_unit_price or 0)
                cname = "max_unit_price"
                delta_desc = f"+₹{delta_rs} unit price"
                expl = (
                    f"No match within ₹{orig_val}/unit. Raising unit price limit to ₹{prop_val} "
                    f"(+₹{delta_rs}) preserves diet, allergen, and ETA limits."
                )
            rec = rank_candidates(
                [best],
                constraints,
                high_value_threshold=high_value_threshold,
                apply_hard_filter=False,
                ignore_explicit_budget=True,
                override_budget_limit=(projected if explicit.max_total_budget is not None else None),
                evaluation_scope="proposed_trade_off",
                relaxed_constraint=cname,
            )[0]
            seen_dishes.add(best.dish_id)
            proposals.append(
                TradeOffProposal(
                    relaxed_constraint=cname,
                    original_value=orig_val,
                    proposed_value=prop_val,
                    delta_summary=delta_desc,
                    explanation=expl,
                    recommendation=rec,
                    safety_passport=rec.safety_passport,
                )
            )

    # 3. Relax cuisine / dish query only (keep budget, ETA, spice, rating, safety)
    if (explicit.cuisine and explicit.cuisine.strip()) or (explicit.query and explicit.query.strip()):
        pool = [
            c
            for c in all_candidates
            if c.dish_id not in seen_dishes
            and matches_candidate(c, constraints, ignore_cuisine_query=True)
        ]
        if pool:
            orig_label = explicit.cuisine or explicit.query
            cname = "cuisine" if explicit.cuisine else "query"
            rec = rank_candidates(
                pool,
                constraints,
                high_value_threshold=high_value_threshold,
                apply_hard_filter=False,
                evaluation_scope="proposed_trade_off",
                relaxed_constraint=cname,
            )[0]
            seen_dishes.add(rec.dish_id)
            prop_label = rec.cuisine if explicit.cuisine else rec.dish_name
            proposals.append(
                TradeOffProposal(
                    relaxed_constraint=cname,
                    original_value=orig_label,
                    proposed_value=prop_label,
                    delta_summary=f"Switch {cname} from '{orig_label}' to '{prop_label}'",
                    explanation=(
                        f"No safe match for {cname} '{orig_label}'. Switching to '{prop_label}' "
                        "keeps all safety, budget, and ETA constraints intact."
                    ),
                    recommendation=rec,
                    safety_passport=rec.safety_passport,
                )
            )

    # 4. Relax spice range only (keep budget, ETA, cuisine/query, rating, safety)
    if explicit.min_spice is not None or explicit.max_spice is not None:
        pool = [
            c
            for c in all_candidates
            if c.dish_id not in seen_dishes and matches_candidate(c, constraints, ignore_spice=True)
        ]

        def _spice_distance(c: CandidateDish) -> int:
            if explicit.min_spice is not None and c.spice_level < explicit.min_spice:
                return explicit.min_spice - c.spice_level
            if explicit.max_spice is not None and c.spice_level > explicit.max_spice:
                return c.spice_level - explicit.max_spice
            return 0

        pool.sort(key=lambda c: (_spice_distance(c), -c.dish_rating, c.unit_price, c.dish_id))
        if pool:
            best = pool[0]
            rec = rank_candidates(
                [best],
                constraints,
                high_value_threshold=high_value_threshold,
                apply_hard_filter=False,
                evaluation_scope="proposed_trade_off",
                relaxed_constraint="spice_range",
            )[0]
            seen_dishes.add(best.dish_id)
            s_dist = _spice_distance(best)
            orig_range = f"{explicit.min_spice if explicit.min_spice is not None else 0}-{explicit.max_spice if explicit.max_spice is not None else 5}"
            proposals.append(
                TradeOffProposal(
                    relaxed_constraint="spice_range",
                    original_value=orig_range,
                    proposed_value=best.spice_level,
                    delta_summary=f"Spice level {best.spice_level} ({s_dist} step(s) outside {orig_range})",
                    explanation=(
                        f"No safe match in spice range {orig_range}. Adjusting spice to "
                        f"{best.spice_level} keeps all safety, budget, and ETA constraints intact."
                    ),
                    recommendation=rec,
                    safety_passport=rec.safety_passport,
                )
            )

    return proposals[:max_proposals]
