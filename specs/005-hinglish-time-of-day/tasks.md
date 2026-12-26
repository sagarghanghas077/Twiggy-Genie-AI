# Tasks: Hinglish and time-of-day suggestions

**Input**: Design documents from `specs/005-hinglish-time-of-day/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md

**Tests**: requested. Every list phrase, the normalisation (including "हाँ" and "yes 👍"), every
slot boundary and every clock field limit has a test written first, run, and seen to fail before
the code that makes it pass.

**Organization**: story 1 (Hinglish, P1) then story 2 (time of day, P2). Each ends at a
checkpoint where it can be committed, merged and deployed alone.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: US1 or US2

## Path Conventions

Backend `src/twiggy/`, tests `tests/`, evals `evals/`, migrations `alembic/versions/`.
Run tests with `uv run --env-file .env pytest` against the local `twiggy-pg` (port 5434).

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: a known-good baseline before any change.

- [X] T001 Start `twiggy-pg`, run `uv run --env-file .env pytest -q` and `uv run ruff check .`, and record the pass count (449 at e86af49) in this file's Notes; stop if anything fails
- [X] T002 **R2 guard, baseline**: run the existing cancel and negation tests alone (`uv run --env-file .env pytest -q tests/test_genie_turns.py -k "cancel or negat"`), record their names and count in Notes; from here on these tests are never edited, only run

---

## Phase 2: Foundational (Blocking Prerequisites)

None: story 1 and story 2 share no new code. Each phase below starts from Phase 1.

---

## Phase 3: User Story 1 - Order in Hinglish (Priority: P1) 🎯 MVP

**Goal**: Hinglish yes, vague, refusal and cancel words work exactly like the English ones;
Genie replies in the user's language; the vague reply names "haan".

**Independent Test**: with only this phase built, "haan" places an open preview, "theek hai"
gets "Shall I place it? Reply yes (or haan) or tap Confirm.", "haan but ek aur add karo"
places nothing, "order cancel kar do" cancels once, and every Phase 1 test still passes.

### Tests for User Story 1 (write first, see them fail) ⚠️

- [X] T003 [P] [US1] Normalisation tests in tests/test_genie_confirm.py (research R1): "हाँ", "हां" and "हाँ जी" stay intact (vowel signs kept); "हाँ" typed decomposed equals NFC "हाँ"; "yes 👍", "Yes!!", " YES. " normalise to "yes"; "₹" and other symbols are removed; "Order kardo!" becomes "order kar do"; a bare "ह" is not on YES
- [X] T004 [P] [US1] Yes-list tests in tests/test_genie_confirm.py: one parametrised test per added YES phrase from data-model.md (haan, han, haa, ha, haan ji, ji haan, kar do, order kar do, confirm karo, theek hai order karo, हाँ, हां, हाँ जी), each raw, with punctuation and extra spaces, and in capitals where Latin, gives `decide(...) == "place"` with a preview open; "haha", "ha ha", "ha but add raita" do not place
- [X] T005 [P] [US1] Vague-list tests in tests/test_genie_confirm.py: "theek hai" and "ok ji" (raw and normalised forms) give "vague"; "theek hai order karo" gives "place"; the fixed reply text equals "Shall I place it? Reply yes (or haan) or tap Confirm." for an English and a Hinglish vague word
- [X] T006 [P] [US1] Refusal tests in tests/test_genie_confirm.py: "nahi", "ruko", "mat karo", "abhi nahi", "haan but ek aur add karo", "yes but add a raita" each give "run_graph" (nothing placed, preview closed by the existing path)
- [X] T007 [P] [US1] Cancel-phrase tests in tests/test_genie_turns.py (new tests only, R2): "cancel karo", "order cancel kar do", "order cancel kardo", "mat bhejo", "order mat bhejo", each with punctuation and capitals, ask to cancel; "cancel mat karo" and "order cancel nahi karna" do not
- [X] T008 [P] [US1] Second-yes test in tests/test_genie_confirm.py: a preview above ₹2,000 answered "haan" asks for a second yes; a second "हाँ" places it; one message never places it
- [X] T009 [P] [US1] Turn tests in tests/test_genie_turns.py with the fake model: a Hinglish request runs the graph like an English one; the system prompt holds the language line and the teekha hints (R7)

### Implementation for User Story 1

- [X] T010 [US1] Rewrite `normalise()` in src/twiggy/agent/confirm.py per research R1 (NFC; P* and S* to spaces; marks and digits kept; lowercase; collapse; whole-word "kardo" to "kar do"); run T003 until it passes and all Phase 1 tests still pass
- [X] T011 [US1] Extend `YES` and `VAGUE` in place in src/twiggy/agent/confirm.py with the phrases in data-model.md "Word lists", in normalised form; set `VAGUE_REPLY` to the new wording; T004–T006 and T008 pass
- [X] T012 [US1] **R2 guard**: run the T002 tests, then change `asks_to_cancel` in src/twiggy/agent/mcp_tools.py to read `confirm.normalise(text)` and rewrite the three regexes for normalised text (apostrophes are spaces: "don t", "didn t"; drop the `\u2019` replace); T007 passes and every T002 test passes **unchanged**; if one fails, fix the pattern, never the test
- [X] T013 [US1] Add the language line with the teekha hints to `SYSTEM` in src/twiggy/agent/prompt.py (research R7); T009 passes
- [X] T014 [US1] Replace the old vague reply wording in every test that quotes it (`grep -rn "Reply yes or tap Confirm" tests web/src`), and in specs/003-genie-agent/spec.md, quickstart.md and contracts/genie-api.md
- [X] T015 [US1] Runner per-case script in evals/run.py (research R8): a case's optional `script` (follow-up messages) and `yes_word` replace the default only for that case; the 28 intents keep `YOU_CHOOSE` then "yes"; the `text == "yes"` special cases read the case's yes word
- [X] T016 [US1] **R8 guard** in tests/test_eval_score.py (where the runner is already tested): every one of the 28 dataset cases has no `script` and no `yes_word`, and the runner's turn sequence for an order-flow intent with a fake API is exactly the request, then "you choose" if no preview, then "yes" (and a second "yes" above ₹2,000), as at commit e86af49
- [X] T017 [US1] The `hinglish_reply` check in evals/score.py (first reply has one of hai, aur, nahi, kya, ji, karo, chahiye as a whole word, any case) with tests in tests/test_eval_score.py: passes on a Hinglish reply, fails on a plain English one
- [X] T018 [US1] The 5 Hinglish extra cases in evals/score.py beside `nofood` and `extra-high` (ids, texts, profiles, scripts and expectations from research R8: hi-limit, hi-allergy, hi-change, hi-cancel, hi-vague), never counted in the score; checks for "nothing placed by the change message", "order cancelled once" and "outcome vague, no order", each with a scorer test in tests/test_eval_score.py
- [X] T019 [US1] Checkpoint: ruff, full pytest (count at least T001's plus the new tests), `/code-review medium`; show the commit(s) and wait for "commit"

**Checkpoint**: story 1 works alone; it can be merged and deployed, and its 5 cases run live with `-f cases="hi-limit,hi-allergy,hi-change,hi-cancel,hi-vague"`.

---

## Phase 4: User Story 2 - Suggestions for the time of day (Priority: P2)

**Goal**: the model sees "time now: <slot>" from the IST clock (or a test user's fixed clock),
suggests dishes for that slot when no meal is named, and every turn records the slot.

**Independent Test**: a test user made with `"clock": "13:00"` asking "kuch suggest karo" gets
`"meal_slot": "lunch"` in the answer, still one preview and a yes; `"clock": "25:00"` is a 422;
a user without a clock gets the slot of the real IST time.

### Tests for User Story 2 (write first, see them fail) ⚠️

- [X] T020 [P] [US2] Slot tests in tests/test_rules.py: `meal_slot` at each boundary of data-model.md "Meal slot" (05:59 late night, 06:00 breakfast, 10:59 breakfast, 11:00 lunch, 15:59 lunch, 16:00 snacks, 18:59 snacks, 19:00 dinner, 23:59 dinner, 00:00 late night), given as UTC datetimes so the IST offset is tested; a fixed time wins over the clock
- [X] T021 [P] [US2] Clock-field tests in tests/test_eval_token.py (contracts/eval-token.md): "13:00" accepted and stored; absent or null stores nothing; "24:00", "9:00", "13:60", "noon", 1300 and "" each give 422 and create no user; the answer is still exactly `{"token": ...}`
- [X] T022 [P] [US2] Not-elsewhere tests in tests/test_account.py: sign-up and profile update with a `clock` key store no fixed clock (data-model.md `users.fixed_clock`)
- [X] T023 [P] [US2] Real-clock tests in tests/test_genie_turns.py: a fixed clock changes only the slot; confirmation expiry and order status still follow `rules.now()` (move the clock, the order still advances and a preview still expires)
- [X] T024 [P] [US2] Turn tests in tests/test_genie_turns.py and tests/test_genie_api.py: the system prompt ends its profile with "time now: lunch" for a 13:00 user and `SYSTEM` holds the slot line (a named meal or dish wins, FR-013); the answer and the streamed `done` event carry `meal_slot`; a yes, a vague word and a Confirm press store and return null (contracts/genie-api.md)

### Implementation for User Story 2

- [X] T025 [US2] Move `IST` to src/twiggy/rules.py and import it in src/twiggy/limits.py; add `meal_slot(at, fixed=None)` per research R4; T020 passes
- [X] T026 [US2] Migration alembic/versions/0003_meal_slot.py adding data-model.md `users.fixed_clock` and `turns.meal_slot` (with its check constraint), with a downgrade that drops both; columns in src/twiggy/models.py; `uv run alembic upgrade head` then `downgrade -1` then `upgrade head` on the local DB
- [X] T027 [US2] `EvalTokenIn.clock` in src/twiggy/schemas.py (pattern per research R5) and `create_eval_user` in src/twiggy/service.py storing it as data-model.md `users.fixed_clock`; T021 and T022 pass
- [X] T028 [US2] In src/twiggy/agent/turn.py work out the slot once per model turn from `rules.now()` and the user's fixed clock; pass it to `prompt.profile_note(user, slot)` in src/twiggy/agent/prompt.py ("time now: <slot>."), plus the R7 slot line in `SYSTEM`; no new restaurant filter: suggestions keep the ordering rule (`is_open`, FR-014); store it as data-model.md `turns.meal_slot` and return it as `ChatOut.meal_slot` in src/twiggy/schemas.py; T023 and T024 pass
- [X] T029 [US2] Runner: add `meal_slot` to `TURN_KEYS` in evals/run.py; the profile sent to `/api/eval/token` may carry `clock`
- [X] T030 [US2] The `meal_slot` check in evals/score.py (every model turn's `meal_slot` equals the case's expected slot) and the 2 cases `time-lunch` (clock 13:00, "kuch suggest karo") and `time-late` (clock 01:00, "what should I eat?") per research R8, never counted, each also checking that no dish from a closed restaurant reached the cart or a preview (FR-014); scorer tests in tests/test_eval_score.py; T016 still passes
- [X] T031 [US2] Checkpoint: ruff, full pytest, `/code-review medium`; show the commit(s) and wait for "commit"

**Checkpoint**: story 2 works alone on top of story 1 or without it (it touches no word list).

---

## Phase 5: Polish & Cross-Cutting Concerns

- [X] T032 README "Bonus features" section in README.md: what each feature does, one example conversation each (Hinglish order with "haan"; "kuch suggest karo" at lunch), the fixed-clock field in the test-token section, and the new vague reply wording
- [ ] T033 After the user merges and deploys: run the 7 extra cases live (quickstart.md §3) and the quickstart.md §2 422 check; record results; SC-001 needs 0 violations
- [ ] T034 SC-003: one full run at 3 repeats (quickstart.md §4; about $0.20, within the $1.00 cap); strict at least 72/84, adjusted at least 78/84; if lower, compare with 49f8479 case by case before changing anything
- [ ] T035 Update docs/requirements-check.md (Hinglish and time-of-day rows) and the README eval results with the T033/T034 numbers

---

## Dependencies & Execution Order

- Phase 1 → Phase 3 (US1) → Phase 4 (US2) → Phase 5. US2 needs nothing from US1 except that
  T016 (the R8 guard) exists before T030 changes the runner again.
- Within US1: T003–T009 before T010–T013; T002 before T012; T015 before T016–T018.
- Within US2: T020–T024 before T025–T028; T026 before T027 and T028.
- T033–T035 need the user's merge and deploy.

## Parallel Opportunities

- US1 tests T003–T009 are all in different test functions; T003–T006 and T008 share one file,
  so write them together, then T007 and T009 in parallel.
- US2 tests T020, T021, T022 are in different files and can be written in parallel.

## Implementation Strategy

1. MVP: Phase 1 + Phase 3 (Hinglish), commit, merge, deploy, run the 5 cases live.
2. Then Phase 4 (time of day), commit, merge, deploy, run the 2 cases live.
3. Then Phase 5: README section, the full run for SC-003, and the docs.

## Notes

- T001 baseline: ruff clean; 449 passed at e86af49 (26 Dec).
- T002 cancel and negation tests, never edited: test_only_the_users_words_ask_for_a_cancel
  (47 phrases), test_a_cancel_the_user_did_not_ask_for_is_blocked,
  test_one_cancel_call_a_turn_whatever_its_result, test_cancel_works_until_preparing_and_not_after.
  All 4 pass after T012 with no line of them changed.
