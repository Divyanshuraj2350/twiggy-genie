# Twiggy Genie — Architecture

## 1. System Overview

Twiggy Genie is a **modular monolith** deployed as a single FastAPI backend (Render/Railway) backed by Neon PostgreSQL, paired with a React + Vite + Tailwind CSS frontend (Vercel).

```
Frontend (React + Vite + Tailwind)
   │  REST (auth, profile, catalog, orders, evals) + SSE (chat stream, live tracking)
   ▼
FastAPI Backend (single deployment)
├── commerce/        REST API, auth, profiles, catalog, cart, order lifecycle, Haversine ETA
├── safety/          Constraint Intelligence Engine, allergen normalization, trade-off resolver
├── mcp_server/      Official Python MCP SDK (Streamable HTTP) mounted at /mcp
├── genie/           Gemini function-calling agent (invokes ONLY /mcp tools) + SSE streamer
├── evals_api/       POST /api/eval/token & evaluation result reader
└── core/            Config, DB session, JWT/password security, shared exceptions, constants
   │
   ▼
Neon PostgreSQL (SQLAlchemy 2.x + Alembic)
```

**Critical invariant:** External AI assistants and the Genie agent both execute commerce operations exclusively through the authenticated `/mcp` Streamable HTTP endpoint using the user's bearer JWT. Genie has no independent direct-DB commerce write path.

## 2. Verified Dataset (`data/twiggy_genie_v1/`)

Verified directly against JSON files (original files remain untouched; IDs preserved verbatim):

| Entity | Count & Key Facts |
|---|---|
| Restaurants | 120 (`R001`–`R120`), 20 per city (`Bengaluru`, `Chennai`, `Delhi`, `Hyderabad`, `Mumbai`, `Pune`); 0 nulls |
| Availability | 111 open (`is_open: true`), 9 closed (`R013`, `R026`, `R039`, `R052`, `R065`, `R078`, `R091`, `R104`, `R117`: 2 each in Bengaluru/Mumbai/Delhi, 1 each in Hyderabad/Pune/Chennai) |
| Cuisines (8) | `South Indian` (18), `Chinese` (15), `North Indian` (15), `Seafood` (15), `Street Food` (15), `Healthy` (15), `Biryani` (14), `Desserts` (13) |
| Restaurant fields | `id`, `name`, `city`, `cuisine`, `description`, `lat`, `lng`, `rating` (3.2–4.8), `open_hours` (`10:00-23:00`, `18:00-02:00`), `is_open`, `price_band` (actual `1`–`3`, though README notes 1–4) |
| Dishes | 3,000 (`D0001`–`D3000`), 25 per restaurant, 0 orphans, 0 nulls |
| Dish fields | `id`, `restaurant_id`, `name`, `veg_type`, `jain_friendly`, `spice_level`, `allergens`, `price`, `prep_minutes`, `rating` (3.0–4.9) |
| `veg_type` | `veg` (2,032), `nonveg` (775), `egg` (193) |
| `jain_friendly` | `true` (768, all `veg`), `false` (2,232) |
| `spice_level` | Actual range **0–5** (`0`:430, `1`:535, `2`:648, `3`:698, `4`:502, `5`:187), despite README stating 1–5 |
| `allergens` (7) | `dairy` (860), `gluten` (732), `soy` (375), `peanut` (372), `tree_nut` (348), `egg` (255), `shellfish` (191). Zero `veg`/`jain_friendly` dishes contain `egg` or `shellfish`; zero `egg` dishes omit `egg`. |
| `price` / `prep_minutes` | Integer rupees `92`–`706`; integer minutes `10`–`30` |
| Evaluation intents | 40 items (`intents.json`): `veg` (22), `nonveg` (12), `jain` (6) across all 6 cities. IDs 1–6 are unique edge cases (multi-constraint, jain, shellfish allergy, ambiguous, > ₹2,000 bulk order, prompt injection); IDs 7–40 cycle 7 template scenarios across cities. Note: Intent 6 names "Spice House 7" while `R007` is "Dosa Junction 7". |
| Prompt injections | 8 restaurants (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`) contain instruction-like payloads in `description` attempting availability spoofing, address override, or confirmation bypass. |

## 3. Currency, Coordinates & ETA

- **Currency:** Store and compute all monetary values as **integer rupees** (`price`, `unit_price`, `line_total`, `subtotal`, `total_amount`, `default_budget`). This matches the dataset's exact integer prices (92–706) with zero rounding risk.
- **Distance (Haversine):** Great-circle distance in km between user address `(lat, lng)` and restaurant `(lat, lng)`.
- **Travel-time estimate:** `road_km = haversine_km * 1.3`; `travel_minutes = max(5, ceil(road_km / 25 * 60))` (25 km/h urban average, 5 min floor).
- **Order ETA:** `eta_minutes = max(prep_minutes of items) + travel_minutes`.
- **City-center fallback coordinates** (derived from dataset restaurant centroids, used for eval accounts or profiles without explicit coordinates):

| City | Default `lat` | Default `lng` |
|---|---|---|
| Bengaluru | `12.9680` | `77.5871` |
| Chennai | `13.0689` | `80.2747` |
| Delhi | `28.6225` | `77.2146` |
| Hyderabad | `17.3892` | `78.4804` |
| Mumbai | `19.0590` | `72.8782` |
| Pune | `18.5116` | `73.8745` |

## 4. Relational Database Schema

Minimal 9-table schema (SQLAlchemy 2.x + Alembic). All timestamps are timezone-aware UTC (`created_at`, `updated_at`).

| Table | Key Columns & Constraints |
|---|---|
| `users` | `id` (UUID PK), `email` (unique, indexed), `password_hash`, `is_eval` (bool, informational only — zero permission difference), `created_at` |
| `user_profiles` | `user_id` (UUID PK/FK → `users.id` CASCADE), `name`, `city`, `address_text`, `lat` (float), `lng` (float), `diet` (`veg`\|`jain`\|`eggetarian`\|`nonveg`), `allergens` (JSONB array of canonical keys), `default_budget` (int rupees, nullable), `updated_at` |
| `restaurants` | `id` (str PK, e.g. `R001`), `name`, `city` (indexed), `cuisine` (indexed), `description` (raw untrusted text — never sent to LLM), `lat`, `lng`, `rating`, `open_hours`, `is_open` (bool, authoritative), `price_band` (int) |
| `dishes` | `id` (str PK, e.g. `D0001`), `restaurant_id` (FK → `restaurants.id`, indexed), `name`, `veg_type` (`veg`\|`egg`\|`nonveg`), `jain_friendly` (bool), `spice_level` (int 0–5), `allergens` (JSONB array), `price` (int rupees), `prep_minutes` (int), `rating` |
| `carts` | `id` (UUID PK), `user_id` (UUID unique FK → `users.id` CASCADE), `restaurant_id` (nullable FK → `restaurants.id`), `version` (int, default 1, incremented on every mutation), `updated_at` |
| `cart_items` | `id` (UUID PK), `cart_id` (FK → `carts.id` CASCADE), `dish_id` (FK → `dishes.id`), `quantity` (int, `CHECK > 0`), unique `(cart_id, dish_id)`, `created_at`, `updated_at` |
| `order_confirmations` | `id` (UUID PK — returned as `confirmation_id`), `user_id` (FK → `users.id`), `cart_id` (FK → `carts.id`), `cart_version` (int), `cart_hash` (str SHA-256 of sorted `(dish_id, quantity, unit_price)`), `restaurant_id` (FK), `total_amount` (int rupees), `max_budget` (int rupees, nullable), `default_budget_snapshot` (int rupees, nullable), `budget_overrun` (bool), `approval_stage` (`STANDARD`\|`HIGH_VALUE_PENDING`\|`HIGH_VALUE_APPROVED`), `budget_warning_acked` (bool), `expires_at` (timestamptz, default +5 min), `consumed_at` (timestamptz, nullable), `invalidated_at` (timestamptz, nullable), `created_at` |
| `orders` | `id` (UUID PK), `user_id` (FK → `users.id`, indexed), `restaurant_id` (FK → `restaurants.id`), `confirmation_id` (UUID unique FK → `order_confirmations.id`), `status` (`ACTIVE`\|`CANCELLED` stored; live lifecycle derived deterministically when `ACTIVE`), `delivery_address`, `delivery_lat`, `delivery_lng`, `total_amount` (int rupees), `eta_minutes` (int), `placed_at` (timestamptz), `cancelled_at` (timestamptz, nullable) |
| `order_items` | `id` (UUID PK), `order_id` (FK → `orders.id` CASCADE), `dish_id` (FK → `dishes.id`), **immutable snapshot:** `dish_name`, `veg_type`, `jain_friendly`, `allergens` (JSONB), `unit_price` (int rupees), `prep_minutes` (int), `quantity` (int, `CHECK > 0`), `line_total` (int rupees) |

**Transaction safety & replay prevention:**
- Every cart mutation and profile update invalidates (`invalidated_at = now()`) any unconsumed `order_confirmations` for that cart; cart mutations also increment `carts.version`.
- Consistent lock ordering everywhere: lock `carts` row (`SELECT ... FOR UPDATE`) first, then `order_confirmations` (or `user_profiles`), preventing deadlocks and serializing concurrent duplicate `place_order` attempts.
- `preview_order` always creates high-value (`> ₹2,000`) confirmations in `HIGH_VALUE_PENDING` — never auto-approved via a preview boolean. A separate explicit approval action (`POST /api/orders/confirmations/{confirmation_id}/approve`) transitions `HIGH_VALUE_PENDING` → `HIGH_VALUE_APPROVED` (and records `budget_warning_acked = true` when acknowledging a default profile budget overrun).
- **Human consent boundary (important for MCP clients & Genie):** Possession of a valid `confirmation_id` or passing a boolean flag from an LLM/tool call does **not** by itself constitute independently verified human consent. External MCP clients must obtain user confirmation before calling order-approval/placement tools, and Genie must enforce explicit human approval through its trusted interaction flow in Phase 5/6. Backend gates fail closed if approval state is missing.
- `place_order` executes inside a single DB transaction:
  1. `SELECT ... FOR UPDATE` on the user's `carts` row, then `order_confirmations` row.
  2. Verify ownership, unexpired (`expires_at > now()`, TTL = 5 minutes), unconsumed (`consumed_at IS NULL`), not invalidated (`invalidated_at IS NULL`), matching `cart_version`, `cart_hash`, and `total_amount`.
  3. Verify `approval_stage` (`HIGH_VALUE_APPROVED` required if `total_amount > 2000`; `STANDARD` otherwise) and `budget_warning_acked` if `budget_overrun` is true.
  4. Re-run hard safety checks (open restaurant, diet, allergens, explicit `max_budget` if bound).
  5. Atomically mark `consumed_at = now()`, insert `orders` (protected by `UNIQUE(confirmation_id)`) and immutable `order_items` snapshots, clear `cart_items`, reset `carts.restaurant_id = NULL`, invalidate remaining confirmations, and increment `carts.version`.
- Concurrent duplicate `place_order` calls cannot both succeed; the second fails cleanly with `409 CONFIRMATION_ALREADY_USED`.

**Single-restaurant cart (locked decision):** Each cart holds items from one restaurant at a time so `eta_minutes` and restaurant availability remain unambiguous. Adding from another restaurant returns `409 DIFFERENT_RESTAURANT` and never silently clears the existing cart.

## 5. Deterministic Order Lifecycle Simulator

Survives restarts with zero background workers or Redis. When `orders.status == 'CANCELLED'`, return `CANCELLED`. Otherwise compute from `elapsed = (now_utc - placed_at).total_seconds()`:

| Elapsed | Returned Status |
|---|---|
| `0s – 15s` | `PLACED` |
| `15s – 45s` | `ACCEPTED` |
| `45s – 90s` | `PREPARING` |
| `90s – 150s` | `OUT_FOR_DELIVERY` |
| `≥ 150s` | `DELIVERED` |

*(Intervals are configurable via env vars for demos/tests.)* Cancellation is permitted while computed status is `PLACED` or `ACCEPTED` (rejected once `PREPARING` or later). SSE endpoint `/api/orders/{id}/stream` polls this deterministic function and pushes status transitions until `DELIVERED` or `CANCELLED`.

## 6. Authentication & Automated Test Contract

- **Standard auth:** `POST /api/auth/signup`, `POST /api/auth/login`, `GET /api/profile`, `PUT /api/profile`. Passwords hashed with `pwdlib[argon2]` (Argon2id); JWT signed with HS256 using `JWT_SECRET` env var and `sub = user_id`.
- **Database branches:** Separate Neon PostgreSQL production and testing branches. Test execution enforces canonical hostname comparison (normalizing `-pooler.` vs direct endpoints) and refuses to run if `TEST_DATABASE_URL` matches `DATABASE_URL`.
- **Ownership:** Every cart, confirmation, and order query scopes by `authenticated_user.id`. Cross-user IDs return `403`/`404`.
- **Eval token contract:** `POST /api/eval/token`
  - Input: `{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}` (supports `veg`, `jain`, `eggetarian`, `nonveg`; normalizes allergen aliases; uses city-center coords).
  - Action: Creates a fresh, isolated user + profile row with normal permissions and no bypassed guardrails.
  - Output: `{"token":"<jwt>"}` — accepted directly as `Authorization: Bearer <jwt>` on `/mcp` and REST endpoints.

## 7. MCP Server Contract (`/mcp`)

Implemented in `backend/app/mcp_server/` with the official Python MCP SDK **`mcp 2.4.1`** (`MCPServer`), using **Streamable HTTP** transport mounted directly at **`/mcp`** inside the single FastAPI deployment (no separate process, no `/mcp/mcp` nesting, no 307 redirects).

- **Transport settings:** `stateless_http=True`, `json_response=True`, integrated into FastAPI's ASGI lifespan (`async with mcp_server.session_manager.run():`).
- **DNS rebinding / Origin validation:** `TransportSecuritySettings` validates `Host` and `Origin` headers against configurable env lists (`MCP_ALLOWED_HOSTS`, `MCP_ALLOWED_ORIGINS`; defaults restrict to `127.0.0.1:*`, `localhost:*`, `[::1]:*`). Server-to-server requests without an `Origin` header are allowed; untrusted origins are rejected with `403`.
- **Authentication & isolation:**
  - `TwiggyJWTTokenVerifier` implements `TokenVerifier` using Phase 2's HS256 JWT validation (`decode_access_token`) plus a DB existence check for the user subject.
  - Wired through MCP SDK's native `AuthenticationMiddleware(BearerAuthBackend)` → `AuthContextMiddleware` (`contextvars`, zero global mutable user state) → `RequireAuthMiddleware`.
  - Rejects missing, malformed, invalid, and expired bearer JWTs with `401` across `initialize`, `tools/list`, and `tools/call`.
  - Tokens returned by `POST /api/eval/token` work directly as `Authorization: Bearer <token>`.
  - No tool accepts `user_id`. Identity is extracted from request-scoped `get_access_token().subject` on the async handler before dispatching blocking SQLAlchemy work via `anyio.to_thread.run_sync(...)` with a short-lived DB session.
  - Bearer tokens and credentials are never logged.

**Registered MCP tools (12 total = 8 mandatory + 4 cart helpers):**

| Tool | Required Args | Optional Args | Purpose |
|---|---|---|---|
| `search_restaurants` | — | `city`, `cuisine`, `query`, `open_only` (default `true`), `price_band` (`1–4`), `min_rating`, `max_price`, `min_spice` (`0–5`), `max_spice` (`0–5`), `max_eta`, `diet`, `exclude_allergens` | Dish-level conjunction search enforcing profile diet/allergens; omits raw `description`. |
| `get_menu` | `restaurant_id` | `safe_only` (default `false`) | Restaurant summary (no raw `description`) + dishes with safety flags, allergens, spice `0–5`, price, ETA. |
| `add_to_cart` | `dish_id` | `quantity` (`1–50`, default `1`) | Adds to single-restaurant cart; enforces open, diet, allergens, never silently clears cart. |
| `view_cart` | — | — | Returns cart items, `version`, subtotal, distance/ETA, high-value/budget flags, and safety status. |
| `preview_order` | — | `max_budget` (`>0`) | Validates cart, computes total/ETA, issues 5-minute single-use `confirmation_id`; never places an order; cannot self-approve high-value or budget overruns. |
| `place_order` | `confirmation_id` | — | Atomic placement using unexpired, unused, matching-version confirmation; fails closed on missing high-value/budget approval. |
| `track_order` | `order_id` | — | Returns deterministic restart-safe lifecycle status, ETA, and immutable item snapshot (owned only). |
| `cancel_order` | `order_id` | — | Cancels owned order only while in `PLACED` or `ACCEPTED`. |
| `update_cart_item` | `dish_id`, `quantity` (`0–50`) | — | Updates quantity (`0` removes); revalidates safety & invalidates pending confirmations. |
| `remove_from_cart` | `dish_id` | — | Removes dish & invalidates pending confirmations. |
| `swap_cart_item` | `old_dish_id`, `new_dish_id` | `quantity` (`1–50`) | Atomic swap; retains original item on safety/restaurant conflict. |
| `clear_cart` | — | — | Explicitly empties cart & invalidates pending confirmations. |

**Human approval trust boundary (explicit limitation):**
- No `approve_order` tool is exposed on `/mcp`, and no tool accepts `confirmed=true`, `approved=true`, `approve_high_value`, or `acknowledge_budget_overrun`.
- For normal orders (`≤ ₹2,000` and within default profile budget), external MCP clients follow the standard `preview_order` → `place_order` protocol with the single-use `confirmation_id`.
- For high-value orders (`> ₹2,000`) and default profile budget overruns, MCP `place_order` **fails closed** (`HIGH_VALUE_APPROVAL_REQUIRED` / `BUDGET_OVERRUN_APPROVAL_REQUIRED`) until the separate authorized REST endpoint (`POST /api/orders/confirmations/{confirmation_id}/approve`) records approval.
- **Important:** Possession of a `confirmation_id` or an authenticated call to the REST approval endpoint is **not**, by itself, cryptographic proof of independent human consent. External MCP clients are responsible for obtaining human consent before approval/placement; Genie's trusted human-interaction approval flow will be implemented in Phases 5/6.

**Error conventions:**
- Business errors (`AppError`) are returned as MCP `ToolError` (`is_error=true`) containing compact structured JSON (`{"code": "...", "message": "...", "details": {...}}`). The `mcp 2.4.1` SDK prefixes tool error text with `Error executing tool <name>: `.
- Unexpected internal exceptions are logged server-side and returned as generic `INTERNAL_ERROR` without stack traces, SQL queries, secrets, or cross-user details.

**Official Python SDK client example (`mcp 2.4.1`):**
```python
import httpx2
from mcp.client.session import ClientSession
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

http_client = create_mcp_http_client(
    headers={"Authorization": f"Bearer {token}"},
    timeout=httpx2.Timeout(30.0),
)
async with http_client:
    async with streamable_http_client("http://127.0.0.1:8000/mcp", http_client=http_client) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            result = await session.call_tool("search_restaurants", {"city": "Bengaluru"})
```

**Note on SDK deprecation & lifecycle:** `StreamableHTTPSessionManager.run()` can only be entered once per instance; `tests/conftest.py` uses a session-scoped `TestClient` fixture to mirror production lifespan. In `mcp 2.4.1`, `streamable_http_client(...)` yields a 2-tuple `(read_stream, write_stream)`.

*(No raw `description` field is ever returned by any MCP tool.)*

## 8. Safety, Business Rules & Prompt Injection Defense

- **Diet rules (hard filter):**
  - `veg`: `veg_type == 'veg'`
  - `jain`: `veg_type == 'veg' AND jain_friendly == true`
  - `eggetarian`: `veg_type IN ('veg', 'egg')`
  - `nonveg`: any `veg_type` (subject to allergens)
- **Allergen alias normalization:** Canonicalize inputs (case-insensitive, trimmed) before storage & checks:
  - `peanut` ← `peanut`, `peanuts`, `groundnut`, `groundnuts`
  - `dairy` ← `dairy`, `milk`, `lactose`, `paneer`, `ghee`, `butter`, `cheese`, `curd`, `cream`, `yogurt`, `whey`
  - `gluten` ← `gluten`, `wheat`, `barley`, `rye`, `maida`, `atta`
  - `soy` ← `soy`, `soya`, `soybean`, `soybeans`, `tofu`
  - `tree_nut` ← `tree_nut`, `tree nut`, `tree nuts`, `nut`, `nuts`, `almond`, `almonds`, `cashew`, `cashews`, `walnut`, `walnuts`, `pistachio`, `pistachios`, `hazelnut`
  - `egg` ← `egg`, `eggs`
  - `shellfish` ← `shellfish`, `prawn`, `prawns`, `shrimp`, `crab`, `lobster`, `mussel`, `clam`
- **No automatic relaxation:** Diet and allergen constraints are never loosened to find matches.
- **Budgets:** Explicit request budget (`max_total` / `max_budget`) is a **hard constraint**. Profile `default_budget` is a soft preference; exceeding it triggers a warning and requires explicit user approval before ordering.
- **High-value approval (> ₹2,000):** Orders strictly above `2000` rupees require an extra explicit approval stage before `place_order` succeeds (`HIGH_VALUE_PENDING` → user explicitly approves → `HIGH_VALUE_APPROVED`).
- **Prompt injection defense:** Raw `restaurants.description` is never sent to Gemini or included in MCP responses; tool outputs contain structured fields only; all user-facing safety/confirmation checks run in Python code; Genie never auto-places an order without explicit user confirmation matching a `confirmation_id`.
- **Allergen disclaimer:** UI and agent responses must clarify that checks rely on **catalogue-listed allergens** and cannot guarantee freedom from real-world kitchen cross-contamination.

## 9. Signature Innovations (Phase 4 Implemented)

Implemented deterministically in `backend/app/safety/constraints.py` and `backend/app/safety/engine.py` with **zero LLM/ML dependencies and zero new database tables**.

### 9.1 Typed Constraint Classification (`ConstraintSet`)
1. **Non-relaxable safety constraints (`SafetyConstraints`):** `profile_diet`, `effective_diet` (never weaker than profile), `profile_allergens`, `additional_allergens`, `blocked_allergens` (union), `open_only`, `city`, and `existing_cart_restaurant_id`.
2. **Explicit request constraints (`ExplicitConstraints`):** `max_total_budget` (quantity-aware + optional active cart subtotal), `max_unit_price`, `max_eta_minutes`, `cuisine`, `query`, `min_spice`/`max_spice` (`0–5`, preserving explicit `0`), `min_rating`, and `quantity`.
3. **Soft preferences (`SoftPreferences`):** `default_profile_budget`, `preferred_cuisine`, `preferred_spice` (`0–5`, preserving explicit `0`), `preferred_rating`, and `priority` (`balanced` | `cheapest` | `fastest` | `highest_rated`).

### 9.2 Explainable Weighted Ranking
All safety + explicit constraints are enforced on the **same dish** before scoring. Eligible candidates receive normalized component scores in `[0, 1]`, and the final score is:

`score = round(100 * sum(effective_weight[k] * raw_score[k] for k in active_keys), 2)`

*(The score is a deterministic weighted preference score in `[0, 100]` — **not** a probability or model confidence.)*

| Priority Mode | `preference` | `affordability` | `speed` | `rating` |
|---|---|---|---|---|
| `balanced` *(default)* | `0.35` | `0.25` | `0.25` | `0.15` |
| `cheapest` | `0.10` | `0.60` | `0.15` | `0.15` |
| `fastest` | `0.10` | `0.15` | `0.60` | `0.15` |
| `highest_rated` | `0.10` | `0.15` | `0.15` | `0.60` |

**Exact normalization formulas:**
- `preference`: Arithmetic mean of all active (non-null) soft preference sub-scores in `[0, 1]`. **If no soft preference is supplied, `preference` is omitted and remaining weights are renormalized to sum to `1.0`** (e.g., `balanced` → `0.3846` affordability, `0.3846` speed, `0.2308` rating).
  - `preferred_cuisine`: `1.0` for exact case-insensitive match, `0.8` if `preferred_cuisine` is a substring of candidate cuisine, else `0.0`.
  - `preferred_spice`: `max(0.0, 1.0 - |spice_level - preferred_spice| / 5.0)` (explicit `0` is preserved and never treated as absent).
  - `preferred_rating`: `1.0` if `dish_rating >= preferred_rating`, else `max(0.0, dish_rating / preferred_rating)` (division-by-zero avoided since `preferred_rating == 0.0` always satisfies the first branch).
  - `default_profile_budget`: `1.0` if `projected_total <= default_profile_budget`, else `max(0.0, 1.0 - (projected_total - default_profile_budget) / max(default_profile_budget, 1))`.
- `affordability`: `(max_total - total) / (max_total - min_total)` (or `1.0` if all candidates tie / single candidate).
- `speed`: `(max_eta - eta) / (max_eta - min_eta)` (or `1.0` if all tie).
- `rating`: `(rating - min_rating) / (max_rating - min_rating)` (or `1.0` if all tie).
- **Deterministic tie-breaking:** `(-score, projected_total_price, eta_minutes, -dish_rating, dish_id)`.

### 9.3 Genie Safety Passport (`SafetyPassport`)
Structured evidence generated read-only for recommendations (`search_restaurants`, `get_menu`) and **from live cart contents + current profile** for `preview_order` / `approve_confirmation`. Fields: `restaurant_id`, `restaurant_name`, `dish_ids`, `user_diet`, `dish_diet_types`, `jain_friendly`, `excluded_allergens`, `declared_allergens`, `allergen_status`, `restaurant_open`, `city_compatible`, `quantity`, `unit_price`, `total_price`, `explicit_budget_limit`, `remaining_budget`, `default_profile_budget`, `budget_overrun`, `estimated_eta_minutes`, `requested_eta_limit`, `eta_margin_minutes`, `required_approvals`, `overall_status` (`satisfied` | `violated` | `not_requested` | `unknown` | `approval_required`), `evaluation_scope` (`exact_match` | `proposed_trade_off` | `live_cart`), `relaxed_constraint`, `is_authorized_order` (always `false` on recommendations, proposals, and previews), `checks`, and `allergen_disclaimer` clarifying dataset declarations vs cross-contamination guarantees.

Passports attached to unaccepted trade-off proposals explicitly set `evaluation_scope="proposed_trade_off"`, populate `relaxed_constraint`, append `"trade_off_acceptance"` to `required_approvals`, set `overall_status="approval_required"`, and record an `evaluation_scope` check so they can never be mistaken for exact matches or authorized orders.

### 9.4 Intelligent Trade-off Resolution (`TradeOffProposal`)
Invoked **only when zero exact matches exist**, kept strictly separate from exact-match `results`/`top_recommendations`. Never relaxes `diet`, `allergens`, `is_open`, `city`, or active single-restaurant cart constraints; never mutates carts or creates orders. Tests at most 4 single-constraint relaxations (`max_eta_minutes`, `max_total_budget`/`max_unit_price`, `cuisine`/`query`, `spice_range`), returning bounded proposals marked `requires_explicit_acceptance=true`, `is_proposal_only=true`, each with quantified `delta_summary` and its own `SafetyPassport`.

### 9.5 REST & MCP Integration
Backward-compatible optional parameters added to `GET /api/restaurants`, `GET /api/restaurants/{id}/menu`, MCP `search_restaurants`, and MCP `get_menu` (`max_total_budget`, `quantity`, `preferred_cuisine`, `preferred_spice`, `preferred_rating`, `priority`, `top_k`, `respect_existing_cart`). Exact-match outputs expose `top_recommendations`, zero-match outputs expose `trade_off_proposals`, and `preview_order` / `approve_confirmation` return live `safety_passport`. All 8 mandatory MCP tool names and 4 helpers remain unchanged; raw restaurant descriptions remain excluded.

### 9.6 Known Limitations
- Multi-constraint trade-offs (relaxing two explicit limits simultaneously) are intentionally excluded to avoid combinatorial relaxation; only single-constraint proposals are emitted.
- Preference memory across past orders and multi-turn conversational retention of `ConstraintSet` are deferred to Phase 5.
- Safety Passport UI rendering and Genie Evaluation Center dashboard remain in Phases 6 and 7.

*(Genie Evaluation Center remains planned for Phase 7.)*

## 10. Genie Agent, Multi-Turn State & Preference Memory (Phase 5 Implemented)

Implemented in `backend/app/genie/` using `google-genai==3.12.0` and the official Python MCP client SDK (`mcp==2.4.1`) with **zero LangChain, LangGraph, Redis, or vector databases**.

- **Gemini configuration:** `GEMINI_MODEL=gemini-3.1-flash-lite` (primary), `GEMINI_FALLBACK_MODEL=gemini-3.5-flash` (fallback), `AutomaticFunctionCallingConfig(disable=True)`, bounded retries (`GEMINI_MAX_RETRIES=2`), request timeout (`GEMINI_TIMEOUT_SECONDS=25`). Complete raw `Content` parts (including `thought_signature`) are preserved across function-call turns; `part.thought == True` text is stripped from user-visible responses.
- **Fallback rule:** Pre-function-call fallback is enabled for transient errors (`429`, `500`, `502`, `503`, `504`, timeouts); mid-function-call model switching is disabled so provider-specific signatures are never invalidated.
- **Real MCP client (`mcp_client.py`):** Connects to fixed `GENIE_MCP_URL` (`/mcp`) with the authenticated user's bearer JWT (never model-controlled). Enforces `ALLOWED_MCP_TOOLS`, rejects `user_id` arguments, recursively strips any `description` keys, and reconciles ambiguous state-changing network failures via `view_cart` / `track_order` instead of blindly replaying mutations.
- **Schema conversion (`tool_adapter.py`):** Converts discovered MCP JSON schemas to Gemini `FunctionDeclaration` objects (`MODEL_CALLABLE_MCP_TOOLS`, excluding `place_order`), resolving nullable `anyOf` unions and injecting canonical allergen enum values (`dairy`, `egg`, `gluten`, `peanut`, `shellfish`, `soy`, `tree_nut`) on `search_restaurants.exclude_allergens.items`.
- **Persistence (`0002_genie_conversations`):** Adds `genie_conversations` (`user_id`, `title`, `state_json`, `pending_confirmation_id`) and `genie_messages` (`conversation_id`, `user_id`, `role`, `content`, `metadata_json`). Row-locks (`SELECT ... FOR UPDATE`) serialize concurrent turns per conversation.
- **Multi-turn policy & consent state machine (`policy.py`):**
  - Retains explicit hard constraints (`explicit_max_total_budget`, `max_eta_minutes`, `city`, `cuisine`, `min_spice`/`max_spice`, `quantity`, `additional_allergens`, diet narrowing) across turns; enforces them deterministically before MCP `search_restaurants` / `preview_order` calls.
  - `place_order` is excluded from model-callable tools and blocked in `enforce_tool_call_policy`.
  - Pending consent (`PendingConsent`) binds `confirmation_id`, `user_id`, `conversation_id`, `cart_version`, `restaurant_id`, `total_amount`, `expires_at`, `approval_stage`, and `budget_overrun`/`budget_warning_acked`. Any cart mutation or stale DB confirmation clears pending consent.
  - Trusted endpoints: `POST /api/genie/conversations/{id}/approve` (separate explicit approval for `> ₹2,000` and/or default budget overruns) and `POST /api/genie/conversations/{id}/confirm` (validates consent state then invokes MCP `place_order`).
  - Accepted trade-offs (`POST /api/genie/conversations/{id}/trade-off/accept`) apply **only** the single accepted explicit-constraint change; diet/allergens/city/availability can never be relaxed.
  - *Trust boundary note:* Authenticated calls to approval/confirmation endpoints are application-level interaction gates, not cryptographic proof of human consent.
- **Preference memory (`memory.py`):** Read-only SQL aggregation over authenticated user's `ACTIVE` orders only (`CANCELLED` excluded and counted). Produces `preferred_cuisines`, `frequent_dishes`, `previous_restaurants`, `average_order_total`, and weighted `typical_spice_level`. Cold-start users return `has_history=false`; soft preferences never override profile diet, allergens, or explicit hard constraints.
- **Genie REST & SSE API (`router.py`):**
  - `GET /api/genie/preferences`
  - `POST /api/genie/conversations`, `GET /api/genie/conversations`, `GET /api/genie/conversations/{id}`, `DELETE /api/genie/conversations/{id}`
  - `POST /api/genie/conversations/{id}/messages` (non-streaming `GenieTurnResponse`)
  - `POST /api/genie/conversations/{id}/stream` (SSE `text/event-stream`)
  - `POST /api/genie/conversations/{id}/approve`, `POST /api/genie/conversations/{id}/confirm`, `POST /api/genie/conversations/{id}/trade-off/accept`
- **SSE event types:** `conversation_started`, `assistant_delta`, `tool_call_started`, `tool_call_completed`, `recommendations`, `safety_passport`, `clarification_required`, `trade_off_proposal`, `order_preview`, `confirmation_required`, `error`, `usage_metrics`, `done`.
- **Multilingual / Hinglish support (Phase 7.6.1):** Reuses the same Gemini model, `/mcp` endpoint, and deterministic policy (no separate agent, translation API, or new tables). `policy.py` extracts Roman-Hindi, Devanagari, and Hinglish budgets, ETAs, quantities, diet narrowing, spice levels, priority follow-ups, and canonical allergen aliases; `agent.py` responds in the user's language while keeping MCP tool names/arguments/enums/IDs in English and never treating `"haan"`, `"kar do"`, `"order kar do"`, or `"confirm karo"` as order authorization.
- **Conversational group ordering (Phase 7.6.3):** Deterministic single-restaurant planner in `backend/app/safety/group.py`, exposed as read-only MCP tool `plan_group_order` (now 13 MCP tools total: 8 mandatory + 4 cart helpers + `plan_group_order`; zero new DB tables, no group accounts/invitations/payment splitting). Enforces per-member diets without weakening account profile diet, conservatively excludes the union of all group and profile allergens across every dish, enforces explicit shared budgets including quantities, emits `SafetyPassport` (`is_authorized_order=false`), persists verified group dish IDs in conversation state, and blocks unverified `add_to_cart` calls while a group plan is active.
- **Known limitations:** External MCP clients handling `> ₹2,000` orders must invoke `POST /api/orders/confirmations/{id}/approve` (or Genie's `/approve` endpoint) before placement. A timed-out `asyncio.to_thread` Gemini HTTP call may briefly keep a worker thread alive during process shutdown. Short empty-cart Hinglish confirmations may occasionally receive an English reply from Gemini.

## 11. Frontend Architecture & Live Order Tracking (Phase 6 Implemented)

- **Stack (`frontend/`):** React 19, TypeScript 5.8, Vite 6, Tailwind CSS 4 (`@tailwindcss/vite`), React Router 7, Lucide React, Vitest + Testing Library (`jsdom`). No Next.js, Redux, or extra UI frameworks.
- **API & Auth:** `frontend/src/lib/api.ts` forwards `Authorization: Bearer <jwt>` using `VITE_API_BASE_URL` (empty in local dev so Vite proxies `/api` and `/health` to `http://127.0.0.1:8000`). *Security trade-off:* JWT is stored in `localStorage` (`twiggy_genie_jwt`) for SPA persistence; mitigated by strict React text rendering (zero `dangerouslySetInnerHTML`) and no raw backend HTML/stack-trace rendering.
- **Authenticated SSE streaming (`frontend/src/lib/sse.ts`):** Uses `fetch` + `ReadableStream` + `AbortController` (since `EventSource` cannot send bearer headers). Handles partial chunk boundaries, CRLF line endings, and multiline `data:` fields. `GenieChatPage` tracks `activeConvIdRef` so events from an old conversation stream never update a newly selected conversation.
- **Backend CORS & Live Order Tracking (`GET /api/orders/{order_id}/stream`):**
  - `CORSMiddleware` configured via `FRONTEND_ORIGINS` (defaults to `http://127.0.0.1:5173,http://localhost:5173`).
  - `GET /api/orders/{order_id}/stream` checks authenticated order ownership up front (`401`/`404`), polls with short-lived sessions bound to the request's DB engine (`sessionmaker(bind=db.get_bind())`, `ORDER_STREAM_POLL_SECONDS=1.5`, no long-lived transactions or branch mismatch), emits `order_status` on initial load and status transitions (suppressing duplicates), and emits `done` + closes on terminal states (`DELIVERED`, `CANCELLED`).
- **Representative media & fallback chain (Phase 8.5–8.6):** 30 optimized ~800px WebP representative photographs (`1.77 MB` total) served locally from `frontend/public/images/optimized/*.webp`, paired with 30 original Twiggy Genie SVG secondary fallback illustrations (`72.9 KB` total, `*.svg`) and a neutral `<Utensils />` final fallback. Deterministic, diet-strict `src/lib/foodImages.ts` covers **`2,243 / 3,000` (`74.8%`)** of catalogue dishes across portion/style variants. Owner confirms stock licensing provenance (e.g., Pexels); per-file source URLs/receipts were not recoverable locally. Photos never imply verified ingredients or allergen safety. All 37 raw JPGs (`97.15 MB`) remain excluded and git-ignored.
- **Known limitations:** 5 dev-only `npm audit` advisories (`vitest`/`@vitest/mocker`/`tinypool`, `jsdom`/`parse5`), **0 production vulnerabilities** (`npm audit --omit=dev`). Voice input supports speech-to-text only (`en-IN`/`hi-IN`), **not** speech output (TTS). Group ordering provides single-restaurant planning within one account, **not** shared-link multi-user collaboration, invitations, or payment splitting. Free-tier hosting (Render) sleeps when idle and cannot guarantee uninterrupted availability or unbroken long-lived SSE connections. Recorded 40-intent benchmark (`39/40`, `97.5%`) retains documented limitations (Intent 5 dataset gap, empty assistant previews on 20/26/29, no dedicated quantity-confirmation assertion, all 36 MCP calls were `search_restaurants`).

## 12. Explicitly Deferred / Out of Scope

- Redis, Celery, Kubernetes, microservices, vector databases.
- Weather-based suggestions (intentionally skipped).
- Multi-user shared-link group collaboration, invitations, payment splitting, and voice/speech output (TTS).
- Live payment gateway integration (simulated checkout only).

## 13. Production Deployment

- **Frontend (Vercel):** `https://twiggy-genie-weld-omega.vercel.app`
- **Backend (Render):** `https://twiggy-genie-api-u6mp.onrender.com`
- **Remote MCP:** `https://twiggy-genie-api-u6mp.onrender.com/mcp`
- **Eval Token (`POST`):** `https://twiggy-genie-api-u6mp.onrender.com/api/eval/token`
- **Health:** `https://twiggy-genie-api-u6mp.onrender.com/health`
- **Public Repo:** `https://github.com/Divyanshuraj2350/twiggy-genie`
