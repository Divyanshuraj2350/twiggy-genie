from __future__ import annotations

from collections.abc import Iterable

from backend.app.core.constants import (
    ALLERGEN_ALIASES,
    CITY_CANONICAL_MAP,
    CITY_CENTERS,
    SUPPORTED_DIETS,
)
from backend.app.core.exceptions import AppError

DIET_STRICTNESS: dict[str, int] = {
    "jain": 3,
    "veg": 2,
    "eggetarian": 1,
    "nonveg": 0,
}


def normalize_diet(diet: str) -> str:
    value = diet.strip().lower()
    if value not in SUPPORTED_DIETS:
        raise AppError(
            f"Unsupported diet '{diet}'. Supported values: {', '.join(SUPPORTED_DIETS)}.",
            status_code=422,
            code="INVALID_DIET",
        )
    return value


def normalize_city(city: str) -> str:
    key = city.strip().lower()
    canonical = CITY_CANONICAL_MAP.get(key)
    if canonical is None:
        raise AppError(
            f"Unsupported city '{city}'. Supported cities: {', '.join(CITY_CENTERS.keys())}.",
            status_code=422,
            code="INVALID_CITY",
        )
    return canonical


def city_center_coords(city: str) -> tuple[float, float]:
    canonical = normalize_city(city)
    return CITY_CENTERS[canonical]


def normalize_allergens(allergens: Iterable[str] | None) -> list[str]:
    """Normalize known allergen aliases to canonical keys, preserving deduplicated sorted order."""
    if not allergens:
        return []
    normalized: set[str] = set()
    unknown: list[str] = []
    for raw in allergens:
        cleaned = raw.strip().lower()
        if not cleaned:
            continue
        canonical = ALLERGEN_ALIASES.get(cleaned)
        if canonical is None:
            # Handle simple hyphen/underscore normalization (e.g. "tree-nuts" -> "tree nuts")
            alt = cleaned.replace("-", " ").replace("_", " ")
            canonical = ALLERGEN_ALIASES.get(alt)
        if canonical is None:
            unknown.append(raw)
        else:
            normalized.add(canonical)
    if unknown:
        raise AppError(
            f"Unknown allergen(s): {', '.join(sorted(set(unknown)))}.",
            status_code=422,
            code="UNKNOWN_ALLERGEN",
            details={"unknown_allergens": sorted(set(unknown))},
        )
    return sorted(normalized)


def effective_diet(profile_diet: str, requested_diet: str | None) -> str:
    """Return the stricter of profile diet and optional request diet (never relaxes profile)."""
    base = normalize_diet(profile_diet)
    if requested_diet is None:
        return base
    req = normalize_diet(requested_diet)
    return req if DIET_STRICTNESS[req] > DIET_STRICTNESS[base] else base


def is_dish_diet_compatible(veg_type: str, jain_friendly: bool, diet: str) -> bool:
    canonical_diet = normalize_diet(diet)
    if canonical_diet == "veg":
        return veg_type == "veg"
    if canonical_diet == "jain":
        return veg_type == "veg" and bool(jain_friendly)
    if canonical_diet == "eggetarian":
        return veg_type in ("veg", "egg")
    return True  # nonveg allows veg, egg, nonveg (subject to allergens)


def matching_allergens(dish_allergens: Iterable[str], blocked_allergens: Iterable[str]) -> list[str]:
    dish_set = {a.strip().lower() for a in dish_allergens}
    blocked_set = {a.strip().lower() for a in blocked_allergens}
    return sorted(dish_set & blocked_set)


def check_dish_safety(
    *,
    dish_id: str,
    dish_name: str,
    veg_type: str,
    jain_friendly: bool,
    dish_allergens: Iterable[str],
    restaurant_id: str,
    restaurant_name: str,
    restaurant_is_open: bool,
    diet: str,
    blocked_allergens: Iterable[str],
) -> list[str]:
    """Return list of human-readable hard safety violation strings (empty if safe)."""
    violations: list[str] = []
    if not restaurant_is_open:
        violations.append(
            f"Restaurant '{restaurant_name}' ({restaurant_id}) is currently closed."
        )
    if not is_dish_diet_compatible(veg_type, jain_friendly, diet):
        violations.append(
            f"Dish '{dish_name}' ({dish_id}) is not compatible with diet '{diet}'."
        )
    conflicts = matching_allergens(dish_allergens, blocked_allergens)
    if conflicts:
        violations.append(
            f"Dish '{dish_name}' ({dish_id}) contains restricted catalogue-listed allergen(s): "
            f"{', '.join(conflicts)}."
        )
    return violations
