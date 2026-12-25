# Implementation Plan: Genie Web Agent

**Branch**: `development` (spec folder `003-genie-agent`) | **Date**: 2026-12-23 |
**Spec**: [spec.md](./spec.md)

## Summary

Add Genie, a chat agent, to the same service. A small explicit LangGraph graph (model node, tool
node, loop) drives a Doubleword model, with one optional fallback, through our own `/mcp` over
real HTTP with the user's token, so Genie passes the same authentication and scoping as any MCP
client. The model is offered every tool except `place_order`. Code outside the graph checks the
user's yes (an exact word list or a Confirm action) against the conversation's open preview and
places the order itself. Conversations, turns and the open preview live in two new Postgres
tables, which also give the per-user daily limit and a daily cost cap. A new read-only
`list_orders` operation joins REST, MCP (tenth tool) and Genie. A React + Vite page served by
FastAPI gives sign-in, profile, chat with a preview card and Confirm button, a tool trace, a cart
panel and live order status over Server-Sent Events. Every risky integration point was proven
with a throwaway prototype ([research.md](./research.md)).

## Technical Context

**Language/Version**: Python 3.13; TypeScript-free JavaScript (JSX) for the page, Node 24 to
build it

**Primary Dependencies**: existing FastAPI, Pydantic v2, SQLAlchemy 2 async, `mcp` 2.4.0
(client side via `httpx2`); new: `langgraph`, `langchain-openai` (reasons in research R14);
page: `react`, `react-dom`, `vite`, `@vitejs/plugin-react`

**Storage**: Postgres (Neon); new tables `conversations` and `turns`, migration `0002_genie`

**Testing**: pytest + pytest-asyncio; a scripted fake chat model (no network); Genie's MCP
client pointed at the app in-process with `httpx2.ASGITransport`

**Target Platform**: the same Linux container on Render; the page is static files served by
FastAPI at `/`

**Project Type**: web service plus a small single-page web app

**Performance Goals**: a turn within 15 s typically (SC-006); each tool call adds a few
milliseconds for the local HTTP hop

**Constraints**: no place-order tool for the model; 8 tool calls and 30 s per turn; daily spend
under the cap; model keys only in the environment; one instance (in-memory per-minute limit);
no deployment-file change without the author's go-ahead

**Scale/Scope**: about 6 Python modules (about 700 lines), one migration, about 8 small React
components, about 40 tests

## Constitution Check

*GATE: checked before research and again after design. Result: pass, no violations.*

| Principle | How the plan meets it |
|---|---|
| I. Data is data | Tool results reach the model as tool messages, without restaurant descriptions (the wrapper drops them, FR-010); the system prompt marks the rest of the dataset text untrusted; `cancel_order` runs only on the user's own cancel words (FR-010b); placing and the yes check never read model or dataset text; tests with injected descriptions (R9) |
| II. Confirm before money moves | No `place_order` tool for the model; code places only on an exact yes or a Confirm matching the open preview; second yes above 2,000; vague replies get a fixed question (R9) |
| III. Hard rules in the server | Genie uses `/mcp`, so every Spec 001 rule applies unchanged; Genie adds checks, never removes one (R2, R3) |
| IV. Secrets out of git | Model and LangSmith keys only in environment variables; `.env.example` lists names only; the bearer token stays in HTTP headers, never in traces or logs (R12) |
| V. Money is an integer | Order money unchanged (rupees); model prices, costs and the cap kept as integer US micro-dollars, as amended in constitution v1.1.0 (R6) |
| VI. Dataset ids fixed | No data change; `/api/eval/token` shape unchanged (only an hourly limit added, R11) |
| VII. Every tool has tests | `list_orders` gets REST and MCP happy and failure tests (ownership, empty); every Genie guardrail has a fake-model test |
| VIII. Ponytail first | Two new Python dependencies with stated reasons; reuses `/mcp`, `service.py`, `OrderOut`, the rate-limit pattern; no SSE or HTTP library added; JSONB for tool calls instead of a third table |
| IX. Review before commit | `/code-review`, ruff, pytest at each checkpoint |
| X. Spec-driven | specify, clarify, plan done; tasks, analyze, implement, converge next |

Post-design re-check: pass after constitution v1.1.0 (Principle V now names model spending in integer micro-dollars; found by `/speckit-analyze`). Two items need the author: the Dockerfile Node stage (a
deployment file, research R13) and confirming the model id and fallback key (R5, R6).

## Project Structure

### Documentation (this feature)

```text
specs/003-genie-agent/
├── plan.md              # this file
├── research.md          # R1-R14, prototype results
├── data-model.md        # conversations, turns, config, word lists
├── quickstart.md        # how to check it
├── contracts/
│   └── genie-api.md     # chat API, order events, list_orders (REST and MCP)
└── tasks.md             # next: /speckit-tasks
```

### Source Code (repository root)

```text
src/twiggy/
├── agent/
│   ├── __init__.py
│   ├── mcp_tools.py     # MCP client per turn, wrap tools, hide place_order, place_order for code
│   ├── graph.py         # StateGraph: model node, ToolNode, loop; recursion limit
│   ├── llm.py           # primary/fallback ChatOpenAI, 429/503/timeout fallback, cost
│   ├── confirm.py       # YES/VAGUE lists, normalise, open-preview rules, code-made placing
│   ├── prompt.py        # system prompt: words to filters, picking rule, untrusted data
│   └── turn.py          # one turn end to end: limits, confirm, graph, record, answer
├── api/
│   ├── genie.py         # POST /api/genie/chat (JSON or SSE)
│   └── orders.py        # + GET /api/orders, GET /api/orders/{id}/events
├── limits.py            # + per-user per-minute check, hourly limit for test tokens
├── models.py            # + Conversation, Turn
├── schemas.py           # + chat request/answer, OrderList
├── service.py           # + list_orders
├── mcp_server.py        # + list_orders tool (tenth)
├── config.py            # + GENIE_* settings
├── errors.py            # + genie_unavailable (503)
└── main.py              # + genie router, static page at /
alembic/versions/0002_genie.py
web/                     # React + Vite
├── index.html, package.json, vite.config.js
└── src/ (App, SignIn, Profile, Chat, PreviewCard, ToolTrace, CartPanel, api.js)
tests/
├── fake_model.py        # scripted chat model
├── test_genie_confirm.py   # Story 2, the word lists
├── test_genie_turns.py     # Stories 1, 3, 4, 6; limits; ownership; tool limit; failures
├── test_list_orders.py     # REST and MCP: ownership, empty, limit
└── test_mcp.py, test_mcp_e2e.py  # tenth tool in the tool count
```

**Structure Decision**: One service, as before. The agent is a package under `src/twiggy/` so
the walkthrough reads it as six short files, each with one job. The page lives in `web/` and is
served by the same FastAPI app, so there is one URL.

## Design notes

- **A turn** (`turn.py`): check the per-minute, per-day and daily-cost limits (fixed reply,
  no model call, if over) → load or create the conversation (owner checked) → `confirm.py`
  decides: place, vague reply, refuse a stale Confirm, or run the graph → after the graph, read
  its tool results to open or close the preview → record the turn → answer. The database
  session is closed while the graph runs.
- **Context**: the system prompt, the profile summary (diet, allergens, city, budget), any open
  preview, and the last 10 turns' stored messages.
- **Placing** (`confirm.py`): opens its own MCP client with the user's token and calls
  `place_order` with the stored id; `placed` → reply with the order and stream its status;
  `second_confirmation_required` → open the new id as stage `second` and ask again; a refusal
  → close the preview and say a new preview is needed.
- **Page**: the token is kept in `localStorage` for the signed-in browser only, with sign-out
  clearing it (FR-018). Streams are read with `fetch`, not `EventSource`, because of the
  `Authorization` header.

## Complexity Tracking

No constitution violations to justify.
