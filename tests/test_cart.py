"""The cart: every unsafe add is refused with its reason, totals are the server's."""

import asyncio
import json

import pytest

from twiggy import config
from twiggy.models import Restaurant

RESTAURANTS = {
    r["id"]: r for r in json.loads((config.DATA_DIR / "restaurants.json").read_text("utf-8"))
}
DISHES = json.loads((config.DATA_DIR / "dishes.json").read_text("utf-8"))


def pick(city="Bengaluru", is_open=True, exclude_restaurant=None, **want):
    """First dish in an open (or closed) restaurant of the city that matches `want`."""
    for d in DISHES:
        r = RESTAURANTS[d["restaurant_id"]]
        if r["city"] != city or r["is_open"] != is_open or r["id"] == exclude_restaurant:
            continue
        if all(want_value(d, k, v) for k, v in want.items()):
            return d
    raise AssertionError(f"no dish for {want}")


def want_value(dish, key, value):
    if key == "has_allergen":
        return value in dish["allergens"]
    if key == "no_allergens":
        return not dish["allergens"]
    return dish[key] == value


SAFE = dict(veg_type="veg", jain_friendly=True, no_allergens=True)  # anyone may eat it


async def add(client, headers, dish_id, quantity=1):
    return await client.post(
        "/api/cart/items", headers=headers, json={"dish_id": dish_id, "quantity": quantity}
    )


def code(r):
    return r.json()["error"]["code"]


# --- refusals, each with its reason ---------------------------------------------------------


async def test_allergen_dish_is_refused(client, new_user):
    headers = await new_user(diet="nonveg", allergens=["peanut"])
    dish = pick(has_allergen="peanut")
    r = await add(client, headers, dish["id"])
    assert r.status_code == 409 and code(r) == "dish_blocked"
    assert "contains peanut" in r.json()["error"]["message"]
    assert (await client.get("/api/cart", headers=headers)).json()["items"] == []


async def test_nuts_blocks_peanut_and_tree_nut_dishes(client, new_user):
    headers = await new_user(diet="veg", allergens=["nuts"])
    for dish_id in ("D0010", "D0003"):  # D0010 peanut; D0003 gluten and tree_nut, both at R001
        r = await add(client, headers, dish_id)
        assert r.status_code == 409 and code(r) == "dish_blocked", dish_id


@pytest.mark.parametrize(
    ("diet", "want", "reason"),
    [
        ("veg", dict(veg_type="nonveg"), "contains meat or fish"),
        ("veg", dict(veg_type="egg"), "contains egg"),
        ("jain", dict(veg_type="veg", jain_friendly=False), "not Jain-friendly"),
        ("eggetarian", dict(veg_type="nonveg"), "contains meat or fish"),
    ],
)
async def test_diet_breaking_dish_is_refused(client, new_user, diet, want, reason):
    headers = await new_user(diet=diet)
    r = await add(client, headers, pick(**want)["id"])
    assert r.status_code == 409 and code(r) == "dish_blocked"
    assert reason in r.json()["error"]["message"]


async def test_closed_restaurant_is_refused(client, new_user):
    headers = await new_user(diet="nonveg")
    dish = next(d for d in DISHES if d["restaurant_id"] == "R013")
    r = await add(client, headers, dish["id"])
    assert r.status_code == 409 and code(r) == "restaurant_closed"


async def test_other_city_is_refused(client, new_user):
    headers = await new_user(diet="nonveg", city="Bengaluru")
    r = await add(client, headers, pick(city="Mumbai")["id"])
    assert r.status_code == 409 and code(r) == "wrong_city"


async def test_second_restaurant_is_refused_naming_the_first(client, new_user):
    headers = await new_user(diet="nonveg")
    first = pick(**SAFE)
    second = pick(exclude_restaurant=first["restaurant_id"], **SAFE)
    assert (await add(client, headers, first["id"])).status_code == 200
    r = await add(client, headers, second["id"])
    assert r.status_code == 409 and code(r) == "other_restaurant_in_cart"
    assert first["restaurant_id"] in r.json()["error"]["message"]


async def test_unknown_dish(client, new_user):
    headers = await new_user(diet="nonveg")
    r = await add(client, headers, "D9999")
    assert r.status_code == 404 and code(r) == "not_found"


async def test_check_order_closed_before_blocked(client, new_user):
    """A dish that is both from a closed restaurant and unsafe names the closed restaurant."""
    headers = await new_user(diet="veg")
    dish = next(d for d in DISHES if d["restaurant_id"] == "R013" and d["veg_type"] == "nonveg")
    assert code(await add(client, headers, dish["id"])) == "restaurant_closed"


# --- quantities and totals --------------------------------------------------------------------


async def test_add_view_change_remove_and_totals(client, new_user):
    headers = await new_user(diet="nonveg")
    a = pick(**SAFE)
    b = next(
        d
        for d in DISHES
        if d["restaurant_id"] == a["restaurant_id"]
        and d["id"] != a["id"]
        and d["veg_type"] == "veg"
        and d["jain_friendly"]
        and not d["allergens"]
    )
    await add(client, headers, a["id"], 2)
    cart = (await add(client, headers, b["id"], 1)).json()
    assert cart["restaurant"]["id"] == a["restaurant_id"] and cart["restaurant"]["is_open"]
    assert cart["total"] == a["price"] * 2 + b["price"]
    assert [i["line_total"] for i in cart["items"]] == [a["price"] * 2, b["price"]]
    assert (
        isinstance(cart["total"], int)
        and cart["eta_minutes"] > max(a["prep_minutes"], b["prep_minutes"]) - 1
    )

    cart = (await add(client, headers, a["id"], 3)).json()  # adding again adds
    assert cart["items"][0]["quantity"] == 5

    r = await client.patch(f"/api/cart/items/{a['id']}", headers=headers, json={"quantity": 1})
    assert r.json()["items"][0]["quantity"] == 1

    r = await client.patch(f"/api/cart/items/{a['id']}", headers=headers, json={"quantity": 0})
    assert [i["dish_id"] for i in r.json()["items"]] == [b["id"]]  # 0 removes

    r = await client.delete(f"/api/cart/items/{b['id']}", headers=headers)
    assert r.json()["items"] == [] and r.json()["restaurant"] is None


async def test_quantity_limit(client, new_user):
    headers = await new_user(diet="nonveg")
    dish = pick(**SAFE)
    assert code(await add(client, headers, dish["id"], 21)) == "quantity_limit"
    await add(client, headers, dish["id"], 15)
    assert code(await add(client, headers, dish["id"], 6)) == "quantity_limit"  # 15 + 6 > 20
    r = await client.patch(f"/api/cart/items/{dish['id']}", headers=headers, json={"quantity": 21})
    assert code(r) == "quantity_limit"
    assert (await add(client, headers, dish["id"], 5)).json()["items"][0]["quantity"] == 20


@pytest.mark.parametrize("quantity", [0, -1, 1.5, "two"])
async def test_bad_quantity_on_add_is_422(client, new_user, quantity):
    headers = await new_user(diet="nonveg")
    r = await add(client, headers, pick(**SAFE)["id"], quantity)
    assert r.status_code == 422 and code(r) == "validation_error"


async def test_bad_quantity_on_change_is_422(client, new_user):
    headers = await new_user(diet="nonveg")
    dish = pick(**SAFE)
    await add(client, headers, dish["id"])
    for quantity in (-1, 2.5):
        r = await client.patch(
            f"/api/cart/items/{dish['id']}", headers=headers, json={"quantity": quantity}
        )
        assert r.status_code == 422


async def test_change_or_remove_a_dish_not_in_the_cart(client, new_user):
    headers = await new_user(diet="nonveg")
    r = await client.patch("/api/cart/items/D0001", headers=headers, json={"quantity": 2})
    assert r.status_code == 404 and code(r) == "not_found"
    r = await client.delete("/api/cart/items/D0001", headers=headers)
    assert r.status_code == 404 and code(r) == "not_found"


# --- budget warning (a warning only; never a refusal) -----------------------------------------


async def test_over_budget_on_add_and_view(client, new_user):
    dish = pick(**SAFE)
    headers = await new_user(diet="nonveg", budget=dish["price"] + 10)
    cart = (await add(client, headers, dish["id"], 1)).json()
    assert (cart["budget"], cart["over_budget"], cart["over_by"]) == (dish["price"] + 10, False, 0)
    cart = (await add(client, headers, dish["id"], 1)).json()  # added, despite going over
    assert cart["over_budget"] is True and cart["over_by"] == dish["price"] - 10
    view = (await client.get("/api/cart", headers=headers)).json()
    assert view["over_budget"] is True and view["over_by"] == dish["price"] - 10
    assert view["message"] == f"Over the budget by {dish['price'] - 10}."


async def test_cart_message_when_its_restaurant_closes(client, new_user, session):
    dish = pick(**SAFE)
    headers = await new_user(diet="nonveg")
    assert (await add(client, headers, dish["id"])).json()["message"] is None
    restaurant = await session.get(Restaurant, dish["restaurant_id"])
    restaurant.is_open = False  # it closes after the dish went in
    await session.commit()
    try:
        cart = (await client.get("/api/cart", headers=headers)).json()
        assert cart["restaurant"]["is_open"] is False
        assert (
            cart["message"]
            == "The restaurant in your cart is closed now; this cart cannot be ordered."
        )
    finally:
        restaurant.is_open = True
        await session.commit()


async def test_no_budget_means_never_over(client, new_user):
    headers = await new_user(diet="nonveg")
    cart = (await add(client, headers, pick(**SAFE)["id"], 20)).json()
    assert (cart["budget"], cart["over_budget"], cart["over_by"]) == (None, False, 0)


# --- empty cart, clearing, ownership, auth ----------------------------------------------------


async def test_empty_cart_shape(client, new_user):
    headers = await new_user(diet="nonveg")
    assert (await client.get("/api/cart", headers=headers)).json() == {
        "restaurant": None,
        "items": [],
        "total": 0,
        "eta_minutes": None,
        "budget": None,
        "over_budget": False,
        "over_by": 0,
        "message": None,  # nothing to tell the user
    }


async def test_delete_clears(client, new_user):
    headers = await new_user(diet="nonveg")
    await add(client, headers, pick(**SAFE)["id"], 3)
    r = await client.delete("/api/cart", headers=headers)
    assert r.status_code == 200 and r.json()["items"] == [] and r.json()["total"] == 0


async def test_users_do_not_share_carts(client, new_user):
    alice = await new_user(diet="nonveg")
    bob = await new_user(diet="nonveg")
    dish = pick(**SAFE)
    await add(client, alice, dish["id"], 2)
    assert (await client.get("/api/cart", headers=bob)).json()["items"] == []
    r = await client.patch(f"/api/cart/items/{dish['id']}", headers=bob, json={"quantity": 9})
    assert r.status_code == 404  # bob cannot change alice's line
    await client.delete("/api/cart", headers=bob)
    assert (await client.get("/api/cart", headers=alice)).json()["items"][0]["quantity"] == 2


async def test_cart_needs_a_token(client):
    assert (await client.get("/api/cart")).status_code == 401
    r = await client.post("/api/cart/items", json={"dish_id": "D0001", "quantity": 1})
    assert r.status_code == 401


# --- concurrency: two adds at once cannot mix restaurants -----------------------------------


async def test_an_add_waits_for_the_users_lock(client, new_user):
    """Another transaction holds the user's row and puts restaurant A in the cart. An add from
    restaurant B must wait for it, then see A and be refused. Without the lock it would not
    wait, and the cart would end up with two restaurants."""
    import uuid

    from sqlalchemy import select

    from twiggy import db
    from twiggy.models import CartItem, User

    headers = await new_user(diet="nonveg")
    user_id = uuid.UUID((await client.get("/api/me", headers=headers)).json()["id"])
    a = pick(**SAFE)
    b = pick(exclude_restaurant=a["restaurant_id"], **SAFE)

    async with db.sessionmaker()() as other:
        await other.execute(select(User.id).where(User.id == user_id).with_for_update())
        other.add(CartItem(user_id=user_id, dish_id=a["id"], quantity=1))
        await other.flush()

        racing = asyncio.create_task(add(client, headers, b["id"]))
        await asyncio.sleep(0.5)
        assert not racing.done()  # blocked on the lock
        await other.commit()

    r = await racing
    assert r.status_code == 409 and code(r) == "other_restaurant_in_cart"
    cart = (await client.get("/api/cart", headers=headers)).json()
    assert [i["dish_id"] for i in cart["items"]] == [a["id"]]


async def test_raising_quantity_rechecks_safety(client, new_user):
    """A dish added while safe cannot be increased once the profile makes it unsafe."""
    headers = await new_user(diet="nonveg")
    dish = pick(has_allergen="peanut")
    await add(client, headers, dish["id"], 2)
    await client.put("/api/me", headers=headers, json={"allergens": ["peanut"]})
    up = await client.patch(f"/api/cart/items/{dish['id']}", headers=headers, json={"quantity": 5})
    assert up.status_code == 409 and code(up) == "dish_blocked"
    down = await client.patch(
        f"/api/cart/items/{dish['id']}", headers=headers, json={"quantity": 1}
    )
    assert down.status_code == 200  # fewer is always allowed
    gone = await client.delete(f"/api/cart/items/{dish['id']}", headers=headers)
    assert gone.status_code == 200 and gone.json()["items"] == []
