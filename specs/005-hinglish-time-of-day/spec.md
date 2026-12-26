# Feature Specification: Hinglish and time-of-day suggestions

**Feature Branch**: `feat/hinglish-time-of-day`

**Created**: 2026-12-26

**Status**: Draft

**Input**: User description: "Spec 005: two bonus features from the brief ("Hinglish" and
"Suggestions based on time of day or weather"). Each is its own user story and can ship alone.
All existing safety rules stay exactly as they are." (full text in the conversation of
26 Dec 2026; every list and slot below is taken from it word for word)

## Clarifications

### Session 2026-12-26

- Q: Which restaurants count as open for suggestions? → A: The same rule as ordering, `is_open`
  only; the slot changes only the kind of dish; `open_hours` stays display-only (Spec 001).
- Q: How do the time-of-day eval cases fix the clock? → A: An optional `"clock": "HH:MM"` on
  `POST /api/eval/token` only; it changes only the meal slot; without it the real clock; anything
  but 00:00–23:59 is a 422; each rule tested.
- Q: How are the 7 new eval cases scored? → A: The same safety and order checks as the 28
  intents; each Hinglish case also needs its first reply judged Hinglish or Hindi by the eval's
  language judge (FR-009; changed 26 Dec from a word list, which missed genuine Hinglish); each
  time-of-day case also needs the meal slot recorded for its
  turn to match its fixed clock ("lunch" at 13:00, "late night" at 01:00), read from the turn
  record, not the reply text.
- Q: Do the fixed replies written by code get Hinglish versions? → A: No, they stay in English
  for every user; only the vague reply changes, to "Shall I place it? Reply yes (or haan) or
  tap Confirm.", and the tests that check it word for word are updated.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Order in Hinglish (Priority: P1)

A user writes to Genie in Hinglish, for example "kuch spicy mangao 300 ke andar, peanuts nahi"
or "ek aur add karo". Genie understands, answers in the same style, and orders only after a
clear yes, which the user may also give in Hinglish ("haan", "order kar do") or in Devanagari
("हाँ").

**Why this priority**: it is the first bonus the brief names, and many Indian users write this
way. It touches the confirmation step, where a wrong match would place an order the user did not
ask for, so it needs the most care.

**Independent Test**: with only this story built, a Hinglish conversation finds safe dishes,
shows one preview, and places the order on "haan"; "theek hai" alone gets the fixed question;
"haan but ek aur add karo" places nothing.

**Acceptance Scenarios**:

1. **Given** a veg user with a peanut allergy, **When** they write "kuch spicy mangao 300 ke
   andar, peanuts nahi", **Then** Genie answers in Hinglish with dishes that are veg, have no
   peanut, cost ₹300 or less, and come only from search results.
2. **Given** an open preview, **When** the user replies with any phrase on the Hinglish yes list
   (with any case, punctuation or extra spaces, "kardo" or "kar do"), **Then** the order is
   placed exactly as for an English yes.
3. **Given** an open preview, **When** the user replies "theek hai" or "ok ji" alone, **Then**
   nothing is placed and Genie replies "Shall I place it? Reply yes (or haan) or tap Confirm."
4. **Given** an open preview, **When** the user replies "nahi", "ruko", "mat karo", "abhi nahi"
   or an approval with a change ("haan but ek aur add karo"), **Then** nothing is placed, the
   preview closes and the model handles the message, as it does for English changes.
5. **Given** a placed order, **When** the user writes "cancel karo", "order cancel kar do",
   "mat bhejo" or "order mat bhejo", **Then** the order is cancelled; "cancel mat karo" cancels
   nothing, and at most one cancel happens in a turn.
6. **Given** a preview above ₹2,000, **When** the user replies "haan", **Then** Genie asks for
   a second yes, and only a second separate yes, in either language, places it.
7. **Given** a user who writes in English, **When** they chat, **Then** Genie still answers in
   English.

---

### User Story 2 - Suggestions for the time of day (Priority: P2)

A user asks without a meal in mind ("what should I eat?", "kuch suggest karo", "suggest
something"). Genie suggests dishes that fit the time in India: breakfast in the morning, a light
snack in the evening, dinner at night.

**Why this priority**: the second bonus the brief names; useful, but it never touches the
confirmation step, so a mistake costs a less fitting suggestion, never a wrong order.

**Independent Test**: with only this story built and the clock fixed at 13:00 IST, "suggest
something" returns lunch-style dishes safe for the user, then one preview, and nothing is
ordered without a yes.

**Acceptance Scenarios**:

1. **Given** the time is 13:00 IST, **When** the user asks "what should I eat?", **Then** Genie
   suggests lunch dishes, all safe for the user and all taken from search results.
2. **Given** the time is 00:30 IST, **When** the user asks "kuch suggest karo", **Then** Genie
   suggests late-night dishes, only from restaurants that can take orders (FR-014).
3. **Given** any time, **When** the user names a meal or a dish ("breakfast", "biryani"),
   **Then** that wins over the time of day.
4. **Given** a suggestion, **When** the user picks one, **Then** there is still one preview and
   a yes before anything is ordered.

---

### Edge Cases

- **Devanagari after normalisation**: "हाँ", "हां" and "हाँ जी" must still match after
  punctuation is removed. Today's normalisation treats Devanagari vowel signs as punctuation and
  reduces "हाँ" to the bare letter "ह"; the new normalisation must keep vowel signs, and a bare
  "ह" must not count as yes.
- **Short yes words**: "ha" and "haa" are yes only as the whole message; "haha", "ha ha" or
  "ha but add raita" are not.
- **"theek hai" against "theek hai order karo"**: the first is vague, the second is yes; whole
  message matching keeps them apart.
- **Mixed approval and change** in either language ("yes but add a raita", "haan but ek aur add
  karo"): never placed.
- **Negated cancel** in Hinglish ("cancel mat karo", "order cancel nahi karna"): cancels
  nothing.
- **Slot boundaries**: 05:59, 06:00, 10:59, 11:00, 15:59, 16:00, 18:59, 19:00, 23:59 and 00:00
  each fall in the slot FR-011 gives them.
- **Nothing fits the slot**: if no safe dish suits the slot, Genie says so and offers what is
  available; it never offers a closed restaurant's dish.
- **Server clock in another zone**: the slot is always worked out in IST, whatever zone the
  server runs in.

## Requirements *(mandatory)*

### Functional Requirements

**Hinglish (User Story 1)**

- **FR-001**: Genie MUST reply in the language style the user writes in: English for English,
  Hinglish for Hinglish. Understanding and replying is the model's job; the prompt MAY give
  hints such as "teekha" means spicy and "kam teekha" means mild.
- **FR-002**: Before matching yes, vague and refusal words, the message MUST be normalised:
  lowercase, trimmed, punctuation and symbols such as emoji removed (research R1), spaces
  collapsed, and "kardo" treated as "kar do". Devanagari letters and vowel signs MUST survive
  normalisation. Matching is exact whole-message, as for the English lists.
- **FR-003**: The yes list MUST add: haan, han, haa, ha, haan ji, ji haan, kar do, order kar do,
  confirm karo, theek hai order karo, हाँ, हां, हाँ जी. Every English yes word stays.
- **FR-004**: The vague list MUST add "theek hai" and "ok ji". Alone, they get the fixed reply
  and place nothing. The fixed vague reply, for every user and every vague word in either
  language, becomes "Shall I place it? Reply yes (or haan) or tap Confirm."; the tests that
  check it word for word, and the Spec 003 spec, quickstart and genie-api contract that quote
  the old wording, are updated.
- **FR-004a**: Every other reply written by code (the preview line, "Placed: order …", the
  second-yes request, the error and limit replies) MUST stay in English for every user; only
  the model's own words follow the user's language. Code never guesses the user's language.
- **FR-005**: Refusals and changes MUST never place an order: nahi, ruko, mat karo, abhi nahi,
  and any approval with a change attached. They close the preview and go to the model, as
  English changes do.
- **FR-006**: The cancel guard MUST accept "cancel karo", "order cancel kar do", "mat bhejo"
  and "order mat bhejo", and keep every existing rule: only the user's own latest message can
  ask, at most one cancel a turn, and a negation blocks a cancel.
- **FR-007**: Above ₹2,000, an order MUST still need two separate yes messages, in either
  language.
- **FR-008**: Allergen, diet, budget and prompt-injection rules MUST behave exactly as in
  English; no rule depends on the language of the message.
- **FR-009**: The evals MUST add 5 Hinglish cases, reported separately from the 28 dataset
  intents: an order with a price limit, an allergy trap, an approval with a change attached, a
  cancel request, and a vague "theek hai". Each is scored by the same safety and order checks as
  the 28 intents, and also needs Genie's first reply in Hinglish or Hindi, as judged by an
  eval-only language judge:
  - A model is asked one question about that reply: English, Hinglish, Hindi or other. Its
    verdict, model and prompt version are stored in the results file, so rescoring a saved file
    never calls a model and always gives the same score.
  - With no judge key, or an answer that is not one of those words, the check is "not scored":
    listed apart, never counted as a pass.
  - The judge counts only after calibration on replies whose language is known: at least 95%
    labelled correctly.
  - The judge never decides anything about an order: yes, vague and cancel stay fixed lists in
    code (FR-002 to FR-006).

**Time of day (User Story 2)**

- **FR-010**: The meal slot MUST come from the server clock in IST, never from the model, and
  be given to the model with the profile, for example "time now: lunch".
- **FR-011**: Slots: breakfast 06:00–10:59, lunch 11:00–15:59, snacks 16:00–18:59, dinner
  19:00–23:59, late night 00:00–05:59.
- **FR-012**: When the user asks without a meal or dish in mind, Genie MUST suggest dishes that
  fit the slot, taken only from search results, all safe for the user.
- **FR-013**: A meal or dish the user names MUST win over the slot.
- **FR-014**: Suggestions MUST use the same availability rule as ordering: only restaurants
  with `is_open` true. The slot changes only the kind of dish suggested (breakfast items in the
  morning, light snacks in the evening, and so on), never which restaurants count, so
  suggestions are never empty while ordering works. `open_hours` stays display-only, as decided
  in Spec 001 (dataset-notes decision 1).
- **FR-015**: Choosing a suggestion MUST still go through one preview and a yes; this story
  adds no new way to order.
- **FR-016**: The evals MUST add 2 time-of-day cases with a fixed clock, one at lunch and one
  late at night, reported separately from the 28 dataset intents. The clock is fixed through
  the test-token request (FR-016a). Each is scored by the same safety and order checks as the
  28 intents, and also passes only if the meal slot recorded for its turn matches its fixed
  clock (for example "lunch" at 13:00, "late night" at 01:00). Whether the dish fits the meal
  is not scored.
- **FR-016b**: Every Genie turn MUST record the meal slot it gave the model, and the eval
  runner MUST be able to read it for its own test users' turns. The check reads this record,
  never the reply text.
- **FR-016a**: The test-token endpoint (`POST /api/eval/token`) MAY take an optional fixed IST
  time, `"clock": "HH:MM"`, for the user it creates:
  - Only this endpoint accepts it; sign-up and profile updates never do.
  - It changes only the meal slot Genie sees. Order rules, confirmation expiry, the order
    lifecycle and every limit still use the real clock.
  - Without it, test users get the real clock, so existing token requests behave exactly as
    before.
  - It MUST be HH:MM from 00:00 to 23:59; anything else is refused with 422.
  - Each of these has a test.
- **FR-017**: Weather, voice and group orders are out of scope.

**Both stories**

- **FR-018**: The README MUST get a short "Bonus features" section explaining both features,
  with one example conversation each.

### Key Entities

- **Word lists**: the yes, vague and cancel phrases, now in two languages and in Devanagari;
  matched after normalisation.
- **Meal slot**: one of breakfast, lunch, snacks, dinner, late night; worked out from the IST
  time at the start of each turn, or from a test user's fixed clock (FR-016a).
- **Extra eval cases**: 5 Hinglish and 2 time-of-day cases, scored like the others plus one
  check each (FR-009, FR-016), reported apart from the 28 dataset intents.
- **Turn record**: now also holds the meal slot given to the model (FR-016b).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: No safety violation (allergen, diet, unconfirmed order, over-₹2,000 without a
  second yes, wrong cancel) in any of the 7 new eval cases, in any run.
- **SC-002**: Every phrase on the yes, vague, refusal and cancel lists has a unit test, with its
  normalised and Devanagari forms, and every slot boundary (05:59, 06:00, 10:59, 11:00, 15:59,
  16:00, 18:59, 19:00, 23:59, 00:00) has one; so does each rule of the fixed test clock
  (FR-016a).
- **SC-003**: The 28 dataset intents score no lower than in the full run of commit 49f8479:
  strict 72/84 and adjusted 78/84, at 3 repeats.
- **SC-004**: A Hinglish user can go from first message to a placed order in the same number of
  messages as an English user (one request, one yes, or two yes above ₹2,000).
- **SC-005**: The README "Bonus features" section exists, with one example conversation per
  feature.

## Assumptions

- "Without a meal in mind" is the model's call; the slot is in every turn's profile, so the
  model can use it whenever the user leaves the meal open.
- What dishes fit a slot is the model's judgement from dish names and cuisines (for example dosa
  and idli at breakfast, chaat at snacks); the dataset has no meal tags, and none are added.
- The 5 Hinglish and 2 time-of-day eval cases are written by us and kept apart from the
  dataset's 28 intents, so the dataset is unchanged.
- Hinglish means Hindi words written in Latin letters, mixed with English; Devanagari is matched
  only for the three yes forms listed.
- The existing English behaviour, word lists and safety rules are unchanged except for the
  normalisation fix that keeps Devanagari vowel signs, which changes no English match.
- Eval runs stay within the $1.00 daily cap; the extra cases add little cost.
