from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from backend.app.safety.constraints import (
    PriorityMode,
    RankedDishRecommendation,
    SafetyPassport,
    TradeOffProposal,
)

StreamEventType = Literal[
    "conversation_started",
    "assistant_delta",
    "tool_call_started",
    "tool_call_completed",
    "recommendations",
    "safety_passport",
    "clarification_required",
    "trade_off_proposal",
    "order_preview",
    "confirmation_required",
    "error",
    "usage_metrics",
    "done",
]


class ToolTraceEvent(BaseModel):
    """Sanitized MCP tool execution trace (no secrets, no raw restaurant descriptions)."""

    call_id: str
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    status: Literal["started", "succeeded", "error", "blocked"]
    latency_ms: float | None = None
    error_code: str | None = None
    error_message: str | None = None
    result_summary: str | None = None


class UsageMetrics(BaseModel):
    """Actual measured Gemini API & MCP tool usage for a turn (never fabricated)."""

    model_used: str | None = None
    fallback_used: bool = False
    model_calls: int = 0
    tool_calls: int = 0
    retries: int = 0
    prompt_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    latency_ms: float = 0.0


class PreferenceCuisineStat(BaseModel):
    cuisine: str
    order_count: int


class PreferenceDishStat(BaseModel):
    dish_id: str
    dish_name: str
    restaurant_id: str
    total_quantity: int
    order_count: int


class PreferenceRestaurantStat(BaseModel):
    restaurant_id: str
    restaurant_name: str
    order_count: int


class PreferenceMemorySummary(BaseModel):
    """Read-only soft preference summary derived deterministically from non-cancelled past orders."""

    has_history: bool = False
    contributing_orders: int = 0
    excluded_cancelled_orders: int = 0
    average_order_total: int | None = None
    typical_spice_level: int | None = None
    preferred_cuisines: list[PreferenceCuisineStat] = Field(default_factory=list)
    frequent_dishes: list[PreferenceDishStat] = Field(default_factory=list)
    previous_restaurants: list[PreferenceRestaurantStat] = Field(default_factory=list)
    note: str = (
        "Soft preferences derived from past non-cancelled orders only. "
        "Never overrides profile diet, allergens, or explicit hard constraints."
    )


class PendingConsent(BaseModel):
    """Server-side pending order consent bound to user, conversation, cart version, and confirmation."""

    confirmation_id: UUID
    user_id: UUID
    conversation_id: UUID
    cart_version: int
    restaurant_id: str
    total_amount: int
    expires_at: datetime
    approval_stage: str
    budget_overrun: bool = False
    budget_warning_acked: bool = False
    max_budget: int | None = None


class ConversationConstraints(BaseModel):
    """Persistent multi-turn constraints retained across turns for one conversation."""

    diet_override: str | None = None
    additional_allergens: list[str] = Field(default_factory=list)
    city: str | None = None
    explicit_max_total_budget: int | None = Field(default=None, gt=0)
    max_unit_price: int | None = Field(default=None, gt=0)
    max_eta_minutes: int | None = Field(default=None, gt=0)
    cuisine: str | None = None
    min_spice: int | None = Field(default=None, ge=0, le=5)
    max_spice: int | None = Field(default=None, ge=0, le=5)
    preferred_spice: int | None = Field(default=None, ge=0, le=5)
    min_rating: float | None = Field(default=None, ge=0.0, le=5.0)
    quantity: int | None = Field(default=None, ge=1, le=50)
    priority: PriorityMode | None = None


class ConversationState(BaseModel):
    """Serialized conversation state persisted in genie_conversations.state_json."""

    constraints: ConversationConstraints = Field(default_factory=ConversationConstraints)
    active_restaurant_id: str | None = None
    active_group_restaurant_id: str | None = None
    active_group_dish_ids: list[str] = Field(default_factory=list)
    active_group_quantities: dict[str, int] = Field(default_factory=dict)
    last_dish_id: str | None = None
    last_recommendations: list[dict[str, Any]] = Field(default_factory=list)
    pending_trade_offs: list[dict[str, Any]] = Field(default_factory=list)
    pending_consent: PendingConsent | None = None
    last_model_used: str | None = None


class GenieStreamEvent(BaseModel):
    event: StreamEventType
    data: dict[str, Any] = Field(default_factory=dict)


class CreateConversationRequest(BaseModel):
    title: str | None = Field(default=None, max_length=200)


class SendMessageRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


class ConfirmOrderRequest(BaseModel):
    confirmation_id: UUID


class ApproveConfirmationRequest(BaseModel):
    confirmation_id: UUID
    approve_high_value: bool = False
    acknowledge_budget_overrun: bool = False


class AcceptTradeOffRequest(BaseModel):
    proposal_index: int = Field(ge=0, le=10)


class GenieMessageResponse(BaseModel):
    id: UUID
    conversation_id: UUID
    role: Literal["user", "assistant"]
    content: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class GenieConversationSummary(BaseModel):
    id: UUID
    title: str
    pending_confirmation_id: UUID | None = None
    created_at: datetime
    updated_at: datetime


class GenieConversationDetail(BaseModel):
    id: UUID
    title: str
    state: ConversationState
    pending_confirmation_id: UUID | None = None
    messages: list[GenieMessageResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class GenieTurnResponse(BaseModel):
    conversation_id: UUID
    assistant_message: str
    tool_traces: list[ToolTraceEvent] = Field(default_factory=list)
    recommendations: list[RankedDishRecommendation] = Field(default_factory=list)
    safety_passport: SafetyPassport | None = None
    trade_off_proposals: list[TradeOffProposal] = Field(default_factory=list)
    order_preview: dict[str, Any] | None = None
    clarification_required: bool = False
    confirmation_required: bool = False
    pending_consent: PendingConsent | None = None
    order_placed: dict[str, Any] | None = None
    state: ConversationState
    metrics: UsageMetrics
