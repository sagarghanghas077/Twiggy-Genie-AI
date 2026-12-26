# Quickstart: validating voice ordering

## Automated
```bash
cd web && npm ci && npm test          # component tests with fake speech APIs
cd web && npm run build               # the build still works
uv run --env-file .env pytest -q      # server tests unchanged
```
Expected: all pass; CI runs the frontend step on every push.

## By hand (Chrome or Edge, after deploy or with `npm run dev` and uvicorn)
1. Sign in with a test token. The header shows "Read replies aloud" (off); the chat form shows
   a mic and "English (India)".
2. Tap the mic, say "something spicy under 300". The words appear in the box; nothing is sent.
   Edit a word, press Send: the turn runs as for typed text.
3. Turn on "Read replies aloud". Send a request: the reply is read once, after it finishes,
   including the total and delivery-time line.
4. With a preview open, switch to "Hindi (India)", tap the mic and say "haan". The box shows
   what the browser heard (for example "हाँ"). Press Send: the order is placed, as for typed
   "haan". Confirm still works on another preview.
5. While a reply is being read, tap the mic or press New chat: reading stops.
6. Block the microphone in the site settings and tap the mic: a short note appears; typing
   works.
7. Open the page in Firefox: no mic or language switch; the speaker toggle is shown (output
   only); the chat works as before.
