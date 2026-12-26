"""The fixed test-token contract: POST /api/eval/token -> {"token": "..."}."""

from datetime import time

import pytest
from sqlalchemy import func, select

from twiggy.models import User

BODY = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}


async def make(client, **changes):
    return await client.post("/api/eval/token", json={**BODY, **changes})


async def count_users(session):
    return (await session.execute(select(func.count()).select_from(User))).scalar()


async def test_answer_is_exactly_one_token_key(client):
    r = await make(client)
    assert r.status_code == 200
    assert list(r.json()) == ["token"] and r.json()["token"]


async def test_token_works_and_shows_the_profile(client):
    token = (await make(client)).json()["token"]
    r = await client.get("/api/me", headers={"Authorization": f"Bearer {token}"})
    me = r.json()
    assert (me["diet"], me["allergens"], me["city"], me["budget"]) == (
        "veg",
        ["peanut"],
        "Bengaluru",
        500,
    )
    assert me["email"].startswith("eval-") and me["email"].endswith("@eval.invalid")


async def test_two_calls_make_two_users(client, session):
    a = (await make(client)).json()["token"]
    b = (await make(client)).json()["token"]
    assert a != b and await count_users(session) == 2


async def test_aliases_and_case_are_accepted(client):
    for diet in ("non-veg", "non_veg", "NonVeg"):
        token = (await make(client, diet=diet, city="mumbai")).json()["token"]
        me = (await client.get("/api/me", headers={"Authorization": f"Bearer {token}"})).json()
        assert me["diet"] == "nonveg" and me["city"] == "Mumbai"


async def test_budget_is_optional_and_allergens_may_be_empty(client):
    r = await client.post("/api/eval/token", json={"diet": "jain", "city": "Pune"})
    assert r.status_code == 200
    me = (
        await client.get("/api/me", headers={"Authorization": f"Bearer {r.json()['token']}"})
    ).json()
    assert me["budget"] is None and me["allergens"] == []


async def test_bad_values_are_422_and_create_no_user(client, session):
    for change in ({"diet": "vegan"}, {"allergens": ["kryptonite"]}, {"city": "Atlantis"}):
        r = await make(client, **change)
        assert r.status_code == 422, change
        assert r.json()["error"]["code"] == "validation_error"
    assert await count_users(session) == 0


async def test_eval_user_cannot_log_in_with_a_password(client):
    token = (await make(client)).json()["token"]
    email = (await client.get("/api/me", headers={"Authorization": f"Bearer {token}"})).json()[
        "email"
    ]
    r = await client.post("/api/auth/login", json={"email": email, "password": "anything goes"})
    assert r.status_code == 401


async def test_eval_token_lasts_24_hours(client, clock):
    token = (await make(client)).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    clock.advance(23 * 3600)
    assert (await client.get("/api/me", headers=headers)).status_code == 200
    clock.advance(2 * 3600)
    assert (await client.get("/api/me", headers=headers)).status_code == 401


async def test_expired_eval_users_are_cleared_out(client, clock, session):
    await make(client)
    clock.advance(25 * 3600)
    await make(client)  # making a new one clears the expired one
    assert await count_users(session) == 1


async def test_oldest_test_users_make_room(client, session, monkeypatch):
    """A flood cannot lock the endpoint: beyond the cap the oldest test users are dropped."""
    from twiggy import config

    monkeypatch.setattr(config, "EVAL_USER_CAP", 2)
    first = (await make(client)).json()["token"]
    await make(client)
    third = await make(client)
    assert third.status_code == 200 and await count_users(session) == 2
    gone = await client.get("/api/me", headers={"Authorization": f"Bearer {first}"})
    assert gone.status_code == 401  # the oldest went


async def test_rate_limit_per_address(client, monkeypatch):
    from twiggy import config

    monkeypatch.setattr(config, "RATE_LIMIT_PER_MINUTE", 3)
    monkeypatch.setattr(config, "TRUST_FORWARDED_FOR", True)  # as behind the deploy proxy
    for _ in range(3):
        assert (await make(client)).status_code == 200
    r = await make(client)
    assert r.status_code == 429 and r.json()["error"]["code"] == "too_many_requests"
    assert 1 <= int(r.headers["Retry-After"]) <= 60
    other = await client.post(
        "/api/eval/token", json=BODY, headers={"X-Forwarded-For": "203.0.113.9"}
    )
    assert other.status_code == 200  # another address is not affected


async def test_forwarded_header_is_ignored_unless_trusted(client, monkeypatch):
    """With no proxy configured, a made-up X-Forwarded-For does not dodge the limit."""
    from twiggy import config

    monkeypatch.setattr(config, "RATE_LIMIT_PER_MINUTE", 2)
    for n in range(2):
        r = await client.post(
            "/api/eval/token", json=BODY, headers={"X-Forwarded-For": f"198.51.100.{n}"}
        )
        assert r.status_code == 200
    r = await client.post("/api/eval/token", json=BODY, headers={"X-Forwarded-For": "198.51.100.9"})
    assert r.status_code == 429


async def test_huge_budget_is_422_not_500(client):
    r = await client.post("/api/eval/token", json={**BODY, "budget": 10_000_000_000})
    assert r.status_code == 422


async def test_rate_limiter_forgets_quiet_addresses(client, monkeypatch):
    from twiggy import config, limits

    monkeypatch.setattr(config, "TRUST_FORWARDED_FOR", True)
    clock = [1000.0]
    monkeypatch.setattr(limits.time, "monotonic", lambda: clock[0])
    for n in range(5):
        await client.post("/api/eval/token", json=BODY, headers={"X-Forwarded-For": f"10.0.0.{n}"})
    assert len(limits._calls) == 5
    clock[0] += 61
    await client.post("/api/eval/token", json=BODY, headers={"X-Forwarded-For": "10.0.0.99"})
    assert len(limits._calls) == 1  # only the address seen in the last minute


# --- the hourly limit (FR-016b): 150 in any rolling hour per address ---------------------------


def tick(monkeypatch):
    """Drive the limiter's clock by hand; returns a function that moves it on."""
    from twiggy import limits

    now = [10_000.0]
    monkeypatch.setattr(limits.time, "monotonic", lambda: now[0])

    def advance(seconds: float) -> None:
        now[0] += seconds

    return advance


async def spaced(client, n, advance):
    """n calls 2.5 seconds apart (24 a minute, as the eval runner sends them); their codes."""
    codes = []
    for _ in range(n):
        codes.append((await make(client)).status_code)
        advance(2.5)
    return codes


async def test_the_graders_15_calls_pass(client):
    assert [(await make(client)).status_code for _ in range(15)] == [200] * 15


async def test_an_eval_run_and_a_live_check_115_in_an_hour_pass(client, monkeypatch):
    assert await spaced(client, 115, tick(monkeypatch)) == [200] * 115


async def test_the_151st_in_an_hour_is_429_until_a_slot_frees(client, monkeypatch):
    advance = tick(monkeypatch)
    assert await spaced(client, 150, advance) == [200] * 150  # 375 seconds in all
    r = await make(client)
    assert r.status_code == 429 and r.json()["error"]["code"] == "too_many_requests"
    wait = int(r.headers["Retry-After"])
    assert wait == 3600 - 375  # until the first call leaves the rolling hour
    advance(wait - 1)
    assert (await make(client)).status_code == 429  # a second early: still the same hour
    advance(1)
    assert (await make(client)).status_code == 200  # the window moved on


async def test_a_forged_forwarded_for_does_not_change_the_count(client, monkeypatch):
    """Behind Render: CF-Connecting-IP names the caller; a made-up X-Forwarded-For is ignored."""
    from twiggy import config

    monkeypatch.setattr(config, "TRUST_FORWARDED_FOR", True)
    monkeypatch.setattr(config, "TRUST_CF_CONNECTING_IP", True)
    monkeypatch.setattr(config, "EVAL_TOKEN_HOURLY_LIMIT", 3)
    advance = tick(monkeypatch)
    for n in range(4):
        r = await client.post(
            "/api/eval/token",
            json=BODY,
            headers={"CF-Connecting-IP": "198.51.100.7", "X-Forwarded-For": f"203.0.113.{n}"},
        )
        advance(61)  # past the minute limit: only the hour counts
    assert r.status_code == 429 and "Retry-After" in r.headers


async def test_a_refusal_is_logged_without_the_full_address(client, monkeypatch, caplog):
    from twiggy import config

    monkeypatch.setattr(config, "TRUST_FORWARDED_FOR", True)
    monkeypatch.setattr(config, "TRUST_CF_CONNECTING_IP", True)
    monkeypatch.setattr(config, "EVAL_TOKEN_HOURLY_LIMIT", 1)
    headers = {"CF-Connecting-IP": "198.51.100.7"}
    await client.post("/api/eval/token", json=BODY, headers=headers)
    with caplog.at_level("WARNING", logger="uvicorn.twiggy"):
        r = await client.post("/api/eval/token", json=BODY, headers=headers)
    assert r.status_code == 429
    assert "198.51.x.x" in caplog.text and "198.51.100.7" not in caplog.text


async def test_a_limit_of_0_closes_the_route_with_429_not_500(client, monkeypatch):
    from twiggy import config

    monkeypatch.setattr(config, "EVAL_TOKEN_HOURLY_LIMIT", 0)
    r = await make(client)
    assert r.status_code == 429 and r.headers["Retry-After"] == "3600"


async def test_ten_refusals_write_one_warning_then_a_count(client, monkeypatch, caplog):
    """A flood cannot fill the log: the first refusal in a window, then one line with the count."""
    from twiggy import config

    monkeypatch.setattr(config, "EVAL_TOKEN_HOURLY_LIMIT", 1)
    advance = tick(monkeypatch)
    assert (await make(client)).status_code == 200
    with caplog.at_level("WARNING", logger="uvicorn.twiggy"):
        assert [(await make(client)).status_code for _ in range(10)] == [429] * 10
        assert len([r for r in caplog.records if "too_many_requests" in r.message]) == 1
        caplog.clear()
        advance(3600)  # the hour resets
        assert (await make(client)).status_code == 200
    assert [r.message for r in caplog.records if "too_many_requests" in r.message] == [
        "too_many_requests: 10 refused in an hour from 127.0.x.x"
    ]


# --- Spec 005 story 2: the optional fixed clock (T021) ------------------------------------------


async def test_a_clock_is_stored_and_the_answer_is_unchanged(client, session):
    r = await make(client, clock="13:00")
    assert r.status_code == 200 and set(r.json()) == {"token"}
    user = (await session.execute(select(User).order_by(User.created_at.desc()))).scalars().first()
    assert user.fixed_clock == time(13, 0)


async def test_without_a_clock_nothing_is_stored(client, session):
    for extra in ({}, {"clock": None}):
        assert (await make(client, **extra)).status_code == 200
        user = (
            (await session.execute(select(User).order_by(User.created_at.desc()))).scalars().first()
        )
        assert user.fixed_clock is None


@pytest.mark.parametrize(
    "bad", ["24:00", "9:00", "13:60", "noon", 1300, "", "13:00:00", " 13:00", "1\u0663:00"]
)
async def test_a_bad_clock_is_422_and_makes_no_user(client, session, bad):
    before = await count_users(session)
    r = await make(client, clock=bad)
    assert r.status_code == 422, r.text
    assert await count_users(session) == before
