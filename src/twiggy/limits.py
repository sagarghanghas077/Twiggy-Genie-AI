"""A per-address rate limit for the routes anyone can call without a token."""

import time
from collections import defaultdict, deque

from fastapi import Request

from twiggy import config
from twiggy.errors import AppError

# ponytail: memory of one process, reset on restart; fine for one Render instance. Move to
# Postgres or Redis if the service ever runs more than one instance.
_calls: dict[tuple[str, str], deque[float]] = defaultdict(deque)
_last_sweep = 0.0


def client_address(request: Request) -> str:
    # Without a proxy anyone can send this header, so it is used only when configured. A proxy
    # appends the address it saw, so the last entry is the trusted one; earlier ones can be forged.
    forwarded = request.headers.get("x-forwarded-for")
    if config.TRUST_FORWARDED_FOR and forwarded:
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


def reset() -> None:
    global _last_sweep
    _calls.clear()
    _last_sweep = 0.0
