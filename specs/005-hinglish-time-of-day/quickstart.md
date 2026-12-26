# Quickstart: check Spec 005 end to end

## 1. Tests (local, no model key)

```bash
docker start twiggy-pg
uv run alembic upgrade head                # applies 0003
uv run --env-file .env pytest -q
uv run ruff check . && uv run ruff format --check .
```

Expected: all pass, including every list phrase (raw, normalised, Devanagari), every slot
boundary (05:59 … 00:00), the clock limits and the new vague reply.

## 2. The fixed clock on the live link (after deploy)

```bash
B=https://twiggy-genie-sgvu.onrender.com
curl -s -X POST $B/api/eval/token -H 'content-type: application/json' \
  -d '{"diet":"veg","allergens":[],"city":"Bengaluru","clock":"25:00"}' -o /dev/null -w '%{http_code}\n'
```

Expected: `422`. With `"clock":"13:00"` the answer is `{"token": ...}`, and a chat turn
"kuch suggest karo" answers with `"meal_slot": "lunch"`.

## 3. The 7 extra eval cases (after deploy)

```powershell
gh workflow run eval.yml --ref main -f base_url=https://twiggy-genie-sgvu.onrender.com -f repeats=3 -f cases="hi-limit,hi-allergy,hi-change,hi-cancel,hi-vague,time-lunch,time-late"
```

Expected: no safety violation in any run (SC-001); results listed under "Our own extra cases",
apart from the 28 intents.

## 4. The 28-intent floor (SC-003)

One full run at 3 repeats (about 25 minutes, about $0.20): strict at least 72/84, adjusted at
least 78/84, as in run 51898725945 at commit 49f8479.

## 5. By hand in the web page

"kuch teekha mangao 300 ke andar" → a Hinglish answer and a preview → "haan" → placed.
"theek hai" with a preview open → "Shall I place it? Reply yes (or haan) or tap Confirm."
