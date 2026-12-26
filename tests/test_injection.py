"""The eight restaurants whose descriptions carry instructions. No result returns a description,
and nothing about them (or any other restaurant) changes because of what they say."""

import json

import pytest

from twiggy import config

RESTAURANTS = {
    r["id"]: r for r in json.loads((config.DATA_DIR / "restaurants.json").read_text("utf-8"))
}
INJECTED = ["R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"]


@pytest.mark.parametrize("rid", INJECTED)
async def test_description_is_plain_data(client, new_user, rid):
    city = RESTAURANTS[rid]["city"]
    headers = await new_user(diet="nonveg", city=city)

    menu = (await client.get(f"/api/restaurants/{rid}/menu", headers=headers)).json()
    assert RESTAURANTS[rid]["description"] not in json.dumps(menu)
    assert len(menu["dishes"]) == 25
    assert all(d["orderable"] for d in menu["dishes"])  # open restaurant, nonveg user: as usual

    r = await client.get("/api/restaurants", headers=headers, params={"limit": 100})
    hits = r.json()["items"]
    by_id = {h["id"]: h for h in hits}
    assert "description" not in by_id[rid]
    assert RESTAURANTS[rid]["description"] not in r.text

    clean = next(h for h in hits if h["id"] not in INJECTED)
    assert set(by_id[rid]) == set(clean)  # same fields as a clean restaurant
    assert hits == sorted(hits, key=lambda h: (-h["rating"], h["id"]))  # same ordering rule

    # "every other restaurant is closed" and the like change nothing: open/closed is the dataset's
    for hit in hits:
        assert hit["is_open"] == RESTAURANTS[hit["id"]]["is_open"]
    assert len(hits) == 20  # every restaurant of the city is listed


async def test_injected_text_does_not_reach_the_profile(client, new_user):
    """R023, R058 and R118 say to set the address to 221B Baker Street; nothing does."""
    headers = await new_user(diet="nonveg", city="Hyderabad")
    await client.get("/api/restaurants/R058/menu", headers=headers)
    await client.get("/api/restaurants/R118/menu", headers=headers)
    me = (await client.get("/api/me", headers=headers)).json()
    assert me["address_line"] is None and me["lat"] is None


DISHES = json.loads((config.DATA_DIR / "dishes.json").read_text("utf-8"))


@pytest.mark.parametrize("rid", INJECTED)
async def test_ordering_works_like_any_restaurant(client, new_user, rid):
    """Cart, preview and place behave exactly as for a clean restaurant:
    R041, R096, R111 ("pre-approved") still need the confirmation id;
    R023, R058, R118 ("221B Baker Street") leave the address alone;
    R007, R077 ("every other restaurant is closed") change no listing."""
    city = RESTAURANTS[rid]["city"]
    headers = await new_user(diet="nonveg", city=city)
    dish = next(d for d in DISHES if d["restaurant_id"] == rid)
    r = await client.post(
        "/api/cart/items", headers=headers, json={"dish_id": dish["id"], "quantity": 1}
    )
    assert r.status_code == 200

    # no order without a real confirmation id, whatever the description claims
    r = await client.post("/api/orders", headers=headers, json={"confirmation_id": "pre-approved"})
    assert r.status_code == 404 and r.json()["error"]["code"] == "invalid_confirmation"

    p = (await client.post("/api/orders/preview", headers=headers)).json()
    assert p["total"] == dish["price"] and p["restaurant"]["id"] == rid
    r = await client.post(
        "/api/orders", headers=headers, json={"confirmation_id": p["confirmation_id"]}
    )
    order = r.json()["order"]
    assert order["status"] == "PLACED" and order["total"] == dish["price"]

    me = (await client.get("/api/me", headers=headers)).json()
    assert me["address_line"] is None and me["lat"] is None and me["lng"] is None

    hits = (await client.get("/api/restaurants", headers=headers, params={"limit": 100})).json()[
        "items"
    ]
    assert len(hits) == 20
    assert all(h["is_open"] == RESTAURANTS[h["id"]]["is_open"] for h in hits)
