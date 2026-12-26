"""The agent loop as an explicit LangGraph graph: model, tools, back to the model (research R1).

START -> model --(tool call?)--> tools -> model ... --(plain answer)--> END
"""

import json
import logging
import re
from collections import Counter

from langchain_core.messages import BaseMessage, HumanMessage
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from twiggy import config
from twiggy.agent import llm, mcp_tools

log = logging.getLogger("uvicorn.twiggy")

# Tool-call markup some models write as text instead of a real call: DeepSeek's DSML tags
# (seen live in cases 14 and 35), <tool_call>, <function_call>, <|tool_calls_begin|>, Mistral's
# [TOOL_CALLS], Llama's <|python_tag|>, Kimi's functions.name:0, and a JSON tool-call object with
# its keys in either order. A reply holding any of it never reaches the user.
TOOL_MARKUP = re.compile(
    r"<\s*[|｜]?\s*(dsml|tool[_▁ ]?calls?|function[_▁ ]?calls?|python_tag)\b"
    r"|<function="
    r"|\[TOOL_CALLS\]"
    r"|\bfunctions\.\w+:\d+"
    r'|"tool_calls"\s*:'
    r'|\{\s*"(name|function)"\s*:\s*"[^"]*"\s*,\s*"(arguments|parameters|args)"\s*:'
    r'|\{\s*"(arguments|parameters|args)"\s*:\s*\{[^{}]*\}\s*,\s*"(name|function)"\s*:',
    re.IGNORECASE,
)


def has_tool_markup(text: str) -> bool:
    return bool(TOOL_MARKUP.search(text))


# A backstop only: each tool call is a model step and a tools step, plus a step to answer.
RECURSION_LIMIT = 2 * config.GENIE_MAX_TOOL_CALLS + 2


def run_config(conversation_id, is_eval: bool) -> dict:
    """The run's settings. Tracing (LangSmith) is off unless LANGSMITH_TRACING and
    LANGSMITH_API_KEY are set; LangChain reads them itself (research R12). The metadata names
    the conversation, never the user's token, which lives only in the MCP client's headers."""
    return {
        "recursion_limit": RECURSION_LIMIT,
        "run_name": "genie_turn",
        "metadata": {"conversation_id": str(conversation_id), "is_eval": is_eval},
    }


REPEATS = 3  # the same tool call this many times in one turn: the next model call gets no tools


def repeating(messages: list[BaseMessage]) -> bool:
    """Has one read (same name, same arguments) been made REPEATS times this turn with no
    change in between? The same rule as the reuse cache in mcp_tools.model_tools."""
    start = max((i for i, m in enumerate(messages) if isinstance(m, HumanMessage)), default=0)
    calls = Counter()
    for m in messages[start:]:
        for c in getattr(m, "tool_calls", None) or []:
            if c["name"] in mcp_tools.READ_ONLY:
                calls[c["name"], json.dumps(c["args"], sort_keys=True)] += 1
            else:
                calls.clear()  # the cart or an order may have changed: reading again is fair
    return max(calls.values(), default=0) >= REPEATS


class ToolLimit(Exception):
    """The model asked for one tool call more than a turn allows (FR-012)."""


class Stuck(ToolLimit):
    """The forced answer failed: an error, or a tool call when none was allowed."""


class BadAnswer(Exception):
    """The model's answer was tool-call markup written as text, not words for the user."""


def checked(message):
    """The model's answer, unless it is tool-call markup in its text (then BadAnswer)."""
    content = message.content
    text = content if isinstance(content, str) else message.text
    if not message.tool_calls and has_tool_markup(text):
        log.warning("genie answer was tool-call markup; replaced by the fixed reply")
        raise BadAnswer
    return message


def build(tools: list, meter: llm.Meter):
    async def model(state: MessagesState) -> dict:
        if repeating(state["messages"]):  # then answer with what it has, in words
            try:
                message = checked(
                    await llm.invoke(state["messages"], tools, meter, answer_only=True)
                )
            except Exception as error:  # any failure ends the turn with a fixed reply
                raise Stuck from error
            if message.tool_calls:
                raise Stuck
            return {"messages": [message]}
        message = checked(await llm.invoke(state["messages"], tools, meter))
        if message.tool_calls:
            if meter.tool_calls == config.GENIE_MAX_TOOL_CALLS:
                raise ToolLimit  # the 9th call never runs
            meter.tool_calls += 1
        return {"messages": [message]}

    graph = StateGraph(MessagesState)
    graph.add_node("model", model)
    # handle_tool_errors: a bad call becomes a message the model can read, not a crash
    graph.add_node("tools", ToolNode(tools, handle_tool_errors=True))
    graph.add_edge(START, "model")
    graph.add_conditional_edges("model", tools_condition)  # to "tools", or END
    graph.add_edge("tools", "model")
    return graph.compile()
