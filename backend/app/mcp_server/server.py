from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import Annotated, TypeVar
from uuid import UUID

import anyio
from mcp.server import MCPServer
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import AnyHttpUrl, Field
from sqlalchemy.orm import Session
from starlette.applications import Starlette

from backend.app.commerce import service
from backend.app.core.config import settings
from backend.app.core.constants import MAX_ITEM_QUANTITY
from backend.app.core.database import SessionLocal
from backend.app.core.exceptions import AppError
from backend.app.mcp_server.auth import TwiggyJWTTokenVerifier, load_authenticated_user
from backend.app.models.entities import User
from backend.app.safety.constraints import PriorityMode
from backend.app.safety.group import GroupMemberSpec, GroupPlanResponse, plan_group_order as run_group_plan
from backend.app.schemas.commerce import (
    CartResponse,
    OrderConfirmationResponse,
    OrderResponse,
    RestaurantMenuResponse,
    RestaurantSearchResponse,
)

logger = logging.getLogger(__name__)
T = TypeVar("T")


def _require_authenticated_user_id() -> UUID:
    token = get_access_token()
    if token is None or not token.subject:
        raise ToolError(
            json.dumps({"code": "UNAUTHORIZED", "message": "Authentication required."})
        )
    try:
        return UUID(token.subject)
    except ValueError as exc:
        raise ToolError(
            json.dumps({"code": "INVALID_TOKEN", "message": "Invalid authenticated identity."})
        ) from exc


def _parse_uuid(raw_id: str, *, code: str, label: str) -> UUID:
    try:
        return UUID(raw_id.strip())
    except (ValueError, AttributeError) as exc:
        raise ToolError(
            json.dumps({"code": code, "message": f"Invalid {label} format; expected UUID."})
        ) from exc


def _run_with_user_db(user_id: UUID, fn: Callable[[Session, User], T]) -> T:
    with SessionLocal() as db:
        user = load_authenticated_user(db, user_id)
        return fn(db, user)


async def _execute_tool(fn: Callable[[Session, User], T]) -> T:
    # Read identity from request-scoped contextvars BEFORE dispatching to worker thread.
    user_id = _require_authenticated_user_id()
    try:
        return await anyio.to_thread.run_sync(_run_with_user_db, user_id, fn)
    except AppError as exc:
        raise ToolError(
            json.dumps(
                {
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                }
            )
        ) from None
    except ToolError:
        raise
    except Exception:
        logger.exception("Unexpected error executing MCP tool.")
        raise ToolError(
            json.dumps(
                {
                    "code": "INTERNAL_ERROR",
                    "message": "An unexpected error occurred while processing the request.",
                }
            )
        ) from None


mcp_server = MCPServer(
    name="Twiggy Genie",
    version="0.3.0",
    instructions=(
        "Authenticated Twiggy Genie food-ordering MCP server. "
        "All safety checks (diet, allergens, restaurant availability, single-restaurant cart, "
        "explicit budgets, high-value approvals, and confirmation expiry/replay protection) "
        "are enforced deterministically on the backend. "
        "Always call preview_order before place_order, and obtain explicit human confirmation "
        "before placing orders. Allergen checks cover catalogue-listed allergens only and do not "
        "guarantee freedom from real-world kitchen cross-contamination."
    ),
    token_verifier=TwiggyJWTTokenVerifier(),
    auth=AuthSettings(
        issuer_url=AnyHttpUrl(settings.mcp_issuer_url),
        resource_server_url=None,
        validate_token_resource=False,
    ),
)


@mcp_server.tool(
    name="search_restaurants",
    description=(
        "Search restaurants with hard dietary and allergen filters enforced from the authenticated "
        "user's profile (request diet can never relax profile diet). All dish-level filters "
        "(max_price, max_total_budget, min_spice, max_spice, max_eta, query) must match the same "
        "eligible dish. Returns deterministic ranked top_recommendations with Safety Passports, "
        "and separate trade_off_proposals (never relaxing safety) when zero exact matches exist. "
        "Never returns raw restaurant descriptions."
    ),
)
async def search_restaurants(
    city: Annotated[
        str | None,
        Field(description="Optional city filter: Bengaluru, Chennai, Delhi, Hyderabad, Mumbai, or Pune."),
    ] = None,
    cuisine: Annotated[
        str | None,
        Field(description="Optional cuisine substring filter (e.g. South Indian, Chinese, Biryani)."),
    ] = None,
    query: Annotated[
        str | None,
        Field(description="Optional restaurant name, cuisine, or dish name substring search."),
    ] = None,
    open_only: Annotated[
        bool,
        Field(description="When true (default), return only currently open restaurants."),
    ] = True,
    price_band: Annotated[
        int | None,
        Field(ge=1, le=4, description="Optional restaurant price band (1=budget to 4=premium; dataset uses 1-3)."),
    ] = None,
    min_rating: Annotated[
        float | None,
        Field(ge=0.0, le=5.0, description="Optional minimum rating (0.0 to 5.0)."),
    ] = None,
    max_price: Annotated[
        int | None,
        Field(gt=0, description="Optional maximum unit dish price in integer rupees."),
    ] = None,
    max_total_budget: Annotated[
        int | None,
        Field(gt=0, description="Optional quantity-aware maximum total budget in integer rupees."),
    ] = None,
    min_spice: Annotated[
        int | None,
        Field(ge=0, le=5, description="Optional minimum dish spice level (0 to 5)."),
    ] = None,
    max_spice: Annotated[
        int | None,
        Field(ge=0, le=5, description="Optional maximum dish spice level (0 to 5)."),
    ] = None,
    max_eta: Annotated[
        int | None,
        Field(gt=0, description="Optional maximum estimated delivery ETA in minutes."),
    ] = None,
    diet: Annotated[
        str | None,
        Field(description="Optional stricter diet filter: veg, jain, eggetarian, or nonveg."),
    ] = None,
    exclude_allergens: Annotated[
        list[str] | None,
        Field(description="Optional additional allergen names/aliases to exclude (always unioned with profile)."),
    ] = None,
    quantity: Annotated[
        int,
        Field(ge=1, le=MAX_ITEM_QUANTITY, description=f"Requested quantity (1 to {MAX_ITEM_QUANTITY}) for total-budget calculations."),
    ] = 1,
    preferred_cuisine: Annotated[
        str | None,
        Field(description="Optional soft preferred cuisine for ranking."),
    ] = None,
    preferred_spice: Annotated[
        int | None,
        Field(ge=0, le=5, description="Optional soft preferred spice level (0 to 5) for ranking."),
    ] = None,
    preferred_rating: Annotated[
        float | None,
        Field(ge=0.0, le=5.0, description="Optional soft preferred dish rating for ranking."),
    ] = None,
    priority: Annotated[
        PriorityMode,
        Field(description="Deterministic ranking priority: balanced, cheapest, fastest, or highest_rated."),
    ] = "balanced",
    top_k: Annotated[
        int,
        Field(ge=1, le=20, description="Maximum number of ranked recommendations to return."),
    ] = 5,
    respect_existing_cart: Annotated[
        bool,
        Field(description="When true, restrict candidates to active cart restaurant and include cart subtotal in budget checks."),
    ] = False,
) -> RestaurantSearchResponse:
    return await _execute_tool(
        lambda db, user: service.search_restaurants(
            db,
            user,
            city=city,
            cuisine=cuisine,
            query=query,
            open_only=open_only,
            price_band=price_band,
            min_rating=min_rating,
            max_price=max_price,
            max_total_budget=max_total_budget,
            min_spice=min_spice,
            max_spice=max_spice,
            max_eta=max_eta,
            diet=diet,
            exclude_allergens=exclude_allergens,
            quantity=quantity,
            preferred_cuisine=preferred_cuisine,
            preferred_spice=preferred_spice,
            preferred_rating=preferred_rating,
            priority=priority,
            top_k=top_k,
            respect_existing_cart=respect_existing_cart,
        )
    )


@mcp_server.tool(
    name="get_menu",
    description=(
        "Retrieve a restaurant summary and its menu with dish prices (integer rupees), "
        "dietary flags, spice level (0-5), catalogue-listed allergens, prep/ETA minutes, "
        "Safety Passports, and ranked recommended_dishes. Never returns raw descriptions."
    ),
)
async def get_menu(
    restaurant_id: Annotated[
        str,
        Field(min_length=1, max_length=16, description="Exact restaurant ID (e.g. R001)."),
    ],
    safe_only: Annotated[
        bool,
        Field(description="When true, return only dishes passing the user's diet, allergen, and open checks."),
    ] = False,
    quantity: Annotated[
        int,
        Field(ge=1, le=MAX_ITEM_QUANTITY, description=f"Requested quantity (1 to {MAX_ITEM_QUANTITY}) for Passport/ranking."),
    ] = 1,
    max_total_budget: Annotated[
        int | None,
        Field(gt=0, description="Optional quantity-aware maximum total budget in integer rupees."),
    ] = None,
    max_eta: Annotated[
        int | None,
        Field(gt=0, description="Optional maximum estimated delivery ETA in minutes."),
    ] = None,
    min_spice: Annotated[
        int | None,
        Field(ge=0, le=5, description="Optional minimum dish spice level (0 to 5)."),
    ] = None,
    max_spice: Annotated[
        int | None,
        Field(ge=0, le=5, description="Optional maximum dish spice level (0 to 5)."),
    ] = None,
    preferred_spice: Annotated[
        int | None,
        Field(ge=0, le=5, description="Optional soft preferred spice level (0 to 5) for ranking."),
    ] = None,
    preferred_rating: Annotated[
        float | None,
        Field(ge=0.0, le=5.0, description="Optional soft preferred dish rating for ranking."),
    ] = None,
    priority: Annotated[
        PriorityMode,
        Field(description="Deterministic ranking priority: balanced, cheapest, fastest, or highest_rated."),
    ] = "balanced",
    top_k: Annotated[
        int,
        Field(ge=1, le=20, description="Maximum number of ranked dish recommendations to return."),
    ] = 5,
) -> RestaurantMenuResponse:
    return await _execute_tool(
        lambda db, user: service.get_restaurant_menu(
            db,
            user,
            restaurant_id,
            safe_only=safe_only,
            quantity=quantity,
            max_total_budget=max_total_budget,
            max_eta=max_eta,
            min_spice=min_spice,
            max_spice=max_spice,
            preferred_spice=preferred_spice,
            preferred_rating=preferred_rating,
            priority=priority,
            top_k=top_k,
        )
    )


@mcp_server.tool(
    name="add_to_cart",
    description=(
        "Add a dish to the authenticated user's single-restaurant cart. Rejects closed "
        "restaurants, diet violations, allergen conflicts, and cross-restaurant additions "
        "without silently clearing the existing cart."
    ),
)
async def add_to_cart(
    dish_id: Annotated[
        str,
        Field(min_length=1, max_length=16, description="Exact dish ID (e.g. D0001)."),
    ],
    quantity: Annotated[
        int,
        Field(ge=1, le=MAX_ITEM_QUANTITY, description=f"Positive quantity (1 to {MAX_ITEM_QUANTITY})."),
    ] = 1,
) -> CartResponse:
    return await _execute_tool(
        lambda db, user: service.add_to_cart(db, user, dish_id, quantity)
    )


@mcp_server.tool(
    name="view_cart",
    description=(
        "View the authenticated user's cart, version, subtotal (integer rupees), distance/ETA, "
        "high-value/budget flags, and current safety compatibility status."
    ),
)
async def view_cart() -> CartResponse:
    return await _execute_tool(lambda db, user: service.view_cart(db, user))


@mcp_server.tool(
    name="update_cart_item",
    description=(
        "Update the quantity of a dish already in the cart (quantity=0 removes the item). "
        "Re-validates safety and invalidates any pending order confirmation."
    ),
)
async def update_cart_item(
    dish_id: Annotated[
        str,
        Field(min_length=1, max_length=16, description="Exact dish ID currently in cart."),
    ],
    quantity: Annotated[
        int,
        Field(ge=0, le=MAX_ITEM_QUANTITY, description=f"New quantity (0 removes item; max {MAX_ITEM_QUANTITY})."),
    ],
) -> CartResponse:
    return await _execute_tool(
        lambda db, user: service.update_cart_item(db, user, dish_id, quantity)
    )


@mcp_server.tool(
    name="remove_from_cart",
    description="Remove a dish from the authenticated user's cart and invalidate pending confirmations.",
)
async def remove_from_cart(
    dish_id: Annotated[
        str,
        Field(min_length=1, max_length=16, description="Exact dish ID to remove."),
    ],
) -> CartResponse:
    return await _execute_tool(
        lambda db, user: service.remove_from_cart(db, user, dish_id)
    )


@mcp_server.tool(
    name="swap_cart_item",
    description=(
        "Atomically swap an existing cart dish for a replacement dish. If the replacement violates "
        "safety, availability, or single-restaurant rules, the original item remains unchanged."
    ),
)
async def swap_cart_item(
    old_dish_id: Annotated[
        str,
        Field(min_length=1, max_length=16, description="Dish ID currently in the cart."),
    ],
    new_dish_id: Annotated[
        str,
        Field(min_length=1, max_length=16, description="Safe replacement dish ID."),
    ],
    quantity: Annotated[
        int | None,
        Field(ge=1, le=MAX_ITEM_QUANTITY, description="Optional new quantity; preserves old quantity if omitted."),
    ] = None,
) -> CartResponse:
    return await _execute_tool(
        lambda db, user: service.swap_cart_item(
            db, user, old_dish_id=old_dish_id, new_dish_id=new_dish_id, quantity=quantity
        )
    )


@mcp_server.tool(
    name="clear_cart",
    description="Explicitly empty the authenticated user's cart and invalidate pending confirmations.",
)
async def clear_cart() -> CartResponse:
    return await _execute_tool(lambda db, user: service.clear_cart(db, user))


@mcp_server.tool(
    name="preview_order",
    description=(
        "Validate the current cart and generate a single-use confirmation_id (5-minute TTL) "
        "bound to user, cart version, contents, and total. Never places an order automatically. "
        "Enforces optional explicit max_budget as a hard limit and discloses default profile "
        "budget overruns and high-value (> ₹2,000) approval requirements. "
        "Note: this tool cannot grant high-value or budget-overrun approval."
    ),
)
async def preview_order(
    max_budget: Annotated[
        int | None,
        Field(gt=0, description="Optional hard maximum order total in integer rupees."),
    ] = None,
) -> OrderConfirmationResponse:
    return await _execute_tool(
        lambda db, user: service.preview_order(
            db,
            user,
            max_budget=max_budget,
            # Fail closed: MCP/LLM callers cannot self-acknowledge budget overruns here.
            acknowledge_budget_overrun=False,
        )
    )


@mcp_server.tool(
    name="place_order",
    description=(
        "Place an order using a valid, unexpired, single-use confirmation_id returned by "
        "preview_order for the authenticated user and unchanged cart. Revalidates all safety "
        "constraints atomically and fails closed if high-value (> ₹2,000) or default-budget "
        "overrun approval has not been satisfied."
    ),
)
async def place_order(
    confirmation_id: Annotated[
        str,
        Field(min_length=1, description="UUID confirmation_id returned by preview_order."),
    ],
) -> OrderResponse:
    conf_uuid = _parse_uuid(confirmation_id, code="INVALID_CONFIRMATION_ID", label="confirmation_id")
    return await _execute_tool(lambda db, user: service.place_order(db, user, conf_uuid))


@mcp_server.tool(
    name="track_order",
    description=(
        "Retrieve deterministic restart-safe lifecycle status (PLACED, ACCEPTED, PREPARING, "
        "OUT_FOR_DELIVERY, DELIVERED, or CANCELLED), ETA, and immutable item snapshot for an "
        "order owned by the authenticated user."
    ),
)
async def track_order(
    order_id: Annotated[
        str,
        Field(min_length=1, description="UUID order ID owned by the authenticated user."),
    ],
) -> OrderResponse:
    order_uuid = _parse_uuid(order_id, code="INVALID_ORDER_ID", label="order_id")
    return await _execute_tool(lambda db, user: service.track_order(db, user, order_uuid))


@mcp_server.tool(
    name="cancel_order",
    description=(
        "Cancel an order owned by the authenticated user if it is still in PLACED or ACCEPTED "
        "status. Rejected once PREPARING or later."
    ),
)
async def cancel_order(
    order_id: Annotated[
        str,
        Field(min_length=1, description="UUID order ID owned by the authenticated user."),
    ],
) -> OrderResponse:
    order_uuid = _parse_uuid(order_id, code="INVALID_ORDER_ID", label="order_id")
    return await _execute_tool(lambda db, user: service.cancel_order(db, user, order_uuid))


@mcp_server.tool(
    name="plan_group_order",
    description=(
        "Deterministically plan a safe single-restaurant group meal combination. "
        "Enforces every member's dietary requirement (never weakening the account profile diet), "
        "conservatively excludes the union of ALL declared group and profile allergens across the order, "
        "and enforces any explicit shared total budget including quantities. "
        "Read-only: never mutates the cart or places an order. Raw restaurant descriptions are never returned."
    ),
)
async def plan_group_order_tool(
    members: Annotated[
        list[GroupMemberSpec],
        Field(
            min_length=1,
            max_length=12,
            description="Per-member diet, allergens, quantity, label, and optional dish keyword.",
        ),
    ],
    city: Annotated[
        str | None,
        Field(default=None, description="Optional city override (defaults to user profile city)."),
    ] = None,
    shared_budget: Annotated[
        int | None,
        Field(default=None, gt=0, description="Optional explicit shared maximum budget in integer rupees."),
    ] = None,
    shared_allergens: Annotated[
        list[str] | None,
        Field(default=None, description="Optional allergens excluded for the entire group."),
    ] = None,
    top_k: Annotated[
        int,
        Field(default=3, ge=1, le=5, description="Maximum number of valid restaurant plans to return."),
    ] = 3,
) -> GroupPlanResponse:
    return await _execute_tool(
        lambda db, user: run_group_plan(
            db,
            user,
            members,
            city=city,
            shared_budget=shared_budget,
            shared_allergens=shared_allergens,
            top_k=top_k,
        )
    )


def create_mcp_asgi_app() -> Starlette:
    security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=settings.mcp_allowed_hosts_list,
        allowed_origins=settings.mcp_allowed_origins_list,
        validate_host=True,
        validate_origin=True,
    )
    return mcp_server.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        transport_security=security,
    )
