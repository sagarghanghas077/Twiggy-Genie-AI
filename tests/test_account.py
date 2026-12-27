"""Accounts and profiles: sign up, log in, read and edit only your own profile."""

from sqlalchemy import select

from twiggy import service
from twiggy.models import User

SIGNUP = {
    "email": "Asha@Example.com",
    "password": "correct horse",
    "name": "Asha",
    "diet": "veg",
    "allergens": ["peanut"],
    "city": "Bengaluru",
    "budget": 500,
}


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


async def signup(client, **changes):
    return await client.post("/api/auth/signup", json={**SIGNUP, **changes})


async def test_allergen_names_are_forgiving_at_signup_update_and_test_token(client):
    r = await signup(client, allergens=["Groundnuts", "milk"])
    assert r.status_code == 200 and r.json()["user"]["allergens"] == ["dairy", "peanut"]
    headers = bearer(r.json()["token"])
    me = await client.put("/api/me", headers=headers, json={"allergens": ["Tree nuts", "eggs"]})
    assert me.status_code == 200 and me.json()["allergens"] == ["egg", "tree_nut"]
    token = await client.post(
        "/api/eval/token", json={"diet": "veg", "allergens": ["soya"], "city": "Pune"}
    )
    me = await client.get("/api/me", headers=bearer(token.json()["token"]))
    assert me.json()["allergens"] == ["soy"]


async def test_an_unknown_allergen_is_422_everywhere(client):
    assert (await signup(client, allergens=["nutmeg"])).status_code == 422
    headers = bearer((await signup(client)).json()["token"])
    r = await client.put("/api/me", headers=headers, json={"allergens": ["peanut", "nutmeg"]})
    assert r.status_code == 422 and "allowed: dairy" in r.text
    token = await client.post(
        "/api/eval/token", json={"diet": "veg", "allergens": ["nutmeg"], "city": "Pune"}
    )
    assert token.status_code == 422
    me = await client.get("/api/me", headers=headers)
    assert me.json()["allergens"] == ["peanut"]  # the refused update changed nothing


async def test_signup_then_login(client):
    r = await signup(client)
    assert r.status_code == 200
    body = r.json()
    assert body["user"]["email"] == "asha@example.com"  # stored lower-case
    assert body["user"]["diet"] == "veg" and body["user"]["allergens"] == ["peanut"]
    assert "password" not in body["user"] and "password_hash" not in body["user"]

    r = await client.post(
        "/api/auth/login", json={"email": "ASHA@example.com", "password": "correct horse"}
    )
    assert r.status_code == 200
    me = await client.get("/api/me", headers=bearer(r.json()["token"]))
    assert me.status_code == 200 and me.json()["name"] == "Asha"


async def test_wrong_password_and_unknown_email_look_the_same(client):
    await signup(client)
    wrong = await client.post(
        "/api/auth/login", json={"email": SIGNUP["email"], "password": "nope" * 3}
    )
    unknown = await client.post(
        "/api/auth/login", json={"email": "x@y.com", "password": "nope" * 3}
    )
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert wrong.json()["error"]["code"] == "invalid_credentials"


async def test_duplicate_email(client):
    await signup(client)
    r = await signup(client, email="asha@example.com")
    assert r.status_code == 409 and r.json()["error"]["code"] == "email_taken"


async def test_bad_signup_values_are_422(client):
    for change in (
        {"password": "short"},
        {"diet": "vegan"},
        {"allergens": ["kryptonite"]},
        {"city": "Atlantis"},
        {"email": "not-an-email"},
        {"budget": 0},
    ):
        r = await signup(client, **change)
        assert r.status_code == 422, change
        assert r.json()["error"]["code"] == "validation_error"


async def test_password_length_is_8_to_128(client):
    for n, status in ((7, 422), (8, 200), (128, 200), (129, 422)):
        r = await signup(client, email=f"len{n}@example.com", password="p" * n)
        assert r.status_code == status, n
        if status == 422:
            assert "password" in r.json()["error"]["message"]


async def test_diet_and_city_are_cleaned(client):
    r = await signup(client, diet="Non-Veg", city="  mumbai ")
    assert r.json()["user"]["diet"] == "nonveg" and r.json()["user"]["city"] == "Mumbai"


async def test_no_token_and_bad_token_are_unauthorized(client):
    for headers in ({}, bearer("not-a-real-token"), {"Authorization": "Basic abc"}):
        r = await client.get("/api/me", headers=headers)
        assert r.status_code == 401 and r.json()["error"]["code"] == "unauthorized"


async def test_expired_token_is_unauthorized(client, clock):
    token = (await signup(client)).json()["token"]
    assert (await client.get("/api/me", headers=bearer(token))).status_code == 200
    clock.advance(7 * 24 * 3600 + 1)
    r = await client.get("/api/me", headers=bearer(token))
    assert r.status_code == 401 and r.json()["error"]["code"] == "unauthorized"


async def test_logout_ends_this_token_on_rest_and_mcp(client):
    token = (await signup(client)).json()["token"]
    other = (
        await client.post(
            "/api/auth/login", json={"email": SIGNUP["email"], "password": SIGNUP["password"]}
        )
    ).json()["token"]
    r = await client.post("/api/auth/logout", headers=bearer(token))
    assert r.status_code == 200 and r.json() == {"status": "logged_out"}
    me = await client.get("/api/me", headers=bearer(token))
    assert me.status_code == 401 and "email" not in me.text
    tools = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    accept = {"Accept": "application/json, text/event-stream"}
    mcp = await client.post("/mcp", json=tools, headers=bearer(token) | accept)
    assert mcp.status_code == 401
    assert (await client.post("/api/auth/logout", headers=bearer(token))).status_code == 401
    assert (await client.get("/api/me", headers=bearer(other))).status_code == 200  # only this one


async def test_update_profile_changes_only_what_is_sent(client):
    token = (await signup(client)).json()["token"]
    r = await client.put(
        "/api/me",
        headers=bearer(token),
        json={"diet": "jain", "budget": None, "address_line": "12 MG Road"},
    )
    assert r.status_code == 200
    me = r.json()
    assert (me["diet"], me["budget"], me["address_line"]) == ("jain", None, "12 MG Road")
    assert me["allergens"] == ["peanut"] and me["city"] == "Bengaluru"  # untouched


async def test_bad_update_is_422_and_changes_nothing(client):
    token = (await signup(client)).json()["token"]
    r = await client.put("/api/me", headers=bearer(token), json={"diet": "vegan"})
    assert r.status_code == 422
    assert (await client.get("/api/me", headers=bearer(token))).json()["diet"] == "veg"


async def test_users_only_see_their_own_profile(client):
    a = (await signup(client)).json()["token"]
    b = (await signup(client, email="bob@example.com", name="Bob", diet="nonveg")).json()["token"]
    await client.put("/api/me", headers=bearer(b), json={"name": "Bobby"})
    me_a = (await client.get("/api/me", headers=bearer(a))).json()
    assert me_a["name"] == "Asha" and me_a["diet"] == "veg"


async def test_user_without_password_cannot_log_in(client, session):
    session.add(
        User(email="eval-1@eval.invalid", password_hash=None, is_eval=True, diet="veg", city="Pune")
    )
    await session.commit()
    r = await client.post(
        "/api/auth/login", json={"email": "eval-1@eval.invalid", "password": "anything goes"}
    )
    assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_credentials"


async def test_position_both_or_neither(client):
    token = (await signup(client)).json()["token"]
    for body in ({"lat": 12.97}, {"lng": 77.59}):
        r = await client.put("/api/me", headers=bearer(token), json=body)
        assert r.status_code == 422, body


async def test_position_must_be_near_the_city(client, session):
    lat, lng = await service.city_centre(session, "Bengaluru")
    ok = await signup(client, lat=lat, lng=lng)
    assert ok.status_code == 200
    token = ok.json()["token"]
    far = await client.put("/api/me", headers=bearer(token), json={"lat": lat + 1, "lng": lng})
    assert far.status_code == 422  # about 111 km away
    near = await client.put("/api/me", headers=bearer(token), json={"lat": lat + 0.1, "lng": lng})
    assert near.status_code == 200  # about 11 km away
    assert (await session.execute(select(User).where(User.email == "asha@example.com"))).one()


async def test_changing_city_with_an_old_position_says_what_to_do(client, session):
    lat, lng = await service.city_centre(session, "Bengaluru")
    token = (await signup(client, lat=lat, lng=lng)).json()["token"]
    r = await client.put("/api/me", headers=bearer(token), json={"city": "Mumbai"})
    assert r.status_code == 422 and "new lat/lng" in r.json()["error"]["message"]
    r = await client.put(
        "/api/me", headers=bearer(token), json={"city": "Mumbai", "lat": None, "lng": None}
    )
    assert r.status_code == 200 and r.json()["city"] == "Mumbai" and r.json()["lat"] is None


# --- Spec 005 story 2: no fixed clock outside the test token (T022) ------------------------------


async def test_signup_and_profile_update_never_store_a_clock(client, session):
    r = await signup(client, email="clock@example.com", clock="13:00")
    assert r.status_code in (200, 201), r.text
    headers = bearer(r.json()["token"])
    assert (await client.put("/api/me", headers=headers, json={"clock": "01:00"})).status_code in (
        200,
        422,
    )
    user = (
        await session.execute(select(User).where(User.email == "clock@example.com"))
    ).scalar_one()
    assert user.fixed_clock is None
