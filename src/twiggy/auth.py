"""Passwords, tokens and the current-user dependency."""

import asyncio
import hashlib
import secrets
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, Header
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy import db, rules
from twiggy.errors import AppError
from twiggy.models import ApiToken, User

_hasher = PasswordHasher()  # argon2-cffi defaults
# Checked when the email is unknown, so "no such user" costs the same time as "wrong password".
_DUMMY_HASH = _hasher.hash("not-a-real-password")


async def hash_password(password: str) -> str:
    # Argon2 takes tens of milliseconds of CPU; a thread keeps the event loop free
    return await asyncio.to_thread(_hasher.hash, password)


def _verify(password_hash: str | None, password: str) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerificationError, InvalidHashError):
        return False


async def verify_password(password_hash: str | None, password: str) -> bool:
    return await asyncio.to_thread(_verify, password_hash, password)


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def issue_token(session: AsyncSession, user: User, lifetime: timedelta) -> str:
    """Make a token for the user. Only its SHA-256 is stored; the caller must commit."""
    await session.execute(
        delete(ApiToken).where(ApiToken.user_id == user.id, ApiToken.expires_at <= rules.now())
    )
    token = secrets.token_urlsafe(32)
    session.add(
        ApiToken(user_id=user.id, token_hash=_digest(token), expires_at=rules.now() + lifetime)
    )
    return token


def bearer(authorization: str | None) -> str | None:
    """The token from an 'Authorization: Bearer <token>' value, or None."""
    scheme, _, token = (authorization or "").partition(" ")
    return token.strip() if scheme.lower() == "bearer" and token.strip() else None


async def user_for_token(session: AsyncSession, token: str) -> User | None:
    """The one token check (REST and /mcp): known, not expired, and whose user."""
    return (
        await session.execute(
            select(User)
            .join(ApiToken, ApiToken.user_id == User.id)
            .where(ApiToken.token_hash == _digest(token), ApiToken.expires_at > rules.now())
        )
    ).scalar_one_or_none()


async def revoke(session: AsyncSession, token: str) -> None:
    """Log out: this token stops working at once, on REST and /mcp. Other tokens stay."""
    await session.execute(delete(ApiToken).where(ApiToken.token_hash == _digest(token)))
    await session.commit()


async def current_user(
    authorization: str | None = Header(default=None),
    session: AsyncSession = Depends(db.get_session),
) -> User:
    token = bearer(authorization)
    if token is None:
        raise AppError("unauthorized", "Send your token as 'Authorization: Bearer <token>'.")
    user = await user_for_token(session, token)
    if user is None:
        raise AppError("unauthorized", "That token is not valid or has expired.")
    return user
