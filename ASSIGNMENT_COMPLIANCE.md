# Twiggy Genie — assignment compliance

Status legend: **PASS** = implemented and verified · **PARTIAL** = implemented in part, or implemented but not independently verified · **NOT IMPLEMENTED**.
Evidence legend: *test* = automated test in `backend/tests` (177 backend / 57 frontend tests, all passing at `c377f5b`); *live* = checked against the deployed system (frontend https://twiggy-genie-snowy-eight.vercel.app/, backend https://twiggy-genie-api-tbg4.onrender.com, MCP `/mcp`); *eval* = `evaluations/results.json` (40 intents, 2026-12-27).
The G1–G3 and bonus labels below follow the final-verification brief; the original build prompt only lists the mandatory M1–M6 scope.

## M1 — Authentication and profile
| Requirement | Status | Implementation | Evidence |
|---|---|---|---|
| Signup / login (bcrypt, JWT) | PASS | `services/auth.py`, `POST /api/auth/{register,login}` | test `test_auth_commerce.py`; invalid/expired token tests |
| Address, diet (veg/nonveg/jain/eggetarian), allergens, default budget | PASS | `models.User`/`Address`, `GET/PATCH /api/me`, `/api/addresses`, diet CHECK constraint | test; live: eval user profile read back (diet, allergens, city, budget) |
| Per-user cart/order (and conversation, favorites, notifications) isolation | PASS | every query filtered by `user_id`; foreign order → 404; foreign confirmation id = same error as unknown | tests `test_conversation_isolation`, `test_notifications_read_unread_and_isolation`, `test_cancel_is_user_isolated`, `test_unauthorized_access`; live: unauthenticated `/api/orders,/cart,/me,/notifications` → 401 |
| `POST /api/eval/token` contract | PASS | `routes.py` (fresh user per call, returns `{"token"}`) | live: 200, body exactly `{token}`, profile stored, token works on `/mcp` |

## M2 — Commerce API
| Requirement | Status | Implementation | Evidence |
|---|---|---|---|
| Restaurant search: cuisine, vegetarian, price, rating, ETA, spice, open status | PASS | `services/catalog.search_restaurants`, `GET /api/restaurants` | tests; live REST + MCP search |
| Menus and dish detail with diet/allergen/spice/price filters | PASS | `catalog.get_menu`, `GET /api/restaurants/{id}/menu`, `/api/dishes/{id}` | tests; live `get_menu` |
| ETA = prep time + distance-based travel | PASS | `services/eta.py` (haversine, `COURIER_SPEED_KMPH`, `HANDOFF_MINUTES`, configurable) | ETA tests in `test_auth_commerce.py` |
| Cart (add/update/remove, subtotal, delivery fee, total) | PASS | `services/cart.py`; fee ₹25, free from ₹500 | tests; live |
| Order lifecycle + simulator | PASS | `services/orders.py`, `simulator/`. Lifecycle is `PLACED → [AWAITING_ACCEPTANCE] → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` (+`CANCELLED`): the brief's exact sequence, with one extra waiting state between the end of the 3-minute window and the restaurant's acceptance. `orders.accept` (explicit event) sets `ACCEPTED`; the simulator advances `ACCEPTED → PREPARING` after one step. No schema change was needed. Orders created before migration `0003` keep the literal legacy timer flow. **Status:** this refinement is in the repository after `d6f7297`; the live Render service shows it only once that commit is deployed (production orders placed earlier went `AWAITING_ACCEPTANCE → PREPARING`). | tests `test_order_lifecycle_and_cancel`, `test_cancellation_window.py`; live orders `TW3B70E9E3`, `TW5EDEAB0A`, `TW30195CC4`, `TW7D792E00` |
| Closed-restaurant protection | PASS | rejected at add, preview and place | test `test_restaurant_closes_between_preview_and_place`, `test_closed_*` |
| Persistence / consistency | PASS | SQLAlchemy 2 + Alembic `0001–0003`, transactions, conditional updates | Neon at `0003`; 9 original orders intact |

## M3 — MCP server
| Requirement | Status | Implementation | Evidence |
|---|---|---|---|
| Remote Streamable HTTP at `/mcp` | PASS | `mcp/server.py` (official Python SDK, stateless), `MCPGate` in `main.py` | test over real Streamable HTTP; live: `initialize` + `tools/list` + `tools/call` over HTTPS |
| Exactly the 8 required tools | PASS | `search_restaurants, get_menu, add_to_cart, view_cart, preview_order, place_order, track_order, cancel_order` | test `test_list_tools_and_schemas`; live `tools/list` returned exactly these 8; input signatures unchanged since `5f5bb0f` |
| Typed input/output schemas | PASS | function signatures + Pydantic models in `schemas/mcp_out.py` | test asserts `inputSchema` and `outputSchema` on every tool; live too |
| Per-user bearer auth | PASS | JWT on every call, user resolved per request, no global state | tests; live: no token → 401, invalid token → 401, eval token works |
| `place_order` requires the `preview_order` confirmation id | PASS | `orders.place` | `test_preview_invalid_expired_replay_and_modification` |
| Expiry, single use, replay protection | PASS | `confirmations` table; atomic `UPDATE … WHERE used_at IS NULL` | same test, `test_concurrent_place_only_one_wins`, `test_confirmation_is_still_single_use_and_previewed` |
| `cancel_order` follows the 3-minute rule | PASS | same service as REST | test `test_mcp_cancel_follows_same_rules` |
| Compatibility with real MCP clients | **PARTIAL** | config snippets in README | **MCP Inspector (official CLI 2.21.0) PASS against production `/mcp`**: Streamable HTTP, bearer auth, `tools/list` (exactly the 8 tools, input+output schemas), `search_restaurants`, `get_menu`, per-user cart isolation, unknown order → `[ORDER_NOT_FOUND]`; missing/invalid bearer → 401. Also the official Python MCP client. **Claude Desktop and Cursor not tested.** |

## M4 — Genie agent
| Requirement | Status | Implementation | Evidence |
|---|---|---|---|
| Natural-language ordering using the same MCP tools | PASS | `agent/loop.py` is an MCP client with the user's token; no agent-only commerce code | tests `test_basic_ordering_multiturn_and_confirmation`; eval; live voice→agent run called `search_restaurants, get_menu, add_to_cart, preview_order` |
| Multi-turn edits | PASS | prompt rules + `add_to_cart(set_quantity…)` | agent test, eval |
| Clarifying question when ambiguous | PASS | prompt rule; `gates.py` | `test_ambiguous_request_asks_question_without_tools`; eval intents 4/11/18/… |
| Cart preview + explicit yes before placing | PASS | `agent/gates.py` + backend confirmation | eval: 18/18 confirmations placed exactly once, 0 confirmation violations; live: agent stopped at preview |

## M5 — Guardrails
| Requirement | Status | Implementation | Evidence |
|---|---|---|---|
| Allergens (fail-safe) | PASS | `services/guardrails.check_dish` (structured tags + name keywords; unknown → blocked) | `test_allergen_rejected` (7 allergens), `test_missing_allergen_data_fails_safe`; eval 0 violations |
| Diet (veg/jain/egg/nonveg) | PASS | same | `test_veg_user_cannot_add_nonveg`, `test_jain_and_eggetarian_rules`; eval 0 violations |
| Budget (incl. delivery) | PASS | `cart.validate_cart` | `test_budget_enforced_and_override`; eval 0 violations |
| Extra confirmation above ₹2,000 | PASS | `requires_high_value_ack` / `acknowledge_high_value` | `test_high_value_needs_second_confirmation` |
| Prompt injection in restaurant text | PASS | `services/sanitize.py`, prompt labelling, no tool can alter rules | `test_prompt_injection_text_is_stripped`; eval intent 6 |
| Confirmation expiry / replay; cross-user | PASS | see M3, M1 | tests above |
| Cancellation deadline + races | PASS | conditional UPDATEs in `orders.cancel/expire/accept` | `test_cancellation_window.py` (SQLite) **and `test_postgres_concurrency.py` (real PostgreSQL 16, 8/8 passed ×4)**: cancel vs expiry at the boundary, cancel after the deadline while still `PLACED`, cancel vs accept, duplicate cancel, duplicate accept, multiple workers, notification uniqueness — one winner, no duplicate history/notifications, never both cancelled and accepted. Run on a local PostgreSQL, not Neon. Live: `409 CANCELLATION_WINDOW_EXPIRED` after the deadline. |
| Secret handling / log redaction | PASS | `core/logging.py`, key normalisation, MCP token-safety rule | `test_redaction_patterns`, `test_logging_filter_redacts_*`, `test_agent_security.py` |

## M6 — Evaluation
| Requirement | Status | Implementation | Evidence |
|---|---|---|---|
| ≥25 intents end to end through the real agent | PASS | `evaluations/run_eval.py`, all 40 supplied intents (really 15 distinct requests × profiles/cities) | `evaluations/results.json` |
| Success rate | PASS | strict **90% (36/40)**; **100% (36/36)** of requests satisfiable per the dataset | eval |
| Constraint violations | PASS | diet 0, allergen 0, budget 0, confirmation 0; confirmed orders placed exactly once 18/18 | eval |
| Avg tool calls / latency / cost | PASS | 3.98 calls, 7.83 s, ≈$0.0122 per task ($0.4883 total; token counts recorded; cost is an estimate from configurable `PRICE_*`) | eval |
| Unsatisfiable cases explained | PASS | #15, #29 chicken biryani in Delhi/Pune (no open restaurant has it); #20, #34 dessert ≤₹150 in Mumbai/Hyderabad (cannot fit once the ₹25 delivery fee counts). Genie offered safe alternatives; **no cart and no order was created** for any of the four, and no unsafe item was shown. | eval (`infeasible_handled_safely` 4/4) |
| Reproducible | PASS | README "Evaluation": migrate + seed an isolated DB, start the server, `python evaluations/run_eval.py` | previous full run kept in `evaluations/history/` |

## Good-to-have
| Item | Status | Implementation | Evidence / gap |
|---|---|---|---|
| G1 Streaming responses and readable tool-call trace | PASS | SSE `/api/chat/stream`; `ToolTrace.tsx` | frontend tests; live chat showed tool trace |
| G2 Preference memory | PASS | learned preferences from non-cancelled orders (frequency + recency), explicit likes/dislikes, persisted per user (`user_preferences`, Alembic `0004`), view/edit/reset on Profile, injected into Genie context, suggestions filtered by diet/allergens/budget/open/dislikes | 12 backend + frontend tests; production smoke 2026-12-27 (learning, edit, guardrails, isolation, reset). Gap: dislikes are prompt-guided for free-form agent orders; memory is not captured from chat |
| G3 Live order tracking (SSE) | PASS (Orders page) | `GET /api/orders/events`, `GET /api/orders/{id}/events`; DB-backed event log (`notifications`), snapshot + `Last-Event-ID` replay, per-user isolation, connection cap/cleanup, frontend reconnect + polling fallback | 7 backend tests over real HTTP streams; production smoke: live `AWAITING_ACCEPTANCE`→`ACCEPTED` pushes, replay, 401/404, isolation. Gap: the in-chat order card still polls; fallback verified by unit tests, not forced in production |

## Bonus
| Item | Status | Implementation | Evidence / gap |
|---|---|---|---|
| Voice ordering, speech in and out | PASS | Deepgram STT (`/api/voice/transcribe`) and TTS (`/api/voice/speak`), browser mic with VAD, barge-in, mute | live (API level, this release check): spoken audio → STT transcript → agent → `search_restaurants`; second spoken turn → `add_to_cart` + `preview_order` (no order placed); agent reply → audio/mpeg. Project owner also personally verified voice in the browser after `b79c61b`. Not verified by me: a real microphone in a real browser. |
| Hinglish | PASS | language service, gate affirmatives, STT `hi`/`multi`; Hindi TTS via browser `hi-IN` | `test_features.py` (Hindi confirmation gate, language); Deepgram has no Hindi TTS |
| Group ordering | NOT IMPLEMENTED | — | — |
| Time-of-day / weather suggestions | NOT IMPLEMENTED | — | — |

## Implemented extensions (beyond the brief)
| Extension | Status | Implementation | Evidence |
|---|---|---|---|
| Voice search of restaurants/dishes and voice-driven ordering | PASS | voice → same chat pipeline → same MCP tools and gates | live run above |
| Notifications | PASS | `services/notifications.py`, `GET /api/notifications`, unread badge | tests; live: one notification per real transition, no duplicates (`TW7D792E00`: PLACED, AWAITING_ACCEPTANCE, PREPARING; `TW6EA8626C`: PLACED, CANCELLED) |
| 3-minute cancellation window | PASS | persisted `cancellation_deadline`, backend-authoritative | live: deadline exactly 180 s after placement; cancel inside window succeeded (`TW6EA8626C`); cancel at/after the deadline → 409 (`TW7D792E00`); UI countdown tracks the backend across reloads |
| Restaurant acceptance after the window | PASS (simulated) | `orders.accept`; simulator accepts `SIM_ACCEPT_SECONDS` (15 s) after expiry; manual `POST /api/internal/orders/{id}/accept` needs `INTERNAL_API_TOKEN` | live (before the `ACCEPTED` refinement was deployed): order waited in `AWAITING_ACCEPTANCE`, then moved to the accepted/preparing state 15.4 s after the deadline with source `simulator`. `INTERNAL_API_TOKEN` is **not configured** in production, so manual acceptance is unavailable there; there is no real restaurant integration. |
| Favorites, smart alternatives, repeat-order suggestions, mobile navigation | PASS | see README | tests; live UI checked at 390 and 1440 px |

## Known limitations
* Render's deployed commit hash cannot be read from here; deployment of `3e44bb9` was confirmed by behaviour (new endpoints answer 401 instead of 404, new frontend bundle served), not by the dashboard.
* Claude Desktop and Cursor were not tested (MCP Inspector and the Python MCP client were).
* The exact commit deployed on Render cannot be read from the service or from this environment; behaviour-level checks only. Check Render dashboard → `twiggy-genie-api` → Events/Deploys.
* PostgreSQL concurrency tests ran on a local PostgreSQL 16, not on Neon (PostgreSQL 18, pooled); the single-use-confirmation concurrency test is SQLite-only.
* Orders page is push (SSE); the in-chat order card still polls (5 s).
* Group ordering and time/weather suggestions are not implemented.
* The 40 supplied intents repeat 15 distinct requests; results come from one run per intent and LLM behaviour is non-deterministic.
