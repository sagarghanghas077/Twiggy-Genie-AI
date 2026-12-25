# Contract: the eval command

```bash
uv run python -m evals.run [--base-url URL] [--repeats N] [--cases IDS] [--rescore FILE]
```

| Option | Default | Meaning |
|---|---|---|
| `--base-url` | `https://twiggy-genie-sgvu.onrender.com` | the service to test; `http://localhost:8000` for a local run |
| `--repeats` | `3` | runs per case; `1` for a quick local check |
| `--cases` | all 29 | comma-separated case ids, e.g. `2,6,11,nofood`, for a partial run; a partial run's file says so and its summary is not used in the README |
| `--rescore` | | re-score a saved results file with no network and print its summary |

Behaviour:

1. Waits up to 2 minutes for `GET /health` (the free plan sleeps); gives up with exit code 2.
2. Runs every case the set number of times, one run after another, each with a fresh token
   from `POST /api/eval/token` (at most one every 2.5 seconds) and a fresh chat.
3. Talks only to the public API: `POST /api/eval/token`, `POST /api/genie/chat` (JSON),
   `GET /api/cart`, `GET /api/orders`, `GET /api/me`,
   `GET /api/restaurants/{id}/menu?include_blocked=true`.
4. Writes the results file (data-model.md) and prints the Markdown summary for the README.
5. Exit code 0 when every run ran (passes and fails alike), 1 when any run was "not run",
   2 when the service never became healthy.

Printed summary (pasted into the README's "Eval results"):

- run date, commit, base URL, model, repeat count, cases and the selection rule;
- one table: case id, text, checks, passed runs out of runs;
- average success overall, cases that passed every run, how many order-flow runs needed
  "you choose";
- every constraint violation with case id and attempt;
- the worst failure with its transcript;
- average tool calls per turn, median and slowest turn latency, total cost.
