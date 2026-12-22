# Data Model: Commerce Core

All money columns are integer rupees. All ids from the dataset are text and never change.
`created_at` columns are UTC timestamps.

## Tables

### users
| Field | Type | Notes |
|---|---|---|
| id | uuid, PK | |
| email | text, unique | lower-case; test-token users get `eval-<random>@eval.invalid` |
| password_hash | text, null | null for test-token users |
| name | text | |
| is_eval | bool | true for test-token users |
| diet | text | one of `veg`, `nonveg`, `jain`, `eggetarian`; input `non-veg` or `non_veg` (any case) is stored as `nonveg` |
| allergens | json list | each of `dairy`, `gluten`, `soy`, `peanut`, `tree_nut`, `egg`, `shellfish` |
| city | text | one of the six cities; input is matched ignoring case and stored in the dataset's spelling |
| address_line | text, null | |
| lat, lng | float, null | map position; null means "use the city centre"; both or neither; if given, within 50 km of the city centre |
| budget | int, null | default budget for an order total, whole rupees, at least 1 |
| created_at | timestamp | |

### api_tokens
`id` PK; `user_id` FK; `token_hash` unique (SHA-256 hex); `expires_at`; `created_at`.

### restaurants (seeded)
`id` text PK (`R001`..`R120`); `name`; `city`; `cuisine`; `description` (untrusted text);
`lat`, `lng`; `rating`; `open_hours` (display only); `is_open` bool; `price_band` int.
Index on `(city, cuisine)`.

### dishes (seeded)
`id` text PK (`D0001`..`D3000`); `restaurant_id` FK; `name` (not unique); `veg_type`
(`veg`, `egg`, `nonveg`); `jain_friendly` bool; `spice_level` int 0 to 5; `allergens` json
list; `price` int; `prep_minutes` int; `rating`. Index on `restaurant_id`.

### cart_items
PK `(user_id, dish_id)`; `quantity` int 1 to 20; `added_at`. There is no carts table: a user's
cart is their rows here, and the cart's restaurant is the restaurant of those dishes.

### confirmations
| Field | Notes |
|---|---|
| id | text PK, random (`cnf_` + url-safe) |
| user_id | FK |
| kind | `first` or `second` |
| parent_id | FK to the `first` row, set on `second` rows; unique, so one second per first |
| cart_hash | SHA-256 of restaurant id and sorted (dish id, quantity, unit price) |
| total | int, rupees |
| expires_at | 5 minutes after creation |

There is no `order_id` here. Whether a confirmation has been used is answered by looking for an
order whose `confirmation_id` is this id, so the two tables never point at each other.

### orders
`id` uuid PK; `user_id` FK; `restaurant_id` FK; `total` int; `eta_minutes` int; `placed_at`;
`cancelled_at` null; `confirmation_id` unique FK. Items are copied so later price changes do
not rewrite history.

### order_items
`order_id` FK; `dish_id`; `name`; `unit_price` int; `quantity` int. PK `(order_id, dish_id)`.

## Rules the model supports

- A user reads and writes only rows with their own `user_id`; another user's order or cart
  looks like "not found".
- One restaurant per cart is checked while holding the user's row lock.
- `orders.confirmation_id` unique means a confirmation makes at most one order.
- `confirmations.parent_id` unique means the first id always maps to the same second one while
  it is valid.

## Order status (computed, not stored)

```text
elapsed = now - placed_at
index   = min(floor(elapsed / ORDER_STEP_SECONDS), 4)
status  = [PLACED, ACCEPTED, PREPARING, OUT_FOR_DELIVERY, DELIVERED][index]
if cancelled_at is set: status = CANCELLED
```

Cancel is allowed while `index <= 2` (up to PREPARING) and the order is not cancelled.

## Allowed dish for a user

Two separate sets, both computed by one function in `rules.py`.

**Hide reasons** (the dish is hidden in search and menus unless `include_blocked=true`, then it
is shown with `orderable: false` and these reasons in `blocked_reasons`). Adding it to a cart is
always refused with `dish_blocked`.

| Reason | Condition |
|---|---|
| `contains <allergen>` | dish allergens overlap the user's allergens |
| `contains egg` | diet is `veg` or `jain` and `veg_type` is `egg` |
| `contains meat or fish` | diet is `veg`, `jain` or `eggetarian` and `veg_type` is `nonveg` |
| `not Jain-friendly` | diet is `jain` and `jain_friendly` is false |

`eggetarian` blocks only `nonveg`. `nonveg` blocks nothing for diet.

**Refuse-only reasons** (the dish is never hidden by these; it is listed with `orderable: false`
and the refusal happens when adding to a cart or placing an order):

| Reason | Condition | Error code |
|---|---|---|
| `restaurant closed` | the restaurant's `is_open` is false | `restaurant_closed` |
| `wrong city` | the restaurant's city differs from the user's city (only seen when the user searches another city with `city=`) | `wrong_city` |
