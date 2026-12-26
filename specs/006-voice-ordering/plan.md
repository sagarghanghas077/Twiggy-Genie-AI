# Implementation Plan: Voice ordering

**Branch**: `feat/voice-ordering` | **Date**: 2026-12-26 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/006-voice-ordering/spec.md`

## Summary

Speech in and out for the chat page, using only the browser's own speech support:

- **Speech in (story 1)**: a mic button beside the chat box, with an en-IN / hi-IN switch. The
  browser's speech recognition (`SpeechRecognition`, or `webkitSpeechRecognition`) puts the
  recognised words into the box; nothing is sent until the user presses Send, which uses the
  existing send path. So a spoken "haan" reaches the same server-side yes check as typed text.
- **Speech out (story 2)**: a speaker toggle in the header, off by default. After each turn's
  `done` (or `error`) event, the final reply text is read once with `speechSynthesis`; the
  streamed draft is never read. Reading stops when the user starts a new message, uses the mic,
  starts a new chat, turns the toggle off, or leaves.
- **Tests**: Vitest, @testing-library/react and jsdom as development dependencies, `npm test`,
  and a frontend step in `ci.yml`. Both speech APIs are replaced by fakes in the tests.

## Technical Context

**Language/Version**: JavaScript (ES modules), React 19.3, Vite 8.4; Node 24 in CI and Docker.

**Primary Dependencies**: no new runtime dependency. Browser APIs: `SpeechRecognition` /
`webkitSpeechRecognition` and `speechSynthesis` / `SpeechSynthesisUtterance`.
Development only: `vitest` 5.1 (peer `vite` ^8 is met), `@testing-library/react` 16.3,
`@testing-library/dom` 10.4 (a required peer of the former, named here so the count is honest),
`jsdom` 31.

**Storage**: none. Voice settings live in React state for the page session (data-model.md).

**Testing**: Vitest with the jsdom environment; component tests render `Chat` and the header
controls with fake speech classes installed on `window`; the chat stream is faked at the
`events()` boundary in `api.js`. Server tests (pytest) are untouched and must still pass.

**Target Platform**: evergreen browsers. Recognition: Chrome, Edge (prefixed or not), Safari
partly. Output: all of them. Each control is shown only where its API exists.

**Project Type**: existing web app in `web/` served by the FastAPI app at `/`; no server change.

**Performance Goals**: no measurable change; speech runs in the browser.

**Constraints**: no server code, server dependency, runtime dependency or key; voice never
sends, confirms or cancels anything by itself; the Docker build (`npm ci && npm run build`)
keeps working with the new development dependencies.

**Scale/Scope**: one hook, two small components, edits to `Chat.jsx` and `App.jsx`, a few CSS
rules, one test file, `package.json`, `vite.config.js` (test settings), `ci.yml`, README.

## Constitution Check

*GATE: checked before research and again after design.*

| Principle | Status |
|-----------|--------|
| I. Data is data | Pass. Replies are read as plain text; nothing spoken or recognised becomes an instruction to code. |
| II. Confirm before money moves | Pass. Recognised text only fills the box; placing still needs Send (then the server's yes check) or Confirm. FR-004. |
| III. Hard rules in the server | Pass. No rule moves to the page; the server is unchanged. |
| IV. Secrets out of git | Pass. No key; the browser's own speech service needs none. |
| V. Money is an integer | Not touched. |
| VI. Dataset ids fixed | Not touched. |
| VII. Every tool has tests | No tool changes; the new page code gets component tests (FR-012). |
| VIII. Ponytail first | Pass. Native browser APIs, no runtime library. The four development dependencies are the user's decision of 26 Dec (test tooling), with `@testing-library/dom` as a required peer. |
| IX. Review before commit and push | Applies at each checkpoint: `npm test`, `npm run build`, ruff, pytest, /code-review. |
| X. Spec-driven | Deviation, by the user's decision: clarify skipped (the spec has no open questions; see Complexity Tracking). |

Post-design re-check: unchanged; the design adds no server path, no dependency beyond the four
above, and no new way to place an order.

## Project Structure

### Documentation (this feature)

```text
specs/006-voice-ordering/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   └── voice-ui.md
├── checklists/requirements.md
└── tasks.md             # /speckit-tasks
```

### Source Code (repository root)

```text
web/
├── package.json         # + devDependencies, "test": "vitest run"
├── vite.config.js       # + test: { environment: "jsdom" }
└── src/
    ├── speech.js        # NEW: useSpeech() — support flags, listen(), say(), stop()
    ├── MicButton.jsx    # NEW: mic button + en-IN / hi-IN switch
    ├── SpeakerToggle.jsx# NEW: header toggle
    ├── Chat.jsx         # mic beside the input; read the final reply after done/error
    ├── App.jsx          # speaker state; toggle in the header; passed to Chat
    ├── style.css        # listening state, small controls
    └── voice.test.jsx   # NEW: component tests with fake speech APIs
.github/workflows/ci.yml # + setup-node, npm ci, npm test (in web/)
README.md                # Bonus features: a short Voice part
```

**Structure Decision**: everything in the existing `web/` app. One hook file holds both APIs so
the components and tests share one place that checks support.

## Complexity Tracking

| Deviation | Why needed | Simpler alternative rejected because |
|-----------|------------|--------------------------------------|
| `/speckit-clarify` skipped (Principle X) | The user's decision of 26 Dec: the spec has no open questions and its Assumptions are accepted. | Running clarify would ask nothing that changes the build, and the deadline is 27 Dec. |
| Four development dependencies | Component tests need a runner, a DOM and a render helper; the user chose these three, and `@testing-library/dom` is their required peer. | Hand-written DOM tests without a runner would be more code and not run in CI as cleanly. None ships to users. |
