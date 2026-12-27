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

from twiggy import config, rules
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
    r"|\bcancel\s+(?:(?:both|all)\s+(?:of\s+)?)?(?:(?:my|the|these|those)\s+)?(?:two\s+)?"
    r"orders\b(?!\s+(?:of|for)\b)"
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
ONE_CANCEL_A_TURN = {  # the same code: only the message differs
    "error": {
        "code": "cancel_not_requested",
        "message": "One order is cancelled a turn. Tell the user which order was cancelled and "
        "ask them to ask again to cancel the other.",
    }
}
CANCEL_FAILED_THIS_TURN = {
    "error": {
        "code": "cancel_not_requested",
        "message": "One cancel a turn, and this turn's cancel failed: nothing was cancelled. "
        "Say why and ask the user to ask again.",
    }
}


def asks_to_cancel(text: str) -> bool:
    words = confirm.normalise(text)
    sentences = [confirm.normalise(part) for part in re.split(r"[.!?]+", text)]
    if ASKS_ABOUT.search(words) or any(map(NEGATED.search, sentences)):
        return False
    return bool(ASKS_TO_CANCEL.search(words))


# GEN-28: an allergy said in the chat ("I'm allergic to peanuts", "no dairy", "nut-free",
# "mujhe peanut se allergy hai") is kept by code for the whole conversation and sent as
# exclude_allergens with every search, menu, cart and order call, so the server leaves those
# dishes out and refuses them, whatever the model passes. Words map through the profile's own
# allergen names and aliases (rules.allergens_named). "peanut chikki" and "not allergic to
# peanuts" name no allergy.
# ponytail: a word list, English and Hinglish in Latin letters; a miss means the model's own
# exclude_allergens is the only guard, as before.
AVOID_TOOLS = {"search_restaurants", "get_menu", "add_to_cart", "preview_order"}
ALLERGY_WORDS = {"allergic", "allergy", "allergies", "intolerant"}
NEGATIONS = {"not", "never", "no", "don", "isn", "aren", "nahi", "nahin"}
LIST_GLUE = {",", "and", "or", "aur", "also"}


def _allergen_at(words: list[str], i: int) -> tuple[int, set[str]]:
    """The allergen named at words[i] ("tree nuts" is two words): (words used, allergens)."""
    for size in (2, 1):
        if i >= 0 and i + size <= len(words) and "," not in words[i : i + size]:
            if found := rules.allergens_named(" ".join(words[i : i + size])):
                return size, set(found)
    return 0, set()


def _list_from(words: list[str], i: int) -> set[str]:
    """Allergens listed from words[i]: "peanuts, dairy and soy"; stops at any other word."""
    found = set()
    while i < len(words):
        size, named = _allergen_at(words, i)
        if not size and (not found or words[i] not in LIST_GLUE):
            break  # the list starts with an allergen: "no, peanut chikki" names none
        found |= named
        i += size or 1
    return found


def _named_before(words: list[str], i: int) -> set[str]:
    """The allergen ending at words[i]: "peanut" in "peanut allergy", "tree nut" in
    "tree nut-free"."""
    for start in (i - 1, i):
        size, named = _allergen_at(words, start)
        if size and start + size - 1 == i:
            return named
    return set()


def stated_allergens(texts: list[str]) -> list[str]:
    found = set()
    for text in texts:
        for sentence in re.split(r"[.!?;\n]+|\bbut\b", (text or "").lower()):
            words = re.findall(r"[a-z]+|,", sentence)
            for i, word in enumerate(words):
                if word in ALLERGY_WORDS:
                    after = words[i + 1 : i + 2]
                    near = set(words[max(0, i - 3) : i])  # "i m not allergic"; not "no onions"
                    if NEGATIONS & near or after in (["nahi"], ["nahin"]):
                        continue  # "not allergic to peanuts", "peanut se allergy nahi hai"
                    found |= _list_from(words, i + 2 if after == ["to"] else i + 1)
                    j = i - 2 if i >= 2 and words[i - 1] in ("se", "ki", "ka") else i - 1
                    found |= _named_before(words, j)  # "peanut allergy", "peanut se allergy"
                elif word in ("no", "without", "bina", "avoid"):
                    found |= _list_from(words, i + 1)  # "no dairy", "without peanuts"
                    if word == "bina":  # Hinglish puts it after: "peanut ke bina"
                        j = i - 2 if i >= 2 and words[i - 1] in ("ke", "ki", "se") else i - 1
                        found |= _named_before(words, j)
                elif word == "free" and i:
                    found |= _named_before(words, i - 1)  # "dairy-free", "nut free"
    return sorted(found)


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


async def model_tools(
    mcp: ClientSession, user_text: str, avoid: list[str] = ()
) -> list[StructuredTool]:
    """Every tool except place_order, as LangChain tools whose schema is the tool's own.
    `user_text` is the user's latest message, the only thing that can ask for a cancel.
    `avoid`: allergens the user stated in this chat, added to every AVOID_TOOLS call."""

    asked_cancel = asks_to_cancel(user_text)
    cancels = [asked_cancel]  # one cancel_order call a turn, whatever its result
    cancelled = [False]  # whether that call worked, for what a second call is told
    reads = {}  # (name, arguments) -> result, for READ_ONLY calls since the last change
    asked = {}  # (name, arguments) -> how many times the model called it, for the same span

    def wrap(tool) -> StructuredTool:
        async def run(**kwargs) -> str:
            if avoid and tool.name in AVOID_TOOLS:  # the model's own list is kept, never cut
                kwargs["exclude_allergens"] = sorted({*kwargs.get("exclude_allergens", ()), *avoid})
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
            if not cancels[0]:  # /mcp is not called
                if not asked_cancel:
                    return json.dumps(CANCEL_NOT_REQUESTED)
                return json.dumps(ONE_CANCEL_A_TURN if cancelled[0] else CANCEL_FAILED_THIS_TURN)
            cancels[0] = False  # spent by the call, even one that fails: the user asks again
            result = without_descriptions(await call(mcp, tool.name, kwargs))
            cancelled[0] = "error" not in result
            return json.dumps(result)

        return StructuredTool.from_function(
            coroutine=run,
            name=tool.name,
            description=tool.description,
            args_schema=tool.input_schema,
        )

    return [wrap(t) for t in (await mcp.list_tools()).tools if t.name not in HIDDEN]


async def place(token: str, confirmation_id: str, avoid: list[str] = ()) -> dict:
    """Placing is code's job, after the yes check (FR-005); the model never has this tool.
    The server checks the cart against `avoid` again, so an allergy said after the preview
    still stops the order (GEN-28)."""
    args = {"confirmation_id": confirmation_id, "exclude_allergens": list(avoid)}
    async with session(token) as mcp:
        return await call(mcp, "place_order", args)


async def preview(token: str, avoid: list[str] = ()) -> dict:
    """A fresh preview of the same cart, when the open one expired or the cart changed."""
    async with session(token) as mcp:
        return await call(mcp, "preview_order", {"exclude_allergens": list(avoid)})
