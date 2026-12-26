# UI contract: voice controls

What the tests and users can rely on. Names are the accessible names the tests query.

## Mic button (in the chat form, before Send)
- Shown only when `canListen`. A `button` named "Speak" when idle and "Stop listening" while
  listening, with `aria-pressed` true while listening.
- Tap: stops any reading aloud, then starts one recognition in the chosen language.
- Result: the transcript is appended to the chat box (space-separated, max 1,000 characters).
  No message is sent; Send stays the only way to send.
- Error: listening stops and a short note appears under the form (`role="status"`), for
  example "Microphone blocked: allow it in the browser, or type instead."

## Language switch (beside the mic)
- Shown only when `canListen`. A `select` named "Voice language" with options "English (India)"
  (`en-IN`, default) and "Hindi (India)" (`hi-IN`).

## Speaker toggle (in the header)
- Shown only when `canSpeak`. A `button` named "Read replies aloud", `aria-pressed` false by
  default.
- On: after each turn ends, the final reply (or error text) is read once, in Hindi (India)
  when the reply is mostly Devanagari, otherwise English (India).
- Off, or a new message, mic tap or new chat: reading stops at once.

## Unchanged
- The chat box, Send, New chat, the preview card and Confirm behave exactly as before, with or
  without these controls. No new request is made to the server.
