# Tasks: Voice ordering

**Input**: Design documents from `specs/006-voice-ordering/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/voice-ui.md, quickstart.md

**Tests**: requested (FR-012). Each story's component tests are written first, run, and seen to
fail before the code that makes them pass. Both speech APIs are fakes in every test.

**Organization**: setup (test runner and CI) first, then story 1 (speak a request, P1), then
story 2 (hear replies, P2). Each story ends at a checkpoint where it can be committed, merged
and deployed alone.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: US1 or US2

## Path Conventions

Frontend `web/src/`, run from `web/`: `npm test`, `npm run build`. Server tests from the repo
root: `uv run --env-file .env pytest -q`.

---

## Phase 1: Setup (test runner before any component)

**Purpose**: `npm test` works locally and in CI before any voice code exists.

- [X] T001 Record the baseline: `npm run build` in `web/` and `uv run --env-file .env pytest -q` pass; note the pytest count in Notes
- [X] T002 Add development dependencies `vitest`, `@testing-library/react`, `@testing-library/dom` (its required peer), `jsdom` with `npm install -D` in `web/`; add `"test": "vitest run"` to `web/package.json`; commit `web/package-lock.json` (FR-011)
- [X] T003 Add `test: { environment: "jsdom" }` to `web/vite.config.js` (dev proxy unchanged)
- [X] T004 Add a smoke test `web/src/voice.test.jsx` that renders `Chat` with `events()` from `web/src/api.js` mocked and finds the "Message Genie" box; run `npm test` and see it pass (FR-012)
- [X] T005 Add a frontend step to `.github/workflows/ci.yml` in the existing job: `actions/setup-node` (Node 24, npm cache on `web/package-lock.json`), then `npm ci` and `npm test` in `web/` (FR-011, SC-005)
- [X] T006 Check the Docker web stage still builds: `npm ci && npm run build` in `web/` from a clean `node_modules`

**Checkpoint**: setup commit; CI runs the smoke test.

---

## Phase 2: User Story 1 - Speak a request instead of typing (Priority: P1)

**Goal**: a mic beside the chat box with an en-IN / hi-IN switch; recognised words go into the
box and are never sent by themselves (FR-001 to FR-005, FR-009, FR-010).

**Independent Test**: with a fake recognition, tapping the mic and firing a result puts the
words in the box and makes no chat request; without the API, no mic or switch is shown.

### Tests for User Story 1 (write first, see them fail)

- [X] T007 [US1] In `web/src/voice.test.jsx`, add a helper that installs a fake `SpeechRecognition` on `window` (records `lang` and `start()`, can fire `onresult`, `onerror`, `onend`) and removes it after each test
- [X] T008 [US1] Test: with no recognition API, no "Speak" button and no "Voice language" select; typing and Send still call `events()` once (FR-001, FR-005, SC-004)
- [X] T009 [US1] Test: tap "Speak", fire a result "something spicy under 300": the box holds that text, `events()` was not called, the button is back to "Speak" after `onend` (FR-002, SC-001)
- [X] T010 [US1] Test: with "hello" already typed, a result "world" gives "hello world"; a long result is cut to 1,000 characters (FR-002, edge case)
- [X] T011 [US1] Test: choose "Hindi (India)", tap "Speak": the recognition's `lang` is `hi-IN`; default is `en-IN` (FR-003)
- [X] T012 [US1] Test: a result "haan" then Send sends `{ message: "haan" }` through `events("/api/genie/chat", …)`, exactly as typed text (FR-004, SC-002)
- [X] T013 [US1] Test: `onerror` with `not-allowed` stops listening and shows a `role="status"` note; the box keeps its text (FR-009)
- [X] T014 [US1] Test: while listening the button is named "Stop listening" with `aria-pressed="true"`; tapping it calls `stop()` (FR-010, edge case)

### Implementation for User Story 1

- [X] T015 [US1] Create `web/src/speech.js`: `useSpeech()` returning `canListen` (either constructor exists), `listening`, `listen(lang, onText, onError)`, `stopListening()`; one recognition per tap, `interimResults` false, aborted on unmount (research R1, R3)
- [X] T016 [US1] Create `web/src/MicButton.jsx`: the "Speak" / "Stop listening" button with `aria-pressed`, and the "Voice language" select (en-IN, hi-IN), rendered only when `canListen` (contracts/voice-ui.md)
- [X] T017 [US1] Wire into `web/src/Chat.jsx`: `voiceLang` and `voiceNote` state; the mic appends text to `text` (space, 1,000 cap); the note shows under the form; Send unchanged
- [X] T018 [P] [US1] Add listening and note styles in `web/src/style.css`
- [X] T019 [US1] Run `npm test` (all pass), `npm run build`, root `pytest -q` (count unchanged), ruff; /code-review

**Checkpoint (story 1)**: show the commits; then push, PR into `development`, merge when CI
passes, merge `development` into `main`, and try the mic live in Chrome (quickstart steps 1, 2,
4, 6, 7).

---

## Phase 3: User Story 2 - Hear Genie's replies (Priority: P2)

**Goal**: a header toggle, off by default; each finished reply read once; reading stops on a new
message, mic, new chat, toggle off or leaving (FR-006 to FR-008, FR-010).

**Independent Test**: with a fake `speechSynthesis`, a finished turn is spoken once with the
`done` reply when the toggle is on, and never when off.

### Tests for User Story 2 (write first, see them fail)

- [X] T020 [US2] In `web/src/voice.test.jsx`, add a fake `speechSynthesis` (`speak`, `cancel` as `vi.fn()`) and `SpeechSynthesisUtterance` on `window`; render `App`'s header or the toggle with `Chat` as the plan wires them
- [X] T021 [US2] Test: with no `speechSynthesis`, no "Read replies aloud" toggle (FR-006)
- [X] T022 [US2] Test: toggle off (default, `aria-pressed="false"`): a turn with tokens then `done` speaks nothing (SC-003)
- [X] T023 [US2] Test: toggle on: tokens then `done` with reply R calls `speak` exactly once, with R (not the streamed draft); an `error` event speaks its message once (FR-007, SC-003)
- [X] T024 [US2] Test: `cancel` is called on Send, on mic tap, on New chat and on turning the toggle off (FR-008)
- [X] T025 [US2] Test: with "Hindi (India)" chosen, the utterance `lang` is `hi-IN`; otherwise `en-IN` (FR-003)

### Implementation for User Story 2

- [X] T026 [US2] Extend `web/src/speech.js`: `canSpeak`, `say(text, lang)` (cancel, then speak one utterance), `stopSpeaking()`; cancel on unmount (research R2, R3)
- [X] T027 [US2] Create `web/src/SpeakerToggle.jsx`: "Read replies aloud" button with `aria-pressed`, rendered only when `canSpeak`
- [X] T028 [US2] Wire `speakerOn` in `web/src/App.jsx` (header toggle) and pass it to `Chat`; in `web/src/Chat.jsx` say the final reply after `done`/`error` when on, and stop on submit, mic, New chat and toggle off
- [X] T029 [US2] Run `npm test`, `npm run build`, root `pytest -q`, ruff; /code-review

**Checkpoint (story 2)**: show the commits; push, PR, merge as for story 1; try it live in
Chrome (quickstart steps 3, 5).

---

## Phase 4: Polish

- [ ] T030 README "Bonus features": a short Voice part (what it does, browsers, voice never orders by itself, some browsers send speech to their own service) (FR-013)
- [ ] T031 [P] ARCHITECTURE.md: one line on the voice controls living only in the page
- [ ] T032 Refresh the AI_USAGE.md "As of" line (commits, tests) after Spec 006

---

## Dependencies & Execution Order

- Setup (T001–T006) before everything: the runner must work before any component test.
- Story 1 (T007–T019) needs only setup. Story 2 (T020–T029) needs setup; it reuses
  `speech.js` and `voice.test.jsx` from story 1, so it runs after story 1 here.
- Polish after the story it describes; T030 can follow story 1 with only the mic part if story
  2 misses the cut-off (SC-006).
- Within a story: tests first (seen failing), then `speech.js`, then the component, then the
  wiring.

## Parallel Opportunities

- T018 (CSS) with T015–T017. T031 with T030. Tests within a story share one file, so they run
  in sequence.

## Implementation Strategy

1. Setup, then story 1 to its checkpoint: merged and live, the MVP of the bonus.
2. Story 2 the same way.
3. If late Sunday and story 2 is not merged, ship with story 1 only, or without voice if story
   1 is not merged either (SC-006).

## Notes

- T001 baseline (6458fc1 + AA): `npm run build` passes; pytest 549 passed.
- T026: `canSpeak`, `say` and `stopSpeaking` are plain functions in `speech.js`, not part of the hook: speaking needs no React state.
- Commits: setup; story 1; story 2; docs. No server file changes in any of them.
