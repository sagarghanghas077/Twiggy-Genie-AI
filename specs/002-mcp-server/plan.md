# Implementation Plan: MCP Server

**Branch**: `development` (spec folder `002-mcp-server`) | **Date**: 2026-12-23 |
**Spec**: [spec.md](./spec.md)

## Summary

Add a remote MCP endpoint at `/mcp` to the existing FastAPI service, with nine tools (the brief's
eight plus `update_cart_item`) that call Spec 001's service functions, so every rule stays in one
place. The official MCP SDK (`mcp` 2.4.0, `MCPServer`) runs in stateless streamable-HTTP mode with
JSON answers, behind a small ASGI gate that authenticates the bearer header or, for test tokens
only, `?token=`. Spec 001 changes in three small ways: search can list up to five safe dishes per
restaurant, `add_item` gains `replace`, and every cart change voids the user's unused
confirmation ids. Every integration point was proven with a throwaway prototype
([research.md](./research.md)).

## Technical Context

**Language/Version**: Python 3.13

**Primary Dependencies**: FastAPI, Pydantic v2, SQLAlchemy 2 async (existing); new: `mcp==2.4.0`
(reason in research R1)

**Storage**: Postgres (Neon); no schema change, no migration

**Testing**: pytest + pytest-asyncio, `httpx` ASGI client for raw JSON-RPC, `httpx2` (comes with
`mcp`) for one official-client test

**Target Platform**: Linux container on Render (same service as the REST API)

**Project Type**: web service

**Performance Goals**: a tool call costs what its REST route costs plus one token lookup

**Constraints**: stateless (no MCP session state); tokens never in logs; no rule outside
`service.py`/`rules.py`

**Scale/Scope**: nine tools, one new module (`mcp_server.py`), about 250 lines plus tests

## Constitution Check

*GATE: checked before research and again after design. Result: pass, no violations.*

| Principle | How the plan meets it |
|---|---|
| I. Data is data | Server instructions, tool descriptions and output-schema field descriptions mark dataset text untrusted; nothing reads it; tests for all eight injected restaurants through the tools (R9) |
| II. Confirm before money moves | `place_order` takes only a confirmation id; the six-step server check is reused unchanged; descriptions require the user's yes and a second yes above 2,000; any cart change voids open ids (R8, R10) |
| III. Hard rules in the server | Tools call `service.*` only; ids validated by pattern and by lookup; each call acts for the token's user (R4, R6) |
| IV. Secrets out of git | No new secret; tokens never logged (`--no-access-log`, path-only access log, test) (R11) |
| V. Money is an integer | Unchanged: tools return the service's integer totals |
| VI. Dataset ids fixed | No data change; `/api/eval/token` unchanged and its token works on `/mcp` |
| VII. Every tool has tests | Happy and failure path per tool; money, allergen, diet, open/closed through the tools (R12) |
| VIII. Ponytail first | Reuses service, schemas, auth lookup; one new dependency with a stated reason; no new table |
| IX. Review before commit | `/code-review`, ruff, pytest before each commit proposal |
| X. Spec-driven | specify, clarify, plan done; tasks, analyze, implement, converge next |

Post-design re-check: still pass. The ninth tool is the user's decision recorded in the spec's
Clarifications, not a constitution matter.

## Project Structure

### Documentation (this feature)

```text
specs/002-mcp-server/
├── spec.md
├── plan.md              # this file
├── research.md          # decisions R1-R12, each proven by prototype
├── data-model.md        # no new tables; new answer shapes and shared input aliases
├── quickstart.md        # how to check it by hand
├── contracts/
│   └── mcp-tools.md     # endpoint, auth table, nine tools, results and refusals
├── checklists/
│   └── requirements.md
└── tasks.md             # next: /speckit-tasks
```

### Source Code (repository root)

```text
src/twiggy/
├── mcp_server.py        # NEW: MCPServer, nine tools, the AppError-to-tool-error helper, McpGate
├── auth.py              # user_for_token() split out of current_user (one token check)
├── schemas.py           # Annotated input aliases; DishBrief, RestaurantHitWithDishes, McpRestaurantPage;
│                        #   "untrusted" field descriptions; message on CartOut, RestaurantHit, Menu
├── service.py           # search_restaurants(top_dishes), add_item(replace), _void_confirmations,
│                        #   message texts, _own_order accepts any string id
├── main.py              # /mcp route, session manager in lifespan, path-only access log
└── (api/, rules.py, models.py, db.py unchanged)

tests/
├── conftest.py          # session fixture that runs the MCP session manager once
├── test_mcp.py          # NEW: auth gate, headers, logs, every tool happy + failure, cart voiding
├── test_mcp_e2e.py      # NEW: official SDK client; search-to-delivered flow; eight injected restaurants
└── test_orders.py       # + REST "cart changed and changed back" gives cart_changed

Dockerfile               # uvicorn --no-access-log
README.md                # MCP section: connect with header (main) or ?token= (test tokens, don't share)
ARCHITECTURE.md          # MCP layer: gate, stateless transport, tools as thin wrappers
pyproject.toml, uv.lock  # mcp==2.4.0
```

**Structure Decision**: one new module beside the REST routers, because the tools are the same
kind of thin wrapper as `api/*.py`. It is named `mcp_server.py`, not `mcp.py`, which would shadow
the `mcp` package.

## Decisions confirmed by the author (2026-12-23)

1. **No prose summaries; a `message` field instead** (FR-007, FR-007a): structured result plus
   its JSON mirror. Results that need attention carry `message`: `CartOut.message` (over budget,
   closed restaurant), `RestaurantHit.message` and `Menu.message` (closed), and the existing
   `Preview.message`, `PlaceOut.message` and error `message` (R5).
2. **Library errors only for missing or wrongly typed inputs** (FR-009): `confirmation_id` and
   `order_id` are strings of 1 to 100 characters with no format rule, so every such id reaches
   the service and gets our own code; `_own_order` turns a non-UUID id into `not_found` (R6).

## Complexity Tracking

No constitution violations to justify.
