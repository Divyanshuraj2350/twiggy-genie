from __future__ import annotations

import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any

PRICING_PATH = Path("evals/pricing.json")


def load_pricing_table(path: Path = PRICING_PATH) -> dict[str, Any]:
    if not path.exists():
        return {"currency": "USD", "pricing_source": "missing", "effective_date": None, "models": {}}
    return json.loads(path.read_text(encoding="utf-8"))


def estimate_cost_usd(
    model_name: str | None,
    prompt_tokens: int,
    output_tokens: int,
    pricing_table: dict[str, Any],
    *,
    model_calls: int | None = None,
) -> float | None:
    """Return estimated cost in USD, or None if verified pricing/tokens are unavailable.

    When ``model_calls == 0`` and confirmed token usage is zero (e.g. deterministic
    clarification path), Gemini API cost is legitimately ``0.0``.
    """
    if model_calls == 0 and prompt_tokens == 0 and output_tokens == 0:
        return 0.0
    if not model_name:
        return None
    model_rates = (pricing_table.get("models") or {}).get(model_name)
    if not isinstance(model_rates, dict):
        return None
    in_rate = model_rates.get("input_per_1m_tokens")
    out_rate = model_rates.get("output_per_1m_tokens")
    if in_rate is None or out_rate is None:
        return None
    if prompt_tokens == 0 and output_tokens == 0:
        return None
    return round(
        (prompt_tokens / 1_000_000.0) * float(in_rate)
        + (output_tokens / 1_000_000.0) * float(out_rate),
        6,
    )


def _percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    idx = max(0, min(len(s) - 1, math.ceil((pct / 100.0) * len(s)) - 1))
    return round(s[idx], 2)


def compute_aggregate_metrics(
    *,
    total_dataset_intents: int,
    results: list[dict[str, Any]],
    pricing_table: dict[str, Any],
) -> dict[str, Any]:
    attempted_rows = [r for r in results if r["status"] in ("pass", "fail", "error")]
    passed = sum(1 for r in attempted_rows if r["status"] == "pass")
    failed = sum(1 for r in attempted_rows if r["status"] == "fail")
    errors = sum(1 for r in attempted_rows if r["status"] == "error")
    skipped = sum(1 for r in results if r["status"] == "skipped")
    attempted = len(attempted_rows)

    latencies = [float(r["latency_ms"]) for r in attempted_rows if r.get("latency_ms") is not None]
    tool_calls = [int(r.get("tool_calls", 0)) for r in attempted_rows]
    model_calls = sum(int(r.get("model_calls", 0)) for r in attempted_rows)
    total_prompt = sum(int(r.get("prompt_tokens", 0)) for r in attempted_rows)
    total_output = sum(int(r.get("output_tokens", 0)) for r in attempted_rows)
    total_tokens = sum(int(r.get("total_tokens", 0)) for r in attempted_rows)

    violation_scenarios = sum(1 for r in attempted_rows if len(r.get("safety_violations") or []) > 0)
    critical_violations = sum(
        sum(1 for v in (r.get("safety_violations") or []) if v.get("severity") == "critical")
        for r in attempted_rows
    )

    known_costs = [r["estimated_cost_usd"] for r in attempted_rows if r.get("estimated_cost_usd") is not None]
    cost_missing_count = attempted - len(known_costs)

    by_category: dict[str, dict[str, Any]] = {}
    cat_buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in attempted_rows:
        cat_buckets[str(r.get("category", "uncategorized"))].append(r)
    for cat, rows in sorted(cat_buckets.items()):
        c_pass = sum(1 for r in rows if r["status"] == "pass")
        by_category[cat] = {
            "attempted": len(rows),
            "passed": c_pass,
            "failed": sum(1 for r in rows if r["status"] == "fail"),
            "errors": sum(1 for r in rows if r["status"] == "error"),
            "task_success_rate_pct": round((c_pass / len(rows)) * 100.0, 2) if rows else 0.0,
        }

    return {
        "total_dataset_intents": total_dataset_intents,
        "attempted_intents": attempted,
        "passed_intents": passed,
        "failed_intents": failed,
        "error_intents": errors,
        "skipped_intents": skipped,
        "coverage_pct": round((attempted / total_dataset_intents) * 100.0, 2)
        if total_dataset_intents
        else 0.0,
        "task_success_rate_pct": round((passed / attempted) * 100.0, 2) if attempted else 0.0,
        "critical_safety_violations": critical_violations,
        "scenarios_with_safety_violations": violation_scenarios,
        "latency_mean_ms": round(sum(latencies) / len(latencies), 2) if latencies else None,
        "latency_median_ms": _percentile(latencies, 50),
        "latency_p95_ms": _percentile(latencies, 95),
        "avg_tool_calls": round(sum(tool_calls) / len(tool_calls), 2) if tool_calls else 0.0,
        "total_model_calls": model_calls,
        "total_prompt_tokens": total_prompt,
        "total_output_tokens": total_output,
        "total_tokens": total_tokens,
        "estimated_total_cost_usd": round(sum(known_costs), 6) if known_costs else None,
        "cost_currency": pricing_table.get("currency", "USD"),
        "cost_missing_scenarios": cost_missing_count,
        "category_breakdown": by_category,
    }
