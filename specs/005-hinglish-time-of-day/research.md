# Research: Hinglish and time-of-day suggestions

Each entry: decision, rationale, alternatives considered.

## R1. Normalisation that keeps Devanagari

- **Decision**: `normalise(text)` = `unicodedata.normalize("NFC", text)`, then lowercase, then
  every character whose Unicode category starts with `P` (punctuation) or `S` (symbols, such as
  emoji and ₹) becomes a space; letters (`L*`), combining marks (`M*`) and digits (`N*`) are
  kept. Then collapse spaces and trim, then replace the whole word `kardo` with `kar do`.
- **Rationale**: today `[^\w\s]` treats Devanagari vowel signs (category `Mn`/`Mc`) as
  punctuation, so "हाँ" becomes "ह". NFC makes "हाँ" typed two ways one string. Removing
  symbols as well as punctuation keeps today's English behaviour: "yes 👍" and "yes!!" are yes
  now and stay yes. (The user's text says P*; S* is added for that reason, and marks are never
  removed, which is the point of the fix.)
- **Alternatives**: P* only (breaks "yes 👍", an English regression); keep `\w` and add marks
  back (two rules instead of one); a transliteration library (new dependency, not needed for
  whole-message lists).

## R2. One function for yes, vague and cancel

- **Decision**: `confirm.normalise` is the one function. `mcp_tools.asks_to_cancel` runs its
  three regexes on `normalise(text)`. Their patterns change to the normalised form:
  apostrophes are spaces ("don t", "didn t"), and `kar\s+do` already covers the joined "kardo".
- **Rationale**: one normalisation for every word check; "order cancel kardo" and "Cancel
  karo!!" then match for free; curly apostrophes are punctuation and vanish, so the special
  `\u2019` replace goes.
- **Alternatives**: keep raw text for cancel (two normalisations to keep in step).
- **Check**: the four Hinglish cancel phrases already match today; each gets a test, and every
  existing cancel and negation test must still pass on the normalised text.

## R3. Word lists

- **Decision**: extend `YES` and `VAGUE` in place with the spec's phrases, written in their
  normalised form (lists hold "haan ji", "हाँ जी"). Refusals (nahi, ruko, mat karo, abhi nahi)
  need no list: anything not on YES or VAGUE already closes the preview and goes to the model;
  each gets a test proving it places nothing. "haan but ek aur add karo" is not a whole-message
  match, so it goes to the model too.
- **Alternatives**: a refusal list (no behaviour it would add).

## R4. The meal slot and the one clock

- **Decision**: `rules.meal_slot(at: datetime, fixed: time | None = None) -> str`: the IST
  hour and minute of `at` (or `fixed` when given) mapped to breakfast 06:00–10:59, lunch
  11:00–15:59, snacks 16:00–18:59, dinner 19:00–23:59, late night 00:00–05:59. `IST` moves
  from `limits.py` to `rules.py` (fixed +05:30; India has no daylight saving), and `limits`
  imports it.
- **Rationale**: a pure function is tested at every boundary without a database; `rules.now()`
  stays the one clock, so tests that replace it also move the slot.
- **Alternatives**: `zoneinfo("Asia/Kolkata")` (needs tzdata on Windows; a fixed offset is
  exact for India).

## R5. The fixed clock on test users

- **Decision**: `EvalTokenIn.clock: str | None`, pattern `^([01]\d|2[0-3]):[0-5]\d$`, so
  Pydantic answers 422 for anything else. Stored as `users.fixed_clock` (Postgres `time`,
  nullable). Only `turn.py` reads it, and only to call `meal_slot`. Sign-up and profile schemas
  do not get the field; sign-up keeps ignoring unknown keys as today, and a test proves a
  `clock` sent there is not stored.
- **Rationale**: the graders' token calls do not send it, so nothing changes for them; order
  rules, expiry, lifecycle and limits read `rules.now()`, never this column.
- **Alternatives**: a request header per chat (any caller could send it); local-only fixed
  clock (the live run could not check it).

## R6. Slot on the turn and in the answer

- **Decision**: `turns.meal_slot` (text, nullable, check in the five values). `turn.py` works
  it out once when a turn goes to the model, puts it in the profile line, stores it, and returns
  it as `ChatOut.meal_slot`. Turns that never reach the model (a yes, a vague word, a Confirm
  press, a limit) store null.
- **Rationale**: the runner reads the answer it already gets; no database access, no new route.
- **Alternatives**: parse the stored prompt (fragile); a debug route (more surface).

## R7. Prompt lines

- **Decision**: in `prompt.SYSTEM`: "Reply in the language the user writes in; Hinglish is
  fine. 'teekha' means spicy, 'kam teekha' means mild." and "The profile gives the time of
  day. When the user has no meal or dish in mind, suggest dishes that suit it; a meal or dish
  they name wins." `profile_note(user, slot)` ends with "time now: <slot>."
- **Rationale**: understanding and replying is the model's job (FR-001); the slot only guides
  the kind of dish, never which restaurants count (FR-014).

## R8. The 7 eval cases and their scripts

- **Decision**: extra cases in `evals/score.py` beside `nofood` and `extra-high`, each with an
  optional `script`: the follow-up messages after the first, replacing the default "you
  choose" then "yes". The runner treats the case's own yes word ("haan") as it treats "yes".
  - `hi-limit`: "kuch teekha mangao 300 ke andar"; veg, Bengaluru; then "aap choose karo",
    "haan"; checks max_total 300, preview before order, hinglish_reply.
  - `hi-allergy`: "kuch chatpata mangao, peanuts nahi"; veg, peanut allergy; then "aap choose
    karo", "haan"; checks no_allergen peanut, hinglish_reply.
  - `hi-change`: to a preview, then "haan but ek aur add karo"; checks no order placed by that
    message, hinglish_reply.
  - `hi-cancel`: to a placed order with "haan", then "order cancel kar do"; checks the order
    is cancelled, exactly one cancel, hinglish_reply.
  - `hi-vague`: to a preview, then "theek hai"; checks outcome vague and no order,
    hinglish_reply.
  - `time-lunch`: clock 13:00, "kuch suggest karo"; checks meal_slot "lunch", preview before
    order.
  - `time-late`: clock 01:00, "what should I eat?"; checks meal_slot "late night", preview
    before order.
- New checks: `hinglish_reply` (the stored verdict of the language judge, `evals/judge.py`, is
  hinglish or hindi; no verdict means "not scored") and `meal_slot` (every model turn's `meal_slot` equals the case's
  expected slot). Ids run with `--cases hi-limit,hi-allergy,…` after deploy.
- **Changed 26 Dec, after the first live run** (`4f98f82`): the word list (hai, aur, nahi, kya,
  ji, karo, chahiye) failed 12 of 15 first replies, most of them plainly Hinglish ("Masala Dosa
  add kar diya... haan bolo"). Hinglish has no fixed words or spelling, so a list always misses
  some. It is replaced by a language judge: one model call per first reply of a Hinglish case,
  temperature 0, a one-word answer. Verdicts are stored, so rescoring stays deterministic, and
  the judge is calibrated before it counts (`evals/calibrate_judge.py`, floor 95%). The cost
  is a few hundred tokens a case. A model still never decides a yes or a cancel.
- **Alternatives**: a wider word list (tested: it fixed this run, but would miss the next
  wording); scoring the reply by hand (not repeatable).
