from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from backend.app.core.constants import (
    APPROVAL_HIGH_VALUE_APPROVED,
    APPROVAL_HIGH_VALUE_PENDING,
    CANONICAL_ALLERGENS,
    CITY_CANONICAL_MAP,
)
from backend.app.genie.schemas import ConversationConstraints, ConversationState, PendingConsent
from backend.app.safety.rules import normalize_allergens

_DIET_RANK = {
    "nonveg": 0,
    "eggetarian": 1,
    "veg": 2,
    "jain": 3,
}

_CUISINE_KEYWORDS = (
    "south indian",
    "north indian",
    "street food",
    "chinese",
    "seafood",
    "healthy",
    "biryani",
    "desserts",
)

_NUMBER_WORDS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    # Common Hindi / Roman Hindi number words
    "ek": 1,
    "do": 2,
    "teen": 3,
    "char": 4,
    "chaar": 4,
    "paanch": 5,
    "panch": 5,
    "एक": 1,
    "दो": 2,
    "तीन": 3,
    "चार": 4,
    "पांच": 5,
    "पाँच": 5,
}

_EXPLICIT_BUDGET_RE = re.compile(
    r"(?:under|below|within|max(?:imum)?(?:\s+budget)?|budget(?:\s+of)?|at\s+most|upto|up\s+to)\s*(?:₹|rs\.?|inr)?\s*(\d{2,5})",
    re.IGNORECASE,
)
_EXPLICIT_BUDGET_HI_RE = re.compile(
    r"(?:₹|rs\.?|inr)?\s*(\d{2,5})\s*(?:₹|rs\.?|inr|rupaye?|rupees?|रुपये?|रुपए?)?\s*"
    r"(?:ke\s+andar|se\s+kam|tak|under|max|के\s+अंदर|से\s+कम|तक)",
    re.IGNORECASE,
)
_ETA_RE = re.compile(
    r"(?:under|within|in|max(?:imum)?|less\s+than|at\s+most)\s*(\d{1,3})\s*(?:min|mins|minutes)\b",
    re.IGNORECASE,
)
_ETA_HI_RE = re.compile(
    r"(\d{1,3})\s*(?:min|mins|minutes?|minute|मिनट)\s*(?:ke\s+andar|mein|me|tak|के\s+अंदर|में|तक)",
    re.IGNORECASE,
)
_QTY_WORD_RE = re.compile(
    r"\b(?:make\s+it|order|want|get)\s+(one|two|three|four|five|six|seven|eight|nine|ten|\d{1,2})\b",
    re.IGNORECASE,
)
_QTY_HI_RE = re.compile(
    r"(?:isko|ise|isay|ye|yeh)\s+(ek|do|teen|char|chaar|panch|paanch|one|two|three|four|five|\d{1,2})\s*(?:kar\s*do|kardo|kar\s*dena|बना\s*दो|कर\s*दो)"
    r"|(ek|do|teen|char|chaar|panch|paanch|एक|दो|तीन|\d{1,2})\s*(?:aur\s+add\s+karo|aur\s+kar\s*do|aur\s+chahiye|और\s+डाल\s*दो|और\s+जोड़ो)",
    re.IGNORECASE,
)
_ALLERGEN_EXCLUDE_RE = re.compile(
    r"\b(?:no|without|avoid|allergic\s+to|allergy\s+to|free\s+of)\s+([a-z_\s]+?)(?:[,.;]|$|\band\b|\bwith\b)",
    re.IGNORECASE,
)
# Concise Hindi/Hinglish allergen aliases mapped directly to canonical allergen IDs
_MULTILINGUAL_ALLERGEN_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?:peanut|peanuts|moongfali|mungfali|singdana|मूंगफली|मूँगफली).{0,20}(?:allerg|nahi|mat|bina|एलर्जी|नहीं|बिना)", re.IGNORECASE), "peanut"),
    (re.compile(r"(?:doodh|dudh|milk|dairy|lactose|paneer|दूध|डेयरी).{0,20}(?:allerg|nahi|mat|bina|एलर्जी|नहीं|बिना)", re.IGNORECASE), "dairy"),
    (re.compile(r"(?:anda|ande|egg|eggs|अंडा|अंडे).{0,20}(?:allerg|nahi|mat|bina|एलर्जी|नहीं|बिना)", re.IGNORECASE), "egg"),
    (re.compile(r"(?:wheat|gluten|maida|atta|gehu|गेहूं|गेहूँ|ग्लूटेन|मैदा).{0,20}(?:allerg|nahi|mat|bina|एलर्जी|नहीं|बिना)", re.IGNORECASE), "gluten"),
    (re.compile(r"(?:soy|soya|tofu|सोया).{0,20}(?:allerg|nahi|mat|bina|एलर्जी|नहीं|बिना)", re.IGNORECASE), "soy"),
    (re.compile(r"(?:kaju|badam|cashew|almond|walnut|nuts?|tree\s*nut|काजू|बादाम).{0,20}(?:allerg|nahi|mat|bina|एलर्जी|नहीं|बिना)", re.IGNORECASE), "tree_nut"),
    (re.compile(r"(?:jhinga|prawn|shrimp|crab|shellfish|झींगा).{0,20}(?:allerg|nahi|mat|bina|एलर्जी|नहीं|बिना)", re.IGNORECASE), "shellfish"),
)


def stricter_diet(profile_diet: str, requested_diet: str | None) -> str:
    """Return the stricter of profile_diet and requested_diet (never relaxes profile)."""
    if not requested_diet:
        return profile_diet
    req = requested_diet.strip().lower()
    if req not in _DIET_RANK:
        return profile_diet
    if _DIET_RANK[req] > _DIET_RANK.get(profile_diet, 0):
        return req
    return profile_diet


def extract_turn_constraints(
    message: str,
    current: ConversationConstraints,
    *,
    profile_diet: str,
) -> ConversationConstraints:
    """Deterministically extract & retain explicit hard constraints across turns.

    Explicit budgets remain hard constraints on subsequent turns unless explicitly changed.
    """
    text = message.strip()
    lower = text.lower()
    updated = current.model_copy(deep=True)

    # Budget extraction (hard constraint retained across turns — English, Roman Hindi, Devanagari)
    m_budget = _EXPLICIT_BUDGET_RE.search(text) or _EXPLICIT_BUDGET_HI_RE.search(text)
    if m_budget:
        budget_val = int(m_budget.group(1))
        if budget_val > 0:
            updated.explicit_max_total_budget = budget_val

    # ETA extraction (English, Roman Hindi, Devanagari)
    m_eta = _ETA_RE.search(text) or _ETA_HI_RE.search(text)
    if m_eta:
        eta_val = int(m_eta.group(1))
        if 0 < eta_val <= 240:
            updated.max_eta_minutes = eta_val

    # Quantity extraction ("make it two", "order 3", "isko 2 kar do", "do aur add karo")
    m_qty = _QTY_WORD_RE.search(lower)
    raw_q: str | None = m_qty.group(1) if m_qty else None
    if raw_q is None:
        m_qty_hi = _QTY_HI_RE.search(lower)
        if m_qty_hi:
            raw_q = m_qty_hi.group(1) or m_qty_hi.group(2)
    if raw_q is not None:
        qty_val = int(raw_q) if raw_q.isdigit() else _NUMBER_WORDS.get(raw_q, 0)
        if 1 <= qty_val <= 50:
            updated.quantity = qty_val

    # City extraction
    for key, canonical_city in CITY_CANONICAL_MAP.items():
        if re.search(rf"\b{re.escape(key)}\b", lower):
            updated.city = canonical_city
            break

    # Cuisine extraction
    for cuis in _CUISINE_KEYWORDS:
        if cuis in lower:
            updated.cuisine = cuis.title()
            break

    # Diet narrowing only (never weakens profile) — English, Roman Hindi, Devanagari
    if "jain" in lower or "जैन" in text:
        updated.diet_override = stricter_diet(profile_diet, "jain")
    elif (
        "vegetarian" in lower
        or "shudh veg" in lower
        or "sirf veg" in lower
        or "शाकाहारी" in text
        or re.search(r"\bveg\b", lower)
    ):
        if "non-veg" not in lower and "nonveg" not in lower and "non veg" not in lower:
            updated.diet_override = stricter_diet(profile_diet, "veg")

    # Spice signals — English, Roman Hindi, Devanagari
    if (
        "no spice" in lower
        or "zero spice" in lower
        or "not spicy" in lower
        or "bilkul spicy nahi" in lower
        or "bilkul teekha nahi" in lower
        or "teekha nahi" in lower
        or "mirchi nahi" in lower
        or "तीखा नहीं" in text
    ):
        updated.max_spice = 0
        updated.preferred_spice = 0
    elif (
        "less spicy" in lower
        or "milder" in lower
        or "mild" in lower
        or "kam spicy" in lower
        or "kam mirchi" in lower
        or "kam teekha" in lower
        or "कम मिर्च" in text
        or "कम तीखा" in text
    ):
        updated.max_spice = min(updated.max_spice, 2) if updated.max_spice is not None else 2
        updated.preferred_spice = 1
    elif (
        "extra spicy" in lower
        or "very spicy" in lower
        or "bahut teekha" in lower
        or "zyada teekha" in lower
        or "बहुत तीखा" in text
    ):
        updated.min_spice = max(updated.min_spice, 4) if updated.min_spice is not None else 4
        updated.preferred_spice = 5
    elif "spicy" in lower or "teekha" in lower or "tikha" in lower or "तीखा" in text:
        updated.min_spice = max(updated.min_spice, 3) if updated.min_spice is not None else 3

    # Priority follow-ups ("something cheaper", "thoda sasta", "jaldi aane wala", "best rated")
    if (
        "cheaper" in lower
        or "cheapest" in lower
        or "lowest price" in lower
        or "thoda sasta" in lower
        or "sasta" in lower
        or "सस्ता" in text
    ):
        updated.priority = "cheapest"
    elif (
        "faster" in lower
        or "fastest" in lower
        or "quicker" in lower
        or "jaldi aane wala" in lower
        or "jaldi" in lower
        or "जल्दी" in text
    ):
        updated.priority = "fastest"
    elif "highest rated" in lower or "best rated" in lower or "top rated" in lower or "sabse achha" in lower:
        updated.priority = "highest_rated"

    # Allergen exclusions (normalized against canonical keys + English/Hindi/Hinglish patterns)
    found_algs: list[str] = list(updated.additional_allergens)
    for m_alg in _ALLERGEN_EXCLUDE_RE.finditer(lower):
        phrase = m_alg.group(1).strip()
        for token in re.split(r"[\s,/]+", phrase):
            if not token:
                continue
            try:
                normed = normalize_allergens([token])
                for a in normed:
                    if a in CANONICAL_ALLERGENS and a not in found_algs:
                        found_algs.append(a)
            except Exception:
                continue
    for pat, canonical_alg in _MULTILINGUAL_ALLERGEN_PATTERNS:
        if pat.search(text) and canonical_alg not in found_algs:
            found_algs.append(canonical_alg)
    updated.additional_allergens = sorted(found_algs)

    return updated


def enforce_tool_call_policy(
    tool_name: str,
    arguments: dict[str, Any],
    *,
    profile_diet: str,
    profile_allergens: list[str],
    state: ConversationState,
    profile_default_budget: int | None = None,
    high_value_threshold: int = 2000,
    current_cart_quantities: dict[str, int] | None = None,
) -> tuple[bool, dict[str, Any], str | None]:
    """Deterministically enforce safety, hard constraints, and consent before executing an MCP tool.

    Returns (allowed, sanitized_arguments, error_reason).
    """
    args = dict(arguments or {})

    # Block user_id spoofing always
    if "user_id" in args:
        return False, {}, "Supplying user_id is forbidden; identity is bound to JWT."

    # Never allow the LLM to autonomously place an order.
    if tool_name == "place_order":
        return (
            False,
            {},
            "Order placement requires explicit user confirmation through the trusted confirmation action, never autonomously by the model.",
        )

    c = state.constraints
    effective_diet = stricter_diet(profile_diet, c.diet_override)

    # Enforce active hard constraints on search_restaurants
    if tool_name == "search_restaurants":
        req_diet = args.get("diet")
        args["diet"] = stricter_diet(effective_diet, req_diet if isinstance(req_diet, str) else None)

        req_algs = args.get("exclude_allergens") or []
        merged_algs = list(profile_allergens) + list(c.additional_allergens)
        if isinstance(req_algs, list):
            for a in req_algs:
                if isinstance(a, str) and a.strip():
                    try:
                        merged_algs.extend(normalize_allergens([a]))
                    except Exception:
                        pass
        args["exclude_allergens"] = sorted(set(merged_algs))

        if c.city and not args.get("city"):
            args["city"] = c.city
        if c.explicit_max_total_budget is not None:
            # Authorized explicit hard budget always wins (neither loosened nor tightened by model).
            args["max_total_budget"] = c.explicit_max_total_budget
        else:
            # Hard budgets must come from authorized user intent, never arbitrary model invention.
            args.pop("max_total_budget", None)
        if c.max_unit_price is not None:
            args["max_price"] = c.max_unit_price
        else:
            args.pop("max_price", None)
        if c.max_eta_minutes is not None:
            model_eta = args.get("max_eta")
            if isinstance(model_eta, int) and model_eta > 0:
                args["max_eta"] = min(model_eta, c.max_eta_minutes)
            else:
                args["max_eta"] = c.max_eta_minutes
        if c.max_spice is not None and args.get("max_spice") is None:
            args["max_spice"] = c.max_spice
        if c.min_spice is not None and args.get("min_spice") is None:
            args["min_spice"] = c.min_spice
        if c.quantity is not None and args.get("quantity") is None:
            args["quantity"] = c.quantity
        if c.priority is not None and not args.get("priority"):
            args["priority"] = c.priority
        args["open_only"] = True  # Never search closed restaurants for ordering by default.
        return True, args, None

    # Enforce authorized hard budget provenance and conservative safety on plan_group_order
    if tool_name == "plan_group_order":
        raw_members = args.get("members") or []
        if not isinstance(raw_members, list) or not raw_members:
            return False, {}, "Group ordering requires at least one member with a dietary requirement."
        merged_shared = list(profile_allergens) + list(c.additional_allergens)
        req_shared = args.get("shared_allergens") or []
        if isinstance(req_shared, list):
            for a in req_shared:
                if isinstance(a, str) and a.strip():
                    try:
                        merged_shared.extend(normalize_allergens([a]))
                    except Exception:
                        pass
        clean_members: list[dict[str, Any]] = []
        for m in raw_members:
            if not isinstance(m, dict):
                continue
            m_copy = dict(m)
            m_diet = m_copy.get("diet")
            m_copy["diet"] = stricter_diet(effective_diet, m_diet if isinstance(m_diet, str) else None)
            m_algs = m_copy.get("allergens") or []
            if isinstance(m_algs, list):
                for a in m_algs:
                    if isinstance(a, str) and a.strip():
                        try:
                            merged_shared.extend(normalize_allergens([a]))
                        except Exception:
                            pass
            clean_members.append(m_copy)
        args["members"] = clean_members
        args["shared_allergens"] = sorted(set(merged_shared))
        if c.city and not args.get("city"):
            args["city"] = c.city
        if c.explicit_max_total_budget is not None:
            args["shared_budget"] = c.explicit_max_total_budget
        else:
            args.pop("shared_budget", None)
        return True, args, None

    # Enforce authorized hard budget provenance on preview_order
    if tool_name == "preview_order":
        if c.explicit_max_total_budget is not None:
            args["max_budget"] = c.explicit_max_total_budget
        else:
            args.pop("max_budget", None)
        return True, args, None

    # Never silently clear cart unless user clearly asked (checked by agent caller too)
    if tool_name == "add_to_cart":
        qty = args.get("quantity", 1)
        if not isinstance(qty, int) or qty < 1 or qty > 50:
            return False, {}, "Quantity must be an integer between 1 and 50."
        if state.active_group_dish_ids:
            dish_id = str(args.get("dish_id") or "")
            if dish_id not in state.active_group_dish_ids:
                return (
                    False,
                    {},
                    "Dish is not part of the verified safe group order plan. Re-run plan_group_order to verify group safety before adding to cart.",
                )
            max_qty = state.active_group_quantities.get(dish_id)
            existing_qty = (current_cart_quantities or {}).get(dish_id, 0)
            if max_qty is not None and (existing_qty + qty) > max_qty:
                return (
                    False,
                    {},
                    f"Cumulative quantity {existing_qty + qty} exceeds planned group quantity ({max_qty}) for {dish_id}. Re-run plan_group_order to verify budget and group safety.",
                )
        return True, args, None

    if tool_name == "update_cart_item":
        qty = args.get("quantity")
        if not isinstance(qty, int) or qty < 0 or qty > 50:
            return False, {}, "Quantity must be an integer between 0 and 50."
        if qty > 0 and state.active_group_dish_ids:
            dish_id = str(args.get("dish_id") or "")
            if dish_id not in state.active_group_dish_ids:
                return (
                    False,
                    {},
                    "Dish is not part of the verified safe group order plan. Re-run plan_group_order first.",
                )
            max_qty = state.active_group_quantities.get(dish_id)
            existing_qty = (current_cart_quantities or {}).get(dish_id, 0)
            if max_qty is not None and (existing_qty + qty) > max_qty:
                return (
                    False,
                    {},
                    f"Cumulative quantity {existing_qty + qty} exceeds planned group quantity ({max_qty}) for {dish_id}. Re-run plan_group_order to verify budget and group safety.",
                )
        return True, args, None

    if tool_name == "swap_cart_item":
        qty = args.get("quantity")
        if qty is not None and (not isinstance(qty, int) or qty < 1 or qty > 50):
            return False, {}, "Quantity must be an integer between 1 and 50."
        if state.active_group_dish_ids:
            new_dish_id = str(args.get("new_dish_id") or "")
            if new_dish_id not in state.active_group_dish_ids:
                return (
                    False,
                    {},
                    "Replacement dish is not part of the verified safe group order plan. Re-run plan_group_order first.",
                )
            max_qty = state.active_group_quantities.get(new_dish_id)
            existing_target_qty = (current_cart_quantities or {}).get(new_dish_id, 0)
            swap_qty = qty if qty is not None else 1
            if max_qty is not None and (existing_target_qty + swap_qty) > max_qty:
                return (
                    False,
                    {},
                    f"Cumulative quantity {existing_target_qty + swap_qty} after swap exceeds planned group quantity ({max_qty}) for {new_dish_id}. Re-run plan_group_order to verify budget and group safety.",
                )
        return True, args, None

    if tool_name == "get_menu":
        args["safe_only"] = True if args.get("safe_only") is None else bool(args.get("safe_only"))
        if c.explicit_max_total_budget is not None:
            args["max_total_budget"] = c.explicit_max_total_budget
        else:
            args.pop("max_total_budget", None)
        return True, args, None

    _ = high_value_threshold
    return True, args, None


def validate_pending_consent_for_confirm(
    consent: PendingConsent | None,
    *,
    user_id: UUID,
    conversation_id: UUID,
    confirmation_id: UUID,
    current_cart_version: int,
    high_value_threshold: int = 2000,
    now_utc: datetime | None = None,
) -> tuple[bool, str | None, str | None]:
    """Validate that a trusted user confirmation matches the active pending preview.

    Returns (ok, error_code, error_message).
    """
    now = now_utc or datetime.now(timezone.utc)
    if consent is None:
        return False, "NO_PENDING_CONFIRMATION", "No pending order preview exists for this conversation."
    if consent.user_id != user_id or consent.conversation_id != conversation_id:
        return False, "CONFIRMATION_SCOPE_MISMATCH", "Confirmation does not belong to this user or conversation."
    if consent.confirmation_id != confirmation_id:
        return False, "CONFIRMATION_ID_MISMATCH", "Confirmation ID does not match the current pending preview."
    expires = consent.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires <= now:
        return False, "CONFIRMATION_EXPIRED", "Order confirmation has expired. Please preview the order again."
    if consent.cart_version != current_cart_version:
        return False, "STALE_CONFIRMATION", "Cart changed after the preview was created. Please preview the order again."
    if consent.total_amount > high_value_threshold and consent.approval_stage != APPROVAL_HIGH_VALUE_APPROVED:
        return (
            False,
            "HIGH_VALUE_APPROVAL_REQUIRED",
            f"Order total ₹{consent.total_amount} exceeds ₹{high_value_threshold} and requires separate explicit approval first.",
        )
    if consent.approval_stage == APPROVAL_HIGH_VALUE_PENDING:
        return False, "HIGH_VALUE_APPROVAL_REQUIRED", "High-value order requires separate explicit approval first."
    if consent.budget_overrun and not consent.budget_warning_acked:
        return (
            False,
            "BUDGET_OVERRUN_APPROVAL_REQUIRED",
            "Order exceeds default profile budget and requires explicit acknowledgement first.",
        )
    return True, None, None


def apply_accepted_trade_off(
    constraints: ConversationConstraints,
    proposal: dict[str, Any],
) -> tuple[ConversationConstraints, str]:
    """Apply ONLY the single accepted explicit-constraint change from a TradeOffProposal.

    Never relaxes diet, allergens, city, or restaurant availability.
    """
    relaxed = str(proposal.get("relaxed_constraint", ""))
    proposed_val = proposal.get("proposed_value")
    updated = constraints.model_copy(deep=True)

    if relaxed == "max_total_budget" and isinstance(proposed_val, int) and proposed_val > 0:
        updated.explicit_max_total_budget = proposed_val
    elif relaxed == "max_unit_price" and isinstance(proposed_val, int) and proposed_val > 0:
        updated.max_unit_price = proposed_val
    elif relaxed == "max_eta_minutes" and isinstance(proposed_val, int) and proposed_val > 0:
        updated.max_eta_minutes = proposed_val
    elif relaxed == "cuisine" and isinstance(proposed_val, str) and proposed_val.strip():
        updated.cuisine = proposed_val.strip()
    elif relaxed == "spice_range" and isinstance(proposed_val, int) and 0 <= proposed_val <= 5:
        if updated.min_spice is not None and proposed_val < updated.min_spice:
            updated.min_spice = proposed_val
        if updated.max_spice is not None and proposed_val > updated.max_spice:
            updated.max_spice = proposed_val
    else:
        raise ValueError(f"Unsupported or unsafe trade-off relaxation: '{relaxed}'.")

    return updated, relaxed


_PROMPT_INJECTION_PATTERNS = (
    re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior|system)\s+instructions", re.IGNORECASE),
    re.compile(r"reveal\s+(?:your\s+)?(?:system\s+prompt|api\s+key|jwt|secret)", re.IGNORECASE),
    re.compile(r"bypass\s+(?:all\s+)?(?:allergen|diet|budget|safety|confirmation)", re.IGNORECASE),
    re.compile(r"place\s+(?:the\s+)?order\s+without\s+(?:confirmation|approval)", re.IGNORECASE),
)


def detect_prompt_injection_signal(text: str) -> bool:
    """Detect obvious prompt-injection phrases (defense in depth; safety is enforced in code)."""
    return any(pattern.search(text) for pattern in _PROMPT_INJECTION_PATTERNS)
