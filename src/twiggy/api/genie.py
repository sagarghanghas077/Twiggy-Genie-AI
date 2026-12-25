"""POST /api/genie/chat: one turn with Genie (specs/003-genie-agent/contracts/genie-api.md)."""

import asyncio
import logging

from fastapi import APIRouter, Header, Request
from fastapi.encoders import jsonable_encoder

from twiggy import auth, db, schemas
from twiggy.agent import llm, turn
from twiggy.api.orders import event_stream, sse
from twiggy.errors import AppError

router = APIRouter(prefix="/api/genie")
log = logging.getLogger("uvicorn.twiggy")
_streams: set[asyncio.Task] = set()  # running streamed turns, kept until they finish


@router.post("/chat", response_model=schemas.ChatOut)
async def chat(
    body: schemas.ChatIn, request: Request, authorization: str | None = Header(default=None)
):
    # The usual token check, but in a session closed before the turn: Genie's tool calls come
    # back into this server through /mcp and need connections of their own (research R3).
    async with db.sessionmaker()() as session:
        user = await auth.current_user(authorization, session)
    if not llm.providers():
        raise AppError("genie_unavailable", "Genie is not configured on this server.")
    token = auth.bearer(authorization)  # the same token, for Genie's own /mcp client
    args = (token, user, body.conversation_id, body.message, body.confirm)
    if "text/event-stream" not in request.headers.get("accept", ""):
        return await turn.run_turn(*args)

    # Streamed (research R10): token and tool events as they happen, then done or error. The
    # turn runs in its own task, so it still finishes and is recorded if the reader leaves.
    queue: asyncio.Queue = asyncio.Queue()

    async def emit(event: str, data) -> None:
        await queue.put((event, data))

    async def run() -> None:
        try:
            answer = await turn.run_turn(*args, emit=emit)
            await emit("done", jsonable_encoder(schemas.ChatOut(**answer)))
        except AppError as error:  # before "ready" (404, 409): raised below as a real status
            await emit("app_error", error)
        except Exception:
            log.exception("genie streamed turn failed")
            await emit(
                "error", {"error": {"code": "internal_error", "message": "Something went wrong."}}
            )

    task = asyncio.create_task(run())
    _streams.add(task)
    task.add_done_callback(_streams.discard)

    # Wait until the turn has loaded and claimed its conversation, so 404 and 409 keep their
    # status codes, as on the JSON route.
    event, data = await queue.get()
    if event == "app_error":
        raise data
    if event == "error":
        return event_stream(iter([sse(event, data)]))

    ready = data

    async def stream():
        yield sse("ready", ready)  # the chat's id, so a turn ending in `error` keeps its chat
        while True:
            event, data = await queue.get()
            if event == "app_error":  # cannot happen after "ready"; kept as an error event
                event, data = "error", {"error": {"code": data.code, "message": data.message}}
            yield sse(event, data)
            if event in ("done", "error"):
                return

    return event_stream(stream())
