# Contract: `POST /api/eval/token` (optional fixed clock)

Unchanged for every existing caller: the brief's body and the one-key answer stay as they are.

## Request

```json
{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": null, "clock": "13:00"}
```

- `clock`: optional string `HH:MM`, 00:00 to 23:59 (two digits each). Absent or null: the user
  gets the real clock.
- Anything else (`"24:00"`, `"9:00"`, `"13:60"`, `"noon"`, a number) → **422**, the same error
  shape as any other invalid field; no user is created.

## Response

`200 {"token": "..."}`: unchanged; the clock is never echoed.

## What the clock changes

- Only the meal slot Genie sees and records for this user's turns.
- Never: order status, confirmation expiry, token expiry, rate limits, the daily cap, or any
  other rule; those read the real clock.

## Where it is not accepted

`POST /api/auth/signup` and profile updates: a `clock` key is not stored (test proves it).
