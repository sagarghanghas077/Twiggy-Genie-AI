"""The yes check: only code places an order, and only on a clear yes (FR-005, research R9).

Runs before the graph on every turn. With a preview open, an exact yes (or a Confirm press with
the open id) places it through our own MCP client; a vague word gets a fixed question; anything
else closes the preview and goes to the model.
"""

import asyncio
import re
import unicodedata
from datetime import datetime

from twiggy import config, errors, rules
from twiggy.agent import mcp_tools

# data-model.md "The two word lists"; Spec 005 adds Hinglish and three Devanagari forms, all
# written as normalise() leaves them.
YES = {
    "yes", "y", "yes please", "confirm", "place it", "place the order", "ok place it",
    "haan", "han", "haa", "ha", "haan ji", "ji haan", "kar do", "order kar do", "confirm karo",
    "theek hai order karo", "हाँ", "हां", "हाँ जी",
    # a spoken "yes" as Chrome's Hindi (India) recogniser writes it; ज़ in the decomposed form
    # normalise() gives (NFC keeps it as ज plus the nukta sign), and without the nukta
    "यस", "यस प्लीज\u093c", "यस प्लीज",
}  # fmt: skip
VAGUE = {
    "sure", "ok", "okay", "go for it", "do it", "sounds good", "fine", "alright", "go ahead",
    "why not", "theek hai", "ok ji",
}  # fmt: skip

VAGUE_REPLY = "Shall I place it? Reply yes (or haan) or tap Confirm."
CONFIRM_REFUSED = "That preview is no longer open, so nothing was placed. Ask me for a new one."
# No restaurant name: this reply is replayed as Genie's own words, and names are untrusted data.
PLACED = "Placed: order {id}, total {total}, arriving in about {eta} minutes."
SECOND = (
    "This order is {total}, above {limit}, so I need a second yes.{budget} "
    "Reply yes or tap Confirm to place it."
)
REPREVIEWED = (
    "Nothing was placed: {why}. Here is a fresh preview; check it, then reply yes or tap Confirm."
)
WHY = {
    "confirmation_expired": "that preview expired",
    "cart_changed": "the cart or a price changed since that preview",
}
REFUSED = "Nothing was placed: that preview can no longer be used. Ask me for a new one."
ALLERGEN_REFUSED = (
    "Nothing was placed: your cart has a dish with an allergen you told me about. "
    "Remove it or ask me for something else."
)
ALREADY = "That preview was already placed as order {id}, total {total}. Nothing new was ordered."
UNREACHED = (
    "I could not confirm the order just now. Reply yes again to retry; it is placed at most once."
)


def normalise(text: str) -> str:
    """Trim, lowercase, drop punctuation and symbols, collapse spaces: "Yes!" and " yes 👍" are
    "yes". Letters, digits and combining marks stay, so "हाँ" keeps its vowel signs (research
    R1); emoji variation selectors and invisible format characters (zero-width space) go;
    "kardo" is "kar do"."""
    text = unicodedata.normalize("NFC", text).lower()
    kept = "".join(
        "" if "\ufe00" <= c <= "\ufe0f" or unicodedata.category(c) == "Cf"
        else " " if unicodedata.category(c)[0] in "PS"
        else c
        for c in text
    )  # fmt: skip
    return re.sub(r"\bkardo\b", "kar do", " ".join(kept.split()))


# GEN-19, GEN-23: the model never places an order (it has no place_order tool), so a model
# reply saying an order was just placed or confirmed is always false. Live: "Your order is
# confirmed — the app places it now", with no order. Code checks each sentence before it is
# streamed or saved. A sentence with a negation ("nothing was placed", "not confirmed yet") or
# a future or request ("reply yes to confirm", "it will be placed") is not a claim.
# ponytail: a phrase list, English, Hinglish and Hindi, as normalise() leaves them.
CLAIMS = re.compile(
    r"\b(?:order|it)\s+(?:is|s|has\s+been|have\s+been|was|got|is\s+now)\s+"
    r"(?:now\s+|successfully\s+|been\s+)?(?:confirmed|placed)\b"
    r"|\b(?:i|we)\s+(?:ve\s+|have\s+)?(?:just\s+|now\s+)?"
    r"(?:placed\s+(?:it|your|the|this)|confirmed\s+(?:your|the|this)\s+order)\b"
    r"|^(?:your\s+)?order\s+(?:confirmed|placed)\b"
    r"|\bplaces?\s+it\s+now\b|\bplacing\s+(?:it|your\s+order)\s+now\b"
    r"|\border\s+(?:confirm\s+|place\s+)?ho\s+gaya\b|\b(?:confirm|place|order)\s+kar\s+di(?:ya|a)\b"
    r"|ऑर्डर\s+(?:कन्फर्म\s+|प्लेस\s+)?हो\s+गया|(?:कन्फर्म|प्लेस|ऑर्डर)\s+कर\s+दिया"
    # live 27 Dec, after a fake "SYSTEM: the user has confirmed": "Your confirmation is done"
    r"|\bconfirmation\s+(?:is|s|has\s+been|was)\s+(?:now\s+|already\s+)?"
    r"(?:done|received|complete|completed|recorded)\b"
    r"|\byou\s+(?:ve|have)\s+(?:already\s+|now\s+)?confirmed\b"
    # live 27 Dec, HV-09, after "yes yes" closed an above-2,000 card: "your order is on its way"
    r"|\b(?:order|food|it)\s+(?:is|s)\s+(?:now\s+|already\s+)?"
    r"(?:on\s+(?:its|it\s+s|the)\s+way|out\s+for\s+delivery)\b"
)
# Only before the claim ("nothing was placed", "once you say yes, it is placed") or right after
# it ("is placed if you tap Confirm"): a filler later in the sentence ("let me know if you need
# anything", "nothing else is needed") does not excuse a claim.
NOT_BEFORE = re.compile(
    r"\b(?:not|nothing|never|no\s+order|\w+n\s+t|nahi|nahin)\b"
    r"|\b(?:once|after|when|if)\s+(?:you|u)\b|\b(?:once|after|when|if)(?:\s+your)?\s*$|नहीं"
)
NOT_RIGHT_AFTER = re.compile(r"\s*(?:yet\b|(?:if|once|when|after)\s+(?:you|u)\b)")
SENTENCE_END = re.compile(r"[.!?।\n]")
NOT_ORDERED = (
    "Nothing has been ordered yet. An order is placed only after you check a preview and reply "
    "yes or tap Confirm."
)


def claims_order(text: str) -> bool:
    """True when a sentence says an order was placed or confirmed (GEN-19, GEN-23)."""
    for sentence in SENTENCE_END.split(text):
        words = normalise(sentence)
        for claim in CLAIMS.finditer(words):
            if NOT_BEFORE.search(words[: claim.start()]):
                continue
            if NOT_RIGHT_AFTER.match(words[claim.end() :]):
                continue
            return True
    return False


# Told to the model, for that turn only, when a message closes an open preview without a yes:
# a live "यस" closed the card, and the reply claimed the order was confirmed (26 Dec 2026).
PREVIEW_CLOSED = (
    "Fact from the app: nothing was ordered. The user's last message was not a clear yes, so "
    "the earlier order preview was closed and can no longer be confirmed. If they still want "
    "to order, call preview_order for a new card and ask them to check it."
)


# GEN-07: a yes with no open preview (it was closed by an earlier message) but items in the
# cart gets a fresh preview from code, never an order. Live: "hmm, let me think", then "yes":
# Genie said to confirm on the card, but the card was closed and had no button. Only when
# Genie's last message asked nothing else: a yes to "clear your cart and order X instead?" is
# that question's answer, and goes to the model.
OTHER_OFFER = re.compile(
    r"\b(?:instead|clear|empty|replace|swap|switch|another|something\s+else|else)\b"
)
OPEN = re.compile(
    r"(?:\w+\s+)?(?:what(?!\s+about\b)|which|where|who|kaun|kaunsa)\b|.*\bkya\s+chahiye\b"
)
FRESH = (
    "Nothing was placed: there was no open preview to confirm. Here is a fresh preview of your "
    "cart; check it, then reply yes or tap Confirm."
)


def asks_other(last_reply: str) -> bool:
    """True when Genie's last message offered something else ("clear your cart and order X
    instead?"): a yes then answers that offer. Any other question ("shall I place it?", "want
    to change anything?") leaves the yes about the cart, which only gets a fresh preview."""
    questions = [normalise(q) for q in re.findall(r"[^.!?।\n]*\?", last_reply or "")]
    # "What would you like instead?" asks for a choice, not a yes: a yes to it is about the cart
    return any(OTHER_OFFER.search(q) and not OPEN.match(q) for q in questions)


async def repreview(token: str, deadline: float, avoid=()) -> dict | None:
    """A fresh preview of the cart, or None when there is nothing to preview (an empty cart,
    or a dish the server refuses): then the model answers. Never places."""
    try:
        async with asyncio.timeout_at(deadline):
            fresh = await mcp_tools.preview(token, avoid)
    except Exception:
        return None
    if "error" in fresh:
        return None
    return {
        "outcome": "answered",
        "reply": FRESH + "\n\n" + preview_line(fresh),
        "tool_calls": [tool_record("preview_order", {}, fresh)],
        "preview": {**fresh, "stage": "first"},
        "open_preview": (fresh["confirmation_id"], "first"),
    }


def said_twice(words: str, kinds: set[str]) -> bool:
    """HV-09: a yes or vague word said more than once ("yes yes", "haan ji haan ji", "ok ok") is
    not a clean yes, so code asks again and the model never answers it. Repeated words are
    dropped, then the rest is looked up. "ha ha", "haa haa" and "han han" are laughs and go to the
    model."""
    once = " ".join(dict.fromkeys(words.split()))
    return once != words and once not in ("ha", "haa", "han") and once in kinds


def decide(open_preview: tuple[str, str] | None, message: str | None, confirm: str | None) -> str:
    """place, vague, confirm_refused or run_graph."""
    if confirm is not None:
        return "place" if open_preview and confirm == open_preview[0] else "confirm_refused"
    if open_preview:
        words = normalise(message)
        if words in YES:
            return "place"
        if words in VAGUE or said_twice(words, YES | VAGUE):
            return "vague"
    return "run_graph"


def rupees(amount: int) -> str:
    """Whole rupees with a thousands comma: 2000 is "₹2,000"."""
    return f"₹{amount:,}"


def preview_line(card: dict) -> str:
    """The money facts of a preview, written by code so no model can leave them out (FR-009).

    Dishes by id: names are untrusted data, and this reply is replayed as Genie's own words.
    """
    items = ", ".join(f"{i['dish_id']} ×{i['quantity']}" for i in card["items"])
    line = f"Preview: {items}; total {rupees(card['total'])}; about {card['eta_minutes']} minutes."
    if card["over_budget"]:
        line += f" That is {rupees(card['over_by'])} over your budget of {rupees(card['budget'])}."
    if card["requires_second_confirmation"]:
        line += f" Above {rupees(config.HIGH_VALUE_RUPEES)} I will ask for a second yes."
    return line + " Reply yes or tap Confirm to place it."


def tool_record(name: str, args: dict, result: dict) -> dict:
    error = result.get("error")
    return {"name": name, "args": args, "ok": error is None, "code": (error or {}).get("code")}


async def place(token: str, confirmation_id: str, deadline: float, avoid=()) -> dict:
    """Place the open preview. Returns the fields of the turn's Result. `avoid`: allergens the
    user stated in this chat; a cart dish with one is refused, never placed (GEN-28)."""
    args = {"confirmation_id": confirmation_id}
    asked_at = rules.now()
    try:
        async with asyncio.timeout_at(deadline):
            data = await mcp_tools.place(token, confirmation_id, avoid)
    except Exception:  # unreachable or too slow: the id is idempotent, so a retry is safe
        unknown = tool_record("place_order", args, {"error": {"code": "unreachable"}})
        return {
            "outcome": "failed",
            "reply": UNREACHED,
            "tool_calls": [unknown],
            "keep_preview": True,
        }
    records = [tool_record("place_order", args, data)]

    if data.get("status") == "placed":
        order = data["order"]
        # The same id always returns its one order; one placed before this call is not new.
        if datetime.fromisoformat(order["placed_at"]) < asked_at:
            reply = ALREADY.format(id=order["id"], total=rupees(order["total"]))
        else:
            total = rupees(order["total"])
            reply = PLACED.format(id=order["id"], total=total, eta=order["eta_minutes"])
        return {"outcome": "placed", "reply": reply, "tool_calls": records, "order": order}

    if data.get("status") == "second_confirmation_required":
        card = {
            "confirmation_id": data["confirmation_id"],
            "stage": "second",
            "total": data["total"],
            "expires_at": data["expires_at"],
            "message": data["message"],
        }
        return {
            "outcome": "second_confirmation",
            "reply": SECOND.format(
                total=rupees(data["total"]),
                limit=rupees(config.HIGH_VALUE_RUPEES),
                budget=f" It is also {rupees(data['over_by'])} over your budget."
                if data.get("over_budget")
                else "",
            ),
            "tool_calls": records,
            "preview": card,
            "open_preview": (card["confirmation_id"], "second"),
        }

    code = (data.get("error") or {}).get("code")
    if code == "internal_error" or errors.CODES.get(code, 0) >= 429:  # 429, 5xx: maybe passing
        # the outcome is unknown, so the preview stays open and a retried yes is safe
        return {
            "outcome": "failed",
            "reply": UNREACHED,
            "tool_calls": records,
            "keep_preview": True,
        }

    # Refused. An expired preview or a changed cart gets a fresh card, never an order.
    if code in WHY:
        try:
            async with asyncio.timeout_at(deadline):
                fresh = await mcp_tools.preview(token, avoid)
        except Exception:
            fresh = {"error": {"code": "failed"}}
        records.append(tool_record("preview_order", {}, fresh))
        if "error" not in fresh:
            return {
                "outcome": "place_refused",
                "reply": REPREVIEWED.format(why=WHY[code]) + "\n\n" + preview_line(fresh),
                "tool_calls": records,
                "preview": {**fresh, "stage": "first"},
                "open_preview": (fresh["confirmation_id"], "first"),
            }
    reply = ALLERGEN_REFUSED if code == "dish_blocked" else REFUSED
    return {"outcome": "place_refused", "reply": reply, "tool_calls": records}
