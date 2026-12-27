"""One chat turn, end to end (plan "Design notes"; research R8, R9).

    load the conversation -> yes check (confirm.py) -> graph over /mcp -> open or close the preview
    -> record the turn -> answer

No database session is held while the model runs: Genie's tool calls come back into this same
server through /mcp and need connections of their own (research R3).
"""

import asyncio
import json
import logging
import uuid
from dataclasses import dataclass, field
from datetime import timedelta

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
    messages_from_dict,
    messages_to_dict,
)
from langgraph.errors import GraphRecursionError
from sqlalchemy import delete, select

from twiggy import config, db, limits, rules
from twiggy.agent import confirm, graph, llm, mcp_tools, prompt
from twiggy.agent.confirm import preview_line, tool_record
from twiggy.errors import AppError
from twiggy.models import Conversation, Turn, User

log = logging.getLogger("uvicorn.twiggy")

FAILED = "Sorry, I could not answer just now. Nothing was ordered; please try again."
TOOL_LIMIT = "I could not finish that in one go, so I stopped. Nothing was ordered."
STUCK = "I couldn't finish that. Nothing was ordered. Try again, or name a dish."
CART_TOUCHED = " Your cart did change before I stopped, so check it first."
CART_CHANGERS = {"add_to_cart", "update_cart_item"}
UNFINISHED = {
    "error": {"code": "not_finished", "message": "The turn stopped first; check the cart."}
}


@dataclass
class Result:
    """What a turn did; recorded as a Turn row and returned as the chat answer."""

    outcome: str
    reply: str
    tool_calls: list[dict] = field(default_factory=list)
    messages: list[BaseMessage] | None = None  # None: store just the text and the reply
    preview: dict | None = None  # the card opened by this turn
    order: dict | None = None
    open_preview: tuple[str, str] | None = None  # (confirmation id, stage) left open
    keep_preview: bool = False  # leave the conversation's open preview as it was
    meter: llm.Meter | None = None


async def _conversation(session, user: User, conversation_id) -> Conversation:
    if conversation_id is not None:
        # Locked: the 24-hour cleanup of another request waits, then sees it is fresh again.
        conversation = (
            await session.execute(
                select(Conversation).where(Conversation.id == conversation_id).with_for_update()
            )
        ).scalar_one_or_none()
        if conversation is None or conversation.user_id != user.id:
            raise AppError("not_found", "No such conversation.")  # another user's looks unknown
        # Touched now, so the 24-hour cleanup below cannot remove it while this turn runs.
        conversation.updated_at = rules.now()
        return conversation
    # Conversations quiet for a day are dropped (data-model.md "Retention").
    stale = rules.now() - timedelta(hours=24)
    await session.execute(delete(Conversation).where(Conversation.updated_at < stale))
    # Turns outlive their conversation for the daily limits, then go after two days.
    await session.execute(delete(Turn).where(Turn.created_at < stale - timedelta(hours=24)))
    conversation = Conversation(user_id=user.id)
    session.add(conversation)
    await session.flush()
    return conversation


FULL_TURNS = 2  # replayed with their tool results; older turns as words only


def _clean(message: BaseMessage) -> BaseMessage:
    """Stored tool results lose restaurant descriptions too: turns saved before FR-010 had them."""
    if not isinstance(message, ToolMessage):
        return message
    try:
        data = json.loads(message.content)
    except (TypeError, ValueError):
        return message
    return message.model_copy(update={"content": json.dumps(mcp_tools.without_descriptions(data))})


async def _history(session, conversation_id) -> list[BaseMessage]:
    """The last 10 turns. Tool results are large, so only the latest two keep them; older turns
    keep the user's words and Genie's replies, which keeps the context small and cheap."""
    turns = (
        await session.execute(
            select(Turn.messages)
            .where(Turn.conversation_id == conversation_id)
            .order_by(Turn.seq.desc())
            .limit(config.GENIE_CONTEXT_TURNS)
        )
    ).scalars()
    history = []
    for age, stored in reversed(list(enumerate(turns))):
        messages = [_clean(m) for m in messages_from_dict(stored)]
        if age >= FULL_TURNS:
            messages = [
                m
                for m in messages
                if isinstance(m, HumanMessage) or (isinstance(m, AIMessage) and not m.tool_calls)
            ]
        history += messages
    return history


def _result_of(message: ToolMessage | None) -> dict:
    if message is None:
        return UNFINISHED
    try:
        data = json.loads(message.content)
    except (TypeError, ValueError):
        data = None
    if not isinstance(data, dict):  # ToolNode turned an exception into text
        return {"error": {"code": "tool_error", "message": str(message.content)}}
    return data


def shows_an_order(event: tuple[str, dict, dict]) -> bool:
    """True when a tool result this turn shows the user a real order, so a reply may talk about
    it (the claim check, GEN-19, HV-09). A cancel the user did not ask for proves nothing."""
    name, _, data = event
    if "error" in data:  # a refused cancel still found the order
        error = data["error"]
        return (
            name == "cancel_order"
            and isinstance(error, dict)
            and error.get("code") == "order_not_cancellable"
        )
    if name == "list_orders":
        return bool(data.get("items"))
    return name in ("track_order", "cancel_order")


def tool_events(messages: list[BaseMessage]) -> list[tuple[str, dict, dict]]:
    """(tool name, arguments, result) for each tool call, in order. A call cut off before its
    result came back is `not_finished`: it may still have changed the cart on the server."""
    results = {m.tool_call_id: m for m in messages if isinstance(m, ToolMessage)}
    return [
        (call["name"], call["args"], _result_of(results.get(call["id"])))
        for m in messages
        if isinstance(m, AIMessage)
        for call in m.tool_calls
    ]


def _close_open_calls(messages: list[BaseMessage]) -> list[BaseMessage]:
    """Give every unanswered tool call a result, so the stored history stays valid to replay
    and the next turn knows a cart change may have happened."""
    answered = {m.tool_call_id for m in messages if isinstance(m, ToolMessage)}
    out = list(messages)
    for m in messages:
        for call in getattr(m, "tool_calls", None) or []:
            if call["id"] not in answered:
                out.append(ToolMessage(json.dumps(UNFINISHED), tool_call_id=call["id"]))
    return out


def _no_nul(value):
    """Postgres refuses NUL in text and JSONB; dataset text in tool results could hold one."""
    if isinstance(value, str):
        return value.replace("\x00", "")
    if isinstance(value, dict):
        return {k: _no_nul(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_no_nul(v) for v in value]
    return value


def cart_maybe_changed(events: list[tuple[str, dict, dict]]) -> bool:
    """A cart tool that succeeded, was cut off, or failed in a way that may come after the
    change was saved (transport or internal errors). Only a refusal surely changed nothing."""
    unsure = ("not_finished", "tool_error", "internal_error")  # may be after the commit
    return any(
        "error" not in data or data["error"]["code"] in unsure
        for name, _, data in events
        if name in CART_CHANGERS
    )


async def _emit_tools(messages: list[BaseMessage], sent: set[str], emit) -> None:
    """A `tool` event for each tool call whose result has just arrived."""
    calls = {c["id"]: c for m in messages if isinstance(m, AIMessage) for c in m.tool_calls}
    for m in messages:
        if isinstance(m, ToolMessage) and m.tool_call_id not in sent:
            sent.add(m.tool_call_id)
            call = calls.get(m.tool_call_id, {"name": "unknown", "args": {}})
            await emit("tool", tool_record(call["name"], call["args"], _result_of(m)))


def _safe_piece(drafts: dict, key, piece: str) -> str:
    """The part of a streamed piece that may be shown now. Never tool-call markup, which some
    models write as text, and never a claim that an order was placed (GEN-19): once a message's
    text holds either, nothing more of it is streamed. Only whole sentences go out, so a claim
    is caught before any of it is shown, and text after an unclosed '<', '{' or '[' waits until
    it closes; the done event shows the checked reply."""
    raw, sent, blocked = drafts.get(key, ("", 0, False))
    raw += piece
    if blocked or graph.has_tool_markup(raw) or confirm.claims_order(raw):
        drafts[key] = (raw, sent, True)
        return ""
    text = plain(raw)  # "**" can be split across pieces: a lone "*" at the end waits
    if text.endswith("*"):
        text = text[:-1]
    ends = [m.end() for m in confirm.SENTENCE_END.finditer(text)]
    end = ends[-1] if ends else 0
    for opening, closing in (("<", ">"), ("{", "}"), ("[", "]")):
        if text.rfind(opening) > text.rfind(closing):
            end = min(end, text.rfind(opening))
    drafts[key] = (raw, max(sent, end), False)
    return text[sent:end]


def plain(text: str) -> str:
    """No "**": the page shows text as written, and the model sometimes writes markdown bold
    (8 of 238 replies in the README eval run; "**Masala Dosa (Combo)**" live). The prompt asks
    for plain text; this is the backstop."""
    return text.replace("**", "")


def _last_reply(history: list[BaseMessage]) -> str:
    """Genie's last message to the user, from the stored history."""
    for m in reversed(history):
        if isinstance(m, AIMessage) and not m.tool_calls:
            return _text(m)
    return ""


def _text(message: BaseMessage) -> str:
    if isinstance(message.content, str):
        return message.content
    return "".join(p.get("text", "") for p in message.content if isinstance(p, dict))


async def run_graph(
    token: str,
    user: User,
    history: list,
    text: str,
    meter: llm.Meter,
    emit=None,
    conversation_id=None,
    slot: str = "",
    note: str = "",
    avoid: list[str] = (),
) -> Result:
    """`emit(event, data)`, when given, receives `token` and `tool` events as they happen.
    `note` is a fact from code for this turn only: it is not stored with the turn."""
    system = prompt.SYSTEM + "\n" + prompt.profile_note(user, slot) + (f"\n{note}" if note else "")
    start = [SystemMessage(system), *history]
    question = HumanMessage(text)
    last: list[BaseMessage] = [question]
    outcome = "answered"
    stuck = False  # the forced answer after repeated reads failed
    sent: set[str] = set()  # tool call ids already emitted
    drafts: dict = {}  # streamed text per model message, for _safe_piece
    try:
        # The whole turn, client setup and teardown included, ends by the deadline (FR-013).
        async with asyncio.timeout_at(meter.deadline), mcp_tools.session(token) as mcp:
            # Errors are caught inside the client's context, so they leave it as themselves.
            try:
                agent = graph.build(await mcp_tools.model_tools(mcp, text, avoid), meter)
                async for mode, chunk in agent.astream(
                    {"messages": [*start, question]},
                    graph.run_config(conversation_id, user.is_eval),
                    # Token streaming only for a reader: a plain turn makes plain model calls,
                    # whose usage (and so the daily cost) every provider reports.
                    stream_mode=["values", "messages"] if emit else ["values"],
                ):
                    if mode == "values":
                        last = chunk["messages"][len(start) :]
                        if emit:
                            await _emit_tools(last, sent, emit)
                    elif emit and chunk[1].get("langgraph_node") == "model":
                        piece = _safe_piece(drafts, chunk[0].id, _text(chunk[0]))
                        if piece:
                            await emit("token", {"text": piece})
            except graph.Stuck as error:  # the fixed reply either way; an error stays "failed"
                stuck, cause = True, error.__cause__
                if cause:
                    log.warning("genie forced answer failed: %s", type(cause).__name__)
                outcome = "failed" if cause else "tool_limit"
            except (GraphRecursionError, graph.ToolLimit):
                outcome = "tool_limit"
            except Exception as error:  # model down, bad answer: a plain error (FR-013)
                log.warning("genie turn failed: %s", type(error).__name__)
                outcome = "failed"
    except Exception as error:  # /mcp unreachable, or the deadline passed
        log.warning("genie turn failed: %s", type(error).__name__)
        outcome = "failed"

    events = tool_events(last)
    result = Result(outcome, "", [tool_record(*e) for e in events], meter=meter)
    if outcome == "answered":
        for name, _, data in events:  # the latest preview or cart change wins (research R9)
            if "error" in data:
                continue
            if name == "preview_order":
                result.preview = {**data, "stage": "first"}
                result.open_preview = (data["confirmation_id"], "first")
            elif name in CART_CHANGERS:
                result.preview = result.open_preview = None
        result.reply = plain(_text(last[-1])) or "Done."
        # GEN-19, GEN-23: no model turn places an order, so a claim that one was placed is
        # replaced, in the reply and in the history the next turn reads. A turn whose tools show
        # a real order (shows_an_order), or a conversation where code placed one (its "Placed:
        # order ..." reply is in the history), may say "was placed" or "is on its way".
        # ponytail: either turns the check off for that turn, even for a claim about another
        # order; match claims to real order ids if a false claim ever rides along with one.
        status = any(map(shows_an_order, events))
        genie_said = [_text(m) for m in history if isinstance(m, AIMessage)]
        placed = any(t.startswith("Placed: order") for t in genie_said)
        if not status and not placed and confirm.claims_order(result.reply):
            result.reply = confirm.NOT_ORDERED
        if result.reply != _text(last[-1]):  # the history keeps what the user was shown
            last = [*last[:-1], AIMessage(result.reply)]
        if result.preview:
            result.reply += "\n\n" + preview_line(result.preview)
        result.messages = last
        return result
    # A turn that stopped opens no preview, but says so if it changed the cart, and keeps the
    # tool rounds that finished, so the next turn knows what is already in the cart.
    result.reply = STUCK if stuck else FAILED if outcome == "failed" else TOOL_LIMIT
    if cart_maybe_changed(events):
        result.reply += CART_TOUCHED
    result.messages = [*_close_open_calls(last), AIMessage(result.reply)]
    return result


# (user id, conversation id) of turns running now.
# ponytail: memory of one process, like the per-minute limits; fine for one Render instance.
_running: set[tuple[uuid.UUID, uuid.UUID]] = set()


async def run_turn(token: str, user: User, conversation_id, message, confirm_id, emit=None) -> dict:
    started = asyncio.get_running_loop().time()
    # One turn at a time per conversation, so the open preview follows message order (FR-005a).
    # Claimed before loading: a turn that waited reads the state the previous turn left. Keyed
    # by user too, so another user's request can never hold or probe this slot. A new
    # conversation needs no claim: nobody else can know its id yet.
    key = (user.id, conversation_id) if conversation_id is not None else None
    if key in _running:
        raise AppError("turn_in_progress", "Genie is still answering your last message.")
    if key:
        _running.add(key)
    try:
        async with db.sessionmaker()() as session:
            conversation = await _conversation(session, user, conversation_id)
            history = await _history(session, conversation.id)
            # The yes check runs first, in code (FR-005, research R9).
            stage = conversation.open_preview_stage
            open_preview = (conversation.open_preview_id, stage) if stage else None
            decision = confirm.decide(open_preview, message, confirm_id)
            words = confirm.normalise(message) if message is not None else ""
            yes = words in confirm.YES or confirm.said_twice(words, confirm.YES)
            if decision == "run_graph" and not open_preview and yes:
                if not confirm.asks_other(_last_reply(history)):
                    decision = "repreview"  # GEN-07: a fresh card, if the cart has items
            # Limits give a fixed reply and no model call, and the turn is recorded (FR-016).
            # The minute limit meets every turn; the daily ones guard model spending, so a yes
            # for an open preview still places when Genie is resting. A limited message closes
            # an open preview like any other that is not a yes (FR-005a); a limited yes keeps
            # it, so the user can say yes again.
            uses_model = decision in ("run_graph", "repreview")  # a repreview may need it
            reply = await limits.genie_day(session, user) if uses_model else None
            if reply := reply or limits.genie_minute(user):
                decision = Result("limited", reply, keep_preview=not uses_model)
            await session.commit()
        if emit:  # loaded and claimed: a streamed reply can start now
            await emit("ready", {"conversation_id": str(conversation.id)})
        return await _turn(
            token,
            user,
            conversation,
            open_preview,
            decision,
            history,
            message,
            confirm_id,
            started,
            emit,
        )
    finally:
        _running.discard(key)


async def _turn(
    token, user, conversation, open_preview, decision, history, message, pressed, started, emit
) -> dict:
    loop = asyncio.get_running_loop()
    meter = llm.Meter(deadline=started + config.GENIE_TURN_SECONDS)
    slot = None  # set only when the model is asked (Spec 005 FR-016b)
    # every allergy the user has stated in this conversation, enforced by code (GEN-28)
    said = [m.content for m in history if isinstance(m, HumanMessage)] + [message or ""]
    avoid = mcp_tools.stated_allergens([t for t in said if isinstance(t, str)])

    if decision == "repreview":  # GEN-07: nothing open to place, so a fresh card or the model
        made = await confirm.repreview(token, meter.deadline, avoid)
        decision = Result(**made) if made else "run_graph"
    match decision:
        case Result():  # limited, or a fresh preview made by code
            result = decision
        case "place":
            result = Result(**await confirm.place(token, open_preview[0], meter.deadline, avoid))
        case "vague":
            result = Result("vague", confirm.VAGUE_REPLY, keep_preview=True)
        case "confirm_refused":  # a stale or wrong id leaves the open preview as it is
            result = Result("confirm_refused", confirm.CONFIRM_REFUSED, keep_preview=True)
        case _:  # anything else closes the preview and goes to the model (FR-005a)
            slot = rules.meal_slot(rules.now(), user.fixed_clock)
            closed = confirm.PREVIEW_CLOSED if open_preview else ""  # not a yes or vague word
            result = await run_graph(
                token, user, history, message, meter, emit, conversation.id, slot, closed, avoid
            )
            emit = None  # its tool events went out live
    if emit:  # code-made calls (place_order, a fresh preview_order)
        for record in result.tool_calls:
            await emit("tool", record)

    latency_ms = int((loop.time() - started) * 1000)
    text = message if message is not None else pressed
    stored = result.messages or [HumanMessage(text), AIMessage(result.reply)]
    turn = Turn(
        id=uuid.uuid4(),
        conversation_id=conversation.id,
        user_id=user.id,
        is_eval=user.is_eval,
        kind="message" if message is not None else "confirm",
        user_text=text,
        reply=_no_nul(result.reply),
        outcome=result.outcome,
        messages=_no_nul(messages_to_dict(stored)),
        tool_calls=_no_nul(result.tool_calls),
        provider=meter.provider,
        model=meter.model,
        input_tokens=meter.input_tokens,
        output_tokens=meter.output_tokens,
        cost_micro_usd=meter.cost_micro_usd,
        latency_ms=latency_ms,
        meal_slot=slot,
    )
    async with db.sessionmaker()() as session:
        row = await session.get(Conversation, conversation.id, with_for_update=True)
        open_id = None
        if row is None:  # deleted with its user while the turn ran; the spend still counts
            turn.conversation_id = turn.user_id = None
        else:
            if not result.keep_preview:
                row.open_preview_id, row.open_preview_stage = result.open_preview or (None, None)
            row.updated_at = rules.now()
            open_id = row.open_preview_id
        session.add(turn)
        await session.commit()

    return {
        "conversation_id": conversation.id,
        "turn_id": turn.id,
        "outcome": result.outcome,
        "reply": result.reply,
        "preview": result.preview,
        "open_preview_id": open_id,
        "order": result.order,
        "tool_calls": result.tool_calls,
        "usage": {
            "input_tokens": meter.input_tokens,
            "output_tokens": meter.output_tokens,
            "cache_read_tokens": meter.cache_read_tokens,
            "cost_micro_usd": meter.cost_micro_usd,
        },
        "provider": meter.provider,
        "model": meter.model,
        "latency_ms": latency_ms,
        "meal_slot": slot,
    }
