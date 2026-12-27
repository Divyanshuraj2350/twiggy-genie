from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from backend.app.core.constants import MAX_ITEM_QUANTITY
from backend.app.safety.constraints import (
    ConstraintSet,
    RankedDishRecommendation,
    SafetyPassport,
    TradeOffProposal,
)


class RestaurantSummary(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    distance_km: float
    travel_minutes: int
    estimated_eta_minutes: int
    matching_dish_count: int
    min_matching_price: int | None = None
    max_matching_price: int | None = None


class RestaurantSearchResponse(BaseModel):
    results: list[RestaurantSummary]
    total: int
    applied_diet: str
    applied_allergens: list[str]
    allergen_disclaimer: str
    applied_constraints: ConstraintSet | None = None
    top_recommendations: list[RankedDishRecommendation] = Field(default_factory=list)
    trade_off_proposals: list[TradeOffProposal] = Field(default_factory=list)


class DishResponse(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float
    eta_minutes: int
    is_safe: bool
    safety_violations: list[str]
    safety_passport: SafetyPassport | None = None


class RestaurantMenuResponse(BaseModel):
    restaurant: RestaurantSummary
    dishes: list[DishResponse]
    allergen_disclaimer: str
    recommended_dishes: list[RankedDishRecommendation] = Field(default_factory=list)


class CartItemResponse(BaseModel):
    dish_id: str
    dish_name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    unit_price: int
    prep_minutes: int
    quantity: int
    line_total: int
    is_safe: bool
    safety_violations: list[str]


class CartResponse(BaseModel):
    cart_id: UUID
    version: int
    restaurant_id: str | None
    restaurant_name: str | None
    restaurant_is_open: bool | None
    items: list[CartItemResponse]
    subtotal: int
    distance_km: float | None
    eta_minutes: int | None
    requires_high_value_approval: bool
    budget_overrun: bool
    default_budget: int | None
    is_safe: bool
    safety_violations: list[str]
    allergen_disclaimer: str


class AddToCartRequest(BaseModel):
    dish_id: str = Field(min_length=1, max_length=16)
    quantity: int = Field(default=1, ge=1, le=MAX_ITEM_QUANTITY)


class UpdateCartItemRequest(BaseModel):
    quantity: int = Field(ge=0, le=MAX_ITEM_QUANTITY)


class SwapCartItemRequest(BaseModel):
    old_dish_id: str = Field(min_length=1, max_length=16)
    new_dish_id: str = Field(min_length=1, max_length=16)
    quantity: int | None = Field(default=None, ge=1, le=MAX_ITEM_QUANTITY)


class PreviewOrderRequest(BaseModel):
    max_budget: int | None = Field(default=None, gt=0)
    acknowledge_budget_overrun: bool = False


class OrderConfirmationResponse(BaseModel):
    confirmation_id: UUID
    cart_version: int
    restaurant_id: str
    restaurant_name: str
    items: list[CartItemResponse]
    total_amount: int
    eta_minutes: int
    max_budget: int | None
    default_budget: int | None
    budget_overrun: bool
    budget_warning_acked: bool
    approval_stage: str
    requires_high_value_approval: bool
    requires_budget_overrun_approval: bool
    disclosure: list[str]
    expires_at: datetime
    allergen_disclaimer: str
    safety_passport: SafetyPassport | None = None


class ApproveConfirmationRequest(BaseModel):
    approve_high_value: bool = False
    acknowledge_budget_overrun: bool = False


class PlaceOrderRequest(BaseModel):
    confirmation_id: UUID


class OrderItemSnapshotResponse(BaseModel):
    dish_id: str
    dish_name: str
    veg_type: str
    jain_friendly: bool
    allergens: list[str]
    unit_price: int
    prep_minutes: int
    quantity: int
    line_total: int


class OrderResponse(BaseModel):
    id: UUID
    restaurant_id: str
    restaurant_name: str
    confirmation_id: UUID
    status: str
    stored_status: str
    cancellable: bool
    delivery_address: str
    delivery_lat: float
    delivery_lng: float
    total_amount: int
    eta_minutes: int
    placed_at: datetime
    cancelled_at: datetime | None
    items: list[OrderItemSnapshotResponse]
    allergen_disclaimer: str


class OrderListResponse(BaseModel):
    orders: list[OrderResponse]
