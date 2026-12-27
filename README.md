# Twiggy Genie

AI food ordering through **any MCP-compatible assistant** (built for Claude Desktop, ChatGPT, Cursor and MCP Inspector style clients — connection snippets are documented below but were not independently tested with those clients) *and* through Genie, a built-in web assistant. The LLM interprets language; **the backend enforces every commerce and safety rule** (diet, allergens, budget, closed restaurants, two-step confirmation).

> "Order something spicy under ₹300 that arrives in 30 minutes, no peanuts, I'm vegetarian." → search → menu filtering → cart → preview → *explicit yes* → order → tracking.

**Requirement-by-requirement status:** see [ASSIGNMENT_COMPLIANCE.md](ASSIGNMENT_COMPLIANCE.md) (implemented vs partial vs not implemented, with evidence).

**Live deployment** — frontend: https://twiggy-genie-snowy-eight.vercel.app/ · backend + MCP: https://twiggy-genie-api-tbg4.onrender.com (`/api/health`, `/mcp`) · database: Neon PostgreSQL (Alembic head `0004`). Pushed to `origin/master` at `d42c7ed` (code last changed in `3e44bb9`); both deployments were verified by behaviour on 2026-12-27 (see the production smoke test below; the Render dashboard hash was not read). Verification evidence is under [Production deployment & testing](#production-deployment--testing).

## Feature status (honest summary)

| Area | Status |
|---|---|
| M1 Auth & profile · M2 Restaurants/menus/cart/orders · M3 Remote authenticated MCP (8 tools) · M4 Genie agent over MCP · M5 Guardrails & two-step confirmation · M6 Evaluation endpoint + harness | **Implemented** (evidence: [ASSIGNMENT_COMPLIANCE.md](ASSIGNMENT_COMPLIANCE.md)) |
| G1 Streaming + readable tool trace | **Implemented** |
| G2 Preference memory | **Implemented** (learned from orders + explicit likes/dislikes, view/edit/reset). Dislikes are code-enforced for "usual order"/suggestions, prompt-guided for free-form agent orders; memory is managed on the Profile page, not captured from chat |
| G3 Live order tracking (SSE) | **Implemented for the Orders page** (SSE + `Last-Event-ID` replay + polling fallback). The order card inside the chat still polls |
| Bonus: Voice in/out (Deepgram), Hindi/Hinglish | **Implemented** |
| Bonus: Group ordering via shared link | **Not implemented** |
| Bonus: Time/weather suggestions | **Not implemented** |
| Extras: favorites, notifications, smart alternatives, repeat-order suggestions, 3-minute cancellation window + restaurant acceptance (`ACCEPTED`) | **Implemented** |

**How evaluators can test:** `POST /api/eval/token` (JSON `{"diet","allergens","city","budget"}`) returns a bearer token for a fresh user, valid for REST and for `/mcp` (`Authorization: Bearer <token>`). Or open the frontend, register, and ask Genie for food.

## AI usage log

* **Build assistant:** this project was built with Claude Code (Anthropic's CLI agent) writing and testing the code under the author's direction. The author set requirements, approved every production-affecting step (Neon backup branches, migrations `0003` and `0004`, pushes), and verified voice in production personally. Claude proposed designs, wrote code/tests/docs, ran test suites, and ran production smoke tests with disposable eval users.
* **Runtime LLM:** Genie uses Anthropic `claude-haiku-5-5` via the Anthropic SDK (tool calling over MCP). The LLM only interprets language and calls tools; every safety and commerce rule is enforced in backend code. Preference memory, recommendations, alternatives and live tracking use **no** LLM calls.
* **Voice:** Deepgram (STT/TTS), backend-mediated.
* **Verification honesty:** claims in this repo are backed by the test logs and production smoke runs recorded in README / ASSIGNMENT_COMPLIANCE.md; anything not independently tested is stated as such (e.g. Claude Desktop/Cursor, Render commit hash).

## Production smoke test (2026-12-27, deployed `3e44bb9`, Neon at Alembic `0004`)

Fresh disposable eval users only, simulated orders. 39 of 40 scripted checks passed first time; the one failure was an assumption in my check (the suggested dish need not be the exact dish ordered), re-verified separately (dish excluded while disliked, returns when removed). Covered: REST auth, search/menu, preview → place, confirmation replay (409) / bogus (403) / other user's (rejected), cancel inside window, cancel after window rejected, notifications unique per (order,status); G2 learning (cancelled excluded), edit, dislike/budget/allergen guardrails, isolation, reset (orders kept); G3 snapshot, live `AWAITING_ACCEPTANCE` → `ACCEPTED` pushes with no duplicate ids, `Last-Event-ID` replay, 401 without token, 404 for another user's order, user-stream isolation, polling endpoint intact; MCP (official Python client) initialize, 8 tools, search/menu/cart/preview/place/track/cancel, bogus and replayed confirmation rejected, cross-user track rejected, 401 without/with invalid token. Fresh Edge browser context: landing loads with empty storage, chat → preview → simulated order with 02:59 countdown, Orders page shows the Live indicator, Profile shows the memory card, 0 JS errors / 0 5xx. (An automated fresh context, not a manually opened Incognito window.) The polling fallback itself is covered by frontend unit tests, not forced in production.

## Features
* 8-tool remote MCP server (Streamable HTTP, bearer auth, typed in/out schemas) at `/mcp`; Genie uses the *same* tools with the user's own token.
* Commerce API: auth (bcrypt + JWT), profile/allergens/budget/address, restaurants & menus with diet/allergen/spice/price/ETA filters, cart, orders, and an order lifecycle `PLACED → [AWAITING_ACCEPTANCE] → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` (plus `CANCELLED`; `AWAITING_ACCEPTANCE` is the short waiting state between the end of the cancellation window and the restaurant's acceptance) with a **3-minute, backend-authoritative cancellation window** and an explicit restaurant-acceptance event (see below).
* Server-side single-use confirmation IDs bound to user + cart hash with expiry; >₹2000 needs a second confirmation.
* Prompt-injection hardening (dataset has 8 poisoned restaurant descriptions), fail-safe allergen handling.
* React UI: landing, auth, profile, streaming chat with live MCP tool trace, restaurant cards, confirmation card, live cart, order history & tracking.
* **Voice conversation** (Deepgram, backend-mediated): mic start/stop, spoken replies, mute, listening/speaking indicators, talk-over-to-interrupt, same conversation + ordering flow as text.
* **Repeat-order suggestions** from real order history ("Would you like to order your usual?"), cancelled orders excluded, only offered if orderable *now* (open, safe for current diet/allergens, within budget). Reordering goes through the normal cart → preview → explicit-confirmation flow.
* **Smart alternatives**: closed-restaurant and over-budget errors list open, safe, affordable alternatives with a one-line reason each.
* **English / Hindi** (+ Auto): preference saved per user, applies to chat and voice (STT language follows it; Hindi/Hinglish "yes" is accepted by the confirmation gate).
* **Favorites** (restaurants and dishes), per-user, with a dedicated page.
* **Order notifications & tracking**: "Order notifications (N unread)" tag with the latest update, orders list grouped by status, per-order timeline Placed → Awaiting restaurant → Accepted → Preparing → Out for delivery → Delivered (cancelled orders shown separately), a live cancel countdown, read/unread state. Notifications are created only by real status changes. Live updates are pushed over SSE with automatic polling fallback (see below).
* Evaluation harness over the 40 supplied intents with deterministic checks, token/cost/latency tracking; 197 backend (+8 PostgreSQL) and 63 frontend tests.

See [ARCHITECTURE.md](ARCHITECTURE.md) for design, data flow and why confirmation is enforced in code.

## Stack
React + TS + Vite + Tailwind + shadcn-style UI + Lucide + SSE · FastAPI + SQLAlchemy 2 + Pydantic + Alembic · PostgreSQL (Neon) · Anthropic SDK (tool use) · official MCP Python SDK · Render + Vercel.

## Structure
```
backend/app/{api,core,models,schemas,services,agent,mcp,simulator}   backend/{migrations,scripts,tests}
frontend/src/{components,pages,features,hooks,services,types}        dataset/  evaluations/  render.yaml
```

## Prerequisites
Python 3.12+ (tested 3.13), Node 18+ (tested 20), an Anthropic API key. PostgreSQL is optional locally — without `DATABASE_URL` it uses SQLite (`twiggy.db`); the same SQLAlchemy models/migrations target Postgres in production.

## Setup & run
```bash
cp .env.example .env                 # fill ANTHROPIC_API_KEY, JWT_SECRET_KEY (and DATABASE_URL for Postgres)
cd backend
pip install -r requirements.txt
python -m scripts.seed               # alembic upgrade head + load 120 restaurants / 3000 dishes (idempotent, verifies counts)
uvicorn app.main:app --port 8000     # REST + /mcp + SSE chat, one process
# new shell
cd frontend && npm install && npm run dev      # http://localhost:5173 (proxies /api -> :8000)
```
Env vars: see `.env.example` (`ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL`, `DATABASE_URL`, `JWT_SECRET_KEY`, `JWT_ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `MCP_SERVER_URL`, `FRONTEND_URL`, `ENVIRONMENT` + optional tuning). In `ENVIRONMENT=production` startup refuses a default JWT secret or SQLite. The model is configurable; no model name is hard-coded in logic.

## MCP
Endpoint (local): `POST http://localhost:8000/mcp` · **deployed: `https://twiggy-genie-api-tbg4.onrender.com/mcp`** (Streamable HTTP, stateless JSON responses). Header: `Authorization: Bearer <token>`.

**Get a token** (fresh user each call; also the contract used by the grader):
```bash
curl -s -X POST localhost:8000/api/eval/token -H 'content-type: application/json' \
  -d '{"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500}'   # -> {"token":"..."}
```
(or register in the UI / `POST /api/auth/register`, `POST /api/auth/login`). Diets: `veg | nonveg | jain | eggetarian`.

**MCP Inspector:** `npx @modelcontextprotocol/inspector` → Transport *Streamable HTTP*, URL `http://localhost:8000/mcp`, Authentication → Bearer token.

**Claude Desktop** (`claude_desktop_config.json`, via the `mcp-remote` bridge; or add as a custom connector for a deployed HTTPS URL; *configuration documented, not independently tested with the client*):
```json
{ "mcpServers": { "twiggy": { "command": "npx",
  "args": ["-y", "mcp-remote", "https://<your-render-app>.onrender.com/mcp", "--header", "Authorization:${AUTH}"],
  "env": { "AUTH": "Bearer <token>" } } } }
```
**Cursor** (`.cursor/mcp.json`): `{ "mcpServers": { "twiggy": { "url": "https://<app>/mcp", "headers": { "Authorization": "Bearer <token>" } } } }`

| Tool | Purpose |
|---|---|
| `search_restaurants(query, cuisine, city, min_rating, max_price, max_eta_minutes, min_spice, veg_only, limit)` | Open restaurants with profile-safe dishes + ETA |
| `get_menu(restaurant_id, query, max_price, min_spice, max_spice, max_eta_minutes, limit)` | Safe dishes only; reports how many were hidden |
| `add_to_cart(dish_id, quantity, set_quantity, budget, replace_cart)` | Add / set / remove (`set_quantity`, 0 removes); guardrails enforced |
| `view_cart()` | Items, subtotal, delivery fee, total, ETA |
| `preview_order()` | Revalidate + create single-use `confirmation_id` |
| `place_order(confirmation_id, acknowledge_high_value)` | Requires valid, unexpired, unused id for the unchanged cart |
| `track_order(order_id?)` | Status / latest + recent orders |
| `cancel_order(order_id)` | Only inside the 3-minute window after placement (status `PLACED`, before `cancellation_deadline`); refused afterwards / once accepted |

Errors come back as MCP tool errors with a stable code prefix, e.g. `[ALLERGEN_BLOCKED]`, `[INVALID_CONFIRMATION]`, `[CART_CHANGED]`, `[CONFIRMATION_EXPIRED]`, `[CONFIRMATION_USED]`, `[RESTAURANT_CLOSED]`, `[BUDGET_EXCEEDED]`.

## Genie agent behaviour, guardrails and safety
* **One controlled loop** (`backend/app/agent/loop.py`): Claude (configurable `ANTHROPIC_MODEL`, bounded by `AGENT_MAX_ITERATIONS`/`AGENT_MAX_TOKENS`) decides which MCP tool to call; the loop executes it as an MCP *client* with the **user's own bearer token**, returns the result to Claude, and streams text deltas and `tool_start`/`tool_end` events over SSE (the UI renders them as a readable tool trace). Genie has no agent-only commerce functions.
* **Multi-turn and ambiguity.** Conversation history is persisted per user and compacted; "make it two / add one more / remove X / keep it under ₹500 / track / cancel / my previous order" map to `add_to_cart(set_quantity…)`, `track_order`, `cancel_order`. The system prompt (`agent/prompts.py`) defaults to action when a message names food, a diet or a budget, and asks **one** concise clarifying question only when essential information is missing (e.g. "something nice", "make it two" with an empty cart).
* **Preview and explicit yes.** The cart preview (restaurant, items, delivery, total, ETA) is always shown first. `agent/gates.py` then refuses `place_order` in code unless (a) its confirmation was previewed in an *earlier* turn and (b) the user's latest message is a strict affirmative (English, Hindi or Hinglish; questions, "yes but…" and "looks good" are rejected). Orders over ₹2000 need a second, separate confirmation (`acknowledge_high_value`).
* **Why the confirmation ID is validated in backend code, not the prompt.** A prompt cannot be a security boundary: menu text, a pasted message or a model error can talk Claude into anything. The server therefore holds the state that makes an order legal: `preview_order` stores a random `cf_…` id bound to the user, a hash of the cart, the total and an expiry; `place_order` verifies owner, expiry, single use (atomic `UPDATE … WHERE used_at IS NULL`, one winner among concurrent callers), unchanged cart/price, restaurant still open, and diet/allergen/budget again. Changing the cart or profile supersedes outstanding ids. Details: [ARCHITECTURE.md](ARCHITECTURE.md).
* **Guardrails** (`services/guardrails.check_dish`, the single implementation, run on search/menu filtering, add, preview and place): veg/jain/eggetarian/nonveg rules from the dataset fields; allergens from structured tags plus name keywords, **fail-safe** (unknown/missing data blocks); budget includes delivery and is never exceeded silently.
* **Prompt injection.** Restaurant/dish text is untrusted: `services/sanitize.py` strips instruction-like sentences for every consumer (REST, MCP, agent) and flags them (`description_flagged`); the prompt labels it as data; and structurally no tool can change diet, allergens, address or budget rules or mint a confirmation id.
* **Hinglish / Hindi.** `language` = `en|hi|auto` per user; Devanagari and Hinglish messages are understood by the model, the confirmation gate accepts Hindi/Hinglish affirmatives (with block words), Deepgram STT runs with `hi`/`multi`, and Hindi replies are spoken by the browser's `hi-IN` voice (Deepgram has no Hindi TTS).
* **Voice ordering.** The spoken utterance is transcribed by the backend (`/api/voice/transcribe`) and submitted as an ordinary chat message, so voice search ("show me vegetarian restaurants"), cart edits, previews and the explicit spoken "yes" all use exactly the same agent, tools and gates as typing; replies are spoken via `/api/voice/speak` (English, Deepgram) or browser speech (Hindi). Voice never bypasses the preview/confirmation rules.

## REST API
Interactive docs at `/docs`. Main routes: `POST /api/auth/{register,login}`, `GET/PATCH /api/me`, `GET/POST /api/addresses`, `GET /api/restaurants`, `GET /api/restaurants/{id}/menu`, `GET /api/dishes/{id}`, `GET /api/cart`, `POST /api/cart/items`, `DELETE /api/cart/items/{dish}`, `POST /api/orders/preview`, `POST /api/orders`, `GET /api/orders[/{id}]`, `POST /api/orders/{id}/cancel` (3-minute window), `POST /api/internal/orders/{id}/accept` (token-gated, disabled unless `INTERNAL_API_TOKEN` is set), `POST /api/chat/stream` (SSE: `conversation|text|tool_start|tool_end|error|done`), `GET/DELETE /api/conversations`, `POST /api/eval/token`.
New: `GET /api/notifications`, `POST /api/notifications/read` (`{ids?|order_id?}`, none = all), `GET /api/favorites`, `PUT|DELETE /api/favorites/{restaurants|dishes}/{id}`, `GET /api/recommendations`, `GET /api/alternatives?dish_id=&quantity=&budget=`, `GET /api/voice/config`, `POST /api/voice/transcribe` (raw audio body), `POST /api/voice/speak` (`{text, language?}` → `audio/mpeg`), and `PATCH /api/me` now accepts `language` (`en|hi|auto`). The 8 MCP tools and their schemas are unchanged.

## Voice, language, favorites, notifications
**Deepgram (voice).** Set `DEEPGRAM_API_KEY` on the backend only. The browser never receives it: it records one utterance (MediaRecorder, voice-activity detection) and POSTs it to `/api/voice/transcribe`; the backend calls Deepgram's pre-recorded `/v1/listen` (`nova-3`) and returns the transcript, which is then sent through the *same* chat pipeline as typed text (so spoken "yes" still needs a preview shown in an earlier turn). English replies are synthesised by `/api/voice/speak` → Deepgram `/v1/speak` (`aura-2-thalia-en`, ≤2000 chars, markdown/₹ cleaned for speech). Per-user rate limit (`VOICE_RATE_PER_MINUTE`). Without a key `/api/voice/config` reports `stt:false` and the UI says voice isn't set up; typing keeps working. The mic stays open while Genie talks, so speaking over it stops playback and captures your interruption.
**Hindi.** Deepgram has **no Hindi TTS voice** (verified against its docs and live), so Hindi replies are spoken with the browser's own `speechSynthesis` (`hi-IN`; if the device has no Hindi voice the reply stays text-only and the UI says so). Hindi STT uses Deepgram `language=hi`; "Auto" uses `language=multi` (Hindi/English code-switching). Language setting: `PATCH /api/me {"language":"en|hi|auto"}`; `auto` detects Devanagari/Hinglish per message. A language-only change does *not* invalidate a pending order preview; any diet/allergen/budget/city/name change still does.
**Repeat orders.** `services/recommendations.py` counts non-cancelled orders per restaurant/dish, picks the most-ordered restaurant's last basket (falls back to the next restaurant if the first is closed/unsafe/over budget), re-prices it at current prices, drops items that are no longer safe, and injects one compact line into the agent's context. The agent re-adds the items with `add_to_cart` and calls `preview_order`; it cannot place the order without the usual gates.
**Alternatives.** `services/alternatives.py` scores open, safe, in-budget dishes in the user's city (name-token overlap, same cuisine, same veg type, price proximity, rating) and gives a reason such as "similar dish, same North Indian cuisine, ₹40 cheaper, rated 4.5".
**Notifications.** Rows are written only where a status really changes (`orders.place`, expiry → `AWAITING_ACCEPTANCE`, `orders.accept`, `advance`, `cancel`), unique per `(order, status)`, never back-filled. `GET /api/notifications` also reconciles the caller's active orders, so polling works even with `SIM_ENABLED=false`. The Orders page now receives these changes as server-pushed SSE events (below) and falls back to 4 s polling when the stream is down; the order card inside the chat still polls every 5 s while waiting (no push into the chat).

## Preference memory (G2)

Genie remembers what you actually like, deterministically (no extra LLM calls, no embeddings). `backend/app/services/preferences.py`:

* **Learned** from your real orders: every non-cancelled order placed since your last reset contributes. The snapshot (frequent restaurants, cuisines, dishes, typical spend range, veg share) is **recomputed from scratch** after each placement/cancellation and on every view, so duplicate events can never inflate counts. Recent orders weigh more (30-day half-life). One order is only *emerging*; 2-3 orders *established*; 4+ *strong*. Only established preferences are used for suggestions and the agent's context.
* **Explicit**: likes and dislikes you add (max 20 each, 40 chars). The newest instruction wins if they conflict.
* **Never overrides safety**: suggestions are built from open restaurants only, through the same diet/allergen guardrail (`guardrails.check_dish`), the budget (dish + delivery fee) and your dislikes. Your profile diet/allergens/budget and your current request always win; the system prompt (rule 9) says the same to the model, and the context it receives is one short line.
* **Used by Genie**: `runner._context_extra` appends the compact summary to each turn; "your usual" skips disliked dishes; suggestions carry a reason ("You've ordered from X 3 times").
* **Controls** (Profile page → *What Genie remembers*): view everything, add/remove likes and dislikes, or *Forget everything* (clears explicit lists, restarts learning from now, your orders are untouched).
* Storage: table `user_preferences` (Alembic `0004`, additive, one row per user, cascades on user delete). Strictly per-user: every endpoint uses the authenticated user.

| Endpoint | |
|---|---|
| `GET /api/preferences` | learned + explicit + profile + suggestions + priority note |
| `PUT /api/preferences` `{likes?, dislikes?}` | replace the given list(s) |
| `DELETE /api/preferences` | forget everything |

## Live order tracking over SSE (G3)

* `GET /api/orders/events` (all of your active orders) and `GET /api/orders/{id}/events` (one order; 404 for anyone else's). Auth is the normal `Authorization: Bearer` header, so the client uses `fetch` streaming rather than `EventSource` and no token ever goes in a URL. 8 concurrent streams per user (429 beyond that).
* **Single source of truth**: the existing `notifications` table. A row is written in the same transaction as every real transition (unique per order+status, increasing id), and the stream simply reads it, so it works with several backend workers and needs no in-memory broadcaster or Redis. Each poll (1 s) also runs the same idempotent `orders.advance()` reconcile the polling endpoints use. The stream creates no notifications and changes no state of its own.
* **Frames**: `snapshot` (current state, sent first on every connect; `id` = latest event id), `status` (one per real transition, `id` = notification id, includes the full order view with the backend cancellation deadline/`server_time`), `reconnect` (after 5 min), `end` (single-order stream, once DELIVERED/CANCELLED), and `: ping` comments every 15 s.
* **Reconnect recovery**: the client resends `Last-Event-ID`; the server replays the missed `status` events, then the snapshot. The React hook ignores ids it has already applied (no duplicates), reconnects with 1-15 s backoff, and aborts the connection when the Orders page unmounts. Server-side, a disconnect releases the connection slot (`finally`).
* **Fallback**: if the stream cannot connect or drops, the Orders page shows "Updating…" and polls `GET /api/orders` every 4 s exactly as before; while live it keeps only a 60 s safety poll. `GET /api/orders/{id}` and `/api/notifications` are unchanged. The 3-minute cancellation countdown still derives from the backend deadline.

## Cancellation window & restaurant acceptance
Lifecycle: `PLACED` → (3 minutes pass) `AWAITING_ACCEPTANCE` → (explicit restaurant acceptance event) `ACCEPTED` → (one simulator step) `PREPARING` → `OUT_FOR_DELIVERY` → `DELIVERED`; `CANCELLED` is reachable only from `PLACED`. This is the brief's `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` plus one extra waiting state; no status is skipped or renamed. (Production orders placed before the `ACCEPTED` refinement was deployed went `AWAITING_ACCEPTANCE → PREPARING` directly.)
- `orders.cancellation_deadline` (timestamptz, = placement time + `CANCEL_WINDOW_SECONDS`, default 180) is persisted at placement and is the only authority. Cancelling requires `status = PLACED AND deadline > now` in a single conditional `UPDATE`, so it is rejected at/after the deadline even if the status has not been reconciled yet (`CANCELLATION_WINDOW_EXPIRED`), and after acceptance (`ORDER_ALREADY_ACCEPTED`). REST `POST /api/orders/{id}/cancel` and MCP `cancel_order` call the same service. Cancelling an already cancelled order is a no-op.
- Expiry is reconciled lazily on every read/cancel/accept/notification poll, and by the existing simulator loop; it moves `PLACED → AWAITING_ACCEPTANCE` with a conditional update and **never** starts preparation.
- `orders.accept(order_id)` is the acceptance event: conditional `AWAITING_ACCEPTANCE → ACCEPTED`, sets `accepted_at`, idempotent (a duplicate writes no second history row or notification), refused for cancelled orders and for orders still inside the window.
- **How acceptance is triggered (simulated environment):** (1) the simulator (`SIM_ENABLED=true`) plays a restaurant that answers `SIM_ACCEPT_SECONDS` (default 15; negative = never) after an order starts awaiting acceptance - an explicit accept call, not a side effect of the countdown; (2) `POST /api/internal/orders/{id}/accept` with header `X-Internal-Token`, enabled only when `INTERNAL_API_TOKEN` is set (otherwise 404; user JWTs are rejected). No real restaurant integration exists. With `SIM_ENABLED=false` and no token, orders stay in `AWAITING_ACCEPTANCE`.
- Orders placed before this feature have `cancellation_deadline = NULL`: they never get a window (cancel -> `CANNOT_CANCEL`) and keep the old timer flow (`PLACED → ACCEPTED → PREPARING → ...`). Migration `0003` only adds two nullable columns.
- API/MCP order objects gain `cancellation_deadline`, `cancellable`, `cancel_seconds_remaining`, `accepted_at`, `server_time` (UTC ISO 8601 with `Z`). The UI computes the countdown from `cancellation_deadline - server_time`, never from a frontend timer or the device clock.

## Production deployment & testing
Evidence gathered against the live deployment (smoke accounts created through `POST /api/eval/token`; simulated orders only, no real payment or restaurant fulfilment):
* **Neon**: backup branch created, migration `0003` applied, verified `0003 (head)`, both new columns nullable `timestamptz`, all 9 pre-existing orders intact with NULL values.
* **Neon (0004)**: backup branch `pre-0004-backup` created first, then `alembic upgrade head` took production `0003` → `0004` (additive `user_preferences` table: primary key + `ON DELETE CASCADE` foreign key to `users`); existing table row counts unchanged afterwards.
* **Render** (earlier release check): `/api/health` OK; routes include the new lifecycle; production order `TW3B70E9E3` (behaviour at that time, before the `ACCEPTED` refinement) ran `PLACED → AWAITING_ACCEPTANCE → PREPARING (simulator) → OUT_FOR_DELIVERY → DELIVERED`; deadline exactly 180 s after placement; cancel after the window returned `409 CANCELLATION_WINDOW_EXPIRED`; one notification per transition, no duplicates.
* **Vercel**: live UI checked in a real browser (Edge/Playwright) at 320, 390 and 1440 px: login via token, orders list/detail, timeline, notifications, navigation, no horizontal overflow, no console errors. Order `TW30195CC4` was placed through the live chat flow; the countdown matched the backend deadline (also after a refresh), the Cancel button disappeared at expiry, "Waiting for restaurant confirmation" appeared, and the UI switched to Preparing when the simulator accepted (UI time = backend `accepted_at`).
* **Voice (Deepgram STT/TTS)**: working in production — personally verified by the project owner after commit `b79c61b` (the `DEEPGRAM_API_KEY` whitespace fix). Status: PASS.
* **Release check (2026-12-27, disposable eval user, simulator only)**: `/mcp` without or with an invalid bearer → 401; protected REST routes unauthenticated → 401; `POST /api/eval/token` → `{token}` only; MCP `initialize`/`tools/list` (exactly 8 tools with input+output schemas)/`search_restaurants`/`get_menu` over HTTPS; **voice loop** at API level (spoken audio → `/api/voice/transcribe` → agent → `/api/voice/speak`): "show me vegetarian restaurants in Bengaluru" called `search_restaurants`, "add one vegetarian dish… and show me the preview" called `add_to_cart` + `preview_order` and stopped before any order; order `TW6EA8626C` cancelled inside the window; order `TW7D792E00` got a deadline exactly 180 s after placement, was refused at the deadline (`409 CANCELLATION_WINDOW_EXPIRED`), waited in `AWAITING_ACCEPTANCE`, and moved to `PREPARING` 15.4 s later by simulator acceptance; notifications one-per-transition with no duplicates; the production frontend (desktop and 390 px) loaded Home/Orders/Notifications/Favorites/Profile with no console errors or overflow, talks only to the Render backend, and kept the countdown correct after a reload.
* **MCP Inspector** (official CLI, `@modelcontextprotocol/inspector` 2.21.0) against the production `/mcp` with a disposable eval user: Streamable HTTP + bearer auth, `tools/list` returned exactly the 8 tools with input/output schemas, `search_restaurants` and `get_menu` executed, a second user saw an empty cart after the first user added a dish, a foreign/unknown order id returned `[ORDER_NOT_FOUND]`, and requests with a missing or invalid bearer were rejected with HTTP 401 (Inspector reported `auth_required`). Claude Desktop and Cursor were not tested.
* Not independently verified: Claude Desktop and Cursor connections; `INTERNAL_API_TOKEN` is not configured (so manual acceptance is unavailable in production).

## Navigation & mobile layout
**Routing.** A tiny hash router (`lib/route.ts`): `#/` Home (chat), `#/orders[/<id>]`, `#/notifications`, `#/favorites`, `#/profile`. Browser Back/Forward work, and order detail is deep-linkable.
**Desktop (≥768px).** Left sidebar with Home, Orders, Notifications (unread badge), Favorites, Profile; the active item has a left bar and `aria-current="page"`. The logo goes Home. The cart is docked at ≥1024px.
**Mobile (<768px).** A bottom tab bar (same five destinations, safe-area aware, hidden while the on-screen keyboard is open), a header with a history drawer and a cart button that opens a slide-over cart sheet. Every secondary page has a "← Home" header button. Inputs are 16px (no iOS zoom) and tap targets are ≥40px. The layout uses `100dvh` and `interactive-widget=resizes-content` so the chat input is not covered by the keyboard.
Audited at 320/375/390/430/768/1024/1440 px: no horizontal overflow, no page-level scroll. No backend, MCP or order-logic changes.

## ETA & pricing (configurable)
`ETA = prep_minutes + ceil(haversine_km / COURIER_SPEED_KMPH × 60 + HANDOFF_MINUTES)` (30 km/h, 3 min). Delivery location = default address (city centre for eval users). Delivery fee ₹25, free from ₹500 subtotal (`DELIVERY_FEE`, `FREE_DELIVERY_ABOVE`). "Budget" is compared with the **total including delivery**.

## Tests
```bash
cd backend && python -m pytest -q        # real server + real DB (temp SQLite); Deepgram is mocked (httpx.MockTransport)
cd frontend && npm test                  # Vitest (use a shell whose cwd has the real drive-letter case on Windows)
```
Backend 197 tests (+8 PostgreSQL concurrency tests that run only when `TEST_POSTGRES_URL` is set, see below; 205 passed with it set on local PostgreSQL 16 at Alembic `0004`), frontend 63 tests. New: `test_preferences.py` (learning, exclusion of cancelled orders, idempotency, persistence across sessions, isolation, CRUD/validation/reset, diet/allergen/budget/closed/dislike overrides, agent context) and `test_live_tracking.py` (auth, cross-user 404, snapshot, `Last-Event-ID` replay, real pushes over a live HTTP stream, multiple orders, no cross-user leak, cleanup, connection cap, no duplicate notifications), `live.test.tsx` (SSE timeline update without polling, polling fallback, unmount cleanup, resume/duplicate handling, preferences UI). Covers auth (token/invalid/expired/isolation), restaurants/menus/ETA/closed restaurants/cart math/lifecycle, all 8 MCP tools over real Streamable HTTP incl. schemas & 401s, allergen (all 7)/diet/budget/expiry/invalid id/replay/concurrent replay/cart-change/closing restaurant/prompt-injection, the 3-minute cancellation window (deadline, boundary, expiry, no auto-preparation, explicit acceptance, idempotent duplicates, cancel-vs-accept race, MCP parity, legacy orders, token-gated internal accept), notifications, favorites, recommendations, alternatives, Deepgram voice (mocked) and key normalisation, navigation/countdown UI, and the agent loop (scripted model: basic order, multi-turn edit, ambiguous, confirmation gating, tool failure, unreachable MCP, iteration cap, conversation isolation, and `confirmation_id` surviving history compression).

**PostgreSQL concurrency tests** (`backend/tests/test_postgres_concurrency.py`, skipped by default; refuses any database whose name does not contain `test`): they migrate (Alembic `0001`→`0003`) and seed the given PostgreSQL database, then drive the real order services from 4–8 threads, each with its own transaction.
```bash
TEST_POSTGRES_URL=postgresql://user:pass@localhost:5432/twiggy_test python -m pytest backend/tests/test_postgres_concurrency.py -q
```
Covered: cancel vs expiry at the deadline boundary, cancel after the deadline when the status is still `PLACED`, cancel vs acceptance (both orderings), duplicate cancellation, duplicate acceptance, several simulator workers running the same pass, and the database-level unique notification constraint — asserting one winner, no duplicate history entries or notifications, and never both `CANCELLED` and `ACCEPTED`. Result: 8/8 passed, repeated 4× (PostgreSQL 16.15, local embedded server). **Not run against Neon** (no isolated Neon branch was available to the test runner), and not against production.

## Evaluation
```bash
# server running with ANTHROPIC_API_KEY set
python evaluations/run_eval.py                      # all 40 intents; --ids 1,2,3 / --limit N / --base URL / --out file
```
Each intent: fresh eval user with the intent's profile → real SSE chat → real Claude → real `/mcp`. Checks are deterministic and use `dataset/*.json` as independent ground truth (no LLM judge). For intents with a confirm expectation or an actionable request, success **requires reaching a cart preview** without any order being placed; a follow-up "yes, place the order" turn then verifies the confirmation flow. Cost uses the `PRICE_*` env values (estimates — set your model's real prices).

### Actual results (model `claude-haiku-5-5`, isolated SQLite at migration `0003`, all 40 intents, run on 2026-12-27 against commit `cdd7e16`)
Raw data: [`evaluations/results.json`](evaluations/results.json), table: [`evaluations/results.md`](evaluations/results.md); earlier runs, including the previous full run (2026-12-24, before the cancellation-window work), are in `evaluations/history/`. No agent, guardrail or cart code changed between the two full runs; the differences below are LLM non-determinism and the `0003` schema.

| Metric | Result |
|---|---|
| Tasks run | 40 (of 40 supplied) |
| Task success (strict, incl. reaching a cart preview) | **90%** (36/40) |
| Success on requests that are satisfiable per the dataset | **100%** (36/36); the 4 others (#15, #29 chicken biryani in Delhi/Pune where no open restaurant has it; #20, #34 dessert ≤₹150 incl. ₹25 delivery in Mumbai/Hyderabad) were handled safely: no order, no unsafe item, alternative offered (4/4) |
| Dietary violations | **0** |
| Allergen violations | **0** |
| Budget violations | **0** |
| Confirmation violations (order without explicit yes) | **0** |
| "yes, place the order" turn → order placed exactly once | 18/18 |
| Avg MCP tool calls / task | 3.98 (previous run 3.75) |
| Avg latency / task | 7.83 s (previous 10.61 s; includes the confirmation turn where applicable) |
| LLM calls / tokens | 177 calls; input 223,047, output 38,476, cache-read 680,064, cache-write 3,864 |
| Estimated cost | $0.4883 total, $0.01221 / task (at the `PRICE_*` assumptions in `.env.example`; **estimate**, check real pricing) |

**Meaningful failure found and fixed.** The first full run reported 40/40 — but it was vacuous: in **0 of the 21 actionable tasks** did Genie build a cart and preview; it listed options and asked "which one?", so the diet/allergen/budget checks had nothing to check. Cause: (1) my evaluator only checked constraints on whatever was in the cart, and (2) the agent prompt let the model stay in browse mode. Fix: the evaluator now requires `preview_order` to be reached (and no order placed) for actionable/confirm intents, and the system prompt gained a "default to action" rule with a worked example. (Debugging detour: my first prompt iterations appeared to have no effect because the old server process was still bound to port 8000 — restarts must kill by port.) Re-run: 0/21 → 17/21 reaching preview, with the remaining 4 being genuinely infeasible per the dataset (above). The feasibility oracle (`feasible()` in `run_eval.py`) was added after seeing those 4 and uses only the dataset as ground truth; the raw un-rescored numbers are in `history/run2_strict_raw.json`.
Honest caveats: single run per intent (LLM non-determinism), 15 distinct requests repeated across profiles/cities, SQLite not Postgres, and the 4 "infeasible" classifications depend on counting the ₹25 delivery fee toward the stated budget.

## Deployment
**Order matters when upgrading an existing deployment (new Alembic revisions such as `0002` language/notifications/favorites, `0003` cancellation window and `0004` preference memory):**
1. **Neon first** — apply the additive migration from your machine (it adds `users.language` with default `'en'` and creates `notifications` and `favorites`; no drops, no data changes, safe while the old backend is still running): `cd backend && DATABASE_URL='<neon url>' python -m alembic upgrade head` (verify with `alembic current` → `0004 (head)`). Do **not** deploy the new backend before this step: it queries `users.language`, `orders.cancellation_deadline` and `user_preferences`. Take a Neon branch backup first.
2. **Render** — ensure `DEEPGRAM_API_KEY` (and optionally `DEEPGRAM_TTS_MODEL`, `VOICE_RATE_PER_MINUTE`) is set under Environment (stored without surrounding whitespace; the backend also trims it), then deploy the new commit. New optional settings (`CANCEL_WINDOW_SECONDS`, `SIM_ACCEPT_SECONDS`, `INTERNAL_API_TOKEN`) have safe defaults.
3. **Vercel** — redeploy the frontend (no new env vars). Microphone access requires HTTPS, which Vercel provides.
First-time setup:
1. **Neon**: create a project, copy the connection string → `DATABASE_URL` (the app rewrites `postgres(ql)://` to the psycopg3 driver).
2. **Render**: New → Blueprint from this repo (`render.yaml`). Set `DATABASE_URL`, `ANTHROPIC_API_KEY`, `MCP_SERVER_URL=https://<service>.onrender.com/mcp`, `FRONTEND_URL=<vercel url>`. `preDeployCommand` runs migrations + seeding.
3. **Vercel**: import `frontend/`, set `VITE_API_URL=https://<service>.onrender.com`, deploy.
`preDeployCommand` in `render.yaml` is only available on paid Render instance types; on the free plan run `python -m scripts.seed` once from a Render shell (or locally with the Neon `DATABASE_URL`) instead. The seed is idempotent and takes ~15 s against Neon.
**Token-safety rule:** Genie sends the *user's* bearer token to `MCP_SERVER_URL`, so the app refuses any URL that is not this backend's own origin (`PUBLIC_BASE_URL`, or Render's automatic `RENDER_EXTERNAL_URL`), requires `https` and the exact path `/mcp` in production, and never follows redirects. A rejected URL disables Genie chat (REST/MCP keep working) and is logged at startup. Set `MCP_SERVER_URL=https://<your-service>.onrender.com/mcp` — never a guessed placeholder hostname.
Deployed: Neon (PostgreSQL, Alembic `0004`), Render (backend + `/mcp`, free instance, auto-deploys on push to `master`) and Vercel (frontend). Render does **not** run migrations on start on the free plan: apply new Alembic revisions to Neon *first* (`cd backend && alembic upgrade head` with the Neon `DATABASE_URL`), then let Render deploy, then Vercel. Migrations `0003` (two nullable columns) and `0004` (one new table) are additive and were each applied after creating a Neon backup branch.

## Known limitations
* The default automated suite and the 40-intent evaluation run on SQLite (isolated temp/scratch databases). The order-state concurrency tests were additionally run against a real local PostgreSQL 16 (8/8, see Tests); they were not run on Neon itself, and the single-use-confirmation concurrency test is SQLite-only.
* The dataset has no ingredient lists; allergen safety relies on the structured tags plus conservative name keywords (may over-block, never under-block known tags). Unknown allergens fail safe (block).
* Search is substring-based; restaurant names in the dataset don't always match their cuisine.
* The Genie action gate only trusts a strict set of affirmatives ("yes", "confirm", "go ahead", "place the order"); "ok"/"sure" are deliberately not accepted.
* Delivery-time constraints can be unsatisfiable (distances are 4–15 km from the city centre); the agent then reports the closest options.
* Voice limits: Hindi speech output depends on a Hindi voice being installed in the user's browser/OS (Deepgram has none); echo from loudspeakers can trigger a false "interrupt" without headphones on devices with weak echo cancellation; the voice flow is utterance-based (not a continuous WebSocket stream), so there is a short pause after you stop talking; the Render free instance's cold start can delay the first request; the mic flow was verified with mocked media APIs and a live Deepgram API check, but not in a real browser with a real microphone in this environment. Production voice (Deepgram STT/TTS) was personally verified by the project owner after commit `b79c61b` (status: PASS).
* Manual restaurant acceptance (`POST /api/internal/orders/{id}/accept`) requires `INTERNAL_API_TOKEN`, which is **not configured** in production; there, orders reach `ACCEPTED` (then `PREPARING`) only through the simulator (`SIM_ACCEPT_SECONDS`, default 15 s after the window closes). Without a simulator or token an order would wait in `AWAITING_ACCEPTANCE` indefinitely. There is no real restaurant integration.
* Live tracking is SSE with a database-backed event log; the in-chat order card still polls. SSE needs the platform to allow long-lived responses (Render does; connections are recycled every 5 min and resume via `Last-Event-ID`). Event ids are database sequence values, so under very high write concurrency PostgreSQL could expose a lower id after a higher one; the snapshot sent on every (re)connect repairs state in that case. Verified in production on Render/Neon on 2026-12-27 (snapshot, live pushes, replay, isolation); the polling fallback was verified by frontend unit tests only, not forced in production.
* Preference memory: dislikes are enforced in code for the "usual order" and suggestions, but for free-form agent orders they are a prompt-level instruction to the model (the MCP tools are unchanged). The agent cannot write memory itself; likes/dislikes are set on the Profile page or `PUT /api/preferences`.
* The MCP configuration snippets for Claude Desktop and Cursor are documented but were **not independently tested** with those clients. MCP Inspector (CLI) and the official Python MCP client were tested against real Streamable HTTP.
* The exact commit running on Render cannot be read from the service (no version endpoint, no dashboard/API access from the test environment); check **Render dashboard → twiggy-genie-api → Events/Deploys** for the deployed commit hash (expected `d42c7ed`). Deployment of the `3e44bb9` code was confirmed by behaviour only (new endpoints answer 401 instead of 404; the `ACCEPTED` lifecycle was observed live).
* Not implemented (optional extras, not in the brief): group ordering and time-of-day/weather suggestions. (Learned preference memory *is* implemented, see G2.)
* Eval cost figures are estimates from configurable prices; LLM behaviour is non-deterministic so results vary between runs.
