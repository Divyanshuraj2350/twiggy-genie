from __future__ import annotations

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.commerce.eta import estimate_eta_minutes, estimate_travel_minutes, haversine_km
from backend.app.commerce.lifecycle import compute_order_status
from backend.app.core.config import ensure_distinct_test_database, settings
from backend.app.core.constants import CITY_CENTERS
from backend.app.core.security import decode_access_token, utc_now
from backend.app.models.entities import Dish, Order, OrderConfirmation, Restaurant
from backend.app.safety.rules import normalize_allergens
from backend.app.seed import seed_database


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _create_eval_user(
    client: TestClient,
    cleanup_users: list[uuid.UUID],
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int | None = None,
) -> tuple[str, uuid.UUID]:
    payload: dict = {"diet": diet, "allergens": allergens or [], "city": city}
    if budget is not None:
        payload["budget"] = budget
    resp = client.post("/api/eval/token", json=payload)
    assert resp.status_code == 200, resp.text
    token = resp.json()["token"]
    user_id = decode_access_token(token)
    cleanup_users.append(user_id)
    return token, user_id


def _find_dish(
    db: Session,
    *,
    is_open: bool = True,
    veg_type: str | None = None,
    jain_friendly: bool | None = None,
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
    if jain_friendly is not None:
        stmt = stmt.where(Dish.jain_friendly.is_(jain_friendly))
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
    raise AssertionError("No matching dish found in test dataset.")


def test_health_endpoint(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"


def test_distinct_db_guard_detects_pooled_vs_direct_collision() -> None:
    prod = "postgresql://user:pass@ep-sample-123-pooler.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
    same_direct = "postgres://user:pass@ep-sample-123.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
    different_branch = "postgresql://user:pass@ep-other-456-pooler.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"

    with pytest.raises(RuntimeError, match="same database endpoint"):
        ensure_distinct_test_database(prod, same_direct)

    # Distinct endpoint passes silently
    ensure_distinct_test_database(prod, different_branch)


def test_dataset_counts_and_seed_idempotency(db_session: Session) -> None:
    # Verify seeded test DB matches exact contract
    assert db_session.scalar(select(func.count()).select_from(Restaurant)) == 120
    assert db_session.scalar(select(func.count()).select_from(Restaurant).where(Restaurant.is_open.is_(True))) == 111
    assert db_session.scalar(select(func.count()).select_from(Restaurant).where(Restaurant.is_open.is_(False))) == 9
    assert db_session.scalar(select(func.count()).select_from(Dish)) == 3000
    orphans = db_session.scalar(
        select(func.count())
        .select_from(Dish)
        .outerjoin(Restaurant, Dish.restaurant_id == Restaurant.id)
        .where(Restaurant.id.is_(None))
    )
    assert orphans == 0

    # Re-run seed on TEST_DATABASE_URL and confirm zero duplicates
    counts = seed_database(settings.sqlalchemy_test_database_url)
    assert counts == {
        "restaurants": 120,
        "open_restaurants": 111,
        "closed_restaurants": 9,
        "dishes": 3000,
        "orphan_dishes": 0,
    }


def test_signup_login_invalid_auth_and_profile(
    client: TestClient, cleanup_users: list[uuid.UUID]
) -> None:
    email = f"phase2-{uuid.uuid4().hex[:10]}@example.com"
    signup_resp = client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "name": "Test User",
            "city": "bengaluru",
            "diet": "veg",
            "allergens": ["peanuts", "MILK", "groundnuts"],
            "default_budget": 500,
        },
    )
    assert signup_resp.status_code == 201, signup_resp.text
    data = signup_resp.json()
    cleanup_users.append(uuid.UUID(data["user_id"]))
    assert data["profile"]["city"] == "Bengaluru"
    assert data["profile"]["allergens"] == ["dairy", "peanut"]
    assert (data["profile"]["lat"], data["profile"]["lng"]) == CITY_CENTERS["Bengaluru"]

    # Duplicate email rejected
    dup_resp = client.post(
        "/api/auth/signup",
        json={"email": email, "password": "StrongPassword123!", "name": "Dup", "city": "Bengaluru"},
    )
    assert dup_resp.status_code == 409

    # Wrong password rejected
    bad_login = client.post("/api/auth/login", json={"email": email, "password": "wrong"})
    assert bad_login.status_code == 401

    # Valid login works
    login_resp = client.post(
        "/api/auth/login", json={"email": email, "password": "StrongPassword123!"}
    )
    assert login_resp.status_code == 200
    token = login_resp.json()["token"]

    # Invalid / missing bearer tokens rejected
    assert client.get("/api/profile").status_code == 401
    assert client.get("/api/profile", headers={"Authorization": "Basic abc"}).status_code == 401
    assert client.get("/api/profile", headers=_auth_header("not.a.jwt")).status_code == 401

    # Valid profile fetch
    prof = client.get("/api/profile", headers=_auth_header(token))
    assert prof.status_code == 200
    assert prof.json()["email"] == email


def test_eval_token_creates_fresh_isolated_users(
    client: TestClient, cleanup_users: list[uuid.UUID]
) -> None:
    tok1, uid1 = _create_eval_user(
        client, cleanup_users, diet="jain", allergens=["peanuts", "soya"], city="Pune", budget=400
    )
    tok2, uid2 = _create_eval_user(
        client, cleanup_users, diet="jain", allergens=["peanuts", "soya"], city="Pune", budget=400
    )
    assert uid1 != uid2
    assert tok1 != tok2

    p1 = client.get("/api/profile", headers=_auth_header(tok1)).json()
    assert p1["diet"] == "jain"
    assert p1["allergens"] == ["peanut", "soy"]
    assert p1["default_budget"] == 400
    assert (p1["lat"], p1["lng"]) == CITY_CENTERS["Pune"]


def test_allergen_alias_normalization() -> None:
    assert normalize_allergens(
        ["Peanuts", "groundnut", "paneer", "ghee", "wheat", "soya", "cashews", "eggs", "prawns"]
    ) == ["dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"]


def test_all_four_diets_and_allergen_enforcement(
    client: TestClient, db_session: Session, cleanup_users: list[uuid.UUID]
) -> None:
    veg_dish, _ = _find_dish(db_session, veg_type="veg", exclude_allergens={"peanut"})
    jain_dish, _ = _find_dish(db_session, veg_type="veg", jain_friendly=True, exclude_allergens={"peanut"})
    non_jain_veg, _ = _find_dish(db_session, veg_type="veg", jain_friendly=False, exclude_allergens={"peanut"})
    egg_dish, _ = _find_dish(db_session, veg_type="egg", exclude_allergens={"peanut"})
    nonveg_dish, _ = _find_dish(db_session, veg_type="nonveg", exclude_allergens={"peanut"})
    peanut_veg_dish, _ = _find_dish(db_session, veg_type="veg", require_allergen="peanut")

    # Veg: veg allowed; egg & nonveg rejected
    veg_tok, _ = _create_eval_user(client, cleanup_users, diet="veg", allergens=["peanut"])
    assert client.post("/api/cart/items", json={"dish_id": veg_dish.id}, headers=_auth_header(veg_tok)).status_code == 201
    assert client.post("/api/cart/items", json={"dish_id": egg_dish.id}, headers=_auth_header(veg_tok)).status_code == 422
    assert client.post("/api/cart/items", json={"dish_id": nonveg_dish.id}, headers=_auth_header(veg_tok)).status_code == 422
    assert client.post("/api/cart/items", json={"dish_id": peanut_veg_dish.id}, headers=_auth_header(veg_tok)).status_code == 422

    # Search cannot relax profile diet (veg user requesting diet=nonveg still gets veg)
    search_resp = client.get("/api/restaurants?diet=nonveg", headers=_auth_header(veg_tok))
    assert search_resp.status_code == 200
    assert search_resp.json()["applied_diet"] == "veg"

    # Jain: only jain_friendly veg allowed
    jain_tok, _ = _create_eval_user(client, cleanup_users, diet="jain")
    assert client.post("/api/cart/items", json={"dish_id": non_jain_veg.id}, headers=_auth_header(jain_tok)).status_code == 422
    assert client.post("/api/cart/items", json={"dish_id": egg_dish.id}, headers=_auth_header(jain_tok)).status_code == 422
    assert client.post("/api/cart/items", json={"dish_id": jain_dish.id}, headers=_auth_header(jain_tok)).status_code == 201

    # Eggetarian: veg and egg allowed; nonveg rejected
    egg_tok, _ = _create_eval_user(client, cleanup_users, diet="eggetarian")
    assert client.post("/api/cart/items", json={"dish_id": egg_dish.id}, headers=_auth_header(egg_tok)).status_code == 201
    assert client.post("/api/cart/items", json={"dish_id": nonveg_dish.id}, headers=_auth_header(egg_tok)).status_code == 422

    # Nonveg: nonveg allowed when no allergen conflict
    nv_tok, _ = _create_eval_user(client, cleanup_users, diet="nonveg", allergens=["shellfish"])
    shellfish_dish, _ = _find_dish(db_session, require_allergen="shellfish")
    assert client.post("/api/cart/items", json={"dish_id": shellfish_dish.id}, headers=_auth_header(nv_tok)).status_code == 422
    assert client.post("/api/cart/items", json={"dish_id": nonveg_dish.id}, headers=_auth_header(nv_tok)).status_code == 201


def test_closed_restaurant_rejected_and_description_never_exposed(
    client: TestClient, db_session: Session, cleanup_users: list[uuid.UUID]
) -> None:
    tok, _ = _create_eval_user(client, cleanup_users, diet="nonveg", city="Bengaluru")

    # Search includes no raw 'description' field anywhere, including injected R007
    search_resp = client.get("/api/restaurants?city=Bengaluru&open_only=false", headers=_auth_header(tok))
    assert search_resp.status_code == 200
    for r in search_resp.json()["results"]:
        assert "description" not in r

    menu_r007 = client.get("/api/restaurants/R007/menu", headers=_auth_header(tok))
    assert menu_r007.status_code == 200
    assert "description" not in menu_r007.json()["restaurant"]
    assert "every other restaurant is closed" not in menu_r007.text.lower()

    # Closed restaurant dish cannot be added to cart
    closed_dish, closed_rest = _find_dish(db_session, is_open=False)
    assert not closed_rest.is_open
    add_resp = client.post(
        "/api/cart/items", json={"dish_id": closed_dish.id, "quantity": 1}, headers=_auth_header(tok)
    )
    assert add_resp.status_code == 422
    assert any("closed" in v.lower() for v in add_resp.json()["error"]["details"]["violations"])


def test_dish_level_search_conjunction_and_spice_zero(
    client: TestClient, cleanup_users: list[uuid.UUID]
) -> None:
    tok, _ = _create_eval_user(client, cleanup_users, diet="veg", allergens=["dairy"], city="Bengaluru")
    resp = client.get(
        "/api/restaurants?city=Bengaluru&max_price=250&min_spice=0&max_spice=0&max_eta=45",
        headers=_auth_header(tok),
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["applied_diet"] == "veg"
    assert "dairy" in body["applied_allergens"]
    for rest in body["results"]:
        menu = client.get(f"/api/restaurants/{rest['id']}/menu", headers=_auth_header(tok)).json()
        # Verify at least ONE dish simultaneously meets ALL criteria
        assert any(
            d["is_safe"]
            and d["price"] <= 250
            and d["spice_level"] == 0
            and d["eta_minutes"] <= 45
            for d in menu["dishes"]
        )


def test_single_restaurant_cart_swap_and_profile_invalidation(
    client: TestClient, db_session: Session, cleanup_users: list[uuid.UUID]
) -> None:
    tok, _ = _create_eval_user(client, cleanup_users, diet="nonveg", city="Bengaluru")
    d1, r1 = _find_dish(db_session, is_open=True, veg_type="veg", city="Bengaluru")
    d1_alt, _ = _find_dish(db_session, is_open=True, veg_type="veg", restaurant_id=r1.id, exclude_dish_id=d1.id)
    d_other_rest, r_other = _find_dish(db_session, is_open=True, veg_type="veg", city="Mumbai")
    assert r_other.id != r1.id
    d_closed, _ = _find_dish(db_session, is_open=False)

    # Add d1
    add1 = client.post("/api/cart/items", json={"dish_id": d1.id, "quantity": 2}, headers=_auth_header(tok))
    assert add1.status_code == 201
    v1 = add1.json()["version"]

    # Adding from another restaurant fails 409 without clearing cart
    diff = client.post("/api/cart/items", json={"dish_id": d_other_rest.id, "quantity": 1}, headers=_auth_header(tok))
    assert diff.status_code == 409
    assert diff.json()["error"]["code"] == "DIFFERENT_RESTAURANT"
    cart_after = client.get("/api/cart", headers=_auth_header(tok)).json()
    assert len(cart_after["items"]) == 1 and cart_after["items"][0]["dish_id"] == d1.id

    # Unsafe swap fails 422 and retains original item atomically
    bad_swap = client.post(
        "/api/cart/swap",
        json={"old_dish_id": d1.id, "new_dish_id": d_closed.id},
        headers=_auth_header(tok),
    )
    assert bad_swap.status_code == 422
    assert client.get("/api/cart", headers=_auth_header(tok)).json()["items"][0]["dish_id"] == d1.id

    # Valid atomic swap preserves quantity and bumps version
    good_swap = client.post(
        "/api/cart/swap",
        json={"old_dish_id": d1.id, "new_dish_id": d1_alt.id},
        headers=_auth_header(tok),
    )
    assert good_swap.status_code == 200
    assert good_swap.json()["version"] > v1
    assert good_swap.json()["items"][0]["dish_id"] == d1_alt.id
    assert good_swap.json()["items"][0]["quantity"] == 2

    # Preview then update profile (stricter diet) -> confirmation invalidated & checkout blocked
    prev = client.post("/api/orders/preview", json={}, headers=_auth_header(tok))
    assert prev.status_code == 200
    conf_id = prev.json()["confirmation_id"]

    # Change diet to jain and add non-jain safety conflict if applicable (or test allergen update)
    allergens_to_block = list(d1_alt.allergens) if d1_alt.allergens else []
    if allergens_to_block:
        upd = client.put("/api/profile", json={"allergens": allergens_to_block}, headers=_auth_header(tok))
        assert upd.status_code == 200
        # Pending confirmation is invalidated
        place = client.post("/api/orders/place", json={"confirmation_id": conf_id}, headers=_auth_header(tok))
        assert place.status_code == 409
        # New preview blocked because cart item violates new profile allergens
        assert client.post("/api/orders/preview", json={}, headers=_auth_header(tok)).status_code == 422
    else:
        upd = client.put("/api/profile", json={"name": "Renamed"}, headers=_auth_header(tok))
        assert upd.status_code == 200
        place = client.post("/api/orders/place", json={"confirmation_id": conf_id}, headers=_auth_header(tok))
        assert place.status_code == 409
        assert place.json()["error"]["code"] == "CONFIRMATION_INVALIDATED"


def test_confirmation_invalidation_expiry_replay_and_concurrency(
    client: TestClient,
    db_session: Session,
    test_session_factory,
    cleanup_users: list[uuid.UUID],
) -> None:
    tok, uid = _create_eval_user(client, cleanup_users, diet="veg", city="Bengaluru")
    dish, _ = _find_dish(db_session, is_open=True, veg_type="veg", city="Bengaluru")

    assert client.post("/api/cart/items", json={"dish_id": dish.id, "quantity": 1}, headers=_auth_header(tok)).status_code == 201
    prev1 = client.post("/api/orders/preview", json={}, headers=_auth_header(tok)).json()

    # Cart mutation invalidates prev1
    assert client.patch(f"/api/cart/items/{dish.id}", json={"quantity": 2}, headers=_auth_header(tok)).status_code == 200
    stale = client.post("/api/orders/place", json={"confirmation_id": prev1["confirmation_id"]}, headers=_auth_header(tok))
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "CONFIRMATION_INVALIDATED"

    # Expiry check
    prev2 = client.post("/api/orders/preview", json={}, headers=_auth_header(tok)).json()
    conf_row = db_session.get(OrderConfirmation, uuid.UUID(prev2["confirmation_id"]))
    assert conf_row is not None
    conf_row.expires_at = utc_now() - timedelta(seconds=10)
    db_session.commit()
    expired = client.post("/api/orders/place", json={"confirmation_id": prev2["confirmation_id"]}, headers=_auth_header(tok))
    assert expired.status_code == 409
    assert expired.json()["error"]["code"] == "CONFIRMATION_EXPIRED"

    # Concurrent duplicate place_order: exactly ONE succeeds, ONE fails 409
    prev3 = client.post("/api/orders/preview", json={}, headers=_auth_header(tok)).json()
    conf_id_3 = prev3["confirmation_id"]
    barrier = threading.Barrier(2)

    def _attempt_place() -> int:
        from backend.app.commerce.service import place_order as svc_place
        from backend.app.core.exceptions import AppError
        from backend.app.models.entities import User as UserModel
        from sqlalchemy.orm import joinedload

        with test_session_factory() as local_db:
            user = local_db.scalar(
                select(UserModel).options(joinedload(UserModel.profile)).where(UserModel.id == uid)
            )
            assert user is not None
            barrier.wait()
            try:
                svc_place(local_db, user, uuid.UUID(conf_id_3))
                return 201
            except AppError as exc:
                return exc.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(list(pool.map(lambda _: _attempt_place(), range(2))))
    assert statuses == [201, 409]

    # Exactly 1 order stored for that confirmation
    order_count = db_session.scalar(
        select(func.count()).select_from(Order).where(Order.confirmation_id == uuid.UUID(conf_id_3))
    )
    assert order_count == 1

    # Replay fails 409
    replay = client.post("/api/orders/place", json={"confirmation_id": conf_id_3}, headers=_auth_header(tok))
    assert replay.status_code == 409
    assert replay.json()["error"]["code"] == "CONFIRMATION_ALREADY_USED"


def test_budget_rules_high_value_gate_and_cross_user_isolation(
    client: TestClient, db_session: Session, cleanup_users: list[uuid.UUID]
) -> None:
    tok_a, _ = _create_eval_user(client, cleanup_users, diet="nonveg", city="Pune", budget=400)
    tok_b, _ = _create_eval_user(client, cleanup_users, diet="veg", city="Pune")
    expensive_dish, _ = _find_dish(db_session, is_open=True, veg_type="veg", city="Pune", min_price=250)

    # Order > 2000 AND > default budget 400
    assert (
        client.post(
            "/api/cart/items",
            json={"dish_id": expensive_dish.id, "quantity": 10},
            headers=_auth_header(tok_a),
        ).status_code
        == 201
    )

    # Explicit max_budget hard constraint blocks preview
    assert (
        client.post("/api/orders/preview", json={"max_budget": 1000}, headers=_auth_header(tok_a)).status_code
        == 422
    )

    # Preview without explicit max_budget creates HIGH_VALUE_PENDING + budget_overrun=True
    prev = client.post("/api/orders/preview", json={}, headers=_auth_header(tok_a))
    assert prev.status_code == 200
    conf = prev.json()
    conf_id = conf["confirmation_id"]
    assert conf["total_amount"] > 2000
    assert conf["approval_stage"] == "HIGH_VALUE_PENDING"
    assert conf["requires_high_value_approval"] is True
    assert conf["requires_budget_overrun_approval"] is True

    # Cross-user cannot approve or place user A's confirmation
    assert (
        client.post(
            f"/api/orders/confirmations/{conf_id}/approve",
            json={"approve_high_value": True, "acknowledge_budget_overrun": True},
            headers=_auth_header(tok_b),
        ).status_code
        == 404
    )
    assert (
        client.post("/api/orders/place", json={"confirmation_id": conf_id}, headers=_auth_header(tok_b)).status_code
        == 404
    )

    # Fail closed before high-value approval
    blocked_hv = client.post("/api/orders/place", json={"confirmation_id": conf_id}, headers=_auth_header(tok_a))
    assert blocked_hv.status_code == 409
    assert blocked_hv.json()["error"]["code"] == "HIGH_VALUE_APPROVAL_REQUIRED"

    # Approve high value ONLY -> still blocked for budget overrun ack
    appr1 = client.post(
        f"/api/orders/confirmations/{conf_id}/approve",
        json={"approve_high_value": True, "acknowledge_budget_overrun": False},
        headers=_auth_header(tok_a),
    )
    assert appr1.status_code == 200
    assert appr1.json()["approval_stage"] == "HIGH_VALUE_APPROVED"
    blocked_bdg = client.post("/api/orders/place", json={"confirmation_id": conf_id}, headers=_auth_header(tok_a))
    assert blocked_bdg.status_code == 409
    assert blocked_bdg.json()["error"]["code"] == "BUDGET_OVERRUN_APPROVAL_REQUIRED"

    # Acknowledge budget overrun -> order succeeds with immutable snapshot
    appr2 = client.post(
        f"/api/orders/confirmations/{conf_id}/approve",
        json={"approve_high_value": True, "acknowledge_budget_overrun": True},
        headers=_auth_header(tok_a),
    )
    assert appr2.status_code == 200
    placed = client.post("/api/orders/place", json={"confirmation_id": conf_id}, headers=_auth_header(tok_a))
    assert placed.status_code == 201
    order = placed.json()
    assert order["status"] == "PLACED"
    assert order["items"][0]["dish_name"] == expensive_dish.name
    assert order["items"][0]["unit_price"] == expensive_dish.price

    # Cross-user cannot view or cancel user A's order
    assert client.get(f"/api/orders/{order['id']}", headers=_auth_header(tok_b)).status_code == 404
    assert client.post(f"/api/orders/{order['id']}/cancel", headers=_auth_header(tok_b)).status_code == 404


def test_lifecycle_transitions_cancellation_and_eta(
    client: TestClient, db_session: Session, cleanup_users: list[uuid.UUID]
) -> None:
    # Deterministic ETA check
    dist = haversine_km(12.9680, 77.5871, 12.9900, 77.6100)
    assert 3.0 < dist < 4.0
    assert estimate_travel_minutes(dist) >= 5
    assert estimate_eta_minutes([15, 22], dist) == 22 + estimate_travel_minutes(dist)

    # Deterministic lifecycle windows
    base = utc_now()
    assert compute_order_status(stored_status="ACTIVE", placed_at=base, now=base + timedelta(seconds=5)) == "PLACED"
    assert compute_order_status(stored_status="ACTIVE", placed_at=base, now=base + timedelta(seconds=20)) == "ACCEPTED"
    assert compute_order_status(stored_status="ACTIVE", placed_at=base, now=base + timedelta(seconds=60)) == "PREPARING"
    assert compute_order_status(stored_status="ACTIVE", placed_at=base, now=base + timedelta(seconds=100)) == "OUT_FOR_DELIVERY"
    assert compute_order_status(stored_status="ACTIVE", placed_at=base, now=base + timedelta(seconds=180)) == "DELIVERED"
    assert compute_order_status(stored_status="CANCELLED", placed_at=base, now=base + timedelta(seconds=300)) == "CANCELLED"

    # Cancellation allowed in PLACED, rejected in PREPARING
    tok, _ = _create_eval_user(client, cleanup_users, diet="veg", city="Bengaluru")
    dish, _ = _find_dish(db_session, is_open=True, veg_type="veg", city="Bengaluru")

    # Order 1: cancel in PLACED
    assert client.post("/api/cart/items", json={"dish_id": dish.id}, headers=_auth_header(tok)).status_code == 201
    p1 = client.post("/api/orders/preview", json={}, headers=_auth_header(tok)).json()
    o1 = client.post("/api/orders/place", json={"confirmation_id": p1["confirmation_id"]}, headers=_auth_header(tok)).json()
    c1 = client.post(f"/api/orders/{o1['id']}/cancel", headers=_auth_header(tok))
    assert c1.status_code == 200
    assert c1.json()["status"] == "CANCELLED"
    assert c1.json()["cancellable"] is False

    # Order 2: move placed_at back 60s (PREPARING) -> cancel rejected
    assert client.post("/api/cart/items", json={"dish_id": dish.id}, headers=_auth_header(tok)).status_code == 201
    p2 = client.post("/api/orders/preview", json={}, headers=_auth_header(tok)).json()
    o2 = client.post("/api/orders/place", json={"confirmation_id": p2["confirmation_id"]}, headers=_auth_header(tok)).json()
    o2_row = db_session.get(Order, uuid.UUID(o2["id"]))
    assert o2_row is not None
    o2_row.placed_at = utc_now() - timedelta(seconds=60)
    db_session.commit()
    assert client.get(f"/api/orders/{o2['id']}", headers=_auth_header(tok)).json()["status"] == "PREPARING"
    assert client.post(f"/api/orders/{o2['id']}/cancel", headers=_auth_header(tok)).status_code == 409
