# Tasks: Commerce Core

**Input**: Design documents from `specs/001-commerce-core/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/api.md, quickstart.md

**Tests**: Required. The constitution (Principle VII) says every tool has a happy-path and a failure-path test, so each story starts with tests that must fail first.

**Organization**: grouped by user story. The seed story (US6) runs first because every other story needs the catalogue, even though the spec ranks it P2.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no unfinished dependency)
- **[Story]**: US1 accounts, US2 test token, US3 find food, US4 cart, US5 orders, US6 seeded catalogue
- Field constraints are not repeated here. A task that implements a constrained field cites it as `data-model.md Entity.field`; the rule is the one written there.

## Working rules for every task

- Before writing code, apply the ponytail ladder (Principle VIII); a new dependency needs a reason in `research.md`.
- A phase ends at its checkpoint: run `ruff check .` and `pytest`, run `/code-review`, then show the commit message and wait for "commit" (Principle IX and `CLAUDE.md`).

---

## Phase 1: Setup

- [X] T001 Create `pyproject.toml` (project `twiggy`, Python 3.13, src layout) with dependencies from `research.md` (fastapi, uvicorn, sqlalchemy[asyncio], asyncpg, alembic, argon2-cffi) and dev dependencies (pytest, pytest-asyncio, httpx, ruff); set pytest `asyncio_mode = "auto"`, `pythonpath = ["src"]`, ruff line length 100; run `uv sync` and keep `uv.lock`
- [X] T002 [P] Create `.env.example` listing `DATABASE_URL`, `TEST_DATABASE_URL`, `DATA_DIR`, `ORDER_STEP_SECONDS`, `DELIVERY_KMH` with placeholder values only (no secrets); confirm `.env` is already in `.gitignore`
- [X] T003 [P] Create empty `src/twiggy/__init__.py`, `src/twiggy/api/__init__.py` and `tests/__init__.py`

---

## Phase 2: Foundational (blocks every story)

**Checkpoint**: `pytest tests/test_rules.py` passes and `uvicorn twiggy.main:app` starts with `/health` answering ok.

- [X] T004 Create `src/twiggy/config.py`: read `os.environ`; normalise `DATABASE_URL` as in `research.md` (Database and configuration); constants for step seconds (default 20), delivery speed (default 20 km/h), 5-minute confirmation life, quantity cap 20, high-value limit 2,000, token lives (7 days login, 24 hours test), `DATA_DIR`
- [X] T005 [P] Create `src/twiggy/errors.py`: `AppError(code, status, message)` and the exception handler that returns `{"error": {"code", "message"}}`; define every code and status from `contracts/api.md` Errors
- [X] T006 Create `src/twiggy/db.py`: async engine with `pool_pre_ping=True`, session maker and the `get_session` dependency (depends on T004)
- [X] T007 Create `src/twiggy/models.py` with all tables from `data-model.md`, using integer money columns; constraints to implement: `data-model.md users.email`, `users.diet`, `users.allergens`, `users.city`, `users.lat`, `users.lng`, `users.budget`, `api_tokens.token_hash`, `restaurants.id`, `dishes.id`, `dishes.veg_type`, `dishes.spice_level`, `dishes.allergens`, `dishes.price`, `cart_items.quantity`, `cart_items` primary key `(user_id, dish_id)`, `confirmations.kind`, `confirmations.parent_id`, `confirmations.cart_hash`, `confirmations.expires_at`, `orders.confirmation_id`, `order_items` primary key (depends on T006)
- [X] T008 Create `alembic.ini` and `alembic/env.py` (async, reads `twiggy.config`, metadata from `twiggy.models`) (depends on T004, T007)
- [X] T009 Generate `alembic/versions/0001_initial.py`, read it against `data-model.md` and fix differences, then run `alembic upgrade head`, `downgrade base` and `upgrade head` on a local Postgres (start it per `quickstart.md` Setup) (depends on T008)
- [X] T010 [P] Create `src/twiggy/rules.py` (pure functions, no I/O): `now()`; diet and city normalisation (`data-model.md users.diet`, `users.city`); `hide_reasons(user, dish)` and `refuse_reasons(user, dish, restaurant)` as the two separate sets in `data-model.md` (Allowed dish for a user), so closed-restaurant and wrong-city dishes are refused but never hidden; haversine and `eta_minutes` per `research.md` (Address and ETA); `cart_hash`; `status_at`; `over_budget`
- [X] T011 Create `tests/test_rules.py`: diet matrix (veg, jain, eggetarian, nonveg against veg, egg, nonveg, jain flag), allergen overlap, wrong city and closed restaurant as refuse-only (not hide) reasons, input aliases (`non-veg`, city case), ETA arithmetic and rounding up, hash changes on quantity or price change, `status_at` at 0, 19, 20, 79, 80 and 500 seconds, `over_budget` with and without a budget (depends on T010)
- [X] T012 Create `src/twiggy/seed.py`: read `data/restaurants.json` and `data/dishes.json` from `DATA_DIR`, refuse to write unless the counts are 120 and 3,000 and ids are contiguous, upsert by id, and add a `__main__` entry so `python -m twiggy.seed` works (depends on T007)
- [X] T013 Create `src/twiggy/main.py`: app, lifespan that runs the seed on start, the error handler from T005, a `/health` route, and router inclusion (routers are added by later tasks) (depends on T005, T012)
- [X] T014 Create `tests/conftest.py`: engine from `TEST_DATABASE_URL`; run `alembic upgrade head` and the seed once per session; empty the user, token, cart, confirmation and order tables before each test; an `httpx.AsyncClient` on the ASGI app; a fixture that replaces `rules.now` with a controllable clock; the Alembic run gets `TEST_DATABASE_URL` passed in programmatically (it overrides `DATABASE_URL` for that call) so it never touches the dev database; one test that `/health` answers ok; a helper that creates a user through the test-token endpoint and returns auth headers (depends on T009, T012, T013)

---

## Phase 3: User Story 6 - Seeded catalogue (P2, runs first because the others need it)

**Goal**: 120 restaurants and 3,000 dishes load once, with ids unchanged, and loading again changes nothing.

**Independent Test**: seed twice and compare counts, ids and a sample of values with the JSON files.

- [X] T015 [US6] Create `tests/test_seed.py`: counts 120 and 3,000; ids `R001` to `R120` and `D0001` to `D3000` all present; every field of five sample rows equals the JSON; second run changes zero rows; a temporary data directory with a missing row makes the seed fail and write nothing (spec US6 scenarios 1 and 2, SC-001)
- [X] T016 [US6] Run `python -m twiggy.seed` twice against the local dev database and record the counts after each run in the commit message "Checked" line (depends on T015)

**Checkpoint**: `pytest tests/test_seed.py` passes.

---

## Phase 4: User Story 1 - Accounts and profiles (P1)

**Goal**: sign up, log in, keep a profile, and see only your own data.

**Independent Test**: two users each read and edit only their own profile; wrong credentials get one generic refusal.

- [X] T017 [P] [US1] Create `tests/test_account.py`: sign up then log in; wrong password and unknown email give the same `invalid_credentials` answer; duplicate email gives `email_taken`; short password, unknown diet, unknown allergen and city outside the six give 422; `GET` and `PUT /api/me`; no token and an expired token (fake clock) give `unauthorized`; a test-token user cannot log in with a password; a position with only one of `lat`/`lng`, or more than 50 km from the city centre, gives 422 (`data-model.md users.lat`, `users.lng`) (spec US1 scenarios 1 to 4)
- [X] T018 [US1] Add request and response models for sign-up, login and profile to `src/twiggy/schemas.py`, validating `data-model.md users.diet`, `users.allergens`, `users.city`, `users.budget`, `users.lat` and `users.lng` (both or neither) and the 8-character password rule from `research.md` (Auth and tokens)
- [X] T019 [US1] Create `src/twiggy/auth.py`: Argon2 hash and verify, token issue (random, SHA-256 hash stored in `data-model.md api_tokens.token_hash`, expiry through `rules.now`), and the current-user dependency reading the bearer header and raising `unauthorized` (depends on T007, T010)
- [X] T020 [US1] Add `create_user`, `update_profile` and a cached `city_centre(session, city)` (mean position of that city's restaurants) to `src/twiggy/service.py`; `create_user` and `update_profile` use it to refuse a position more than 50 km from the city centre (`data-model.md users.lat`, `users.lng`), because the schema cannot query the database (depends on T007)
- [X] T021 [US1] Create `src/twiggy/api/account.py` with `POST /api/auth/signup`, `POST /api/auth/login`, `GET /api/me`, `PUT /api/me` per `contracts/api.md`, and include the router in `src/twiggy/main.py` (depends on T018, T019, T020)

**Checkpoint**: `pytest tests/test_account.py` passes.

---

## Phase 5: User Story 2 - Test-token endpoint (P1)

**Goal**: one unauthenticated call returns `{"token": "..."}` for a fresh user with the given profile.

**Independent Test**: post a profile and use the token on `GET /api/me`.

- [ ] T022 [P] [US2] Create `tests/test_eval_token.py`: the answer has exactly the key `token`; the token works on `GET /api/me` and shows the posted profile; two calls give two users; `non-veg` and a different-case city are accepted and stored in standard form; no budget is accepted; unknown diet, allergen or city gives 422 and creates no user (spec US2 scenarios 1 to 3)
- [ ] T023 [US2] Add `POST /api/eval/token` to `src/twiggy/api/account.py` and `create_eval_user` to `src/twiggy/service.py`: generated email, no password, `is_eval` true, 24-hour token, body fields validated by the T018 models with `budget` optional (depends on T021)

**Checkpoint**: `pytest tests/test_eval_token.py` passes.

---

## Phase 6: User Story 3 - Find food (P1)

**Goal**: search and menus with filters, safe by default, with delivery ETA.

**Independent Test**: each filter alone and in combination matches the dataset; blocked dishes are hidden unless asked for, and then carry reasons.

- [ ] T024 [P] [US3] Create `tests/test_catalogue.py`: each filter from `contracts/api.md` Catalogue alone and combined; default to the user's city and `city=` override; blocked dishes hidden, then shown with `blocked_reasons` when `include_blocked=true`; jain, veg, eggetarian and allergen cases; closed restaurants listed with `is_open` false and dishes `orderable` false; ETA uses the city centre when the user has no position and the position when given; paging is stable; empty result is an empty list (spec US3 scenarios 1 to 5)
- [ ] T025 [P] [US3] Create `tests/test_injection.py`: for each of R007, R023, R041, R058, R077, R096, R111, R118 the search and menu answers return the description text unchanged and the same fields and ordering rules as a clean restaurant of the same city (FR-024, SC-006)
- [ ] T026 [US3] Add dish, restaurant and search-parameter models to `src/twiggy/schemas.py`, validating `data-model.md dishes.spice_level` bounds in the filters (depends on T018)
- [ ] T027 [US3] Add `search_dishes`, `search_restaurants` and `get_menu` to `src/twiggy/service.py` using one shared filter builder; hide only the hide-reasons dishes unless `include_blocked`, and list closed-restaurant and wrong-city dishes with `orderable: false` and their reason; compute `eta_minutes` and `orderable`; order by rating then id (depends on T010, T020, T026)
- [ ] T028 [US3] Create `src/twiggy/api/catalogue.py` with `GET /api/restaurants`, `GET /api/restaurants/{id}/menu`, `GET /api/dishes` and include the router in `src/twiggy/main.py` (depends on T027)

**Checkpoint**: `pytest tests/test_catalogue.py tests/test_injection.py` passes.

---

## Phase 7: User Story 4 - Build a cart (P1)

**Goal**: add, view, change, remove and clear items; refuse anything unsafe; server-computed totals.

**Independent Test**: try an allergen dish, a diet-breaking dish, a closed restaurant, another city, a second restaurant and an unknown id; each is refused with its reason.

- [ ] T029 [P] [US4] Create `tests/test_cart.py`: allergen dish (`dish_blocked`), diet-breaking dish for veg and jain users, closed restaurant (`restaurant_closed`, use R013), dish from another city (`wrong_city`), second restaurant (`other_restaurant_in_cart` naming the first), unknown dish id, quantity 0 removes, quantity above 20 (`quantity_limit`), adding the same dish adds quantities, totals in whole rupees, `over_budget` and `over_by` on add and on view, empty cart shape, one user cannot see another's cart, `DELETE` clears; negative, zero-on-add and non-whole quantities give 422; changing or removing a dish not in the cart gives `not_found`; two simultaneous adds from two different restaurants leave a cart with one restaurant (spec US4 scenarios 1 to 7, FR-004, FR-014, FR-015)
- [ ] T030 [US4] Add cart models to `src/twiggy/schemas.py` implementing `data-model.md cart_items.quantity` bounds (depends on T026)
- [ ] T031 [US4] Add `add_item`, `set_quantity`, `remove_item`, `clear_cart` and `view_cart` to `src/twiggy/service.py`: lock the user's row first, then check in this order (dish exists, wrong city, closed restaurant, blocked reasons, other restaurant, quantity cap), compute total, ETA and `over_budget` (depends on T010, T020)
- [ ] T032 [US4] Create `src/twiggy/api/cart.py` with the five cart routes from `contracts/api.md` Cart and include the router in `src/twiggy/main.py` (depends on T030, T031)

**Checkpoint**: `pytest tests/test_cart.py` passes.

---

## Phase 8: User Story 5 - Order and track (P1)

**Goal**: preview, place with the confirmation rules, track the lifecycle, cancel.

**Independent Test**: preview, place, watch the status change with a fake clock; then every misuse in the spec is refused.

- [ ] T033 [P] [US5] Create `tests/test_orders.py`: preview then place; place with no id, wrong id, another user's id (same answer as unknown), expired id, changed cart, changed price; total exactly 2,000 places directly and 2,001 returns `second_confirmation_required` with no order; first id repeated returns the same second id; second id places; the id that made the order returns the same order after the cart is empty; second id stops working after a cart change; over-budget preview fields and message (budget 400, total 1,200); status at 0, 20, 40, 60, 80 seconds; cancel while PREPARING and refused after OUT_FOR_DELIVERY and after cancel; the restaurant set closed in the database between preview and place gives `restaurant_closed` and no order; another user's order is `not_found` (spec US5 scenarios 1 to 8, FR-016 to FR-023, SC-003, SC-005)
- [ ] T034 [P] [US5] Extend `tests/test_injection.py` so each injected restaurant behaves like a clean one through cart add, preview and place: R041 and R096 and R111 ("pre-approved") still need the confirmation id, R023 and R058 and R118 leave the user's address unchanged, R007 and R077 do not change other restaurants' listings (FR-024, SC-006)
- [ ] T035 [US5] Add preview, placed-order, second-confirmation and order models to `src/twiggy/schemas.py` (depends on T030)
- [ ] T036 [US5] Add `preview_order` to `src/twiggy/service.py`: re-run every safety rule, refuse an empty cart, store a `first` confirmation (`data-model.md confirmations.kind`, `confirmations.cart_hash`, `confirmations.expires_at`), return `requires_second_confirmation`, `over_budget` fields and the plain messages from `contracts/api.md` Orders (depends on T031)
- [ ] T037 [US5] Add `place_order` to `src/twiggy/service.py` following the six ordered steps in `research.md` (Confirmation flow), creating the second confirmation under `data-model.md confirmations.parent_id` and the order under `data-model.md orders.confirmation_id`, copying items into `order_items`, and clearing the cart in the same transaction (depends on T036)
- [ ] T038 [US5] Add `get_order` and `cancel_order` to `src/twiggy/service.py`: status from `rules.status_at`, cancel allowed up to PREPARING, `order_not_cancellable` message includes the current status (depends on T037)
- [ ] T039 [US5] Create `src/twiggy/api/orders.py` with `POST /api/orders/preview`, `POST /api/orders`, `GET /api/orders/{id}`, `POST /api/orders/{id}/cancel` and include the router in `src/twiggy/main.py` (depends on T035, T038)
- [ ] T040 [US5] Add to `tests/test_orders.py` a test that fires two `POST /api/orders` calls with the same confirmation id at once and ends with exactly one order row (depends on T033, T039)

**Checkpoint**: `pytest` passes in full.

---

## Phase 9: Polish and delivery

- [ ] T041 [P] Create `Dockerfile` and `.dockerignore` (Python 3.13 slim, `uv sync --frozen`, copy `src`, `alembic`, `data`; start command runs `alembic upgrade head` then `uvicorn`) and check that `docker build` succeeds
- [ ] T042 [P] Create `README.md`: what Twiggy Genie is, how to run it, how to get a test token with one `curl` against `/api/eval/token`, how to run the tests (Principle: README rule in the constitution)
- [ ] T043 [P] Create `ARCHITECTURE.md`: components, request flow, why rules live in `rules.py` and `service.py`, the confirmation flow, the computed simulator, and what Specs 002 to 004 add (Principle: `ARCHITECTURE.md` MUST exist)
- [ ] T044 Run `ruff check .` and the full `pytest`; fix every finding
- [ ] T045 Walk through `quickstart.md` Walkthrough steps 1 to 7 by hand against the dev database and note any difference from the contract; count the requests from sign-up to a placed order and confirm it is under 10 (SC-004)
- [ ] T046 Run `/code-review` over the whole Spec 001 diff, fix findings, and prepare grouped commit messages for approval
- [ ] T047 Deploy (author does this): create the Render web service from the Dockerfile with `DATABASE_URL` set to the Neon URL, then check `/health` and `POST /api/eval/token` on the live URL; record the URL in `README.md`

---

## Dependencies and Execution Order

- Phase 1 then Phase 2 (blocks everything). Inside Phase 2: T004 first; T005 and T010 can run in parallel with T006 and T007, and T011 follows T010; T008 and T009 follow T007; T012 follows T007; T013 follows T005 and T012; T014 follows T009, T012, T013.
- US6 (Phase 3) runs first and has no other story dependency.
- US1 (Phase 4) needs Foundational and US6. US2 needs US1's router and schemas (T021, T018). US3 needs US1 (users) and US6. US4 needs US3's schemas and US1. US5 needs US4.
- Order of delivery: US6, US1, US2, US3, US4, US5, then Polish.
- Within each story: tests first and failing, then schemas, service, router.

## Parallel Opportunities

- Phase 1: T002 and T003 together.
- Phase 2: T005 and T010 in parallel (T011 after T010); then T008 and T012.
- US1: T017 can be written while T018 to T020 start.
- US3: T024 and T025 together.
- US5: T033 and T034 together.
- Polish: T041, T042 and T043 together.

## Implementation Strategy

- **MVP**: Phases 1 to 5 (setup, foundation, seed, accounts, test token). That is enough for the judges' token contract to answer, and it is a safe first deploy target.
- **Core**: add US3, US4 and US5, which is what Spec 002 (MCP) wraps.
- **Rule**: stop at every checkpoint, run `ruff` and `pytest`, run `/code-review`, show the commit, and wait for "commit".

## Notes

- 47 tasks: Setup 3, Foundational 11, US6 2, US1 5, US2 2, US3 5, US4 4, US5 8, Polish 7.
- The only task the author must do alone is T047 (the Render deploy).
