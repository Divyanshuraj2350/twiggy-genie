"""Live Gemini API smoke test (kept separate from deterministic pytest suite).

Run manually with:
    .venv/bin/python tests/smoke_phase5_gemini.py
"""

from __future__ import annotations

import asyncio
import json
import os
import socket
import subprocess
import sys
import time
import uuid

import httpx2
from sqlalchemy import delete

from backend.app.core.config import ensure_distinct_test_database, settings
from backend.app.core.database import SessionLocal
from backend.app.core.security import decode_access_token
from backend.app.genie import agent as genie_agent
from backend.app.genie.schemas import ConversationState
from backend.app.models.entities import GenieConversation, User


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


async def main() -> None:
    ensure_distinct_test_database(settings.database_url, settings.test_database_url or "")
    port = _find_free_port()
    base_url = f"http://127.0.0.1:{port}"
    env = os.environ.copy()
    env["DATABASE_URL"] = settings.sqlalchemy_test_database_url or ""
    env["APP_ENV"] = "testing"

    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    user_id: uuid.UUID | None = None
    try:
        for _ in range(40):
            try:
                if httpx2.get(f"{base_url}/health", timeout=1.0).status_code == 200:
                    break
            except httpx2.HTTPError:
                time.sleep(0.25)
        else:
            raise RuntimeError("Local test server failed to start.")

        r_tok = httpx2.post(
            f"{base_url}/api/eval/token",
            json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 450},
            timeout=10.0,
        )
        r_tok.raise_for_status()
        token = r_tok.json()["token"]
        user_id = decode_access_token(token)

        # Create DB session against TEST_DATABASE_URL explicitly
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        test_engine = create_engine(settings.sqlalchemy_test_database_url or "", pool_pre_ping=True)
        TestSession = sessionmaker(bind=test_engine, autocommit=False, autoflush=False)
        with TestSession() as db:
            user = db.get(User, user_id)
            assert user is not None
            conv = GenieConversation(
                user_id=user.id,
                title="Live Gemini Smoke Test",
                state_json=ConversationState().model_dump(mode="json"),
            )
            db.add(conv)
            db.commit()
            db.refresh(conv)

            turn = await genie_agent.run_genie_turn(
                db,
                user,
                token,
                conv.id,
                "Find me a spicy veg South Indian dish under ₹300 in Bengaluru using the search tool and summarize the top option.",
                mcp_url=f"{base_url}/mcp",
            )
            result = {
                "model_used": turn.metrics.model_used,
                "fallback_used": turn.metrics.fallback_used,
                "model_calls": turn.metrics.model_calls,
                "tool_calls": turn.metrics.tool_calls,
                "prompt_tokens": turn.metrics.prompt_tokens,
                "output_tokens": turn.metrics.output_tokens,
                "total_tokens": turn.metrics.total_tokens,
                "latency_ms": turn.metrics.latency_ms,
                "recommendations_count": len(turn.recommendations),
                "top_dish": turn.recommendations[0].dish_id if turn.recommendations else None,
                "tool_traces": [
                    {"tool": t.tool_name, "status": t.status, "latency_ms": t.latency_ms}
                    for t in turn.tool_traces
                ],
                "assistant_preview": turn.assistant_message[:300],
            }
            print(json.dumps(result, indent=2))
            assert turn.metrics.model_calls >= 2, "Expected multi-step function-call exchange"
            assert turn.metrics.tool_calls >= 1, "Expected at least one real MCP tool call"
            assert len(turn.recommendations) >= 1, "Expected at least one real recommendation"

            # Cleanup test user
            db.execute(delete(User).where(User.id == user_id))
            db.commit()
        test_engine.dispose()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
    print("LIVE GEMINI SMOKE TEST: PASS")


if __name__ == "__main__":
    asyncio.run(main())
