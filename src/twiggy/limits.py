"""Rate limits: per address for the routes anyone can call, per user and per day for Genie."""

import logging
import time
import uuid
from collections import defaultdict, deque
from datetime import UTC, date, datetime, timedelta, timezone

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy import config, rules
from twiggy.errors import AppError
from twiggy.models import Turn, User

log = logging.getLogger("uvicorn.twiggy")

# ponytail: memory of one process, reset on restart; fine for one Render instance. Move to
# Postgres or Redis if the service ever runs more than one instance.
_calls: dict[tuple[str, str], deque[float]] = defaultdict(deque)
_last_sweep = 0.0


def client_address(request: Request) -> str:
    # Proxy headers are used only when configured: without a proxy anyone can send them.
    # On Render, Cloudflare in front sets CF-Connecting-IP to the caller; it is trusted only
    # behind its own switch, turned on once a live test shows it cannot be forged (research.md
    # R11, T028). Render's X-Forwarded-For ends in a proxy address that changes per request.
    # A proxy appends what it saw, so its last entry is the trusted one; earlier can be forged.
    if config.TRUST_FORWARDED_FOR:
        cloudflare = request.headers.get("cf-connecting-ip", "").strip()
        if config.TRUST_CF_CONNECTING_IP and cloudflare:
            return cloudflare
        if forwarded := request.headers.get("x-forwarded-for"):
            return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


async def rate_limit(request: Request) -> None:
    key = (request.url.path, client_address(request))
    now = time.monotonic()
    calls = _calls[key]
    while calls and calls[0] <= now - 60:
        calls.popleft()
    global _last_sweep
    if now - _last_sweep > 60:  # once a minute, forget addresses quiet for a minute
        _last_sweep = now
        for stale in [k for k, v in _calls.items() if k != key and (not v or v[-1] <= now - 60)]:
            del _calls[stale]
    if len(calls) >= config.RATE_LIMIT_PER_MINUTE:
        raise AppError("too_many_requests", "Too many requests from your address; wait a minute.")
    calls.append(now)


# --- Genie turns (FR-016, FR-016a) -----------------------------------------------------------

IST = timezone(timedelta(hours=5, minutes=30))  # India has no daylight saving
NOT_COUNTED = ("limited", "vague", "confirm_refused")  # data-model.md "Daily count"
MINUTE = "You are sending messages quickly. Wait a minute, then try again."
DAY = "You have used today's 100 messages with Genie. They reset at midnight IST."
RESTING = "Genie is resting until tomorrow. You can still order through the API."

# ponytail: memory of one process, like _calls above; one deque per user who chatted.
_turns: dict[uuid.UUID, deque[float]] = defaultdict(deque)
_warned: set[tuple[date, int]] = set()


def day_start(at: datetime) -> datetime:
    """Midnight IST before `at`, in UTC: the daily limits reset then."""
    ist = at.astimezone(IST)
    return ist.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(UTC)


async def genie_day(session: AsyncSession, user: User) -> str | None:
    """The daily cost cap and the user's 100 a day: None if a model turn may run, else the
    fixed reply. Only turns for the model meet them, as only they spend (FR-016, FR-016a).

    Checked when the turn starts, so turns already running may finish past the cap (SC-008).
    """
    now = rules.now()
    since = day_start(now)
    spent = (
        await session.execute(
            select(func.coalesce(func.sum(Turn.cost_micro_usd), 0)).where(Turn.created_at >= since)
        )
    ).scalar_one()
    for percent in (50, 80):  # one warning each per day
        if (
            spent * 100 >= config.GENIE_DAILY_CAP * percent
            and (since.date(), percent) not in _warned
        ):
            _warned.add((since.date(), percent))
            log.warning("genie spend today is past %d%% of the daily cap", percent)
    if spent >= config.GENIE_DAILY_CAP:
        return RESTING

    counted = (
        await session.execute(
            select(func.count())
            .select_from(Turn)
            .where(
                Turn.user_id == user.id,
                Turn.created_at >= since,
                Turn.outcome.not_in(NOT_COUNTED),
            )
        )
    ).scalar_one()
    if counted >= config.GENIE_TURNS_PER_DAY:
        return DAY
    return None


def genie_minute(user: User) -> str | None:
    """20 turns a minute per user, every kind of turn (FR-016): None, or the fixed reply."""
    clock = time.monotonic()
    recent = _turns[user.id]
    while recent and recent[0] <= clock - 60:
        recent.popleft()
    if len(recent) >= config.GENIE_TURNS_PER_MINUTE:
        return MINUTE
    recent.append(clock)
    return None


def reset() -> None:
    global _last_sweep
    _calls.clear()
    _last_sweep = 0.0
    _turns.clear()
    _warned.clear()
