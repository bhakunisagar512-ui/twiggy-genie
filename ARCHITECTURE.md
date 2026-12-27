# Twiggy Genie — Architecture

```
 Browser (React) ──REST──────────────┐
      │ SSE /api/chat/stream         ▼
      ▼                      ┌──────────────────┐        ┌───────────────┐
 Genie agent loop ──MCP/HTTP─►  /mcp  (8 tools)  ├──────► commerce       │──► PostgreSQL
 (Claude tool use,   user's  │  bearer-auth     │        │ services      │    (SQLite locally)
  code-level gates)  JWT     └──────────────────┘        │ (single       │
                                      ▲                  │  source of    │
 Claude Desktop / ChatGPT / Cursor ───┘  same endpoint    │  truth)       │
                                                         └───────────────┘
```

```mermaid
flowchart LR
  subgraph Clients
    UI[React UI<br/>chat, orders, profile]
    EXT[Claude Desktop / Cursor / Inspector]
  end
  UI -- REST + Bearer JWT --> API[FastAPI REST]
  UI -- SSE chat --> API
  UI -- SSE order events --> API
  API --> AG[Genie agent loop<br/>claude-haiku-5-5]
  AG -- MCP over HTTP, user's JWT --> MCP[/mcp 8 tools<br/>MCPGate bearer auth/]
  EXT -- MCP Streamable HTTP --> MCP
  API --> SVC[Commerce services<br/>guardrails, cart, orders, preferences, live]
  MCP --> SVC
  SIM[Simulator task<br/>expire / accept / advance] --> SVC
  SVC --> DB[(PostgreSQL / Neon<br/>SQLite locally)]
  AG -.-> LLM[(Anthropic API)]
  API -.-> DG[(Deepgram STT/TTS)]
```

## Components
| Component | Where | Responsibility |
|---|---|---|
| Commerce services | `backend/app/services/` | **All** business rules: guardrails, search, ETA, cart, confirmation, orders. REST and MCP are thin adapters over these functions. |
| REST API | `app/api/routes.py` | Auth, profile, catalogue, cart, orders, chat (SSE), conversations. |
| MCP server | `app/mcp/server.py` | Official Python SDK `FastMCP`, Streamable HTTP, stateless, 8 typed tools (`outputSchema` from Pydantic models in `schemas/mcp_out.py`). Mounted at `/mcp` by `MCPGate` in `main.py`. |
| Genie agent | `app/agent/` | Claude tool-calling loop. Connects to `/mcp` **as an MCP client with the user's own bearer token**, so Genie and external assistants use identical tools. No agent-only commerce functions exist. |
| Simulator | `app/simulator/` + `orders.advance/expire/accept` | asyncio task that reconciles expired cancellation windows, plays the simulated restaurant (explicit `accept` after `SIM_ACCEPT_SECONDS`) and advances later stages; reads (`track_order`, `cancel_order`, notification polls) also reconcile lazily, so correctness never depends on the background task. |
| Frontend | `frontend/` | React/Vite/Tailwind/shadcn-style UI; consumes REST + SSE only (chat stream and order-event stream). |

## Authentication & user isolation
* Passwords: bcrypt. Sessions: HS256 JWT (`sub` = user id, `exp`). The **same JWT** authorises REST and `/mcp`.
* `MCPGate` rejects `/mcp` requests without a valid token (401) *before* the MCP layer; each tool then re-resolves the user from the request's `Authorization` header (`_run` in `mcp/server.py`). There is no global "current user" state, and the server is stateless, so concurrent users cannot bleed into each other.
* Every cart/order/conversation query is filtered by `user_id`; foreign order ids return 404 and foreign confirmation ids return the same error as unknown ones (no existence oracle).
* `POST /api/eval/token` creates a **fresh user** per call (random email/password, supplied diet/allergens/city/budget) and returns a normal JWT. Disable with `ENABLE_EVAL_TOKEN=false`.

## Two-step order confirmation (why it lives in the backend)
1. `preview_order` re-validates the cart (open restaurant, diet, allergens, budget), computes `cart_hash = sha256(user, restaurant, sorted(dish, qty, unit_price), fee, total)`, supersedes the user's earlier unused confirmations and stores a row in `confirmations`: random `cf_<192-bit>` id, `user_id`, `cart_hash`, `total`, `expires_at` (TTL `CONFIRMATION_TTL_SECONDS`), `used_at`.
2. `place_order(confirmation_id)` checks, in order: exists *and* belongs to caller → not used → not superseded → not expired → high-value acknowledgement (> ₹2000) → **re-validates the live cart** and recomputes the hash/total → atomically consumes with
   `UPDATE confirmations SET used_at=:now WHERE id=:id AND user_id=:u AND used_at IS NULL AND superseded_at IS NULL AND expires_at>:now` and requires `rowcount == 1`. Order creation, cart clearing and consumption are one transaction; any failure rolls everything back. Only one of N concurrent callers can win (tested with 6 threads).
* Any cart mutation or profile change supersedes outstanding confirmations (`cart._touch`).

A prompt cannot be a security boundary: the model can be jailbroken by menu text, a user paste, or a bug. A random UUID in the prompt proves nothing. So the *server* holds the state that makes an order legal — a single-use, user-bound, expiring, cart-bound token — and `place_order` is simply impossible to satisfy without a prior `preview_order` for the identical cart. The prompt only makes the model *behave well*; the backend makes misbehaviour harmless.

The agent loop adds a second, non-LLM gate (`agent/gates.py`) for the part the backend cannot know — *whether the human actually said yes*: `place_order` is refused unless (a) its confirmation was previewed in an **earlier turn**, and (b) the user's latest message matches a strict affirmative pattern (rejects "looks good", "yes but…", questions). High-value orders require a further separate turn before `acknowledge_high_value=true` is allowed.

## Guardrail architecture
`services/guardrails.check_dish(diet, allergens, dish)` is the only implementation. It runs at: menu/search filtering (unsafe dishes are hidden and counted), `add_to_cart`, `preview_order`, and `place_order`.
* veg → `veg_type=='veg'`; jain → `veg` **and** `jain_friendly`; eggetarian → not `nonveg`; nonveg → all. Name keywords (chicken, egg…) are a second line of defence for dietary contradictions.
* Allergens: profile values are normalised (`peanuts`→`peanut`…); blocked if the dish's structured `allergens` list contains it, if `veg_type=='egg'` and the user avoids egg, or if the dish name matches an allergen keyword. **Fail-safe:** missing allergen metadata (`None`) or an allergen outside the dataset vocabulary ⇒ dish is *blocked*, not assumed safe.
* Budget: effective budget = explicit `budget` passed with `add_to_cart` (user-stated) else profile default; checked on add, preview and place (total incl. delivery). > ₹2000 needs a second explicit confirmation.
* Prompt injection: `services/sanitize.py` strips instruction-like sentences from restaurant text before *any* consumer (REST, MCP, agent) sees it and flags it (`description_flagged`). Structurally, there is no tool or parameter that can change the delivery address, diet or allergens, and placing an order needs a confirmation id the injected text cannot mint. The system prompt additionally labels all tool data untrusted.

## Agent execution loop (`agent/loop.py`)
`stream_chat` → load conversation → open MCP session with the user's token → loop (≤ `AGENT_MAX_ITERATIONS`): stream Claude response (text deltas → SSE) → for each `tool_use`: code gate → `session.call_tool` → emit `tool_start`/`tool_end` → append `tool_result` (compact JSON, errors flagged `is_error`) → continue until no tool calls. Tool failures are returned to the model, never raised. Token economy: deterministic filtering happens in SQL/Python before the LLM sees anything (the model sees ≤ 6 restaurants × 3 dishes), tool schemas are cached, the last `AGENT_HISTORY_FULL_TURNS` turns keep full tool exchanges while older turns collapse to text, prompt caching is enabled on system/tools, and `max_tokens` is capped. Usage (input/output/cache tokens) is returned in the `done` event and aggregated by the evaluation.

## Data model
`users 1─* addresses`, `users 1─1 carts 1─* cart_items *─1 dishes *─1 restaurants`, `users 1─* confirmations 1─1 orders 1─* order_items`, `orders *─1 restaurants`, `users 1─* conversations 1─* messages`, `users 1─* notifications *─1 orders` (unique `(order_id, status)`), `users 1─* favorites` (restaurant xor dish), `users 1─1 user_preferences` (Alembic `0004`; `learned` JSON snapshot, `explicit` JSON likes/dislikes, `reset_at`; cascade on user delete). 14 tables, migrations `0001`–`0004`. Constraints: diet CHECK, unique `(cart_id, dish_id)`, quantity CHECK 1–50, `orders.confirmation_id` UNIQUE (one order per confirmation, enforced by the database too). Added in `0002`: `users.language`, `notifications` (unique per order+status), `favorites` (exactly one of restaurant/dish per row, unique per user). Alembic migration `0001` creates the rest; `scripts/seed.py` loads the dataset idempotently and verifies 120/3000/0 orphans.

## ETA
`ETA = prep_minutes + ceil(haversine_km / COURIER_SPEED_KMPH × 60 + HANDOFF_MINUTES)` (defaults 30 km/h, 3 min). Delivery location = the user's default address (city centre for eval users). Cart ETA uses the slowest item's prep time.

## Order lifecycle
`PLACED → [AWAITING_ACCEPTANCE] → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`, plus `CANCELLED`. This is the brief's lifecycle with one extra waiting state: after the cancellation window the order sits in `AWAITING_ACCEPTANCE` until the explicit *restaurant acceptance event* (`orders.accept()`) moves it to `ACCEPTED`; one simulator step later it becomes `PREPARING`. (Orders created before migration `0003` keep the legacy timer flow `PLACED → ACCEPTED → PREPARING → …`.)
* **Cancellation window.** `orders.cancellation_deadline` (timestamptz, placement time + `CANCEL_WINDOW_SECONDS`, default 180) is persisted at placement and is the only authority; the UI derives its countdown from `cancellation_deadline − server_time`, never from a client timer. `cancel` is one conditional `UPDATE … WHERE status='PLACED' AND cancellation_deadline > now`, so it is refused at/after the deadline even if the status has not been reconciled (`CANCELLATION_WINDOW_EXPIRED`), and after acceptance (`ORDER_ALREADY_ACCEPTED`). REST and MCP `cancel_order` share this one service.
* **Expiry** is reconciled lazily (every order read/cancel/accept and notification poll) and by the simulator loop with a conditional `PLACED → AWAITING_ACCEPTANCE` update. It never starts preparation.
* **Acceptance.** `orders.accept()` does a conditional `AWAITING_ACCEPTANCE → ACCEPTED`, sets `accepted_at`, is idempotent (no duplicate history/notification), and refuses cancelled orders and orders still inside the window. In the simulated environment it is invoked by the simulator `SIM_ACCEPT_SECONDS` (default 15) after the window closes, or via `POST /api/internal/orders/{id}/accept` which needs `X-Internal-Token` = `INTERNAL_API_TOKEN` (404 when unset; unset in production). There is no real restaurant integration.
* Later stages advance one step per `SIM_STEP_SECONDS`. Notifications are written exactly at each real transition, unique per `(order, status)`. Closed restaurants are rejected at add, preview and place.

## Voice, notifications, favorites, recommendations
All are thin REST adapters over `services/` and add **no MCP tools** (the 8-tool contract is unchanged). Voice is backend-mediated (`services/voice.py`): the Deepgram key stays server-side, STT/TTS provider errors are mapped to our own error codes (no provider detail leaks), and a transcript re-enters the normal `stream_chat` path, so every gate (preview in an earlier turn + strict affirmative, incl. Hindi) still applies. Recommendations and favorites reach the agent only as a compact per-user context line; the agent acts on them through the existing `add_to_cart` → `preview_order` tools.

## G2 — Preference memory flow
`orders.place` / `orders.cancel` → `preferences.refresh_safely` (never breaks an order) recomputes the whole `learned` snapshot from the user's **non-cancelled** orders since `reset_at` (recency half-life 30 days; one order = "emerging", ≥2 "established"), so repeated events cannot inflate counts. `GET /api/preferences` also refreshes. `runner._context_extra` adds one compact line (established cuisines/restaurants/dishes, typical spend, likes, **dislikes**) to the agent context; prompt rule 9 states these are hints that never override the request, diet, allergens or budget. `preferences.suggest` builds orderable-now ideas with a reason, but only from open restaurants, through `guardrails.check_dish`, the budget (dish + delivery fee) and dislikes. "Your usual" in `recommendations` also drops disliked dishes. Reset clears explicit lists and moves `reset_at`; orders are untouched. Trade-off: deterministic and explainable instead of embeddings; dislikes are enforced in code only on suggestions/usual, while free-form agent orders rely on the prompt because the MCP tools were deliberately left unchanged.

## G3 — Live tracking (SSE) flow
```mermaid
sequenceDiagram
  participant C as Browser (fetch stream)
  participant S as /api/orders/events
  participant D as DB (orders + notifications)
  C->>S: GET (Bearer, Last-Event-ID?)
  S->>D: reconcile active orders (orders.advance, idempotent)
  S-->>C: replay status events with id > Last-Event-ID
  S-->>C: snapshot (id = latest notification id)
  loop every 1 s
    S->>D: notifications WHERE user_id AND id > cursor
    S-->>C: status event (id, order view incl. cancellation_deadline)
  end
  Note over S,C: ping every 15 s; reconnect hint after 5 min; end on DELIVERED/CANCELLED (single-order stream)
```
The event log **is** the existing `notifications` table (written in the same transaction as each real transition, unique per `(order, status)`), so there is one source of truth, multi-worker safety without Redis, and replay by id. Each user is limited to 8 concurrent streams per worker; the server releases the slot in a `finally`. The client (`useLiveOrders`) dedups by id, resumes with `Last-Event-ID` and 1–15 s backoff, aborts on unmount, and the Orders page falls back to 4 s polling whenever the stream is down. Auth uses the Bearer header (hence `fetch`, not `EventSource`). Limits: DB polling every second per stream (cheap at this scale, not at thousands of users); database sequence ids can in theory commit out of order under heavy concurrency, which the per-connect snapshot repairs.

## Important trade-offs
* **Backend-enforced confirmation** instead of trusting the model (see above), at the cost of a small agent gate and an extra preview round-trip.
* **Agent as an MCP client of our own server**: guarantees parity with external assistants and a single enforcement path; costs one extra HTTP hop per tool call.
* **Lazy + simulator reconciliation** of time-driven order states instead of a job queue: no extra infrastructure; correctness comes from conditional, idempotent `UPDATE`s (cancel/expire/accept races tested on PostgreSQL).
* **Polling-backed SSE** instead of an in-memory pub/sub: works across workers and Render restarts, at the price of up to ~1 s latency.
* **Free Render/Neon tiers**: cold starts, pooled connections; PostgreSQL concurrency tests ran on a local PostgreSQL 16, not Neon.
