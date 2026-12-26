# How AI was used in this project

A skeleton drafted by Claude Code from the git history, the specs and the project rules. Every
[YOUR WORDS] is mine to write; nothing here is final until I have.

[YOUR WORDS: one or two sentences on your overall approach, for example that you drove the work
spec by spec and read every diff before it was committed.]

## Where AI wrote or helped

**Tools**
- **Claude Code** (CLI, on Windows): wrote most of the code, tests and docs from the specs, ran
  ruff, pytest and the live checks, and drafted every commit message for me to approve.
- **Spec Kit** (`.specify/`, the `speckit-*` commands): each spec went specify → clarify → plan
  → tasks → analyze → implement → converge. Claude drafted each artifact; I answered the
  clarify questions and approved the plans.
- **`/code-review`**: run on the diff before each commit; 38 of the 89 commit messages record
  its result and what was fixed or left.
- [YOUR WORDS: any other tool you used, such as ChatGPT or Copilot, or "none".]

**Which parts**
- Commerce API (Spec 001): `src/twiggy/service.py`, `rules.py`, `schemas.py`, `models.py`,
  Alembic migrations, the seed. [YOUR WORDS: how much was AI-written, and what you wrote or
  rewrote yourself.]
- MCP server (Spec 002): `src/twiggy/mcp_server.py`. [YOUR WORDS]
- Genie (Spec 003): `src/twiggy/agent/` (graph, prompt, confirm, turn, limits) and the React
  page in `web/`. [YOUR WORDS]
- Evals (Spec 004): `evals/run.py`, `evals/score.py`, `evals/live_check.py`, the workflows.
  [YOUR WORDS]
- Docs: README.md, ARCHITECTURE.md, the specs, `docs/requirements-check.md`. [YOUR WORDS]
- Commit attribution: [YOUR WORDS: check the `Co-Authored-By` lines in the history and say
  what they mean.]

## How I checked it

- **Rules in code, proven by tests:** 437 pytest tests against a real Postgres, run before
  every commit; ruff clean. [YOUR WORDS: which tests you read closely, for example the
  allergen, ₹2,000 and confirmation-id ones.]
- **Live checks:** `evals/live_check.py` runs the audit items against the live link (latest:
  24 of 24 on `main`). [YOUR WORDS: what you checked by hand, such as MCP Inspector on
  23 Dec and the web page.]
- **Evals:** 28 of the 40 intents end to end on the live link; strict and adjusted scores, every
  safety violation listed (README "Eval results"). [YOUR WORDS: how you read the failures.]
- **Reviews:** `/code-review` on each diff; findings fixed or left with a reason in the
  commit message, for example the repeat guard (two findings fixed) and the hourly
  test-token limit (log flood fixed at my request).
- **Clarify sessions:** 20 questions across the four specs, each answered by me and written
  into the spec (the "Clarifications" section of each `spec.md`). [YOUR WORDS: one or two you
  thought hardest about.]
- **Live tests I asked for before turning a feature on:** the per-address limit was switched
  to `CF-Connecting-IP` only after a live test showed it could not be forged (research R11,
  T028).
- [YOUR WORDS: anything you verified yourself line by line.]

## Where AI wasn't used, or was overruled

- **The ₹2,000 step:** my clarify answer was a separate second confirmation on the server
  (Spec 001, Session 2026-12-22: above ₹2,000 only, exactly ₹2,000 does not trigger it).
  [YOUR WORDS: what was offered and why you chose this.]
- **LangGraph as an explicit graph:** Spec 003 research R1. [YOUR WORDS: why, and what else you
  considered.]
- **The separate cancel guard:** text inside a tool result must never cancel an order, so
  Genie may call `cancel_order` only when the user's own message asks for it, once a turn
  (Spec 003, Session 2026-12-25). [YOUR WORDS]
- **The cost cap:** per-user limits plus a daily cap for all users (Spec 003 clarify), kept at
  $1.00 when the eval docs said $2.00. [YOUR WORDS]
- **The hourly test-token limit:** 150, not the 60 first written, so a full eval run plus a
  live check fits. [YOUR WORDS]
- **Freezing the cancel guard:** after seven `/code-review` rounds on the cancel guard, I
  froze it: I accepted that a genuine cancel request is sometimes refused (the user just asks
  again, as README "Known limitations" says) and moved on to the evals. [YOUR WORDS: your
  reason.]
- **What I wrote or decided without AI:** [YOUR WORDS]
- **Where I overruled a suggestion:** [YOUR WORDS: for example a review finding you chose to
  keep, such as separate CI queues for the eval and live-check workflows.]
