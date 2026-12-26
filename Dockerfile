# Twiggy Genie API. Render builds this file; locally: docker build -t twiggy .

# The web page (web/): built here, so web/dist never needs to be in git (research.md R13)
FROM node:24-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/index.html web/vite.config.js ./
COPY web/src ./src
RUN npm run build

FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH" \
    DATA_DIR=/app/data \
    TRUST_FORWARDED_FOR=1
# TRUST_FORWARDED_FOR=1: behind Render, the limits may read a proxy header for the caller's
# address. With TRUST_CF_CONNECTING_IP=1 (set in Render) they read CF-Connecting-IP, which
# Cloudflare sets and a caller cannot forge (research.md R11, T028); Render's X-Forwarded-For
# ends in a proxy address that changes per request. Without it every caller shares one bucket.

# Dependencies first, so code changes do not reinstall them
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY alembic.ini ./
COPY alembic ./alembic
COPY data ./data
COPY src ./src
RUN uv sync --frozen --no-dev
# main.py serves it at / when this folder exists (the app starts in /app)
COPY --from=web /web/dist ./web/dist

RUN useradd --create-home app && chown -R app /app
USER app

# Render sets PORT. Migrations run first, so a fresh database gets its tables before the app
# seeds the dataset at start-up.
# --no-access-log: uvicorn's access log prints the query string, and /mcp?token= carries a
# token; main.py logs the path only.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn twiggy.main:app --host 0.0.0.0 --port ${PORT:-8000} --no-access-log"]
