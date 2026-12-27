"""Sign up, log in and the profile."""

from datetime import timedelta

from fastapi import APIRouter, Depends, Header
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy import auth, config, db, limits, schemas, service
from twiggy.errors import AppError
from twiggy.models import User

router = APIRouter()


@router.post("/api/auth/signup", dependencies=[Depends(limits.rate_limit)])
async def signup(body: schemas.SignupIn, session: AsyncSession = Depends(db.get_session)):
    fields = body.model_dump()
    fields["password_hash"] = await auth.hash_password(fields.pop("password"))
    user = await service.create_user(session, **fields)
    token = await auth.issue_token(session, user, timedelta(days=config.LOGIN_TOKEN_DAYS))
    await session.commit()
    return schemas.AuthOut(token=token, user=schemas.UserOut.model_validate(user))


@router.post("/api/auth/login", dependencies=[Depends(limits.rate_limit)])
async def login(body: schemas.LoginIn, session: AsyncSession = Depends(db.get_session)):
    user = (
        await session.execute(select(User).where(User.email == body.email))
    ).scalar_one_or_none()
    # one answer for "no such email", "wrong password" and "this user has no password"
    if not await auth.verify_password(user.password_hash if user else None, body.password):
        raise AppError("invalid_credentials", "Email or password is wrong.")
    token = await auth.issue_token(session, user, timedelta(days=config.LOGIN_TOKEN_DAYS))
    await session.commit()
    return schemas.AuthOut(token=token, user=schemas.UserOut.model_validate(user))


@router.post("/api/auth/logout")
async def logout(
    user: User = Depends(auth.current_user),  # an unknown or expired token is 401, as anywhere
    authorization: str | None = Header(default=None),
    session: AsyncSession = Depends(db.get_session),
):
    await auth.revoke(session, auth.bearer(authorization))
    return {"status": "logged_out"}


@router.get("/api/me", response_model=schemas.UserOut)
async def me(user: User = Depends(auth.current_user)):
    return user


@router.put("/api/me", response_model=schemas.UserOut)
async def update_me(
    body: schemas.ProfileUpdate,
    user: User = Depends(auth.current_user),
    session: AsyncSession = Depends(db.get_session),
):
    return await service.update_profile(session, user, body.model_dump(exclude_unset=True))


@router.post("/api/eval/token", dependencies=[Depends(limits.eval_token_limit)])
async def eval_token(body: schemas.EvalTokenIn, session: AsyncSession = Depends(db.get_session)):
    """Fixed by the brief: the answer has exactly one key, `token`."""
    # Open by design (the judges call it). Limited per address, and the oldest test users
    # make room beyond config.EVAL_USER_CAP, so nobody can lock the endpoint for others.
    user = await service.create_eval_user(session, **body.model_dump())
    token = await auth.issue_token(session, user, timedelta(hours=config.EVAL_TOKEN_HOURS))
    await session.commit()
    return {"token": token}
