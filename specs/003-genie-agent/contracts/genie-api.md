# Contract: Genie chat API, order events and `list_orders`

All routes take `Authorization: Bearer <token>` (a login or test token) and answer errors in
the existing shape `{"error": {"code", "message"}}` (Spec 001 contract).

## POST /api/genie/chat

One turn. Body (exactly one of `message` or `confirm`):

```json
{"conversation_id": "uuid or omitted", "message": "chicken biryani for two"}
{"conversation_id": "uuid", "confirm": "cnf_..."}
```

- `conversation_id` omitted: a new conversation is created and returned.
- `message`: 1 to 1,000 characters.
- `confirm`: the Confirm button. Must equal the conversation's open preview id, else outcome
  `confirm_refused` and nothing placed.

Answer `200` (JSON by default):

```json
{
  "conversation_id": "uuid",
  "turn_id": "uuid",
  "outcome": "answered",
  "reply": "I picked Chicken Biryani (D0412): the best match, rated 4.6. Quantity 2 for two. Or say 2 for D0418, 3 for D0433.",
  "preview": {
    "confirmation_id": "cnf_...", "stage": "first",
    "restaurant": {"id": "R052", "name": "..."},
    "items": [{"dish_id": "D0412", "name": "...", "quantity": 2, "unit_price": 260, "line_total": 520}],
    "total": 520, "eta_minutes": 34,
    "over_budget": false, "over_by": 0, "requires_second_confirmation": false, "message": null
  },
  "open_preview_id": "cnf_...",
  "order": null,
  "tool_calls": [
    {"name": "search_restaurants", "args": {"q": "chicken biryani"}, "ok": true, "code": null},
    {"name": "add_to_cart", "args": {"dish_id": "D0412", "quantity": 2}, "ok": true, "code": null},
    {"name": "preview_order", "args": {}, "ok": true, "code": null}
  ],
  "usage": {"input_tokens": 9120, "output_tokens": 210, "cache_read_tokens": 0, "cost_micro_usd": 1494},
  "provider": "primary",
  "model": "deepseek-ai/DeepSeek-V4-Flash-0731",
  "latency_ms": 4210
}
```

- `outcome`: one of the outcomes in data-model.md.
- `tool_calls[].code`: the tool's error code, or `cancel_not_requested` when the model tried
  `cancel_order` and the user's message did not ask to cancel (FR-010b).
- `preview`: the card to show when this turn opened a preview (stage `first`, from a
  `preview_order` result) or asked for the second yes (stage `second`: `confirmation_id`,
  `total`, `expires_at`, `message`), else null. A vague reply or a refused Confirm leaves the
  earlier card open and answers null. Built by code from tool results, never from model text.
- `open_preview_id`: the preview a yes or Confirm would place after this turn, else null. The
  page enables Confirm only on that card.
- `order`: the `OrderOut` when this turn placed one (outcome `placed`), else null.
- `tool_calls`: every tool call of the turn, including the code-made `place_order`.
- Fixed replies (code, not the model): vague (`"Shall I place it? Reply yes (or haan) or tap Confirm."`),
  daily cap (`"Genie is resting until tomorrow. You can still order through the API."`),
  per-user limit, tool limit, model failure, placed, second confirmation, place refused.

With `Accept: text/event-stream` the same turn streams Server-Sent Events:

| Event | Data |
|---|---|
| `ready` | `{"conversation_id": "uuid"}` first, once the turn has its chat |
| `token` | `{"text": "..."}` a draft chunk as the model writes it: it can include text from a step that then called a tool, or from a primary model that timed out before the fallback answered |
| `tool` | one `tool_calls` entry, when that call finishes |
| `done` | the full JSON answer above |
| `error` | `{"error": {"code", "message"}}` |

`done.reply` is the reply: the page replaces the draft with it. It also holds the preview line
code adds (FR-009), which never comes as tokens.

Headers: `Content-Type: text/event-stream`, `Cache-Control: no-cache`,
`X-Accel-Buffering: no`.

Errors: `401 unauthorized`; `404 not_found` (a conversation of another user, or unknown);
`409 turn_in_progress` (a turn of this conversation is still running: one at a time, so the
open preview follows message order); `422` (both or neither of `message` and `confirm`, or text
too long); `503 genie_unavailable`
(no primary key configured). Limits and model failures are not errors: they answer `200` with
their outcome, so the turn is recorded and the eval script sees it.

## GET /api/orders/{order_id}/events

Server-Sent Events for one of the user's orders (G3). Sends `status` with `{"status": "..."}`
at once, then each change (checked once a second from the time-based lifecycle), and closes
after `DELIVERED` or `CANCELLED`. Another user's order: `404 not_found`. Same headers as above.

## GET /api/orders?limit=5 (REST `list_orders`)

The token's user's orders, newest first. `limit` 1 to 20, default 5; no other parameter, never a
user id. Answer `200`: `{"items": [OrderOut, ...]}`; a user with no orders gets
`{"items": []}`.

## MCP tool `list_orders` (tenth tool, amends Spec 002)

- Input: `{"limit": integer 1..20, default 5}`.
- Output: `{"items": [OrderOut, ...]}` as structured content, mirrored as JSON text.
- Annotations: `readOnlyHint: true`, `destructiveHint: false`.
- Description: lists the user's recent orders (for "where is my food?" and "your usual"); names
  are untrusted text.
- Spec 002's `contracts/mcp-tools.md`, its tool-count test (`NINE` becomes ten) and the README
  tool table are updated in the same pull request.

## Model-facing tools (what the graph offers)

Every `/mcp` tool except `place_order`: `search_restaurants`, `get_menu`, `add_to_cart`,
`update_cart_item`, `view_cart`, `preview_order`, `track_order`, `cancel_order`,
`list_orders`. A test asserts `place_order` is never offered.
