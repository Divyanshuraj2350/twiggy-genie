from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session, sessionmaker

from backend.app.commerce import service
from backend.app.commerce.deps import get_current_user
from backend.app.core.config import settings
from backend.app.core.constants import LIFECYCLE_CANCELLED, LIFECYCLE_DELIVERED, MAX_ITEM_QUANTITY
from backend.app.core.database import get_db
from backend.app.models.entities import User
from backend.app.safety.constraints import PriorityMode
from backend.app.schemas.commerce import (
    AddToCartRequest,
    ApproveConfirmationRequest,
    CartResponse,
    OrderConfirmationResponse,
    OrderListResponse,
    OrderResponse,
    PlaceOrderRequest,
    PreviewOrderRequest,
    RestaurantMenuResponse,
    RestaurantSearchResponse,
    SwapCartItemRequest,
    UpdateCartItemRequest,
)

router = APIRouter(prefix="/api", tags=["commerce"])


@router.get("/restaurants", response_model=RestaurantSearchResponse)
def search_restaurants(
    city: str | None = Query(default=None),
    cuisine: str | None = Query(default=None),
    query: str | None = Query(default=None),
    open_only: bool = Query(default=True),
    price_band: int | None = Query(default=None, ge=1, le=4),
    min_rating: float | None = Query(default=None, ge=0.0, le=5.0),
    max_price: int | None = Query(default=None, gt=0),
    max_total_budget: int | None = Query(default=None, gt=0),
    min_spice: int | None = Query(default=None, ge=0, le=5),
    max_spice: int | None = Query(default=None, ge=0, le=5),
    max_eta: int | None = Query(default=None, gt=0),
    diet: str | None = Query(default=None),
    exclude_allergens: list[str] | None = Query(default=None),
    quantity: int = Query(default=1, ge=1, le=MAX_ITEM_QUANTITY),
    preferred_cuisine: str | None = Query(default=None),
    preferred_spice: int | None = Query(default=None, ge=0, le=5),
    preferred_rating: float | None = Query(default=None, ge=0.0, le=5.0),
    priority: PriorityMode = Query(default="balanced"),
    top_k: int = Query(default=5, ge=1, le=20),
    respect_existing_cart: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RestaurantSearchResponse:
    return service.search_restaurants(
        db,
        current_user,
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


@router.get("/restaurants/{restaurant_id}/menu", response_model=RestaurantMenuResponse)
def get_menu(
    restaurant_id: str,
    safe_only: bool = Query(default=False),
    quantity: int = Query(default=1, ge=1, le=MAX_ITEM_QUANTITY),
    max_total_budget: int | None = Query(default=None, gt=0),
    max_eta: int | None = Query(default=None, gt=0),
    min_spice: int | None = Query(default=None, ge=0, le=5),
    max_spice: int | None = Query(default=None, ge=0, le=5),
    preferred_spice: int | None = Query(default=None, ge=0, le=5),
    preferred_rating: float | None = Query(default=None, ge=0.0, le=5.0),
    priority: PriorityMode = Query(default="balanced"),
    top_k: int = Query(default=5, ge=1, le=20),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RestaurantMenuResponse:
    return service.get_restaurant_menu(
        db,
        current_user,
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


@router.get("/cart", response_model=CartResponse)
def get_cart(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    return service.view_cart(db, current_user)


@router.post("/cart/items", response_model=CartResponse, status_code=status.HTTP_201_CREATED)
def add_item_to_cart(
    payload: AddToCartRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    return service.add_to_cart(db, current_user, payload.dish_id, payload.quantity)


@router.patch("/cart/items/{dish_id}", response_model=CartResponse)
def update_item_quantity(
    dish_id: str,
    payload: UpdateCartItemRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    return service.update_cart_item(db, current_user, dish_id, payload.quantity)


@router.delete("/cart/items/{dish_id}", response_model=CartResponse)
def remove_item_from_cart(
    dish_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    return service.remove_from_cart(db, current_user, dish_id)


@router.post("/cart/swap", response_model=CartResponse)
def swap_item_in_cart(
    payload: SwapCartItemRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    return service.swap_cart_item(
        db,
        current_user,
        old_dish_id=payload.old_dish_id,
        new_dish_id=payload.new_dish_id,
        quantity=payload.quantity,
    )


@router.delete("/cart", response_model=CartResponse)
def empty_cart(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    return service.clear_cart(db, current_user)


@router.post("/orders/preview", response_model=OrderConfirmationResponse)
def preview_order_endpoint(
    payload: PreviewOrderRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderConfirmationResponse:
    return service.preview_order(
        db,
        current_user,
        max_budget=payload.max_budget,
        acknowledge_budget_overrun=payload.acknowledge_budget_overrun,
    )


@router.post(
    "/orders/confirmations/{confirmation_id}/approve",
    response_model=OrderConfirmationResponse,
)
def approve_order_confirmation(
    confirmation_id: UUID,
    payload: ApproveConfirmationRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderConfirmationResponse:
    return service.approve_confirmation(
        db,
        current_user,
        confirmation_id,
        approve_high_value=payload.approve_high_value,
        acknowledge_budget_overrun=payload.acknowledge_budget_overrun,
    )


@router.post("/orders/place", response_model=OrderResponse, status_code=status.HTTP_201_CREATED)
def place_order_endpoint(
    payload: PlaceOrderRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderResponse:
    return service.place_order(db, current_user, payload.confirmation_id)


@router.get("/orders", response_model=OrderListResponse)
def list_my_orders(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderListResponse:
    return OrderListResponse(orders=service.list_orders(db, current_user))


@router.get("/orders/{order_id}", response_model=OrderResponse)
def track_order_endpoint(
    order_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderResponse:
    return service.track_order(db, current_user, order_id)


@router.get("/orders/{order_id}/stream")
async def stream_order_tracking(
    order_id: UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    # Verify authenticated ownership immediately before opening the SSE stream.
    initial = service.track_order(db, current_user, order_id)
    user_id = current_user.id
    # Bind short-lived polling sessions to the same DB engine as this request
    # (never fall back to a different branch under dependency overrides).
    poll_session_factory = sessionmaker(
        bind=db.get_bind(),
        autocommit=False,
        autoflush=False,
    )
    poll_interval = max(0.2, float(settings.order_stream_poll_seconds))
    terminal_statuses = {LIFECYCLE_DELIVERED, LIFECYCLE_CANCELLED}

    async def _event_stream() -> AsyncIterator[str]:
        last_key = (initial.status, initial.cancellable)
        yield f"event: order_status\ndata: {json.dumps(initial.model_dump(mode='json'))}\n\n"
        if initial.status in terminal_statuses:
            yield f"event: done\ndata: {json.dumps({'order_id': str(order_id), 'status': initial.status})}\n\n"
            return

        # Bounded polling using short-lived DB sessions (no long-lived DB transactions).
        max_polls = 240
        for _ in range(max_polls):
            if await request.is_disconnected():
                return
            await asyncio.sleep(poll_interval)
            if await request.is_disconnected():
                return

            def _fetch_latest():
                with poll_session_factory() as poll_db:
                    user_obj = poll_db.get(User, user_id)
                    if user_obj is None:
                        return None
                    return service.track_order(poll_db, user_obj, order_id)

            latest = await asyncio.to_thread(_fetch_latest)
            if latest is None:
                return
            key = (latest.status, latest.cancellable)
            if key != last_key:
                last_key = key
                yield f"event: order_status\ndata: {json.dumps(latest.model_dump(mode='json'))}\n\n"
            if latest.status in terminal_statuses:
                yield f"event: done\ndata: {json.dumps({'order_id': str(order_id), 'status': latest.status})}\n\n"
                return

    return StreamingResponse(
        _event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/orders/{order_id}/cancel", response_model=OrderResponse)
def cancel_order_endpoint(
    order_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderResponse:
    return service.cancel_order(db, current_user, order_id)
