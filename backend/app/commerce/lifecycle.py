from __future__ import annotations

from datetime import UTC, datetime

from backend.app.core.config import settings
from backend.app.core.constants import (
    CANCELLABLE_STATUSES,
    LIFECYCLE_ACCEPTED,
    LIFECYCLE_CANCELLED,
    LIFECYCLE_DELIVERED,
    LIFECYCLE_OUT_FOR_DELIVERY,
    LIFECYCLE_PLACED,
    LIFECYCLE_PREPARING,
    ORDER_STORED_CANCELLED,
)


def compute_order_status(
    *,
    stored_status: str,
    placed_at: datetime,
    now: datetime | None = None,
) -> str:
    """Deterministically compute live order lifecycle status (restart-safe)."""
    if stored_status == ORDER_STORED_CANCELLED:
        return LIFECYCLE_CANCELLED

    current = now if now is not None else datetime.now(UTC)
    if placed_at.tzinfo is None:
        placed_at = placed_at.replace(tzinfo=UTC)
    elapsed = (current - placed_at).total_seconds()

    if elapsed < settings.lifecycle_placed_seconds:
        return LIFECYCLE_PLACED
    if elapsed < settings.lifecycle_accepted_seconds:
        return LIFECYCLE_ACCEPTED
    if elapsed < settings.lifecycle_preparing_seconds:
        return LIFECYCLE_PREPARING
    if elapsed < settings.lifecycle_out_for_delivery_seconds:
        return LIFECYCLE_OUT_FOR_DELIVERY
    return LIFECYCLE_DELIVERED


def is_cancellable(status: str) -> bool:
    return status in CANCELLABLE_STATUSES
