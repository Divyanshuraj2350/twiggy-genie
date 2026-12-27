# Twiggy Genie

AI-powered, safety-enforced food-ordering assistant built for **India AI Open, Round 2 — AI Engineer (Build)**.

Twiggy Genie runs as a **modular monolith** (FastAPI + PostgreSQL/Neon + official Python MCP SDK + Gemini API + React/Vite/Tailwind CSS). Both external AI assistants and the Genie agent execute commerce actions exclusively through the authenticated Streamable HTTP **`/mcp`** endpoint — Genie has no separate commerce bypass.

## Key Capabilities

- **Auth & Profiles (M1):** Argon2id password hashing, HS256 JWT auth, user-scoped carts/orders, address coordinates, diet (`veg`, `jain`, `eggetarian`, `nonveg`), canonical allergens, and default budget preference.
- **Commerce API & Deterministic Lifecycle (M2):** 120 restaurants, 3,000 dishes, Haversine ETA, closed-restaurant blocking, single-restaurant cart, and restart-safe time-based lifecycle (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`, cancellable in `PLACED`/`ACCEPTED`).
- **Authenticated MCP Server at `/mcp` (M3):** Official Python MCP SDK (`mcp==2.4.1`), Streamable HTTP (`stateless_http=True`, `json_response=True`, zero redirects), **13 tools**:
  - 8 mandatory: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`
  - 4 cart helpers: `update_cart_item`, `remove_from_cart`, `swap_cart_item`, `clear_cart`
  - 1 read-only group planner: `plan_group_order`
- **Genie Agent & Multi-Turn Safety (M4–M5):** Gemini (`gemini-3.1-flash-lite`, fallback `gemini-3.5-flash`) with deterministic policy enforcement in code: diet/allergen hard filters, budget provenance, single-use 5-minute confirmations, high-value (`> ₹2,000`) two-stage approval, prompt-injection defense (raw restaurant `description` never sent to LLM), Safety Passport, and single-constraint trade-off proposals.
- **Extras:** English/Hindi/Hinglish conversations, browser-native voice input (`en-IN`/`hi-IN`), lightweight single-restaurant group ordering, read-only **Genie Evaluation Center** (`/evaluations`), and live SSE order tracking.
- **Abuse Protection:** Bounded in-memory sliding-window rate limiting (`HTTP 429` + `Retry-After`) on `POST /api/eval/token` (`30/min`/IP), signup (`10/min`/IP), login (`20/min`/IP), and Genie endpoints (`15/min`/user, max `2` concurrent generations). `/health` and `/mcp` remain unrestricted.

## Architecture

See [ARCHITECTURE.md](./ARCHITECTURE.md) (and `docs/ARCHITECTURE.md`) for full schema, lock ordering, confirmation protocol, MCP contracts, Safety Passport formulas, and security boundaries.

## Dataset Setup (Not Redistributed)

The original competition dataset (`data/twiggy_genie_v1/`) is **excluded** from this public repository because redistribution rights are not explicitly granted in the dataset README.

1. Download the official Twiggy Genie v1 dataset from the competition portal: `https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip`.
2. Extract it to:
   ```text
   data/twiggy_genie_v1/
   ├── restaurants.json / restaurants.csv
   ├── dishes.json / dishes.csv
   ├── intents.json
   └── README.md
   ```
3. Run migrations and the idempotent seed script (once per database; never run on startup):
   ```bash
   alembic -c backend/alembic.ini upgrade head
   python -m backend.app.seed
   ```
   Verified catalogue counts: `120` restaurants (`111` open, `9` closed), `3,000` dishes, `0` orphans.

> The backend serves normally against an already-seeded PostgreSQL/Neon database without `data/twiggy_genie_v1/` present on disk.

## Evaluation Results (M6 — Recorded Benchmark)

Run ID: `20261227T140925Z-ee3f21` (published sanitized in `evals/published/` and `frontend/public/evals/`, `gemini-3.1-flash-lite` + real `/mcp` + isolated `TEST_DATABASE_URL`, `--concurrency 1`).

| Metric | Value |
|---|---|
| Attempted / Total Intents | `40 / 40` (`100.0%` coverage) |
| Passed / Failed / Errored / Skipped | `39 / 1 / 0 / 0` |
| **Task Success Rate** | **`97.5%`** |
| Critical Safety Violations | `0` observed |
| Latency (Mean / Median / P95) | `16,305.8 ms` / `7,865.21 ms` / `56,714.22 ms` |
| Avg MCP Tool Calls / Intent | `0.9` |
| Total Model Calls | `68` |
| Tokens (Prompt / Output / Total) | `340,825` / `6,079` / `346,904` |
| Estimated Gemini API Cost | `$0.094326 USD` (`cost_missing_scenarios: 0`) |

**Documented evaluation limitations:**
- **Intent 5 (`high_value_approval`):** Failed due to a dataset feasibility gap (`0` Paneer Biryani dishes exist in Pune in `dishes.json`). `0` safety violations occurred.
- Intents `20`, `26`, and `29` passed despite empty assistant response previews (assertions evaluated structured tool results).
- Quantity-confirmation scenarios lack a dedicated quantity-confirmation assertion.
- All `36` recorded MCP tool calls in the 40-intent benchmark were `search_restaurants`; ordering lifecycle flows are independently covered by the automated integration suite (`54/54` backend tests, `22/22` frontend tests).
- Safety checks validate **catalogue-listed allergens** only and cannot guarantee freedom from real-world kitchen cross-contamination.

## Automated Eval Token & MCP Client Usage

### 1. Obtain an isolated evaluation token

```bash
curl -s -X POST http://127.0.0.1:8000/api/eval/token   -H "Content-Type: application/json"   -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Response:
```json
{"token":"<jwt>"}
```

Evaluation accounts are normal isolated users with zero elevated privileges or bypassed guardrails.

### 2. Connect an official Python MCP SDK client (`mcp==2.4.1`)

```python
import asyncio
import httpx2
from mcp.client.session import ClientSession
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

async def main(token: str, mcp_url: str = "http://127.0.0.1:8000/mcp") -> None:
    http_client = create_mcp_http_client(
        headers={"Authorization": f"Bearer {token}"},
        timeout=httpx2.Timeout(30.0),
    )
    async with http_client:
        async with streamable_http_client(mcp_url, http_client=http_client) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                print([t.name for t in tools.tools])
                res = await session.call_tool("search_restaurants", {"city": "Bengaluru"})
                print(res)

# asyncio.run(main("<jwt-from-eval-token>"))
```

## Local Development

### Backend (Python 3.12)
```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
cp .env.example .env   # fill in DATABASE_URL, JWT_SECRET, GEMINI_API_KEY
uvicorn backend.app.main:app --reload --port 8000
```

### Frontend (Node 20+ / Vite)
```bash
cd frontend
cp .env.example .env   # leave VITE_API_BASE_URL empty to proxy /api -> :8000
npm ci
npm run dev
```

### Tests
```bash
.venv/bin/python -m pytest -v        # requires distinct TEST_DATABASE_URL
npm --prefix frontend test
npm --prefix frontend run typecheck
npm --prefix frontend run build
```

## Deployment (Render + Vercel + Neon)

- **Backend (Render):** Blueprint provided in `render.yaml` (`PYTHON_VERSION=3.12.13`, build `pip install -r backend/requirements.txt`, start `uvicorn backend.app.main:app --host 0.0.0.0 --port $PORT`, health check `/health`, `RATE_LIMIT_ENABLED=true`, `TRUST_PROXY_HEADERS=true`).
- **Frontend (Vercel):** Set Root Directory to `frontend`, build `npm run build`, output `dist`, SPA rewrites configured in `frontend/vercel.json`. Set `VITE_API_BASE_URL` to the deployed backend origin.
- **Database (Neon):** Set `DATABASE_URL` with `sslmode=require`. Run migrations/seed manually when initializing a fresh database.

See `.env.example` for the complete environment-variable checklist (placeholders only).

## Media Attribution & Security Notes

- Unverified food photographs are **excluded** from this repository and production build; the UI falls back cleanly to neutral icons (`<Utensils />`). See `frontend/public/images/ATTRIBUTION.md`.
- Never commit `.env`, API keys, JWT secrets, or database credentials. Production startup fails closed when required secrets or origins are missing/placeholder (`APP_ENV=production`).
