# Data Model: Genie Web Agent (Spec 003)

Two new tables, added by one Alembic migration (`0002_genie`). Nothing in the Spec 001 tables
changes. Money is an integer everywhere (Principle V, v1.1.0): order totals in rupees, model prices and
costs in US micro-dollars (1 USD = 1,000,000).

## Conversation (`conversations`)

| Field | Type | Rules |
|---|---|---|
| `id` | UUID, primary key | given to the client; sent back on every call |
| `user_id` | UUID, FK `users.id`, on delete cascade | the owner; every call checks it equals the token's user, else `not_found` |
| `open_preview_id` | text, nullable | confirmation id of the open preview; null when none is open |
| `open_preview_stage` | text, nullable, `first` or `second` | `second` when it came from a `second_confirmation_required` answer |
| `created_at`, `updated_at` | timestamptz | `updated_at` moves on every turn |

- **Open preview** (FR-005, FR-005a, FR-006): set by code when a turn's `preview_order` succeeds
  (stage `first`) or when placing returns `second_confirmation_required` (stage `second`, the new
  id). Cleared by code when: a turn's `add_to_cart` or `update_cart_item` succeeds; a message is
  neither on the yes list nor the vague list; an order is placed. When placing is refused as
  expired or cart changed, code calls `preview_order` again: on success the new id opens as
  stage `first` and the new card is shown (a fresh yes is still needed); on failure the preview
  stays closed. Kept when the message is on the vague list.
- **Retention**: when a new conversation is created, conversations whose `updated_at` is older
  than 24 hours are deleted, and turns older than 48 hours. A conversation is touched (and its
  row locked) when a turn loads it, so cleanup never removes one in use. Turns are not deleted
  with their conversation or user (`SET NULL`), so today's spend and counts survive both.

## Turn (`turns`)

| Field | Type | Rules |
|---|---|---|
| `id` | UUID, primary key | |
| `seq` | bigint identity, unique | replay order of a conversation's turns (`created_at` can tie) |
| `conversation_id` | UUID, nullable, FK `conversations.id`, on delete set null | |
| `user_id` | UUID, nullable, FK `users.id`, on delete set null | copied, so daily counts need no join; set null keeps the spend when a user is deleted |
| `is_eval` | boolean | copied from `users.is_eval`; tags traces and eval results |
| `created_at` | timestamptz, indexed | daily windows start at midnight IST |
| `kind` | text | `message` or `confirm` (a Confirm button action) |
| `user_text` | text, at most 1,000 characters | the message, or the confirmation id for `confirm` |
| `reply` | text | what Genie said |
| `outcome` | text | see below |
| `messages` | JSONB | the LangChain messages of this turn (`messages_to_dict`), replayed as context; empty for turns that never reached the model |
| `tool_calls` | JSONB list | `[{"name", "args", "ok", "code"}]`, `code` set when refused; includes the code-made `place_order` |
| `provider` | text, nullable | `primary` or `fallback`; null when no model was called |
| `model` | text, nullable | the model id that answered |
| `input_tokens`, `output_tokens` | integer, default 0 | as reported by the provider |
| `cost_micro_usd` | integer, default 0 | `ceil((input_tokens × price_in + output_tokens × price_out) / 1,000,000)` in integer arithmetic, prices in micro-USD per million tokens |
| `latency_ms` | integer | whole turn, request to answer |

**Outcomes**:

| `outcome` | When | Model called? |
|---|---|---|
| `answered` | the graph ended with a reply | yes |
| `placed` | code placed the order on a valid yes or Confirm | no |
| `second_confirmation` | code's place returned `second_confirmation_required` | no |
| `place_refused` | code's place was refused (expired, cart changed, invalid); code re-previews when it can | no |
| `vague` | vague-list reply to an open preview | no |
| `confirm_refused` | a Confirm id that is not the open preview | no |
| `limited` | a per-user limit or the daily cap was hit | no |
| `tool_limit` | stopped after 8 tool calls | yes |
| `failed` | model error or timeout, after any fallback | maybe |

**Daily count** (FR-016): every outcome counts toward a user's 100 a day except `limited`,
`vague` and `confirm_refused`. The daily cost sums `cost_micro_usd` over all turns.

## Config (environment, read by `config.py`)

| Name | Default | Meaning |
|---|---|---|
| `GENIE_BASE_URL` | `https://api.doubleword.ai/v1` | primary provider |
| `GENIE_API_KEY` | empty | primary key; empty means chat answers `genie_unavailable` |
| `GENIE_MODEL` | empty | primary model id, confirmed with `GET /v1/models` |
| `GENIE_PRICE_IN_USD_PER_M`, `GENIE_PRICE_OUT_USD_PER_M` | `0.15`, `0.60` | at or above the listed prices of `deepseek-ai/DeepSeek-V4-Flash-0731` (research R6, changed 2026-12-24); read with `Decimal` into integer micro-USD per million tokens (150000, 600000), never a float |
| `GENIE_PRICE_CACHE_USD_PER_M` | empty (the input price) | input tokens the provider reports as cache reads (`input_token_details.cache_read`) cost this instead; the answer's `usage.cache_read_tokens` shows how many (added 2026-12-25) |
| `GENIE_FALLBACK_BASE_URL`, `GENIE_FALLBACK_API_KEY`, `GENIE_FALLBACK_MODEL`, `GENIE_FALLBACK_PRICE_IN_USD_PER_M`, `GENIE_FALLBACK_PRICE_OUT_USD_PER_M` | empty | the fallback; off while its key is empty; unset prices take the primary's, so it is never counted as free |
| `GENIE_DAILY_CAP_USD` | `1.00` | daily spend cap, 5 × one estimated eval run (research R6); read with `Decimal` into integer micro-USD |
| `GENIE_MCP_URL` | `http://127.0.0.1:{PORT}/mcp` | where Genie's MCP client connects |
| `LANGSMITH_TRACING`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT` | off | optional tracing (research R12) |

Fixed in code: 8 tool calls a turn, 30 s a turn, 20 turns a minute and 100 a day per user, the
yes and vague lists, 10 turns of context, 60 test tokens an hour per IP.

## The two word lists (FR-005, FR-005a)

Normalise: trim, lowercase, remove punctuation, collapse inner spaces.

- `YES`: `yes`, `y`, `yes please`, `confirm`, `place it`, `place the order`, `ok place it`
- `VAGUE`: `sure`, `ok`, `okay`, `go for it`, `do it`, `sounds good`, `fine`, `alright`,
  `go ahead`, `why not`

Spec 005 adds Hinglish words to both.

## Order list (`list_orders`, FR-003a)

No new table: a read over `orders` and `order_items`, newest `placed_at` first, limit 1 to 20
(default 5), each as the existing `OrderOut` (id, restaurant id and name, items with names and
quantities, total, status, placed time). `OrderOut` has no restaurant description.
