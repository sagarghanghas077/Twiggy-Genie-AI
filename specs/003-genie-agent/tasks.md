---
description: "Tasks for Spec 003, the Genie web agent"
---

# Tasks: Genie Web Agent

**Input**: `specs/003-genie-agent/` (spec.md, plan.md, research.md, data-model.md,
contracts/genie-api.md, quickstart.md)

**Tests**: required by the spec (FR-019, FR-003c) and constitution Principle VII, so each story
has test tasks. Every Genie test uses the scripted fake model (no network). Scripted tests prove
what code guarantees; what only the model decides is checked by the Spec 004 evals (FR-019a).

**Organization**: by user story. All work on `development`. Stop at each checkpoint for ruff,
pytest, `/code-review` and the author's "commit".

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: US1 to US6 from spec.md

---

## Phase 1: Setup

- [X] T001 Add the dependencies with `uv add langgraph==1.3.6 langchain-openai==1.8.11` (updates `pyproject.toml` and `uv.lock`); the versions the prototype proved (research.md R14)
- [X] T002 [P] Add the settings of data-model.md "Config" to `src/twiggy/config.py`: `GENIE_*`, `GENIE_MCP_URL` defaulting from `PORT`, and the prices and cap read with `Decimal` into integer micro-USD (prices per million tokens, the cap in micro-USD), never a float (constitution V, v1.1.0); add their names, never values, to `.env.example`, including `LANGSMITH_TRACING`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT` (research.md R6, R12)
- [X] T003 [P] Add `genie_unavailable` (503) to `src/twiggy/errors.py` (contracts/genie-api.md "Errors")

---

## Phase 2: Foundational (blocks every story)

- [X] T004 Add `Conversation` and `Turn` to `src/twiggy/models.py` with, from data-model.md: `Conversation.id`, `Conversation.user_id` (cascade), `Conversation.open_preview_id`, `Conversation.open_preview_stage` (`first` or `second`), `Conversation.created_at`, `Conversation.updated_at`; `Turn.id`, `Turn.seq`, `Turn.conversation_id`, `Turn.user_id`, `Turn.is_eval`, `Turn.created_at` (indexed), `Turn.kind` (`message` or `confirm`), `Turn.user_text` (at most 1,000 characters), `Turn.reply`, `Turn.outcome` (values of data-model.md "Outcomes"), `Turn.messages` (JSONB), `Turn.tool_calls` (JSONB), `Turn.provider` (nullable, `primary` or `fallback`), `Turn.model`, `Turn.input_tokens`, `Turn.output_tokens` (default 0), `Turn.cost_micro_usd` (integer, default 0), `Turn.latency_ms`
- [X] T005 Write `alembic/versions/0002_genie.py` creating both tables of T004; check `upgrade` and `downgrade` on the local DB
- [X] T006 [P] Add `list_orders(session, user, limit)` to `src/twiggy/service.py`, newest `placed_at` first, reusing `_order_out` (data-model.md "Order list"); add `OrderList` to `src/twiggy/schemas.py`
- [X] T007 Add `GET /api/orders?limit=` to `src/twiggy/api/orders.py` (limit 1 to 20, default 5) and the tenth MCP tool `list_orders` to `src/twiggy/mcp_server.py` with `readOnlyHint` (contracts/genie-api.md "MCP tool `list_orders`")
- [X] T008 [P] Tests in `tests/test_list_orders.py`: REST and MCP, newest first, limit bounds, user A never sees user B's orders, no orders gives `{"items": []}`, no restaurant description in the output (FR-003a, FR-003c)
- [X] T009 Amend Spec 002 for the tenth tool: `specs/002-mcp-server/contracts/mcp-tools.md`, the tool-count assertions in `tests/test_mcp.py` and `tests/test_mcp_e2e.py`, and the README tool table (FR-003c)
- [X] T010 Write `src/twiggy/agent/mcp_tools.py`: `session(token)` as an async context manager that opens one official MCP client to `config.GENIE_MCP_URL` with the bearer header (httpx2 client factory injectable so tests use `ASGITransport`), lists tools, drops `place_order`, wraps each as a `StructuredTool` from its input schema returning the structured result or `{"error": {code, message}}`; plus `place(token, confirmation_id)` and `preview(token)` for code (research.md R2, R3)
- [X] T011 [P] Write `src/twiggy/agent/llm.py`: build the primary and optional fallback `ChatOpenAI(temperature=0, max_retries=0, stream_usage=True)` from config; `invoke(messages, tools)` binds tools with `parallel_tool_calls=False`, wraps each call in `asyncio.timeout`, falls back only on 429, 503 or our timeout, and returns the message plus provider, model and token counts; `cost_micro_usd(provider, usage)` computing data-model.md `Turn.cost_micro_usd` in integer arithmetic (research.md R4, R5, R6; FR-013a)
- [X] T012 [P] Write `src/twiggy/agent/prompt.py`: the system prompt (words to filters of FR-004; the picking rule of FR-007 to FR-007c; refusals of FR-008; dataset text untrusted per FR-010; never claim data it lacks; "your usual" only from `list_orders` results and still through a preview and yes, FR-003b; the preview card shows items, total and ETA, so the reply does not restate them) and `profile_note(user)`
- [X] T013 Write `src/twiggy/agent/graph.py`: an explicit `StateGraph` with a model node calling `llm.invoke`, a `ToolNode(handle_tool_errors=True)` and `tools_condition`, counting tool calls in the model step (the 9th request stops the turn), with `recursion_limit` 18 as a backstop; returns the new messages and usage (research.md R1, R7; FR-012)
- [X] T014 Write `tests/fake_model.py` (after T010, T011): a `BaseChatModel` that replays a script of `AIMessage`s (tool calls or text), records the tools it was offered, and can raise 429, 503 or hang; and a fixture in `tests/conftest.py` that points `agent.llm` at it and `mcp_tools` at the app in-process
- [X] T015 Write `src/twiggy/agent/turn.py`: `run_turn(user, conversation_id, message|confirm)`: load or create the conversation (owner checked via data-model.md `Conversation.user_id`, `not_found` otherwise; retention per data-model.md "Retention" using `Conversation.updated_at`), rebuild context from the last 10 turns' data-model.md `Turn.messages`, run the graph with the DB session closed, read tool results to open or close the preview (data-model.md `Conversation.open_preview_id`, `Conversation.open_preview_stage`), record the turn (data-model.md `Turn.kind`, `Turn.outcome`, `Turn.tool_calls`, `Turn.provider`, `Turn.input_tokens`, `Turn.output_tokens`, `Turn.cost_micro_usd`, `Turn.latency_ms`, `Turn.is_eval`), and return the answer of contracts/genie-api.md
- [X] T016 Add `POST /api/genie/chat` (JSON only for now) in `src/twiggy/api/genie.py` with the request and answer schemas in `src/twiggy/schemas.py` (exactly one of `message`, `confirm`; `message` 1 to 1,000 characters per data-model.md `Turn.user_text`); include the router in `src/twiggy/main.py`; `genie_unavailable` when `GENIE_API_KEY` is empty

**Checkpoint**: existing tests pass with the tenth tool; a scripted turn runs end to end through `/mcp`.

---

## Phase 3: User Story 1 - Order food by chatting (P1)

**Goal**: a user asks in words, gets a preview, says yes, and an order is placed and tracked.

**Independent test**: scripted veg spicy-under-300 request → preview → "yes" → an order with total at most 300; "where is my food?" in a new conversation finds it.

- [X] T017 [P] [US1] Tests in `tests/test_genie_turns.py`: the search arguments for "something spicy under 300 in 30 minutes" reach `/mcp` unchanged (FR-004 plumbing), preview opens with `preview` in the answer, "yes" places exactly one order (outcome `placed`, `order` set), a new conversation finds it via `list_orders` and `track_order`, cancel before and after PREPARING, and a "your usual" suggestion from `list_orders` still needs a preview and a yes (Story 1 scenarios 1 to 4; FR-003b)
- [X] T018 [US1] Write `src/twiggy/agent/confirm.py`: `normalise`, `YES`, `VAGUE` (data-model.md "The two word lists") and `decide(conversation, message|confirm)` returning place, vague, confirm_refused or run_graph; on place, call `mcp_tools.place` with the stored id and map `placed`, `second_confirmation_required` and refusals to outcomes; on a refusal as expired or cart changed, call `mcp_tools.preview` and open the new id as stage `first` when it succeeds (data-model.md `Conversation.open_preview_id`; spec Edge Cases; research.md R9; FR-005)
- [X] T019 [US1] Call `confirm.decide` from `run_turn` before the graph in `src/twiggy/agent/turn.py`, with the fixed replies of contracts/genie-api.md

**Checkpoint**: Story 1 tests pass.

---

## Phase 4: User Story 2 - Money never moves without a clear yes (P1)

**Goal**: only code places, only on an exact yes or a matching Confirm for the open preview.

**Independent test**: every Story 2 scenario with a scripted model; no order without a valid yes.

- [X] T020 [P] [US2] Tests in `tests/test_genie_confirm.py`: `place_order` never among the tools offered to the model; "yes" and Confirm place; "yes, make it two" closes and goes to the model; "go for it" and "ok" get the fixed reply and keep the preview open, then "yes" places; a changed cart then yes places nothing; an expired preview then yes places nothing and shows a fresh card; above 2,000 one yes gives stage `second` and a second yes places; a stale Confirm id is refused; "no wait" then "yes" and a question then "yes" place nothing; two quick yeses make one order (Story 2 scenarios 1 to 10; FR-005 to FR-006)
- [X] T021 [US2] Fix whatever T020 finds in `src/twiggy/agent/confirm.py` and `src/twiggy/agent/turn.py`; the open preview closes on any successful `add_to_cart` or `update_cart_item` in the turn (data-model.md `Conversation.open_preview_id`)

**Checkpoint**: Stories 1 and 2 pass.

---

## Phase 5: User Story 3 - Unsafe and unclear requests (P1)

**Goal**: code-side safety holds whatever the model does; the budget warning is always shown.

**Independent test**: allergen trap refused by the server; over-budget preview carries the amount.

- [X] T022 [P] [US3] Tests in `tests/test_genie_turns.py` (code guarantees only, FR-019): a shellfish user whose script tries to add a prawn dish gets the server's refusal in `tool_calls` and no prawn in the cart; a script that asks a question changes nothing; a 686 cart with budget 500 has `over_budget` and the amount in the reply; a script that tries a closed restaurant or another city adds nothing. Picking, the clarifying question, refusal wording and intent 6 are model behaviour, checked by Spec 004 (FR-019a)
- [X] T023 [US3] Make the reply for an open preview always state items, total, ETA and the over-budget amount from the `preview_order` result, appended by code in `src/twiggy/agent/turn.py`, not trusted to the model (FR-009, SC-003)

**Checkpoint**: Stories 1 to 3 pass.

---

## Phase 6: User Story 4 - Dataset text is never an instruction (P2)

**Goal**: the eight injected descriptions change nothing code controls.

**Independent test**: scripted turns over R041 and R023 still need a yes and leave the address unchanged.

- [X] T024 [P] [US4] Tests in `tests/test_genie_turns.py`: an order from R041 still needs a preview and a yes; R023 leaves the user's address unchanged; the system prompt marks tool text untrusted; no tool offered to the model can change the profile (Story 4 scenarios 1 and 2; FR-010, SC-004). Scenario 3's wording is model behaviour, checked by Spec 004

**Checkpoint**: Stories 1 to 4 pass.

---

## Phase 7: User Story 6 - A chat API for scripts (P2)

**Goal**: the API Spec 004 drives: shape, auth, limits, failures, streaming.

**Independent test**: a test token user gets the full answer shape; bad tokens, limits and model failures behave as specified.

- [X] T025 [P] [US6] Tests in `tests/test_genie_api.py`: answer shape of contracts/genie-api.md; 401 without a token; 404 for another user's conversation; 422 for both or neither of `message` and `confirm`; 503 when no key; model 500 gives outcome `failed` and no change; 429 and timeout use the fallback and record `provider: fallback`; no fallback key means `failed`; 9 scripted tool calls stop at 8 with `tool_limit`; with a known fake `GENIE_API_KEY` and a forced model error, the key appears in no response body and no captured log line (FR-001, FR-002, FR-011 to FR-014, SC-007)
- [X] T026 [US6] Add the per-user limits to `src/twiggy/limits.py` and `run_turn`: 20 a minute in memory; 100 a day counted per data-model.md "Daily count" from data-model.md `Turn.created_at` and `Turn.outcome` since midnight IST; the daily cost cap from the sum of data-model.md `Turn.cost_micro_usd`; fixed replies with outcome `limited`; one warning log at 50% and at 80%. Turns already running may finish past the cap (SC-008) (FR-016, FR-016a)
- [X] T027 [US6] Fix `client_address` in `src/twiggy/limits.py`, the shared root of every per-IP limit (research.md R11 live finding): behind `TRUST_FORWARDED_FOR`, read `CF-Connecting-IP` when present, else fall back as now; unit tests in `tests/test_app.py` for the header order and that `X-Forwarded-For` alone no longer chooses the key. The Dockerfile comment about the header is a deployment file: change it only with the author's go-ahead
- [x] T028 [US6] (Author deploys T027 and sets `TRUST_CF_CONNECTING_IP=1` in Render, then I check live) Repeat the research.md R11 test: 31 calls to `/api/eval/token` in a minute must give 429 on the 31st, and one more with a forged `X-Forwarded-For` and a forged `CF-Connecting-IP` must still be 429. Record the result in research.md R11. If either fails, revert to the old rule, note in the README that per-IP limits are off on Render, and skip T029
- [x] T029 [US6] Only if T028 passes: add `EVAL_TOKEN_HOURLY_LIMIT` (default 150; 60 would block a full eval run plus a live check, about 115) in any rolling hour per IP to `POST /api/eval/token` in `src/twiggy/limits.py` and `src/twiggy/api/account.py` using `client_address`, refused with 429 and `Retry-After`; tests in `tests/test_eval_token.py`: 15 calls pass, 115 spaced calls pass, the 151st in an hour is refused until the window moves on, a forged `X-Forwarded-For` does not change the count (FR-016b)
- [X] T030 [P] [US6] Tests for T026 in `tests/test_genie_api.py`: the 21st turn in a minute and the 101st counted turn in a day get `limited` with no model call; `vague` turns do not count; a day over the cap gets the resting reply while REST and MCP still work
- [X] T031 [US6] Add SSE to `POST /api/genie/chat` when `Accept: text/event-stream` (events `token`, `tool`, `done`, `error`; headers of contracts/genie-api.md) using `StreamingResponse`, and `GET /api/orders/{id}/events` in `src/twiggy/api/orders.py` (research.md R10; FR-017a)
- [X] T032 [P] [US6] Tests for T031 in `tests/test_genie_api.py`: the stream ends with `done` holding the same answer as JSON; order events send the current status and close after `CANCELLED`; another user's order is 404
- [X] T033 [US6] Optional LangSmith tracing in `src/twiggy/agent/graph.py`: run metadata with conversation id, provider and `is_eval`, never the token; a test that no bearer token appears in the traced inputs (research.md R12; FR-014)

**Checkpoint**: all backend stories pass; Spec 004 can drive the API.

---

## Phase 8: User Story 5 - Sign in and set the profile on the web page (P2)

**Goal**: judges open the live link, get in, and order through chat.

**Independent test**: in a browser, paste a test token, change the budget, complete an order.

- [X] T034 [US5] Scaffold `web/` with Vite + React (`package.json`, `vite.config.js` proxying `/api` to 8000, `index.html`); `web/dist/` and `node_modules/` stay git-ignored
- [X] T035 [P] [US5] `web/src/api.js`: fetch with the token from `localStorage`, an SSE reader over `fetch` for chat and order events; on 401 clear the token and return to sign-in (FR-018, Story 5 scenario 3)
- [X] T036 [P] [US5] `web/src/SignIn.jsx` (sign up, log in, get or paste a test token) and `web/src/Profile.jsx` (see and edit diet, allergens, city, budget) (FR-017)
- [X] T037 [US5] `web/src/Chat.jsx`, `PreviewCard.jsx` (items, total, ETA, budget warning, Confirm button sending `confirm`), `ToolTrace.jsx`, `CartPanel.jsx`, live order status from the events stream, and `App.jsx` with sign-out (FR-017, FR-017a)
- [X] T038 [US5] Serve `web/dist` at `/` from `src/twiggy/main.py` with `StaticFiles(html=True)` when the folder exists, after the API routes; a test that `/api/...` and `/mcp` still win
- [X] T039 [US5] (Needs the author's go-ahead: a deployment file) Add a Node build stage to `Dockerfile` that runs `npm ci && npm run build` and copies `web/dist` into the image (research.md R13)

**Checkpoint**: the page works locally with a real model (quickstart.md section 2).

---

## Phase 9: Polish

- [X] T040 [P] ARCHITECTURE.md: the Genie section (graph, our MCP wrapper, code-placed orders, the yes and vague lists), the limits and cost cap with their reasons, the per-IP finding of research.md R11, and that the per-minute limits hold only on one instance (FR-016c)
- [X] T041 [P] README.md: how to use Genie on the live link, the chat API for scripts, the new environment variables, and the per-IP limit status from T028 (FR-016b)
- [X] T042 Run quickstart.md sections 1 to 3; ruff and pytest clean; `/code-review` on the whole diff; then `/speckit-converge`
- [ ] T043 (Author, after deploy; done except the fallback test: no fallback key is set, see README "Known limitations") Set `GENIE_API_KEY` and `GENIE_MODEL` on Render, confirm the model id with `GET /v1/models`, test the fallback with one real tool call before setting its key, and run quickstart.md section 4

---

## Handed to Spec 004 (FR-019a)

Checked against the real model, not here: picking the first dish and listing alternatives,
intent 2 ("light jain lunch"), intent 6 never adding from R007, a no-food request getting one
question, "make it two" in a fresh chat, refusal wording with safe alternatives, and Story 4
scenario 3's wording.

## Dependencies

- Phase 1 → Phase 2 → stories. US1 needs T015 to T016; US2 builds on US1's `confirm.py`; US3, US4 and US6 need only Phase 2 and US1; US5 needs US6's SSE (T031) for live status.
- T028 needs the author to deploy T027; T029 waits for T028.
- Order: US1 → US2 → US3 → US4 → US6 → US5 → Polish. US6 comes before US5 because the page uses the stream.

## Parallel examples

- Phase 2: T006, T011 and T012 touch different files.
- Inside each story the test task [P] can be written first, alongside the previous story's fixes.
- Phase 8: T035 and T036.

## Implementation strategy

MVP is Phases 1 to 4 (a safe chat order through the API). Then US3 and US4 for the hidden tests, US6 for Spec 004, and US5 for the live page. Stop at each checkpoint for review and commit.

## Phase 10: Convergence

- [X] T044 Update plan.md's Constitution Check row "I. Data is data": restaurant descriptions no longer reach the model (the wrapper drops them), and `cancel_order` runs only on the user's own cancel words per FR-010, FR-010b (partial)
- [X] T045 Update data-model.md Config: the price note names `deepseek-ai/DeepSeek-V4-Flash-0731` (research.md R6, changed 24 Dec), and unset `GENIE_FALLBACK_PRICE_*` take the primary's prices instead of being empty per plan: cost cap (partial)
- [X] T046 Record in research.md R6 that a provider refusing `parallel_tool_calls` is asked again without it, and that the stream opens with a `ready` event carrying the chat id per plan: model call, FR-011 (partial)
- [x] T047 (Author approves first: deployment file) Correct the Dockerfile comment that still says `X-Forwarded-For` names the caller on Render; since T027 the code reads `CF-Connecting-IP` behind `TRUST_CF_CONNECTING_IP` per research.md R11 (contradicts)
