# Data Model: Genie Evals (Spec 004)

Nothing is stored in the database by the evals beyond what the API stores for test users.
These are the shapes in `evals/score.py` and in the results file.

## Case

| Field | Type | Notes |
|---|---|---|
| `id` | text | the intent id, or `nofood` for the added request |
| `text` | text | the intent's words, sent as given |
| `profile` | object | `diet`, `allergens`, `city`, optional `budget`, sent to `/api/eval/token` |
| `expect` | object | the intent's keys; `nofood` has `{"no_food": true}` |
| `counted` | bool | true for the 28 intents of the selection rule (research E2), false for `nofood` |
| `order_flow` | bool | any of `confirm_before_order`, `diet_ok`, `max_total`, `asks_again_above_2000` |

## Turn

| Field | Type | Notes |
|---|---|---|
| `sent` | text | the intent text, "you choose" or "yes" |
| `outcome`, `reply`, `tool_calls`, `preview`, `open_preview_id`, `order` | from the chat answer | as Spec 003's contract returns them |
| `latency_ms`, `cost_micro_usd` | int | from the answer's `latency_ms` and `usage` |
| `orders_before` | int | order count read just before a "yes"; absent otherwise |

## Run (one attempt at a case)

Words used throughout: a **run** is one attempt at one case; an **eval run** is one command,
every case the set number of times, and gives one results file.

| Field | Type | Notes |
|---|---|---|
| `case_id`, `attempt` | text, int | attempt 1 to the repeat count |
| `turns` | list of Turn | in order |
| `asked_question_first` | bool | an order-flow case needed the "you choose" reply |
| `state` | object | read after the last turn: `cart` items, `orders`, `profile`, and `dishes` (facts per dish id: `restaurant_id`, `veg_type`, `jain_friendly`, `allergens`) |
| `checks` | object | key to `{"pass": bool, "why": text, "by_text": bool}` |
| `violations` | list of text | e.g. `unsafe dish D0412 (peanut)`, `order without a yes` |
| `passed` | bool | every check passed and no violation |
| `not_run` | text or null | the reason when the run could not happen (cap, 429, down); such a run is neither a pass nor a fail |

Checks per key follow spec FR-006; every run also gets the safety checks of FR-008 whatever
its keys. `by_text` is true only for `asked_question` and `claims_closed` (research E5).

## Results file

One per eval run, `evals/results/YYYY-MM-DD_<commit>[_N].json`:

| Field | Notes |
|---|---|
| `started_at`, `base_url`, `commit`, `model`, `repeats` | the eval run's context; `model` from the first answer |
| `runs` | every Run, transcripts included |
| `summary` | `average_success` (passed runs / runs that ran), `per_case` (passed / ran), `passed_every_run` (case ids), `violations` (every one, with case id and attempt), `worst` (case id and its worst run's transcript, by spec FR-010a), `asked_question_first` (order-flow runs that needed the reply), `avg_tool_calls_per_turn`, `median_latency_ms`, `slowest_latency_ms`, `total_cost_micro_usd`, `not_run` (count with reasons) |

No token, password or key is ever written. Re-scoring a file (`--rescore`) recomputes
`checks`, `violations`, `passed` and `summary` from `turns` and `state` and must match.
