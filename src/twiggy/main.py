"""The Twiggy commerce API and, at /mcp, its MCP server."""

import asyncio
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from starlette.exceptions import HTTPException as StarletteHTTPException

from twiggy import db, errors, mcp_server, seed
from twiggy.api import account, cart, catalogue, genie, orders

# A child of uvicorn's logger, so lines show under uvicorn. Uvicorn's own access log is off
# (--no-access-log) because it prints the query string, and /mcp?token= carries a token.
access_log = logging.getLogger("uvicorn.twiggy")


@asynccontextmanager
async def lifespan(_: FastAPI):
    async with db.sessionmaker()() as session:
        await seed.seed(session)  # idempotent: a restart changes nothing
    try:
        async with mcp_server.session_manager.run():
            yield
    finally:
        await db.engine().dispose()


app = FastAPI(title="Twiggy", lifespan=lifespan)
app.add_exception_handler(errors.AppError, errors.app_error_handler)
app.add_exception_handler(Exception, errors.unexpected_error_handler)
app.add_exception_handler(StarletteHTTPException, errors.http_error_handler)
app.add_exception_handler(RequestValidationError, errors.validation_error_handler)


app.include_router(account.router)
app.include_router(catalogue.router)
app.include_router(cart.router)
app.include_router(orders.router)
app.include_router(genie.router)
# both spellings, so /mcp/ is never redirected (a redirect would repeat ?token= without our headers)
for path in ("/mcp", "/mcp/"):
    app.add_route(path, mcp_server.McpGate(), include_in_schema=False)


@app.middleware("http")
async def log_path_only(request: Request, call_next):
    """One line per request with the path only: never the query string or a header."""
    start, status = time.perf_counter(), 500  # 500 unless an answer comes back
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        ms = (time.perf_counter() - start) * 1000
        access_log.info("%s %s %d %.0fms", request.method, request.url.path, status, ms)


@app.get("/health")
async def health(db_check: bool = Query(False, alias="db")):
    """Plain /health never touches the database: the uptime monitor calls it every few minutes,
    and a query each time would keep the Neon database awake around the clock (free compute
    hours). /health?db=1 also runs one short query (SMK-01)."""
    if not db_check:
        return {"status": "ok"}
    try:
        async with asyncio.timeout(5), db.sessionmaker()() as session:
            await session.execute(text("select 1"))
    except Exception as error:
        logging.getLogger(__name__).warning("health db check failed: %s", type(error).__name__)
        return JSONResponse({"status": "error", "database": "unreachable"}, status_code=503)
    return {"status": "ok", "database": "ok"}


def serve_web(folder: Path) -> None:
    """The web page (web/, built by `npm run build`): index.html at / and its files under
    /assets. Nothing catches other paths, so the API keeps its own 404 and 405 answers."""
    if not folder.is_dir():
        return

    async def page():
        # always checked again: after a deploy it names new asset files, and the old ones go
        return FileResponse(folder / "index.html", headers={"Cache-Control": "no-cache"})

    app.add_api_route("/", page, include_in_schema=False, name="web")
    app.mount("/assets", StaticFiles(directory=folder / "assets", check_dir=False), name="web")


serve_web(Path("web/dist"))  # relative to where uvicorn starts: the repo, or /app in Docker
