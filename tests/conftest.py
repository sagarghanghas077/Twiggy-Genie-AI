"""Shared test setup.

Tests run against a real Postgres named by TEST_DATABASE_URL. That URL is copied over
DATABASE_URL before anything from twiggy is imported, so the app, Alembic and the seed can
never touch the development database.
"""

import asyncio
import os
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_test_url = os.environ.get("TEST_DATABASE_URL")
if not _test_url:
    pytest.exit("TEST_DATABASE_URL is not set (see .env.example)", returncode=2)
if not _test_url.rsplit("/", 1)[-1].split("?")[0].endswith("_test"):
    pytest.exit("TEST_DATABASE_URL must name a database ending in '_test': tests empty tables", 2)
if _test_url == os.environ.get("DATABASE_URL"):
    pytest.exit("TEST_DATABASE_URL must differ from DATABASE_URL", returncode=2)
os.environ["DATABASE_URL"] = _test_url

import httpx  # noqa: E402
import pytest_asyncio  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import create_async_engine  # noqa: E402

from twiggy import config, db, limits, rules, seed  # noqa: E402
from twiggy.main import app  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _schema():
    """Build the schema from the migration, so the migration itself is tested."""

    async def wipe():
        engine = create_async_engine(os.environ["DATABASE_URL"])
        async with engine.begin() as conn:
            await conn.execute(text("DROP SCHEMA public CASCADE"))
            await conn.execute(text("CREATE SCHEMA public"))
        await engine.dispose()

    asyncio.run(wipe())  # also clears a half-migrated database
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, check=True)


@pytest_asyncio.fixture(scope="session", autouse=True)
async def _catalogue(_schema):
    async with db.sessionmaker()() as session:
        await seed.seed(session)


@pytest.fixture(autouse=True)
def _fresh_rate_limits():
    limits.reset()


@pytest_asyncio.fixture(autouse=True)
async def _clean(_catalogue):
    """Start every test with no users (the cascade empties carts, tokens, confirmations, orders)."""
    async with db.sessionmaker()() as session:
        await session.execute(text("TRUNCATE users CASCADE"))
        await session.commit()


@pytest_asyncio.fixture
async def session():
    async with db.sessionmaker()() as s:
        yield s


@pytest_asyncio.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


class Clock:
    """A controllable clock. Replaces rules.now, which everything time-related reads."""

    def __init__(self):
        self.current = rules.now()

    def now(self):
        return self.current

    def advance(self, seconds: float):
        self.current += timedelta(seconds=seconds)


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(rules, "now", c.now)
    return c


@pytest_asyncio.fixture
async def new_user(client):
    """Make a user through the test-token endpoint; returns auth headers."""

    async def make(diet="veg", allergens=(), city="Bengaluru", budget=None):
        body = {"diet": diet, "allergens": list(allergens), "city": city}
        if budget is not None:
            body["budget"] = budget
        r = await client.post("/api/eval/token", json=body)
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['token']}"}

    return make


@pytest_asyncio.fixture(scope="session", autouse=True)
async def _mcp_running():
    """The MCP session manager may run once per process; the test client skips the lifespan.

    It runs inside one task we own: anyio requires its task group to be left by the task that
    entered it, and pytest-asyncio sets up and tears down a fixture in different tasks.
    """
    from twiggy import mcp_server

    started, stop = asyncio.Event(), asyncio.Event()

    async def run():
        async with mcp_server.session_manager.run():
            started.set()
            await stop.wait()

    task = asyncio.create_task(run())
    await started.wait()
    yield
    stop.set()
    await task


MCP_HEADERS = {"accept": "application/json, text/event-stream"}


@pytest_asyncio.fixture
async def mcp(client):
    """Call a tool over /mcp with raw JSON-RPC (stateless mode needs no handshake).

    Returns the JSON-RPC `result`: {"content", "structuredContent", "isError"}.
    """

    async def call(tool, args=None, headers=None, query_token=None):
        r = await client.post(
            "/mcp",
            params={"token": query_token} if query_token else None,
            headers={**MCP_HEADERS, **(headers or {})},
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": tool, "arguments": args or {}},
            },
        )
        assert r.status_code == 200, r.text
        return r.json()["result"]

    return call


@pytest.fixture
def genie(monkeypatch):
    """Genie with the scripted model, calling /mcp on the in-process app.

    `genie.model` is the primary FakeModel: set `genie.model.script` before chatting.
    `genie.fallback` is a second one, used only after `genie.use_fallback()`.
    """
    from types import SimpleNamespace

    import httpx2

    from tests.fake_model import FakeModel
    from twiggy.agent import llm, mcp_tools

    primary, fallback = FakeModel(), FakeModel()
    options = [llm.Provider("primary", "fake-primary", primary, 150_000, 600_000, 30_000)]
    monkeypatch.setattr(config, "GENIE_API_KEY", "test-key")
    monkeypatch.setattr(config, "GENIE_MCP_URL", "http://test/mcp")
    monkeypatch.setattr(
        mcp_tools,
        "http_client",
        lambda token: httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app),
            base_url="http://test",
            headers={"authorization": f"Bearer {token}"},
        ),
    )
    monkeypatch.setattr(llm, "providers", lambda: options)

    def use_fallback():
        options.append(
            llm.Provider("fallback", "fake-fallback", fallback, 300_000, 900_000, 300_000)
        )

    return SimpleNamespace(model=primary, fallback=fallback, use_fallback=use_fallback)
