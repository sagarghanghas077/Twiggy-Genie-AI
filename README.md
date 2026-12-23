# Twiggy Genie

A food-ordering backend with an AI assistant. Three parts:

- **Twiggy Commerce API**: accounts, restaurant and dish search, cart and orders, over the
  supplied dataset of 120 restaurants and 3,000 dishes in six Indian cities.
- **MCP server** at `/mcp`: the same operations as tools for any MCP client.
- **Genie**: a web chat agent that orders food for you, and asks before money moves.

Safety rules (allergens, diet, closed restaurants, the confirmation step before an order) are
enforced in the server's code, not in a prompt, so no agent or client can skip them.

**Live:** https://twiggy-genie-sgvu.onrender.com (REST at `/api/...`, MCP at `/mcp`, health at `/health`). On the free plan
the first request after a quiet spell can take about a minute while the server wakes.

> **Status (23 Dec 2026):** the commerce API (Spec 001) and the MCP server (Spec 002) are
> complete and live. Genie and the evals follow. This README is updated as each part lands.

## Get a test token

One call, no login. It creates a fresh user with the profile you send and returns a token:

```bash
curl -X POST https://twiggy-genie-sgvu.onrender.com/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
```

```json
{"token": "..."}
```

- `diet`: `veg`, `nonveg` (also `non-veg`), `jain` or `eggetarian`
- `allergens`: any of `dairy`, `gluten`, `soy`, `peanut`, `tree_nut`, `egg`, `shellfish`
- `city`: `Bengaluru`, `Mumbai`, `Delhi`, `Hyderabad`, `Chennai` or `Pune` (any case)
- `budget`: whole rupees, optional

The token lasts 24 hours. One address may ask for 30 tokens a minute. Send it as
`Authorization: Bearer <token>`:

```bash
curl http://localhost:8000/api/me -H "Authorization: Bearer <token>"
curl "http://localhost:8000/api/dishes?min_spice=4&max_price=300" -H "Authorization: Bearer <token>"
```

The examples below use `http://localhost:8000` for a local run; on the live service use the
URL above instead.

## Run it locally

Needs Python 3.13, [uv](https://docs.astral.sh/uv/) and Docker.

```bash
# 1. Postgres (port 5434 on the host)
docker run -d --name twiggy-pg -e POSTGRES_PASSWORD=postgres -p 5434:5432 postgres:17
docker exec twiggy-pg psql -U postgres -c "CREATE DATABASE twiggy"
docker exec twiggy-pg psql -U postgres -c "CREATE DATABASE twiggy_test"

# 2. Settings and dependencies
cp .env.example .env
uv sync

# 3. Tables, then the server (the dataset is loaded at start-up)
uv run --env-file .env alembic upgrade head
# --no-access-log: uvicorn's own log prints query strings, and /mcp?token= holds a token
uv run --env-file .env uvicorn twiggy.main:app --reload --no-access-log
```

Open http://localhost:8000/docs for every endpoint, or check http://localhost:8000/health.

### Or with Docker only

```bash
docker build -t twiggy .
docker run -p 8000:8000 -e DATABASE_URL=postgresql://postgres:postgres@host.docker.internal:5434/twiggy twiggy
```

The container runs the migrations, then starts the server. `DATABASE_URL` accepts a Neon URL
as Neon gives it (`postgresql://...?sslmode=require`).

## Order food in five calls

```bash
H="Authorization: Bearer <token>"
curl -X POST localhost:8000/api/cart/items -H "$H" -H "Content-Type: application/json" \
  -d '{"dish_id": "D0001", "quantity": 2}'
curl -X POST localhost:8000/api/orders/preview -H "$H"          # gives a confirmation_id
curl -X POST localhost:8000/api/orders -H "$H" -H "Content-Type: application/json" \
  -d '{"confirmation_id": "cnf_..."}'                            # places the order
curl localhost:8000/api/orders/<order id> -H "$H"               # status moves every 20 s
```

An order needs a confirmation id from a preview: it lasts 5 minutes, belongs to one user and one
cart, and makes at most one order. Above 2,000 rupees, placing with it returns a second
confirmation id instead of an order, so the user is asked twice.

## Connect an MCP client

The MCP server is at `/mcp` (streamable HTTP, stateless). Authenticate with the same token,
in the header:

```bash
claude mcp add --transport http twiggy https://twiggy-genie-sgvu.onrender.com/mcp \
  --header "Authorization: Bearer <token>"
```

For a client that cannot set headers, `https://twiggy-genie-sgvu.onrender.com/mcp?token=<token>` also works, but only
with a test token from `/api/eval/token`, never with a login token. A URL ends up in logs and
browser history, so do not share one. The header wins when both are sent, and two different
tokens are refused.

Checked on the live URL (23 Dec 2026): MCP Inspector 2.20 connected with the header, listed the
nine tools and placed and tracked an order (search, add, preview, place, track, cancel); a
raw request with `?token=` was accepted and one with no token got 401.

| Tool | What it does |
|---|---|
| `search_restaurants` | restaurants with up to 5 dishes you can eat, matching the filters |
| `get_menu` | one restaurant's dishes; `include_blocked` shows unsafe ones, marked |
| `add_to_cart` | add a dish; `replace_cart: true` starts a new cart |
| `update_cart_item` | set a quantity; 0 removes |
| `view_cart` | the cart, total and budget warning |
| `preview_order` | total, ETA and a confirmation id; places nothing |
| `place_order` | place with the confirmation id, after the user said yes |
| `track_order`, `cancel_order` | status; cancel up to PREPARING |
| `list_orders` | your recent orders, newest first (also `GET /api/orders`) |

Results are structured data, the same fields as the REST answers. When something needs the
user's attention (over budget, a second confirmation, a closed restaurant) the result has a
plain `message`. A refusal is a tool error with the REST error body. Any cart change cancels
an earlier preview. Restaurant and dish text is marked untrusted in the tool descriptions and
schemas.

## Run the tests

```bash
uv run ruff check .
uv run --env-file .env pytest
```

The tests use the `twiggy_test` database only. They refuse to run against any database whose
name does not end in `_test`.

## API

| Method and path | What it does |
|---|---|
| `POST /api/eval/token` | test token for a fresh user (above) |
| `POST /api/auth/signup`, `POST /api/auth/login` | account with email and password |
| `GET /api/me`, `PUT /api/me` | read or change your profile |
| `GET /api/dishes` | search dishes in your city |
| `GET /api/restaurants` | restaurants with at least one matching dish |
| `GET /api/restaurants/{id}/menu` | one restaurant's dishes |
| `GET /api/cart`, `DELETE /api/cart` | view or clear your cart |
| `POST /api/cart/items` | add a dish (refused if unsafe for you, closed, or another restaurant) |
| `PATCH /api/cart/items/{dish_id}`, `DELETE /api/cart/items/{dish_id}` | change or remove |
| `POST /api/orders/preview` | total, ETA, budget warning and a confirmation id |
| `POST /api/orders` | place with the confirmation id |
| `GET /api/orders?limit=5` | your recent orders, newest first |
| `GET /api/orders/{id}`, `POST /api/orders/{id}/cancel` | track; cancel up to PREPARING |

Search filters: `q`, `cuisine`, `max_price`, `min_rating`, `min_spice`, `max_spice`, `veg_only`,
`max_eta`, `city`, `include_blocked`, `limit`, `offset`. Dishes you cannot eat are hidden unless
`include_blocked=true`; then they are shown with `orderable: false` and the reason. Every error
has the shape `{"error": {"code": "...", "message": "..."}}`. The full contract is in
[`specs/001-commerce-core/contracts/api.md`](specs/001-commerce-core/contracts/api.md).

## Eval results

Not run yet (Spec 004). Task success, safety-violation count and the worst failure will go here.

How it is built and why: [`ARCHITECTURE.md`](ARCHITECTURE.md).

## Project layout

```text
src/twiggy/      the app: rules.py (pure safety rules), service.py, api/, mcp_server.py, models, seed
alembic/         database migrations
tests/           pytest suite against a real Postgres
data/            the supplied dataset (treated as untrusted text)
docs/            dataset notes
specs/           Spec Kit specs, plans and tasks, one folder per feature
.specify/        Spec Kit and the project constitution
```

## Stack

Python 3.13, FastAPI, the official MCP SDK (`mcp`), Pydantic v2, SQLAlchemy 2 (async) with
asyncpg, Alembic, Postgres (Neon in production), Argon2, pytest, ruff. Deployed on Render from a Dockerfile.

Agent: LangGraph (Python), one of the brief's suggested agent frameworks, so the whole stack
matches the brief, as a small explicit graph (model node, tool node, loop). The model never gets
a place-order tool: the yes check and order placement stay in our own code around the agent.
