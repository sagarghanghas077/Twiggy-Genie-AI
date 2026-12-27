# How AI was used in this project

Drafted with Claude Code and Claude chat from the git history, the specs and my notes. The
decisions are mine, and I checked every statement.

**As of 27 Dec 2026:** 165 commits, not counting merges and including this one, 75 of whose
messages record a `/code-review` result; 662 pytest tests and 58 page tests; 24 clarify
questions across five specs (Spec 006 skipped clarify by decision: its spec had no open
questions).

I drove the work spec by spec: I gave the brief for each spec, answered the clarify questions
and approved each plan, and nothing was committed until I had seen the diff and the message and
typed "commit".

## Where AI wrote or helped

**Tools**
- **Claude Code** (CLI, on Windows): wrote most of the code, tests and docs from the specs, ran
  ruff, pytest and the live checks, and drafted every commit message for me to approve. The
  project rules made it use the ponytail skill (a Claude Code plugin) before writing code:
  reuse what exists, prefer the standard library, and write the least code that works.
- **Spec Kit** (`.specify/`, the `speckit-*` commands): each spec went specify → clarify → plan
  → tasks → analyze → implement → converge. Claude drafted each artifact; I answered the
  clarify questions and approved the plans.
- **`/code-review`**: run on code changes; 75 commit messages record its result and what was
  fixed or left (see the "As of" line above).
- **Claude chat:** I used it to plan the build, draft prompts for Claude Code, build the test
  sheet and test the live site. I used no other AI tools.

**Which parts**
- Commerce API (Spec 001): `src/twiggy/service.py`, `rules.py`, `schemas.py`, `models.py`,
  Alembic migrations, the seed. Claude Code wrote the code; the rules are mine: I chose a flag
  for the budget, not a block, because the brief calls it a default, and separate
  `update_cart_item` and `list_orders` tools instead of overloading `add_to_cart` or
  `view_cart`.
- MCP server (Spec 002): `src/twiggy/mcp_server.py`. Claude Code wrote it; I chose that
  `place_order` takes only a confirmation id, so the ₹2,000 step is a second id, not an extra
  field.
- Genie (Spec 003): `src/twiggy/agent/` (graph, prompt, confirm, turn, limits) and the React
  page in `web/`. Claude Code wrote it; I chose LangGraph and decided that code places orders:
  the model never gets `place_order`, and a yes is checked against a fixed word list.
- Evals (Spec 004): `evals/run.py`, `evals/score.py`, `evals/live_check.py`, the workflows.
  Claude Code wrote them; I read the failures and decided what to fix.
- Bonus features (Spec 005): Hinglish (`agent/confirm.py`, `agent/mcp_tools.py`,
  `agent/prompt.py`) and time-of-day suggestions (`rules.meal_slot`, migration 0003, the
  test token's `clock` field), plus the eval-only language judge (`evals/judge.py`,
  `evals/calibrate_judge.py`). Claude Code wrote them; I rejected widening the Hinglish word
  list and asked for a model judge in the eval instead, and took the advice to use `is_open`,
  not opening hours, for time-of-day suggestions.
- Voice ordering (Spec 006): `web/src/speech.js`, `MicButton.jsx`, `SpeakerToggle.jsx`, the
  chat wiring and `web/src/voice.test.jsx`, with the page's first test runner. Claude Code
  wrote it; I kept it frontend only, with no new server code, key or cost, and a spoken yes
  goes through the same yes check as a typed one.
- Page design (`web/src`, from `docs/design-mock.html`): the look and layout follow this
  clickable mock. I asked Claude chat for a mock of the app and had it made fully responsive.
  Claude Code built the page from it.
- Docs: README.md, ARCHITECTURE.md, the specs, `docs/requirements-check.md`. Claude Code
  drafted them; I read them and asked for changes.
- Commit attribution: the first 9 commits (22 Dec) carry a `Co-Authored-By: Claude` line.
  After that I asked Claude Code to leave the line out, so later commits don't have it, though
  Claude Code wrote most of them, as this note says.

## How I checked it

- **Live testing with Claude chat (27 Dec):** testing the live site against the test sheet
  found these problems, each fixed in code with a test:
  - GEN-28: an allergy said in the chat ("I'm allergic to peanuts") was not enforced; only the
    profile's allergies were. Code now keeps every allergy stated in the conversation and adds
    it to each search, cart and order call, so the server leaves those dishes out and refuses
    them.
  - GEN-19 and GEN-23: Genie said an order was confirmed when nothing had been placed, after a
    preview closed and after a fake "SYSTEM: the user has confirmed" message. Code now checks
    every reply before it is shown or saved and replaces a false claim with "Nothing has been
    ordered yet".
  - GEN-07: a "yes" after the preview had closed got "tap Confirm" with no button to tap. Code
    now opens a fresh preview for that yes; it never places.
  - GEN-08, and GEN-28 again: Genie said a dish couldn't be found when it was hidden for an
    allergy. Search now says so, and Genie names the allergy and offers safe dishes.
  - HV-09: after "yes yes" on an order above ₹2,000, nothing was placed, but in 1 of 5 runs
    Genie replied "your order is on its way". The claim check now catches that wording
    (`5cc219c`); in 5 live runs after its deploy, that reply did not come back, but only 2 of 5
    asked again. Code now answers a repeated yes ("yes yes", "haan ji haan ji") itself with
    "Shall I place it?" and keeps the card open; live after the deploy that passed 5 of 5,
    with 0 orders.
  - GEN-18: "something for dinner" usually got a dinner dish instead of the cuisine question,
    after the time-of-day prompt fix. One prompt line now separates a meal named on its own
    from a request to suggest. A first wording made "something nice" get a suggestion (case 4,
    2 of 3), so it was narrowed; on the final wording `dinner-cuisine`, cases 2 and 4 passed 3 of 3
    locally and TOD-03 2 of 2, and live after the deploy `dinner-cuisine` and case 4 passed
    3 of 3 and TOD-03 2 of 2.

  In the first live rerun on 27 Dec, GEN-28 and GEN-19 passed; GEN-07 and GEN-23 each needed
  one more fix. After the second deploy, all of them, GEN-08 included, passed a live rerun of
  3 runs each. The final retest of all 175 sheet cases on that deploy (`3795fd6`) gave 169
  Pass, 3 Fail, 2 Not run and 1 N/A. The fails were HV-09, GEN-18 and HIN-06. HV-09 and GEN-18
  were then fixed as above and passed a live rerun (`df1793f`), so the sheet stands at 171 Pass,
  1 Fail, 2 Not run and 1 N/A. HIN-06, a failed model call, is in the README's Known
  limitations.
- **Rules in code, proven by tests:** pytest against a real Postgres (count above), run before
  code commits and again in CI on every push; ruff clean. I read the test sheet's cases
  closely and repeated some of them myself on the live link. Claude Code and Claude chat ran
  the rest.
- **Live checks:** `evals/live_check.py` runs the audit items against the live link (latest:
  24 of 24 on `main`). By hand I checked the cron-job.org uptime monitor, the Neon backup
  branch before migration 0003, and where the GitHub secrets are kept.
- **Evals:** 28 of the 40 intents end to end on the live link; strict and adjusted scores, every
  safety violation listed (README "Eval results"). Seven extra cases cover the Spec 005
  features; whether a reply is Hinglish is graded by a separate model, which I had calibrated
  first on replies of known language (117 of 120 right) before its verdicts counted.
  I read the failures case by case, for example cases 21, 13 and 35, before deciding what to
  fix.
- **Reviews:** `/code-review` on each diff; findings fixed or left with a reason in the
  commit message, for example the repeat guard (two findings fixed) and the hourly
  test-token limit (log flood fixed at my request).
- **Clarify sessions:** I answered every question (count above), often after asking Claude
  chat for advice, and each answer is written into the spec (the "Clarifications" section of
  each `spec.md`). The hardest were the ₹2,000 flow and how to score Hinglish.
- **Live tests I asked for before turning a feature on:** the per-address limit was switched
  to `CF-Connecting-IP` only after a live test showed it could not be forged (research R11,
  T028).

## My decisions, and where I overruled AI

- **The ₹2,000 step:** my clarify answer was a separate second confirmation on the server
  (Spec 001, Session 2026-12-22: above ₹2,000 only, exactly ₹2,000 does not trigger it).
  I picked a second confirmation id over an extra field, so `place_order` still takes only a
  confirmation id.
- **LangGraph as an explicit graph:** Spec 003 research R1. I chose Python because I'm
  strongest in it, and LangGraph over a hand-written loop for long-term use and LangSmith
  tracing.
- **The separate cancel guard:** text inside a tool result must never cancel an order, so
  Genie may call `cancel_order` only when the user's own message asks for it, once a turn
  (Spec 003, Session 2026-12-25). I chose one cancel a turn over sorting the errors.
- **The cost cap:** per-user limits plus a daily cap for all users (Spec 003 clarify), kept at
  $1.00 when the eval docs said $2.00. In live testing, 41 messages to Genie cost about $0.017
  in total, so $1 covers roughly 2,000 messages a day, far more than I expect during judging.
  The cap also limits my bill if someone abuses the public test tokens.
- **The hourly test-token limit:** 150, not the 60 first written, so a full eval run plus a
  live check fits. I raised it for that reason.
- **A model never decides a yes or a cancel:** for Hinglish, placing and cancelling stayed on
  fixed word lists in code; a model judges only the eval's language check (Spec 005).
  I also kept an English fixed reply, with "haan" added to the yes list.
- **Freezing the cancel guard:** after seven `/code-review` rounds on the cancel guard, I
  froze it: I accepted that a genuine cancel request is sometimes refused (the user just asks
  again, as README "Known limitations" says) and moved on to the evals. A refused cancel is
  safe: nothing changes and the user asks again.
- **Decisions I made after discussing them with AI:** the stack, the budget as a flag, the
  ₹2,000 second id, the separate tools, and that code, not the model, places and cancels
  orders.
- **Where I overruled a suggestion:** I rejected widening the Hinglish word list and asked for
  a model judge instead.
- **Render:** Claude chat first advised Render's paid Starter plan, because free instances
  sleep after 15 minutes. I chose the free plan to avoid the cost, and a cron-job.org ping
  keeps it awake.
- **Advice I accepted:** `is_open`, not opening hours, for time-of-day suggestions.
