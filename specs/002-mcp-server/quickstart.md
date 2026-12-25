# Quickstart: check the MCP server (Spec 002)

Prerequisites: the local setup from `specs/001-commerce-core/quickstart.md` (Docker Postgres
`twiggy-pg` on port 5434, `.env`), and `uv sync`.

## 1. Tests

```sh
uv run --env-file .env pytest            # all tests, Spec 001 and 002
uv run --env-file .env pytest tests/test_mcp.py tests/test_mcp_e2e.py
```

Expected: everything passes, including the token-in-logs test and the SDK-client test.

## 2. Run the server

```sh
uv run --env-file .env uvicorn twiggy.main:app --port 8000 --no-access-log
```

## 3. Raw calls with curl

```sh
TOKEN=$(curl -s -X POST localhost:8000/api/eval/token -H 'content-type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":400}' | jq -r .token)
H='accept: application/json, text/event-stream'

# nine tools
curl -s localhost:8000/mcp -H "$H" -H "authorization: Bearer $TOKEN" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' | jq '.result.tools[].name'

# same with the token in the URL (test tokens only)
curl -s "localhost:8000/mcp?token=$TOKEN" -H "$H" \
  -d '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' | jq '.result.tools | length'

# refused: no token
curl -s -i localhost:8000/mcp -H "$H" -d '{"jsonrpc":"2.0","id":3,"method":"tools/list"}' | head -1
```

Expected: nine names; `9`; `HTTP/1.1 401`.

## 4. Order in five tool calls

Call `tools/call` with these, each time reading the id the step before returned:

1. `search_restaurants` `{"q": "paneer", "max_price": 300}`: restaurants, each with up to 5 safe
   dishes. Pick a dish id from an open restaurant.
2. `add_to_cart` `{"dish_id": "<id>", "quantity": 1}`.
3. `preview_order` `{}`: total, ETA, `confirmation_id`.
4. `place_order` `{"confirmation_id": "<id>"}`: `status: "placed"` and the order.
5. `track_order` `{"order_id": "<id>"}`: `PLACED`, then later stages every 20 seconds.

Expected failures to try: `add_to_cart` with a peanut dish gives `isError: true` and
`dish_blocked`; `place_order` with `cnf_made_up` gives `invalid_confirmation`; changing the cart
after step 3 and then placing gives `cart_changed`.

## 5. A standard client

```sh
claude mcp add --transport http twiggy http://localhost:8000/mcp \
  --header "Authorization: Bearer $TOKEN"
```

Then ask it to find spicy veg food under 300 and order it; it must show the preview and wait for
your yes before placing. For the deployed service use the Render URL instead of localhost.

## 6. No token in the logs

Run step 3 with the server's log visible: the `/mcp` lines show the path only, never `?token=`
and never the header.
