from __future__ import annotations

import pytest
from starlette.requests import Request

from backend.app.core.config import Settings, settings
from backend.app.core.rate_limit import (
    ConcurrencyLimiter,
    RateLimitExceeded,
    SlidingWindowRateLimiter,
    genie_concurrency,
    get_client_ip,
    rate_limiter,
)


def _make_request(peer_host: str, xff: str | None = None) -> Request:
    headers = []
    if xff is not None:
        headers.append((b"x-forwarded-for", xff.encode("latin-1")))
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/eval/token",
        "headers": headers,
        "client": (peer_host, 12345),
    }
    return Request(scope)


def test_sliding_window_rate_limiter_and_bounds() -> None:
    lim = SlidingWindowRateLimiter(max_keys=100, window_seconds=60.0)
    assert lim.check_and_record("ip:1", limit=2) == (True, 0)
    assert lim.check_and_record("ip:1", limit=2) == (True, 0)
    allowed, retry_after = lim.check_and_record("ip:1", limit=2)
    assert allowed is False
    assert retry_after >= 1
    # Separate identifier is isolated
    assert lim.check_and_record("ip:2", limit=2) == (True, 0)
    # Bounded key eviction does not crash or exceed max_keys
    for i in range(150):
        lim.check_and_record(f"bulk:{i}", limit=5)
    assert len(lim._buckets) <= 100


def test_proxy_header_not_trusted_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "trust_proxy_headers", False)
    req = _make_request("10.0.0.5", xff="203.0.113.1, 198.51.100.2")
    assert get_client_ip(req) == "10.0.0.5"

    monkeypatch.setattr(settings, "trust_proxy_headers", True)
    # Rightmost proxy-appended IP is used, never spoofed leftmost entry.
    assert get_client_ip(req) == "198.51.100.2"


def test_concurrency_limiter_isolation_and_exception_cleanup() -> None:
    conc = ConcurrencyLimiter(max_keys=100)
    assert conc.acquire("user-a", limit=2) is True
    assert conc.acquire("user-a", limit=2) is True
    assert conc.acquire("user-a", limit=2) is False
    # Other user is unaffected
    assert conc.acquire("user-b", limit=2) is True
    conc.release("user-b")
    conc.release("user-a")
    conc.release("user-a")
    assert conc.active_count("user-a") == 0

    with pytest.raises(RuntimeError):
        with conc.slot("user-a", limit=1):
            assert conc.active_count("user-a") == 1
            raise RuntimeError("boom")
    # Slot released even on exception
    assert conc.active_count("user-a") == 0


def test_eval_token_rate_limit_429_and_health_unrestricted(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    rate_limiter.reset()
    genie_concurrency.reset()
    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    monkeypatch.setattr(settings, "rate_limit_eval_token_per_min", 1)

    try:
        # First invalid payload still hits the limiter and consumes the 1/min slot.
        r1 = client.post("/api/eval/token", json={"diet": "invalid", "allergens": [], "city": "Bengaluru"})
        assert r1.status_code == 422

        r2 = client.post("/api/eval/token", json={"diet": "veg", "allergens": [], "city": "Bengaluru"})
        assert r2.status_code == 429
        assert "Retry-After" in r2.headers
        assert int(r2.headers["Retry-After"]) >= 1
        assert r2.json()["error"]["code"] == "RATE_LIMITED"

        # Health endpoint stays unrestricted.
        for _ in range(5):
            assert client.get("/health").status_code == 200
    finally:
        rate_limiter.reset()
        genie_concurrency.reset()


def test_production_settings_validation() -> None:
    base = dict(
        app_env="production",
        database_url="postgresql://realuser:realpass@ep-prod.neon.tech/neondb?sslmode=require",
        jwt_secret="a" * 48,
        gemini_api_key="real-key-placeholder-check-ok",
        frontend_origins="https://twiggy-genie.vercel.app",
        mcp_allowed_hosts="twiggy-genie.onrender.com,127.0.0.1:*",
        mcp_allowed_origins="https://twiggy-genie.vercel.app,https://twiggy-genie.onrender.com",
        genie_mcp_url="https://twiggy-genie.onrender.com/mcp",
    )
    assert Settings(**base).validate_production_settings() == []

    # Legitimate same-container loopback GENIE_MCP_URL is allowed with warning (not blocked).
    loopback = Settings(**{**base, "genie_mcp_url": "http://127.0.0.1:8000/mcp"})
    warns = loopback.validate_production_settings()
    assert len(warns) == 1 and "loopback" in warns[0].lower()

    # Missing/weak required production settings fail closed.
    bad_cases = [
        {"jwt_secret": "short"},
        {"jwt_secret": "CHANGE_ME_" + "x" * 30},
        {"database_url": "postgresql://USER:PASSWORD@HOST/DBNAME?sslmode=require"},
        {"gemini_api_key": None},
        {"frontend_origins": "http://localhost:5173"},
        {"mcp_allowed_hosts": "127.0.0.1:*,localhost:*"},
        {"mcp_allowed_origins": "http://127.0.0.1:*"},
        {"genie_mcp_url": "https://twiggy-genie.onrender.com/api"},
    ]
    for override in bad_cases:
        with pytest.raises(RuntimeError):
            Settings(**{**base, **override}).validate_production_settings()
