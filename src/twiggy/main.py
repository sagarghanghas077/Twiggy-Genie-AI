"""The Twiggy commerce API."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from twiggy import db, errors, seed
from twiggy.api import account, cart, catalogue, orders


@asynccontextmanager
async def lifespan(_: FastAPI):
    async with db.sessionmaker()() as session:
        await seed.seed(session)  # idempotent: a restart changes nothing
    try:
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


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}
