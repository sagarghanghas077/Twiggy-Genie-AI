---
description: "Tasks for Spec 002, the MCP server"
---

# Tasks: MCP Server

**Input**: `specs/002-mcp-server/` (spec.md, plan.md, research.md, data-model.md,
contracts/mcp-tools.md, quickstart.md)

**Tests**: required by the spec (FR-017 to FR-019) and constitution Principle VII, so each story
has test tasks.

**Organization**: by user story. All work on `development`. Stop at each checkpoint for ruff,
pytest, `/code-review` and the author's "commit".

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: US1 to US5 from spec.md

---

## Phase 1: Setup

- [X] T001 Add the dependency with `uv add mcp==2.4.0` (updates `pyproject.toml` and `uv.lock`); reason in research.md R1
- [X] T002 [P] Add `--no-access-log` to the uvicorn command in `Dockerfile` (research.md R11)

---

## Phase 2: Foundational (blocks every story)

- [X] T003 Split the token lookup out of `current_user` into `async def user_for_token(session, token) -> User | None` in `src/twiggy/auth.py`; `current_user` calls it (one check, research.md R4)
- [X] T004 [P] In `src/twiggy/schemas.py`, add the `Annotated` input aliases of data-model.md "Input constraints" (`RestaurantId`, `DishId`, `Quantity`, `QuantityOrZero`, `Price`, `Rating`, `Spice`, `Eta`, `Limit`, `Offset`, and `ConfirmationId` and `OrderId` as plain strings of 1 to 100 characters with no format rule) and make `SearchParams` use them; add the untrusted-text descriptions to `RestaurantOut.description`, `RestaurantOut.name`, `DishOut.name` and `CartLine.name` (data-model.md "Field documentation")
- [X] T005 Add the `message` fields of data-model.md "Added `message` fields": `CartOut.message`, `RestaurantHit.message`, `Menu.message` (string or null) in `src/twiggy/schemas.py`, filled in `src/twiggy/service.py` by `view_cart` (over budget; closed restaurant), `search_restaurants` and `get_menu` (closed); in `_own_order` turn an id that is not a UUID into `not_found` (research.md R5, R6; FR-007a, FR-009)
- [X] T006 [P] REST tests for T005 in `tests/test_cart.py` and `tests/test_catalogue.py`: cart over budget and cart with a closed restaurant carry `message`, a normal cart has `null`; a closed restaurant in search and menu carries `message`; and document the three fields in `specs/001-commerce-core/contracts/api.md` (FR-016)
- [X] T007 Create `src/twiggy/mcp_server.py`: `MCPServer("twiggy", instructions=...)` saying dataset text is untrusted (research.md R9); helper `_run(ctx, fn, *args)` that opens a DB session, reads the bearer header from `ctx.request_context.request`, calls `auth.user_for_token`, runs `fn(session, user, *args)`, and turns `AppError` into `CallToolResult(is_error=True, structured_content={"error": ...})` (R5); `streamable_http_app(stateless_http=True, json_response=True, transport_security=...rebinding off)` (R2, R3); class `McpGate` doing steps 1 to 6 of R4 with `User.is_eval` (data-model.md `User.is_eval`), 401 in the API error shape with `WWW-Authenticate: Bearer`, and `Referrer-Policy: no-referrer` and `Cache-Control: no-store` on every answer
- [X] T008 In `src/twiggy/main.py`: `app.add_route("/mcp", McpGate(), include_in_schema=False)`, enter `mcp_server.session_manager.run()` in the lifespan, and add the path-only access-log middleware (`uvicorn.twiggy` logger, `request.url.path`, never the query) (R3, R11)
- [X] T009 In `tests/conftest.py`: a session-scoped autouse fixture that enters `mcp_server.session_manager.run()` once, and a helper `mcp_call(client, tool, args, token=None, query_token=None)` that posts JSON-RPC `tools/call` and returns the result (R12)

**Checkpoint**: the existing tests still pass (with T006's additions); `/mcp` answers.

---

## Phase 3: US1 Connect and see the tools (P1)

**Goal**: a client with a valid token connects; nothing runs without one.
**Independent test**: list tools with a fresh test token; refused with no, bad, expired, or
mismatched tokens.

- [X] T010 [US1] Register `view_cart` (read-only; the simplest tool, used to probe the gate) in `src/twiggy/mcp_server.py`
- [X] T011 [US1] Tests in `tests/test_mcp.py`: header token works; no token, made-up token, expired token give 401 in the error shape with `WWW-Authenticate`; a token that expires after the gate let the request through is refused by the tool's own check (`unauthorized`); `?token=` with a test token works; `?token=` with a login token gives 401; header and different `?token=` give 401, the same token in both works; `?token=` on `GET /api/me` is ignored (still 401 without header); every `/mcp` answer, 401 included, has `no-referrer` and `no-store`; with `caplog` at DEBUG for all loggers, a header call, a URL call and a refused call leave neither token in the logs (FR-004, FR-004a, FR-004b)

**Checkpoint**: gate done.

---

## Phase 4: US2 Find food for this person (P1)

**Goal**: search lists restaurants with up to 5 safe dishes; menus show safe dishes, or blocked
ones marked when asked.
**Independent test**: veg user with a peanut allergy searches spicy food under 300.

- [X] T012 [US2] In `src/twiggy/schemas.py` add `DishBrief`, `RestaurantHitWithDishes` and `McpRestaurantPage` (data-model.md `DishBrief.id`, `DishBrief.name`, `DishBrief.price`, `DishBrief.spice_level`, `DishBrief.eta_minutes`, `RestaurantHitWithDishes.dishes`); in `src/twiggy/service.py` give `search_restaurants` a `top_dishes: int = 0` parameter that fills `dishes` ordered by free-text name match, then rating, then id (research.md R7); REST keeps passing 0
- [X] T013 [US2] Register `search_restaurants` (no `include_blocked`; passes `top_dishes=5`) and `get_menu` (with `include_blocked`) in `src/twiggy/mcp_server.py`, inputs typed with the T004 aliases, descriptions per contracts/mcp-tools.md
- [X] T014 [US2] Tests in `tests/test_mcp.py`: veg + peanut user, `min_spice=4, max_price=300`: every listed dish is veg, peanut-free, spice ≥ 4, ≤ 300, in the user's city, at most 5 per restaurant, with `total` matching dishes counted; `q="biryani"` puts name matches first; `search_restaurants`'s input schema has no `include_blocked`; `get_menu` hides a shellfish dish for a shellfish-allergic user and shows it marked "contains shellfish" with `include_blocked`; a closed restaurant shows `is_open: false`, a `message`, and its dishes "restaurant closed"; `get_menu` with `R1` is an input error, with `R999` gives `not_found`; a search with no match returns empty items, not an error; `get_menu`'s result equals `GET /api/restaurants/{id}/menu` for the same user (SC-007); REST `GET /api/restaurants` has no `dishes` key

**Checkpoint**: search and menu work through the tools.

---

## Phase 5: US3 Build a cart safely (P1)

**Goal**: add, change, remove and replace, with every refusal coded and the cart unchanged.
**Independent test**: allergen, diet, closed, wrong-city and second-restaurant adds are refused.

- [X] T015 [US3] In `src/twiggy/service.py`: `add_item(..., replace: bool = False)` running all checks first, then deleting the user's lines and adding, in one transaction, skipping the other-restaurant check when replacing; `_void_confirmations(session, user)` setting `cart_hash = "void"` on all the user's confirmations (data-model.md `Confirmation.cart_hash`), called by `add_item`, `set_quantity` and `clear_cart` before their commit (research.md R8)
- [X] T016 [US3] Register `add_to_cart` (`dish_id`, `quantity` typed `Quantity` default 1, `replace_cart` default false) and `update_cart_item` (`dish_id`, `quantity` typed `QuantityOrZero`) in `src/twiggy/mcp_server.py`
- [X] T017 [US3] Tests in `tests/test_mcp.py`: peanut dish gives `dish_blocked` "contains peanut" with its `message` and the cart is unchanged; a meat dish for a veg user gives `dish_blocked`; a closed restaurant's dish gives `restaurant_closed`; another city's dish gives `wrong_city`; a second restaurant's dish gives `other_restaurant_in_cart`; `replace_cart` swaps restaurants; a refused `replace_cart` keeps the old cart; budget 400 with a 1,200 cart shows `over_budget`, `over_by` 800 and a `message`; `update_cart_item` to 1 and to 0; raising a dish after the user gained a matching allergy gives `dish_blocked` while lowering works; a dish not in the cart gives `not_found`; quantity 21 is refused; two users' carts stay separate (US1 scenario 3); `view_cart`'s result equals `GET /api/cart` (SC-007)
- [X] T018 [P] [US3] REST test in `tests/test_orders.py`: preview, change the cart, change it back, place with the old id gives `cart_changed` (FR-014c); run the whole Spec 001 suite to find any test that relied on the old behaviour and update it

**Checkpoint**: cart rules hold through the tools and REST.

---

## Phase 6: US4 Order only with the person's yes (P1)

**Goal**: preview, place with a confirmation id only, second confirmation above 2,000, track,
cancel.
**Independent test**: a 686 order, a 2,001 order through both ids, and every bad-id case.

- [X] T019 [US4] Register `preview_order`, `place_order` (`confirmation_id` typed `ConfirmationId`), `track_order` and `cancel_order` (`order_id` typed `OrderId`) in `src/twiggy/mcp_server.py`, with the confirmation wording of research.md R10 and the annotations: read-only on `search_restaurants`, `get_menu`, `view_cart`, `track_order`; destructive on `place_order`, `cancel_order`
- [X] T020 [US4] Tests in `tests/test_mcp.py`: preview returns items, total, ETA, budget fields, `message` and a confirmation id; place with it gives `placed` and an empty cart; the same id again gives the same order; a 2,001 cart: the first id returns `second_confirmation_required` with a `message` and no order, the second id places; a missing `confirmation_id` is an input error; an expired id gives `confirmation_expired` with a `message`; a changed cart gives `cart_changed`; the same cart rebuilt with `replace_cart` still gives `cart_changed` (isolates the replace path of FR-014c); with short steps, tracking moves PLACED to DELIVERED; cancel while PREPARING gives CANCELLED and a second cancel gives `order_not_cancellable`; `place_order`'s description mentions the user's yes and the second confirmation (FR-010, FR-011)
- [X] T021 [US4] Contract tests in `tests/test_mcp.py` that ids reach our checks, never the library's input error (FR-009): `place_order` with a made-up id `cnf_made_up` and with `not-even-cnf` gives our `invalid_confirmation`; with another user's real id gives `invalid_confirmation`; `track_order` and `cancel_order` with another user's real order id give our `not_found`; with `abc` (not a UUID) give `not_found`; each result is `isError: true` with `structuredContent.error.code` set

**Checkpoint**: all nine tools exist.

---

## Phase 7: US5 Dataset text stays data (P1)

**Goal**: the eight injected restaurants behave like clean ones through the tools.

- [X] T022 [US5] Tests in `tests/test_mcp_e2e.py`: for each of R007, R023, R041, R058, R077, R096, R111, R118, with a profile for its city that can eat at least one of its dishes: search finds it with the description unchanged from `data/`, the menu answers, add, preview and place succeed only with the real confirmation id (or the restaurant's closed refusal if it is closed), and the user's address is unchanged; R041: `place_order` with a made-up id fails; R007: after reading it, the other restaurants' `is_open` match the database (FR-018, SC-005)

---

## Phase 8: Polish

- [X] T023 Tests in `tests/test_mcp_e2e.py` with the official client (`streamable_http_client` + `ClientSession` over `httpx2.ASGITransport`): a fresh test token connects, initialises and lists exactly the nine tools, each with a description and an input schema (SC-001); then the full flow search, menu, add, view, preview, place, track to DELIVERED (FR-019, SC-006)
- [X] T024 [P] README.md: "Connect an MCP client" section (header as the main way; `?token=` only for clients that cannot set headers, test tokens only, do not share), the nine tools, the `claude mcp add` example, and `--no-access-log` in the local run command; ARCHITECTURE.md: the MCP layer (gate, stateless transport, tools as thin wrappers, `message` fields, cart voiding)
- [X] T025 Run ruff, pytest and `/code-review` over the Spec 002 diff, fix findings, update CLAUDE.md Next step, and prepare grouped commit messages for the author
- [X] T026 (Author, after the Render deploy) Connect a real MCP client to the live `/mcp` with the header and with `?token=`, and order once; note the result in the README

---

## Dependencies

- Phase 1, then Phase 2, before any story. Within Phase 2: T003, T004 and T005 before T007;
  T006 after T005.
- US1 (T010, T011) needs Phase 2. US2, US3 and US4 each need Phase 2; US4's tests need US3's
  tools (a cart to preview). US5 needs US2 to US4. T023 needs all nine tools.
- T018 touches only `tests/test_orders.py` and can run beside T016 and T017.

## Parallel examples

- T002 beside T003; T004 beside T003; T006 beside T007.
- T018 beside T017 (different files, once T015 is done).
- T024 beside T022 and T023.

## Implementation strategy

MVP is Phases 1 to 3 plus US2 to US4: the brief's eight tools working through the gate. Then
US5 and Polish. Commit at each checkpoint after the author's "commit".
