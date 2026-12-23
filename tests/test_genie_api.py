"""The chat API Spec 004 drives: shape, auth, failures, limits (specs/003-genie-agent, Story 6)."""

import logging
from datetime import UTC, datetime

import httpx
import openai

from tests.fake_model import call, say
from tests.test_genie_turns import chat
from tests.test_orders import OPEN_BLR, order_count
from twiggy import config, limits
from twiggy.agent import llm

REAL_PROVIDERS = llm.providers  # kept before the genie fixture swaps in the scripted model

ANSWER_KEYS = {
    "conversation_id", "turn_id", "outcome", "reply", "preview", "order", "tool_calls", "usage",
    "provider", "model", "latency_ms",
}  # fmt: skip


def api_error(kind, status):
    request = httpx.Request("POST", "http://model.test/v1/chat/completions")
    return kind("model error", response=httpx.Response(status, request=request), body=None)


async def test_the_answer_has_the_contract_shape(client, new_user, genie):
    genie.model.script = [say("Hello.")]
    answer = await chat(client, await new_user(), "hi")
    assert set(answer) == ANSWER_KEYS
    assert set(answer["usage"]) == {"input_tokens", "output_tokens", "cost_micro_usd"}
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
    assert no["outcome"] == "limited"
    later = await chat(client, headers, "yes", conversation_id=card["conversation_id"])
    assert later["outcome"] == "limited"  # nothing open any more: not a place
    assert await order_count(session) == 0


async def test_a_call_with_no_usage_is_estimated_not_free(client, new_user, genie):
    from langchain_core.messages import AIMessage

    genie.model.script = [AIMessage(content="x" * 400)]  # no usage_metadata
    answer = await chat(client, await new_user(), "hi")
    assert answer["usage"]["output_tokens"] == 100 and answer["usage"]["input_tokens"] > 0
    assert answer["usage"]["cost_micro_usd"] > 0


async def test_the_minute_limit_meets_every_kind_of_turn(client, new_user, genie, monkeypatch):
    monkeypatch.setattr(config, "GENIE_TURNS_PER_MINUTE", 2)
    headers = await new_user()
    genie.model.script = [say("Hi.")]
    first = await chat(client, headers, "hi")
    stale = await chat(client, headers, confirm="cnf_x", conversation_id=first["conversation_id"])
    assert stale["outcome"] == "confirm_refused"
    flood = await chat(client, headers, confirm="cnf_x", conversation_id=first["conversation_id"])
    assert flood["outcome"] == "limited" and flood["reply"] == limits.MINUTE
