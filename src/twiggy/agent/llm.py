"""The language model: Doubleword first, one optional fallback (research R4, R5, R6)."""

import asyncio
import logging
from dataclasses import dataclass
from functools import cache

import openai
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_openai import ChatOpenAI

from twiggy import config

log = logging.getLogger("uvicorn.twiggy")

# The primary gets at most this long per call, and never the last FALLBACK_RESERVE seconds of
# the turn, so a configured fallback always has time inside the 30-second turn.
PRIMARY_SECONDS = 15
FALLBACK_RESERVE = 10


@dataclass
class Provider:
    name: str  # "primary" or "fallback"
    model: str
    chat: BaseChatModel
    price_in: int  # micro-USD per million tokens
    price_out: int
    price_cache: int  # for input tokens read from the provider's cache


@dataclass
class Meter:
    """What one turn used: tokens, cost and who answered."""

    deadline: float  # loop time when the turn must end
    provider: str | None = None
    model: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0  # part of input_tokens
    cost_micro_usd: int = 0
    tool_calls: int = 0


@cache
def _chat(base_url: str, api_key: str, model: str) -> ChatOpenAI:
    # max_retries=0: a retry is the fallback's job; our own timeout (R4) bounds each call
    return ChatOpenAI(
        base_url=base_url,
        api_key=api_key,
        model=model,
        temperature=0,
        max_retries=0,
        stream_usage=True,
    )


def providers() -> list[Provider]:
    """Primary, then the fallback; each only when its base URL, key and model are all set.

    Empty means Genie is off. Replaced in tests by a scripted model.
    """
    out = []
    if config.GENIE_BASE_URL and config.GENIE_API_KEY and config.GENIE_MODEL:
        chat = _chat(config.GENIE_BASE_URL, config.GENIE_API_KEY, config.GENIE_MODEL)
        out.append(
            Provider(
                "primary",
                config.GENIE_MODEL,
                chat,
                config.GENIE_PRICE_IN,
                config.GENIE_PRICE_OUT,
                config.GENIE_PRICE_CACHE,
            )
        )
    if out and all(
        (config.GENIE_FALLBACK_BASE_URL, config.GENIE_FALLBACK_API_KEY, config.GENIE_FALLBACK_MODEL)
    ):
        chat = _chat(
            config.GENIE_FALLBACK_BASE_URL,
            config.GENIE_FALLBACK_API_KEY,
            config.GENIE_FALLBACK_MODEL,
        )
        out.append(
            Provider(
                "fallback",
                config.GENIE_FALLBACK_MODEL,
                chat,
                config.GENIE_FALLBACK_PRICE_IN,
                config.GENIE_FALLBACK_PRICE_OUT,
                config.GENIE_FALLBACK_PRICE_IN,  # ponytail: no cache price for the fallback
            )
        )
    return out


def cost_micro_usd(
    provider: Provider, input_tokens: int, output_tokens: int, cached: int = 0
) -> int:
    """Rounded up, in integers only (constitution V). `cached` is the part of input read from
    the provider's cache, at its lower price."""
    cached = min(max(cached, 0), input_tokens)
    total = (
        (input_tokens - cached) * provider.price_in
        + cached * provider.price_cache
        + output_tokens * provider.price_out
    )
    return -(-total // 1_000_000)


def _worth_falling_back(error: BaseException) -> bool:
    """Only 429, 503 or our timeout (FR-013a); any other error fails the turn."""
    if isinstance(error, (openai.RateLimitError, TimeoutError)):
        return True
    return isinstance(error, openai.InternalServerError) and error.status_code == 503


def _has_text(message: AIMessage) -> bool:
    return bool(message.content if isinstance(message.content, str) else message.text)


async def _ask(
    provider: Provider, messages: list[BaseMessage], tools: list, answer_only: bool = False
) -> AIMessage:
    """One model call asking for one tool call at a time. A provider that refuses the
    parallel_tool_calls argument is asked again without it; the cut in invoke() still keeps one.
    `answer_only`: the tools stay bound (the history holds tool calls) but none may be called."""
    run = {"metadata": {"provider": provider.name}}
    if answer_only:
        return await provider.chat.bind_tools(tools, tool_choice="none").ainvoke(messages, run)
    try:
        bound = provider.chat.bind_tools(tools, parallel_tool_calls=False)
        return await bound.ainvoke(messages, run)
    except openai.BadRequestError as error:
        if "parallel_tool_calls" not in str(error):
            raise
        return await provider.chat.bind_tools(tools).ainvoke(messages, run)


async def invoke(
    messages: list[BaseMessage], tools: list, meter: Meter, answer_only: bool = False
) -> AIMessage:
    options = providers()
    if meter.provider == "fallback":  # once the primary failed this turn, do not wait on it again
        options = options[1:]
    loop = asyncio.get_running_loop()
    for i, provider in enumerate(options):
        last = i == len(options) - 1
        remaining = meter.deadline - loop.time()
        try:
            budget = remaining if last else min(PRIMARY_SECONDS, remaining - FALLBACK_RESERVE)
            async with asyncio.timeout(budget):  # zero or less times out at once
                message = await _ask(provider, messages, tools, answer_only)
        except Exception as error:
            if last or not _worth_falling_back(error):
                raise
            continue
        usage = message.usage_metadata
        cached = 0
        if usage:
            tokens_in, tokens_out = usage["input_tokens"], usage["output_tokens"]
            cached = (usage.get("input_token_details") or {}).get("cache_read") or 0
        else:  # no usage reported (some providers when streaming): never count a call as free
            # ponytail: about 4 characters a token; under-counts tool schemas. Fine as a floor
            # that keeps the daily cap moving; the warning says to check the provider.
            log.warning("model %s sent no token usage; estimating", provider.name)
            tokens_in = -(-sum(len(str(m.content)) for m in messages) // 4)
            written = str(message.content) + (str(message.tool_calls) if message.tool_calls else "")
            tokens_out = -(-len(written) // 4)
        meter.input_tokens += tokens_in
        meter.output_tokens += tokens_out
        meter.cache_read_tokens += min(cached, tokens_in)
        meter.cost_micro_usd += cost_micro_usd(provider, tokens_in, tokens_out, cached)
        if meter.provider != "fallback":  # a turn the fallback helped is a fallback turn
            meter.provider = provider.name
        meter.model = provider.model
        # One tool call per step keeps "8 tool calls a turn" exact even if a provider ignores
        # parallel_tool_calls=False or refused it.
        # Calls with unreadable arguments are dropped, and so is the
        # raw copy in additional_kwargs: a call kept without its result would be replayed next
        # turn and make the provider refuse the whole conversation.
        if message.invalid_tool_calls and not message.tool_calls and not _has_text(message):
            raise ValueError("the model sent only a tool call it could not write")
        message.tool_calls = message.tool_calls[:1]
        message.invalid_tool_calls = []
        message.additional_kwargs.pop("tool_calls", None)
        return message
    raise RuntimeError("no language model is configured")
