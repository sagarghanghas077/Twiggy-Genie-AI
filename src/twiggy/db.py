"""Database engine and session. Created on first use, so importing never needs a database."""

from collections.abc import AsyncIterator
from functools import lru_cache

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from twiggy import config


@lru_cache
def engine() -> AsyncEngine:
    if not config.DATABASE_URL:
        raise SystemExit("DATABASE_URL is not set (see .env.example)")
    # pool_pre_ping: Neon suspends idle connections; test them before use.
    return create_async_engine(config.DATABASE_URL, pool_pre_ping=True)


@lru_cache
def sessionmaker() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine(), expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    # Services commit themselves; leaving without a commit rolls back, so a refusal changes nothing.
    async with sessionmaker()() as session:
        yield session
