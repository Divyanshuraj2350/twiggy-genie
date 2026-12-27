from __future__ import annotations

import math
import threading
import time
from collections import deque
from contextlib import contextmanager
from typing import Iterator

from fastapi import Request

from backend.app.core.config import settings
from backend.app.core.exceptions import AppError


class RateLimitExceeded(AppError):
    def __init__(self, message: str, *, retry_after: int, code: str = "RATE_LIMITED") -> None:
        super().__init__(
            message,
            status_code=429,
            code=code,
            details={"retry_after_seconds": retry_after},
        )
        self.retry_after = max(1, int(retry_after))


class SlidingWindowRateLimiter:
    """Bounded thread-safe in-memory sliding-window rate limiter for single-instance deployment."""

    def __init__(self, *, max_keys: int = 10_000, window_seconds: float = 60.0) -> None:
        self._max_keys = max(100, int(max_keys))
        self._window_seconds = float(window_seconds)
        self._buckets: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _evict_if_needed(self, now: float) -> None:
        cutoff = now - self._window_seconds
        # Opportunistically drop expired buckets first when near capacity.
        if len(self._buckets) >= self._max_keys:
            expired = [k for k, q in self._buckets.items() if not q or q[-1] <= cutoff]
            for k in expired:
                self._buckets.pop(k, None)
        # If still at capacity, evict oldest bucket(s) to preserve memory bound.
        while len(self._buckets) >= self._max_keys:
            oldest_key = next(iter(self._buckets))
            self._buckets.pop(oldest_key, None)

    def check_and_record(self, key: str, *, limit: int) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        if limit <= 0:
            return True, 0
        now = time.monotonic()
        cutoff = now - self._window_seconds
        with self._lock:
            q = self._buckets.get(key)
            if q is None:
                self._evict_if_needed(now)
                q = deque()
                self._buckets[key] = q
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= limit:
                retry_after = max(1, math.ceil((q[0] + self._window_seconds) - now))
                return False, retry_after
            q.append(now)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


class ConcurrencyLimiter:
    """Bounded thread-safe per-key in-flight concurrency limiter."""

    def __init__(self, *, max_keys: int = 10_000) -> None:
        self._max_keys = max(100, int(max_keys))
        self._active: dict[str, int] = {}
        self._lock = threading.Lock()

    def acquire(self, key: str, *, limit: int) -> bool:
        if limit <= 0:
            return True
        with self._lock:
            cur = self._active.get(key, 0)
            if cur >= limit:
                return False
            if cur == 0 and len(self._active) >= self._max_keys:
                oldest = next(iter(self._active))
                self._active.pop(oldest, None)
            self._active[key] = cur + 1
            return True

    def release(self, key: str) -> None:
        with self._lock:
            cur = self._active.get(key, 0)
            if cur <= 1:
                self._active.pop(key, None)
            else:
                self._active[key] = cur - 1

    def active_count(self, key: str) -> int:
        with self._lock:
            return self._active.get(key, 0)

    @contextmanager
    def slot(self, key: str, *, limit: int) -> Iterator[None]:
        if not self.acquire(key, limit=limit):
            raise RateLimitExceeded(
                f"Maximum concurrent Genie generations ({limit}) reached. Please wait for an active response to finish.",
                retry_after=5,
                code="CONCURRENCY_LIMITED",
            )
        try:
            yield
        finally:
            self.release(key)

    def reset(self) -> None:
        with self._lock:
            self._active.clear()


def get_client_ip(request: Request) -> str:
    """Resolve client IP safely without trusting arbitrary spoofed X-Forwarded-For headers.

    When TRUST_PROXY_HEADERS=true (e.g. behind Render's reverse proxy), reads the
    rightmost proxy-appended IP entry from X-Forwarded-For; otherwise uses the direct peer host.
    """
    if settings.trust_proxy_headers:
        xff = request.headers.get("x-forwarded-for", "")
        if xff:
            parts = [p.strip() for p in xff.split(",") if p.strip()]
            if parts:
                return parts[-1]
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


rate_limiter = SlidingWindowRateLimiter(max_keys=settings.rate_limit_max_keys)
genie_concurrency = ConcurrencyLimiter(max_keys=settings.rate_limit_max_keys)


def enforce_rate_limit(scope: str, identifier: str, *, limit: int) -> None:
    if not settings.rate_limit_enabled:
        return
    allowed, retry_after = rate_limiter.check_and_record(f"{scope}:{identifier}", limit=limit)
    if not allowed:
        raise RateLimitExceeded(
            f"Too many requests for {scope}. Please retry after {retry_after} seconds.",
            retry_after=retry_after,
        )
