from __future__ import annotations

import asyncio
import json
import math
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from backend.app.core.security import decode_access_token
from backend.app.models.entities import Dish, Restaurant, User
from backend.app.safety.constraints import (
    ConstraintSet,
    ExplicitConstraints,
    SafetyConstraints,
    SoftPreferences,
)
from backend.app.safety.engine import (
    CandidateDish,
    build_dish_safety_passport,
    effective_weights,
    matches_candidate,
    rank_candidates,
    resolve_trade_offs,
)
from tests.test_phase3_mcp import (
    INJECTION_MARKERS,
    _extract_payload,
    _mcp_session,
    live_mcp_server,  # noqa: F401
    tracked_eval_users,  # noqa: F401
)


def _cand(
    dish_id: str,
    *,
    restaurant_id: str = "R001",
    restaurant_name: str = "Test Kitchen",
    city: str = "Bengaluru",
    cuisine: str = "South Indian",
    dish_name: str = "Test Dish",
    veg_type: str = "veg",
    jain_friendly: bool = False,
    spice_level: int = 2,
    allergens: tuple[str, ...] = (),
    unit_price: int = 200,
    prep_minutes: int = 15,
    travel_minutes: int = 10,
    dish_rating: float = 4.2,
    restaurant_rating: float = 4.3,
    is_open: bool = True,
) -> CandidateDish:
    return CandidateDish(
        restaurant_id=restaurant_id,
        restaurant_name=restaurant_name,
        city=city,
        cuisine=cuisine,
        restaurant_rating=restaurant_rating,
        restaurant_is_open=is_open,
        dish_id=dish_id,
        dish_name=dish_name,
        veg_type=veg_type,
        jain_friendly=jain_friendly,
        spice_level=spice_level,
        allergens=allergens,
        unit_price=unit_price,
        prep_minutes=prep_minutes,
        dish_rating=dish_rating,
        travel_minutes=travel_minutes,
    )


def _constraints(
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str | None = "Bengaluru",
    cart_rest_id: str | None = None,
    cart_subtotal: int = 0,
    respect_cart: bool = False,
    max_total_budget: int | None = None,
    max_eta: int | None = None,
    cuisine: str | None = None,
    query: str | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    min_rating: float | None = None,
    quantity: int = 1,
    default_budget: int | None = None,
    preferred_cuisine: str | None = None,
    preferred_spice: int | None = None,
    preferred_rating: float | None = None,
    priority: str = "balanced",
    top_k: int = 5,
) -> ConstraintSet:
    return ConstraintSet(
        safety=SafetyConstraints(
            profile_diet=diet,
            effective_diet=diet,
            profile_allergens=allergens or [],
            blocked_allergens=allergens or [],
            open_only=True,
            city=city,
            existing_cart_restaurant_id=cart_rest_id,
        ),
        explicit=ExplicitConstraints(
            max_total_budget=max_total_budget,
            max_eta_minutes=max_eta,
            cuisine=cuisine,
            query=query,
            min_spice=min_spice,
            max_spice=max_spice,
            min_rating=min_rating,
            quantity=quantity,
        ),
        preferences=SoftPreferences(
            default_profile_budget=default_budget,
            preferred_cuisine=preferred_cuisine,
            preferred_spice=preferred_spice,
            preferred_rating=preferred_rating,
            priority=priority,  # type: ignore[arg-type]
        ),
        existing_cart_subtotal=cart_subtotal,
        respect_existing_cart=respect_cart,
        top_k=top_k,
    )


def test_weight_renormalization_and_empty_candidates() -> None:
    w_active = effective_weights("balanced", preference_active=True)
    assert math.isclose(w_active["preference"], 0.35)
    assert math.isclose(w_active["affordability"], 0.25)
    assert math.isclose(w_active["speed"], 0.25)
    assert math.isclose(w_active["rating"], 0.15)

    w_inactive = effective_weights("balanced", preference_active=False)
    assert "preference" not in w_inactive
    assert math.isclose(sum(w_inactive.values()), 1.0)
    assert math.isclose(w_inactive["affordability"], 0.25 / 0.65)
    assert math.isclose(w_inactive["speed"], 0.25 / 0.65)
    assert math.isclose(w_inactive["rating"], 0.15 / 0.65)

    assert rank_candidates([], _constraints()) == []


def test_deterministic_ranking_formulas_priorities_and_tie_breaking() -> None:
    cheap = _cand("D0001", unit_price=100, prep_minutes=20, travel_minutes=15, dish_rating=3.5)
    fast = _cand("D0002", unit_price=300, prep_minutes=10, travel_minutes=5, dish_rating=4.0)
    rated = _cand("D0003", unit_price=250, prep_minutes=15, travel_minutes=10, dish_rating=4.9)
    universe = [cheap, fast, rated]

    assert rank_candidates(universe, _constraints(priority="cheapest"))[0].dish_id == "D0001"
    assert rank_candidates(universe, _constraints(priority="fastest"))[0].dish_id == "D0002"
    assert rank_candidates(universe, _constraints(priority="highest_rated"))[0].dish_id == "D0003"

    # Zero-range / identical candidates -> all active components = 1.0 -> score = 100.0; tie-break by dish_id
    t1 = _cand("D0020", unit_price=200, prep_minutes=15, travel_minutes=10, dish_rating=4.0)
    t2 = _cand("D0010", unit_price=200, prep_minutes=15, travel_minutes=10, dish_rating=4.0)
    tied = rank_candidates([t1, t2], _constraints())
    assert [r.dish_id for r in tied] == ["D0010", "D0020"]
    assert tied[0].score == 100.0
    assert "not a probability" in tied[0].score_note.lower()

    # Verify exact preference=0 spice handling (NOT treated as absent!)
    mild = _cand("D0004", spice_level=0, unit_price=200, dish_rating=4.0)
    hot = _cand("D0005", spice_level=5, unit_price=200, dish_rating=4.0)
    ranked_spice0 = rank_candidates([hot, mild], _constraints(preferred_spice=0))
    assert ranked_spice0[0].dish_id == "D0004"
    assert any(c.name == "preference" for c in ranked_spice0[0].component_scores)


def test_unit_hard_filters_quantity_cart_and_spice_zero() -> None:
    d_veg = _cand("D0001", veg_type="veg", spice_level=0, unit_price=180, allergens=())
    d_jain = _cand("D0002", veg_type="veg", jain_friendly=True, spice_level=1, unit_price=180)
    d_egg = _cand("D0003", veg_type="egg", unit_price=180, allergens=("egg",))
    d_nv = _cand("D0004", veg_type="nonveg", unit_price=180)
    d_peanut = _cand("D0005", veg_type="veg", unit_price=180, allergens=("peanut",))
    d_closed = _cand("D0006", veg_type="veg", unit_price=180, is_open=False)

    assert matches_candidate(d_veg, _constraints(diet="veg", max_spice=0))
    assert not matches_candidate(d_jain, _constraints(diet="veg", max_spice=0))
    assert matches_candidate(d_jain, _constraints(diet="jain"))
    assert not matches_candidate(d_veg, _constraints(diet="jain"))
    assert matches_candidate(d_egg, _constraints(diet="eggetarian"))
    assert not matches_candidate(d_nv, _constraints(diet="eggetarian"))
    assert matches_candidate(d_nv, _constraints(diet="nonveg"))
    assert not matches_candidate(d_peanut, _constraints(diet="nonveg", allergens=["peanut"]))
    assert not matches_candidate(d_closed, _constraints(diet="nonveg"))

    # Quantity-aware budget check
    assert matches_candidate(d_veg, _constraints(quantity=2, max_total_budget=360))
    assert not matches_candidate(d_veg, _constraints(quantity=2, max_total_budget=359))

    # Existing-cart budget + single-restaurant restriction
    other_rest = _cand("D0007", restaurant_id="R009", unit_price=100)
    assert not matches_candidate(
        other_rest, _constraints(respect_cart=True, cart_rest_id="R001", cart_subtotal=200)
    )
    assert not matches_candidate(
        d_veg, _constraints(respect_cart=True, cart_rest_id="R001", cart_subtotal=250, max_total_budget=400)
    )
    assert matches_candidate(
        d_veg, _constraints(respect_cart=True, cart_rest_id="R001", cart_subtotal=200, max_total_budget=400)
    )


def test_unit_safety_passport_and_trade_off_resolution() -> None:
    cand_hv = _cand("D0001", unit_price=300, prep_minutes=15, travel_minutes=10, allergens=("dairy",))
    cs_hv = _constraints(
        diet="veg",
        allergens=["peanut"],
        quantity=8,
        max_total_budget=2500,
        max_eta=30,
        default_budget=500,
    )
    passport = build_dish_safety_passport(cand_hv, cs_hv)
    assert passport.total_price == 2400
    assert passport.remaining_budget == 100
    assert passport.eta_margin_minutes == 5
    assert passport.allergen_status == "satisfied"
    assert passport.budget_overrun is True
    assert "high_value_approval" in passport.required_approvals
    assert "budget_overrun_acknowledgement" in passport.required_approvals
    assert passport.overall_status == "approval_required"
    assert "cross-contamination" in passport.allergen_disclaimer.lower()

    # Trade-offs NEVER relax diet, allergens, closed restaurants, or city
    unsafe_nv = _cand("D0099", veg_type="nonveg", unit_price=100, prep_minutes=5, travel_minutes=5)
    unsafe_alg = _cand("D0098", veg_type="veg", allergens=("peanut",), unit_price=100, prep_minutes=5, travel_minutes=5)
    closed_ok = _cand("D0097", veg_type="veg", unit_price=100, prep_minutes=5, travel_minutes=5, is_open=False)
    other_city = _cand("D0096", veg_type="veg", city="Mumbai", unit_price=100, prep_minutes=5, travel_minutes=5)

    assert resolve_trade_offs(
        [unsafe_nv, unsafe_alg, closed_ok, other_city],
        _constraints(diet="veg", allergens=["peanut"], city="Bengaluru", max_total_budget=150, max_eta=15),
    ) == []

    # Valid single-constraint trade-offs quantified cleanly
    slow_ok = _cand("D0011", veg_type="veg", cuisine="Biryani", unit_price=200, prep_minutes=25, travel_minutes=10, spice_level=3)
    pricey_ok = _cand("D0012", veg_type="veg", cuisine="Biryani", unit_price=350, prep_minutes=10, travel_minutes=10, spice_level=3)
    other_cuis = _cand("D0013", veg_type="veg", cuisine="South Indian", unit_price=200, prep_minutes=10, travel_minutes=10, spice_level=3)
    milder_ok = _cand("D0014", veg_type="veg", cuisine="Biryani", unit_price=200, prep_minutes=10, travel_minutes=10, spice_level=2)

    proposals = resolve_trade_offs(
        [unsafe_nv, unsafe_alg, closed_ok, slow_ok, pricey_ok, other_cuis, milder_ok],
        _constraints(
            diet="veg",
            allergens=["peanut"],
            city="Bengaluru",
            cuisine="Biryani",
            max_total_budget=250,
            max_eta=25,
            min_spice=3,
        ),
    )
    by_field = {p.relaxed_constraint: p for p in proposals}
    assert set(by_field.keys()) == {"max_eta_minutes", "max_total_budget", "cuisine", "spice_range"}
    assert by_field["max_eta_minutes"].delta_summary == "+10 min delivery ETA"
    assert by_field["max_total_budget"].delta_summary == "+₹100 total budget"
    assert by_field["cuisine"].proposed_value == "South Indian"
    assert by_field["spice_range"].proposed_value == 2
    assert all(p.requires_explicit_acceptance and p.is_proposal_only for p in proposals)
    assert all(p.safety_passport.allergen_status == "satisfied" for p in proposals)
    assert all(p.safety_passport.evaluation_scope == "proposed_trade_off" for p in proposals)
    assert all(p.safety_passport.is_authorized_order is False for p in proposals)
    assert all(p.safety_passport.overall_status == "approval_required" for p in proposals)
    assert all("trade_off_acceptance" in p.safety_passport.required_approvals for p in proposals)
    assert by_field["max_eta_minutes"].safety_passport.relaxed_constraint == "max_eta_minutes"
    assert by_field["max_eta_minutes"].safety_passport.requested_eta_limit == 35
    assert by_field["max_total_budget"].safety_passport.relaxed_constraint == "max_total_budget"
    assert by_field["max_total_budget"].safety_passport.explicit_budget_limit == 350


def test_real_dataset_search_cart_tradeoff_and_preview_passport(
    client: TestClient, db_session: Session, cleanup_users: list[uuid.UUID]
) -> None:
    # Create eval user (veg, no peanut, Bengaluru, default budget 500)
    resp = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
    )
    assert resp.status_code == 200
    tok = resp.json()["token"]
    cleanup_users.append(decode_access_token(tok))
    hdr = {"Authorization": f"Bearer {tok}"}

    # 1. Exact-match ranked recommendations with quantity=2 & max_total_budget=600
    s_resp = client.get(
        "/api/restaurants?city=Bengaluru&min_spice=3&max_total_budget=600&quantity=2&preferred_spice=4&priority=balanced&top_k=3",
        headers=hdr,
    )
    assert s_resp.status_code == 200
    s_body = s_resp.json()
    assert len(s_body["top_recommendations"]) >= 1
    assert s_body["trade_off_proposals"] == []
    for rec in s_body["top_recommendations"]:
        assert rec["veg_type"] == "veg"
        assert "peanut" not in rec["allergens"]
        assert rec["spice_level"] >= 3
        assert rec["item_total_price"] == rec["unit_price"] * 2
        assert rec["item_total_price"] <= 600
        assert rec["safety_passport"]["overall_status"] in ("satisfied", "approval_required")

    # 2. Existing-cart budget check does NOT mutate cart
    chosen = s_body["top_recommendations"][0]
    add_r = client.post("/api/cart/items", json={"dish_id": chosen["dish_id"], "quantity": 1}, headers=hdr)
    assert add_r.status_code == 201
    cart_before = client.get("/api/cart", headers=hdr).json()

    s_cart = client.get(
        "/api/restaurants?city=Bengaluru&respect_existing_cart=true&max_total_budget=800&quantity=1",
        headers=hdr,
    ).json()
    for rec in s_cart["top_recommendations"]:
        assert rec["restaurant_id"] == chosen["restaurant_id"]
        assert rec["projected_total_price"] == rec["unit_price"] + cart_before["subtotal"]
        assert rec["projected_total_price"] <= 800

    # 2b. respect_existing_cart=False permits browsing other restaurants ONLY — cannot bypass cart restriction
    s_browse = client.get(
        "/api/restaurants?city=Bengaluru&respect_existing_cart=false&top_k=20",
        headers=hdr,
    ).json()
    other_rest_rec = next(
        rec for rec in s_browse["top_recommendations"] if rec["restaurant_id"] != chosen["restaurant_id"]
    )
    conflict_add = client.post(
        "/api/cart/items",
        json={"dish_id": other_rest_rec["dish_id"], "quantity": 1},
        headers=hdr,
    )
    assert conflict_add.status_code == 409
    assert conflict_add.json()["error"]["code"] == "DIFFERENT_RESTAURANT"

    # 3a. Negative test: simultaneously impossible budget (₹50) + ETA (10 min) -> 0 exact & 0 single-constraint trade-offs
    doubly_impossible = client.get(
        "/api/restaurants?city=Bengaluru&max_total_budget=50&max_eta=10",
        headers=hdr,
    ).json()
    assert doubly_impossible["results"] == []
    assert doubly_impossible["top_recommendations"] == []
    assert doubly_impossible["trade_off_proposals"] == []

    # 3b. Positive trade-off test: single-constraint relaxation yields safe proposals WITHOUT mutating cart or placing orders
    impossible = client.get(
        "/api/restaurants?city=Bengaluru&cuisine=South+Indian&max_total_budget=180&max_eta=20&min_spice=4",
        headers=hdr,
    ).json()
    assert impossible["results"] == []
    assert impossible["top_recommendations"] == []
    assert len(impossible["trade_off_proposals"]) >= 1
    for prop in impossible["trade_off_proposals"]:
        assert prop["requires_explicit_acceptance"] is True
        assert prop["is_proposal_only"] is True
        assert prop["recommendation"]["veg_type"] == "veg"
        assert "peanut" not in prop["recommendation"]["allergens"]
        assert prop["safety_passport"]["restaurant_open"] is True
        assert prop["safety_passport"]["evaluation_scope"] == "proposed_trade_off"
        assert prop["safety_passport"]["relaxed_constraint"] == prop["relaxed_constraint"]
        assert prop["safety_passport"]["is_authorized_order"] is False
        assert prop["safety_passport"]["overall_status"] == "approval_required"
        assert "trade_off_acceptance" in prop["safety_passport"]["required_approvals"]

    cart_after = client.get("/api/cart", headers=hdr).json()
    assert cart_after["version"] == cart_before["version"]
    assert client.get("/api/orders", headers=hdr).json()["orders"] == []

    # 4. Preview order returns live SafetyPassport built from actual cart (original restaurant only)
    prev = client.post("/api/orders/preview", json={}, headers=hdr)
    assert prev.status_code == 200
    pp = prev.json()["safety_passport"]
    assert pp is not None
    assert pp["evaluation_scope"] == "live_cart"
    assert pp["is_authorized_order"] is False
    assert pp["restaurant_id"] == chosen["restaurant_id"]
    assert pp["dish_ids"] == [chosen["dish_id"]]
    assert pp["total_price"] == cart_before["subtotal"]
    assert pp["allergen_status"] == "satisfied"


def test_mcp_returns_ranked_intelligence_passports_and_tradeoffs(
    live_mcp_server: str, tracked_eval_users
) -> None:
    token, _ = tracked_eval_users(diet="jain", allergens=["gluten"], city="Delhi", budget=450)

    async def _run() -> None:
        async with _mcp_session(live_mcp_server, token) as session:
            # Ranked exact matches
            res = await session.call_tool(
                "search_restaurants",
                {
                    "city": "Delhi",
                    "max_total_budget": 400,
                    "priority": "cheapest",
                    "top_k": 3,
                },
            )
            assert not res.is_error
            data = _extract_payload(res)
            raw_text = json.dumps(data).lower()
            for marker in INJECTION_MARKERS:
                assert marker not in raw_text
            assert len(data["top_recommendations"]) >= 1
            for rec in data["top_recommendations"]:
                assert rec["veg_type"] == "veg" and rec["jain_friendly"] is True
                assert "gluten" not in rec["allergens"]
                assert rec["safety_passport"]["user_diet"] == "jain"

            # Menu returns Safety Passports and recommended_dishes
            rid = data["top_recommendations"][0]["restaurant_id"]
            menu = _extract_payload(
                await session.call_tool("get_menu", {"restaurant_id": rid, "safe_only": True, "top_k": 3})
            )
            assert len(menu["recommended_dishes"]) >= 1
            assert menu["dishes"][0]["safety_passport"] is not None

            # Trade-off proposal via MCP for impossible tight budget
            miss = _extract_payload(
                await session.call_tool(
                    "search_restaurants",
                    {"city": "Delhi", "max_total_budget": 40},
                )
            )
            assert miss["results"] == []
            assert miss["top_recommendations"] == []
            assert len(miss["trade_off_proposals"]) >= 1
            for prop in miss["trade_off_proposals"]:
                assert prop["requires_explicit_acceptance"] is True
                assert prop["recommendation"]["jain_friendly"] is True
                assert "gluten" not in prop["recommendation"]["allergens"]
                assert prop["safety_passport"]["evaluation_scope"] == "proposed_trade_off"
                assert prop["safety_passport"]["is_authorized_order"] is False
                assert prop["safety_passport"]["overall_status"] == "approval_required"

            # Add + preview returns live SafetyPassport
            dish_id = data["top_recommendations"][0]["dish_id"]
            await session.call_tool("add_to_cart", {"dish_id": dish_id, "quantity": 1})
            preview = _extract_payload(await session.call_tool("preview_order", {}))
            assert preview["safety_passport"] is not None
            assert preview["safety_passport"]["dish_ids"] == [dish_id]

    asyncio.run(_run())
