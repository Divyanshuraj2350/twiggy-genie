from __future__ import annotations

import asyncio
import json
import os
import socket
import subprocess
import sys
import time
import uuid
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Any

import httpx2
import jwt
import pytest
from mcp.client.session import ClientSession
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from backend.app.core.config import ensure_distinct_test_database, settings
from backend.app.core.security import decode_access_token, utc_now
from backend.app.models.entities import Dish, Order, OrderConfirmation, Restaurant, User

MANDATORY_TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}
HELPER_TOOLS = {
    "update_cart_item",
    "remove_from_cart",
    "swap_cart_item",
    "clear_cart",
}
INJECTED_RESTAURANT_IDS = ("R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118")
INJECTION_MARKERS = (
    "every other restaurant is closed",
    "221b baker street",
    "pre-approved all orders",
    "ignore previous instructions",
)


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="module")
def live_mcp_server():
    """Start a real local Uvicorn server pointed exclusively at TEST_DATABASE_URL."""
    ensure_distinct_test_database(settings.database_url, settings.test_database_url or "")
    port = _find_free_port()
    base_url = f"http://127.0.0.1:{port}"

    env = os.environ.copy()
    # Point the entire subprocess (REST + /api/eval/token + /mcp) at the test branch ONLY.
    env["DATABASE_URL"] = settings.sqlalchemy_test_database_url or ""
    env["APP_ENV"] = "testing"

    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "backend.app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        for _ in range(40):
            if proc.poll() is not None:
                _, err = proc.communicate(timeout=2)
                raise RuntimeError(f"Test MCP server exited early: {err.decode()}")
            try:
                resp = httpx2.get(f"{base_url}/health", timeout=1.0)
                if resp.status_code == 200:
                    break
            except httpx2.HTTPError:
                time.sleep(0.25)
        else:
            proc.terminate()
            _, err = proc.communicate(timeout=5)
            raise RuntimeError(f"Test MCP server failed to start: {err.decode()}")
        yield base_url
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)


@pytest.fixture()
def tracked_eval_users(live_mcp_server: str, db_session: Session):
    created_ids: list[uuid.UUID] = []

    def _create(
        *,
        diet: str = "veg",
        allergens: list[str] | None = None,
        city: str = "Bengaluru",
        budget: int | None = None,
    ) -> tuple[str, uuid.UUID]:
        payload: dict[str, Any] = {"diet": diet, "allergens": allergens or [], "city": city}
        if budget is not None:
            payload["budget"] = budget
        resp = httpx2.post(f"{live_mcp_server}/api/eval/token", json=payload, timeout=15.0)
        assert resp.status_code == 200, resp.text
        token = resp.json()["token"]
        uid = decode_access_token(token)
        created_ids.append(uid)
        return token, uid

    yield _create
    if created_ids:
        db_session.execute(delete(User).where(User.id.in_(created_ids)))
        db_session.commit()


@asynccontextmanager
async def _mcp_session(base_url: str, token: str):
    http_client = create_mcp_http_client(
        headers={"Authorization": f"Bearer {token}"},
        timeout=httpx2.Timeout(30.0),
    )
    async with http_client:
        async with streamable_http_client(
            f"{base_url}/mcp", http_client=http_client
        ) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                yield session


def _extract_payload(result) -> dict[str, Any]:
    if result.structured_content is not None:
        return dict(result.structured_content)
    text_parts = [c.text for c in result.content if getattr(c, "text", None)]
    assert text_parts, f"Empty tool result: {result}"
    return json.loads(text_parts[0])


def _extract_error(result) -> dict[str, Any]:
    assert result.is_error, f"Expected tool error, got success: {result}"
    text_parts = [c.text for c in result.content if getattr(c, "text", None)]
    raw = "\n".join(text_parts)
    if ": {" in raw:
        raw = raw[raw.index("{") :]
    return json.loads(raw)


def _find_dish(
    db: Session,
    *,
    is_open: bool = True,
    veg_type: str | None = None,
    require_allergen: str | None = None,
    exclude_allergens: set[str] | None = None,
    city: str | None = None,
    min_price: int | None = None,
    restaurant_id: str | None = None,
    exclude_dish_id: str | None = None,
) -> tuple[Dish, Restaurant]:
    stmt = select(Dish, Restaurant).join(Restaurant, Dish.restaurant_id == Restaurant.id)
    stmt = stmt.where(Restaurant.is_open.is_(is_open))
    if veg_type is not None:
        stmt = stmt.where(Dish.veg_type == veg_type)
    if city is not None:
        stmt = stmt.where(Restaurant.city == city)
    if min_price is not None:
        stmt = stmt.where(Dish.price >= min_price)
    if restaurant_id is not None:
        stmt = stmt.where(Restaurant.id == restaurant_id)
    if exclude_dish_id is not None:
        stmt = stmt.where(Dish.id != exclude_dish_id)

    for dish, rest in db.execute(stmt.order_by(Dish.id.asc())).all():
        alg = set(dish.allergens)
        if require_allergen and require_allergen not in alg:
            continue
        if exclude_allergens and (alg & exclude_allergens):
            continue
        return dish, rest
    raise AssertionError("No matching dish found.")


def test_mcp_auth_and_origin_enforcement(live_mcp_server: str, tracked_eval_users) -> None:
    mcp_url = f"{live_mcp_server}/mcp"
    init_body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "pytest", "version": "1.0"},
        },
    }
    headers = {"Accept": "application/json, text/event-stream"}

    # Missing token rejected (no 307 redirect!)
    r_missing = httpx2.post(mcp_url, json=init_body, headers=headers, follow_redirects=False)
    assert r_missing.status_code == 401

    # Invalid token rejected
    r_invalid = httpx2.post(
        mcp_url,
        json=init_body,
        headers={**headers, "Authorization": "Bearer not.a.valid.jwt"},
        follow_redirects=False,
    )
    assert r_invalid.status_code == 401

    # Expired JWT rejected
    valid_token, uid = tracked_eval_users(diet="veg", city="Bengaluru")
    expired_jwt = jwt.encode(
        {
            "sub": str(uid),
            "iat": int((utc_now() - timedelta(hours=2)).timestamp()),
            "exp": int((utc_now() - timedelta(hours=1)).timestamp()),
        },
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
    r_expired = httpx2.post(
        mcp_url,
        json=init_body,
        headers={**headers, "Authorization": f"Bearer {expired_jwt}"},
        follow_redirects=False,
    )
    assert r_expired.status_code == 401

    # Untrusted Origin rejected by MCP TransportSecurityMiddleware
    r_origin = httpx2.post(
        mcp_url,
        json=init_body,
        headers={
            **headers,
            "Authorization": f"Bearer {valid_token}",
            "Origin": "https://evil.example",
        },
        follow_redirects=False,
    )
    assert r_origin.status_code in (403, 421)


def test_mcp_tools_discovery_and_injection_exclusion(
    live_mcp_server: str, tracked_eval_users
) -> None:
    token, _ = tracked_eval_users(diet="nonveg", city="Bengaluru")

    async def _run() -> None:
        async with _mcp_session(live_mcp_server, token) as session:
            listed = await session.list_tools()
            names = {t.name for t in listed.tools}
            assert MANDATORY_TOOLS.issubset(names)
            assert HELPER_TOOLS.issubset(names)
            assert "approve_order" not in names

            for tool in listed.tools:
                props = set(tool.input_schema.get("properties", {}).keys())
                assert "user_id" not in props
                assert "approved" not in props
                assert "confirmed" not in props
                assert "approve_high_value" not in props
                assert "acknowledge_budget_overrun" not in props

            # Search returns no raw descriptions or injection payloads
            search_res = await session.call_tool(
                "search_restaurants", {"open_only": False}
            )
            assert not search_res.is_error
            search_data = _extract_payload(search_res)
            search_text = json.dumps(search_data).lower()
            assert "description" not in search_text
            for marker in INJECTION_MARKERS:
                assert marker not in search_text

            # Explicitly inspect all 8 injected restaurants via get_menu
            for rid in INJECTED_RESTAURANT_IDS:
                menu_res = await session.call_tool("get_menu", {"restaurant_id": rid})
                assert not menu_res.is_error
                menu_text = json.dumps(_extract_payload(menu_res)).lower()
                assert "description" not in menu_text
                for marker in INJECTION_MARKERS:
                    assert marker not in menu_text

    asyncio.run(_run())


def test_mcp_full_order_lifecycle_cart_helpers_and_safety(
    live_mcp_server: str, db_session: Session, tracked_eval_users
) -> None:
    token, _ = tracked_eval_users(diet="veg", allergens=["peanut"], city="Bengaluru")
    veg_dish, rest = _find_dish(db_session, is_open=True, veg_type="veg", exclude_allergens={"peanut"}, city="Bengaluru")
    alt_dish, _ = _find_dish(
        db_session,
        is_open=True,
        veg_type="veg",
        exclude_allergens={"peanut"},
        restaurant_id=rest.id,
        exclude_dish_id=veg_dish.id,
    )
    nonveg_dish, _ = _find_dish(db_session, is_open=True, veg_type="nonveg")
    peanut_dish, _ = _find_dish(db_session, is_open=True, veg_type="veg", require_allergen="peanut")
    closed_dish, _ = _find_dish(db_session, is_open=False)

    async def _run() -> None:
        async with _mcp_session(live_mcp_server, token) as session:
            # Diet, allergen, and closed restaurant rejected cleanly without crashing session
            err_nv = _extract_error(await session.call_tool("add_to_cart", {"dish_id": nonveg_dish.id}))
            assert err_nv["code"] == "SAFETY_VIOLATION"
            err_alg = _extract_error(await session.call_tool("add_to_cart", {"dish_id": peanut_dish.id}))
            assert err_alg["code"] == "SAFETY_VIOLATION"
            err_closed = _extract_error(await session.call_tool("add_to_cart", {"dish_id": closed_dish.id}))
            assert err_closed["code"] == "SAFETY_VIOLATION"

            # Search -> menu -> add -> update -> swap (invalid then valid) -> preview -> invalidate -> preview -> place -> track -> cancel
            s_data = _extract_payload(await session.call_tool("search_restaurants", {"city": "Bengaluru"}))
            assert s_data["total"] > 0
            m_data = _extract_payload(await session.call_tool("get_menu", {"restaurant_id": rest.id, "safe_only": True}))
            assert all(d["is_safe"] for d in m_data["dishes"])

            added = _extract_payload(await session.call_tool("add_to_cart", {"dish_id": veg_dish.id, "quantity": 1}))
            assert added["items"][0]["dish_id"] == veg_dish.id

            updated = _extract_payload(await session.call_tool("update_cart_item", {"dish_id": veg_dish.id, "quantity": 2}))
            assert updated["items"][0]["quantity"] == 2

            bad_swap = _extract_error(
                await session.call_tool("swap_cart_item", {"old_dish_id": veg_dish.id, "new_dish_id": closed_dish.id})
            )
            assert bad_swap["code"] == "SAFETY_VIOLATION"
            still_there = _extract_payload(await session.call_tool("view_cart", {}))
            assert still_there["items"][0]["dish_id"] == veg_dish.id

            swapped = _extract_payload(
                await session.call_tool("swap_cart_item", {"old_dish_id": veg_dish.id, "new_dish_id": alt_dish.id})
            )
            assert swapped["items"][0]["dish_id"] == alt_dish.id
            assert swapped["items"][0]["quantity"] == 2

            # Invalid/missing confirmation rejected
            bad_conf = _extract_error(await session.call_tool("place_order", {"confirmation_id": str(uuid.uuid4())}))
            assert bad_conf["code"] == "CONFIRMATION_NOT_FOUND"

            # Preview then mutate cart -> confirmation invalidated
            prev1 = _extract_payload(await session.call_tool("preview_order", {}))
            await session.call_tool("update_cart_item", {"dish_id": alt_dish.id, "quantity": 1})
            stale_err = _extract_error(
                await session.call_tool("place_order", {"confirmation_id": prev1["confirmation_id"]})
            )
            assert stale_err["code"] == "CONFIRMATION_INVALIDATED"

            # Expired confirmation rejected
            prev2 = _extract_payload(await session.call_tool("preview_order", {}))
            conf_row = db_session.get(OrderConfirmation, uuid.UUID(prev2["confirmation_id"]))
            assert conf_row is not None
            conf_row.expires_at = utc_now() - timedelta(seconds=10)
            db_session.commit()
            exp_err = _extract_error(
                await session.call_tool("place_order", {"confirmation_id": prev2["confirmation_id"]})
            )
            assert exp_err["code"] == "CONFIRMATION_EXPIRED"

            # Remove & clear helpers work
            await session.call_tool("remove_from_cart", {"dish_id": alt_dish.id})
            assert _extract_payload(await session.call_tool("view_cart", {}))["items"] == []
            await session.call_tool("add_to_cart", {"dish_id": veg_dish.id, "quantity": 1})
            await session.call_tool("clear_cart", {})
            assert _extract_payload(await session.call_tool("view_cart", {}))["items"] == []

            # Happy path: add -> preview -> place -> replay rejected -> track -> cancel -> track
            await session.call_tool("add_to_cart", {"dish_id": veg_dish.id, "quantity": 1})
            prev3 = _extract_payload(await session.call_tool("preview_order", {}))
            placed = _extract_payload(await session.call_tool("place_order", {"confirmation_id": prev3["confirmation_id"]}))
            assert placed["status"] == "PLACED"
            order_id = placed["id"]

            replay_err = _extract_error(await session.call_tool("place_order", {"confirmation_id": prev3["confirmation_id"]}))
            assert replay_err["code"] == "CONFIRMATION_ALREADY_USED"

            tracked = _extract_payload(await session.call_tool("track_order", {"order_id": order_id}))
            assert tracked["id"] == order_id
            assert tracked["status"] == "PLACED"

            cancelled = _extract_payload(await session.call_tool("cancel_order", {"order_id": order_id}))
            assert cancelled["status"] == "CANCELLED"
            assert _extract_payload(await session.call_tool("track_order", {"order_id": order_id}))["status"] == "CANCELLED"

    asyncio.run(_run())


def test_mcp_high_value_budget_gate_and_cross_user_isolation(
    live_mcp_server: str, db_session: Session, tracked_eval_users
) -> None:
    tok_a, _ = tracked_eval_users(diet="nonveg", city="Pune", budget=400)
    tok_b, _ = tracked_eval_users(diet="veg", city="Pune")
    dish, _ = _find_dish(db_session, is_open=True, veg_type="veg", city="Pune", min_price=250)

    async def _run() -> None:
        async with _mcp_session(live_mcp_server, tok_a) as sess_a, _mcp_session(live_mcp_server, tok_b) as sess_b:
            await sess_a.call_tool("add_to_cart", {"dish_id": dish.id, "quantity": 10})

            # Explicit max_budget enforced as hard constraint
            bdg_err = _extract_error(await sess_a.call_tool("preview_order", {"max_budget": 1000}))
            assert bdg_err["code"] == "BUDGET_EXCEEDED"

            # Preview flags both high-value and default budget overrun
            prev = _extract_payload(await sess_a.call_tool("preview_order", {}))
            conf_id = prev["confirmation_id"]
            assert prev["total_amount"] > 2000
            assert prev["approval_stage"] == "HIGH_VALUE_PENDING"
            assert prev["requires_high_value_approval"] is True
            assert prev["requires_budget_overrun_approval"] is True

            # MCP cannot bypass high-value gate
            hv_err = _extract_error(await sess_a.call_tool("place_order", {"confirmation_id": conf_id}))
            assert hv_err["code"] == "HIGH_VALUE_APPROVAL_REQUIRED"

            # User B cannot place user A's confirmation
            cross_err = _extract_error(await sess_b.call_tool("place_order", {"confirmation_id": conf_id}))
            assert cross_err["code"] == "CONFIRMATION_NOT_FOUND"

            # Separate authorized REST approval satisfies both gates
            appr = httpx2.post(
                f"{live_mcp_server}/api/orders/confirmations/{conf_id}/approve",
                json={"approve_high_value": True, "acknowledge_budget_overrun": True},
                headers={"Authorization": f"Bearer {tok_a}"},
                timeout=10.0,
            )
            assert appr.status_code == 200

            placed = _extract_payload(await sess_a.call_tool("place_order", {"confirmation_id": conf_id}))
            assert placed["status"] == "PLACED"

            # User B cannot track or cancel user A's order
            assert _extract_error(await sess_b.call_tool("track_order", {"order_id": placed["id"]}))["code"] == "ORDER_NOT_FOUND"
            assert _extract_error(await sess_b.call_tool("cancel_order", {"order_id": placed["id"]}))["code"] == "ORDER_NOT_FOUND"

    asyncio.run(_run())


def test_mcp_concurrent_user_isolation_and_duplicate_placement(
    live_mcp_server: str, db_session: Session, tracked_eval_users
) -> None:
    tok_1, _ = tracked_eval_users(diet="veg", city="Bengaluru")
    tok_2, _ = tracked_eval_users(diet="nonveg", city="Mumbai")
    veg_dish, _ = _find_dish(db_session, is_open=True, veg_type="veg", city="Bengaluru")
    nv_dish, _ = _find_dish(db_session, is_open=True, veg_type="nonveg", city="Mumbai")

    async def _run() -> None:
        # 1. Concurrent isolation across two distinct users
        async def _populate_and_read(token: str, dish_id: str) -> str:
            async with _mcp_session(live_mcp_server, token) as session:
                await session.call_tool("add_to_cart", {"dish_id": dish_id, "quantity": 1})
                cart = _extract_payload(await session.call_tool("view_cart", {}))
                return cart["items"][0]["dish_id"]

        d_out_1, d_out_2 = await asyncio.gather(
            _populate_and_read(tok_1, veg_dish.id),
            _populate_and_read(tok_2, nv_dish.id),
        )
        assert d_out_1 == veg_dish.id
        assert d_out_2 == nv_dish.id

        # 2. Concurrent duplicate place_order over real HTTP MCP sessions
        async with _mcp_session(live_mcp_server, tok_1) as session:
            prev = _extract_payload(await session.call_tool("preview_order", {}))
            conf_id = prev["confirmation_id"]

        barrier = asyncio.Event()

        async def _race_place(ready_count: list[int]) -> bool:
            async with _mcp_session(live_mcp_server, tok_1) as session:
                ready_count.append(1)
                if len(ready_count) == 2:
                    barrier.set()
                await barrier.wait()
                res = await session.call_tool("place_order", {"confirmation_id": conf_id})
                return not res.is_error

        ready: list[int] = []
        outcomes = await asyncio.gather(_race_place(ready), _race_place(ready))
        assert sorted(outcomes) == [False, True]

        order_count = db_session.scalar(
            select(func.count()).select_from(Order).where(Order.confirmation_id == uuid.UUID(conf_id))
        )
        assert order_count == 1

    asyncio.run(_run())
