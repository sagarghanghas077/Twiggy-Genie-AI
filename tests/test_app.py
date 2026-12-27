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


# --- the web page (T038) -----------------------------------------------------------------------


async def test_the_web_page_is_served_without_shadowing_the_api(client, tmp_path):
    from twiggy.main import app, serve_web

    (tmp_path / "index.html").write_text("<p>genie page</p>")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("let genie = 1;")
    before = list(app.router.routes)
    # this test's page, not a real build that may sit in web/dist
    app.router.routes[:] = [r for r in before if getattr(r, "name", None) != "web"]
    serve_web(tmp_path)
    try:
        page = await client.get("/")
        script = await client.get("/assets/app.js")
        health = await client.get("/health")
        unknown = await client.get("/api/nothing-here")
        posted = await client.post("/api/nothing-here")
        wrong_method = await client.get("/api/genie/chat")
        me = await client.get("/api/me")
        mcp = await client.post("/mcp", json={})
    finally:
        app.router.routes[:] = before
    assert page.status_code == 200 and "genie page" in page.text
    assert page.headers["cache-control"] == "no-cache"  # a deploy renames the asset files
    assert script.status_code == 200 and "genie" in script.text
    assert health.json() == {"status": "ok"}
    assert unknown.status_code == 404 and unknown.json()["error"]["code"] == "not_found"
    assert posted.status_code == 404
    assert wrong_method.status_code == 405
    assert me.status_code == 401 and me.json()["error"]["code"] == "unauthorized"
    assert mcp.status_code == 401  # the MCP gate, not a static file


async def test_health_checks_the_database_only_when_asked(client, monkeypatch):
    """SMK-01: /health?db=1 runs one query; plain /health (the uptime monitor) never does."""
    r = await client.get("/health", params={"db": "1"})
    assert r.status_code == 200 and r.json() == {"status": "ok", "database": "ok"}

    from twiggy import db

    def down():
        raise ConnectionError("no database")

    monkeypatch.setattr(db, "sessionmaker", down)
    r = await client.get("/health", params={"db": "1"})
    assert r.status_code == 503 and r.json() == {"status": "error", "database": "unreachable"}
    assert (await client.get("/health")).json() == {"status": "ok"}  # no query at all
