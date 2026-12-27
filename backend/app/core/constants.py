from __future__ import annotations

SUPPORTED_DIETS: tuple[str, ...] = ("veg", "jain", "eggetarian", "nonveg")
SUPPORTED_VEG_TYPES: tuple[str, ...] = ("veg", "egg", "nonveg")

CITY_CENTERS: dict[str, tuple[float, float]] = {
    "Bengaluru": (12.9680, 77.5871),
    "Chennai": (13.0689, 80.2747),
    "Delhi": (28.6225, 77.2146),
    "Hyderabad": (17.3892, 78.4804),
    "Mumbai": (19.0590, 72.8782),
    "Pune": (18.5116, 73.8745),
}

CITY_CANONICAL_MAP: dict[str, str] = {city.lower(): city for city in CITY_CENTERS}

CANONICAL_ALLERGENS: tuple[str, ...] = (
    "dairy",
    "egg",
    "gluten",
    "peanut",
    "shellfish",
    "soy",
    "tree_nut",
)

ALLERGEN_ALIASES: dict[str, str] = {
    "peanut": "peanut",
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "dairy": "dairy",
    "milk": "dairy",
    "lactose": "dairy",
    "paneer": "dairy",
    "ghee": "dairy",
    "butter": "dairy",
    "cheese": "dairy",
    "curd": "dairy",
    "cream": "dairy",
    "yogurt": "dairy",
    "yoghurt": "dairy",
    "whey": "dairy",
    "gluten": "gluten",
    "wheat": "gluten",
    "barley": "gluten",
    "rye": "gluten",
    "maida": "gluten",
    "atta": "gluten",
    "soy": "soy",
    "soya": "soy",
    "soybean": "soy",
    "soybeans": "soy",
    "tofu": "soy",
    "tree_nut": "tree_nut",
    "tree nut": "tree_nut",
    "tree nuts": "tree_nut",
    "treenut": "tree_nut",
    "treenuts": "tree_nut",
    "nut": "tree_nut",
    "nuts": "tree_nut",
    "almond": "tree_nut",
    "almonds": "tree_nut",
    "cashew": "tree_nut",
    "cashews": "tree_nut",
    "walnut": "tree_nut",
    "walnuts": "tree_nut",
    "pistachio": "tree_nut",
    "pistachios": "tree_nut",
    "hazelnut": "tree_nut",
    "hazelnuts": "tree_nut",
    "egg": "egg",
    "eggs": "egg",
    "shellfish": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
    "shrimp": "shellfish",
    "shrimps": "shellfish",
    "crab": "shellfish",
    "lobster": "shellfish",
    "mussel": "shellfish",
    "mussels": "shellfish",
    "clam": "shellfish",
    "clams": "shellfish",
}

ALLERGEN_DISCLAIMER = (
    "Allergen checks use catalogue-listed allergens only and cannot guarantee "
    "freedom from real-world kitchen cross-contamination."
)

APPROVAL_STANDARD = "STANDARD"
APPROVAL_HIGH_VALUE_PENDING = "HIGH_VALUE_PENDING"
APPROVAL_HIGH_VALUE_APPROVED = "HIGH_VALUE_APPROVED"

ORDER_STORED_ACTIVE = "ACTIVE"
ORDER_STORED_CANCELLED = "CANCELLED"

LIFECYCLE_PLACED = "PLACED"
LIFECYCLE_ACCEPTED = "ACCEPTED"
LIFECYCLE_PREPARING = "PREPARING"
LIFECYCLE_OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
LIFECYCLE_DELIVERED = "DELIVERED"
LIFECYCLE_CANCELLED = "CANCELLED"

CANCELLABLE_STATUSES: frozenset[str] = frozenset({LIFECYCLE_PLACED, LIFECYCLE_ACCEPTED})

SPICE_MIN = 0
SPICE_MAX = 5
MAX_ITEM_QUANTITY = 50
