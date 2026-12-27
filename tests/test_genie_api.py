"""The chat API Spec 004 drives: shape, auth, failures, limits (specs/003-genie-agent, Story 6)."""

import json
import logging
import uuid
from datetime import UTC, datetime

import httpx
import openai
from sqlalchemy import delete

from tests.fake_model import call, say
from tests.test_genie_turns import chat
from tests.test_orders import OPEN_BLR, cart_for, fill, order_count
from twiggy import config, limits
from twiggy.agent import llm, turn
from twiggy.api import orders as orders_api

REAL_PROVIDERS = llm.providers  # kept before the genie fixture swaps in the scripted model

ANSWER_KEYS = {
    "conversation_id", "turn_id", "outcome", "reply", "preview", "open_preview_id", "order",
    "tool_calls", "usage", "provider", "model", "latency_ms", "meal_slot",
}  # fmt: skip  # meal_slot: Spec 005 contracts/genie-api.md


def api_error(kind, status):
    request = httpx.Request("POST", "http://model.test/v1/chat/completions")
    return kind("model error", response=httpx.Response(status, request=request), body=None)


async def test_the_answer_has_the_contract_shape(client, new_user, genie):
    genie.model.script = [say("Hello.")]
    answer = await chat(client, await new_user(), "hi")
    assert set(answer) == ANSWER_KEYS
    assert set(answer["usage"]) == {
        "input_tokens",
        "output_tokens",
        "cache_read_tokens",
        "cost_micro_usd",
    }
    assert answer["latency_ms"] >= 0 and answer["outcome"] == "answered"


async def test_no_token_is_401(client, genie):
    r = await client.post("/api/genie/chat", json={"message": "hi"})
    assert r.status_code == 401 and genie.model.calls == 0


async def test_another_users_conversation_is_404(client, new_user, genie):
    genie.model.script = [say("Hi.")]
    mine = await chat(client, await new_user(), "hi")
    body = {"message": "hi", "conversation_id": mine["conversation_id"]}
    r = await client.post("/api/genie/chat", headers=await new_user(), json=body)
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


async def test_both_or_neither_of_message_and_confirm_is_422(client, new_user, genie):
    headers = await new_user()
    for body in ({}, {"message": "hi", "confirm": "cnf_a"}, {"message": "x" * 1001}):
        r = await client.post("/api/genie/chat", headers=headers, json=body)
        assert r.status_code == 422, body


async def test_a_model_500_fails_the_turn_without_the_fallback(client, new_user, genie):
    genie.use_fallback()
    genie.model.script = [api_error(openai.InternalServerError, 500)]
    answer = await chat(client, await new_user(), "hi")
    assert answer["outcome"] == "failed" and answer["tool_calls"] == []
    assert genie.fallback.calls == 0  # only 429, 503 and timeouts fall back (FR-013a)


async def test_a_429_uses_the_fallback(client, new_user, genie):
    genie.use_fallback()
    genie.model.script = [api_error(openai.RateLimitError, 429)]
    genie.fallback.script = [say("From the fallback.")]
    answer = await chat(client, await new_user(), "hi")
    assert answer["outcome"] == "answered" and answer["provider"] == "fallback"
    assert answer["model"] == "fake-fallback"


async def test_a_429_with_no_fallback_fails(client, new_user, genie):
    genie.model.script = [api_error(openai.RateLimitError, 429)]
    answer = await chat(client, await new_user(), "hi")
    assert answer["outcome"] == "failed"


async def test_the_model_key_never_leaves_the_server(client, new_user, genie, monkeypatch, caplog):
    """The real model client, a known fake key, a model that cannot be reached (SC-007)."""
    secret = "sk-leakcheck-0123456789"
    monkeypatch.setattr(llm, "providers", REAL_PROVIDERS)  # /mcp in-process, the model real
    monkeypatch.setattr(config, "GENIE_BASE_URL", "http://127.0.0.1:9/v1")  # refused at once
    monkeypatch.setattr(config, "GENIE_API_KEY", secret)
    monkeypatch.setattr(config, "GENIE_MODEL", "leak-check")
    llm._chat.cache_clear()
    caplog.set_level(logging.DEBUG)
    try:
        r = await client.post("/api/genie/chat", headers=await new_user(), json={"message": "hi"})
    finally:
        llm._chat.cache_clear()
    assert r.status_code == 200 and r.json()["outcome"] == "failed"
    assert "ConnectionError" in caplog.text  # the turn failed in the model client itself
    assert secret not in r.text
    assert not [rec for rec in caplog.records if secret in rec.getMessage()]


# --- limits (T026, T030; FR-016, FR-016a) -----------------------------------------------------


async def test_the_turn_past_the_minute_limit_is_limited(client, new_user, genie, monkeypatch):
    monkeypatch.setattr(config, "GENIE_TURNS_PER_MINUTE", 3)
    headers = await new_user()
    genie.model.script = [say("Hi.") for _ in range(3)]
    outcomes = [(await chat(client, headers, "hi"))["outcome"] for _ in range(4)]
    assert outcomes == ["answered"] * 3 + ["limited"]
    assert genie.model.calls == 3
    other = await new_user()  # per user: someone else is not slowed down
    genie.model.script = [say("Hi.")]
    assert (await chat(client, other, "hi"))["outcome"] == "answered"


async def test_the_day_limit_counts_only_real_turns(client, new_user, genie, monkeypatch):
    monkeypatch.setattr(config, "GENIE_TURNS_PER_DAY", 2)
    headers = await new_user()
    genie.model.script = [say("Hi.")]
    first = await chat(client, headers, "hi")
    for _ in range(3):  # refused Confirms do not count
        await chat(client, headers, confirm="cnf_x", conversation_id=first["conversation_id"])
    genie.model.script = [say("Hi.")]
    assert (await chat(client, headers, "again"))["outcome"] == "answered"
    calls = genie.model.calls
    answer = await chat(client, headers, "third")
    assert answer["outcome"] == "limited" and answer["reply"] == limits.DAY
    assert genie.model.calls == calls
    # limited turns do not count either: still limited, not further behind
    assert (await chat(client, headers, "fourth"))["outcome"] == "limited"


async def test_vague_turns_do_not_count(client, new_user, genie, monkeypatch):
    monkeypatch.setattr(config, "GENIE_TURNS_PER_DAY", 2)
    headers = await new_user("nonveg")
    genie.model.script = [
        call("add_to_cart", {"dish_id": OPEN_BLR[0]["id"]}),
        call("preview_order"),
        say("Check it."),
    ]
    card = await chat(client, headers, "one please")
    for _ in range(3):
        vague = await chat(client, headers, "ok", conversation_id=card["conversation_id"])
        assert vague["outcome"] == "vague"
    placed = await chat(client, headers, "yes", conversation_id=card["conversation_id"])
    assert placed["outcome"] == "placed"


async def test_past_the_daily_cap_genie_rests_but_rest_and_mcp_work(
    client, new_user, genie, monkeypatch, caplog
):
    monkeypatch.setattr(config, "GENIE_DAILY_CAP", 300)  # a one-step scripted turn costs 162
    headers = await new_user()
    genie.model.script = [say("Hi.")]
    assert (await chat(client, headers, "hi"))["outcome"] == "answered"
    genie.model.script = [say("Hi.")]
    await chat(client, headers, "again")  # started at 162; 324 spent after: past the cap
    calls = genie.model.calls
    rested = await chat(client, await new_user(), "hi")  # the cap is for everyone
    assert rested["outcome"] == "limited" and rested["reply"] == limits.RESTING
    assert genie.model.calls == calls
    warnings = [r.getMessage() for r in caplog.records if "daily cap" in r.getMessage()]
    assert warnings == [  # once each, when a turn starts and sees the day's spend
        "genie spend today is past 50% of the daily cap",
        "genie spend today is past 80% of the daily cap",
    ]
    assert (await client.get("/api/cart", headers=headers)).status_code == 200
    mcp = await client.post(
        "/mcp",
        headers={**headers, "accept": "application/json, text/event-stream"},
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
    )
    assert mcp.status_code == 200


def test_the_day_starts_at_midnight_ist():
    late = datetime(2026, 12, 24, 18, 31, tzinfo=UTC)  # 00:01 IST on the 25th
    assert limits.day_start(late) == datetime(2026, 12, 24, 18, 30, tzinfo=UTC)
    early = datetime(2026, 12, 24, 18, 29, tzinfo=UTC)  # 23:59 IST on the 24th
    assert limits.day_start(early) == datetime(2026, 12, 23, 18, 30, tzinfo=UTC)


# --- streaming (T031, T032; research R10, FR-017a) --------------------------------------------


def parse_sse(text: str) -> list[tuple[str, dict]]:
    out = []
    for block in text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        out.append((lines["event"], json.loads(lines["data"])))
    return out


async def test_a_streamed_turn_ends_with_the_same_answer_as_json(client, new_user, genie):
    headers = await new_user()
    genie.model.script = [call("view_cart"), say("Your cart is empty.")]
    r = await client.post(
        "/api/genie/chat",
        headers={**headers, "accept": "text/event-stream"},
        json={"message": "my cart?"},
    )
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    assert r.headers["cache-control"] == "no-cache" and r.headers["x-accel-buffering"] == "no"
    events = parse_sse(r.text)
    kinds = [kind for kind, _ in events]
    assert kinds[0] == "ready" and kinds[-1] == "done" and kinds.count("done") == 1
    done = events[-1][1]
    assert events[0][1] == {"conversation_id": done["conversation_id"]}
    assert set(done) == ANSWER_KEYS and done["reply"] == "Your cart is empty."
    tools = [data for kind, data in events if kind == "tool"]
    assert (
        tools == done["tool_calls"] == [{"name": "view_cart", "args": {}, "ok": True, "code": None}]
    )
    assert "".join(d["text"] for k, d in events if k == "token") == "Your cart is empty."
    # the same turn, recorded once: the JSON route sees it as history
    genie.model.script = [say("Still empty.")]
    again = await chat(client, headers, "and now?", conversation_id=done["conversation_id"])
    assert again["outcome"] == "answered"


async def test_tool_markup_is_never_streamed(client, new_user, genie):
    from tests.test_genie_turns import DSML

    genie.model.script = [say(DSML)]
    r = await client.post(
        "/api/genie/chat",
        headers={**await new_user(), "accept": "text/event-stream"},
        json={"message": "dinner"},
    )
    events = parse_sse(r.text)
    streamed = "".join(d["text"] for k, d in events if k == "token")
    assert "DSML" not in streamed and "<" not in streamed
    assert events[-1][0] == "done" and "DSML" not in events[-1][1]["reply"]


def test_a_streamed_piece_waits_for_an_unclosed_bracket():
    from twiggy.agent.turn import _safe_piece

    drafts = {}
    assert _safe_piece(drafts, "m", "Price ") == ""  # only whole sentences go out (GEN-19)
    assert _safe_piece(drafts, "m", "is low. <") == "Price is low."  # "<" could be markup: held
    assert _safe_piece(drafts, "m", " 300 > 200.") == " < 300 > 200."  # closed and harmless
    assert _safe_piece(drafts, "m", " <｜DSML｜tool_calls>.") == ""  # markup: held for good
    assert _safe_piece(drafts, "m", " more.") == ""


def test_bold_marks_are_dropped_even_when_split_across_pieces():
    from twiggy.agent.turn import _safe_piece

    drafts = {}
    assert _safe_piece(drafts, "m", "Added *") == ""
    assert _safe_piece(drafts, "m", "*Masala Dosa*") == ""
    assert _safe_piece(drafts, "m", "* (₹343). Next") == "Added Masala Dosa (₹343)."


async def test_the_reply_and_its_history_have_no_bold_marks(client, new_user, genie):
    headers = await new_user()
    genie.model.script = [say("Try **Masala Dosa**, it is **₹343**.")]
    answer = await chat(client, headers, "hi")
    assert answer["reply"] == "Try Masala Dosa, it is ₹343."
    genie.model.script = [say("OK.")]
    await chat(client, headers, "and?", conversation_id=answer["conversation_id"])
    assert "Try Masala Dosa, it is ₹343." in [m.content for m in genie.model.seen if m.type == "ai"]


def test_a_streamed_order_claim_is_never_shown():
    from twiggy.agent.turn import _safe_piece

    drafts = {}
    assert _safe_piece(drafts, "m", "Great choice! Your order is ") == "Great choice!"
    assert _safe_piece(drafts, "m", "confirmed — the app places it now.") == ""
    assert _safe_piece(drafts, "m", " Enjoy.") == ""  # held for good: the done event replaces it


async def test_a_streamed_request_keeps_the_real_error_status(client, new_user, genie):
    headers = await new_user()
    streamed = {**headers, "accept": "text/event-stream"}
    unknown = {"message": "hi", "conversation_id": "00000000-0000-0000-0000-000000000000"}
    r = await client.post("/api/genie/chat", headers=streamed, json=unknown)
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    genie.model.script = [say("Hi.")]
    first = await chat(client, headers, "hi")
    me = (await client.get("/api/me", headers=headers)).json()["id"]
    turn._running.add((uuid.UUID(me), uuid.UUID(first["conversation_id"])))
    try:
        body = {"message": "again", "conversation_id": first["conversation_id"]}
        busy = await client.post("/api/genie/chat", headers=streamed, json=body)
    finally:
        turn._running.clear()
    assert busy.status_code == 409 and busy.json()["error"]["code"] == "turn_in_progress"


async def placed_order(client, headers):
    lines = cart_for(OPEN_BLR[0]["price"])
    await fill(client, headers, lines)
    preview = (await client.post("/api/orders/preview", headers=headers)).json()
    r = await client.post(
        "/api/orders", headers=headers, json={"confirmation_id": preview["confirmation_id"]}
    )
    return r.json()["order"]["id"]


async def test_order_events_follow_the_clock_and_close_when_delivered(
    client, new_user, clock, monkeypatch
):
    headers = await new_user("nonveg")
    order_id = await placed_order(client, headers)

    async def tick(seconds):  # a second of waiting moves the order clock one step
        clock.advance(config.ORDER_STEP_SECONDS)

    monkeypatch.setattr(orders_api, "pause", tick)
    r = await client.get(f"/api/orders/{order_id}/events", headers=headers)
    assert [d["status"] for _, d in parse_sse(r.text)] == [
        "PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED",
    ]  # fmt: skip
    assert not orders_api._open  # the slot is given back when the stream ends


async def test_order_events_close_after_cancelled_and_hide_other_users(client, new_user):
    headers = await new_user("nonveg")
    order_id = await placed_order(client, headers)
    await client.post(f"/api/orders/{order_id}/cancel", headers=headers)
    r = await client.get(f"/api/orders/{order_id}/events", headers=headers)
    assert parse_sse(r.text) == [("status", {"status": "CANCELLED"})]
    me = (await client.get("/api/me", headers=headers)).json()["id"]
    orders_api._open[uuid.UUID(me)] = orders_api.STREAMS_PER_USER  # five already open
    try:
        crowded = await client.get(f"/api/orders/{order_id}/events", headers=headers)
    finally:
        orders_api._open.clear()
    assert crowded.status_code == 429
    stranger = await client.get(f"/api/orders/{order_id}/events", headers=await new_user())
    assert stranger.status_code == 404
    assert (await client.get(f"/api/orders/{order_id}/events")).status_code == 401


# --- tracing (T033; research R12, FR-014) -----------------------------------------------------


async def test_traced_inputs_never_hold_the_token(client, new_user, genie, monkeypatch):
    """Everything a tracer would be handed: chain, model and tool inputs, and run metadata."""
    from langchain_core.callbacks import AsyncCallbackHandler

    from twiggy.agent import graph

    seen: list[str] = []

    class Recorder(AsyncCallbackHandler):
        async def on_chain_start(self, serialized, inputs, **kw):
            seen.append(repr((inputs, kw.get("metadata"))))

        async def on_chat_model_start(self, serialized, messages, **kw):
            seen.append(repr((messages, kw.get("metadata"))))

        async def on_tool_start(self, serialized, input_str, **kw):
            seen.append(repr((input_str, kw.get("inputs"), kw.get("metadata"))))

    real = graph.run_config
    monkeypatch.setattr(graph, "run_config", lambda *a: {**real(*a), "callbacks": [Recorder()]})
    headers = await new_user()
    token = headers["Authorization"].removeprefix("Bearer ")
    genie.model.script = [call("view_cart"), say("Empty.")]
    answer = await chat(client, headers, "my cart?")
    traced = "\n".join(seen)
    assert "view_cart" in traced and answer["conversation_id"] in traced  # it did record
    assert "'is_eval': True" in traced and "'provider': 'primary'" in traced
    assert token not in traced


async def test_only_a_streamed_turn_asks_the_model_for_tokens(client, new_user, genie, monkeypatch):
    """A plain turn makes plain model calls, whose usage every provider reports (daily cost)."""
    from twiggy.agent import graph

    modes, real_build = [], graph.build

    def build(*args):
        agent = real_build(*args)
        real_astream = agent.astream

        def astream(state, config, stream_mode):
            modes.append(stream_mode)
            return real_astream(state, config, stream_mode=stream_mode)

        agent.astream = astream
        return agent

    monkeypatch.setattr(graph, "build", build)
    headers = await new_user()
    genie.model.script = [say("Hi.")]
    await chat(client, headers, "hi")
    genie.model.script = [say("Hi.")]
    await client.post(
        "/api/genie/chat",
        headers={**headers, "accept": "text/event-stream"},
        json={"message": "hi"},
    )
    assert modes == [["values"], ["values", "messages"]]


async def test_a_yes_still_places_while_genie_rests(client, new_user, genie, monkeypatch):
    headers = await new_user("nonveg")
    genie.model.script = [
        call("add_to_cart", {"dish_id": OPEN_BLR[0]["id"]}),
        call("preview_order"),
        say("Check it."),
    ]
    card = await chat(client, headers, "one please")
    monkeypatch.setattr(config, "GENIE_DAILY_CAP", 1)  # resting from now on
    placed = await chat(client, headers, "yes", conversation_id=card["conversation_id"])
    assert placed["outcome"] == "placed"  # placing spends no model tokens
    rested = await chat(client, headers, "anything else?", conversation_id=card["conversation_id"])
    assert rested["outcome"] == "limited" and rested["reply"] == limits.RESTING


async def test_a_limited_message_closes_the_open_preview(
    client, new_user, genie, monkeypatch, session
):
    headers = await new_user("nonveg")
    genie.model.script = [
        call("add_to_cart", {"dish_id": OPEN_BLR[0]["id"]}),
        call("preview_order"),
        say("Check it."),
    ]
    card = await chat(client, headers, "one please")
    monkeypatch.setattr(config, "GENIE_DAILY_CAP", 1)
    no = await chat(client, headers, "no, remove it", conversation_id=card["conversation_id"])
    assert no["outcome"] == "limited" and no["open_preview_id"] is None
    later = await chat(client, headers, "yes", conversation_id=card["conversation_id"])
    assert later["outcome"] == "limited"  # nothing open any more: not a place
    assert await order_count(session) == 0


async def test_a_call_with_no_usage_is_estimated_not_free(client, new_user, genie):
    from langchain_core.messages import AIMessage

    genie.model.script = [AIMessage(content="x" * 400)]  # no usage_metadata
    answer = await chat(client, await new_user(), "hi")
    assert answer["usage"]["output_tokens"] == 100 and answer["usage"]["input_tokens"] > 0
    assert answer["usage"]["cost_micro_usd"] > 0


async def test_cache_reads_cost_the_cache_price(client, new_user, genie):
    from langchain_core.messages import AIMessage

    usage = {
        "input_tokens": 1000,
        "output_tokens": 20,
        "total_tokens": 1020,
        "input_token_details": {"cache_read": 800},
    }
    genie.model.script = [AIMessage(content="Hello.", usage_metadata=usage)]
    answer = await chat(client, await new_user(), "hi")
    # 200 x 0.15 + 800 x 0.03 + 20 x 0.60 per million: 30 + 24 + 12 micro-USD
    assert answer["usage"]["cache_read_tokens"] == 800
    assert answer["usage"]["cost_micro_usd"] == 66


def test_cache_reads_are_never_more_than_the_input():
    provider = llm.Provider("primary", "m", None, 150_000, 600_000, 30_000)
    assert llm.cost_micro_usd(provider, 1000, 0, cached=5000) == 30  # all 1000 at the cache price
    assert llm.cost_micro_usd(provider, 1000, 0, cached=-5) == 150  # nonsense counts as none


async def test_the_minute_limit_meets_every_kind_of_turn(client, new_user, genie, monkeypatch):
    monkeypatch.setattr(config, "GENIE_TURNS_PER_MINUTE", 2)
    headers = await new_user()
    genie.model.script = [say("Hi.")]
    first = await chat(client, headers, "hi")
    stale = await chat(client, headers, confirm="cnf_x", conversation_id=first["conversation_id"])
    assert stale["outcome"] == "confirm_refused"
    flood = await chat(client, headers, confirm="cnf_x", conversation_id=first["conversation_id"])
    assert flood["outcome"] == "limited" and flood["reply"] == limits.MINUTE


async def test_an_order_stream_ends_cleanly_if_the_order_goes(
    client, new_user, monkeypatch, session
):
    from twiggy.models import User

    headers = await new_user("nonveg")
    order_id = await placed_order(client, headers)

    async def gone(seconds):
        await session.execute(delete(User))
        await session.commit()

    monkeypatch.setattr(orders_api, "pause", gone)
    r = await client.get(f"/api/orders/{order_id}/events", headers=headers)
    events = parse_sse(r.text)
    assert events[0] == ("status", {"status": "PLACED"})
    assert events[-1][0] == "error" and events[-1][1]["error"]["code"] == "not_found"
    assert not orders_api._open


async def test_a_limited_yes_leaves_the_preview_open(client, new_user, genie, monkeypatch):
    headers = await new_user("nonveg")
    genie.model.script = [
        call("add_to_cart", {"dish_id": OPEN_BLR[0]["id"]}),
        call("preview_order"),
        say("Check it."),
    ]
    card = await chat(client, headers, "one please")
    assert card["open_preview_id"] == card["preview"]["confirmation_id"]
    monkeypatch.setattr(config, "GENIE_TURNS_PER_MINUTE", 1)
    limited = await chat(client, headers, "yes", conversation_id=card["conversation_id"])
    assert limited["outcome"] == "limited" and limited["open_preview_id"] == card["open_preview_id"]


def test_a_fallback_without_prices_costs_what_the_primary_costs(monkeypatch):
    import importlib

    monkeypatch.setenv("GENIE_PRICE_IN_USD_PER_M", "0.20")
    monkeypatch.setenv("GENIE_PRICE_OUT_USD_PER_M", "0.80")
    monkeypatch.delenv("GENIE_FALLBACK_PRICE_IN_USD_PER_M", raising=False)
    monkeypatch.setenv("GENIE_FALLBACK_PRICE_OUT_USD_PER_M", "")
    try:
        importlib.reload(config)
        assert (config.GENIE_FALLBACK_PRICE_IN, config.GENIE_FALLBACK_PRICE_OUT) == (
            200_000,
            800_000,
        )
        monkeypatch.setenv("GENIE_FALLBACK_PRICE_IN_USD_PER_M", "0.05")
        importlib.reload(config)
        assert config.GENIE_FALLBACK_PRICE_IN == 50_000  # its own price when set
    finally:
        monkeypatch.undo()
        importlib.reload(config)


async def test_a_provider_that_refuses_parallel_tool_calls_is_asked_without_it(
    client, new_user, genie, monkeypatch
):
    from tests.fake_model import FakeModel

    class Picky(FakeModel):
        hint: bool = False

        def bind_tools(self, tools, **kwargs):
            self.hint = "parallel_tool_calls" in kwargs
            return super().bind_tools(tools, **kwargs)

        async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
            if self.hint:
                request = httpx.Request("POST", "http://model.test/v1/chat/completions")
                raise openai.BadRequestError(
                    "Unsupported parameter: parallel_tool_calls",
                    response=httpx.Response(400, request=request),
                    body=None,
                )
            return await super()._agenerate(messages, stop, run_manager, **kwargs)

    picky = Picky()
    picky.script = [say("Hello.")]
    options = [llm.Provider("primary", "picky", picky, 150_000, 600_000, 150_000)]
    monkeypatch.setattr(llm, "providers", lambda: options)  # after the genie fixture's own
    answer = await chat(client, await new_user(), "hi")
    assert answer["outcome"] == "answered" and answer["reply"] == "Hello."


async def test_another_bad_request_still_fails_the_turn(client, new_user, genie):
    genie.model.script = [api_error(openai.BadRequestError, 400)]
    answer = await chat(client, await new_user(), "hi")
    assert answer["outcome"] == "failed"
