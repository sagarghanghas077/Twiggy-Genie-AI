"""Genie turns with the scripted model, through the real /mcp (specs/003-genie-agent)."""

import json
import uuid

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from sqlalchemy import delete

from tests.fake_model import HANG, call, say
from tests.test_orders import OPEN_BLR
from twiggy import config
from twiggy.agent import llm, turn
from twiggy.models import Conversation, Turn, User


async def chat(client, headers, message=None, confirm=None, conversation_id=None):
    body = {"message": message} if message is not None else {"confirm": confirm}
    if conversation_id:
        body["conversation_id"] = conversation_id
    r = await client.post("/api/genie/chat", headers=headers, json=body)
    assert r.status_code == 200, r.text
    return r.json()


async def test_a_scripted_turn_runs_through_mcp(client, new_user, genie):
    headers = await new_user()
    genie.model.script = [call("search_restaurants", {"q": "dosa", "limit": 1}), say("Found one.")]
    answer = await chat(client, headers, "find me a dosa")
    assert answer["outcome"] == "answered" and answer["reply"] == "Found one."
    assert answer["tool_calls"] == [
        {"name": "search_restaurants", "args": {"q": "dosa", "limit": 1}, "ok": True, "code": None}
    ]
    assert "place_order" not in genie.model.offered and "list_orders" in genie.model.offered
    assert answer["usage"] == {"input_tokens": 2000, "output_tokens": 40, "cost_micro_usd": 324}
    assert answer["provider"] == "primary" and answer["model"] == "fake-primary"


# --- review fixes: Confirm without the yes check, stopped turns -------------------------------


async def test_confirm_with_no_open_preview_is_refused_not_a_crash(client, new_user, genie):
    answer = await chat(client, await new_user(), confirm="cnf_nothing_open")
    assert answer["outcome"] == "confirm_refused" and answer["order"] is None
    assert genie.model.calls == 0


async def test_a_failed_turn_opens_no_preview_and_says_the_cart_changed(
    client, new_user, genie, session
):
    headers = await new_user("nonveg")
    dish = OPEN_BLR[0]["id"]
    genie.model.script = [
        call("add_to_cart", {"dish_id": dish}),
        call("preview_order"),
        RuntimeError("model down"),
    ]
    answer = await chat(client, headers, "one please")
    assert answer["outcome"] == "failed" and answer["preview"] is None
    assert "cart did change" in answer["reply"]
    row = await session.get(Conversation, answer["conversation_id"])
    assert row.open_preview_id is None
    # the next turn's model sees the finished tool rounds, so it knows the dish is in the cart
    genie.model.script = [say("It is in your cart.")]
    await chat(client, headers, "what now?", conversation_id=answer["conversation_id"])
    assert any(getattr(m, "tool_call_id", None) for m in genie.model.seen)


async def test_a_refused_confirm_keeps_the_open_preview(client, new_user, genie, session):
    headers = await new_user("nonveg")
    genie.model.script = [
        call("add_to_cart", {"dish_id": OPEN_BLR[0]["id"]}),
        call("preview_order"),
        say("Check the card."),
    ]
    answer = await chat(client, headers, "one please")
    open_id = answer["preview"]["confirmation_id"]
    stale = await chat(
        client, headers, confirm="cnf_old", conversation_id=answer["conversation_id"]
    )
    assert stale["outcome"] == "confirm_refused"
    row = await session.get(Conversation, answer["conversation_id"])
    assert (row.open_preview_id, row.open_preview_stage) == (open_id, "first")


async def test_an_unreadable_tool_call_fails_the_turn_and_leaves_no_orphan(client, new_user, genie):
    headers = await new_user()
    bad = AIMessage(
        content="",
        invalid_tool_calls=[{"name": "view_cart", "args": "{oops", "id": "x1", "error": None}],
    )
    genie.model.script = [bad]
    answer = await chat(client, headers, "my cart?")
    assert answer["outcome"] == "failed"
    genie.model.script = [say("Fine.")]
    again = await chat(client, headers, "hi", conversation_id=answer["conversation_id"])
    assert again["outcome"] == "answered"
    assert not any(getattr(m, "tool_calls", None) for m in genie.model.seen)


def test_providers_need_url_key_and_model(monkeypatch):
    monkeypatch.setattr(config, "GENIE_API_KEY", "k")
    monkeypatch.setattr(config, "GENIE_MODEL", "")
    assert llm.providers() == []
    monkeypatch.setattr(config, "GENIE_MODEL", "m")
    monkeypatch.setattr(config, "GENIE_FALLBACK_API_KEY", "f")  # no URL or model: no fallback
    assert [p.name for p in llm.providers()] == ["primary"]
    monkeypatch.setattr(config, "GENIE_FALLBACK_BASE_URL", "http://fallback/v1")
    monkeypatch.setattr(config, "GENIE_FALLBACK_MODEL", "fm")
    assert [p.name for p in llm.providers()] == ["primary", "fallback"]


async def test_no_configured_model_is_503(client, new_user, monkeypatch):
    monkeypatch.setattr(config, "GENIE_API_KEY", "")
    r = await client.post("/api/genie/chat", headers=await new_user(), json={"message": "hi"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "genie_unavailable"


async def test_eight_tool_calls_and_an_answer_fit_but_nine_stop(client, new_user, genie):
    headers = await new_user()
    genie.model.script = [call("view_cart") for _ in range(8)] + [say("All done.")]
    answer = await chat(client, headers, "check my cart a lot")
    assert answer["outcome"] == "answered" and len(answer["tool_calls"]) == 8
    genie.model.script = [call("view_cart") for _ in range(10)]
    answer = await chat(client, headers, "again")
    assert answer["outcome"] == "tool_limit" and len(answer["tool_calls"]) == 8


async def test_after_a_failover_the_turn_stays_on_the_fallback(client, new_user, genie):
    genie.use_fallback()
    genie.model.script = [TimeoutError()]
    genie.fallback.script = [call("view_cart"), say("Your cart is empty.")]
    answer = await chat(client, await new_user(), "my cart?")
    assert answer["outcome"] == "answered" and answer["provider"] == "fallback"
    assert genie.model.calls == 1 and genie.fallback.calls == 2


async def test_older_turns_are_replayed_as_words_only(client, new_user, genie):
    headers = await new_user()
    genie.model.script = [call("view_cart"), say("Empty.")]
    first = await chat(client, headers, "cart?")
    for text in ("thanks", "ok then"):
        genie.model.script = [say("Sure.")]
        await chat(client, headers, text, conversation_id=first["conversation_id"])
    genie.model.script = [say("Hi.")]
    await chat(client, headers, "hello", conversation_id=first["conversation_id"])
    assert "cart?" in [m.content for m in genie.model.seen]
    assert not any(isinstance(m, ToolMessage) for m in genie.model.seen)


def test_a_cut_off_cart_call_counts_as_a_possible_change():
    cut = [HumanMessage("add it"), call("add_to_cart", {"dish_id": "D0001"})]
    [(name, _, result)] = turn.tool_events(cut)
    assert name == "add_to_cart" and result["error"]["code"] == "not_finished"
    closed = turn._close_open_calls(cut)
    assert (
        isinstance(closed[-1], ToolMessage)
        and closed[-1].tool_call_id == cut[1].tool_calls[0]["id"]
    )


async def test_spend_survives_deleting_the_user(client, new_user, genie, session):
    genie.model.script = [say("Hi.")]
    answer = await chat(client, await new_user(), "hi")
    await session.execute(delete(User))
    await session.commit()
    row = await session.get(Turn, answer["turn_id"])
    assert row.user_id is None and row.cost_micro_usd == answer["usage"]["cost_micro_usd"] > 0


async def test_a_second_turn_on_a_busy_conversation_is_refused(client, new_user, genie):
    headers = await new_user()
    genie.model.script = [say("Hi.")]
    first = await chat(client, headers, "hi")
    turn._running.add(uuid.UUID(first["conversation_id"]))
    try:
        r = await client.post(
            "/api/genie/chat",
            headers=headers,
            json={"message": "again", "conversation_id": first["conversation_id"]},
        )
    finally:
        turn._running.clear()
    assert r.status_code == 409 and r.json()["error"]["code"] == "turn_in_progress"


async def test_a_turn_whose_conversation_vanished_is_still_recorded(
    client, new_user, genie, session, monkeypatch
):
    headers = await new_user()

    async def vanish(*args):
        await session.execute(delete(Conversation))
        await session.commit()
        return turn.Result("answered", "Hi.")

    monkeypatch.setattr(turn, "run_graph", vanish)
    answer = await chat(client, headers, "hi")
    row = await session.get(Turn, answer["turn_id"])
    assert row is not None and row.conversation_id is None


async def test_nul_is_refused_in_the_message_and_stripped_from_tool_text(
    client, new_user, genie, session
):
    headers = await new_user()
    r = await client.post("/api/genie/chat", headers=headers, json={"message": "hi\u0000"})
    assert r.status_code == 422
    genie.model.script = [call("search_restaurants", {"q": "a\u0000b"}), say("Done\u0000.")]
    answer = await chat(client, headers, "hi")
    row = await session.get(Turn, answer["turn_id"])
    assert row.reply == "Done." and "\u0000" not in json.dumps(row.messages)


async def test_a_slow_primary_leaves_time_for_the_fallback(client, new_user, genie, monkeypatch):
    monkeypatch.setattr(config, "GENIE_TURN_SECONDS", 3)
    monkeypatch.setattr(llm, "PRIMARY_SECONDS", 2)
    monkeypatch.setattr(llm, "FALLBACK_RESERVE", 1)
    genie.use_fallback()
    genie.model.script = [HANG]
    genie.fallback.script = [say("From the fallback.")]
    answer = await chat(client, await new_user(), "hi")
    assert answer["outcome"] == "answered" and answer["provider"] == "fallback"
