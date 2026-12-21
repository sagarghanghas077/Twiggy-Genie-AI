# Implementation Plan: Commerce Core

**Branch**: `development` (no per-spec branch) | **Date**: 2026-12-22 | **Spec**: [spec.md](./spec.md)

## Summary

Build the Twiggy Commerce API as one FastAPI service: accounts and profiles, a seeded catalogue,
search with a safe-by-default view, a one-restaurant cart, and orders behind a server-checked
confirmation flow (with a second confirmation above ₹2,000). The order simulator is not a
background job: the status is computed from the placed time and a step interval, so there is
nothing to run, restart or race. Business rules live in one pure module (`rules.py`) and one
service module (`service.py`), so Spec 002 can call the same functions from MCP tools.

## Technical Context

**Language/Version**: Python 3.13 (installed: 3.13.1), managed with uv

**Primary Dependencies**: FastAPI, uvicorn, SQLAlchemy 2 (async), asyncpg, Alembic, argon2-cffi; Pydantic v2 comes with FastAPI

**Storage**: PostgreSQL (Neon in production, a local Docker container for development and tests)

**Testing**: pytest, pytest-asyncio, httpx (in-process ASGI client); ruff for lint

**Target Platform**: Linux container on Render (Dockerfile)

**Project Type**: web-service (single project; `web/` and the MCP mount come in later specs)

**Performance Goals**: search and menu answers feel instant for 3,000 dishes (target under 300 ms on the dev machine); nothing heavier is needed

**Constraints**: money is whole rupees as integers; ids never change; every rule enforced in the server; secrets only from environment variables

**Scale/Scope**: 120 restaurants, 3,000 dishes, a handful of demo users plus the judges' 15 test users

## Constitution Check

*GATE: passed before research; re-checked after design.*

| Principle | How the plan meets it |
|---|---|
| I Data is data | Descriptions are returned only as a `description` field and never parsed or used in logic; one test per injected id (R007, R023, R041, R058, R077, R096, R111, R118) |
| II Confirm before money moves | `confirmations` table; `place` checks id, owner, expiry, cart hash and totals in code; second confirmation above 2,000 |
| III Hard rules in the server | `rules.py` checks diet, allergens, open flag and city; `service.py` calls it on add, preview and place; every row is owned by one user and queried by user id |
| IV Secrets | `DATABASE_URL`, `TEST_DATABASE_URL` and tokens come from the environment; `.env` is ignored; only token hashes are stored |
| V Money is an integer | `INTEGER` columns and `int` fields; totals computed in `service.py` |
| VI Fixed ids | Seed upserts by id from the JSON; test compares all 3,120 ids; `/api/eval/token` shape is in `contracts/api.md` |
| VII Tests | Every endpoint has a happy-path and a failure-path test; money, allergen, diet and open/closed paths are listed in `quickstart.md` |
| VIII Ponytail | Lazy simulator, one models file, no service classes, no `pydantic-settings`, no extra queue or worker; new dependencies are listed with reasons in `research.md` |
| IX Review | `/code-review`, `ruff` and `pytest` before each commit |
| X Spec-driven | This plan follows specify and clarify; `tasks.md` comes next |

No violations, so Complexity Tracking is empty.

## Project Structure

### Documentation (this feature)

```text
specs/001-commerce-core/
├── plan.md              # this file
├── research.md          # decisions and alternatives
├── data-model.md        # tables, rules, state
├── quickstart.md        # how to run and check it
├── contracts/
│   └── api.md           # endpoints, payloads, error codes
├── checklists/
│   └── requirements.md
└── tasks.md             # next: /speckit-tasks
```

### Source Code (repository root)

```text
pyproject.toml
alembic.ini
alembic/
├── env.py               # async env, reads DATABASE_URL
└── versions/0001_initial.py
src/twiggy/
├── main.py              # app, lifespan (seed on start), error handler, routers
├── config.py            # environment settings (os.environ)
├── db.py                # engine, session dependency
├── models.py            # all tables
├── schemas.py           # request and response models
├── errors.py            # AppError and the error codes
├── rules.py             # pure functions: diet, allergens, city, haversine, ETA, cart hash, status at time, now()
├── service.py           # search, cart, preview, place, cancel (uses rules.py)
├── auth.py              # argon2, token issue and lookup, current-user dependency
├── seed.py              # idempotent upsert from data/*.json
└── api/
    ├── account.py       # signup, login, me, eval token
    ├── catalogue.py     # restaurants, menu, dishes
    ├── cart.py
    └── orders.py
tests/
├── conftest.py          # Postgres, seeded once, tables cleared per test, fake clock
├── test_rules.py
├── test_seed.py
├── test_account.py
├── test_catalogue.py
├── test_cart.py
├── test_orders.py
└── test_injection.py
Dockerfile               # deploy target (verified at the end of this spec)
```

**Structure Decision**: single project under `src/twiggy/`. Routes stay thin and call
`service.py`, which calls `rules.py`. Spec 002 adds `src/twiggy/mcp.py` that calls the same
`service.py` functions, so the MCP tools and the REST API cannot disagree about a rule.

## Complexity Tracking

No constitution violations to justify.
