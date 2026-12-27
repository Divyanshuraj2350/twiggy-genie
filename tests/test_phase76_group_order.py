from __future__ import annotations

import asyncio
import uuid

import pytest

from backend.app.core.constants import CANONICAL_ALLERGENS
from backend.app.core.exceptions import AppError
from backend.app.genie import agent as genie_agent
from backend.app.genie.policy import enforce_tool_call_policy
from backend.app.genie.schemas import ConversationConstraints, ConversationState, PendingConsent
from backend.app.models.entities import Dish, GenieConversation, Restaurant, User
from backend.app.safety.group import GroupMemberSpec, plan_group_order
from backend.app.safety.rules import is_dish_diet_compatible, matching_allergens


def _create_eval_user(client, cleanup_users, **payload) -> tuple[str, dict]:
    resp = client.post("/api/eval/token", json=payload)
    assert resp.status_code == 200, resp.text
    token = resp.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    prof = client.get("/api/profile", headers=headers)
    assert prof.status_code == 200
    cleanup_users.append(uuid.UUID(prof.json()["user_id"]))
    return token, headers


def _get_user(db_session, headers, client) -> User:
    prof = client.get("/api/profile", headers=headers)
    assert prof.status_code == 200
    uid = uuid.UUID(prof.json()["user_id"])
    user = db_session.get(User, uid)
    assert user is not None
    return user


def test_group_order_mixed_diets_allergen_union_and_budget(client, db_session, cleanup_users) -> None:
    _, headers = _create_eval_user(
        client, cleanup_users, diet="nonveg", allergens=["dairy"], city="Bengaluru", budget=500
    )
    user = _get_user(db_session, headers, client)

    members = [
        GroupMemberSpec(label="Asha (Jain)", diet="jain", allergens=[], quantity=1),
        GroupMemberSpec(label="Ravi (Veg)", diet="veg", allergens=["peanut"], quantity=2),
        GroupMemberSpec(label="Kabir (Nonveg)", diet="nonveg", allergens=[], quantity=1),
    ]
    res = plan_group_order(db_session, user, members, city="Bengaluru", shared_budget=1800)

    assert res.group_size == 3
    assert set(res.effective_group_allergens) >= {"dairy", "peanut"}
    assert len(res.plans) >= 1

    plan = res.plans[0]
    assert plan.is_open is True
    assert plan.is_authorized_order is False
    assert plan.safety_passport.is_authorized_order is False
    assert plan.safety_passport.evaluation_scope == "exact_match"

    # Verify single restaurant, line totals, combined total, and shared budget.
    rest = db_session.get(Restaurant, plan.restaurant_id)
    assert rest is not None and rest.is_open is True
    assert len(plan.assignments) == 3
    computed_total = 0
    for assignment in plan.assignments:
        dish = db_session.get(Dish, assignment.dish_id)
        assert dish is not None and dish.restaurant_id == plan.restaurant_id
        assert is_dish_diet_compatible(dish.veg_type, dish.jain_friendly, assignment.effective_diet)
        # Conservative: ALL dishes exclude ALL group + profile allergens.
        assert matching_allergens(dish.allergens or [], res.effective_group_allergens) == []
        assert assignment.line_total == assignment.unit_price * assignment.quantity
        computed_total += assignment.line_total

    assert plan.combined_total == computed_total
    assert plan.combined_total <= 1800
    assert plan.remaining_budget == 1800 - computed_total


def test_group_order_never_weakens_account_profile_diet(client, db_session, cleanup_users) -> None:
    _, headers = _create_eval_user(client, cleanup_users, diet="veg", allergens=[], city="Bengaluru", budget=500)
    user = _get_user(db_session, headers, client)

    members = [
        GroupMemberSpec(label="Member 1", diet="nonveg", quantity=1),
        GroupMemberSpec(label="Member 2", diet="eggetarian", quantity=1),
    ]
    res = plan_group_order(db_session, user, members, city="Bengaluru", shared_budget=1500)
    assert len(res.plans) >= 1
    for assignment in res.plans[0].assignments:
        assert assignment.effective_diet == "veg"
        assert assignment.veg_type == "veg"


def test_group_order_budget_conflict_returns_trade_off_only(client, db_session, cleanup_users) -> None:
    _, headers = _create_eval_user(
        client, cleanup_users, diet="veg", allergens=["peanut"], city="Bengaluru", budget=400
    )
    user = _get_user(db_session, headers, client)

    members = [
        GroupMemberSpec(label="P1", diet="veg", quantity=2),
        GroupMemberSpec(label="P2", diet="veg", quantity=2),
    ]
    # Impossible shared budget for 4 dishes.
    res = plan_group_order(db_session, user, members, city="Bengaluru", shared_budget=100)
    assert res.plans == []
    assert res.conflict_code == "BUDGET_CONFLICT"
    assert len(res.trade_off_proposals) == 1
    prop = res.trade_off_proposals[0]
    assert prop.relaxed_constraint == "shared_budget"
    assert prop.requires_explicit_acceptance is True
    assert prop.is_proposal_only is True
    assert prop.proposed_budget > 100
    assert prop.plan.safety_passport.evaluation_scope == "proposed_trade_off"
    assert prop.plan.safety_passport.is_authorized_order is False
    # Allergen rule still strictly enforced in proposed trade-off.
    for assignment in prop.plan.assignments:
        assert "peanut" not in assignment.allergens
        assert assignment.veg_type == "veg"


def test_group_order_impossible_allergens_returns_conflict_no_trade_off(client, db_session, cleanup_users) -> None:
    _, headers = _create_eval_user(client, cleanup_users, diet="jain", allergens=[], city="Bengaluru", budget=500)
    user = _get_user(db_session, headers, client)

    members = [
        GroupMemberSpec(
            label="Strict",
            diet="jain",
            allergens=list(CANONICAL_ALLERGENS),
            quantity=1,
        )
    ]
    # Very high budget cannot overcome diet/allergen impossibility if none exist;
    # at minimum verify zero allergen violations if any dish exists.
    res = plan_group_order(db_session, user, members, city="Bengaluru", shared_budget=5000)
    if not res.plans:
        assert res.conflict_code == "DIET_OR_ALLERGEN_CONFLICT"
        assert res.trade_off_proposals == []
    else:
        for a in res.plans[0].assignments:
            assert a.allergens == []
            assert a.jain_friendly is True


def test_group_policy_provenance_and_unverified_cart_block() -> None:
    state = ConversationState(
        constraints=ConversationConstraints(explicit_max_total_budget=None),
        active_group_dish_ids=["D0001", "D0002"],
        active_group_quantities={"D0001": 2, "D0002": 1},
    )
    # Strips model-invented shared_budget when user gave no explicit budget; floors diet & unions allergens.
    allowed, clean, err = enforce_tool_call_policy(
        "plan_group_order",
        {
            "members": [{"label": "A", "diet": "nonveg", "allergens": ["peanuts"], "quantity": 1}],
            "shared_budget": 400,
        },
        profile_diet="veg",
        profile_allergens=["dairy"],
        state=state,
    )
    assert allowed is True and err is None
    assert "shared_budget" not in clean
    assert clean["members"][0]["diet"] == "veg"
    assert set(clean["shared_allergens"]) == {"dairy", "peanut"}

    # Unverified dish blocked while group plan active.
    ok_bad, _, reason_bad = enforce_tool_call_policy(
        "add_to_cart",
        {"dish_id": "D9999", "quantity": 1},
        profile_diet="veg",
        profile_allergens=["dairy"],
        state=state,
    )
    assert ok_bad is False
    assert "verified safe group order plan" in (reason_bad or "")

    # Verified dish allowed within planned quantity, blocked above planned quantity.
    ok_good, _, _ = enforce_tool_call_policy(
        "add_to_cart",
        {"dish_id": "D0001", "quantity": 2},
        profile_diet="veg",
        profile_allergens=["dairy"],
        state=state,
    )
    assert ok_good is True

    ok_over_qty, _, reason_qty = enforce_tool_call_policy(
        "add_to_cart",
        {"dish_id": "D0001", "quantity": 3},
        profile_diet="veg",
        profile_allergens=["dairy"],
        state=state,
    )
    assert ok_over_qty is False
    assert "planned group quantity" in (reason_qty or "")

    # update_cart_item and swap_cart_item enforce verified dishes & planned quantities.
    ok_upd_bad, _, _ = enforce_tool_call_policy(
        "update_cart_item",
        {"dish_id": "D0002", "quantity": 2},
        profile_diet="veg",
        profile_allergens=["dairy"],
        state=state,
    )
    assert ok_upd_bad is False

    ok_upd_remove, _, _ = enforce_tool_call_policy(
        "update_cart_item",
        {"dish_id": "D0002", "quantity": 0},
        profile_diet="veg",
        profile_allergens=["dairy"],
        state=state,
    )
    assert ok_upd_remove is True

    ok_swap_bad, _, _ = enforce_tool_call_policy(
        "swap_cart_item",
        {"old_dish_id": "D0001", "new_dish_id": "D9999", "quantity": 1},
        profile_diet="veg",
        profile_allergens=["dairy"],
        state=state,
    )
    assert ok_swap_bad is False

    ok_swap_over_qty, _, _ = enforce_tool_call_policy(
        "swap_cart_item",
        {"old_dish_id": "D0001", "new_dish_id": "D0002", "quantity": 2},
        profile_diet="veg",
        profile_allergens=["dairy"],
        state=state,
    )
    assert ok_swap_over_qty is False

    # place_order still unconditionally blocked for the model.
    ok_place, _, _ = enforce_tool_call_policy(
        "place_order",
        {"confirmation_id": str(uuid.uuid4())},
        profile_diet="veg",
        profile_allergens=["dairy"],
        state=state,
    )
    assert ok_place is False


def test_direct_rest_cart_mutation_blocks_stale_or_invalid_group_confirm(
    client, db_session, cleanup_users
) -> None:
    token, headers = _create_eval_user(
        client, cleanup_users, diet="nonveg", allergens=[], city="Bengaluru", budget=2000
    )
    user = _get_user(db_session, headers, client)
    members = [GroupMemberSpec(label="P1", diet="veg", allergens=["peanut"], quantity=1)]
    res = plan_group_order(db_session, user, members, city="Bengaluru", shared_budget=1500)
    assert len(res.plans) >= 1
    plan = res.plans[0]
    planned_dish = plan.assignments[0].dish_id

    # Add planned dish via REST and preview.
    assert client.post("/api/cart/items", json={"dish_id": planned_dish, "quantity": 1}, headers=headers).status_code == 201
    prev = client.post("/api/orders/preview", json={"max_budget": 1500}, headers=headers)
    assert prev.status_code == 200, prev.text
    p = prev.json()
    conf_id = uuid.UUID(p["confirmation_id"])

    # Create conversation storing verified group plan + pending consent.
    from datetime import datetime
    state = ConversationState(
        constraints=ConversationConstraints(
            additional_allergens=list(res.effective_group_allergens),
            explicit_max_total_budget=1500,
        ),
        active_group_restaurant_id=plan.restaurant_id,
        active_group_dish_ids=[planned_dish],
        active_group_quantities={planned_dish: 1},
        pending_consent=PendingConsent(
            confirmation_id=conf_id,
            user_id=user.id,
            conversation_id=uuid.uuid4(),
            cart_version=p["cart_version"],
            restaurant_id=plan.restaurant_id,
            total_amount=p["total_amount"],
            expires_at=datetime.fromisoformat(str(p["expires_at"]).replace("Z", "+00:00")),
            approval_stage=p["approval_stage"],
            budget_overrun=bool(p.get("budget_overrun", False)),
            budget_warning_acked=bool(p.get("budget_warning_acked", False)),
            max_budget=p.get("max_budget"),
        ),
    )
    conv = GenieConversation(
        user_id=user.id,
        title="group_confirm_guard",
        state_json=state.model_dump(mode="json"),
        pending_confirmation_id=conf_id,
    )
    db_session.add(conv)
    db_session.commit()
    db_session.refresh(conv)
    state.pending_consent.conversation_id = conv.id
    conv.state_json = state.model_dump(mode="json")
    db_session.commit()

    # Mutate cart directly via REST (bumps cart_version -> stale confirmation!).
    assert client.patch(f"/api/cart/items/{planned_dish}", json={"quantity": 2}, headers=headers).status_code == 200
    with pytest.raises(AppError) as exc_stale:
        asyncio.run(
            genie_agent.confirm_and_place_order_via_mcp(db_session, user, token, conv.id, conf_id)
        )
    assert exc_stale.value.code == "STALE_CONFIRMATION"

    # Even after re-previewing the mutated cart directly via REST, confirm rejects quantity > planned.
    prev2 = client.post("/api/orders/preview", json={"max_budget": 1500}, headers=headers)
    assert prev2.status_code == 200, prev2.text
    p2 = prev2.json()
    conf2_id = uuid.UUID(p2["confirmation_id"])
    state.pending_consent = PendingConsent(
        confirmation_id=conf2_id,
        user_id=user.id,
        conversation_id=conv.id,
        cart_version=p2["cart_version"],
        restaurant_id=plan.restaurant_id,
        total_amount=p2["total_amount"],
        expires_at=datetime.fromisoformat(str(p2["expires_at"]).replace("Z", "+00:00")),
        approval_stage=p2["approval_stage"],
        budget_overrun=bool(p2.get("budget_overrun", False)),
        budget_warning_acked=bool(p2.get("budget_warning_acked", False)),
        max_budget=p2.get("max_budget"),
    )
    conv.state_json = state.model_dump(mode="json")
    conv.pending_confirmation_id = conf2_id
    db_session.commit()

    with pytest.raises(AppError) as exc_qty:
        asyncio.run(
            genie_agent.confirm_and_place_order_via_mcp(db_session, user, token, conv.id, conf2_id)
        )
    assert exc_qty.value.code == "GROUP_QUANTITY_EXCEEDED"


def test_group_cumulative_quantities_and_incomplete_cart_blocked(
    client, db_session, cleanup_users
) -> None:
    state = ConversationState(
        constraints=ConversationConstraints(explicit_max_total_budget=1500),
        active_group_restaurant_id="R001",
        active_group_dish_ids=["D0001", "D0002"],
        active_group_quantities={"D0001": 2, "D0002": 1},
    )
    # Repeated add_to_cart checks cumulative quantity (1 already in cart + 2 = 3 > 2).
    ok_cum_add, _, reason_cum = enforce_tool_call_policy(
        "add_to_cart",
        {"dish_id": "D0001", "quantity": 2},
        profile_diet="veg",
        profile_allergens=[],
        state=state,
        current_cart_quantities={"D0001": 1},
    )
    assert ok_cum_add is False
    assert "Cumulative quantity 3" in (reason_cum or "")

    # Swap into an already-present dish checks cumulative quantity (2 already in cart + 1 = 3 > 2).
    ok_cum_swap, _, reason_swap = enforce_tool_call_policy(
        "swap_cart_item",
        {"old_dish_id": "D0002", "new_dish_id": "D0001", "quantity": 1},
        profile_diet="veg",
        profile_allergens=[],
        state=state,
        current_cart_quantities={"D0001": 2, "D0002": 1},
    )
    assert ok_cum_swap is False
    assert "Cumulative quantity 3" in (reason_swap or "")

    # Cart missing a planned member meal cannot be confirmed as a complete group order.
    token, headers = _create_eval_user(
        client, cleanup_users, diet="nonveg", allergens=[], city="Bengaluru", budget=2000
    )
    user = _get_user(db_session, headers, client)
    members = [
        GroupMemberSpec(label="P1", diet="jain", quantity=1),
        GroupMemberSpec(label="P2", diet="veg", quantity=1),
    ]
    res = plan_group_order(db_session, user, members, city="Bengaluru", shared_budget=1800)
    assert len(res.plans) >= 1
    plan = res.plans[0]
    first_dish = plan.assignments[0].dish_id
    planned_qtys: dict[str, int] = {}
    for a in plan.assignments:
        planned_qtys[a.dish_id] = planned_qtys.get(a.dish_id, 0) + a.quantity

    # Only add the first dish (missing second member's meal when distinct, or short quantity).
    assert client.post("/api/cart/items", json={"dish_id": first_dish, "quantity": 1}, headers=headers).status_code == 201
    prev = client.post("/api/orders/preview", json={"max_budget": 1800}, headers=headers)
    assert prev.status_code == 200, prev.text
    p = prev.json()
    conf_id = uuid.UUID(p["confirmation_id"])
    from datetime import datetime
    c_state = ConversationState(
        constraints=ConversationConstraints(
            additional_allergens=list(res.effective_group_allergens),
            explicit_max_total_budget=1800,
        ),
        active_group_restaurant_id=plan.restaurant_id,
        active_group_dish_ids=list(planned_qtys.keys()),
        active_group_quantities=planned_qtys,
        pending_consent=PendingConsent(
            confirmation_id=conf_id,
            user_id=user.id,
            conversation_id=uuid.uuid4(),
            cart_version=p["cart_version"],
            restaurant_id=plan.restaurant_id,
            total_amount=p["total_amount"],
            expires_at=datetime.fromisoformat(str(p["expires_at"]).replace("Z", "+00:00")),
            approval_stage=p["approval_stage"],
            budget_overrun=bool(p.get("budget_overrun", False)),
            budget_warning_acked=bool(p.get("budget_warning_acked", False)),
            max_budget=p.get("max_budget"),
        ),
    )
    conv = GenieConversation(
        user_id=user.id,
        title="group_incomplete_guard",
        state_json=c_state.model_dump(mode="json"),
        pending_confirmation_id=conf_id,
    )
    db_session.add(conv)
    db_session.commit()
    db_session.refresh(conv)
    c_state.pending_consent.conversation_id = conv.id
    conv.state_json = c_state.model_dump(mode="json")
    db_session.commit()

    with pytest.raises(AppError) as exc_inc:
        asyncio.run(
            genie_agent.confirm_and_place_order_via_mcp(db_session, user, token, conv.id, conf_id)
        )
    assert exc_inc.value.code == "GROUP_ORDER_INCOMPLETE"
