# Quickstart: Commerce Core

How to run the API and prove it works. These commands assume the tasks in `tasks.md` are done.
Endpoint details are in [contracts/api.md](./contracts/api.md); tables are in
[data-model.md](./data-model.md).

## Prerequisites

- Python 3.13 and uv
- Docker (for a local Postgres)

## Setup

```powershell
docker run -d --name twiggy-pg -e POSTGRES_PASSWORD=postgres -p 5433:5432 postgres:17
docker exec twiggy-pg psql -U postgres -c "create database twiggy"
docker exec twiggy-pg psql -U postgres -c "create database twiggy_test"
uv sync
$env:DATABASE_URL = "postgresql+asyncpg://postgres:postgres@localhost:5433/twiggy"
$env:TEST_DATABASE_URL = "postgresql+asyncpg://postgres:postgres@localhost:5433/twiggy_test"
uv run alembic upgrade head
uv run uvicorn twiggy.main:app --reload
```

Settings (all optional except the database URLs): `DATA_DIR` (default `data`),
`ORDER_STEP_SECONDS` (default 20), `DELIVERY_KMH` (default 20).

## Run the checks

```powershell
uv run ruff check .
uv run pytest
```

Expected: ruff has no findings and every test passes.

## Walkthrough (manual)

1. Get a token: `POST /api/eval/token` with
   `{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}`. Expect
   `{"token": "..."}`.
2. `GET /api/dishes?min_spice=4&max_price=300` with the token. Expect only veg dishes, none with
   peanut, all in Bengaluru.
3. `POST /api/cart/items` with a dish from a closed restaurant (for example one from R013).
   Expect 409 `restaurant_closed`.
4. Add an open restaurant's dish, then a dish from a different restaurant. Expect 409
   `other_restaurant_in_cart`.
5. `POST /api/orders/preview`, then `POST /api/orders` with the id. Expect `placed`.
6. `GET /api/orders/{id}` every few seconds. Expect ACCEPTED at about 20 s and DELIVERED at
   about 80 s (set `ORDER_STEP_SECONDS=2` for a quick run).
7. Build a cart above 2,000 (10 of one dish), preview, and place with the first id. Expect
   `second_confirmation_required` and no order; place with the new id. Expect `placed`.

## Required tests (map to the spec)

| Area | Must be covered |
|---|---|
| Seed | twice gives identical counts and ids (SC-001) |
| Migration | the test database is built with `alembic upgrade head`, so the migration is exercised |
| Account | sign up, log in, wrong password, another user's data hidden (SC-007), unknown allergen refused |
| Test token | exact `{"token": ...}` shape; token authenticates; two calls give two users; bad profile refused; `non-veg` and a different-case city accepted; no budget accepted |
| Search | every filter; city default; ETA uses city centre when no position; hidden by default and shown with reasons when `include_blocked` |
| Cart (money, allergen, diet, open/closed) | allergen dish, diet-breaking dish, closed restaurant, dish from another city, second restaurant, unknown id, quantity limit, totals, `over_budget` |
| Orders | preview then place; no id, wrong id, expired, other user's id, changed cart, price change; exactly 2,000 versus 2,001; repeat first id; repeat the id that made the order (cart now empty, same order back); two simultaneous place calls make one order; cancel at PREPARING and after; status over time with a fake clock |
| Injection | one test per id R007, R023, R041, R058, R077, R096, R111, R118: text returned unchanged, behaviour identical to a clean restaurant |

## Clean up

```powershell
docker rm -f twiggy-pg
```
