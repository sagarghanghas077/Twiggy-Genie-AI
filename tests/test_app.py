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


# --- client_address: which header names the caller (T027, research.md R11) --------------------


def request_with(headers: dict, host="10.9.9.9"):
    from starlette.requests import Request

    raw = [(k.lower().encode(), v.encode()) for k, v in headers.items()]
    return Request({"type": "http", "headers": raw, "client": (host, 1234)})


def test_cloudflare_header_names_the_caller_behind_the_proxy(monkeypatch):
    from twiggy import config, limits

    monkeypatch.setattr(config, "TRUST_FORWARDED_FOR", True)
    monkeypatch.setattr(config, "TRUST_CF_CONNECTING_IP", True)
    both = {"CF-Connecting-IP": "203.0.113.7", "X-Forwarded-For": "198.51.100.1, 10.1.1.1"}
    assert limits.client_address(request_with(both)) == "203.0.113.7"  # X-Forwarded-For ignored
    xff = {"X-Forwarded-For": "198.51.100.1, 10.1.1.1"}
    assert limits.client_address(request_with(xff)) == "10.1.1.1"  # the fallback, as before
    assert limits.client_address(request_with({})) == "10.9.9.9"


def test_cloudflare_header_is_ignored_until_switched_on(monkeypatch):
    from twiggy import config, limits

    monkeypatch.setattr(config, "TRUST_FORWARDED_FOR", True)
    monkeypatch.setattr(config, "TRUST_CF_CONNECTING_IP", False)
    both = {"CF-Connecting-IP": "203.0.113.7", "X-Forwarded-For": "198.51.100.1, 10.1.1.1"}
    assert limits.client_address(request_with(both)) == "10.1.1.1"


def test_no_header_is_trusted_without_a_proxy(monkeypatch):
    from twiggy import config, limits

    monkeypatch.setattr(config, "TRUST_FORWARDED_FOR", False)
    monkeypatch.setattr(config, "TRUST_CF_CONNECTING_IP", True)
    forged = {"CF-Connecting-IP": "203.0.113.7", "X-Forwarded-For": "198.51.100.1"}
    assert limits.client_address(request_with(forged)) == "10.9.9.9"
