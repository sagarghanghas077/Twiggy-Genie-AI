"""Search and menus. Every answer is for the logged-in user: their city, diet and allergens."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy import auth, db, schemas, service
from twiggy.models import User

router = APIRouter()
Params = Annotated[schemas.SearchParams, Query()]


@router.get("/api/dishes", response_model=schemas.DishPage)
async def dishes(
    params: Params,
    user: User = Depends(auth.current_user),
    session: AsyncSession = Depends(db.get_session),
):
    return await service.search_dishes(session, user, params)


@router.get("/api/restaurants", response_model=schemas.RestaurantPage)
async def restaurants(
    params: Params,
    user: User = Depends(auth.current_user),
    session: AsyncSession = Depends(db.get_session),
):
    return await service.search_restaurants(session, user, params)


@router.get("/api/restaurants/{restaurant_id}/menu", response_model=schemas.Menu)
async def menu(
    restaurant_id: str,
    params: Params,
    user: User = Depends(auth.current_user),
    session: AsyncSession = Depends(db.get_session),
):
    return await service.get_menu(session, user, restaurant_id, params)
