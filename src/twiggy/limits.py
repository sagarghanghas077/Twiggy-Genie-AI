"""Rate limits: per address for the routes anyone can call, per user and per day for Genie."""

import logging
import math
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
_calls: dict[tuple[str, str], deque[float]] = defaultdict(deque)  # (route, address), a minute
_hourly: dict[str, deque[float]] = defaultdict(deque)  # address -> test tokens, an hour
_refused: dict[tuple, int] = {}  # (window seconds, store key) -> refusals since the first logged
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


def _masked(address: str) -> str:
    """Enough of an address to spot a pattern in the logs, never the whole of it."""
    if ":" in address:  # IPv6: the first two groups
        return ":".join(address.split(":")[:2]) + ":…"
    return ".".join(address.split(".")[:2]) + ".x.x"


def _sweep(now: float) -> None:
    """Once a minute, forget addresses with no call left inside their window."""
    global _last_sweep
    if now - _last_sweep <= 60:
        return
    _last_sweep = now
    for store, seconds in ((_calls, 60), (_hourly, 3600)):
        for stale in [k for k, v in store.items() if not v or v[-1] <= now - seconds]:
            del store[stale]
            _log_refused(seconds, stale)  # the caller went quiet: say how many were refused


def _address(key) -> str:
    return key[1] if isinstance(key, tuple) else key  # (route, address) or address


def _log_refused(seconds: int, key) -> None:
    """When a window resets, one line with how many calls it refused, if any."""
    if n := _refused.pop((seconds, key), 0):
        window = "a minute" if seconds == 60 else "an hour"
        log.warning(
            "too_many_requests: %d refused in %s from %s", n, window, _masked(_address(key))
        )


def _check(store: dict, key, now: float, seconds: int, limit: int) -> deque[float]:
    """Refuse when the rolling window already holds `limit` calls. Retry-After is the wait
    until the oldest call leaves the window, the moment a slot frees up. Only the first
    refusal in a window is logged, so a flood cannot fill the log; the count follows when the
    window resets. Returns the window's calls, for the caller to append to."""
    calls = store[key]
    while calls and calls[0] <= now - seconds:
        calls.popleft()
    if len(calls) < limit:
        _log_refused(seconds, key)
        return calls
    # A limit of 0 closes the route: no call to wait out, so the whole window.
    wait = max(1, math.ceil(calls[0] + seconds - now)) if calls else seconds
    first = (seconds, key) not in _refused
    _refused[seconds, key] = _refused.get((seconds, key), 0) + 1
    if first:
        window = "a minute" if seconds == 60 else "an hour"
        log.warning("too_many_requests: over %d %s from %s", limit, window, _masked(_address(key)))
    raise AppError(
        "too_many_requests",
        f"Too many requests from your address; try again in {wait} seconds.",
        headers={"Retry-After": str(wait)},
    )


async def rate_limit(request: Request) -> None:
    """30 a minute per address on each open route (sign-up, login)."""
    address, now = client_address(request), time.monotonic()
    _sweep(now)
    _check(_calls, (request.url.path, address), now, 60, config.RATE_LIMIT_PER_MINUTE).append(now)


async def eval_token_limit(request: Request) -> None:
    """The per-minute limit plus EVAL_TOKEN_HOURLY_LIMIT in any rolling hour (FR-016b). A call
    is counted only once both allow it, so a refused call uses up neither."""
    address, now = client_address(request), time.monotonic()
    _sweep(now)
    minute = _check(_calls, (request.url.path, address), now, 60, config.RATE_LIMIT_PER_MINUTE)
    hour = _check(_hourly, address, now, 3600, config.EVAL_TOKEN_HOURLY_LIMIT)
    minute.append(now)
    hour.append(now)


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
    _hourly.clear()
    _refused.clear()
    _last_sweep = 0.0
    _turns.clear()
    _warned.clear()
