"""The chat API Spec 004 drives: shape, auth, failures, limits (specs/003-genie-agent, Story 6)."""

import logging

import httpx
import openai

from tests.fake_model import say
from tests.test_genie_turns import chat
from twiggy import config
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
