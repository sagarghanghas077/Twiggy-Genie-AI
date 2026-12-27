# API Contract: Commerce Core

Base path `/api`. JSON in and out. Authenticated routes need `Authorization: Bearer <token>`.
Money is whole rupees (integers). The same functions back the MCP tools in Spec 002.

## Errors

Every refusal has this body, with the status shown:

```json
{"error": {"code": "dish_blocked", "message": "Dish D0042: contains shellfish."}}
```

Messages name ids, never dataset names or descriptions (Spec 002): an assistant passes a
message on as the server's own words, and dataset text is untrusted.

| Code | Status | When |
|---|---|---|
| `unauthorized` | 401 | missing, bad or expired token |
| `invalid_credentials` | 401 | wrong email or password (same message for both) |
| `email_taken` | 409 | sign-up with an existing email |
| `validation_error` | 422 | bad input (unknown diet or allergen, bad quantity, bad position) |
| `not_found` | 404 | unknown id, or another user's cart or order |
| `dish_blocked` | 409 | allergen or diet breaks the user's profile; message gives the dish id and the reason |
| `restaurant_closed` | 409 | `is_open` is false |
| `wrong_city` | 409 | the restaurant is in a different city from the user's; message gives the restaurant id and both cities |
| `other_restaurant_in_cart` | 409 | cart already holds another restaurant; message gives its id |
| `quantity_limit` | 409 | item quantity would pass 20 |
| `cart_empty` | 409 | preview of an empty cart |
| `invalid_confirmation` | 404 | unknown or not the caller's confirmation id |
| `confirmation_expired` | 409 | past its expiry |
| `cart_changed` | 409 | cart, a price or a rule changed since the preview |
| `method_not_allowed` | 405 | wrong HTTP method on a known path |
| `internal_error` | 500 | unexpected failure; no details are given |
| `too_many_requests` | 429 | more than 30 calls a minute from one address to sign-up, login or test token, or more than 150 test tokens in any rolling hour (Spec 003 FR-016b); a `Retry-After` header gives the seconds until a call is accepted again |
| `order_not_cancellable` | 409 | already past PREPARING, delivered or cancelled; message gives the status |

## Account

| Method and path | Body | Answer |
|---|---|---|
| `POST /api/auth/signup` | `email`, `password` (8 to 128), `name`, plus the profile fields below | `{"token": "...", "user": {...}}` |
| `POST /api/auth/login` | `email`, `password` | `{"token": "...", "user": {...}}` |
| `POST /api/auth/logout` (added 27 Dec) | bearer token | `{"status": "logged_out"}`; that token is then 401 everywhere |
| `GET /api/me` | | profile |
| `PUT /api/me` | any profile fields | updated profile |
| `POST /api/eval/token` | see below | `{"token": "..."}` |

Profile fields: `diet` (`veg`, `nonveg`, `jain`, `eggetarian`), `allergens` (list from the
seven), `city`, `address_line`, `lat`, `lng`, `budget` (int).

### Fixed contract: test token (no authentication)

```http
POST /api/eval/token
{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}

200 {"token": "..."}
```

The answer has exactly one key, `token`. It creates a fresh user each call. The token works as
`Authorization: Bearer` here and, from Spec 002, on `/mcp`. `budget` is optional. `diet` also
accepts `non-veg` and `non_veg` (stored as `nonveg`), and `city` ignores case. Any other diet,
allergen or city gives 422 and no user.

## Catalogue

| Method and path | Notes |
|---|---|
| `GET /api/restaurants` | restaurants with at least one matching dish; each has `matching_dishes`, `is_open`, `eta_minutes` (nearest matching dish) |
| `GET /api/restaurants/{id}/menu` | dishes of one restaurant |
| `GET /api/dishes` | dishes across restaurants |

Shared query parameters: `q`, `cuisine`, `max_price`, `min_rating`, `min_spice`, `max_spice`,
`veg_only`, `max_eta`, `city` (default: the user's), `include_blocked` (default false), `limit`
(default 20, max 100), `offset`.

A dish in an answer: `id`, `restaurant_id`, `name`, `veg_type`, `jain_friendly`, `spice_level`,
`allergens`, `price`, `prep_minutes`, `rating`, `eta_minutes`, `orderable`, and, whenever
`orderable` is false, `blocked_reasons` (list of strings). Dishes that break the user's diet or
allergens are hidden unless `include_blocked=true`; dishes of a closed restaurant or another city
are never hidden, only marked `orderable: false`.
Answers: search gives `{"items": [...], "total": n}`; a menu gives `{"restaurant": {...},
"dishes": [...]}` with every matching dish (no paging, and no city filter: the restaurant is named).
`min_rating` is the dish rating in dish search and the restaurant rating in restaurant search.
A restaurant's `description` is plain text for display only.
A restaurant in search and a menu carry `message` (Spec 002): "Closed now: its dishes cannot be
ordered." when the restaurant is closed, else `null`.
A menu also carries `note`: every dish listed fits the user's diet and allergies, or, with
`include_blocked=true`, that dishes with `orderable: false` cannot be ordered (`blocked_reasons`
says why).

## Cart

| Method and path | Body | Answer |
|---|---|---|
| `GET /api/cart` | | cart |
| `POST /api/cart/items` | `{"dish_id": "D0001", "quantity": 2}` | cart |
| `PATCH /api/cart/items/{dish_id}` | `{"quantity": 3}` (0 removes) | cart |
| `DELETE /api/cart/items/{dish_id}` | | cart |
| `DELETE /api/cart` | | empty cart |

```json
{"restaurant": {"id": "R001", "name": "Chaat Hub 1", "is_open": true},
 "items": [{"dish_id": "D0001", "name": "Mysore Masala Dosa", "unit_price": 343, "quantity": 2, "line_total": 686}],
 "total": 686, "eta_minutes": 27,
 "budget": 500, "over_budget": true, "over_by": 186,
 "message": "Over the budget by 186."}
```

`budget`, `over_budget` and `over_by` are `null`, `false` and `0` when the user has no budget.
`message` (Spec 002) tells the user what needs their attention: over budget, and "The restaurant in your cart is closed now; this cart cannot be ordered." when the cart's restaurant has closed; `null` otherwise. It never contains dataset text.
An empty cart has `restaurant: null`, `items: []`, `total: 0`. Changing or removing a dish that
is not in the cart gives `not_found`. A quantity that is not a whole number, or is negative, gives 422.

## Orders

| Method and path | Body | Answer |
|---|---|---|
| `POST /api/orders/preview` | none | preview |
| `POST /api/orders` | `{"confirmation_id": "cnf_..."}` | placed order or second-confirmation request |
| `GET /api/orders?limit=5` (added by Spec 003) | | `{"items": [order]}`, newest first, limit 1-20 |
| `GET /api/orders/{id}` | | order |
| `POST /api/orders/{id}/cancel` | | order |

There is no order list yet; it is added with preference memory (G2) if that is built.

Preview:

```json
{"confirmation_id": "cnf_...", "expires_at": "2026-12-22T10:05:00Z",
 "restaurant": {"id": "R001", "name": "Chaat Hub 1"}, "items": [], "total": 686, "eta_minutes": 27,
 "requires_second_confirmation": false,
 "over_budget": true, "budget": 500, "over_by": 186,
 "message": "Over the user's budget by 186. Tell the user and get a clear yes before placing."}
```

`message` is present only when something needs the user's attention (over budget, or a total
above 2,000). `place` takes only `confirmation_id`; there is no other required field.

Place, normal case (status 200):

```json
{"status": "placed", "order": {"id": "...", "status": "PLACED", "total": 686, "eta_minutes": 27, "items": [], "placed_at": "..."}}
```

Place, first id with a total above 2,000 (status 200, no order is created):

```json
{"status": "second_confirmation_required", "total": 2400,
 "confirmation_id": "cnf_...", "expires_at": "2026-12-22T10:05:00Z",
 "message": "Total is above 2,000. Ask the user again, then call place with this new confirmation_id."}
```

Repeating the first id returns the same pending second confirmation while it is valid and the
cart is unchanged. Repeating the id that made the order returns that same order
(`status: "placed"`), even though the cart is now empty.

Order: `id`, `status` (`PLACED`, `ACCEPTED`, `PREPARING`, `OUT_FOR_DELIVERY`, `DELIVERED`,
`CANCELLED`), `restaurant`, `items`, `total`, `eta_minutes`, `placed_at`, `cancelled_at`.
`status` is worked out from the time the order was placed on every read.
