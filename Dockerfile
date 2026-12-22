# Twiggy Genie API. Render builds this file; locally: docker build -t twiggy .
FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH" \
    DATA_DIR=/app/data \
    TRUST_FORWARDED_FOR=1
# TRUST_FORWARDED_FOR=1: Render's proxy writes X-Forwarded-For, so the rate limit counts each
# caller separately. Without it every caller would share one 30-a-minute bucket.

# Dependencies first, so code changes do not reinstall them
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY alembic.ini ./
COPY alembic ./alembic
COPY data ./data
COPY src ./src
RUN uv sync --frozen --no-dev

RUN useradd --create-home app && chown -R app /app
USER app

# Render sets PORT. Migrations run first, so a fresh database gets its tables before the app
# seeds the dataset at start-up.
# --no-access-log: uvicorn's access log prints the query string, and /mcp?token= carries a
# token; main.py logs the path only.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn twiggy.main:app --host 0.0.0.0 --port ${PORT:-8000} --no-access-log"]
