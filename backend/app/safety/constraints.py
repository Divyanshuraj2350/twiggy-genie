from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from backend.app.core.constants import ALLERGEN_DISCLAIMER, MAX_ITEM_QUANTITY

PriorityMode = Literal["balanced", "cheapest", "fastest", "highest_rated"]
PassportStatus = Literal[
    "satisfied",
    "violated",
    "not_requested",
    "unknown",
    "approval_required",
]
PassportScope = Literal["exact_match", "proposed_trade_off", "live_cart"]


class SafetyConstraints(BaseModel):
    """Non-relaxable safety and availability constraints."""

    profile_diet: str
    effective_diet: str
    profile_allergens: list[str] = Field(default_factory=list)
    additional_allergens: list[str] = Field(default_factory=list)
    blocked_allergens: list[str] = Field(default_factory=list)
    open_only: bool = True
    city: str | None = None
    existing_cart_restaurant_id: str | None = None


class ExplicitConstraints(BaseModel):
    """Explicit hard request constraints (may only change via user-approved trade-offs)."""

    max_total_budget: int | None = Field(default=None, gt=0)
    max_unit_price: int | None = Field(default=None, gt=0)
    max_eta_minutes: int | None = Field(default=None, gt=0)
    cuisine: str | None = None
    query: str | None = None
    min_spice: int | None = Field(default=None, ge=0, le=5)
    max_spice: int | None = Field(default=None, ge=0, le=5)
    min_rating: float | None = Field(default=None, ge=0.0, le=5.0)
    quantity: int = Field(default=1, ge=1, le=MAX_ITEM_QUANTITY)


class SoftPreferences(BaseModel):
    """Soft ranking preferences (absent fields are omitted from active weights)."""

    default_profile_budget: int | None = Field(default=None, gt=0)
    preferred_cuisine: str | None = None
    preferred_spice: int | None = Field(default=None, ge=0, le=5)
    preferred_rating: float | None = Field(default=None, ge=0.0, le=5.0)
    priority: PriorityMode = "balanced"


class ConstraintSet(BaseModel):
    """Unified typed constraint representation reusable across multi-turn conversations."""

    safety: SafetyConstraints
    explicit: ExplicitConstraints = Field(default_factory=ExplicitConstraints)
    preferences: SoftPreferences = Field(default_factory=SoftPreferences)
    existing_cart_subtotal: int = Field(default=0, ge=0)
    respect_existing_cart: bool = False
    top_k: int = Field(default=5, ge=1, le=20)


class PassportCheck(BaseModel):
    name: str
    status: PassportStatus
    summary: str
    expected: str | None = None
    actual: str | None = None


class SafetyPassport(BaseModel):
    """Structured safety and constraint evidence for a recommendation or order preview."""

    restaurant_id: str
    restaurant_name: str
    dish_ids: list[str]
    user_diet: str
    dish_diet_types: list[str]
    jain_friendly: bool
    excluded_allergens: list[str]
    declared_allergens: list[str]
    allergen_status: PassportStatus
    restaurant_open: bool
    city_compatible: PassportStatus
    quantity: int
    unit_price: int | None = None
    total_price: int
    explicit_budget_limit: int | None = None
    remaining_budget: int | None = None
    default_profile_budget: int | None = None
    budget_overrun: bool = False
    estimated_eta_minutes: int
    requested_eta_limit: int | None = None
    eta_margin_minutes: int | None = None
    required_approvals: list[str] = Field(default_factory=list)
    overall_status: PassportStatus
    evaluation_scope: PassportScope = "exact_match"
    relaxed_constraint: str | None = None
    is_authorized_order: bool = False
    checks: list[PassportCheck] = Field(default_factory=list)
    allergen_disclaimer: str = ALLERGEN_DISCLAIMER


class ComponentScore(BaseModel):
    """Normalized [0, 1] component score contributing to the deterministic 0-100 ranking score."""

    name: str
    raw_score: float = Field(ge=0.0, le=1.0)
    effective_weight: float = Field(ge=0.0, le=1.0)
    weighted_contribution: float = Field(ge=0.0, le=1.0)
    explanation: str


class RankedDishRecommendation(BaseModel):
    """Deterministically ranked exact-match dish recommendation.

    Note: score is a deterministic weighted preference score in [0, 100],
    NOT a probability or model confidence.
    """

    restaurant_id: str
    restaurant_name: str
    city: str
    cuisine: str
    dish_id: str
    dish_name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int = Field(ge=0, le=5)
    allergens: list[str]
    dish_rating: float
    restaurant_rating: float
    quantity: int
    unit_price: int
    item_total_price: int
    projected_total_price: int
    prep_minutes: int
    travel_minutes: int
    eta_minutes: int
    score: float = Field(ge=0.0, le=100.0)
    priority_mode: PriorityMode
    score_note: str = (
        "Deterministic weighted preference score (0-100), not a probability or model confidence."
    )
    component_scores: list[ComponentScore] = Field(default_factory=list)
    explanations: list[str] = Field(default_factory=list)
    safety_passport: SafetyPassport


class TradeOffProposal(BaseModel):
    """Proposal suggesting a single explicit-constraint relaxation without weakening safety."""

    relaxed_constraint: str
    original_value: Any
    proposed_value: Any
    delta_summary: str
    requires_explicit_acceptance: bool = True
    is_proposal_only: bool = True
    explanation: str
    recommendation: RankedDishRecommendation
    safety_passport: SafetyPassport
