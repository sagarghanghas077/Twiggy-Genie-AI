# Research: Voice ordering

## R1. Speech recognition
- **Decision**: `window.SpeechRecognition || window.webkitSpeechRecognition`; one recognition
  per mic tap (`continuous = false`, `interimResults = false`, `lang` from the switch). On
  `result`, append the transcript to the box (a space between, cut to 1,000 characters). On
  `error` (`not-allowed`, `no-speech`, `network`, …) stop and show a short note; on `end`, show
  not listening.
- **Rationale**: one phrase per tap matches "speak, read, then send" and avoids a mic that stays
  open. Interim results would rewrite the box while the user is reading it.
- **Alternatives**: continuous listening (rejected: harder to stop, can pick up the speaker's
  own voice); a recognition library or cloud service (rejected: new dependency and key).

## R2. Speech output
- **Decision**: `speechSynthesis.cancel()` then `speechSynthesis.speak(new
  SpeechSynthesisUtterance(text))` with `lang` en-IN, or hi-IN when the switch is Hindi. Called
  once per turn from the `done` handler with `data.reply` (which includes the code-written
  preview line and any fixed reply), or from the error path with the error text.
- **Rationale**: the `done` reply is the final text; token events are the draft and are never
  read (FR-007). `cancel()` first means a new reply never queues behind an old one.
- **Alternatives**: reading tokens as they stream (rejected by the spec); choosing a specific
  voice by name (rejected: voices differ per device; `lang` is enough).

## R3. Stopping
- **Decision**: `speechSynthesis.cancel()` on submit, mic start, new chat, toggle off, and on
  unmount (sign out / leaving); the recognition object's `abort()` on unmount.
- **Rationale**: FR-008; one `stop()` in the hook keeps the call sites to one line each.

## R4. Where state lives
- **Decision**: `App` holds `speakerOn` (the toggle is in the header) and passes it to `Chat`;
  `Chat` holds the language switch value (the mic sits there) and the listening state via the
  hook.
- **Rationale**: the smallest change to the existing tree; no context or store needed.

## R5. Test tooling
- **Decision**: Vitest 5.1 (supports Vite ^8), jsdom 31, @testing-library/react 16.3 with its
  required peer @testing-library/dom 10.4; `fireEvent` rather than user-event (no extra
  dependency). Test settings in `vite.config.js`. CI: a step that runs `npm ci` and `npm test`
  in `web/` with Node 24, in the existing job.
- **Rationale**: the user's choice of 26 Dec; Vitest reuses the Vite config, so no Babel or
  Jest setup.
- **Docker**: `npm ci` in the web stage also installs the development dependencies; the build
  output is unchanged and they never reach the final image.

## R6. Faking the browser in tests
- **Decision**: install fake `SpeechRecognition` (a class whose `start()` is recorded and whose
  test helper fires `onresult` / `onend`) and fake `speechSynthesis` (`speak`, `cancel` as
  `vi.fn()`) on `window` per test; delete them for the unsupported test. Fake `events()` from
  `api.js` with `vi.mock` to yield `ready`, `token`, then `done`.
- **Rationale**: jsdom has neither API, so the unsupported case is the default and the
  supported cases are explicit.
