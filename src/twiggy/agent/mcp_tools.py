"""Genie's tools: the service's own /mcp, over HTTP, as the user (research R2, R3).

Genie gets no shortcut to the service: each turn opens one MCP client with the user's own bearer
token, so every call passes the same authentication and user scoping as an outside client.
`langchain-mcp-adapters` is not used: it does not work with mcp 2.x (research R2).
"""

import json
import re
from contextlib import asynccontextmanager

import httpx2
from langchain_core.tools import StructuredTool
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from twiggy import config
from twiggy.agent import confirm

HIDDEN = {"place_order"}  # only code places an order, never the model (FR-003, FR-005)
# Tools that only read: the same call again in one turn returns the earlier result without
# calling /mcp. Any other tool may change the cart or an order, so it forgets those results.
READ_ONLY = {"search_restaurants", "get_menu", "view_cart", "track_order", "list_orders"}
# The same search again in one turn gets its earlier result with this note: on the live link
# the model sometimes repeated a search instead of choosing, until the repeat guard ended the
# turn with a fixed reply (results 2026-12-26_af4c92f, hi-limit and case 7).
SEARCHES = {"search_restaurants", "get_menu"}
SEARCHED_ALREADY = (
    "You already ran this search; its results are below. Choose from them, applying any price "
    "or diet limit the user gave, instead of running the same search again."
)
# Added only when the repeated search had neither: live, "North Indian" in answer to Genie's
# own question was followed by the same city-only search three times (26 Dec 2026).
NAME_IT = " If the user named a cuisine or dish, search again with it (cuisine or q)."

# FR-010b: cancel_order runs only when the user's own latest message asks to cancel the order,
# so text inside a tool result cannot cancel one. One cancel_order call a turn, and never
# when "cancel" is negated ("don't cancel", "cancel mat karo"); "cancel the extra raita" or
# "cancel this paneer roll" is about the cart, not the order. A miss only means the user asks
# again. The patterns read the whole message after confirm.normalise (Spec 005 research R2):
# lowercase, no punctuation, so "don't" is "don t" and "kardo" is "kar do"; only the negation
# check goes sentence by sentence, as it did before.
# ponytail: a word list.
ASKS_TO_CANCEL = re.compile(
    r"^cancel$"
    r"|\bcancel\s+(?:(?:the|my|this|that)\s+)?(?:last\s+)?order\b(?!\s+(?:of|for)\b)"
    r"|\bcancel\s+(?:it|this|that)(?:\s+(?:please|now))?$"
    # Hinglish puts the object first, so only "order" (with "mera", "please", "ko", "na" and
    # the like) may surround it: "raita cancel kar do" is about the cart
    r"|^(?:(?:mera|meri|my|please|plz|ye|yeh)\s+)*(?:order\s+(?:ko\s+)?)?cancel\s+kar(?:o|\s+do)"
    r"(?:\s+(?:na|please|plz|jaldi))*$"
    r"|\bstop\s+the\s+order\b|\bdo(?:n\s?t|\s+not)\s+send\s+it$|\border\s+mat\s+bhejo\b|^mat\s+bhejo$"
)
NEGATED = re.compile(  # a negation before "cancel" in the sentence, or "cancel mat"
    r"\b(?:don\s?t|do\s+not|didn\s?t|did\s+not|never|not)\b.*?\b(?:cancel|stop)\b"
    r"|\bcancel\s+(?:\w+\s+)?(?:mat|nahi|nahin)\b"
)
ASKS_ABOUT = re.compile(  # a question about cancelling, or a complaint, anywhere in the message
    r"\b(?:how|why|what|when|did\s+you|should|can\s+i|could\s+i|may\s+i|is\s+it|button)\b", re.I
)
CANCEL_NOT_REQUESTED = {
    "error": {
        "code": "cancel_not_requested",
        "message": "Orders are cancelled only when the user's latest message asks to cancel.",
    }
}


def asks_to_cancel(text: str) -> bool:
    words = confirm.normalise(text)
    sentences = [confirm.normalise(part) for part in re.split(r"[.!?]+", text)]
    if ASKS_ABOUT.search(words) or any(map(NEGATED.search, sentences)):
        return False
    return bool(ASKS_TO_CANCEL.search(words))


def without_descriptions(data):
    """Restaurant descriptions are the only dataset text carrying instructions
    (docs/dataset-notes.md), and Genie needs none of it: the model never sees them (FR-010)."""
    if isinstance(data, dict):
        return {k: without_descriptions(v) for k, v in data.items() if k != "description"}
    if isinstance(data, list):
        return [without_descriptions(v) for v in data]
    return data


def http_client(token: str) -> httpx2.AsyncClient:
    """Replaced in tests by a client on the in-process app (no port needed)."""
    return httpx2.AsyncClient(headers={"authorization": f"Bearer {token}"}, timeout=30)


@asynccontextmanager
async def session(token: str):
    async with (
        http_client(token) as http,
        streamable_http_client(config.GENIE_MCP_URL, http_client=http) as (read, write, *_),
        ClientSession(read, write) as mcp,
    ):
        await mcp.initialize()
        yield mcp


async def call(mcp: ClientSession, name: str, args: dict) -> dict:
    """A tool's structured result, or {"error": {"code", "message"}}."""
    result = await mcp.call_tool(name, args)
    if result.structured_content is not None:
        return result.structured_content  # a success, or our refusal with its code
    text = result.content[0].text if result.content else "invalid input"
    return {"error": {"code": "invalid_input", "message": text}}  # rejected by the input schema


async def model_tools(mcp: ClientSession, user_text: str) -> list[StructuredTool]:
    """Every tool except place_order, as LangChain tools whose schema is the tool's own.
    `user_text` is the user's latest message, the only thing that can ask for a cancel."""

    cancels = [asks_to_cancel(user_text)]  # one cancel_order call a turn, whatever its result
    reads = {}  # (name, arguments) -> result, for READ_ONLY calls since the last change
    asked = {}  # (name, arguments) -> how many times the model called it, for the same span

    def wrap(tool) -> StructuredTool:
        async def run(**kwargs) -> str:
            if tool.name in READ_ONLY:
                key = (tool.name, json.dumps(kwargs, sort_keys=True))
                asked[key] = asked.get(key, 0) + 1
                if key in reads and tool.name in SEARCHES:
                    # Only on the second identical call: after the third, graph.REPEATS takes the
                    # tools away, and a hint to search again would end in the STUCK reply. Only
                    # with no cuisine and no q (the live loop); get_menu has no cuisine field.
                    named = kwargs.get("cuisine") or kwargs.get("q")
                    hint = tool.name == "search_restaurants" and not named and asked[key] == 2
                    note = SEARCHED_ALREADY + (NAME_IT if hint else "")
                    return json.dumps({"already_searched": note, "result": json.loads(reads[key])})
                if key not in reads:
                    reads[key] = json.dumps(
                        without_descriptions(await call(mcp, tool.name, kwargs))
                    )
                return reads[key]
            reads.clear()  # the cart or an order may change: earlier reads may be stale
            asked.clear()
            if tool.name != "cancel_order":
                return json.dumps(without_descriptions(await call(mcp, tool.name, kwargs)))
            if not cancels[0]:
                return json.dumps(CANCEL_NOT_REQUESTED)  # /mcp is not called
            cancels[0] = False  # spent by the call, even one that fails: the user asks again
            return json.dumps(without_descriptions(await call(mcp, tool.name, kwargs)))

        return StructuredTool.from_function(
            coroutine=run,
            name=tool.name,
            description=tool.description,
            args_schema=tool.input_schema,
        )

    return [wrap(t) for t in (await mcp.list_tools()).tools if t.name not in HIDDEN]


async def place(token: str, confirmation_id: str) -> dict:
    """Placing is code's job, after the yes check (FR-005); the model never has this tool."""
    async with session(token) as mcp:
        return await call(mcp, "place_order", {"confirmation_id": confirmation_id})


async def preview(token: str) -> dict:
    """A fresh preview of the same cart, when the open one expired or the cart changed."""
    async with session(token) as mcp:
        return await call(mcp, "preview_order", {})
