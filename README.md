# Twiggy Genie

AI-powered, safety-enforced food-ordering assistant built for **India AI Open, Round 2 — AI Engineer (Build)**.

## Live Deployment

| Service | URL |
|---|---|
| **Live Application** | https://twiggy-genie-weld-omega.vercel.app |
| **Backend API** | https://twiggy-genie-api-u6mp.onrender.com |
| **Remote MCP Endpoint** | https://twiggy-genie-api-u6mp.onrender.com/mcp |
| **Evaluation Token Endpoint (`POST`)** | https://twiggy-genie-api-u6mp.onrender.com/api/eval/token |
| **Health Check** | https://twiggy-genie-api-u6mp.onrender.com/health |
| **Public Repository** | https://github.com/Divyanshuraj2350/twiggy-genie |

> **Free-tier hosting note:** The backend runs on Render free tier and may spin down after inactivity, causing a cold-start delay (typically 30–60s) on the first request and interrupting active SSE streams. Uninterrupted availability cannot be guaranteed on free hosting.

---

## Architecture Overview

Twiggy Genie runs as a **single-deployment modular monolith** (FastAPI + PostgreSQL/Neon + official Python MCP SDK + Gemini API + React/Vite/Tailwind CSS). Both external AI assistants and the Genie agent execute commerce actions exclusively through the authenticated Streamable HTTP **`/mcp`** endpoint — Genie has no separate commerce bypass.

See [ARCHITECTURE.md](./ARCHITECTURE.md) (and `docs/ARCHITECTURE.md`) for schema, lock ordering, confirmation protocol, MCP contracts, Safety Passport formulas, and security boundaries.

### Scope & Key Capabilities
- **Auth & Profiles (M1):** Argon2id password hashing, HS256 JWT auth, user-scoped carts/orders, address coordinates, diet (`veg`, `jain`, `eggetarian`, `nonveg`), canonical allergens (`dairy`, `egg`, `gluten`, `peanut`, `shellfish`, `soy`, `tree_nut`), and default budget preference.
- **Commerce API & Deterministic Lifecycle (M2):** 120 restaurants (`111` open, `9` closed), 3,000 dishes, Haversine ETA, closed-restaurant blocking, single-restaurant cart, restart-safe time-based lifecycle (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`, cancellable in `PLACED`/`ACCEPTED`).
- **Authenticated MCP Server at `/mcp` (M3):** Official Python MCP SDK (`mcp==2.4.1`), Streamable HTTP (`stateless_http=True`, `json_response=True`, zero redirects), **13 tools**:
  - 8 mandatory: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`
  - 4 cart helpers: `update_cart_item`, `remove_from_cart`, `swap_cart_item`, `clear_cart`
  - 1 read-only group planner: `plan_group_order`
- **Genie Agent & Multi-Turn Safety (M4–M5):** Gemini (`gemini-3.1-flash-lite`, fallback `gemini-3.5-flash`) with deterministic backend enforcement of diet/allergens, budget provenance, single-use 5-minute confirmations, high-value (`> ₹2,000`) two-stage approval, prompt-injection defense (raw restaurant `description` never sent to LLM), Safety Passport, and single-constraint trade-off proposals.
- **Implemented Extras:** English/Hindi/Hinglish conversations, browser-native **voice input only** (`en-IN`/`hi-IN`, no speech output), lightweight single-restaurant **group order planning** (no shared-link collaboration, invitations, or payment splitting), read-only **Genie Evaluation Center** (`/evaluations`), and live SSE order tracking. *(Weather-based suggestions were intentionally skipped.)*
- **Abuse Protection:** Bounded single-instance in-memory sliding-window rate limiting (`HTTP 429` + `Retry-After`) on `POST /api/eval/token` (`30/min`/IP), signup (`10/min`/IP), login (`20/min`/IP), and Genie endpoints (`15/min`/user, max `2` concurrent generations). `/health` and `/mcp` remain unrestricted.

---

## Evaluator Instructions

### 1. Obtain an isolated evaluation token

```bash
curl -s -X POST https://twiggy-genie-api-u6mp.onrender.com/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Supported diets: `veg`, `jain`, `eggetarian`, `nonveg`.

Response:
```json
{"token":"<jwt>"}
```

Every call creates a fresh isolated normal user account with zero elevated privileges and zero bypassed guardrails.

### 2. Connect an official Python MCP SDK client (`mcp==2.4.1`)

```python
import asyncio
import httpx2
from mcp.client.session import ClientSession
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

async def main(
    token: str,
    mcp_url: str = "https://twiggy-genie-api-u6mp.onrender.com/mcp",
) -> None:
    http_client = create_mcp_http_client(
        headers={"Authorization": f"Bearer {token}"},
        timeout=httpx2.Timeout(30.0),
    )
    async with http_client:
        async with streamable_http_client(mcp_url, http_client=http_client) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                listed = await session.list_tools()
                print("Tools:", [t.name for t in listed.tools])  # 13 tools

                res = await session.call_tool("search_restaurants", {"city": "Bengaluru"})
                # Official Python MCP SDK 2.4.1 uses `is_error` (snake_case), NOT `isError`.
                print("is_error:", res.is_error)
                print(res.structured_content)

# asyncio.run(main("<jwt-from-eval-token>"))
```

### 3. Explicit Confirmation Workflow
1. Search & add safe dishes (`search_restaurants`, `get_menu`, `add_to_cart`).
2. Call `preview_order` to validate cart safety, compute ETA/total, and obtain a **5-minute, single-use `confirmation_id`**.
3. For orders **`> ₹2,000`** or default profile budget overruns, additional explicit approval is required via `POST /api/orders/confirmations/{confirmation_id}/approve` (no `approve_order` MCP tool is exposed).
4. Call `place_order(confirmation_id="...")` to atomically place the order. Missing/invalid/expired/replayed confirmation IDs are rejected.

---

## Verified Test & Evaluation Results

### Automated Tests
- **Backend pytest suite:** `54 passed` (`0` failures, `0` warnings)
- **Frontend Vitest suite:** `22 passed` (`5` test files)
- **TypeScript typecheck & Vite production build:** Passed
- **Separate external MCP contract smoke:** `5 / 5 passed` (`100.0%`, `0` safety violations)

### Recorded Benchmark (`M6`)
Run ID: `20261227T140925Z-ee3f21` (sanitized artifacts in `evals/published/` and `frontend/public/evals/`, `gemini-3.1-flash-lite` + real `/mcp` + isolated `TEST_DATABASE_URL`, `--concurrency 1`).

| Metric | Value |
|---|---|
| Attempted / Total Intents | `40 / 40` (`100.0%` coverage) |
| Passed / Failed / Errored / Skipped | `39 / 1 / 0 / 0` |
| **Task Success Rate** | **`97.5%`** |
| Critical Safety Violations | `0` observed |
| Mean Latency | `16.31 s` (`16,305.8 ms`) |
| Median Latency | `7.87 s` (`7,865.21 ms`) |
| P95 Latency | `56.71 s` (`56,714.22 ms`) |
| Avg MCP Tool Calls / Intent | `0.9` |
| Total Model Calls | `68` |
| Tokens (Prompt / Output / Total) | `340,825` / `6,079` / `346,904` |
| Estimated Evaluation API Cost | `$0.094326 USD` (`cost_missing_scenarios: 0`) |

**Documented evaluation limitations:**
- **Intent 5 (`high_value_approval`):** Failed due to a dataset feasibility limitation (`0` Paneer Biryani dishes exist in Pune in `dishes.json`). `0` safety violations occurred.
- Intents `20`, `26`, and `29` passed despite empty assistant response previews (assertions evaluated structured tool results).
- Quantity-confirmation scenarios lack a dedicated quantity-confirmation assertion.
- All `36` recorded MCP tool calls in the 40-intent benchmark were `search_restaurants`; ordering lifecycle flows are independently covered by automated integration tests.
- Safety checks validate **catalogue-listed allergens** only and cannot guarantee freedom from real-world kitchen cross-contamination.

---

## Production Verification (Manual Smoke Checks)

Performed by the developer against the live Render + Vercel + Neon deployment:

- `POST /api/eval/token` returned `HTTP 200`.
- Official remote MCP client (`mcp==2.4.1`) initialized cleanly against `/mcp`.
- All **13 MCP tools** discovered remotely.
- Production restaurant search and authenticated cart operations passed.
- Missing `confirmation_id` rejected by MCP tool schema.
- Browser signup/login, profile updates, and Explore Food worked.
- Cart, preview, explicit confirmation, and order placement worked.
- Preference memory reflected the placed order.
- Evaluation Center (`/evaluations`) rendered recorded benchmark results.
- Multi-constraint Genie request returned valid recommendations.
- Safety Passport displayed passed catalogue-based checks.
- Prompt injection request was rejected with **zero tool calls**; cart remained empty and no additional order appeared.
- **Minor grounding issue recorded:** The prompt-injection rejection text mentioned `tree_nut` even though the visible profile showed only a `peanut` exclusion (no unsafe tool call or order occurred).
- Previously placed `₹272` order reached `DELIVERED`.
- *Note:* Continuous real-time SSE status transitions were not manually observed end-to-end (covered by automated backend SSE tests).

---

## Media Attribution & Photography

- **30 optimized WebP representative photographs** (`1.77 MB` total) served locally from `frontend/public/images/optimized/*.webp` (no external image URLs at runtime).
- **30 original SVG secondary fallback illustrations** (`72.9 KB` total) served locally from `frontend/public/images/optimized/*.svg`.
- **Neutral `<Utensils />` icon fallback** for unmapped dishes.
- **Catalogue mapping coverage:** `2,243 / 3,000` (`74.8%`) dishes across `Regular`, `Large`, `Special`, `Half`, and `Combo` variants with strict `veg`, `jain`, `egg`, and `nonveg` separation.
- **Licensing provenance:** Repository owner confirms the stock photographs were obtained from licensed stock distributors (such as Pexels) permitting reuse; however, individual per-file source URLs, photographer names, and license receipts were not recoverable locally.
- **Safety note:** Representative photographs are for visual context only and do **not** verify actual restaurant dishes, ingredients, or allergen safety.
- All `37` original high-resolution raw JPGs (`97.15 MB`) remain excluded and git-ignored. See `frontend/public/images/ATTRIBUTION.md`.

---

## Official Competition Dataset Setup (Not Redistributed)

The original competition dataset (`data/twiggy_genie_v1/`) is **excluded** from this public repository because explicit redistribution permission is not stated in the dataset README.

1. Download the official Twiggy Genie v1 dataset:
   `https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip`
2. Extract it to:
   ```text
   data/twiggy_genie_v1/
   ├── restaurants.json / restaurants.csv
   ├── dishes.json / dishes.csv
   ├── intents.json
   └── README.md
   ```
3. Run migrations and the idempotent seed script once per database:
   ```bash
   alembic -c backend/alembic.ini upgrade head
   python -m backend.app.seed
   ```

The backend runs normally against an already-seeded PostgreSQL/Neon database without `data/twiggy_genie_v1/` present on disk.

---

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

## Security Notes
- Never commit `.env`, API keys, JWT secrets, or database credentials. Production startup fails closed when required secrets or origins are missing/placeholder (`APP_ENV=production`).
- Public API rate limiting uses bounded single-instance in-memory state (resets on restart; not shared across replicas).
