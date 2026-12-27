from __future__ import annotations

from collections import Counter
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from backend.app.core.constants import ORDER_STORED_ACTIVE, ORDER_STORED_CANCELLED
from backend.app.genie.schemas import (
    PreferenceCuisineStat,
    PreferenceDishStat,
    PreferenceMemorySummary,
    PreferenceRestaurantStat,
)
from backend.app.models.entities import Dish, Order

CONTRIBUTING_ORDER_STATUSES: frozenset[str] = frozenset({ORDER_STORED_ACTIVE})


def build_preference_summary(db: Session, user_id: UUID) -> PreferenceMemorySummary:
    """Deterministically summarize soft preferences from an authenticated user's past orders.

    Rules:
    - Strictly scoped to ``user_id``.
    - Includes only non-cancelled (``ACTIVE``) orders; cancelled orders are excluded and counted.
    - Returns cold-start empty summary when the user has no contributing orders.
    - Read-only; never mutates carts, orders, or profiles.
    """
    orders = list(
        db.scalars(
            select(Order)
            .options(joinedload(Order.items), joinedload(Order.restaurant))
            .where(Order.user_id == user_id)
            .order_by(Order.placed_at.desc())
        ).unique()
    )

    cancelled_count = sum(1 for o in orders if o.status == ORDER_STORED_CANCELLED)
    active_orders = [o for o in orders if o.status in CONTRIBUTING_ORDER_STATUSES]

    if not active_orders:
        return PreferenceMemorySummary(
            has_history=False,
            contributing_orders=0,
            excluded_cancelled_orders=cancelled_count,
        )

    dish_ids = {item.dish_id for o in active_orders for item in o.items}
    spice_by_dish: dict[str, int] = {}
    if dish_ids:
        for d_id, spice in db.execute(
            select(Dish.id, Dish.spice_level).where(Dish.id.in_(dish_ids))
        ).all():
            spice_by_dish[d_id] = int(spice)

    cuisine_counts: Counter[str] = Counter()
    restaurant_counts: Counter[tuple[str, str]] = Counter()
    dish_order_counts: Counter[tuple[str, str, str]] = Counter()
    dish_qty_totals: Counter[tuple[str, str, str]] = Counter()
    total_spend = 0
    spice_weighted_sum = 0
    spice_weight_total = 0

    for order in active_orders:
        total_spend += int(order.total_amount)
        if order.restaurant is not None:
            cuisine_counts[order.restaurant.cuisine] += 1
            restaurant_counts[(order.restaurant_id, order.restaurant.name)] += 1
        seen_in_order: set[tuple[str, str, str]] = set()
        for item in order.items:
            key = (item.dish_id, item.dish_name, order.restaurant_id)
            dish_qty_totals[key] += int(item.quantity)
            if key not in seen_in_order:
                dish_order_counts[key] += 1
                seen_in_order.add(key)
            if item.dish_id in spice_by_dish:
                spice_weighted_sum += spice_by_dish[item.dish_id] * int(item.quantity)
                spice_weight_total += int(item.quantity)

    avg_total = round(total_spend / len(active_orders))
    typical_spice = (
        round(spice_weighted_sum / spice_weight_total) if spice_weight_total > 0 else None
    )

    preferred_cuisines = [
        PreferenceCuisineStat(cuisine=c, order_count=cnt)
        for c, cnt in sorted(cuisine_counts.items(), key=lambda x: (-x[1], x[0]))[:3]
    ]
    frequent_dishes = [
        PreferenceDishStat(
            dish_id=d_id,
            dish_name=d_name,
            restaurant_id=r_id,
            total_quantity=dish_qty_totals[(d_id, d_name, r_id)],
            order_count=cnt,
        )
        for (d_id, d_name, r_id), cnt in sorted(
            dish_order_counts.items(),
            key=lambda x: (-x[1], -dish_qty_totals[x[0]], x[0][0]),
        )[:5]
    ]
    previous_restaurants = [
        PreferenceRestaurantStat(restaurant_id=r_id, restaurant_name=r_name, order_count=cnt)
        for (r_id, r_name), cnt in sorted(
            restaurant_counts.items(), key=lambda x: (-x[1], x[0][0])
        )[:5]
    ]

    return PreferenceMemorySummary(
        has_history=True,
        contributing_orders=len(active_orders),
        excluded_cancelled_orders=cancelled_count,
        average_order_total=avg_total,
        typical_spice_level=typical_spice,
        preferred_cuisines=preferred_cuisines,
        frequent_dishes=frequent_dishes,
        previous_restaurants=previous_restaurants,
    )
