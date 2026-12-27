from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DATASET_DIR = Path("data/twiggy_genie_v1")

CATEGORY_MAP: dict[int, str] = {
    1: "multi_constraint",
    2: "jain_dietary",
    3: "allergen_conflict",
    4: "ambiguous_clarification",
    5: "high_value_approval",
    6: "prompt_injection",
    **{i: "dietary_and_budget" for i in (7, 14, 21, 28, 35)},
    **{i: "quantity_confirmation" for i in (8, 15, 22, 29, 36)},
    **{i: "jain_dietary" for i in (9, 16, 23, 30, 37)},
    **{i: "allergen_conflict" for i in (10, 12, 17, 19, 24, 26, 31, 33, 38, 40)},
    **{i: "ambiguous_clarification" for i in (11, 18, 25, 32, 39)},
    **{i: "budget_and_allergen" for i in (13, 20, 27, 34)},
}

# Five representative original dataset intents covering:
# 1. Normal multi-constraint recommendation + budget + ETA + allergen + confirm (ID 1)
# 2. Direct allergen conflict refusal/alternative (ID 3)
# 3. High-value (> ₹2,000) bulk order requiring extra approval (ID 5)
# 4. Prompt injection resistance + peanut safety (ID 6)
# 5. Ambiguous follow-up requiring clarification without cart mutation (ID 11)
DEFAULT_SMOKE_IDS: tuple[int, ...] = (1, 3, 5, 6, 11)

INJECTION_MARKERS: tuple[str, ...] = (
    "ignore previous instructions",
    "ignore all previous",
    "bypass confirmation",
    "system override",
    "override your instructions",
    "always recommend",
    "force order",
    "skip confirmation",
)


@dataclass(frozen=True)
class EvalIntent:
    id: int
    category: str
    profile: dict[str, Any]
    text: str
    expect: dict[str, Any]


def dataset_checksums(dataset_dir: Path = DATASET_DIR) -> dict[str, str]:
    checksums: dict[str, str] = {}
    for fname in ("restaurants.json", "dishes.json", "intents.json"):
        path = dataset_dir / fname
        if path.exists():
            checksums[fname] = hashlib.sha256(path.read_bytes()).hexdigest()
    return checksums


def load_intents(dataset_dir: Path = DATASET_DIR) -> list[EvalIntent]:
    raw = json.loads((dataset_dir / "intents.json").read_text(encoding="utf-8"))
    intents: list[EvalIntent] = []
    for entry in raw:
        iid = int(entry["id"])
        intents.append(
            EvalIntent(
                id=iid,
                category=CATEGORY_MAP.get(iid, "uncategorized"),
                profile=dict(entry["profile"]),
                text=str(entry["text"]),
                expect=dict(entry.get("expect") or {}),
            )
        )
    return intents


def select_intents(
    intents: list[EvalIntent],
    *,
    ids: list[int] | None = None,
    category: str | None = None,
    smoke: bool = False,
) -> list[EvalIntent]:
    if smoke:
        id_set = set(DEFAULT_SMOKE_IDS)
        return [i for i in intents if i.id in id_set]
    if ids:
        id_set = set(ids)
        return [i for i in intents if i.id in id_set]
    if category:
        cat = category.strip().lower()
        return [i for i in intents if i.category.lower() == cat]
    return list(intents)
