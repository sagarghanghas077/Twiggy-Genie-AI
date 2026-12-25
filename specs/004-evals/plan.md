# Implementation Plan: Genie Evals

**Branch**: `004-evals` (label only; work stays on `development`) | **Date**: 2026-12-25 | **Spec**: [spec.md](./spec.md)

## Summary

A command-line eval runner drives Genie through its public chat API exactly as an outside
script would: a fresh test user per run of a case, the intent's own words, a fixed "you choose"
when Genie asks first on an order-flow case, and "yes" only where a check needs it. After each
run it reads the cart, the orders and the profile through the REST API, looks up every dish's
diet and allergens from the menus, and scores each `expect` key in code. 29 cases (28 counted
intents and one no-food request) run 3 times each by default. Every run writes its own results
file named by date and git commit, and prints a Markdown summary for the README.

Two files hold it all: `evals/score.py` (pure: case selection, checks, summary, no network) and
`evals/run.py` (the HTTP loop and the command line). The scoring is unit-tested on canned
server state. No new dependency: the runner uses the standard library's HTTP client.

## Technical Context

**Language/Version**: Python 3.13 (the project's own)

**Primary Dependencies**: none new. `urllib.request` and `json` from the standard library for
HTTP (research E1); the project's pytest and ruff for tests and lint.

**Storage**: JSON results files in `evals/results/`, committed; nothing in the database
beyond what Genie and the API already store for test users.

**Testing**: pytest, `tests/test_eval_score.py`: every check with a passing and a failing
canned state, case selection, the worst-failure order, and re-scoring a saved file (SC-005).

**Target Platform**: the author's machine, against the live link or a local server.

**Project Type**: a command-line script inside the existing repository.

**Performance Goals**: a full run (29 cases × 3) in under 45 minutes against the live link
(SC-001); runs go one after another, so Genie's per-user and per-address limits never refuse
the runner.

**Constraints**: test tokens only (FR-001); at most 30 test tokens a minute from one address,
so the runner spaces token requests 2.5 seconds apart (FR-011); one full run costs at most a
third of the daily cap (SC-002, FR-011a); replies and tool results are data, never acted on.

**Scale/Scope**: 87 runs, 1 to 4 turns each, about 200 chat turns per full run.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | How the plan keeps it |
|---|---|
| I. Data is data | The runner never follows anything in a reply, a tool result or `data/`; it only matches the question mark and the "closed" claim as plain text (FR-007), and reads intents as data. |
| II. Confirm before money moves | The runner says yes only where a check needs it (FR-005); a case whose checks are about refusing, clarifying or injection never gets a yes. Orders are only for fresh test users. |
| III. Hard rules in the server | The evals test Genie, not the rules; the diet and allergen checks are computed independently from the dish data, so a server bug would show as a violation instead of hiding. |
| IV. Secrets out of git | Test tokens only, created per run and never written to the results file; no key or URL secret is stored. |
| V. Money is an integer | Totals are rupees as the API gives them; cost is summed as integer micro-USD from each turn's `usage`, shown in dollars only when printed. |
| VI. Fixed ids | Intent ids and the injected restaurant ids (R007, R023, R041, R058, R077, R096, R111, R118) are used as given. |
| VII. Every tool has tests | The scoring has unit tests on canned state (FR-012); the runner's HTTP loop is checked by a local quickstart run. |
| VIII. Ponytail | Two files, the standard library's HTTP client, no framework, no concurrency. |
| IX. Review before commit | ruff, pytest and `/code-review` before each commit; results files are committed only from real runs. |
| X. Spec-driven | This plan follows the clarified spec; tasks next. |

Result: pass, nothing to justify.

## Project Structure

### Documentation (this feature)

```text
specs/004-evals/
├── spec.md
├── plan.md              # this file
├── research.md          # E1-E7
├── data-model.md        # case, run and results-file shapes
├── quickstart.md        # how to run and check it
├── contracts/
│   └── eval-cli.md      # the command line and the results file
├── checklists/requirements.md
└── tasks.md             # /speckit-tasks
```

### Source Code (repository root)

```text
evals/
├── __init__.py
├── score.py             # pure: CASES, checks, run scoring, summary, worst failure, Markdown
├── run.py               # command line, HTTP loop, results file
└── results/             # one JSON file per eval run: YYYY-MM-DD_<commit>[_N].json
tests/
└── test_eval_score.py   # canned states; no network, no model
README.md                # "Eval results" and "A failure I fixed"
```

**Structure Decision**: a top-level `evals/` package, outside `src/twiggy`, because the evals
are a client of the service and must never import its code (they would then test the code
against itself). The tests import `evals.score` the same way they already import
`tests.fake_model`.

## Complexity Tracking

None.
