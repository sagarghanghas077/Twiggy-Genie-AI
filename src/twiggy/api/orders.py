"""Preview, place, track and cancel. Placing needs a confirmation id from a preview."""

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy import auth, db, schemas, service
from twiggy.models import User

router = APIRouter(prefix="/api/orders")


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


@router.post("/{order_id}/cancel", response_model=schemas.OrderOut)
async def cancel(
    order_id: uuid.UUID,
    user: User = Depends(auth.current_user),
    session: AsyncSession = Depends(db.get_session),
):
    return await service.cancel_order(session, user, order_id)
