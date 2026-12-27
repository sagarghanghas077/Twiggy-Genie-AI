"""The MCP server at /mcp: the gate, and every tool through it (specs/002-mcp-server)."""

import json
import logging

from twiggy import config, mcp_server, schemas

RESTAURANTS = {
    r["id"]: r for r in json.loads((config.DATA_DIR / "restaurants.json").read_text("utf-8"))
}
DISHES = {d["id"]: d for d in json.loads((config.DATA_DIR / "dishes.json").read_text("utf-8"))}

MCP_HEADERS = {"accept": "application/json, text/event-stream"}  # as in conftest.py
LIST = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}


def token_of(headers):
    return headers["Authorization"].removeprefix("Bearer ")


async def login_token(client):
    r = await client.post(
        "/api/auth/signup",
        json={
            "email": "real@example.com",
            "password": "a-long-password",
            "diet": "veg",
            "city": "Bengaluru",
        },
    )
    assert r.status_code == 200, r.text
    return r.json()["token"]


async def post(client, headers=None, query_token=None, body=LIST):
    return await client.post(
        "/mcp",
        params={"token": query_token} if query_token else None,
        headers={**MCP_HEADERS, **(headers or {})},
        json=body,
    )


def refused(r):
    assert r.status_code == 401, r.text
    assert r.json()["error"]["code"] == "unauthorized"
    assert r.headers["www-authenticate"] == "Bearer"
    return True


# --- US1: the gate (FR-004, FR-004a, FR-004b) --------------------------------------------------


async def test_header_token_lists_tools(client, new_user):
    r = await post(client, await new_user())
    assert r.status_code == 200
    assert "view_cart" in {t["name"] for t in r.json()["result"]["tools"]}


async def test_no_bad_or_expired_token_is_refused(client, new_user, clock):
    assert refused(await post(client))
    assert refused(await post(client, {"Authorization": "Bearer made-up"}))
    assert refused(await post(client, {"Authorization": "Basic abc"}))
    headers = await new_user()
    clock.advance(25 * 3600)  # test tokens last 24 hours
    assert refused(await post(client, headers))


async def test_token_that_expires_after_the_gate_is_refused_by_the_tool(
    mcp, new_user, clock, monkeypatch
):
    headers = await new_user()

    async def let_through(header, query):
        return None

    monkeypatch.setattr(mcp_server, "_gate_refusal", let_through)
    clock.advance(25 * 3600)
    result = await mcp("view_cart", headers=headers)
    assert result["isError"] and result["structuredContent"]["error"]["code"] == "unauthorized"


async def test_test_token_in_the_url_works(client, mcp, new_user):
    token = token_of(await new_user())
    assert (await post(client, query_token=token)).status_code == 200
    result = await mcp("view_cart", query_token=token)
    assert not result["isError"] and result["structuredContent"]["items"] == []


async def test_login_token_in_the_url_is_refused(client):
    token = await login_token(client)
    assert refused(await post(client, query_token=token))
    header = {"Authorization": f"Bearer {token}"}
    assert refused(await post(client, header, query_token=token))  # not even beside the header
    assert (await post(client, header)).status_code == 200


async def test_header_and_url_tokens_must_agree(client, new_user):
    a, b = await new_user(), await new_user()
    assert refused(await post(client, a, query_token=token_of(b)))
    assert (await post(client, a, query_token=token_of(a))).status_code == 200


async def test_two_authorization_headers_are_refused(client, new_user):
    good = (await new_user())["Authorization"]
    r = await client.post(
        "/mcp",
        headers=[
            (*MCP_HEADERS.items(),)[0],
            ("authorization", "Bearer junk"),
            ("authorization", good),
        ],
        json=LIST,
    )
    assert refused(r)


async def test_url_token_is_ignored_by_the_rest_api(client, new_user):
    token = token_of(await new_user())
    r = await client.get("/api/me", params={"token": token})
    assert r.status_code == 401


async def test_trailing_slash_is_served_not_redirected(client, new_user):
    token = token_of(await new_user())
    r = await client.post("/mcp/", params={"token": token}, headers=MCP_HEADERS, json=LIST)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"


def test_uvicorn_access_log_is_off_in_the_image():
    """uvicorn's own access log prints query strings; the deployed command must turn it off."""
    dockerfile = (config.DATA_DIR.parent / "Dockerfile").read_text("utf-8")
    cmd = next(line for line in dockerfile.splitlines() if line.startswith("CMD"))
    assert "--no-access-log" in cmd


async def test_a_gate_crash_answers_500_safely_and_is_logged(client, new_user, monkeypatch, caplog):
    headers = await new_user()

    async def broken(session, token):
        raise RuntimeError("database unreachable: secret detail")

    monkeypatch.setattr(mcp_server.auth, "user_for_token", broken)
    caplog.set_level(logging.INFO)
    r = await post(client, headers)
    assert r.status_code == 500
    assert r.json() == {"error": {"code": "internal_error", "message": "Something went wrong."}}
    assert (
        r.headers["cache-control"] == "no-store" and r.headers["referrer-policy"] == "no-referrer"
    )
    assert "POST /mcp 500" in caplog.text


async def test_a_tool_crash_is_a_coded_refusal(mcp, new_user, monkeypatch):
    async def broken(session, user):
        raise RuntimeError("SQL: SELECT secret")

    monkeypatch.setattr(mcp_server.service, "view_cart", broken)
    r = await mcp("view_cart", headers=await new_user())
    assert error_code(r) == "internal_error"
    assert "secret" not in r["content"][0]["text"]


async def test_url_token_is_removed_before_the_sdk(client, new_user, monkeypatch):
    token = token_of(await new_user())
    seen = []
    real = mcp_server._mcp_http

    async def spy(scope, receive, send):
        seen.append(scope["query_string"])
        await real(scope, receive, send)

    monkeypatch.setattr(mcp_server, "_mcp_http", spy)
    r = await client.post("/mcp", params={"token": token, "x": "1"}, headers=MCP_HEADERS, json=LIST)
    assert r.status_code == 200 and seen == [b"x=1"]


async def test_every_mcp_answer_hides_itself(client, new_user):
    for r in (await post(client), await post(client, await new_user())):
        assert r.headers["referrer-policy"] == "no-referrer"
        assert r.headers["cache-control"] == "no-store"


async def test_tokens_never_reach_the_logs(client, mcp, new_user, caplog):
    caplog.set_level(logging.DEBUG)
    header_token, url_token = token_of(await new_user()), token_of(await new_user())
    await mcp("view_cart", headers={"Authorization": f"Bearer {header_token}"})
    await mcp("view_cart", query_token=url_token)
    await post(client, query_token="refused-" + url_token)
    # the server's records only: httpx here is the test's own client, logging the URL it asked for
    server = "\n".join(r.getMessage() for r in caplog.records if not r.name.startswith("httpx"))
    assert "POST /mcp 200" in server and "POST /mcp 401" in server  # it did log
    for secret in (header_token, url_token):
        assert secret not in server
    assert "token=" not in server


def ok(result):
    """The structured answer of a successful tool call."""
    assert not result["isError"], result
    return result["structuredContent"]


def error_code(result):
    assert result["isError"], result
    return result["structuredContent"]["error"]["code"]


async def tools(client, headers):
    r = await post(client, headers)
    return {t["name"]: t for t in r.json()["result"]["tools"]}


# --- US2: search and menus (FR-013, FR-013a) ---------------------------------------------------


async def test_search_lists_only_safe_dishes_within_the_filters(mcp, new_user):
    headers = await new_user(diet="veg", allergens=["peanut"], city="Bengaluru")
    page = ok(
        await mcp(
            "search_restaurants", {"min_spice": 4, "max_price": 300, "limit": 100}, headers=headers
        )
    )
    assert page["items"] and page["total"] == len(page["items"])

    def fits(d):  # what this user may see, by the dataset
        return (
            d["veg_type"] == "veg"
            and "peanut" not in d["allergens"]
            and d["spice_level"] >= 4
            and d["price"] <= 300
        )

    for hit in page["items"]:
        assert RESTAURANTS[hit["id"]]["city"] == "Bengaluru"
        mine = [d for d in DISHES.values() if d["restaurant_id"] == hit["id"] and fits(d)]
        assert hit["matching_dishes"] == len(mine)
        assert len(hit["dishes"]) == min(5, len(mine))
        for d in hit["dishes"]:
            assert set(d) == {"id", "name", "price", "spice_level", "eta_minutes", "allergens"}
            assert fits(DISHES[d["id"]]) and DISHES[d["id"]]["restaurant_id"] == hit["id"]


async def test_dishes_whose_name_matches_come_first(mcp, new_user):
    headers = await new_user(diet="nonveg", city="Pune")
    page = ok(await mcp("search_restaurants", {"q": "masala", "limit": 100}, headers=headers))
    hit = next(h for h in page["items"] if h["id"] == "R017")  # "Masala Kitchen 17"
    mine = [d for d in DISHES.values() if d["restaurant_id"] == "R017"]
    named = sorted(
        (d for d in mine if "masala" in d["name"].lower()), key=lambda d: (-d["rating"], d["id"])
    )
    rest = sorted(
        (d for d in mine if "masala" not in d["name"].lower()),
        key=lambda d: (-d["rating"], d["id"]),
    )
    assert 0 < len(named) < 5  # so both groups show in the top 5
    assert [d["id"] for d in hit["dishes"]] == [d["id"] for d in (named + rest)[:5]]


async def test_every_tool_is_described_and_search_cannot_show_blocked(client, new_user):
    listed = await tools(client, await new_user())
    for tool in listed.values():
        assert tool["description"] and tool["inputSchema"]["type"] == "object"
    assert "include_blocked" not in listed["search_restaurants"]["inputSchema"]["properties"]
    assert "include_blocked" in listed["get_menu"]["inputSchema"]["properties"]
    for name in ("search_restaurants", "get_menu"):  # the safety note is part of the contract
        assert "note" in listed[name]["outputSchema"]["properties"]


async def test_menu_hides_allergens_and_shows_them_marked_when_asked(mcp, new_user):
    headers = await new_user(diet="nonveg", allergens=["shellfish"], city="Delhi")
    shellfish = {
        d["id"]
        for d in DISHES.values()
        if d["restaurant_id"] == "R099" and "shellfish" in d["allergens"]
    }
    assert shellfish
    menu = ok(await mcp("get_menu", {"restaurant_id": "R099"}, headers=headers))
    assert not shellfish & {d["id"] for d in menu["dishes"]}
    assert menu["note"] == schemas.SAFE_NOTE
    full = ok(
        await mcp("get_menu", {"restaurant_id": "R099", "include_blocked": True}, headers=headers)
    )
    for d in full["dishes"]:
        if d["id"] in shellfish:
            assert not d["orderable"] and "contains shellfish" in d["blocked_reasons"]
    assert full["note"] == schemas.BLOCKED_NOTE  # not "safe": unsafe dishes are listed


async def test_closed_restaurant_is_marked_with_a_message(mcp, new_user):
    headers = await new_user(diet="nonveg", city="Bengaluru")
    note = "Closed now: its dishes cannot be ordered."
    page = ok(await mcp("search_restaurants", {"limit": 100}, headers=headers))
    hit = next(h for h in page["items"] if h["id"] == "R013")
    assert hit["is_open"] is False and hit["message"] == note
    assert page["note"] == schemas.SAFE_NOTE
    menu = ok(await mcp("get_menu", {"restaurant_id": "R013"}, headers=headers))
    assert menu["message"] == note
    assert all(d["blocked_reasons"] == ["restaurant closed"] for d in menu["dishes"])


async def test_a_restaurant_in_another_city_is_named_by_city(mcp, new_user):
    headers = await new_user(diet="nonveg", city="Bengaluru")
    page = ok(await mcp("search_restaurants", {"q": "green house 20"}, headers=headers))
    assert page["total"] == 0 and page["message"] == (  # R020 is in Mumbai
        "No match in Bengaluru. A restaurant with that name is in Mumbai, which is not the "
        "user's city, so it cannot deliver to them."
    )
    for args in (
        {"q": "chaat hub 1"},
        {"q": "no such place"},
        {"q": "green house 20", "city": "Mumbai"},
    ):
        assert ok(await mcp("search_restaurants", args, headers=headers))["message"] is None, args
    # Bengaluru has a Spice Kitchen too: a price filter hid it, so no "other city" note
    hidden = {"q": "spice kitchen", "max_price": 1}
    page = ok(await mcp("search_restaurants", hidden, headers=headers))
    assert page["total"] == 0 and page["message"] is None


async def test_menu_ids_are_checked(mcp, new_user):
    headers = await new_user()
    bad = await mcp("get_menu", {"restaurant_id": "R1"}, headers=headers)
    assert bad["isError"] and "restaurant_id" in bad["content"][0]["text"]  # the library's check
    assert error_code(await mcp("get_menu", {"restaurant_id": "R999"}, headers=headers)) == (
        "not_found"
    )


async def test_no_match_is_an_empty_page(mcp, new_user):
    page = ok(await mcp("search_restaurants", {"q": "zzzz-nothing"}, headers=await new_user()))
    assert page == {"items": [], "total": 0, "message": None, "note": schemas.SAFE_NOTE}


async def test_menu_tool_matches_the_rest_menu(client, mcp, new_user):
    headers = await new_user(diet="veg", allergens=["dairy"])
    rest = (await client.get("/api/restaurants/R001/menu", headers=headers)).json()
    assert ok(await mcp("get_menu", {"restaurant_id": "R001"}, headers=headers)) == rest


async def test_rest_search_keeps_its_shape(client, new_user):
    items = (await client.get("/api/restaurants", headers=await new_user())).json()["items"]
    assert items and all("dishes" not in h for h in items)


# --- US3: the cart (FR-014 to FR-014c) ---------------------------------------------------------

SAFE = dict(veg_type="veg", jain_friendly=True, allergens=[])  # anyone may eat it


def pick(city="Bengaluru", is_open=True, other_than=None, **want):
    """The first dish of an open (or closed) restaurant in the city with these field values."""
    for d in DISHES.values():
        r = RESTAURANTS[d["restaurant_id"]]
        if r["city"] == city and r["is_open"] == is_open and r["id"] != other_than:
            if all(d[k] == v for k, v in want.items()):
                return d
    raise AssertionError(f"no dish for {want}")


def with_allergen(allergen, city="Bengaluru"):
    return next(
        d
        for d in DISHES.values()
        if allergen in d["allergens"]
        and RESTAURANTS[d["restaurant_id"]]["city"] == city
        and RESTAURANTS[d["restaurant_id"]]["is_open"]
    )


async def cart_ids(mcp, headers):
    return [line["dish_id"] for line in ok(await mcp("view_cart", headers=headers))["items"]]


async def test_unsafe_adds_are_refused_and_change_nothing(mcp, new_user):
    peanut = with_allergen("peanut")
    headers = await new_user(diet="nonveg", allergens=["peanut"])
    r = await mcp("add_to_cart", {"dish_id": peanut["id"]}, headers=headers)
    assert error_code(r) == "dish_blocked"
    message = r["structuredContent"]["error"]["message"]
    assert "contains peanut" in message and peanut["id"] in message
    assert peanut["name"] not in message  # dataset text never goes in a message
    assert await cart_ids(mcp, headers) == []

    veg = await new_user(diet="veg")
    meat = pick(veg_type="nonveg")
    assert error_code(await mcp("add_to_cart", {"dish_id": meat["id"]}, headers=veg)) == (
        "dish_blocked"
    )
    closed = pick(is_open=False, veg_type="veg")  # fine for this veg user if it were open
    assert error_code(await mcp("add_to_cart", {"dish_id": closed["id"]}, headers=veg)) == (
        "restaurant_closed"
    )
    elsewhere = pick(city="Mumbai", **SAFE)
    assert error_code(await mcp("add_to_cart", {"dish_id": elsewhere["id"]}, headers=veg)) == (
        "wrong_city"
    )
    assert await cart_ids(mcp, veg) == []


async def test_one_restaurant_per_cart_and_replace(mcp, new_user):
    headers = await new_user(diet="veg")
    a = pick(**SAFE)
    b = pick(other_than=a["restaurant_id"], **SAFE)
    ok(await mcp("add_to_cart", {"dish_id": a["id"], "quantity": 2}, headers=headers))
    r = await mcp("add_to_cart", {"dish_id": b["id"]}, headers=headers)
    assert error_code(r) == "other_restaurant_in_cart"
    message = r["structuredContent"]["error"]["message"]
    assert a["restaurant_id"] in message
    assert RESTAURANTS[a["restaurant_id"]]["name"] not in message

    blocked = pick(other_than=a["restaurant_id"], veg_type="nonveg")
    r = await mcp("add_to_cart", {"dish_id": blocked["id"], "replace_cart": True}, headers=headers)
    assert error_code(r) == "dish_blocked"
    assert await cart_ids(mcp, headers) == [a["id"]]  # a refused replace keeps the old cart

    cart = ok(await mcp("add_to_cart", {"dish_id": b["id"], "replace_cart": True}, headers=headers))
    assert [line["dish_id"] for line in cart["items"]] == [b["id"]]
    assert cart["restaurant"]["id"] == b["restaurant_id"]


async def test_budget_warning_comes_with_a_message(mcp, new_user):
    dish = pick(**SAFE)
    headers = await new_user(diet="veg", budget=dish["price"] + 10)
    cart = ok(await mcp("add_to_cart", {"dish_id": dish["id"], "quantity": 2}, headers=headers))
    over = dish["price"] - 10
    assert (cart["over_budget"], cart["over_by"]) == (True, over)  # a warning, not a refusal
    assert cart["message"] == f"Over the budget by {over}."


async def test_update_cart_item_sets_removes_and_rechecks(client, mcp, new_user):
    headers = await new_user(diet="nonveg")
    dish = with_allergen("peanut")
    ok(await mcp("add_to_cart", {"dish_id": dish["id"], "quantity": 2}, headers=headers))
    cart = ok(
        await mcp("update_cart_item", {"dish_id": dish["id"], "quantity": 3}, headers=headers)
    )
    assert cart["items"][0]["quantity"] == 3

    await client.put("/api/me", headers=headers, json={"allergens": ["peanut"]})
    up = await mcp("update_cart_item", {"dish_id": dish["id"], "quantity": 4}, headers=headers)
    assert error_code(up) == "dish_blocked"
    down = ok(
        await mcp("update_cart_item", {"dish_id": dish["id"], "quantity": 1}, headers=headers)
    )
    assert down["items"][0]["quantity"] == 1  # fewer is always allowed
    gone = ok(
        await mcp("update_cart_item", {"dish_id": dish["id"], "quantity": 0}, headers=headers)
    )
    assert gone["items"] == []
    missing = await mcp("update_cart_item", {"dish_id": dish["id"], "quantity": 1}, headers=headers)
    assert error_code(missing) == "not_found"


async def test_quantity_is_bounded_by_the_input_schema(mcp, new_user):
    headers = await new_user(diet="veg")
    dish = pick(**SAFE)
    for tool in ("add_to_cart", "update_cart_item"):
        r = await mcp(tool, {"dish_id": dish["id"], "quantity": 21}, headers=headers)
        assert r["isError"] and "quantity" in r["content"][0]["text"]


async def test_carts_belong_to_one_user(mcp, new_user):
    a, b = await new_user(diet="veg"), await new_user(diet="veg")
    dish = pick(**SAFE)
    ok(await mcp("add_to_cart", {"dish_id": dish["id"]}, headers=a))
    assert await cart_ids(mcp, b) == []
    missing = await mcp("update_cart_item", {"dish_id": dish["id"], "quantity": 0}, headers=b)
    assert error_code(missing) == "not_found"
    assert await cart_ids(mcp, a) == [dish["id"]]


async def test_view_cart_tool_matches_the_rest_cart(client, mcp, new_user):
    dish = pick(**SAFE)
    headers = await new_user(diet="veg", budget=100)
    ok(await mcp("add_to_cart", {"dish_id": dish["id"], "quantity": 3}, headers=headers))
    rest = (await client.get("/api/cart", headers=headers)).json()
    assert ok(await mcp("view_cart", headers=headers)) == rest


# --- US4: confirm, place, track, cancel (FR-010, FR-011, FR-015) ------------------------------

OPEN_BLR = [
    d
    for d in DISHES.values()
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


async def cart_of(mcp, headers, total):
    for dish_id, quantity in cart_for(total):
        ok(await mcp("add_to_cart", {"dish_id": dish_id, "quantity": quantity}, headers=headers))


async def buyer(new_user, **profile):
    return await new_user(**{"diet": "nonveg", **profile})  # any dish in OPEN_BLR is fine


async def test_preview_then_place(mcp, new_user):
    headers = await buyer(new_user, budget=500)
    await cart_of(mcp, headers, 686)
    preview = ok(await mcp("preview_order", headers=headers))
    assert preview["total"] == 686 and preview["eta_minutes"] > 0
    assert (preview["over_budget"], preview["over_by"]) == (True, 186)
    assert "186" in preview["message"] and preview["requires_second_confirmation"] is False
    assert preview["confirmation_id"].startswith("cnf_")

    args = {"confirmation_id": preview["confirmation_id"]}
    placed = ok(await mcp("place_order", args, headers=headers))
    assert placed["status"] == "placed" and placed["order"]["total"] == 686
    assert ok(await mcp("view_cart", headers=headers))["items"] == []
    again = ok(await mcp("place_order", args, headers=headers))  # never a second order
    assert again["order"]["id"] == placed["order"]["id"]


async def test_above_2000_needs_a_second_yes(mcp, new_user):
    headers = await buyer(new_user)
    await cart_of(mcp, headers, 2001)
    preview = ok(await mcp("preview_order", headers=headers))
    assert preview["requires_second_confirmation"] and "2,000" in preview["message"]
    first = ok(
        await mcp("place_order", {"confirmation_id": preview["confirmation_id"]}, headers=headers)
    )
    assert first["status"] == "second_confirmation_required" and first["message"]
    assert first["order"] is None and first["confirmation_id"] != preview["confirmation_id"]
    assert len(ok(await mcp("view_cart", headers=headers))["items"]) > 0  # nothing placed yet

    async def place(confirmation_id):
        return await mcp("place_order", {"confirmation_id": confirmation_id}, headers=headers)

    async def orders():
        return len(ok(await mcp("list_orders", headers=headers))["items"])

    repeat = ok(await place(preview["confirmation_id"]))  # the first id again
    assert repeat["status"] == "second_confirmation_required" and repeat["order"] is None
    assert repeat["confirmation_id"] == first["confirmation_id"] and await orders() == 0

    second = ok(await place(first["confirmation_id"]))
    assert second["status"] == "placed" and second["order"]["total"] == 2001
    again = ok(await place(first["confirmation_id"]))  # the second id again: the same order
    assert again["order"]["id"] == second["order"]["id"] and await orders() == 1
    late = await place(preview["confirmation_id"])  # the first id, now spent
    assert error_code(late) == "invalid_confirmation" and await orders() == 1


async def test_place_refusals(mcp, new_user, clock):
    headers = await buyer(new_user)
    await cart_of(mcp, headers, 686)
    missing = await mcp("place_order", {}, headers=headers)
    assert missing["isError"] and "confirmation_id" in missing["content"][0]["text"]

    preview = ok(await mcp("preview_order", headers=headers))
    clock.advance(5 * 60 + 1)  # confirmations last 5 minutes
    r = await mcp("place_order", {"confirmation_id": preview["confirmation_id"]}, headers=headers)
    assert error_code(r) == "confirmation_expired" and r["structuredContent"]["error"]["message"]

    preview = ok(await mcp("preview_order", headers=headers))
    dish_id, quantity = cart_for(686)[0]
    ok(
        await mcp(
            "update_cart_item", {"dish_id": dish_id, "quantity": quantity + 1}, headers=headers
        )
    )
    r = await mcp("place_order", {"confirmation_id": preview["confirmation_id"]}, headers=headers)
    assert error_code(r) == "cart_changed"


async def test_replacing_with_the_same_cart_still_voids_the_preview(mcp, new_user):
    headers = await new_user(diet="veg")
    dish = pick(**SAFE)
    ok(await mcp("add_to_cart", {"dish_id": dish["id"], "quantity": 2}, headers=headers))
    preview = ok(await mcp("preview_order", headers=headers))
    args = {"dish_id": dish["id"], "quantity": 2, "replace_cart": True}
    ok(await mcp("add_to_cart", args, headers=headers))  # the very same cart, rebuilt
    r = await mcp("place_order", {"confirmation_id": preview["confirmation_id"]}, headers=headers)
    assert error_code(r) == "cart_changed"


async def placed_order(mcp, headers):
    await cart_of(mcp, headers, 686)
    preview = ok(await mcp("preview_order", headers=headers))
    placed = ok(
        await mcp("place_order", {"confirmation_id": preview["confirmation_id"]}, headers=headers)
    )
    return placed["order"]["id"]


async def test_track_through_delivery_and_cancel_window(mcp, new_user, clock):
    headers = await buyer(new_user)
    order_id = await placed_order(mcp, headers)
    seen = []
    for _ in range(5):
        seen.append(ok(await mcp("track_order", {"order_id": order_id}, headers=headers))["status"])
        clock.advance(config.ORDER_STEP_SECONDS)
    assert seen == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]

    other = await placed_order(mcp, headers)
    clock.advance(2 * config.ORDER_STEP_SECONDS)  # PREPARING: the last stage to cancel in
    cancelled = ok(await mcp("cancel_order", {"order_id": other}, headers=headers))
    assert cancelled["status"] == "CANCELLED"
    assert ok(await mcp("cancel_order", {"order_id": other}, headers=headers)) == cancelled


async def test_order_tools_tell_the_model_to_ask_first(client, new_user):
    listed = await tools(client, await new_user())
    place = listed["place_order"]
    assert "yes" in place["description"] and "second" in place["description"]
    assert place["annotations"]["destructiveHint"] is True
    assert "yes" in listed["preview_order"]["description"]
    # no total, items or price: only the id, and allergies the user mentioned (GEN-28)
    assert list(place["inputSchema"]["properties"]) == ["confirmation_id", "exclude_allergens"]


async def test_an_allergy_said_in_chat_is_left_out_and_refused(mcp, new_user):
    """GEN-28: the profile has no allergies; the user said "peanut" in the chat. Every Lemon
    Rice at R001 contains peanut (data/dishes.json)."""
    headers = await new_user(diet="veg", allergens=[], city="Bengaluru")
    avoid = {"exclude_allergens": ["peanuts"]}  # aliases are normalised as in the profile
    page = ok(await mcp("search_restaurants", {"q": "rice"} | avoid, headers=headers))
    listed = [d for hit in page["items"] for d in hit["dishes"]]
    assert listed and all("peanut" not in d["allergens"] for d in listed)
    assert "saved in this user's profile" in page["note"] and "exclude_allergens" in page["note"]
    plain = ok(await mcp("search_restaurants", {"q": "rice"}, headers=headers))
    assert any("peanut" in d["allergens"] for hit in plain["items"] for d in hit["dishes"])
    menu = ok(await mcp("get_menu", {"restaurant_id": "R001"} | avoid, headers=headers))
    assert DISHES["D0015"]["restaurant_id"] == "R001" and "peanut" in DISHES["D0015"]["allergens"]
    assert menu["dishes"] and all("peanut" not in d["allergens"] for d in menu["dishes"])

    refused = await mcp("add_to_cart", {"dish_id": "D0015"} | avoid, headers=headers)
    assert refused["isError"] and refused["structuredContent"]["error"]["code"] == "dish_blocked"
    assert "allergic" in refused["structuredContent"]["error"]["message"]
    # added before the allergy was said: preview and place both check the cart again
    ok(await mcp("add_to_cart", {"dish_id": "D0015"}, headers=headers))
    card = await mcp("preview_order", avoid, headers=headers)
    assert card["structuredContent"]["error"]["code"] == "dish_blocked"
    cid = ok(await mcp("preview_order", {}, headers=headers))["confirmation_id"]
    placing = await mcp("place_order", {"confirmation_id": cid} | avoid, headers=headers)
    assert placing["structuredContent"]["error"]["code"] == "dish_blocked"
    assert ok(await mcp("list_orders", {}, headers=headers))["items"] == []


# --- ids always reach our own checks (FR-009) --------------------------------------------------


async def test_made_up_and_foreign_confirmation_ids_get_our_code(mcp, new_user):
    mine, theirs = await buyer(new_user), await buyer(new_user)
    await cart_of(mcp, mine, 686)
    await cart_of(mcp, theirs, 686)
    their_id = ok(await mcp("preview_order", headers=theirs))["confirmation_id"]
    for made_up in ("cnf_made_up", "not-even-cnf", their_id):
        r = await mcp("place_order", {"confirmation_id": made_up}, headers=mine)
        assert error_code(r) == "invalid_confirmation", made_up
    assert ok(await mcp("view_cart", headers=mine))["items"]  # nothing was placed


async def test_foreign_and_made_up_order_ids_get_our_code(mcp, new_user):
    owner, stranger = await buyer(new_user), await buyer(new_user)
    order_id = await placed_order(mcp, owner)
    for tool in ("track_order", "cancel_order"):
        for order in (order_id, "abc"):
            r = await mcp(tool, {"order_id": order}, headers=stranger)
            assert error_code(r) == "not_found", (tool, order)
    assert ok(await mcp("track_order", {"order_id": order_id}, headers=owner))["status"] == (
        "PLACED"
    )


# --- searching by a cuisine word (case 13 of the full eval run) --------------------------------


def dish_ids(page):
    return {d["id"] for h in page["items"] for d in h["dishes"]}


async def test_q_dessert_finds_the_safe_desserts_under_150(mcp, new_user):
    """Bengaluru has Fruit Custard at ₹100 (D1354) and ₹148 (D0153), safe for a tree-nut
    allergy; no dish is named "dessert", so q has to match the restaurant's cuisine."""
    headers = await new_user(diet="veg", allergens=["tree_nut"], city="Bengaluru")
    args = {"q": "dessert", "max_price": 150, "limit": 100}
    page = ok(await mcp("search_restaurants", args, headers=headers))
    found = dish_ids(page)
    assert found & {"D1354", "D0153"}
    for dish_id in found:  # the safety and price filters are unchanged
        dish = DISHES[dish_id]
        assert dish["price"] <= 150 and "tree_nut" not in dish["allergens"]
        assert dish["veg_type"] == "veg"


async def test_the_cuisine_filter_ignores_case_spaces_and_a_plural(mcp, new_user):
    headers = await new_user(diet="veg", allergens=["tree_nut"], city="Bengaluru")
    seen = []
    for cuisine in ("dessert", "Desserts", " DESSERT "):
        args = {"cuisine": cuisine, "max_price": 150, "limit": 100}
        page = ok(await mcp("search_restaurants", args, headers=headers))
        assert page["items"] and all(h["cuisine"] == "Desserts" for h in page["items"])
        seen.append({h["id"] for h in page["items"]})
    assert seen[0] == seen[1] == seen[2]


async def test_mumbai_still_has_no_dessert_under_150(mcp, new_user):
    headers = await new_user(diet="veg", allergens=["tree_nut"], city="Mumbai")
    for args in ({"q": "dessert", "max_price": 150}, {"cuisine": "dessert", "max_price": 150}):
        page = ok(await mcp("search_restaurants", args, headers=headers))
        assert page["items"] == [] and page["total"] == 0, args


async def test_q_matches_a_cuisine_only_as_the_whole_word(mcp, new_user):
    headers = await new_user(diet="nonveg", city="Bengaluru")
    page = ok(await mcp("search_restaurants", {"q": "food", "limit": 100}, headers=headers))
    for hit in page["items"]:  # "food" is part of "Street Food" and "Seafood", not a cuisine
        assert "food" in hit["name"].lower() or any(
            "food" in d["name"].lower() for d in hit["dishes"]
        )


async def test_a_menu_search_ignores_the_cuisine(mcp, new_user):
    biryani_place = next(r for r in RESTAURANTS.values() if r["cuisine"] == "Biryani")
    headers = await new_user(diet="nonveg", city=biryani_place["city"])
    args = {"restaurant_id": biryani_place["id"], "q": "biryani"}
    menu = ok(await mcp("get_menu", args, headers=headers))
    assert menu["dishes"] and all("biryani" in d["name"].lower() for d in menu["dishes"])


# --- the prompt names only real search parameters, and they say when to use them ----------


async def test_the_prompt_names_only_parameters_the_search_tools_have():
    import re

    from twiggy import mcp_server
    from twiggy.agent import prompt

    tools = {t.name: t.input_schema["properties"] for t in await mcp_server.server.list_tools()}
    named = set(re.findall(r"\b(?:min|max)_[a-z]+\b|\bveg_only\b", prompt.SYSTEM))
    assert {"max_price", "max_eta", "min_spice", "max_spice", "veg_only"} <= named
    for name in ("search_restaurants", "get_menu"):
        assert named <= set(tools[name]), (name, named - set(tools[name]))
        for field, words in (("max_price", "price limit"), ("max_eta", "only when")):
            assert words in tools[name][field]["description"], (name, field)
    # live 26 Dec: Genie asked "North Indian, South Indian or Chinese?", the user said "North
    # Indian", and every search left the cuisine out
    cuisine = tools["search_restaurants"]["cuisine"]["description"]
    assert "one-word answer to a question about cuisine" in cuisine and "follow-up" in cuisine
    assert "your own question" not in cuisine  # read by every MCP client, not only Genie
    assert "outside it" in cuisine  # "actually, a biryani" drops North Indian
