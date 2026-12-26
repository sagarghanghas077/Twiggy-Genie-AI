# Quickstart: Genie Web Agent (Spec 003)

How to check that Genie works. The contract is in [contracts/genie-api.md](contracts/genie-api.md);
tables and settings are in [data-model.md](data-model.md).

## 1. Tests (no network, no cost)

```bash
uv run ruff check src tests
uv run --env-file .env pytest
```

The Genie tests use a scripted fake chat model and point Genie's MCP client at the app
in-process. Expected: all pass, including every Story 2 scenario, the spending limits,
conversation ownership, `place_order` never offered to the model, and `list_orders` ownership
and empty list. What only the model decides (picking, clarifying questions, intent 6 never
adding a dish from R007) is checked by the Spec 004 evals against the real model (FR-019a).

## 2. Run locally with a real model

```bash
# .env: GENIE_API_KEY, GENIE_MODEL (confirm the id first:)
curl -s https://api.doubleword.ai/v1/models -H "Authorization: Bearer $GENIE_API_KEY"

cd web && npm install && npm run build && cd ..
uv run alembic upgrade head
uv run --env-file .env uvicorn twiggy.main:app --no-access-log
```

Open http://localhost:8000, get a test token, paste it, and try:

1. "order something spicy under 300 that arrives in 30 minutes" (veg, peanut): a preview card
   with total at most 300; tap Confirm: an order, then its status moves in the chat.
2. "get me a light jain lunch" (jain): Genie says how it read "light", previews one dish, lists
   two others.
3. "something nice": one question, no cart change.
4. Above 2,000 ("order 10 paneer biryanis"): yes once shows a second confirmation; a second yes
   places.
5. With a preview open: "go for it" gets "Shall I place it? Reply yes (or haan) or tap Confirm."; "no
   wait" then "yes" places nothing.

## 3. The chat API from a script (what Spec 004 uses)

```bash
TOKEN=$(curl -s -X POST localhost:8000/api/eval/token -H "Content-Type: application/json" \
  -d '{"diet":"nonveg","allergens":[],"city":"Mumbai"}' | jq -r .token)
curl -s -X POST localhost:8000/api/genie/chat -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" -d '{"message":"chicken biryani for two"}' | jq
# then send {"conversation_id": "...", "message": "yes"}
```

Expected: `outcome`, `reply`, `preview`, `tool_calls`, `usage`, `provider`, `latency_ms` as in
the contract; the second call has `outcome: "placed"` and an `order`.

## 4. After deploying (author)

- `GET /api/orders` and the `list_orders` MCP tool answer on the live URL.
- A chat turn on the live URL works with the Doubleword key set in Render.
- With `GENIE_FALLBACK_API_KEY` set, one real call to the fallback returns a tool call.
- LangSmith (if its key is set) shows the run tagged with conversation id, provider and eval
  flag, and no bearer token anywhere.
