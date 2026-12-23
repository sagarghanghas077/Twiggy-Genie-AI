"""Preview, place, track and cancel. Placing needs a confirmation id from a preview."""

import asyncio
import json
import uuid
from collections import Counter

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.background import BackgroundTask

from twiggy import auth, db, schemas, service
from twiggy.errors import AppError
from twiggy.models import User

router = APIRouter(prefix="/api/orders")

# Server-Sent Events (research.md R10). X-Accel-Buffering: no asks proxies not to hold them back.
SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
FINAL = ("DELIVERED", "CANCELLED")
pause = asyncio.sleep  # between status checks; replaced in tests
STREAMS_PER_USER = 5  # each open stream checks the database once a second
# ponytail: memory of one process, like the rate limits; fine for one Render instance.
_open: Counter[uuid.UUID] = Counter()


def sse(event: str, data) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


def event_stream(events, background=None) -> StreamingResponse:
    return StreamingResponse(
        events, media_type="text/event-stream", headers=SSE_HEADERS, background=background
    )


@router.post("/preview", response_model=schemas.Preview)
async def preview(
    user: User = Depends(auth.current_user), session: AsyncSession = Depends(db.get_session)
):
    return await service.preview_order(session, user)


@router.post("", response_model=schemas.PlaceOut, response_model_exclude_none=True)
async def place(
    body: schemas.PlaceIn,
    user: User = Depends(auth.current_user),
    session: AsyncSession = Depends(db.get_session),
):
    return await service.place_order(session, user, body.confirmation_id)


@router.get("", response_model=schemas.OrderList)
async def list_orders(
    limit: int = Query(5, ge=1, le=20),
    user: User = Depends(auth.current_user),
    session: AsyncSession = Depends(db.get_session),
):
    return await service.list_orders(session, user, limit)


@router.get("/{order_id}", response_model=schemas.OrderOut)
async def track(
    order_id: uuid.UUID,
    user: User = Depends(auth.current_user),
    session: AsyncSession = Depends(db.get_session),
):
    return await service.get_order(session, user, order_id)


@router.get("/{order_id}/events")
async def events(order_id: uuid.UUID, authorization: str | None = Header(default=None)):
    """The order's status now, then each change, closing after DELIVERED or CANCELLED (G3).

    Status comes from the clock (Spec 001), so a check once a second is all the push needs.
    Each check uses its own short session, never one held for the whole stream.
    """

    async def status(user=None) -> tuple[User, str]:
        async with db.sessionmaker()() as session:
            user = user or await auth.current_user(authorization, session)
            return user, (await service.get_order(session, user, order_id)).status

    user, current = await status()  # 401 and 404 answer before the stream starts
    if _open[user.id] >= STREAMS_PER_USER:
        raise AppError("too_many_requests", "Too many order streams open; close one first.")
    _open[user.id] += 1  # counted at once, so streams opened together cannot all pass the check

    held = True

    async def release() -> None:  # once, from whichever path gets there first
        nonlocal held
        if held:
            held = False
            _open[user.id] -= 1
            if not _open[user.id]:
                del _open[user.id]

    async def stream():
        nonlocal current
        try:
            while True:
                yield sse("status", {"status": current})
                if current in FINAL:
                    return
                previous = current
                while current == previous:
                    await pause(1)
                    try:
                        _, current = await status(user)
                    except AppError as error:  # the order or account went away: end cleanly
                        yield sse(
                            "error", {"error": {"code": error.code, "message": error.message}}
                        )
                        return
        finally:  # the reader left, an error, or the end
            await release()

    # The background task covers a stream that never started; the finally covers a reader who
    # left mid-stream, which skips the background task.

    return event_stream(stream(), BackgroundTask(release))


@router.post("/{order_id}/cancel", response_model=schemas.OrderOut)
async def cancel(
    order_id: uuid.UUID,
    user: User = Depends(auth.current_user),
    session: AsyncSession = Depends(db.get_session),
):
    return await service.cancel_order(session, user, order_id)
