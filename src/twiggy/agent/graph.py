"""The agent loop as an explicit LangGraph graph: model, tools, back to the model (research R1).

START -> model --(tool call?)--> tools -> model ... --(plain answer)--> END
"""

from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from twiggy import config
from twiggy.agent import llm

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


class ToolLimit(Exception):
    """The model asked for one tool call more than a turn allows (FR-012)."""


def build(tools: list, meter: llm.Meter):
    async def model(state: MessagesState) -> dict:
        message = await llm.invoke(state["messages"], tools, meter)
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
