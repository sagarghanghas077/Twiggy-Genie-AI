"""list_orders in REST and MCP: newest first, the token's user only (specs/003 FR-003a, FR-003c)."""

from tests.test_orders import OPEN_BLR, fill, place, preview


async def order(client, headers, dish):
    await fill(client, headers, [(dish["id"], 1)])
    r = await place(client, headers, (await preview(client, headers))["confirmation_id"])
    assert r.status_code == 200, r.text
    return r.json()["order"]["id"]


async def test_newest_first_with_limit_and_no_description(client, new_user, clock):
    headers = await new_user("nonveg")
    ids = []
    for dish in OPEN_BLR[:3]:
        ids.append(await order(client, headers, dish))
        clock.advance(60)
    r = await client.get("/api/orders", headers=headers)
    assert r.status_code == 200
    items = r.json()["items"]
    assert [o["id"] for o in items] == ids[::-1]
    assert set(items[0]["restaurant"]) == {"id", "name"}  # never a description
    assert items[0]["items"][0]["quantity"] == 1
    r = await client.get("/api/orders", headers=headers, params={"limit": 2})
    assert [o["id"] for o in r.json()["items"]] == ids[:0:-1]


async def test_limit_bounds(client, new_user):
    headers = await new_user("nonveg")
    for limit in (0, 21):
        r = await client.get("/api/orders", headers=headers, params={"limit": limit})
        assert r.status_code == 422


async def test_no_orders_is_an_empty_list_and_no_token_is_401(client, new_user):
    headers = await new_user()
    assert (await client.get("/api/orders", headers=headers)).json() == {"items": []}
    assert (await client.get("/api/orders")).status_code == 401


async def test_user_a_never_sees_user_b(client, new_user, mcp):
    a, b = await new_user("nonveg"), await new_user("nonveg")
    await order(client, b, OPEN_BLR[0])
    assert (await client.get("/api/orders", headers=a)).json() == {"items": []}
    result = await mcp("list_orders", {}, headers=a)
    assert not result["isError"] and result["structuredContent"] == {"items": []}


async def test_mcp_tool_lists_own_orders_and_checks_limit(client, new_user, mcp):
    headers = await new_user("nonveg")
    order_id = await order(client, headers, OPEN_BLR[0])
    result = await mcp("list_orders", {"limit": 1}, headers=headers)
    assert not result["isError"]
    assert [o["id"] for o in result["structuredContent"]["items"]] == [order_id]
    assert (await mcp("list_orders", {"limit": 21}, headers=headers))["isError"]
