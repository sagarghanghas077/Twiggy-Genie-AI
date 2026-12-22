async def test_health(client):
    r = await client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


async def test_unknown_route_uses_the_error_shape(client):
    r = await client.get("/api/nope")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"


async def test_test_setup_empties_users_between_tests(session):
    from sqlalchemy import text

    assert (await session.execute(text("select count(*) from users"))).scalar() == 0


async def test_wrong_method_uses_the_error_shape(client):
    r = await client.post("/health")
    assert r.status_code == 405 and r.json()["error"]["code"] == "method_not_allowed"
