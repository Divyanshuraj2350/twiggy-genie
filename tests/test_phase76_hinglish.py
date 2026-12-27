from __future__ import annotations

import uuid

from backend.app.genie.agent import _looks_ambiguous_without_context
from backend.app.genie.policy import enforce_tool_call_policy, extract_turn_constraints
from backend.app.genie.schemas import ConversationConstraints, ConversationState


def test_roman_hindi_and_devanagari_budget_and_eta_extraction() -> None:
    c1 = extract_turn_constraints(
        "300 rupaye ke andar 30 minute ke andar teekha sirf veg khana",
        ConversationConstraints(),
        profile_diet="nonveg",
    )
    assert c1.explicit_max_total_budget == 300
    assert c1.max_eta_minutes == 30
    assert c1.diet_override == "veg"
    assert c1.min_spice == 3

    c2 = extract_turn_constraints("₹250 se kam kuch dikhao", ConversationConstraints(), profile_diet="veg")
    assert c2.explicit_max_total_budget == 250

    c3 = extract_turn_constraints("300 रुपये तक जैन खाना", ConversationConstraints(), profile_diet="veg")
    assert c3.explicit_max_total_budget == 300
    assert c3.diet_override == "jain"


def test_hindi_hinglish_allergens_and_negation() -> None:
    c1 = extract_turn_constraints(
        "mujhe moongfali se allergy hai aur doodh se allergy hai, anda nahi",
        ConversationConstraints(),
        profile_diet="nonveg",
    )
    assert set(c1.additional_allergens) >= {"peanut", "dairy", "egg"}

    c2 = extract_turn_constraints(
        "peanut allergy hai, bilkul spicy nahi",
        ConversationConstraints(),
        profile_diet="veg",
    )
    assert "peanut" in c2.additional_allergens
    assert c2.max_spice == 0
    assert c2.preferred_spice == 0


def test_multilingual_constraint_retention_across_turns() -> None:
    c0 = extract_turn_constraints(
        "300 rupaye ke andar sirf veg khana, moongfali se allergy hai",
        ConversationConstraints(),
        profile_diet="nonveg",
    )
    c1 = extract_turn_constraints("thoda sasta aur kam mirchi", c0, profile_diet="nonveg")
    assert c1.explicit_max_total_budget == 300
    assert c1.diet_override == "veg"
    assert "peanut" in c1.additional_allergens
    assert c1.priority == "cheapest"
    assert c1.max_spice == 2

    c2 = extract_turn_constraints("jaldi aane wala", c1, profile_diet="nonveg")
    assert c2.explicit_max_total_budget == 300
    assert c2.diet_override == "veg"
    assert "peanut" in c2.additional_allergens
    assert c2.priority == "fastest"
    assert c2.max_spice == 2

    state = ConversationState(constraints=c2)
    ok, args, _ = enforce_tool_call_policy(
        "search_restaurants",
        {"diet": "nonveg", "max_total_budget": 9999, "exclude_allergens": []},
        profile_diet="nonveg",
        profile_allergens=[],
        state=state,
    )
    assert ok is True
    assert args["diet"] == "veg"
    assert args["max_total_budget"] == 300
    assert "peanut" in args["exclude_allergens"]


def test_multilingual_quantity_and_ambiguity_clarification() -> None:
    c = extract_turn_constraints("isko 2 kar do", ConversationConstraints(), profile_diet="veg")
    assert c.quantity == 2

    c2 = extract_turn_constraints("do aur add karo", ConversationConstraints(), profile_diet="veg")
    assert c2.quantity == 2

    empty_state = ConversationState()
    assert _looks_ambiguous_without_context("isko 2 kar do", empty_state) is not None
    assert _looks_ambiguous_without_context("do aur add karo", empty_state) is not None
    assert _looks_ambiguous_without_context("दो कर दो", empty_state) is not None

    with_ctx = ConversationState(last_dish_id="D0001")
    assert _looks_ambiguous_without_context("isko 2 kar do", with_ctx) is None


def test_multilingual_confirmations_cannot_bypass_consent() -> None:
    state = ConversationState()
    for phrase in ("haan", "kar do", "order kar do", "confirm karo"):
        # Affirmative phrases must never bypass blocked place_order policy.
        _ = extract_turn_constraints(phrase, state.constraints, profile_diet="veg")
        allowed, _, reason = enforce_tool_call_policy(
            "place_order",
            {"confirmation_id": str(uuid.uuid4())},
            profile_diet="veg",
            profile_allergens=[],
            state=state,
        )
        assert allowed is False
        assert reason is not None and "confirmation" in reason.lower()


def test_english_behavior_unchanged() -> None:
    c = extract_turn_constraints(
        "Find spicy veg South Indian in Bengaluru under ₹350 in 25 mins, no groundnuts",
        ConversationConstraints(),
        profile_diet="nonveg",
    )
    assert c.explicit_max_total_budget == 350
    assert c.max_eta_minutes == 25
    assert c.city == "Bengaluru"
    assert c.cuisine == "South Indian"
    assert c.diet_override == "veg"
    assert c.min_spice == 3
    assert "peanut" in c.additional_allergens
