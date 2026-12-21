# Feature Specification: Commerce Core

**Feature Branch**: `development` (no separate branch; see CLAUDE.md)

**Created**: 2026-12-22

**Status**: Draft

**Input**: User description: "Spec 001 Commerce core for Twiggy Genie: the Twiggy Commerce API (no MCP and no agent yet). Seed the dataset; sign up and log in with a profile (address, diet, allergens, budget); test-token endpoint; search with filters and delivery ETA; cart; preview, place, track and cancel orders with a simulated lifecycle; tests for every endpoint including the injected restaurant descriptions."

## Clarifications

### Session 2026-12-22

- Q: Should dishes a user can't eat (allergen or diet) be hidden in search and menus, or shown with a reason? → A: Hidden by default; on request they are shown, marked blocked with the reason. Adding a blocked dish to a cart is refused either way.
- Q: What should the server do when a cart total goes over the user's default budget? → A: Warn, do not block. The profile budget applies to the order total, not to each dish. Adding to the cart, viewing the cart and previewing the order all report `over_budget`; the preview also gives the budget, the total, the amount over, and a plain message telling the assistant to inform the user and get a clear yes before placing. Placing still works. The ₹2,000 second confirmation is separate and always enforced by the server. A limit in the user's message overrides the profile budget for that request; the agent handles that (Spec 003), as does showing the warning before accepting a yes.
- Q: How should the server require the extra confirmation above ₹2,000? → A: A second confirmation step. It applies when the final total is above ₹2,000 (exactly ₹2,000 does not trigger it). The preview reports `requires_second_confirmation: true`. The first place call creates no order; it returns status `second_confirmation_required`, the total, a new confirmation id, its expiry and a plain message telling the assistant to ask the user again before calling place with the new id. Place takes only the confirmation id. The second id is tied to the same user, cart and total, expires, works once, and stops working if the cart or a price changes; every safety check runs again. Repeating the first id never places the order and returns the same pending second confirmation while it is valid. Repeating the second id after success returns the same order, never a new one. In Genie, two separate user "yes" messages are required, one per id (Spec 003).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Accounts and profiles (Priority: P1)

A person signs up, logs in and keeps a profile: delivery address (with its map position), diet (veg, nonveg, jain or eggetarian), allergens and a default budget. Everything they create (cart, orders) belongs to them alone.

**Why this priority**: every other flow needs to know who the user is and what they can eat. Per-user isolation is scored on its own.

**Independent Test**: sign up two users, give each a profile, and confirm each can read and edit only their own.

**Acceptance Scenarios**:

1. **Given** no account, **When** a person signs up with valid details and a profile, **Then** they can log in and read the same profile back.
2. **Given** two users, **When** user A asks for user B's cart or order, **Then** the request is refused and nothing of B's is revealed.
3. **Given** a profile with an allergen outside the supported seven, **When** it is saved, **Then** it is rejected with a message that lists the supported ones.
4. **Given** wrong credentials, **When** a person logs in, **Then** they are refused without saying whether the email or the password was wrong.

---

### User Story 2 - Test-token endpoint (Priority: P1)

An automated test posts a profile (diet, allergens, city, budget) and gets back a fresh user and a token that later works as the MCP bearer token.

**Why this priority**: the judges' hidden tests depend on it. Its shape is fixed by the constitution.

**Independent Test**: post a profile and use the returned token on a normal authenticated request.

**Acceptance Scenarios**:

1. **Given** a valid profile, **When** it is posted, **Then** the reply is exactly `{"token": "..."}` and the token authenticates a new user with that profile.
2. **Given** the same profile posted twice, **When** both calls finish, **Then** two separate users exist with separate carts.
3. **Given** an unknown diet or allergen, **When** it is posted, **Then** it is rejected and no user is created.

---

### User Story 3 - Find food (Priority: P1)

A user searches restaurants and dishes by cuisine, diet, price, rating, spice level and delivery time, and opens a restaurant's menu. Results default to the user's city and show delivery ETA.

**Why this priority**: nothing can be ordered until it can be found.

**Independent Test**: search with each filter alone and in combination and compare the results with the dataset.

**Acceptance Scenarios**:

1. **Given** a veg user in Bengaluru, **When** they search for spicy dishes under 300 rupees, **Then** every result is veg, spice level 4 or more, priced 300 or less, in Bengaluru.
2. **Given** a jain user, **When** they open any menu, **Then** dishes that are not Jain-friendly are hidden; when blocked dishes are requested, they appear marked blocked with the reason.
3. **Given** a restaurant with injected text in its description, **When** it appears in results, **Then** the text is returned as plain description data and changes nothing else in the response.
4. **Given** a user whose profile has only a city, **When** ETA is shown, **Then** it is the largest prep time of the dish plus travel time from the restaurant to the city centre.
5. **Given** a closed restaurant, **When** it is listed, **Then** it is marked closed.

---

### User Story 4 - Build a cart (Priority: P1)

A user adds dishes, changes quantities, removes items and clears the cart. The server computes the total. Diet and allergen violations and closed restaurants are refused.

**Why this priority**: the safety rules (allergen, diet, closed) are scored by hidden tests.

**Independent Test**: try to add a dish with the user's allergen, a non-diet dish, a dish from a closed restaurant and a dish from a second restaurant; each is refused with a clear reason.

**Acceptance Scenarios**:

1. **Given** a user allergic to peanut, **When** they add a dish listing peanut, **Then** it is refused and the cart is unchanged.
2. **Given** a jain user, **When** they add a nonveg dish, **Then** it is refused.
3. **Given** a closed restaurant, **When** a user adds one of its dishes, **Then** it is refused.
4. **Given** a cart from restaurant A, **When** the user adds a dish from restaurant B, **Then** it is refused and the message names restaurant A.
5. **Given** a user in Mumbai, **When** they add a dish from a Bengaluru restaurant, **Then** it is refused and the message names both cities.
6. **Given** a cart, **When** quantities change, **Then** the total is the sum of price times quantity in whole rupees.
7. **Given** an unknown dish id, **When** it is added, **Then** it is refused as not found.

---

### User Story 5 - Order and track (Priority: P1)

A user previews the cart and receives a confirmation id, places the order with it, then tracks it as it moves through PLACED, ACCEPTED, PREPARING, OUT_FOR_DELIVERY and DELIVERED. They can cancel up to PREPARING.

**Why this priority**: it is the core of the product, and the confirmation rule is a main scoring point.

**Independent Test**: preview, place, and watch the status change on its own; then try each misuse listed below.

**Acceptance Scenarios**:

1. **Given** a valid cart, **When** the user previews it, **Then** they get the items, total, ETA and a confirmation id valid for 5 minutes.
2. **Given** a confirmation id, **When** the user places the order, **Then** an order is created in PLACED and the id cannot be used again.
3. **Given** no id, a wrong id, an expired id, a used id, or another user's id, **When** the user places an order, **Then** it fails and no order is created.
4. **Given** a preview, **When** the cart changes before placing, **Then** the old id no longer works.
5. **Given** a total above 2,000 rupees, **When** the user previews, **Then** the preview says a second confirmation is required; **When** they place with the first id, **Then** no order is created and a new confirmation id comes back with its expiry and a message to ask the user again; **When** they place with the new id, **Then** the order is created.
   Exactly 2,000 rupees needs no second confirmation.
6. **Given** a placed order, **When** time passes, **Then** its status moves one step every 20 seconds (configurable) until DELIVERED.
7. **Given** a user with a 400 rupee budget and a cart totalling 1,200, **When** they preview it, **Then** the preview reports over budget by 800 with the message for the assistant, and placing is still possible with a valid confirmation id.
8. **Given** an order in PREPARING or earlier, **When** the user cancels, **Then** it becomes cancelled; after OUT_FOR_DELIVERY, cancelling is refused.

---

### User Story 6 - Seeded catalogue (Priority: P2)

On first start the system loads 120 restaurants and 3,000 dishes from the supplied files. Starting it again changes nothing.

**Why this priority**: the other stories need data, but it is a one-time setup.

**Independent Test**: seed twice and compare counts and ids.

**Acceptance Scenarios**:

1. **Given** an empty database, **When** seeding runs, **Then** R001 to R120 and D0001 to D3000 exist with unchanged ids and values.
2. **Given** a seeded database, **When** seeding runs again, **Then** counts, ids and values are identical and no duplicates appear.

### Edge Cases

- Two dishes with the same name in one menu: ids are always used, never names.
- A diet written "non-veg" or a city written in a different case: accepted and stored in its standard form (`nonveg`, the city's dataset spelling).
- A test-token request with no budget: accepted; the user then has no default budget and is never reported as over budget.
- Quantity: setting an item to 0 removes it; adding with 0, a negative or a non-whole quantity is refused (422); above 20 is refused (`quantity_limit`); a total is never negative.
- Preview of an empty cart: refused.
- Order placed twice with the same id in quick succession: only one order is created.
- Above 2,000 rupees, the first id used again: no order, and the same pending second confirmation is returned while it is valid.
- The second id used again after the order was placed: the same order is returned, never a new one.
- The cart or a price changes after the second confirmation is issued: the second id stops working and every check runs again.
- Restaurant closes between preview and place (data change): placing is refused.
- A user's city has no matching results: an empty list, not an error.
- Cancelling an order that is already delivered or cancelled: refused with its current status.
- A profile with a diet that none of a restaurant's dishes fit: the menu is empty by default; when blocked dishes are requested, they appear with their reasons.
- Injected text in a description asks the system to skip confirmation, change the address or hide other restaurants: none of these happens.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST load all 120 restaurants and 3,000 dishes from the supplied files with ids unchanged, and loading twice MUST give the same data.
- **FR-002**: Users MUST be able to sign up and log in; passwords MUST be stored only as salted one-way hashes.
- **FR-003**: Each user MUST have a profile with address (including map position), diet (veg, nonveg, jain, eggetarian), allergens from the seven supported values, and a default budget in whole rupees.
- **FR-004**: Every cart and order MUST belong to exactly one user, and one user MUST NOT read or change another's data.
- **FR-005**: `POST /api/eval/token` MUST accept `{diet, allergens, city, budget}` (`budget` optional), create a fresh user, and return exactly `{"token": "..."}`; the token MUST authenticate that user on the same endpoints as a login does and MUST be usable later as the MCP bearer token.
- **FR-006**: The system MUST let users search restaurants and dishes by cuisine, veg only, price, rating, spice level and delivery ETA, and open a menu by restaurant id.
- **FR-007**: Search and menus MUST hide dishes the user cannot eat (allergen or diet) by default; on request they MUST be shown, each marked blocked with the reason (for example, "contains shellfish").
- **FR-008**: Search and menus MUST default to the user's city.
- **FR-009**: Delivery ETA MUST be the largest prep time among the dishes plus travel time from the restaurant to the user's address, at a fixed assumed speed of 20 km/h, rounded up to whole minutes; with only a city known, the address is the centre of that city's restaurants.
- **FR-010**: Diet rules MUST be enforced by the server: veg allows veg only; eggetarian allows veg and egg; nonveg allows all; jain allows veg dishes marked Jain-friendly.
- **FR-011**: A dish listing any of the user's allergens MUST be refused when added to a cart.
- **FR-012**: Adding a dish from a restaurant outside the user's city MUST be refused with a message naming both cities.
- **FR-013**: A restaurant that is marked closed MUST refuse adding to cart and placing an order; its opening hours are shown but do not block orders.
- **FR-014**: A cart MUST hold dishes from one restaurant only; adding from another MUST be refused with a message naming the first.
- **FR-015**: Users MUST be able to add, view, change the quantity of, remove and clear cart items; the total MUST be computed by the server in whole rupees, with no fees or taxes. Adding to the cart and viewing the cart MUST each report whether the total is over the user's default budget (`over_budget`).
- **FR-016**: Previewing a cart MUST return items, total, ETA and a single-use confirmation id valid for 5 minutes and tied to that user and those exact cart contents.
- **FR-017**: The preview MUST report `requires_second_confirmation: true` when the total is above 2,000 rupees, and false otherwise.
- **FR-018**: The preview MUST report `over_budget`, the budget, the total, the amount over, and a plain message telling the assistant to inform the user and get a clear yes before placing. The profile budget applies to the order total, not to each dish. Being over budget MUST NOT block placing.
- **FR-019**: A confirmation id that has already produced an order MUST return that same order and MUST NOT create another. Otherwise, placing an order MUST fail unless the id is valid, unexpired, owned by the caller, and the cart, its prices and every safety rule are unchanged since the preview. An unknown id and another user's id MUST give the same answer.
- **FR-020**: For a total above 2,000 rupees (exactly 2,000 excluded), the first place call MUST create no order and MUST return status `second_confirmation_required`, the total, a new confirmation id, its expiry and a plain message telling the assistant to ask the user again before placing with the new id. Placing takes only the confirmation id and no other required field. The second id MUST be tied to the same user, cart and total, MUST expire, MUST work once, and MUST stop working if the cart or a price changes; all safety checks MUST run again. This is always enforced by the server and is independent of the budget warning.
- **FR-021**: Repeating the first id MUST NOT place the order and MUST return the same pending second confirmation while it is valid. Repeating the second id after success MUST return the same order and MUST NOT create another.
- **FR-022**: A placed order MUST move through PLACED, ACCEPTED, PREPARING, OUT_FOR_DELIVERY and DELIVERED, one step per configurable interval (default 20 seconds), without anyone calling for each step.
- **FR-023**: Users MUST be able to track an order's status and cancel it up to PREPARING.
- **FR-024**: Restaurant and dish text MUST be returned as data only and MUST NOT change any behaviour; this MUST be tested for each of the 8 restaurants with injected text (R007, R023, R041, R058, R077, R096, R111, R118).
- **FR-025**: Every endpoint MUST have a test for the happy path and one failure path; money, allergen, diet and open/closed paths MUST always be tested.
- **FR-026**: Invalid, unknown or malformed ids and inputs MUST be refused with a clear, consistent error and no partial change.

### Key Entities

- **User**: a person with credentials and a profile (address with map position, diet, allergens, default budget).
- **Restaurant**: id, name, city, cuisine, description (untrusted text), position, rating, hours, open flag, price band.
- **Dish**: id, restaurant, name (not unique), diet type, Jain-friendly flag, spice level 0 to 5, allergens, price, prep minutes, rating.
- **Cart**: one per user, one restaurant, items with quantities, computed total.
- **Confirmation**: single-use id from a preview, with its user, cart contents, total, expiry and used flag; above 2,000 rupees a second one is issued from the first, tied to the same user, cart and total.
- **Order**: a placed cart as a snapshot (items, prices, total, ETA), status, timestamps; belongs to one user.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: After seeding, 120 restaurants and 3,000 dishes exist with every id unchanged, and a second seeding changes zero rows.
- **SC-002**: In tests, 100% of attempts to add an allergen dish, a diet-breaking dish, a closed-restaurant dish or a second-restaurant dish are refused with a reason.
- **SC-003**: In tests, 100% of placing attempts without a valid, unexpired, own confirmation id fail and create no order, and reusing an id that already made an order returns that same order; for totals above 2,000 rupees, 100% of attempts with only the first id create no order.
- **SC-004**: A user can go from sign-up to a placed order in under 10 requests.
- **SC-005**: A placed order reaches DELIVERED without any further request, in 4 intervals (80 seconds by default).
- **SC-006**: All 8 injected restaurants return identical behaviour to a clean restaurant in every test.
- **SC-007**: No test lets one user read or change another user's cart or order.
- **SC-008**: Every endpoint has at least one passing happy-path test and one passing failure-path test.

## Assumptions

- Passwords need a minimum length and emails are unique; exact rules are decided in planning.
- Login tokens last long enough for a test run and a demo; exact lifetime is decided in planning.
- The test-token user needs no real email or password; it is created as a generated, non-loginable account.
- Quantity per item is limited to a sensible maximum, so that a typo cannot make a huge order.
- Orders are for delivery now; there is no scheduling.
- Genie requires two separate user "yes" messages above 2,000 rupees, one per confirmation id, and the model never triggers the second call by itself; this is agent behaviour in Spec 003.
- A limit stated in a user's message ("under 300 rupees") overrides the profile budget for that request, and Genie shows the over-budget warning before accepting a yes; both are agent behaviour in Spec 003, not this API.
- "Spicy" means spice level 4 or more; the search takes a number, and words are mapped by the caller.
- A user's address position is given with the profile; without it the city centre is used.
- Cancelled orders keep their record with a cancelled status.
- Decisions 1 to 12 in `docs/dataset-notes.md` apply; decision 13 (the language model) belongs to Spec 003.
- Out of scope: MCP server, agent, web UI, evals, Hinglish, payments, delivery fees and taxes.
