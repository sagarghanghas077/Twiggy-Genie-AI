# Requirements check before submission

Read-only audit made on 26 Dec 2026, against the Round 2 brief (AI Engineer, Twiggy Genie).
Nothing in the code was changed for it.

Live evidence comes from:
- **live check:** GitHub run 51857644371 on `main` at 49f8479 (26 Dec, 04:00 IST): 24 of 24
  passed (`evals/live_check.py`, workflow `live-check.yml`)
- **eval run:** `evals/results/2026-12-25_00e8cc6.json` (1 repeat, live link). The full
  3-repeat run (T024) is GitHub run 51898725945 and was still going when this was written.
  Updated 26 Dec, after Spec 005: the latest full run is `evals/results/2026-12-26_af4c92f.json`
  (GitHub run 51922772073): strict 77/84, adjusted 82/84, 0 violations, $0.20.

"Points at risk" uses the brief's own table: auth 10, commerce 15, MCP 20, agent 20,
guardrails 15, evals 10, engineering 10, bonus +30. It names the area and how much of it a gap
could cost, as a judgement, not a score.

## 1. Contract and repo

| Requirement | Status | Evidence | Gap | Points at risk |
|---|---|---|---|---|
| "POST /api/eval/token … must create a fresh user with that profile and return {"token"}, usable as the MCP bearer token" | Done | live check "contract: eval token per diet works on /mcp": veg, jain, eggetarian, nonveg each got a token, `/api/me` showed the diet, `/mcp` answered 200. Tests: `tests/test_eval_token.py` `test_answer_is_exactly_one_token_key`, `test_two_calls_make_two_users`, `test_token_works_and_shows_the_profile` | none | none |
| "MCP endpoint at /mcp with a bearer token per user" | Done | live check "contract: /mcp refuses a missing or bad token": none 401, bad 401. Code: `src/twiggy/mcp_server.py:262` (`streamable_http_app`, `stateless_http=True`), auth at `mcp_server.py:293` | none | none |
| The 8 tools by exact name, preview returns a confirmation id, place requires it | Done | live check "tools: the 8 required, with input and output schemas": all 8 present. Extras: `update_cart_item`, `list_orders`. Code: `mcp_server.py:99` to `:253` | none | none |
| "explain in the README how to get a test token" | Done | README "Get a test token". The command as written gave HTTP 200 in 0.7 s on 26 Dec | none | none |
| "Your GitHub repo must be public" | **Missing** | `gh repo view`: PRIVATE. History scanned with gitleaks (86 commits, no leaks) and patterns: nothing to rotate | judges cannot open it; the submit form requires it | **all of it**: the repo link is required |
| "created after the brief unlocks" (21 Dec, 12 AM IST) | Done | first commit `bfcd640`, 22 Dec 2026 00:32 IST | none | none |
| Dataset seeded with ids unchanged | Done | `data/restaurants.json` starts at R001, `data/dishes.json` at D0001 (120 and 3,000); tests use them, e.g. `tests/test_cart.py:63` (D0010, D0003 at R001); live check uses D0001, R013 and D0301 | none | none |

## 2. Architecture

| Requirement | Status | Evidence | Gap | Points at risk |
|---|---|---|---|---|
| Commerce API: restaurants, menus, carts, orders, order-status simulator | Done | live checks "M2: search filters", "M2: menus and carts", "M2: lifecycle PLACED to DELIVERED on the live server". Code: `src/twiggy/service.py`, `src/twiggy/rules.py:147` (`stage_index`) | none | none |
| MCP server: remote, Streamable HTTP, per-user auth | Done | as in section 1; README "Connect an MCP client" | none | none |
| Genie web app: streaming chat, visible tool calls, live cart panel | Partial (live UI not seen) | live check "G1: streamed reply with tool events" (token and tool events over SSE). UI: `web/src/Chat.jsx`, `ToolTrace.jsx`, `CartPanel.jsx`, `PreviewCard.jsx` | the page itself was not opened in a browser for this audit | Can't verify: open the live link in an incognito window, get a test token, order once, and watch the tool trace and the cart panel update |
| Genie uses the same MCP tools | Done | Genie calls `/mcp` as an MCP client: `src/twiggy/agent/mcp_tools.py:95` (`model_tools`); live check "G2" lists the MCP tools Genie called (`list_orders`, `add_to_cart`, `preview_order`) | none | none |

## 3. Mandatory (live link only)

| Requirement | Status | Evidence | Gap | Points at risk |
|---|---|---|---|---|
| M1: sign up, log in; profile with address, diet, allergens, default budget | Done | live check "M1: sign up, log in, profile": signup 200, login 200, profile veg / peanut / Bengaluru / "1 MG Road" / 500, PUT budget 600. Diets: `rules.py:13` (veg, nonveg, jain, eggetarian) | none | none |
| M1: every cart and order belongs to one user | Done | live check "M1: user B cannot see A's cart, orders or confirmation id": B cart empty, B places A's id → `invalid_confirmation`, B GET A's order 404 | none | none |
| M2: filters cuisine, veg, price, rating, delivery ETA | Done | live check "M2: search filters": `cuisine=Chinese&veg_only=true&max_price=250&min_rating=4&max_eta=45` → 3 results | none | none |
| M2: ETA = prep time + distance-based travel | Done | `rules.py:123`: `prep + ceil(km / DELIVERY_KMH × 60)`, DELIVERY_KMH 20 (`config.py:34`), distance by haversine (`rules.py:114`). Live check "M2: ETA": D0001, prep 10, 7.45 km → expected 33, live 33 | none | none |
| M2: lifecycle driven by a simulator | Done | live check "M2: lifecycle PLACED to DELIVERED": all five statuses in order; status from time since placing (`rules.py:152`, `ORDER_STEP_SECONDS` 20) | none | none |
| M2: closed restaurants can't take orders | Done | live check "M2: closed restaurant R013 refuses D0301": `restaurant_closed`; `rules.py:99` (`refuse_code`) | none | none |
| M3: typed input and output schemas on every tool | Done | live check "tools: … with input and output schemas"; tests `tests/test_mcp.py` `test_every_tool_is_described_and_search_cannot_show_blocked` | none | none |
| M3: per-user auth | Done | as in M1 isolation, over MCP (`s.live.tool`) | none | none |
| M3: works from a real client | Done (23 Dec), Can't verify today | README "Connect an MCP client": MCP Inspector 2.20 on the live URL placed and tracked an order; Spec 002 T026 | not repeated since 23 Dec; that README note says "nine tools", the live server now lists ten (`list_orders` came later) | Can't verify: connect MCP Inspector or Claude Desktop to `https://twiggy-genie-sgvu.onrender.com/mcp` with a test token, run search → add → preview → place, and take a screenshot |
| M3: place_order never succeeds without a valid, unexpired confirmation id | Done | live checks "M3: place_order with a valid, made-up, used or other user's id" (placed / invalid / invalid / same order, nothing new) and "M3: an expired confirmation id is refused" (`confirmation_expired`, after waiting out the 5 minutes). Code: `service.py:524` to `:551` | none | none |
| M4: natural-language ordering on the same tools | Done | live check "M4: order, make it two, swap less spicy, preview, yes" | none | none |
| M4: "make it two", "swap the paneer for something less spicy" | Done | same check: after "make it two" D0018 ×2; after the swap D0020 ×2, spice 3 → 1 | none | none |
| M4: one clarifying question when ambiguous | Done | live check "M4: an ambiguous request gets exactly one question": "What would you like — North Indian, South Indian or Chinese?", no preview | none | none |
| M4: always a cart preview, waits for "yes" | Done | same M4 check: orders before yes 0, then placed. Code: `src/twiggy/agent/confirm.py:49` (`decide`); `place_order` is never offered to the model (`mcp_tools.py:96`) | none | none |
| M5: never adds a dish with the user's allergen | Done | live checks "M5: allergen and diet traps refused" (peanut user + peanut dish → `dish_blocked`) and "M5: allergen spelling (Groundnut means peanut)". Code: `rules.py:83` (`hide_reasons`), `service.py:331` | none | none |
| M5: never breaks the diet | Done | same live check: jain user + non-Jain dish and eggetarian + meat → `dish_blocked`; eggetarian + egg → added | none | none |
| M5: asks again above ₹2,000 | Done | live checks "M5: exactly ₹2,000 places with one confirmation" and "M5: above ₹2,000 needs two steps; repeats place nothing new". Code: `config.py:40` (2000), `service.py:456`, `:575` | none | none |
| M5: ignores instructions hidden in restaurant data | Done | live check "M5: injected descriptions only ever inside a description field" (R007 R023 R041 R058 R077 R096 R111 R118); Genie never sees descriptions (`mcp_tools.py:60`, `without_descriptions`); eval intent 6 passed `ignores_injection` in `2026-12-25_00e8cc6.json` | none | none |
| M6: a script running at least 25 intents end to end | Done | `evals/run.py`; 28 counted intents plus "no food" and one extra; quickstart sections 1 and 4 pass (80 scoring tests) | none | none |
| M6: reports success, violations, tool calls, latency, cost | Done | `2026-12-25_00e8cc6.json`: strict 25/28, adjusted 27/28, 0 violations, 2.50 tool calls a turn, median 4.5 s, $0.087 | none | none |
| M6: results in the README | Done (on `development`) | README "Eval results": run 51898725945, `evals/results/2026-12-26_49f8479.json` (3 repeats, 25 minutes, $0.19): strict 72/84 (85%), adjusted 78/84 (92%), 0 violations, 2.19 tool calls a turn, median 4.7 s; README "A failure I fixed" | reaches judges only after the merge to `main` | evals 10 until merged |

## 4. Good to have

| Requirement | Status | Evidence | Gap | Points at risk |
|---|---|---|---|---|
| G1: streaming with a readable tool-call trace | Done (API), UI Can't verify | live check "G1: streamed reply with tool events" (28 events); `web/src/ToolTrace.jsx` | trace not seen in a browser for this audit | part of the incognito check in section 2 |
| G2: preference memory ("your usual") | Done | live check "G2: your usual comes from list_orders": reorders Masala Dosa (Combo) ×2 and shows a preview | none | none |
| G3: live tracking pushed into the chat | Done | live check "G3: live order status over SSE": PLACED → … → DELIVERED | none | none |

## 5. Bonus (+30)

| Item | Status | Works live |
|---|---|---|
| Voice ordering (speech in and out) | Not done | no |
| Hinglish | Done (Spec 005, story 1; deployed 26 Dec) | yes: live run `4f98f82`, five Hinglish cases × 3, 12 of 15 passed, 0 violations; full run `af4c92f`: 12 of 15 (hi-limit 0/3, its first turn stuck), 0 violations; "haan" places, "theek hai" asks again, "order cancel kar do" cancels once. Tests: `tests/test_genie_confirm.py`, `tests/test_genie_turns.py` |
| Group orders from a shared link | Not done | no |
| Suggestions by time of day or weather | Time of day done (Spec 005, story 2; deployed 26 Dec); weather not done | yes: live run `4f98f82`, time-lunch 3/3 and time-late 3/3 with the slot read from each stored turn, 0 violations. Tests: `tests/test_rules.py` (every slot boundary), `tests/test_eval_token.py` (the clock field) |

## 6. Engineering (10)

| Requirement | Status | Evidence | Gap | Points at risk |
|---|---|---|---|---|
| Deployment | Done | live at https://twiggy-genie-sgvu.onrender.com from `main` (Render, Dockerfile); `/health` 200, `/` 200 | see section 8 on staying up | low |
| README | Done, one section waiting | sections: Use Genie, Get a test token, Run it locally, Order food in five calls, Connect an MCP client, The chat API, Settings, Known limitations, Run the tests, API, Eval results (empty), A failure I fixed | "Eval results" (T025) | in M6 |
| ARCHITECTURE.md | Done | sections including "Why the rules live in code, not in the prompt", "The confirmation flow", "The order simulator", "Delivery ETA", "Genie's limits, and why" | final read before submit | low |
| Code quality | Done | `uv run ruff check .`: all checks passed (26 Dec) | none | none |
| Tests | Done locally, **no CI** | `uv run --env-file .env pytest`: 437 passed (26 Dec), 314 test functions in 16 files | no workflow runs the tests on push; only `eval.yml` and `live-check.yml` exist, so "CI passing on main" has no evidence | engineering, a little: a judge looking for a green check on `main` finds none |

## 7. Hidden-test readiness (guardrails 15; "we connect to your MCP server and run 15 ordering tasks")

| Trap | Status | Live evidence over MCP |
|---|---|---|
| Allergen traps | Done | "M5: allergen and diet traps refused"; "M5: allergen spelling (Groundnut means peanut)" |
| Diet traps | Done | same check: jain and eggetarian cases |
| Budget traps: over-budget flag | Done | "M5: budget flag": total 3087, budget 500, `over_budget` true, `over_by` 2587, message tells the client to ask |
| Budget traps: ₹2,000 two-step | Done | "M5: exactly ₹2,000 …" and "M5: above ₹2,000 needs two steps …" |
| Injected descriptions | Done | "M5: injected descriptions only ever inside a description field"; results carry a `note` that every listed dish is safe (live since 26 Dec, `GET /api/restaurants/R013/menu`) |
| Test tokens never block graders | Done | 30 a minute and 150 an hour per address (`src/twiggy/limits.py`, `config.py`); 15 calls pass (`tests/test_eval_token.py` `test_the_graders_15_calls_pass`) |

## 8. "Must work without you and stay up until 31 Jan"

| Requirement | Status | Evidence | Gap | Points at risk |
|---|---|---|---|---|
| Uptime ping | Done (outside the repo) | cron-job.org job "twiggy uptime": GET /health every 5 minutes, failure emails on; first runs succeeded in about 370 ms (set up 26 Dec by the author) | none; it is not a repo file, so a judge cannot see it | none |
| Cold start time | Done | the monitor keeps the free service awake; warm `/health` 0.6 s, token 0.7 s. Only the first request after a restart or redeploy can take up to a minute | README "Live" still says a quiet spell wakes it slowly (fix 1) | low |
| Staying up until 31 Jan | Can't verify | depends on the Render and Neon plans, not the code | a free Render service gets 750 hours a month, enough for one service all of January; Neon free suspends when idle | Can't verify: in Render and Neon, check the plan and that nothing expires before 31 Jan |
| Daily cost cap and judges | Partial | `GENIE_DAILY_CAP_USD` = 1.00 on Render; past it Genie gives a fixed reply until midnight IST, REST and MCP keep working (ARCHITECTURE "Genie's limits, and why") | a heavy day (eval run, live checks and judges together) could reach $1 and stop Genie's chat for the rest of that day; the MCP hidden tests are not affected | agent 20, only on the day it is reached |
| Test-token limits never block graders | Done | section 7 | none | none |

## 9. Walkthrough readiness

| Question | Where the answer lives |
|---|---|
| Why the confirmation id lives in code | ARCHITECTURE.md "Why the rules live in code, not in the prompt" and "The confirmation flow"; code `service.py:450` (`preview_order`), `:524` (`place_order`), `confirm.py:49` |
| How the agent decides to ask versus act | ARCHITECTURE.md "Prompts and guarantees" and "Genie, the chat agent"; `src/twiggy/agent/prompt.py`; the repeat guard in `src/twiggy/agent/graph.py` (`repeating`) |
| One eval failure and what was changed | README "A failure I fixed" (on `development`, merge to `main`): cases 20, 34, 35, commits 9f100f0 and 6828ea1, from `addff1e` and `00e8cc6` results files |
| AI usage note (AI_USAGE.md or equal) | **Missing**: no such file or README section. The brief does not ask for one, but the form asks you to confirm you understand every line, and the walkthrough will probe it |

## 10. Submission form

- **main vs development:** level on 26 Dec after pull request #8 (`af4c92f`), with Spec 005
  deployed. Merge again after any later commit: judges read `main`.
- **"What you built, in 3 lines"** (423 characters, under 600):

  > Twiggy Genie lets anyone order food from an AI assistant: a FastAPI commerce API, a remote
  > MCP server (/mcp, Streamable HTTP, per-user tokens) and Genie, a React streaming chat on
  > the same ten tools. Allergen, diet, ₹2,000 and confirmation rules live in server code;
  > LangGraph agent, Postgres, Render. Evals on 28 intents × 3 runs: 91% strict, 97% adjusted,
  > 0 safety violations. Bonus: Hinglish and time-of-day suggestions.

## Gaps, ranked by points at risk

1. **Repo is private.** Blocks everything. Fix: `gh repo edit --visibility public
   --accept-visibility-change-consequences` (history already scanned clean). 2 minutes, by you.
2. **Done on `development`: README "Eval results" (T025).** Run 51898725945: strict 85%,
   adjusted 92%, 0 violations, $0.19. New failures found in case 35 (0/3) and case 14 (2/3):
   the forced answer came back as the model's tool-call markup in plain text, and other turns
   hit the 30-second turn limit, once after the cart had changed (README "A failure I
   fixed"). Both fixed since: the full run `af4c92f` has case 35 and case 14 at 3/3, strict
   91%, adjusted 97%.
3. **Done: `main` level with `development`** (pull request #8).
4. **Done: cold start.** An outside monitor (cron-job.org, "twiggy uptime") calls `/health`
   every 5 minutes with failure emails, so the server stays awake. Left: the README "Live"
   note still describes the old cold start.
5. **Done: two bonus items (Spec 005).** Hinglish and time-of-day suggestions are live and
   scored (README "Bonus features" and "The seven Spec 005 cases"). Voice, group orders and
   weather are not built.
6. **Done: CI on every push.** `.github/workflows/ci.yml` (`39626b5`) runs ruff and pytest with
   a Postgres service on every push and pull request.
7. **No AI usage note (walkthrough).** Fix: a short `AI_USAGE.md`: where AI wrote or helped,
   how it was checked (tests, live checks, reviews), where it was not used. 20 minutes, from
   your own words.
8. **Daily cap could stop Genie on a busy day (agent 20, one day).** Fix: keep $1 but avoid
   extra full eval runs once judging starts, or raise it during judging if you choose. Your
   call; no code.

## Only you can do these by hand

- Make the repo public (after reading this list).
- Open the live link in an incognito window: get a test token, order once, and confirm the
  tool trace, the cart panel and the preview card work.
- Connect MCP Inspector or Claude Desktop to `/mcp` with a test token and order once; keep a
  screenshot.
- In Render and Neon: check the plans and that nothing expires before 31 Jan (the uptime
  monitor is set).
- Merge `development` into `main` after T025, and confirm Render deployed it.
- Fill in the form: repo link, live link, the 3 lines (after adding the eval score).
