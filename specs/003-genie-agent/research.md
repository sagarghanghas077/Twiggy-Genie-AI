# Research: Genie Web Agent (Spec 003)

Each decision below was checked on 2026-12-23. "Proven" means a throwaway prototype (outside the
repo, in a scratch virtualenv with `mcp==2.4.0`, `langgraph` 1.3.6, `langchain-openai` 1.8.11,
`langchain-core` 1.9.6) ran it and printed the expected result.

## R1. Agent framework: LangGraph, explicit graph

- **Decision**: A small `StateGraph(MessagesState)`: a `model` node, a `ToolNode` (with
  `handle_tool_errors=True`) and `tools_condition` looping back to the model until it answers
  without tool calls. No prebuilt agent.
- **Rationale**: The brief lists LangGraph among its suggested agent frameworks, so the stack
  matches the brief. An explicit three-part graph keeps every step visible for the walkthrough.
  Proven: a scripted model called `search`, then `add_to_cart`, then answered; the loop ran and
  ended.
- **Alternatives**: a hand-written loop (fewer dependencies, but not one of the brief's
  frameworks); the OpenAI Agents SDK (also on the list; dropped for LangGraph by the author);
  LangGraph's prebuilt ReAct agent (hides the loop).

## R2. MCP tools: our own wrapper, not `langchain-mcp-adapters`

- **Decision**: `src/twiggy/agent/mcp_tools.py` opens one official MCP client session per turn
  (`streamable_http_client` + `ClientSession`) to our own `/mcp` with the user's bearer token,
  lists the tools, skips `place_order`, and wraps each as a LangChain `StructuredTool` whose
  `args_schema` is the tool's own JSON input schema. A wrapper returns the structured result as
  JSON, or `{"error": {"code", "message"}}`: our code from `structuredContent`, or
  `invalid_input` with the library's text for a schema error.
- **Rationale**: Proven that `langchain-mcp-adapters` cannot be used: with `mcp==2.4.0` the
  resolver installs 0.3.1, which fails on import (`ImportError: cannot import name
  'RequestContext' from 'mcp.shared.context'`); 0.3.2 pins `mcp<2.0`. The wrapper is about 25
  lines. Proven over real HTTP to 127.0.0.1: a good token lists tools; a bad token is refused;
  the model was offered `['search', 'add_to_cart']` with `place_order` hidden; a typed result,
  our `dish_blocked` refusal and a schema error each came back as JSON the model can read.
- **Alternatives**: the adapter (broken with mcp 2.x); calling `service.py` directly (rejected
  in clarification: Genie must pass the same auth and scoping as outside clients).

## R3. Reaching `/mcp`: real HTTP, URL configurable for tests

- **Decision**: `GENIE_MCP_URL`, default `http://127.0.0.1:{PORT}/mcp` (`PORT` defaults to
  8000). The wrapper takes an `httpx2.AsyncClient` factory; production uses a plain client with
  the user's `Authorization` header; tests swap in `httpx2.ASGITransport(app)` so no port is
  needed. DNS-rebinding protection is off on `/mcp` (Spec 002), so 127.0.0.1 needs no host
  list; if protection is ever turned on, 127.0.0.1 must be in its allowed hosts.
- **Rationale**: Uvicorn serves the chat request and Genie's own `/mcp` calls concurrently in
  one process (async), so calling itself does not deadlock. The chat handler must not hold a
  database session while the graph runs, so the pool is never starved by its own requests.

## R4. Model client: `ChatOpenAI` with our own timeout

- **Decision**: `ChatOpenAI(base_url, api_key, model, temperature=0, max_retries=0,
  stream_usage=True)`, tools bound with `parallel_tool_calls=False` (a provider that refuses
  that argument with a 400 is asked again without it; code keeps one tool call a step either
  way). A streamed turn opens with a `ready` event carrying the chat id, so a turn that ends in
  `error` still keeps its chat. Each model call is wrapped
  in `asyncio.timeout` (the turn's remaining budget of 30 s).
- **Rationale**: Proven against a fake OpenAI-format endpoint: tool calls parse
  (`[{'name': 'search', 'args': {'q': 'dosa'}, ...}]`) and token usage arrives in
  `usage_metadata` (`input_tokens 123, output_tokens 7`). The client's own `timeout=` did not
  fire through an in-process transport, so the timeout is ours (`asyncio`), which works the
  same in tests and production. One tool call per model step makes "8 tool calls" exact.

## R5. Fallback provider

- **Decision**: Primary and fallback are each `(base_url, key, model, price_in, price_out)`
  from environment variables; the fallback exists only when `GENIE_FALLBACK_API_KEY` is set. A
  model call that raises `openai.RateLimitError` (429), `openai.InternalServerError` with
  status 503, or our timeout is retried once on the fallback; any other error fails the turn.
  The turn records the provider that answered.
- **Rationale**: Proven: a 429 raised `OpenAIRateLimitError` (an `openai.RateLimitError`) and a
  503 raised `OpenAIAPIError` with `status_code 503` (an `openai.InternalServerError`). The
  fallback matters more than planned: Doubleword's docs say "Realtime availability is limited.
  Doubleword is primarily a batch API."
- **Fallback candidate**: Gemini Flash-Lite through Google's OpenAI-compatible endpoint; its
  tool calling is checked with one real call by the author before its key is set.

## R6. Primary model

- **Decision**: DeepSeek V4.1 Flash 1214 on Doubleword, base URL
  `https://api.doubleword.ai/v1`. Realtime price $0.15 input, $0.60 output per 1M tokens (cache
  read $0.01). The exact API id is confirmed by the author with `GET /v1/models` (the docs'
  playground link suggests `deepseek-ai/DeepSeek-V4.1-Flash-1214`) and set in
  `GENIE_MODEL`.
- **Rationale**: Its model page is the only one that states tool calling ("parallel tool
  calling", "tool calling, structured outputs"); it is among the cheapest realtime models; it
  is a current release (several others were retired on 21 December 2026). GLM 5.3 Flash ($0.15
  / $0.50) and Qwen4 35B A3B ($0.06 / $0.36) are cheaper or similar but their pages were not
  confirmed for tool calling.
- **Cost of one eval run (estimate)**: 40 intents, about 4 model calls each at about 6k input
  tokens and 300 output tokens: about 1.0M input and 50k output tokens, so about
  $0.15 + $0.03 = $0.18. The first daily cap is 5 times that, rounded up: **$1.00**
  (`GENIE_DAILY_CAP_USD`). Spec 004 measures the real figure and the cap is reset from it.
- **Currency**: provider prices are in US dollars, so the cap and turn costs are kept in US
  dollars as integer micro-dollars. Prices are stored as integer micro-USD per million tokens
  (0.15 becomes 150000, parsed with `Decimal`), and a turn's cost is
  `ceil((in × p_in + out × p_out) / 1,000,000)` in integer arithmetic, so no float is ever
  summed. Constitution v1.1.0 states this in Principle V (amended for this spec).

- **Changed 24 Dec 2026**: the author chose `deepseek-ai/DeepSeek-V4-Flash-0731` for
  `GENIE_MODEL`. Other hosts list tool calling for it; one listing gives $0.14 input and $0.28
  output on Doubleword, without saying whether that is the realtime price, so the price
  variables keep 0.15 and 0.60, which count spending slightly high (safe for the cap). The
  first live chat checks tool calling on Doubleword itself (T043).

## R7. Turn limit

- **Decision**: the model step counts tool calls and stops the turn when the model asks for a 9th, with outcome `tool_limit`; LangGraph's `recursion_limit` (18) stays as a backstop. Code review found the step arithmetic off by one either way (17 allows 7 calls and an answer, 18 runs 9 calls); a test pins both edges. Either stop ends the turn with
  the outcome `tool_limit` and a fixed reply.
- **Rationale**: counting in our own code makes "8 tool calls" exact and readable, instead of
  depending on how LangGraph counts steps.

## R8. Conversation state: our tables, no checkpointer

- **Decision**: `conversations` and `turns` tables (data-model.md). The model's context is
  rebuilt each turn from the last 10 turns' stored LangChain messages (`messages_to_dict`): the
  latest two with their tool results, older ones as the user's words and Genie's replies only,
  so the context stays small and cheap. A tool call cut off by the deadline is stored with a
  `not_finished` result, so the history stays valid to replay. No LangGraph checkpointer.
- **Rationale**: The open preview and ownership checks must be ours (FR-005, FR-011); turn
  records also give the daily limits and cost (FR-015, FR-016a), so one store serves all.

## R9. The yes check and placement live outside the graph

- **Decision**: `src/twiggy/agent/confirm.py` runs before the graph on every turn: normalise
  (trim, lowercase, strip punctuation, collapse spaces); if a preview is open and the text is
  on `YES` or the turn is a Confirm action with the open id, code calls `place_order` through
  its own MCP client and builds the reply itself; if on `VAGUE`, the fixed reply; otherwise the
  preview is closed and the graph runs. After the graph, code reads the turn's tool results: a
  successful `preview_order` opens a preview with its confirmation id; a successful
  `add_to_cart` or `update_cart_item` closes it.
- **Rationale**: The model can neither place nor declare agreement. A second confirmation above
  2,000 becomes the open preview with stage `second`, and only a later, separate yes places it.

## R10. Streaming: SSE with fetch, not EventSource

- **Decision**: The chat endpoint answers JSON by default and Server-Sent Events when the
  request sends `Accept: text/event-stream`, using Starlette's `StreamingResponse` (no new
  dependency). Events: `token` (text chunks from `graph.astream(stream_mode="messages")`),
  `tool` (a trace entry per finished tool call), `done` (the same body as the JSON answer),
  `error`. Order status (G3) is a second stream, `GET /api/orders/{id}/events`, that reads the
  time-based status once a second and sends each change until DELIVERED or CANCELLED. Both send
  `Cache-Control: no-cache` and `X-Accel-Buffering: no`.
- **Rationale**: The browser's `EventSource` cannot send an `Authorization` header, so the page
  reads both streams with `fetch` and a stream reader. No worker: status is computed from time
  (Spec 001).

## R11. Spending limits

- **Decision**: Per user: 20 turns a minute (in memory, like the existing rate limit, valid for
  one instance) and 100 a day (counted from `turns` since midnight IST). Service-wide: the sum
  of `turns.cost_micro_usd` since midnight IST against `GENIE_DAILY_CAP_USD`; warnings logged
  once per day at 50% and 80%. Past any limit: a fixed reply, no model call, the turn recorded
  with outcome `limited`. `POST /api/eval/token`: `EVAL_TOKEN_HOURLY_LIMIT`, default 150, in
  any rolling hour per IP, added to the existing 30 a minute, using the same `client_address`;
  refused with 429 and `Retry-After` (seconds until the oldest call leaves the window).
- **Why 150 (2026-12-26)**: first set at 60, but the eval runner (Spec 004) asks for one fresh
  user per run, about 90 for a full run of 3 repeats, and the live check about 25: about 115
  from one address. 150 fits that and the graders' 15, and is still 12 times tighter than the
  per-minute limit alone (1,800 an hour). A rolling window, so a burst at the turn of a clock
  hour cannot double the allowance. Not counted in the 115: the runner's network retries (a
  case rerun with a fresh user after an early drop, at most 2 a case, rare) and a second full
  run from the same address within the hour, which is refused partway and reported "not run";
  wait out `Retry-After`, or start it from the GitHub workflow, whose runner usually has another
  address.
- **Live finding (2026-12-23)**: 31 calls to `/api/eval/token` within a minute all got 200,
  although the per-minute limit is 30, and one more with a forged `X-Forwarded-For` also got
  200. Render appends a proxy address that changes per request after whatever the caller sent,
  so the last entry (what `client_address` reads) is not the caller, and the existing Spec 001
  limit never triggers live. Community reports say the first entry is the client but can be
  forged, and that `True-Client-IP` and `CF-Connecting-IP` come from Cloudflare in front of
  Render (undocumented by Render). Tasks T027 and T028 fix `client_address` and prove the fix
  live before the hourly limit is turned on.
- **Live result after T027 (2026-12-26, `TRUST_CF_CONNECTING_IP=1`, main 34f8d27)**: 31 calls
  to `/api/eval/token` within 11 seconds from one address: calls 1-30 got 200, the 31st got
  429 `too_many_requests`. One more with a forged `X-Forwarded-For` got 429 from the app. One
  more carrying a forged `CF-Connecting-IP` (alone, or with forged `X-Forwarded-For` and
  `True-Client-IP`) got 403 "error code: 1000" from Cloudflare itself (`Server: cloudflare`):
  Cloudflare refuses a caller that sends that header, so it never reaches Render and cannot be
  forged. T028 passes; T029 may add the hourly limit.

## R12. Tracing: LangSmith, optional

- **Decision**: LangChain reads `LANGSMITH_TRACING`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT`
  itself; tracing is on only when the key is set and tracing is true. Each run gets metadata
  `conversation_id`, `provider`, `is_eval`. The bearer token lives only in the MCP client's
  HTTP headers, which are not traced; tool arguments never include it.
- **Note**: traces send user messages and tool results to LangSmith; it stays off until the
  author sets the key.

## R13. Frontend: React + Vite, one URL

- **Decision**: `web/` with React and Vite, no router or UI library: a view state switches
  between sign-in and chat. `npm run build` writes `web/dist/`, which FastAPI serves with
  `StaticFiles(html=True)` at `/` when the folder exists. Node 24 and npm 11 are installed
  locally.
- **Deployment**: `web/dist/` is git-ignored, so the image must build it: a Node build stage in
  the Dockerfile. That is a deployment-file change, kept as its own task and commit, done only
  after the author agrees.

## R14. New dependencies (Principle VIII)

- `langgraph==1.3.6`: the agent graph; the brief's suggested framework.
- `langchain-openai==1.8.11`: `ChatOpenAI` for any OpenAI-compatible provider (brings
  `langchain-core`, `openai`, `langsmith`). Both pinned to the versions the prototype proved.
- Frontend (in `web/package.json`, not the Python image): `react`, `react-dom`, `vite`,
  `@vitejs/plugin-react`.
- No SSE library (Starlette's `StreamingResponse` suffices); no new HTTP client (`httpx2` comes
  with `mcp`).
