"""Business operations. Routes call these; the MCP server (Spec 002) will call them too."""

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy import config, rules
from twiggy.errors import AppError
from twiggy.models import Restaurant, User

_centres: dict[str, tuple[float, float]] = {}  # the dataset never changes while running


async def city_centre(session: AsyncSession, city: str) -> tuple[float, float]:
    """Mean position of the city's restaurants; stands in for an address we do not have."""
    if city not in _centres:
        lat, lng = (
            await session.execute(
                select(func.avg(Restaurant.lat), func.avg(Restaurant.lng)).where(
                    Restaurant.city == city
                )
            )
        ).one()
        if lat is None:
            raise AppError("validation_error", f"no restaurants in {city} to place a position")
        _centres[city] = (float(lat), float(lng))
    return _centres[city]


async def _check_position(session: AsyncSession, user: User) -> None:
    if user.lat is None:
        return
    clat, clng = await city_centre(session, user.city)
    if rules.haversine_km(user.lat, user.lng, clat, clng) > config.MAX_POSITION_KM:
        raise AppError(
            "validation_error",
            f"lat/lng must be within {config.MAX_POSITION_KM} km of the centre of {user.city}",
        )


async def create_user(session: AsyncSession, **fields) -> User:
    user = User(**fields)
    await _check_position(session, user)
    session.add(user)
    try:
        # the unique email constraint decides, so two racing sign-ups cannot both win
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AppError("email_taken", "That email is already registered.") from None
    return user


async def update_profile(session: AsyncSession, user: User, changes: dict) -> User:
    for name, value in changes.items():
        setattr(user, name, value)
    await _check_position(session, user)
    await session.commit()
    return user
