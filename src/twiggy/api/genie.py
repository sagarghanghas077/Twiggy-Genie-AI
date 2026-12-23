"""POST /api/genie/chat: one turn with Genie (specs/003-genie-agent/contracts/genie-api.md)."""

from fastapi import APIRouter, Header

from twiggy import auth, db, schemas
from twiggy.agent import llm, turn
from twiggy.errors import AppError

router = APIRouter(prefix="/api/genie")


@router.post("/chat", response_model=schemas.ChatOut)
async def chat(body: schemas.ChatIn, authorization: str | None = Header(default=None)):
    # The usual token check, but in a session closed before the turn: Genie's tool calls come
    # back into this server through /mcp and need connections of their own (research R3).
    async with db.sessionmaker()() as session:
        user = await auth.current_user(authorization, session)
    if not llm.providers():
        raise AppError("genie_unavailable", "Genie is not configured on this server.")
    token = auth.bearer(authorization)  # the same token, for Genie's own /mcp client
    return await turn.run_turn(token, user, body.conversation_id, body.message, body.confirm)
