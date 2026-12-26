"""Preview, place, track and cancel: the confirmation rules and the order lifecycle."""

import asyncio
import json

from sqlalchemy import func, select, update

from twiggy import config
from twiggy.models import Dish, Order, Restaurant

RESTAURANTS = {
    r["id"]: r for r in json.loads((config.DATA_DIR / "restaurants.json").read_text("utf-8"))
}
DISHES = json.loads((config.DATA_DIR / "dishes.json").read_text("utf-8"))
OPEN_BLR = [
    d
    for d in DISHES
    if RESTAURANTS[d["restaurant_id"]]["city"] == "Bengaluru"
    and RESTAURANTS[d["restaurant_id"]]["is_open"]
]


def cart_for(target):
    """(dish id, quantity) lines from one open Bengaluru restaurant adding up to `target`."""
    for a in OPEN_BLR:
        if target % a["price"] == 0 and target // a["price"] <= 20:
            return [(a["id"], target // a["price"])]
    for a in OPEN_BLR:
        for b in OPEN_BLR:
            if b["restaurant_id"] != a["restaurant_id"] or b["id"] <= a["id"]:
                continue
            for qa in range(1, 21):
                rest = target - a["price"] * qa
                if rest > 0 and rest % b["price"] == 0 and rest // b["price"] <= 20:
                    return [(a["id"], qa), (b["id"], rest // b["price"])]
    raise AssertionError(f"no cart totals {target}")


async def fill(client, headers, lines):
    for dish_id, quantity in lines:
        r = await client.post(
            "/api/cart/items", headers=headers, json={"dish_id": dish_id, "quantity": quantity}
        )
        assert r.status_code == 200, r.text


async def preview(client, headers):
    r = await client.post("/api/orders/preview", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


async def place(client, headers, confirmation_id):
    return await client.post(
        "/api/orders", headers=headers, json={"confirmation_id": confirmation_id}
    )


def code(r):
    return r.json()["error"]["code"]


async def order_count(session):
    return (await session.execute(select(func.count()).select_from(Order))).scalar()


async def user(new_user, **profile):
    return await new_user(**{"diet": "nonveg", "city": "Bengaluru", **profile})


# --- the happy path ---------------------------------------------------------------------------


async def test_preview_then_place(client, new_user, session):
    headers = await user(new_user)
    await fill(client, headers, cart_for(686))
    p = await preview(client, headers)
    assert p["total"] == 686 and p["requires_second_confirmation"] is False
    assert p["confirmation_id"].startswith("cnf_") and p["message"] is None
    assert p["eta_minutes"] > 0 and p["items"]

    r = await place(client, headers, p["confirmation_id"])
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "placed" and set(body) == {"status", "order"}
    order = body["order"]
    assert (order["status"], order["total"]) == ("PLACED", 686)
    assert order["items"] == p["items"] and order["eta_minutes"] == p["eta_minutes"]
    assert (await client.get("/api/cart", headers=headers)).json()["items"] == []  # cleared
    assert await order_count(session) == 1

    again = await place(client, headers, p["confirmation_id"])  # cart is empty now
    assert again.status_code == 200 and again.json()["order"]["id"] == order["id"]
    assert await order_count(session) == 1


async def test_empty_cart_cannot_be_previewed(client, new_user):
    headers = await user(new_user)
    r = await client.post("/api/orders/preview", headers=headers)
    assert r.status_code == 409 and code(r) == "cart_empty"


# --- every misuse of the confirmation id ------------------------------------------------------


async def test_place_needs_an_id(client, new_user, session):
    headers = await user(new_user)
    await fill(client, headers, cart_for(686))
    r = await client.post("/api/orders", headers=headers, json={})
    assert r.status_code == 422
    r = await place(client, headers, "cnf_made_up")
    assert r.status_code == 404 and code(r) == "invalid_confirmation"
    assert await order_count(session) == 0


async def test_another_users_id_looks_unknown(client, new_user, session):
    alice = await user(new_user)
    bob = await user(new_user)
    await fill(client, alice, cart_for(686))
    await fill(client, bob, cart_for(686))
    alices_id = (await preview(client, alice))["confirmation_id"]
    stolen = await place(client, bob, alices_id)
    unknown = await place(client, bob, "cnf_made_up")
    assert stolen.status_code == unknown.status_code == 404
    assert stolen.json() == unknown.json()
    assert await order_count(session) == 0


async def test_expired_id(client, new_user, clock, session):
    headers = await user(new_user)
    await fill(client, headers, cart_for(686))
    p = await preview(client, headers)
    clock.advance(config.CONFIRMATION_MINUTES * 60 + 1)
    r = await place(client, headers, p["confirmation_id"])
    assert r.status_code == 409 and code(r) == "confirmation_expired"
    assert await order_count(session) == 0


async def test_changed_cart(client, new_user, session):
    headers = await user(new_user)
    lines = cart_for(686)
    await fill(client, headers, lines)
    p = await preview(client, headers)
    await fill(client, headers, [(lines[0][0], 1)])  # one more
    r = await place(client, headers, p["confirmation_id"])
    assert r.status_code == 409 and code(r) == "cart_changed"
    assert await order_count(session) == 0


async def test_cart_changed_and_changed_back_still_voids_the_preview(client, new_user, session):
    """FR-014c (Spec 002): any cart change ends open confirmation ids, even a change undone."""
    headers = await user(new_user)
    lines = cart_for(686)
    await fill(client, headers, lines)
    p = await preview(client, headers)
    dish_id, quantity = lines[0]
    r = await client.patch(
        f"/api/cart/items/{dish_id}", headers=headers, json={"quantity": quantity + 1}
    )  # one more ...
    assert r.status_code == 200
    r = await client.patch(
        f"/api/cart/items/{dish_id}", headers=headers, json={"quantity": quantity}
    )  # ... and back: the same cart as previewed
    assert r.status_code == 200 and r.json()["total"] == 686
    r = await place(client, headers, p["confirmation_id"])
    assert r.status_code == 409 and code(r) == "cart_changed"
    assert await order_count(session) == 0
    fresh = await preview(client, headers)  # a new preview works
    assert (await place(client, headers, fresh["confirmation_id"])).status_code == 200


async def test_changed_price(client, new_user, session):
    headers = await user(new_user)
    lines = cart_for(686)
    await fill(client, headers, lines)
    p = await preview(client, headers)
    dish = await session.get(Dish, lines[0][0])
    old = dish.price
    try:
        await session.execute(update(Dish).where(Dish.id == dish.id).values(price=old + 1))
        await session.commit()
        r = await place(client, headers, p["confirmation_id"])
        assert r.status_code == 409 and code(r) == "cart_changed"
    finally:
        await session.execute(update(Dish).where(Dish.id == dish.id).values(price=old))
        await session.commit()
    assert await order_count(session) == 0


async def test_restaurant_closed_between_preview_and_place(client, new_user, session):
    headers = await user(new_user)
    lines = cart_for(686)
    await fill(client, headers, lines)
    p = await preview(client, headers)
    rid = next(d["restaurant_id"] for d in DISHES if d["id"] == lines[0][0])
    try:
        await session.execute(update(Restaurant).where(Restaurant.id == rid).values(is_open=False))
        await session.commit()
        r = await place(client, headers, p["confirmation_id"])
        assert r.status_code == 409 and code(r) == "restaurant_closed"
    finally:
        await session.execute(update(Restaurant).where(Restaurant.id == rid).values(is_open=True))
        await session.commit()
    assert await order_count(session) == 0


async def test_profile_changed_between_preview_and_place(client, new_user, session):
    """Every safety rule runs again at place: a new allergy blocks the order."""
    headers = await user(new_user)
    dish = next(d for d in OPEN_BLR if "dairy" in d["allergens"])
    await fill(client, headers, [(dish["id"], 1)])
    p = await preview(client, headers)
    await client.put("/api/me", headers=headers, json={"allergens": ["dairy"]})
    r = await place(client, headers, p["confirmation_id"])
    assert r.status_code == 409 and code(r) == "dish_blocked"
    assert await order_count(session) == 0


# --- above 2,000: a second confirmation -------------------------------------------------------


async def test_exactly_2000_places_directly(client, new_user):
    headers = await user(new_user)
    await fill(client, headers, cart_for(2000))
    p = await preview(client, headers)
    assert p["total"] == 2000 and p["requires_second_confirmation"] is False
    r = await place(client, headers, p["confirmation_id"])
    assert r.json()["status"] == "placed"


async def test_both_confirmation_steps_flag_the_budget(client, new_user):
    headers = await user(new_user, budget=500)
    await fill(client, headers, cart_for(2001))
    p = await preview(client, headers)
    body = (await place(client, headers, p["confirmation_id"])).json()
    assert p["over_by"] == body["over_by"] == 1501 and body["over_budget"] is True
    assert "budget by 1501" in p["message"] and "budget by 1501" in body["message"]


async def test_2001_needs_a_second_confirmation(client, new_user, session):
    headers = await user(new_user)
    await fill(client, headers, cart_for(2001))
    p = await preview(client, headers)
    assert p["requires_second_confirmation"] is True and "2,000" in p["message"]

    first = await place(client, headers, p["confirmation_id"])
    assert first.status_code == 200
    body = first.json()
    assert body["status"] == "second_confirmation_required" and "order" not in body
    assert body["total"] == 2001 and body["expires_at"] and "Ask the user again" in body["message"]
    second_id = body["confirmation_id"]
    assert second_id != p["confirmation_id"]
    assert await order_count(session) == 0

    repeat = await place(client, headers, p["confirmation_id"])  # first id again
    assert repeat.json()["status"] == "second_confirmation_required"
    assert repeat.json()["confirmation_id"] == second_id  # the same pending one
    assert await order_count(session) == 0

    placed = await place(client, headers, second_id)
    assert placed.json()["status"] == "placed" and placed.json()["order"]["total"] == 2001
    again = await place(client, headers, second_id)
    assert again.json()["order"]["id"] == placed.json()["order"]["id"]
    assert await order_count(session) == 1

    # the first id after the order is spent: never a new order
    late = await place(client, headers, p["confirmation_id"])
    assert code(late) == "invalid_confirmation" and await order_count(session) == 1


async def test_second_id_stops_working_after_a_cart_change(client, new_user, session):
    headers = await user(new_user)
    lines = cart_for(2001)
    await fill(client, headers, lines)
    p = await preview(client, headers)
    second_id = (await place(client, headers, p["confirmation_id"])).json()["confirmation_id"]
    await client.patch(
        f"/api/cart/items/{lines[0][0]}", headers=headers, json={"quantity": lines[0][1] + 1}
    )
    r = await place(client, headers, second_id)
    assert r.status_code == 409 and code(r) == "cart_changed"
    assert await order_count(session) == 0


async def test_expired_second_id(client, new_user, clock, session):
    headers = await user(new_user)
    await fill(client, headers, cart_for(2001))
    p = await preview(client, headers)
    second_id = (await place(client, headers, p["confirmation_id"])).json()["confirmation_id"]
    clock.advance(config.CONFIRMATION_MINUTES * 60 + 1)
    r = await place(client, headers, second_id)
    assert r.status_code == 409 and code(r) == "confirmation_expired"
    assert await order_count(session) == 0


# --- over budget: told, never blocked ---------------------------------------------------------


async def test_over_budget_preview(client, new_user):
    headers = await user(new_user, budget=400)
    await fill(client, headers, cart_for(1200))
    p = await preview(client, headers)
    assert (p["over_budget"], p["budget"], p["over_by"], p["total"]) == (True, 400, 800, 1200)
    assert "budget by 800" in p["message"] and "clear yes" in p["message"]
    assert p["requires_second_confirmation"] is False
    r = await place(client, headers, p["confirmation_id"])
    assert r.json()["status"] == "placed"  # a warning, not a block


# --- tracking and cancelling ------------------------------------------------------------------


async def placed_order(client, headers):
    await fill(client, headers, cart_for(686))
    p = await preview(client, headers)
    return (await place(client, headers, p["confirmation_id"])).json()["order"]["id"]


async def test_status_moves_with_time(client, new_user, clock):
    headers = await user(new_user)
    order_id = await placed_order(client, headers)
    seen = []
    for _ in range(6):
        seen.append((await client.get(f"/api/orders/{order_id}", headers=headers)).json()["status"])
        clock.advance(config.ORDER_STEP_SECONDS)
    assert seen == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "DELIVERED"]


async def test_cancel_while_preparing(client, new_user, clock):
    headers = await user(new_user)
    order_id = await placed_order(client, headers)
    clock.advance(config.ORDER_STEP_SECONDS * 2 + 5)  # PREPARING
    r = await client.post(f"/api/orders/{order_id}/cancel", headers=headers)
    assert r.status_code == 200 and r.json()["status"] == "CANCELLED"
    assert r.json()["cancelled_at"]
    clock.advance(600)
    assert (await client.get(f"/api/orders/{order_id}", headers=headers)).json()["status"] == (
        "CANCELLED"
    )
    again = await client.post(f"/api/orders/{order_id}/cancel", headers=headers)
    assert again.status_code == 200 and again.json() == r.json()


async def test_cannot_cancel_once_out_for_delivery(client, new_user, clock):
    headers = await user(new_user)
    order_id = await placed_order(client, headers)
    clock.advance(config.ORDER_STEP_SECONDS * 3)
    r = await client.post(f"/api/orders/{order_id}/cancel", headers=headers)
    assert r.status_code == 409 and code(r) == "order_not_cancellable"
    assert "OUT_FOR_DELIVERY" in r.json()["error"]["message"]


async def test_another_users_order_is_not_found(client, new_user):
    alice = await user(new_user)
    bob = await user(new_user)
    order_id = await placed_order(client, alice)
    for r in (
        await client.get(f"/api/orders/{order_id}", headers=bob),
        await client.post(f"/api/orders/{order_id}/cancel", headers=bob),
        await client.get("/api/orders/00000000-0000-0000-0000-000000000000", headers=alice),
    ):
        assert r.status_code == 404 and code(r) == "not_found"
    assert (await client.get(f"/api/orders/{order_id}", headers=alice)).json()["status"] == "PLACED"


# --- one confirmation, one order, even when two calls race ------------------------------------


async def test_two_places_at_once_make_one_order(client, new_user, session):
    headers = await user(new_user)
    await fill(client, headers, cart_for(686))
    p = await preview(client, headers)
    results = await asyncio.gather(
        place(client, headers, p["confirmation_id"]), place(client, headers, p["confirmation_id"])
    )
    assert [r.status_code for r in results] == [200, 200]
    assert results[0].json()["order"]["id"] == results[1].json()["order"]["id"]
    assert await order_count(session) == 1


async def test_place_sees_a_profile_change_made_after_login(client, new_user, session):
    """The lock re-reads the profile: an allergy saved by another request is enforced even
    though this request loaded the user before that change."""
    import uuid

    from twiggy import db, service
    from twiggy.errors import AppError
    from twiggy.models import User

    headers = await user(new_user)
    dish = next(d for d in OPEN_BLR if "dairy" in d["allergens"])
    await fill(client, headers, [(dish["id"], 1)])
    cnf = (await preview(client, headers))["confirmation_id"]
    user_id = uuid.UUID((await client.get("/api/me", headers=headers)).json()["id"])

    async with db.sessionmaker()() as mine:
        stale = await mine.get(User, user_id)  # loaded with no allergens, like current_user
        assert stale.allergens == []
        async with db.sessionmaker()() as other:  # another request adds the allergy
            (await other.get(User, user_id)).allergens = ["dairy"]
            await other.commit()
        try:
            await service.place_order(mine, stale, cnf)
            raise AssertionError("the order went through on a stale profile")
        except AppError as e:
            assert e.code == "dish_blocked"
    assert await order_count(session) == 0


async def test_first_id_is_spent_once_its_second_id_made_the_order(client, new_user, session):
    """After A -> B -> order, the same cart again with A must not hand out B (which would
    return the old order as if it were new)."""
    headers = await user(new_user)
    lines = cart_for(2001)
    await fill(client, headers, lines)
    first_id = (await preview(client, headers))["confirmation_id"]
    second_id = (await place(client, headers, first_id)).json()["confirmation_id"]
    assert (await place(client, headers, second_id)).json()["status"] == "placed"

    await fill(client, headers, lines)  # the same cart again
    r = await place(client, headers, first_id)
    assert r.status_code == 404 and code(r) == "invalid_confirmation"
    assert await order_count(session) == 1
