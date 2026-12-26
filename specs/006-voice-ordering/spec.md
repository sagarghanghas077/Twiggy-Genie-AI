# Feature Specification: Voice ordering

**Feature Branch**: `feat/voice-ordering`

**Created**: 2026-12-26

**Status**: Draft

**Input**: User description: "Spec 006: voice ordering, the brief's bonus "Voice ordering
(speech in and out)". Frontend only, using the browser's own speech support: no new server code,
dependency or key." (full text in the conversation of 26 Dec 2026, with the decisions already
made: test tooling as development-only additions, branch `feat/voice-ordering` from
`development`, and the cut-off below)

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Speak a request instead of typing (Priority: P1)

A signed-in user taps the mic button by the chat box and says "something spicy under 300" or
"kuch teekha mangao 300 ke andar". The words appear in the chat box. The user reads them, fixes
any mistake, and sends them as if typed. A spoken "yes" or "haan" after a preview is sent the
same way and goes through the same yes check as typed text.

**Why this priority**: speech in is the half of the bonus a user notices first, and it has the
only safety question: voice must never place an order by itself.

**Independent Test**: with only this story built, in a browser with speech support, speaking
fills the chat box and nothing is sent until the user presses Send; in a browser without it, the
mic button is absent and typing works as before.

**Acceptance Scenarios**:

1. **Given** a browser with speech recognition, **When** the user taps the mic and speaks,
   **Then** the recognised words appear in the chat box, the mic shows it is listening until
   speech ends, and no message is sent.
2. **Given** recognised text in the box, **When** the user edits it and presses Send, **Then**
   the edited text is sent exactly as typed text would be.
3. **Given** an open preview, **When** the user says "yes" or "haan" and presses Send, **Then**
   the order is placed only if the same text typed would have placed it; the Confirm button
   still works as before.
4. **Given** text already in the box, **When** the user speaks, **Then** the recognised words
   are added after the existing text, not in place of it.
5. **Given** the language switch set to Hindi, **When** the user says "haan", **Then** the box
   shows what the browser recognised (for example "हाँ"), and sending it is handled by the
   existing yes check (Spec 005 includes the Devanagari forms).
6. **Given** a browser without speech recognition, **When** the chat loads, **Then** no mic
   button or language switch is shown and the chat works as before.

---

### User Story 2 - Hear Genie's replies (Priority: P2)

A user turns on the speaker toggle. From then on, each of Genie's replies is read aloud once it
has finished arriving, including the preview line code adds (total and delivery time) and the
fixed replies written by code.

**Why this priority**: speech out completes the "speech in and out" bonus, but the chat is fully
usable without it, so it comes second.

**Independent Test**: with the toggle on, a finished reply is read aloud once; with it off
(the default), nothing is read.

**Acceptance Scenarios**:

1. **Given** the chat loads, **When** the user has not touched the toggle, **Then** it is off
   and nothing is read aloud.
2. **Given** the toggle is on, **When** a reply finishes arriving, **Then** its final text is
   read aloud once; partial text is never read while it is still arriving.
3. **Given** the toggle is on, **When** a turn ends in a fixed reply or an error message,
   **Then** that text is read aloud.
4. **Given** a reply is being read, **When** the user turns the toggle off, starts the mic,
   starts a new chat or sends another message, **Then** reading stops at once.
5. **Given** a browser without speech output, **When** the chat loads, **Then** no speaker
   toggle is shown.

---

### Edge Cases

- The user refuses microphone permission, or the browser reports a recognition error or no
  speech: listening stops, a short note says so next to the chat box, the box keeps any text it
  had, and typing works.
- The user taps the mic again while listening: listening stops; text already recognised stays.
- Recognition is still running when a turn is in progress: the user can still edit the box but,
  as today, cannot send until the turn ends.
- A new reply finishes while an earlier one is still being read: the earlier reading stops and
  the new one is read.
- Order status lines ("Your food is on its way.") and the tool trace are not read aloud; only
  Genie's replies are.
- Recognised text longer than the chat box limit (1,000 characters) is cut to the limit, as
  typing is.
- The page is left or signed out while listening or speaking: both stop.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The chat box MUST show a mic button only where the browser supports speech
  recognition.
- **FR-002**: Tapping the mic MUST start listening once; recognised words MUST be put into the
  chat box (after any text already there) and MUST NOT be sent automatically. Tapping again, or
  the end of speech, MUST stop listening.
- **FR-003**: A language switch next to the mic MUST offer English (India) and Hindi (India),
  default English (India); it applies to listening. Reading aloud uses Hindi (India) when a
  reply is mostly Devanagari and English (India) otherwise (changed 26 Dec after the live test).
- **FR-004**: Sending recognised text MUST use exactly the same path as typed text. Voice MUST
  NOT place, confirm or cancel an order by itself; the yes, vague and cancel checks stay in
  server code, unchanged.
- **FR-005**: The Confirm button and every existing chat behaviour MUST work unchanged, with or
  without speech support.
- **FR-006**: A speaker toggle, off by default, MUST be shown only where the browser supports
  speech output; its setting lasts for the page session.
- **FR-007**: When the toggle is on, each of Genie's replies MUST be read aloud once, after it
  has finished arriving, using the final reply text (which includes the preview line and any
  fixed reply written by code), and the error text when a turn fails.
- **FR-008**: Reading aloud MUST stop when the toggle is turned off, the mic starts, a message
  is sent, a new chat starts, or the page is left.
- **FR-009**: A permission refusal or recognition error MUST stop listening and show a short
  note; the chat MUST stay usable by typing.
- **FR-010**: The mic button and speaker toggle MUST have accessible names and show their state
  (listening / not listening, on / off) to assistive technology.
- **FR-011**: No server code, server dependency, runtime dependency or key is added. Test
  tooling is added as development-only dependencies, with a test command, and the frontend tests
  run in CI.
- **FR-012**: Automated component tests with the speech functions replaced by fakes MUST cover:
  an unsupported browser (no mic, no toggle, chat works); recognised text arriving in the box
  without being sent; a finished reply read aloud when the toggle is on and not when it is off.
- **FR-013**: The README "Bonus features" section MUST get a short Voice part: what it does,
  which browsers support it, that voice never orders by itself, and that some browsers send
  recorded speech to their own speech service.

### Key Entities

- **Voice settings** (page session only, not stored on the server): speaker on/off, voice
  language (English (India) or Hindi (India)).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In a browser with speech support, a user can speak a request and send it with one
  tap of the mic and one press of Send, and see the words before sending in 100% of attempts.
- **SC-002**: 0 orders are placed by voice without the user pressing Send or Confirm; the
  existing yes, vague and cancel tests pass unchanged.
- **SC-003**: With the speaker on, every finished reply in a test conversation is read exactly
  once; with it off, none is.
- **SC-004**: In a browser without speech support, the chat looks and behaves as before: no
  voice controls, all existing frontend and server tests pass.
- **SC-005**: The new component tests run in CI on every push and pass.
- **SC-006**: Voice is merged before late Sunday 27 Dec 2026; otherwise the project ships
  without it (the cut-off decided on 26 Dec).

## Assumptions

- Speech support is the browser's own (Chrome and Edge have recognition and output; Safari
  has output and partial recognition; Firefox has output only). Where only one half exists,
  only that half's control is shown.
- Recognition in some browsers sends audio to the browser maker's speech service; the app adds
  no service of its own and states this in the README.
- Replies in Hinglish (Latin script) are read with the English (India) voice unless the user
  set the switch to Hindi; replies are not translated.
- Voice settings are not saved between visits; a returning user starts with the speaker off.
- Order status lines and tool traces are not read aloud (kept short and predictable).
- Out of scope: wake words, continuous hands-free conversation, voice-only confirmation,
  server-side speech, and any new language beyond English and Hindi.
