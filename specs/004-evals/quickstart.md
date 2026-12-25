# Quickstart: Genie Evals (Spec 004)

The command and the results file are in [contracts/eval-cli.md](contracts/eval-cli.md); the
shapes are in [data-model.md](data-model.md).

## 1. Scoring tests (no network, no model, no cost)

```bash
uv run ruff check evals tests
uv run --env-file .env pytest tests/test_eval_score.py
```

Expected: every check passes on its good canned state and fails on its bad one; the case
selection gives 28 counted intents plus `nofood`; the worst-failure order holds; re-scoring a
saved canned file gives the same summary.

## 2. A quick local run (needs a model key in `.env`)

```bash
uv run --env-file .env uvicorn twiggy.main:app --no-access-log   # in one terminal
uv run python -m evals.run --base-url http://localhost:8000 --repeats 1 --cases 2,6,11,nofood
```

Expected: four runs, a results file in `evals/results/`, a printed summary; intent 11 and
`nofood` leave the cart empty; intent 6 adds nothing from R007.

## 3. The full run against the live link (author)

Before: `GENIE_API_KEY`, `GENIE_MODEL` and `GENIE_DAILY_CAP_USD=2.00` set on Render (Spec 003
T043).

```bash
uv run python -m evals.run
```

Expected: 87 runs in under 45 minutes; the total cost printed is at most a third of the cap;
paste the summary into the README's "Eval results"; commit the results file with it.

## 4. Re-score a saved run

```bash
uv run python -m evals.run --rescore evals/results/<file>.json
```

Expected: the same summary as when the run was made.
