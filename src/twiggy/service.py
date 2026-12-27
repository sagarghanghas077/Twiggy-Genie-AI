"""Business operations. The REST routes and the MCP tools both call these."""

import secrets
import uuid
from datetime import time, timedelta

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy import config, rules, schemas
from twiggy.errors import AppError
from twiggy.models import CartItem, Confirmation, Dish, Order, OrderItem, Restaurant, User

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
    await lock_user(session, user)  # waits for any cart change or order in progress
    if "city" in changes and changes["city"] != user.city and user.lat is not None:
        if "lat" not in changes:
            raise AppError(
                "validation_error",
                "Your saved lat/lng is in your old city: send a new lat/lng, or null for both.",
            )
    for name, value in changes.items():
        setattr(user, name, value)
    await _check_position(session, user)
    await session.commit()
    return user


async def create_eval_user(session: AsyncSession, **fields) -> User:
    """A throwaway user for a test token: no password, so it can never log in.

    Test users whose single token has expired are deleted here, so the table stays small.
    """
    cutoff = rules.now() - timedelta(hours=config.EVAL_TOKEN_HOURS)
    await session.execute(delete(User).where(User.is_eval, User.created_at < cutoff))
    # Over the cap, the oldest test users make room. A flood therefore cannot lock others out,
    # and per-caller flooding is slowed by the rate limit on the route.
    oldest = (
        select(User.id)
        .where(User.is_eval)
        .order_by(User.created_at.desc())
        .offset(config.EVAL_USER_CAP - 1)
    )
    await session.execute(delete(User).where(User.id.in_(oldest)))
    email = f"eval-{secrets.token_hex(8)}@eval.invalid"
    clock = fields.pop("clock", None)  # only test users may fix the meal slot's clock
    fields["fixed_clock"] = time.fromisoformat(clock) if clock else None
    return await create_user(session, email=email, is_eval=True, name="Eval user", **fields)


# --- catalogue ---------------------------------------------------------------------------------

REFUSE_TEXT = {"wrong_city": "wrong city", "restaurant_closed": "restaurant closed"}
CLOSED_NOTE = "Closed now: its dishes cannot be ordered."


async def user_position(session: AsyncSession, user: User) -> tuple[float, float]:
    """Where food is delivered: the saved position, else the centre of the user's city."""
    if user.lat is not None:
        return user.lat, user.lng
    return await city_centre(session, user.city)


def dish_view(user: User, dish: Dish, restaurant: Restaurant, position) -> schemas.DishOut:
    """A dish as one user sees it: ETA, and whether and why they cannot order it."""
    reasons = rules.hide_reasons(user, dish)
    code = rules.refuse_code(user, restaurant)
    if code:
        reasons.append(REFUSE_TEXT[code])
    km = rules.haversine_km(restaurant.lat, restaurant.lng, *position)
    return schemas.DishOut.model_validate(
        {
            **{c: getattr(dish, c) for c in schemas.DishOut.model_fields if hasattr(dish, c)},
            "eta_minutes": rules.eta_minutes(dish.prep_minutes, km),
            "orderable": not reasons,
            "blocked_reasons": reasons,
        }
    )


def _plain_text(word: str) -> str:
    """A cuisine word with case, surrounding spaces and a trailing "s" ignored."""
    return word.strip().lower().rstrip("s")


def _plain(column):
    """_plain_text in SQL."""
    return func.rtrim(func.lower(func.trim(column)), "s")


def _name_first(q: str | None):
    """Sort key: dishes whose name holds the free text first, then by rating, then id."""
    text = (q or "").casefold()
    return lambda d: (not (text and text in d.name.casefold()), -d.rating, d.id)


def _like(q: str) -> str:
    """A LIKE pattern for text containing q, with q's own wildcards escaped."""
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


async def _matching(
    session: AsyncSession,
    user: User,
    p: schemas.SearchParams,
    restaurant_id: str | None = None,
    rating_of=Dish.rating,
    hidden: set[str] | None = None,
) -> list[tuple[schemas.DishOut, Restaurant]]:
    """The one filter builder. Simple filters run in SQL; the safety rules and ETA run in
    Python through rules.py, so there is one copy of each rule. `hidden` collects why matching
    dishes were left out as unsafe, for unsafe_note.

    ponytail: filters a city's 500 dishes in Python; push ETA into SQL if the catalogue grows.
    """
    stmt = select(Dish, Restaurant).join(Restaurant, Dish.restaurant_id == Restaurant.id)
    if restaurant_id:
        stmt = stmt.where(Dish.restaurant_id == restaurant_id)
    else:
        stmt = stmt.where(Restaurant.city == (p.city or user.city))
    if p.q:
        like = _like(p.q)
        named = [Dish.name.ilike(like, escape="\\"), Restaurant.name.ilike(like, escape="\\")]
        if not restaurant_id:  # a whole cuisine word too: no dish is named "dessert"
            named.append(_plain(Restaurant.cuisine) == _plain_text(p.q))
        stmt = stmt.where(or_(*named))
    if p.cuisine:  # "dessert", "Desserts" and " DESSERT " all match "Desserts"
        stmt = stmt.where(_plain(Restaurant.cuisine) == _plain_text(p.cuisine))
    if p.max_price is not None:
        stmt = stmt.where(Dish.price <= p.max_price)
    if p.min_rating is not None:
        stmt = stmt.where(rating_of >= p.min_rating)
    if p.min_spice is not None:
        stmt = stmt.where(Dish.spice_level >= p.min_spice)
    if p.max_spice is not None:
        stmt = stmt.where(Dish.spice_level <= p.max_spice)
    if p.veg_only:
        stmt = stmt.where(Dish.veg_type == "veg")

    position = await user_position(session, user)
    found = []
    for dish, restaurant in (await session.execute(stmt)).all():
        view = dish_view(user, dish, restaurant, position)
        if p.max_eta is not None and view.eta_minutes > p.max_eta:
            continue  # first: a dish too far away is not "left out as unsafe"
        stated = sorted(set(dish.allergens) & set(p.exclude_allergens))
        if stated:  # an allergy the user mentioned in chat: always hidden (GEN-28)
            if hidden is not None:
                hidden.update(
                    f"contains {a}, which the user said they are allergic to" for a in stated
                )
            continue
        reasons = rules.hide_reasons(user, dish)
        if reasons and not p.include_blocked:  # unsafe for this user: hidden unless asked for
            if hidden is not None:
                hidden.update(reasons)
            continue
        found.append((view, restaurant))
    found.sort(key=lambda pair: (-pair[0].rating, pair[0].id))  # stable paging
    return found


def unsafe_note(hidden: set[str], some_safe: bool) -> str:
    """Matching dishes were left out as unsafe (GEN-28, GEN-08). A plain fact, also shown to
    REST clients; what Genie does with it is in its prompt. Built only from our own reason
    strings (the profile's and the chat's allergens are from rules.ALLERGENS), never from
    dataset text."""
    which = "Some matching dishes were" if some_safe else "Matching dishes exist, but all were"
    return f"{which} left out as unsafe for this user: {'; '.join(sorted(hidden))}."


async def search_dishes(
    session: AsyncSession, user: User, p: schemas.SearchParams
) -> schemas.DishPage:
    found = await _matching(session, user, p)
    fit = _name_first(p.q)  # a cuisine word matches whole restaurants: named dishes first
    found.sort(key=lambda pair: fit(pair[0]))
    page = found[p.offset : p.offset + p.limit]
    return schemas.DishPage(items=[view for view, _ in page], total=len(found))


async def search_restaurants(
    session: AsyncSession, user: User, p: schemas.SearchParams, top_dishes: int = 0
) -> schemas.RestaurantPage | schemas.McpRestaurantPage:
    """Restaurants with at least one matching dish. min_rating is the restaurant's rating here.

    With top_dishes (the MCP tool), each hit also lists that many of its matching dishes: those
    whose name contains the free text first, then by rating, then id. They need no extra check:
    without include_blocked, _matching has already dropped every dish unsafe for this user.
    """
    hits: dict[str, dict] = {}
    views: dict[str, list[schemas.DishOut]] = {}
    hidden: set[str] = set()
    for view, restaurant in await _matching(
        session, user, p, rating_of=Restaurant.rating, hidden=hidden
    ):
        views.setdefault(restaurant.id, []).append(view)
        hit = hits.setdefault(
            restaurant.id,
            {
                **schemas.RestaurantOut.model_validate(restaurant).model_dump(),
                "matching_dishes": 0,
                "eta_minutes": view.eta_minutes,
                "message": None if restaurant.is_open else CLOSED_NOTE,
            },
        )
        hit["matching_dishes"] += 1
        hit["eta_minutes"] = min(hit["eta_minutes"], view.eta_minutes)
    ordered = sorted(hits.values(), key=lambda h: (-h["rating"], h["id"]))
    page = ordered[p.offset : p.offset + p.limit]
    if hidden and (p.q or not ordered):  # a named dish left out, or nothing safe at all
        message = unsafe_note(hidden, some_safe=bool(ordered))
    elif ordered or not p.q or p.city:
        message = None
    else:
        message = await _elsewhere(session, user, p.q)
    if top_dishes:
        fit = _name_first(p.q)
        return schemas.McpRestaurantPage(
            items=[
                schemas.RestaurantHitWithDishes(
                    **h,
                    dishes=[
                        schemas.DishBrief.model_validate(d.model_dump())
                        for d in sorted(views[h["id"]], key=fit)[:top_dishes]
                    ],
                )
                for h in page
            ],
            total=len(ordered),
            message=message,
        )
    return schemas.RestaurantPage(
        items=[schemas.RestaurantHit.model_validate(h) for h in page],
        total=len(ordered),
        message=message,
    )


async def _elsewhere(session: AsyncSession, user: User, q: str) -> str | None:
    """Nothing matched: say if a restaurant by that name is only in other cities. If the user's
    city has one, a filter hid it, and this says nothing. Only city names go in the message,
    never dataset text: the model relays it as ours."""
    cities = (
        await session.scalars(
            select(Restaurant.city)
            .where(Restaurant.name.ilike(_like(q), escape="\\"))
            .distinct()
            .order_by(Restaurant.city)
        )
    ).all()
    if not cities or user.city in cities:
        return None
    return (
        f"No match in {user.city}. A restaurant with that name is in {', '.join(cities)}, "
        "which is not the user's city, so it cannot deliver to them."
    )


async def get_menu(
    session: AsyncSession, user: User, restaurant_id: str, p: schemas.SearchParams
) -> schemas.Menu:
    """All matching dishes of one restaurant (a menu is 25 dishes, so no paging).
    The city filter does not apply: the restaurant is named, and its city is shown per dish."""
    restaurant = await session.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise AppError("not_found", f"No restaurant with id {restaurant_id}.")
    hidden: set[str] = set()
    found = await _matching(session, user, p, restaurant_id=restaurant_id, hidden=hidden)
    notes = [] if restaurant.is_open else [CLOSED_NOTE]
    if hidden and (p.q or not found):
        notes.append(unsafe_note(hidden, some_safe=bool(found)))
    return schemas.Menu(
        restaurant=schemas.RestaurantOut.model_validate(restaurant),
        dishes=[view for view, _ in found],
        message=" ".join(notes) or None,
        note=schemas.BLOCKED_NOTE if p.include_blocked else schemas.SAFE_NOTE,
    )


# --- cart --------------------------------------------------------------------------------------


async def lock_user(session: AsyncSession, user: User) -> None:
    """Hold the user's row until commit, so two cart changes (or a change and an order) for the
    same user run one after the other. This is what keeps a cart to one restaurant."""
    # populate_existing: re-read the profile under the lock, so a change committed by another
    # request a moment ago (a new allergy, say) is what the checks below see
    await session.execute(
        select(User)
        .where(User.id == user.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


async def cart_rows(session: AsyncSession, user: User) -> list[tuple[CartItem, Dish, Restaurant]]:
    stmt = (
        select(CartItem, Dish, Restaurant)
        .join(Dish, CartItem.dish_id == Dish.id)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .where(CartItem.user_id == user.id)
        .order_by(CartItem.added_at, CartItem.dish_id)
    )
    return list((await session.execute(stmt)).all())


async def view_cart(session: AsyncSession, user: User) -> schemas.CartOut:
    rows = await cart_rows(session, user)
    lines = [
        schemas.CartLine(
            dish_id=dish.id,
            name=dish.name,
            unit_price=dish.price,
            quantity=item.quantity,
            line_total=dish.price * item.quantity,
        )
        for item, dish, _ in rows
    ]
    total = sum(line.line_total for line in lines)
    over, over_by = rules.over_budget(total, user.budget)
    restaurant, eta = None, None
    notes = [f"Over the budget by {over_by}."] if over else []
    if rows:
        r = rows[0][2]
        restaurant = schemas.CartRestaurant(id=r.id, name=r.name, is_open=r.is_open)
        km = rules.haversine_km(r.lat, r.lng, *await user_position(session, user))
        eta = rules.eta_minutes(max(dish.prep_minutes for _, dish, _ in rows), km)
        if not r.is_open:  # no dataset text in a message: the model relays it as ours
            notes.append("The restaurant in your cart is closed now; this cart cannot be ordered.")
    return schemas.CartOut(
        restaurant=restaurant,
        items=lines,
        total=total,
        eta_minutes=eta,
        budget=user.budget,
        over_budget=over,
        over_by=over_by,
        message=" ".join(notes) or None,
    )


def _check_quantity(quantity: int) -> None:
    if quantity > config.MAX_QUANTITY:
        raise AppError(
            "quantity_limit", f"At most {config.MAX_QUANTITY} of one dish; asked for {quantity}."
        )


async def check_orderable(
    session: AsyncSession, user: User, dish: Dish, avoid: list[str] = ()
) -> Restaurant:
    """Refuse a dish this user may not order now: wrong city, closed, or unsafe for them.
    `avoid`: allergens the user named in chat, not saved in the profile (GEN-28).

    Messages name ids, never dataset names: an assistant relays a message as the server's own
    words, and a name is untrusted text."""
    restaurant = await session.get(Restaurant, dish.restaurant_id)
    code = rules.refuse_code(user, restaurant)
    if code == "wrong_city":
        raise AppError(
            "wrong_city",
            f"Restaurant {restaurant.id} is in {restaurant.city}; you are in {user.city}.",
        )
    if code == "restaurant_closed":
        raise AppError("restaurant_closed", f"Restaurant {restaurant.id} is closed right now.")
    reasons = rules.hide_reasons(user, dish) + [
        f"contains {a}, which the user said they are allergic to"
        for a in dish.allergens
        if a in avoid and a not in user.allergens
    ]
    if reasons:
        raise AppError("dish_blocked", f"Dish {dish.id}: {', '.join(reasons)}.")
    return restaurant


async def _void_confirmations(session: AsyncSession, user: User) -> None:
    """Any cart change ends the user's open confirmation ids: placing with one now fails with
    cart_changed (step 4), even if the cart is changed back. Ids that already made an order
    are unaffected, because step 2 returns that order before the hash is looked at."""
    await session.execute(
        update(Confirmation).where(Confirmation.user_id == user.id).values(cart_hash="void")
    )


async def add_item(
    session: AsyncSession,
    user: User,
    dish_id: str,
    quantity: int,
    replace: bool = False,
    avoid: list[str] = (),
):
    """Add a dish. With replace, empty the cart first: every check runs before anything is
    written, so a refused dish leaves the old cart as it was."""
    await lock_user(session, user)
    dish = await session.get(Dish, dish_id)
    if dish is None:
        raise AppError("not_found", f"No dish with id {dish_id}.")
    restaurant = await check_orderable(session, user, dish, avoid)
    if replace:
        _check_quantity(quantity)
        await session.execute(delete(CartItem).where(CartItem.user_id == user.id))
        session.add(CartItem(user_id=user.id, dish_id=dish.id, quantity=quantity))
        await _void_confirmations(session, user)
        await session.commit()
        return await view_cart(session, user)

    rows = await cart_rows(session, user)
    if rows and rows[0][2].id != restaurant.id:
        first = rows[0][2]
        raise AppError(
            "other_restaurant_in_cart",
            f"Your cart has dishes from restaurant {first.id}. "
            "Clear the cart to order from another restaurant.",
        )
    existing = next((item for item, _, _ in rows if item.dish_id == dish.id), None)
    new_quantity = (existing.quantity if existing else 0) + quantity
    _check_quantity(new_quantity)
    if existing:
        existing.quantity = new_quantity
    else:
        session.add(CartItem(user_id=user.id, dish_id=dish.id, quantity=quantity))
    await _void_confirmations(session, user)
    await session.commit()
    return await view_cart(session, user)


async def _cart_item(session: AsyncSession, user: User, dish_id: str) -> CartItem:
    item = await session.get(CartItem, (user.id, dish_id))
    if item is None:
        raise AppError("not_found", f"{dish_id} is not in your cart.")
    return item


async def set_quantity(session: AsyncSession, user: User, dish_id: str, quantity: int):
    await lock_user(session, user)
    item = await _cart_item(session, user, dish_id)
    if quantity == 0:
        await session.delete(item)  # removing is always allowed, even an unsafe dish
    else:
        _check_quantity(quantity)
        if quantity > item.quantity:
            # more of it is a new order of it: the profile or the restaurant may have changed
            await check_orderable(session, user, await session.get(Dish, dish_id))
        item.quantity = quantity
    await _void_confirmations(session, user)
    await session.commit()
    return await view_cart(session, user)


async def remove_item(session: AsyncSession, user: User, dish_id: str):
    return await set_quantity(session, user, dish_id, 0)


async def clear_cart(session: AsyncSession, user: User):
    await lock_user(session, user)
    await session.execute(delete(CartItem).where(CartItem.user_id == user.id))
    await _void_confirmations(session, user)
    await session.commit()
    return await view_cart(session, user)


# --- orders ------------------------------------------------------------------------------------


async def _checked_cart(
    session: AsyncSession, user: User, avoid: list[str] = ()
) -> schemas.CartOut:
    """The cart as it is now, with every safety rule run again on every line."""
    rows = await cart_rows(session, user)
    if not rows:
        raise AppError("cart_empty", "Your cart is empty.")
    for _, dish, _ in rows:
        await check_orderable(session, user, dish, avoid)
    return await view_cart(session, user)


def _hash(cart: schemas.CartOut) -> str:
    return rules.cart_hash(cart.restaurant.id, cart.items)


async def _new_confirmation(
    session: AsyncSession, user: User, cart: schemas.CartOut, kind: str, parent_id=None
) -> Confirmation:
    confirmation = Confirmation(
        id="cnf_" + secrets.token_urlsafe(16),
        user_id=user.id,
        kind=kind,
        parent_id=parent_id,
        cart_hash=_hash(cart),
        total=cart.total,
        expires_at=rules.now() + timedelta(minutes=config.CONFIRMATION_MINUTES),
    )
    session.add(confirmation)
    return confirmation


async def preview_order(
    session: AsyncSession, user: User, avoid: list[str] = ()
) -> schemas.Preview:
    await lock_user(session, user)  # a cart change waits, so its voiding sees this confirmation
    cart = await _checked_cart(session, user, avoid)
    confirmation = await _new_confirmation(session, user, cart, "first")
    await session.commit()

    high = cart.total > config.HIGH_VALUE_RUPEES
    notes = []
    if cart.over_budget:
        notes.append(
            f"Over the user's budget by {cart.over_by}. "
            "Tell the user and get a clear yes before placing."
        )
    if high:
        notes.append(
            f"Total is above {config.HIGH_VALUE_RUPEES:,}: placing will ask for a second "
            "confirmation, and the user must say yes again."
        )
    return schemas.Preview(
        confirmation_id=confirmation.id,
        expires_at=confirmation.expires_at,
        restaurant=cart.restaurant,
        items=cart.items,
        total=cart.total,
        eta_minutes=cart.eta_minutes,
        requires_second_confirmation=high,
        over_budget=cart.over_budget,
        budget=cart.budget,
        over_by=cart.over_by,
        message=" ".join(notes) or None,
    )


async def _order_out(session: AsyncSession, order: Order) -> schemas.OrderOut:
    restaurant = await session.get(Restaurant, order.restaurant_id)
    items = (
        await session.execute(
            select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.dish_id)
        )
    ).scalars()
    if order.cancelled_at:
        status = "CANCELLED"
    else:
        status = rules.status_at(order.placed_at, rules.now(), config.ORDER_STEP_SECONDS)
    return schemas.OrderOut(
        id=order.id,
        status=status,
        restaurant=schemas.OrderRestaurant(id=restaurant.id, name=restaurant.name),
        items=[
            schemas.CartLine(
                dish_id=i.dish_id,
                name=i.name,
                unit_price=i.unit_price,
                quantity=i.quantity,
                line_total=i.unit_price * i.quantity,
            )
            for i in items
        ],
        total=order.total,
        eta_minutes=order.eta_minutes,
        placed_at=order.placed_at,
        cancelled_at=order.cancelled_at,
    )


async def _order_for(session: AsyncSession, confirmation_id: str) -> Order | None:
    stmt = select(Order).where(Order.confirmation_id == confirmation_id)
    return (await session.execute(stmt)).scalar_one_or_none()


async def _placed(session: AsyncSession, order: Order) -> schemas.PlaceOut:
    return schemas.PlaceOut(status="placed", order=await _order_out(session, order))


async def place_order(
    session: AsyncSession, user: User, confirmation_id: str, avoid: list[str] = ()
) -> schemas.PlaceOut:
    """The six steps of research.md (Confirmation flow), in this order."""
    await lock_user(session, user)

    # 1. unknown and another user's id get the same answer, so ids cannot be probed
    confirmation = await session.get(Confirmation, confirmation_id)
    if confirmation is None or confirmation.user_id != user.id:
        raise AppError("invalid_confirmation", "That confirmation id is not valid. Preview again.")

    # 2. the id already made an order: that order, never a second one (the cart is empty now)
    existing = await _order_for(session, confirmation.id)
    if existing:
        return await _placed(session, existing)
    if confirmation.kind == "first":
        child = (
            await session.execute(
                select(Confirmation.id).where(Confirmation.parent_id == confirmation.id)
            )
        ).scalar_one_or_none()
        if child and await _order_for(session, child):
            # spent through its second id: never offer that second id again for a new cart
            raise AppError(
                "invalid_confirmation", "That confirmation was already used. Preview again."
            )

    # 3. expired
    if confirmation.expires_at <= rules.now():
        raise AppError("confirmation_expired", "That confirmation has expired. Preview again.")

    # 4. the cart must be what was confirmed, and still safe (a specific rule is named first)
    cart = await _checked_cart(session, user, avoid)
    if _hash(cart) != confirmation.cart_hash or cart.total != confirmation.total:
        raise AppError(
            "cart_changed", "The cart or a price changed since the preview. Preview again."
        )

    # 5. above 2,000 the first id only buys a second confirmation, never an order
    if confirmation.kind == "first" and cart.total > config.HIGH_VALUE_RUPEES:
        second = (
            await session.execute(
                select(Confirmation).where(Confirmation.parent_id == confirmation.id)
            )
        ).scalar_one_or_none()
        if second and second.expires_at <= rules.now():
            await session.delete(second)  # stale: replace it
            await session.flush()
            second = None
        if second is None:
            second = await _new_confirmation(session, user, cart, "second", confirmation.id)
        await session.commit()
        return schemas.PlaceOut(
            status="second_confirmation_required",
            total=cart.total,
            confirmation_id=second.id,
            expires_at=second.expires_at,
            over_budget=cart.over_budget,
            over_by=cart.over_by,
            message=(
                (f"Over the user's budget by {cart.over_by}. " if cart.over_budget else "")
                + f"Total is above {config.HIGH_VALUE_RUPEES:,}. Ask the user again, then call "
                "place with this new confirmation_id."
            ),
        )

    # 6. the order: items copied, cart cleared, all in one transaction
    order = Order(
        user_id=user.id,
        restaurant_id=cart.restaurant.id,
        total=cart.total,
        eta_minutes=cart.eta_minutes,
        placed_at=rules.now(),
        confirmation_id=confirmation.id,
    )
    session.add(order)
    try:
        await session.flush()  # orders.confirmation_id is unique: a racing twin fails here
    except IntegrityError:
        await session.rollback()
        return await _placed(session, await _order_for(session, confirmation_id))
    session.add_all(
        OrderItem(
            order_id=order.id,
            dish_id=line.dish_id,
            name=line.name,
            unit_price=line.unit_price,
            quantity=line.quantity,
        )
        for line in cart.items
    )
    await session.execute(delete(CartItem).where(CartItem.user_id == user.id))
    await session.commit()
    return await _placed(session, order)


async def list_orders(session: AsyncSession, user: User, limit: int = 5) -> schemas.OrderList:
    orders = (
        await session.execute(
            select(Order)
            .where(Order.user_id == user.id)
            .order_by(Order.placed_at.desc(), Order.id)
            .limit(limit)
        )
    ).scalars()
    return schemas.OrderList(items=[await _order_out(session, o) for o in orders])


async def _own_order(session: AsyncSession, user: User, order_id) -> Order:
    try:
        order_id = uuid.UUID(str(order_id))
    except ValueError:  # the MCP tools take any string: a made-up id is simply not found
        raise AppError("not_found", "No such order.") from None
    order = await session.get(Order, order_id)
    if order is None or order.user_id != user.id:
        raise AppError("not_found", "No such order.")
    return order


async def get_order(session: AsyncSession, user: User, order_id) -> schemas.OrderOut:
    return await _order_out(session, await _own_order(session, user, order_id))


async def cancel_order(session: AsyncSession, user: User, order_id) -> schemas.OrderOut:
    await lock_user(session, user)
    order = await _own_order(session, user, order_id)
    if order.cancelled_at:  # cancelling twice is not an error: same result
        return await _order_out(session, order)
    now = rules.now()
    if not rules.can_cancel(order.placed_at, now, config.ORDER_STEP_SECONDS):
        status = rules.status_at(order.placed_at, now, config.ORDER_STEP_SECONDS)
        raise AppError(
            "order_not_cancellable", f"The order is {status}; it can be cancelled up to PREPARING."
        )
    order.cancelled_at = now
    await session.commit()
    return await _order_out(session, order)
