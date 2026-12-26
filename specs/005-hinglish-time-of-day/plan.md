# Implementation Plan: Hinglish and time-of-day suggestions

**Branch**: `feat/hinglish-time-of-day` | **Date**: 2026-12-26 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/005-hinglish-time-of-day/spec.md`

## Summary

Two bonus features, each shippable alone, both in existing modules with no new dependency:

- **Hinglish**: one normalisation function (NFC, punctuation and symbols removed, combining
  marks kept, "kardo" joined to "kar do") used by the yes, vague and cancel checks; the word
  lists extended in place; one prompt line on replying in the user's language. The fixed vague
  reply becomes "Shall I place it? Reply yes (or haan) or tap Confirm.".
- **Time of day**: a pure `meal_slot()` beside the one clock in `rules.py`; an optional fixed
  `clock` only on `/api/eval/token`; "time now: <slot>" in the profile line; the slot stored on
  each turn and returned in the chat answer, so the eval runner checks it without the database.
- **Evals**: 7 extra cases with their own short turn scripts, scored by the existing checks plus
  one new check each, reported apart from the 28 intents.

## Technical Context

**Language/Version**: Python 3.13 (uv)

**Primary Dependencies**: existing only: FastAPI, Pydantic v2, SQLAlchemy 2 async, Alembic,
LangGraph/LangChain (untouched). From the stdlib: `unicodedata`, and a fixed +05:30 offset
for IST.

**Storage**: Postgres; one migration `0003` adds `users.fixed_clock` and `turns.meal_slot`.

**Testing**: pytest against the local Postgres (`twiggy-pg`, port 5434); the fake model for
Genie turns; the eval scorer's own tests for the new checks.

**Target Platform**: Render (Docker), same as today.

**Project Type**: web service (FastAPI + MCP server) with a React page; no page change needed.

**Performance Goals**: no measurable change; normalisation and `meal_slot` are microseconds.

**Constraints**: every safety rule unchanged; no new dependency; no agent framework change;
eval cost within the $1.00 daily cap (7 extra cases × 3 repeats ≈ $0.05).

**Scale/Scope**: about 8 source files touched, 1 migration, 1 prompt, 7 eval cases.

## Constitution Check

*GATE: checked before Phase 0 and again after Phase 1.*

| Principle | How this plan meets it |
|---|---|
| I. Data is data | No dataset text enters a fixed reply; the slot is code-made, never from the model or data. |
| II. Confirm before money moves | Only exact whole-message matches place an order; lists grow, the rule does not change; ₹2,000 still needs two yes messages. |
| III. Hard rules live in the server | The slot comes from the server clock; placing and cancelling stay in code; suggestions go through the same safe search. |
| IV. Secrets stay out of git | Nothing new to store. |
| V. Money is an integer | Untouched. |
| VI. Dataset ids are fixed | Untouched; the 7 cases are ours, the dataset is unchanged. |
| VII. Every tool has tests | No new MCP tool; every list phrase, slot boundary and clock rule gets a test. |
| VIII. Ponytail first | Stdlib only; lists extended in place; one function; one column each. |
| IX. Review before commit and push | `/code-review`, ruff and pytest before each commit. |
| X. Spec-driven, one change at a time | Story 1 and story 2 are separate commits; each carries its own eval cases. |

Result: **pass**, no violation to justify. Re-checked after Phase 1: still pass.

## Project Structure

### Documentation (this feature)

```text
specs/005-hinglish-time-of-day/
├── plan.md              # this file
├── research.md          # R1–R8 decisions
├── data-model.md        # the columns, lists and slot
├── quickstart.md        # how to check it end to end
├── contracts/
│   ├── eval-token.md    # the optional clock field
│   └── genie-api.md     # meal_slot in the chat answer; the new vague reply
└── checklists/requirements.md
```

### Source Code (repository root)

```text
src/twiggy/
├── rules.py             # IST, meal_slot(at, fixed)
├── limits.py            # imports IST from rules (no second copy)
├── schemas.py           # EvalTokenIn.clock; ChatOut.meal_slot
├── models.py            # User.fixed_clock; Turn.meal_slot
├── service.py           # create_eval_user takes clock
├── agent/confirm.py     # normalise(); YES/VAGUE extended; VAGUE_REPLY
├── agent/mcp_tools.py   # asks_to_cancel reads normalise(); regexes in normalised form
├── agent/prompt.py      # language line, slot line, profile_note(user, slot)
└── agent/turn.py        # works out the slot once a turn; stores and returns it
alembic/versions/0003_meal_slot.py
evals/score.py           # 7 extra cases; hinglish_reply (stored verdict) and meal_slot checks
evals/judge.py           # eval-only language judge; calibrate_judge.py checks it
evals/run.py             # per-case turn script; meal_slot in TURN_KEYS
tests/                   # extend existing files: test_genie_confirm (lists, vague reply),
                         # test_genie_turns (cancel phrases, slot on turns), test_rules
                         # (meal_slot), test_eval_token (clock), test_account (no clock on
                         # sign-up), test_genie_api (meal_slot in the answer), test_eval_score
specs/003-genie-agent/   # spec.md, quickstart.md, contracts/genie-api.md: new vague reply
README.md                # "Bonus features"
```

**Structure Decision**: the existing single backend package plus `evals/`; no new module.

## Complexity Tracking

None: no constitution violation, no new dependency, no new module.
