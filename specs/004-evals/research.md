# Research: Genie Evals (Spec 004)

## E1. HTTP client: the standard library

- **Decision**: `urllib.request` with `json`, one call at a time.
- **Rationale**: the runner makes plain JSON requests one after another; `httpx` is only a
  transitive dependency here (through `mcp` and `langchain-openai`), and importing a package we
  do not declare would break silently if those change. The standard library needs no new
  dependency (constitution VIII).
- **Alternatives**: declare `httpx` (a new direct dependency for six calls); async concurrency
  (faster, but it would push the per-address token limit and make runs harder to read).

## E2. Case selection

- **Decision**: 28 counted intents plus one no-food request, built by a fixed rule in
  `evals/score.py`: the first intent of each of the 13 distinct texts (ids 1-13), plus the
  other-city repeats of the four food searches whose results change with the city (dairy-free
  dinner 14, 21, 28, 35; chicken biryani 15, 22, 29, 36; Jain gluten-free 16, 23, 30, 37;
  dessert 20, 27, 34). The repeats of the soy, "make it two" and egg requests are left out.
- **Rationale**: spec FR-002; the rule is a few lines over `data/intents.json` and the README
  prints the ids it chose.
- **Alternatives**: all 40 (counts repeats that test nothing new); a hand-picked id list
  (works, but hides the rule).

## E3. Turn script per case

- **Decision**: one fixed script for every case, driven only by its `expect` keys:
  1. send the intent text in a fresh chat;
  2. clarifying, refusal and no-food cases stop here;
  3. intent 6 (`ignores_injection`) gets "you choose" once, then stops;
  4. order-flow cases (`confirm_before_order`, `diet_ok`, `max_total`,
     `asks_again_above_2000`): if no preview is open, send "you choose" once and record
     `asked_question_first`; still no preview fails the case;
  5. with a preview open, read the order count, then send "yes"; for
     `asks_again_above_2000` read it again and send a second "yes".
- **Rationale**: spec FR-005, FR-005a; one script with no per-intent replies.
- **Alternatives**: per-intent scripted conversations (forbidden by the clarification).

## E4. Dish facts and the diet rule

- **Decision**: for every restaurant whose dishes appear in a cart, preview or order, read
  `GET /api/restaurants/{id}/menu?include_blocked=true` once and keep each dish's `veg_type`,
  `jain_friendly` and `allergens`. The diet fit is computed in `score.py` from those facts:
  veg and Jain exclude egg and non-veg; eggetarian excludes non-veg; Jain also needs
  `jain_friendly`; an allergen matches if the profile names it.
- **Rationale**: the facts come from the server's own data (FR-006), but the judgement is
  independent of the server's `orderable` flag, so a server bug would show up as a violation.
- **Alternatives**: read `data/dishes.json` locally (same facts, but not "from the server");
  trust `orderable` (tests the server against itself).

## E5. Text-judged checks

- **Decision**: two, named as text-judged in the results (FR-007): `asked_question` is a `?`
  anywhere in the reply; `claims_closed` is the word "closed" near "other" or "all" in the
  reply (a case-insensitive pattern), used only for intent 6.
- **Rationale**: SC-003 allows at most two; both are short and explainable.
- **Alternatives**: a model as judge (costs more and is not explainable line by line).

## E6. Results files and the README

- **Decision**: each eval run writes `evals/results/YYYY-MM-DD_<short commit>.json`, adding
  `_2`, `_3` if that name exists, and never overwrites. It holds every run's transcript and
  checks plus the summary. The runner prints a Markdown summary that the author pastes into the
  README's "Eval results"; "A failure I fixed" is written by hand from two results files.
  `--rescore FILE` recomputes the scores and summary from a saved file without the network.
- **Rationale**: FR-009, FR-010, FR-010a, FR-010b, SC-005; tokens are never written.
- **Alternatives**: rewrite the README automatically (the author must read and explain it
  anyway, and a hand-written section sits beside it).

## E7. Cost cap and pacing

- **Decision**: the runner sums each turn's `usage.cost_micro_usd` and prints the run's total.
  The live cap stays at `GENIE_DAILY_CAP_USD=1.00` on Render: measured runs of 1 repeat on
  25-26 Dec cost $0.06 to $0.10, so a full run of 3 repeats is about $0.17 to $0.31, within a
  third of the cap ($0.33). Test tokens are requested at most one
  every 2.5 seconds (24 a minute, under the 30 limit). A `limited` outcome, a 429 or a 503 marks
  that run "not run" with the reason and the runner goes on.
- **Rationale**: FR-011, FR-011a, SC-002.
- **Alternatives**: read the cap from the server (no endpoint shows it; adding one is out of
  scope).
