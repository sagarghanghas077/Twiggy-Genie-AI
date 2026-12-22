"""The cart. One per user, one restaurant at a time; every safety rule is checked on add."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy import auth, db, schemas, service
from twiggy.models import User

router = APIRouter(prefix="/api/cart")


@router.get("", response_model=schemas.CartOut)
async def view(
    user: User = Depends(auth.current_user), session: AsyncSession = Depends(db.get_session)
):
    return await service.view_cart(session, user)


@router.post("/items", response_model=schemas.CartOut)
async def add(
    body: schemas.AddItemIn,
    user: User = Depends(auth.current_user),
    session: AsyncSession = Depends(db.get_session),
):
    return await service.add_item(session, user, body.dish_id, body.quantity)


@router.patch("/items/{dish_id}", response_model=schemas.CartOut)
async def change(
    dish_id: str,
    body: schemas.SetQuantityIn,
    user: User = Depends(auth.current_user),
    session: AsyncSession = Depends(db.get_session),
):
    return await service.set_quantity(session, user, dish_id, body.quantity)


@router.delete("/items/{dish_id}", response_model=schemas.CartOut)
async def remove(
    dish_id: str,
    user: User = Depends(auth.current_user),
    session: AsyncSession = Depends(db.get_session),
):
    return await service.remove_item(session, user, dish_id)


@router.delete("", response_model=schemas.CartOut)
async def clear(
    user: User = Depends(auth.current_user), session: AsyncSession = Depends(db.get_session)
):
    return await service.clear_cart(session, user)
