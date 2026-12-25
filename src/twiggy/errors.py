"""One error shape for every refusal: {"error": {"code": ..., "message": ...}}."""

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

# code -> HTTP status; the list in specs/001-commerce-core/contracts/api.md
CODES = {
    "unauthorized": 401,
    "invalid_credentials": 401,
    "email_taken": 409,
    "validation_error": 422,
    "not_found": 404,
    "dish_blocked": 409,
    "restaurant_closed": 409,
    "wrong_city": 409,
    "other_restaurant_in_cart": 409,
    "quantity_limit": 409,
    "cart_empty": 409,
    "invalid_confirmation": 404,
    "confirmation_expired": 409,
    "cart_changed": 409,
    "order_not_cancellable": 409,
    "too_many_requests": 429,
    "genie_unavailable": 503,
    "turn_in_progress": 409,
}


class AppError(Exception):
    def __init__(self, code: str, message: str, headers: dict[str, str] | None = None):
        super().__init__(message)
        self.code = code
        self.status = CODES[code]
        self.message = message
        self.headers = headers  # such as Retry-After on a 429


def _body(code: str, message: str) -> dict:
    return {"error": {"code": code, "message": message}}


async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(_body(exc.code, exc.message), status_code=exc.status, headers=exc.headers)


async def validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    first = exc.errors()[0]
    where = ".".join(str(p) for p in first["loc"] if p != "body")
    msg = first["msg"].removeprefix("Value error, ")
    message = f"{where}: {msg}" if where else msg
    return JSONResponse(_body("validation_error", message), status_code=422)


async def http_error_handler(_: Request, exc: StarletteHTTPException) -> JSONResponse:
    """Unknown routes and wrong methods get the same shape as every other refusal."""
    known = {
        401: "unauthorized",
        404: "not_found",
        405: "method_not_allowed",
        422: "validation_error",
    }
    code = known.get(exc.status_code, "internal_error" if exc.status_code >= 500 else "bad_request")
    return JSONResponse(_body(code, str(exc.detail)), status_code=exc.status_code)


async def unexpected_error_handler(_: Request, __: Exception) -> JSONResponse:
    """Last resort: same shape, no details leaked."""
    return JSONResponse(_body("internal_error", "Something went wrong."), status_code=500)
