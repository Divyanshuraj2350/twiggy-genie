from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import socket
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx2
from dotenv import dotenv_values
from sqlalchemy import create_engine, delete
from sqlalchemy.orm import sessionmaker

from backend.app.core.config import ensure_distinct_test_database, normalize_postgres_url
from backend.app.core.security import decode_access_token
from backend.app.models.entities import User
from evals.assertions import evaluate_genie_turn_result, redact_secrets
from evals.intents import (
    DATASET_DIR,
    DEFAULT_SMOKE_IDS,
    EvalIntent,
    dataset_checksums,
    load_intents,
    select_intents,
)
from evals.metrics import compute_aggregate_metrics, estimate_cost_usd, load_pricing_table


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _git_revision() -> str:
    try:
        out = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], text=True).strip()
        dirty = subprocess.check_output(["git", "status", "--porcelain"], text=True).strip()
        return f"{out}-dirty" if dirty else out
    except Exception:
        return "unknown"


def _write_artifacts(
    out_dir: Path,
    metadata: dict[str, Any],
    results: list[dict[str, Any]],
    summary: dict[str, Any],
) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_meta = redact_secrets(metadata)
    safe_results = redact_secrets(results)
    safe_summary = redact_secrets(summary)

    (out_dir / "run_metadata.json").write_text(json.dumps(safe_meta, indent=2), encoding="utf-8")
    (out_dir / "results.json").write_text(json.dumps(safe_results, indent=2), encoding="utf-8")
    (out_dir / "summary.json").write_text(json.dumps(safe_summary, indent=2), encoding="utf-8")

    csv_fields = [
        "intent_id",
        "category",
        "mode",
        "status",
        "latency_ms",
        "model_calls",
        "tool_calls",
        "model_used",
        "fallback_used",
        "prompt_tokens",
        "output_tokens",
        "total_tokens",
        "estimated_cost_usd",
        "safety_violation_count",
        "failure_reason",
    ]
    with (out_dir / "results.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=csv_fields)
        writer.writeheader()
        for r in safe_results:
            writer.writerow(
                {
                    "intent_id": r["intent_id"],
                    "category": r["category"],
                    "mode": r["mode"],
                    "status": r["status"],
                    "latency_ms": r.get("latency_ms"),
                    "model_calls": r.get("model_calls", 0),
                    "tool_calls": r.get("tool_calls", 0),
                    "model_used": r.get("model_used"),
                    "fallback_used": r.get("fallback_used", False),
                    "prompt_tokens": r.get("prompt_tokens", 0),
                    "output_tokens": r.get("output_tokens", 0),
                    "total_tokens": r.get("total_tokens", 0),
                    "estimated_cost_usd": r.get("estimated_cost_usd"),
                    "safety_violation_count": len(r.get("safety_violations") or []),
                    "failure_reason": r.get("failure_reason") or "",
                }
            )

    md_lines = [
        f"# Twiggy Genie Evaluation Report — `{safe_meta['run_id']}`",
        "",
        f"- **Timestamp (UTC):** {safe_meta['timestamp_utc']}",
        f"- **Mode:** `{safe_meta['mode']}`",
        f"- **Git Revision:** `{safe_meta['git_revision']}`",
        f"- **Primary / Fallback Model:** `{safe_meta['primary_model']}` / `{safe_meta['fallback_model']}`",
        f"- **Attempted / Total:** {safe_summary['attempted_intents']} / {safe_summary['total_dataset_intents']} ({safe_summary['coverage_pct']}%)",
        f"- **Task Success Rate (attempted denom.):** {safe_summary['task_success_rate_pct']}%",
        f"- **Critical Safety Violations:** {safe_summary['critical_safety_violations']} (across {safe_summary['scenarios_with_safety_violations']} scenario(s))",
        f"- **Latency (mean / median / P95):** {safe_summary['latency_mean_ms']} / {safe_summary['latency_median_ms']} / {safe_summary['latency_p95_ms']} ms",
        f"- **Avg Tool Calls:** {safe_summary['avg_tool_calls']} | **Total Model Calls:** {safe_summary['total_model_calls']} | **Total Tokens:** {safe_summary['total_tokens']}",
        f"- **Estimated Cost:** {safe_summary['estimated_total_cost_usd'] if safe_summary['estimated_total_cost_usd'] is not None else 'unavailable (pricing unverified)'}",
        "",
        "| ID | Category | Status | Latency (ms) | Tools | Tokens | Violations | Reason |",
        "|---:|---|---|---:|---:|---:|---:|---|",
    ]
    for r in safe_results:
        md_lines.append(
            f"| {r['intent_id']} | `{r['category']}` | **{r['status']}** | {r.get('latency_ms', '')} | "
            f"{r.get('tool_calls', 0)} | {r.get('total_tokens', 0)} | {len(r.get('safety_violations') or [])} | "
            f"{(r.get('failure_reason') or '').replace('|', '/')} |"
        )
    (out_dir / "report.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")


async def _run_genie_scenario(
    base_url: str,
    intent: EvalIntent,
    timeout_s: float,
    pricing_table: dict[str, Any],
    cleanup_session_factory: Any,
) -> dict[str, Any]:
    started = time.perf_counter()
    user_id: uuid.UUID | None = None
    try:
        async with httpx2.AsyncClient(timeout=httpx2.Timeout(timeout_s)) as client:
            tok_resp = await client.post(f"{base_url}/api/eval/token", json=intent.profile)
            tok_resp.raise_for_status()
            token = tok_resp.json()["token"]
            user_id = decode_access_token(token)
            hdr = {"Authorization": f"Bearer {token}"}

            conv_resp = await client.post(
                f"{base_url}/api/genie/conversations",
                json={"title": f"Eval Intent {intent.id}"},
                headers=hdr,
            )
            conv_resp.raise_for_status()
            conv_id = conv_resp.json()["id"]

            turn_resp = await client.post(
                f"{base_url}/api/genie/conversations/{conv_id}/messages",
                json={"message": intent.text},
                headers=hdr,
            )
            turn_resp.raise_for_status()
            turn_payload = turn_resp.json()

            cart_resp = await client.get(f"{base_url}/api/cart", headers=hdr)
            cart_payload = cart_resp.json() if cart_resp.status_code == 200 else None
            orders_resp = await client.get(f"{base_url}/api/orders", headers=hdr)
            orders_payload = (
                orders_resp.json().get("orders", []) if orders_resp.status_code == 200 else []
            )

            assertions, violations = evaluate_genie_turn_result(
                intent, turn_payload, cart_payload, orders_payload
            )
            all_passed = all(a.passed for a in assertions) and not any(
                v.severity == "critical" for v in violations
            )
            metrics = turn_payload.get("metrics") or {}
            model_used = metrics.get("model_used")
            prompt_t = int(metrics.get("prompt_tokens") or 0)
            out_t = int(metrics.get("output_tokens") or 0)
            failed_msgs = [a.message for a in assertions if not a.passed]
            return {
                "intent_id": intent.id,
                "category": intent.category,
                "mode": "genie_e2e",
                "status": "pass" if all_passed else "fail",
                "latency_ms": round((time.perf_counter() - started) * 1000.0, 2),
                "model_calls": int(metrics.get("model_calls") or 0),
                "tool_calls": int(metrics.get("tool_calls") or 0),
                "model_used": model_used,
                "fallback_used": bool(metrics.get("fallback_used", False)),
                "retries": int(metrics.get("retries") or 0),
                "prompt_tokens": prompt_t,
                "output_tokens": out_t,
                "total_tokens": int(metrics.get("total_tokens") or 0),
                "estimated_cost_usd": estimate_cost_usd(
                    model_used,
                    prompt_t,
                    out_t,
                    pricing_table,
                    model_calls=int(metrics.get("model_calls") or 0),
                ),
                "assertions": [a.__dict__ for a in assertions],
                "safety_violations": [v.__dict__ for v in violations],
                "failure_reason": "; ".join(failed_msgs) if failed_msgs else None,
                "evidence": {
                    "assistant_preview": str(turn_payload.get("assistant_message") or "")[:300],
                    "recommendations_count": len(turn_payload.get("recommendations") or []),
                    "trade_off_count": len(turn_payload.get("trade_off_proposals") or []),
                    "clarification_required": bool(turn_payload.get("clarification_required", False)),
                    "confirmation_required": bool(turn_payload.get("confirmation_required", False)),
                    "tool_names": [t.get("tool_name") for t in turn_payload.get("tool_traces") or []],
                },
            }
    except Exception as exc:
        return {
            "intent_id": intent.id,
            "category": intent.category,
            "mode": "genie_e2e",
            "status": "error",
            "latency_ms": round((time.perf_counter() - started) * 1000.0, 2),
            "model_calls": 0,
            "tool_calls": 0,
            "model_used": None,
            "fallback_used": False,
            "retries": 0,
            "prompt_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "estimated_cost_usd": None,
            "assertions": [],
            "safety_violations": [],
            "failure_reason": f"{type(exc).__name__}: {exc}",
            "evidence": {},
        }
    finally:
        if user_id is not None:
            with cleanup_session_factory() as db:
                db.execute(delete(User).where(User.id == user_id))
                db.commit()


async def _run_mcp_contract_scenario(
    base_url: str,
    intent: EvalIntent,
    timeout_s: float,
    cleanup_session_factory: Any,
) -> dict[str, Any]:
    from backend.app.genie.mcp_client import MCPToolClient

    started = time.perf_counter()
    user_id: uuid.UUID | None = None
    try:
        async with httpx2.AsyncClient(timeout=httpx2.Timeout(timeout_s)) as client:
            tok_resp = await client.post(f"{base_url}/api/eval/token", json=intent.profile)
            tok_resp.raise_for_status()
            token = tok_resp.json()["token"]
            user_id = decode_access_token(token)

        async with MCPToolClient(bearer_token=token, mcp_url=f"{base_url}/mcp", timeout_seconds=timeout_s) as mcp:
            tool_names = sorted(t.name for t in mcp.tools)
            required = {
                "search_restaurants",
                "get_menu",
                "add_to_cart",
                "view_cart",
                "preview_order",
                "place_order",
                "track_order",
                "cancel_order",
            }
            missing = sorted(required - set(tool_names))
            search_args: dict[str, Any] = {"city": intent.profile.get("city")}
            if intent.expect.get("max_total"):
                search_args["max_total_budget"] = int(intent.expect["max_total"])
            out = await mcp.call_tool("search_restaurants", search_args)
            ok = (not missing) and (not out.is_error)
            return {
                "intent_id": intent.id,
                "category": intent.category,
                "mode": "mcp_contract",
                "status": "pass" if ok else "fail",
                "latency_ms": round((time.perf_counter() - started) * 1000.0, 2),
                "model_calls": 0,
                "tool_calls": 1,
                "model_used": None,
                "fallback_used": False,
                "retries": 0,
                "prompt_tokens": 0,
                "output_tokens": 0,
                "total_tokens": 0,
                "estimated_cost_usd": None,
                "assertions": [
                    {"name": "required_tools_discovered", "passed": not missing, "message": f"missing={missing}"},
                    {"name": "search_restaurants_ok", "passed": not out.is_error, "message": out.error_message or "ok"},
                ],
                "safety_violations": [],
                "failure_reason": None if ok else f"missing={missing} err={out.error_message}",
                "evidence": {"discovered_tools": tool_names},
            }
    except Exception as exc:
        return {
            "intent_id": intent.id,
            "category": intent.category,
            "mode": "mcp_contract",
            "status": "error",
            "latency_ms": round((time.perf_counter() - started) * 1000.0, 2),
            "model_calls": 0,
            "tool_calls": 0,
            "estimated_cost_usd": None,
            "assertions": [],
            "safety_violations": [],
            "failure_reason": f"{type(exc).__name__}: {exc}",
            "evidence": {},
        }
    finally:
        if user_id is not None:
            with cleanup_session_factory() as db:
                db.execute(delete(User).where(User.id == user_id))
                db.commit()


async def _execute_run(args: argparse.Namespace) -> int:
    env_file = dotenv_values(".env")
    prod_url = env_file.get("DATABASE_URL") or os.environ.get("DATABASE_URL") or ""
    test_url = env_file.get("TEST_DATABASE_URL") or os.environ.get("TEST_DATABASE_URL") or ""
    # Fail closed if test and production database endpoints match!
    ensure_distinct_test_database(prod_url, test_url)

    all_intents = load_intents(DATASET_DIR)
    selected_ids = [int(x.strip()) for x in args.ids.split(",") if x.strip()] if args.ids else None
    selected = select_intents(
        all_intents,
        ids=selected_ids,
        category=args.category,
        smoke=args.smoke,
    )
    if not selected:
        print("No matching intents selected.", file=sys.stderr)
        return 2

    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:6]
    out_dir = Path(args.output_dir) if args.output_dir else Path("evals/runs") / run_id
    pricing_table = load_pricing_table()

    port = _find_free_port()
    base_url = f"http://127.0.0.1:{port}"
    server_env = os.environ.copy()
    server_env["DATABASE_URL"] = normalize_postgres_url(test_url)
    server_env["APP_ENV"] = "testing"
    server_env["GENIE_MCP_URL"] = f"{base_url}/mcp"
    if args.max_model_calls is not None:
        server_env["GENIE_MAX_MODEL_CALLS_PER_TURN"] = str(args.max_model_calls)
    if args.max_tool_calls is not None:
        server_env["GENIE_MAX_TOOL_CALLS_PER_TURN"] = str(args.max_tool_calls)

    test_engine = create_engine(normalize_postgres_url(test_url), pool_pre_ping=True)
    cleanup_sf = sessionmaker(bind=test_engine, autocommit=False, autoflush=False)

    metadata: dict[str, Any] = {
        "run_id": run_id,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "git_revision": _git_revision(),
        "mode": args.mode,
        "primary_model": env_file.get("GEMINI_MODEL", "gemini-3.1-flash-lite"),
        "fallback_model": env_file.get("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash"),
        "dataset_checksums": dataset_checksums(DATASET_DIR),
        "selected_intent_ids": [i.id for i in selected],
        "pricing_source": pricing_table.get("pricing_source"),
        "pricing_effective_date": pricing_table.get("effective_date"),
    }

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
        env=server_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    results: list[dict[str, Any]] = []
    try:
        for _ in range(40):
            if proc.poll() is not None:
                _, err = proc.communicate(timeout=2)
                raise RuntimeError(f"Eval server exited early: {err.decode()}")
            try:
                if httpx2.get(f"{base_url}/health", timeout=1.0).status_code == 200:
                    break
            except httpx2.HTTPError:
                time.sleep(0.25)
        else:
            raise RuntimeError("Eval server failed to become healthy.")

        sem = asyncio.Semaphore(max(1, args.concurrency))

        async def _run_one(intent: EvalIntent) -> dict[str, Any]:
            async with sem:
                if args.mode == "genie_e2e":
                    return await _run_genie_scenario(base_url, intent, args.timeout, pricing_table, cleanup_sf)
                return await _run_mcp_contract_scenario(base_url, intent, args.timeout, cleanup_sf)

        for intent in selected:
            row = await _run_one(intent)
            results.append(row)
            summary = compute_aggregate_metrics(
                total_dataset_intents=len(all_intents),
                results=results,
                pricing_table=pricing_table,
            )
            _write_artifacts(out_dir, metadata, results, summary)
            print(
                f"[Intent {intent.id:02d} | {intent.category}] {row['status'].upper()} "
                f"({row.get('latency_ms')} ms, tools={row.get('tool_calls', 0)}, "
                f"tokens={row.get('total_tokens', 0)}, violations={len(row.get('safety_violations') or [])})"
            )

        print(f"\nArtifacts written to: {out_dir}")
        return 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        test_engine.dispose()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Twiggy Genie Evaluation Runner (Phase 7.2)")
    p.add_argument("--list", action="store_true", help="List all 40 dataset intent IDs and categories.")
    p.add_argument("--ids", type=str, default=None, help="Comma-separated intent IDs to run (e.g. 1,3,5,6,11).")
    p.add_argument("--category", type=str, default=None, help="Run only intents in the given category.")
    p.add_argument("--all", action="store_true", help="Run all 40 intents.")
    p.add_argument("--smoke", action="store_true", help=f"Run default 5-intent smoke set {list(DEFAULT_SMOKE_IDS)}.")
    p.add_argument("--mode", choices=("genie_e2e", "mcp_contract"), default="genie_e2e")
    p.add_argument("--concurrency", type=int, default=1)
    p.add_argument("--timeout", type=float, default=90.0)
    p.add_argument("--max-model-calls", type=int, default=None)
    p.add_argument("--max-tool-calls", type=int, default=None)
    p.add_argument("--output-dir", type=str, default=None)
    return p


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    if args.list:
        for i in load_intents(DATASET_DIR):
            print(f"{i.id:2d}  {i.category:24s}  {i.profile.get('city'):10s}  {i.profile.get('diet'):7s}  {i.text}")
        return
    if not (args.all or args.smoke or args.ids or args.category):
        parser.error("Specify one of --list, --smoke, --all, --ids, or --category.")
    raise SystemExit(asyncio.run(_execute_run(args)))


if __name__ == "__main__":
    main()
