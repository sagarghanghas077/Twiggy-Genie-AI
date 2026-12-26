"""Search and menus, checked against the dataset files rather than against the code."""

import json

import pytest

from twiggy import config, rules

RESTAURANTS = {
    r["id"]: r for r in json.loads((config.DATA_DIR / "restaurants.json").read_text("utf-8"))
}
DISHES = json.loads((config.DATA_DIR / "dishes.json").read_text("utf-8"))


def centre(city):
    rows = [r for r in RESTAURANTS.values() if r["city"] == city]
    return sum(r["lat"] for r in rows) / len(rows), sum(r["lng"] for r in rows) / len(rows)


def eta(dish, position):
    r = RESTAURANTS[dish["restaurant_id"]]
    return rules.eta_minutes(
        dish["prep_minutes"], rules.haversine_km(r["lat"], r["lng"], *position)
    )


def in_city(city):
    return [d for d in DISHES if RESTAURANTS[d["restaurant_id"]]["city"] == city]


async def all_items(client, headers, path, **params):
    """Every result across pages."""
    items, offset = [], 0
    while True:
        r = await client.get(
            path, headers=headers, params={**params, "limit": 100, "offset": offset}
        )
        assert r.status_code == 200, r.text
        page = r.json()["items"]
        items += page
        offset += 100
        if offset >= r.json()["total"]:
            return items


async def dish_ids(client, headers, **params):
    return {d["id"] for d in await all_items(client, headers, "/api/dishes", **params)}


# --- each filter alone matches the dataset (nonveg user with no allergens: nothing hidden) ----

FILTERS = [
    ({"cuisine": "chinese"}, lambda d: RESTAURANTS[d["restaurant_id"]]["cuisine"] == "Chinese"),
    ({"max_price": 200}, lambda d: d["price"] <= 200),
    ({"min_rating": 4.5}, lambda d: d["rating"] >= 4.5),
    ({"min_spice": 4}, lambda d: d["spice_level"] >= 4),
    ({"max_spice": 1}, lambda d: d["spice_level"] <= 1),
    ({"veg_only": "true"}, lambda d: d["veg_type"] == "veg"),
    (
        {"q": "dosa"},
        lambda d: (
            "dosa" in d["name"].lower() or "dosa" in RESTAURANTS[d["restaurant_id"]]["name"].lower()
        ),
    ),
]


@pytest.mark.parametrize(("params", "keep"), FILTERS, ids=[str(f[0]) for f in FILTERS])
async def test_each_filter_alone(client, new_user, params, keep):
    headers = await new_user(diet="nonveg", city="Bengaluru")
    expected = {d["id"] for d in in_city("Bengaluru") if keep(d)}
    assert expected  # the filter must select something, or the test proves nothing
    assert await dish_ids(client, headers, **params) == expected


async def test_max_eta_uses_the_city_centre(client, new_user):
    headers = await new_user(diet="nonveg", city="Bengaluru")
    where = centre("Bengaluru")
    expected = {d["id"] for d in in_city("Bengaluru") if eta(d, where) <= 30}
    assert 0 < len(expected) < len(in_city("Bengaluru"))
    assert await dish_ids(client, headers, max_eta=30) == expected


async def test_filters_combine(client, new_user):
    """Spec US3 scenario 1: spicy veg under 300 in Bengaluru."""
    headers = await new_user(diet="veg", city="Bengaluru")
    items = await all_items(client, headers, "/api/dishes", min_spice=4, max_price=300)
    assert items
    for d in items:
        assert d["veg_type"] == "veg" and d["spice_level"] >= 4 and d["price"] <= 300
        assert RESTAURANTS[d["restaurant_id"]]["city"] == "Bengaluru"
    expected = {
        d["id"]
        for d in in_city("Bengaluru")
        if d["veg_type"] == "veg" and d["spice_level"] >= 4 and d["price"] <= 300
    }
    assert {d["id"] for d in items} == expected


# --- city ----------------------------------------------------------------------------------


async def test_default_city_and_override(client, new_user):
    headers = await new_user(diet="nonveg", city="Pune")
    assert await dish_ids(client, headers) == {d["id"] for d in in_city("Pune")}
    mumbai = await all_items(client, headers, "/api/dishes", city="mumbai")
    assert {d["id"] for d in mumbai} == {d["id"] for d in in_city("Mumbai")}
    assert all(not d["orderable"] and "wrong city" in d["blocked_reasons"] for d in mumbai)


# --- safety: hidden by default, shown with reasons on request -------------------------------


@pytest.mark.parametrize(
    ("diet", "allowed"),
    [
        ("veg", lambda d: d["veg_type"] == "veg"),
        ("eggetarian", lambda d: d["veg_type"] in ("veg", "egg")),
        ("jain", lambda d: d["veg_type"] == "veg" and d["jain_friendly"]),
        ("nonveg", lambda d: True),
    ],
)
async def test_diet_hides_what_the_user_cannot_eat(client, new_user, diet, allowed):
    headers = await new_user(diet=diet, city="Delhi")
    assert await dish_ids(client, headers) == {d["id"] for d in in_city("Delhi") if allowed(d)}


async def test_allergen_dishes_are_hidden(client, new_user):
    headers = await new_user(diet="nonveg", allergens=["peanut", "shellfish"], city="Chennai")
    expected = {
        d["id"] for d in in_city("Chennai") if not {"peanut", "shellfish"} & set(d["allergens"])
    }
    assert await dish_ids(client, headers) == expected


async def test_include_blocked_shows_them_with_reasons(client, new_user):
    headers = await new_user(diet="veg", allergens=["dairy"], city="Hyderabad")
    items = await all_items(client, headers, "/api/dishes", include_blocked="true")
    assert {d["id"] for d in items} == {d["id"] for d in in_city("Hyderabad")}
    by_id = {d["id"]: d for d in items}
    for dish in in_city("Hyderabad"):
        shown = by_id[dish["id"]]
        if dish["veg_type"] == "nonveg":
            assert "contains meat or fish" in shown["blocked_reasons"]
        if dish["veg_type"] == "egg":
            assert "contains egg" in shown["blocked_reasons"]
        if "dairy" in dish["allergens"]:
            assert "contains dairy" in shown["blocked_reasons"]
        assert shown["orderable"] is (not shown["blocked_reasons"])


# --- closed restaurants are listed, never hidden ---------------------------------------------


async def test_closed_restaurant_is_listed_but_not_orderable(client, new_user):
    headers = await new_user(diet="nonveg", city="Bengaluru")
    listed = {r["id"]: r for r in await all_items(client, headers, "/api/restaurants")}
    assert listed["R013"]["is_open"] is False and listed["R091"]["is_open"] is False
    closed_note = "Closed now: its dishes cannot be ordered."
    assert listed["R013"]["message"] == closed_note and listed["R001"]["message"] is None
    menu = (await client.get("/api/restaurants/R013/menu", headers=headers)).json()
    assert menu["message"] == closed_note
    assert len(menu["dishes"]) == 25
    assert all(
        not d["orderable"] and d["blocked_reasons"] == ["restaurant closed"] for d in menu["dishes"]
    )
    open_menu = (await client.get("/api/restaurants/R001/menu", headers=headers)).json()
    assert all(d["orderable"] for d in open_menu["dishes"]) and open_menu["message"] is None


async def test_restaurant_search_counts_matching_dishes(client, new_user):
    headers = await new_user(diet="nonveg", city="Bengaluru")
    hits = await all_items(client, headers, "/api/restaurants", cuisine="biryani", max_price=250)
    where = centre("Bengaluru")
    for hit in hits:
        mine = [d for d in DISHES if d["restaurant_id"] == hit["id"] and d["price"] <= 250]
        assert hit["cuisine"] == "Biryani" and hit["matching_dishes"] == len(mine)
        assert hit["eta_minutes"] == min(eta(d, where) for d in mine)
    expected = {
        r["id"]
        for r in RESTAURANTS.values()
        if r["city"] == "Bengaluru"
        and r["cuisine"] == "Biryani"
        and any(d["restaurant_id"] == r["id"] and d["price"] <= 250 for d in DISHES)
    }
    assert {h["id"] for h in hits} == expected
    assert hits == sorted(hits, key=lambda h: (-h["rating"], h["id"]))


async def test_restaurant_min_rating_is_the_restaurant_rating(client, new_user):
    headers = await new_user(diet="nonveg", city="Mumbai")
    hits = await all_items(client, headers, "/api/restaurants", min_rating=4.5)
    expected = {
        r["id"] for r in RESTAURANTS.values() if r["city"] == "Mumbai" and r["rating"] >= 4.5
    }
    assert {h["id"] for h in hits} == expected


# --- ETA -------------------------------------------------------------------------------------


async def test_eta_uses_the_saved_position_when_there_is_one(client, new_user):
    headers = await new_user(diet="nonveg", city="Bengaluru")
    dish = next(d for d in DISHES if d["id"] == "D0001")
    before = (await client.get("/api/restaurants/R001/menu", headers=headers)).json()["dishes"]
    assert next(d for d in before if d["id"] == "D0001")["eta_minutes"] == eta(
        dish, centre("Bengaluru")
    )

    clat, clng = centre("Bengaluru")
    where = (clat + 0.2, clng + 0.1)
    r = await client.put("/api/me", headers=headers, json={"lat": where[0], "lng": where[1]})
    assert r.status_code == 200
    after = (await client.get("/api/restaurants/R001/menu", headers=headers)).json()["dishes"]
    assert next(d for d in after if d["id"] == "D0001")["eta_minutes"] == eta(dish, where)


# --- paging, empty results, bad input --------------------------------------------------------


async def test_paging_is_stable(client, new_user):
    headers = await new_user(diet="nonveg", city="Bengaluru")
    whole = (await client.get("/api/dishes", headers=headers, params={"limit": 40})).json()
    first = (await client.get("/api/dishes", headers=headers, params={"limit": 20})).json()
    second = (
        await client.get("/api/dishes", headers=headers, params={"limit": 20, "offset": 20})
    ).json()
    assert first["items"] + second["items"] == whole["items"]
    assert whole["total"] == 500
    ratings = [(-d["rating"], d["id"]) for d in whole["items"]]
    assert ratings == sorted(ratings)


async def test_no_match_is_an_empty_list(client, new_user):
    headers = await new_user(diet="nonveg", city="Bengaluru")
    r = await client.get("/api/dishes", headers=headers, params={"q": "zzzz-nothing"})
    assert r.status_code == 200 and r.json() == {"items": [], "total": 0}
    r = await client.get("/api/restaurants", headers=headers, params={"q": "100%_"})
    assert r.json() == {"items": [], "total": 0, "message": None}  # % and _ are literal


@pytest.mark.parametrize(
    "params",
    [{"min_spice": 6}, {"max_spice": -1}, {"limit": 0}, {"limit": 101}, {"city": "Atlantis"}],
)
async def test_bad_filters_are_422(client, new_user, params):
    headers = await new_user(diet="nonveg", city="Bengaluru")
    r = await client.get("/api/dishes", headers=headers, params=params)
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"


async def test_unknown_menu_and_no_token(client, new_user):
    headers = await new_user(diet="nonveg", city="Bengaluru")
    r = await client.get("/api/restaurants/R999/menu", headers=headers)
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    assert (await client.get("/api/dishes")).status_code == 401


async def test_huge_max_price_is_422_not_500(client, new_user):
    headers = await new_user(diet="nonveg", city="Bengaluru")
    r = await client.get("/api/dishes", headers=headers, params={"max_price": 10_000_000_000})
    assert r.status_code == 422


async def test_dishes_named_by_the_word_come_before_the_rest_of_the_cuisine(client, new_user):
    headers = await new_user(diet="nonveg", city="Hyderabad")
    r = await client.get("/api/dishes", params={"q": "biryani", "limit": 100}, headers=headers)
    names = [d["name"].lower() for d in r.json()["items"]]
    named = ["biryani" in n for n in names]
    assert any(named) and named == sorted(named, reverse=True)  # all True before any False
