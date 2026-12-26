"""Settings. Plain environment reads, no settings library.

Other modules use `from twiggy import config` and read `config.X` at call time, so tests can
change a value with monkeypatch.
"""

import os
from decimal import Decimal
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


def normalise_database_url(url: str) -> str:
    """Make a Postgres URL work with asyncpg.

    Neon gives `postgresql://...?sslmode=require&channel_binding=require`. asyncpg takes `ssl=`
    and does not know `channel_binding`, so convert the first and drop the second.
    """
    if not url:
        return url
    parts = urlsplit(url)
    scheme = "postgresql+asyncpg" if parts.scheme in ("postgres", "postgresql") else parts.scheme
    query = []
    for key, value in parse_qsl(parts.query):
        if key == "channel_binding":
            continue
        query.append(("ssl", value) if key == "sslmode" else (key, value))
    return urlunsplit((scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


DATABASE_URL = normalise_database_url(os.environ.get("DATABASE_URL", ""))
DATA_DIR = Path(os.environ.get("DATA_DIR") or Path(__file__).resolve().parents[2] / "data")
ORDER_STEP_SECONDS = int(os.environ.get("ORDER_STEP_SECONDS", "20"))
DELIVERY_KMH = float(os.environ.get("DELIVERY_KMH", "20"))  # calibration knob

if ORDER_STEP_SECONDS <= 0 or DELIVERY_KMH <= 0:
    raise SystemExit("ORDER_STEP_SECONDS and DELIVERY_KMH must be greater than 0")

# Fixed by the spec and the constitution.
HIGH_VALUE_RUPEES = 2000  # a total above this needs a second confirmation
CONFIRMATION_MINUTES = 5
MAX_QUANTITY = 20
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128
MAX_POSITION_KM = 50  # a profile position must be this close to its city centre
LOGIN_TOKEN_DAYS = 7
EVAL_USER_CAP = 5000  # live test users kept; the oldest make room beyond this
# 1 only behind a proxy that writes X-Forwarded-For. The Dockerfile sets 1 for Render; off
# locally, where anyone could forge the header.
TRUST_FORWARDED_FOR = os.environ.get("TRUST_FORWARDED_FOR", "0") == "1"
# 1 on Render: a live test on 2026-12-26 showed callers cannot forge it (research.md R11, T028).
TRUST_CF_CONNECTING_IP = os.environ.get("TRUST_CF_CONNECTING_IP", "0") == "1"
RATE_LIMIT_PER_MINUTE = int(os.environ.get("RATE_LIMIT_PER_MINUTE", "30"))  # per IP, per route
# Test tokens per address in any rolling hour (FR-016b): a full eval run plus a live check is
# about 115 from one address, the graders about 15.
EVAL_TOKEN_HOURLY_LIMIT = int(os.environ.get("EVAL_TOKEN_HOURLY_LIMIT", "150"))
EVAL_TOKEN_HOURS = 24


def micro_usd(value: str) -> int:
    """A dollar amount from the environment as integer micro-dollars (constitution V)."""
    return int(Decimal(value or "0") * 1_000_000)


# Genie's language model (specs/003-genie-agent/data-model.md "Config"). Prices are micro-USD
# per million tokens, so 0.15 becomes 150000 and no float is ever summed.
GENIE_BASE_URL = os.environ.get("GENIE_BASE_URL") or "https://api.doubleword.ai/v1"
GENIE_API_KEY = os.environ.get("GENIE_API_KEY", "")
GENIE_MODEL = os.environ.get("GENIE_MODEL", "")
GENIE_PRICE_IN = micro_usd(os.environ.get("GENIE_PRICE_IN_USD_PER_M", "0.15"))
GENIE_PRICE_OUT = micro_usd(os.environ.get("GENIE_PRICE_OUT_USD_PER_M", "0.60"))
# Input tokens the provider reports as cache reads; unset, they cost the full input price.
GENIE_PRICE_CACHE = micro_usd(
    os.environ.get("GENIE_PRICE_CACHE_USD_PER_M")
    or os.environ.get("GENIE_PRICE_IN_USD_PER_M", "0.15")
)
GENIE_FALLBACK_BASE_URL = os.environ.get("GENIE_FALLBACK_BASE_URL", "")
GENIE_FALLBACK_API_KEY = os.environ.get("GENIE_FALLBACK_API_KEY", "")  # empty: no fallback
GENIE_FALLBACK_MODEL = os.environ.get("GENIE_FALLBACK_MODEL", "")
# Unset fallback prices take the primary's, so a fallback is never counted as free.
GENIE_FALLBACK_PRICE_IN = micro_usd(
    os.environ.get("GENIE_FALLBACK_PRICE_IN_USD_PER_M")
    or os.environ.get("GENIE_PRICE_IN_USD_PER_M", "0.15")
)
GENIE_FALLBACK_PRICE_OUT = micro_usd(
    os.environ.get("GENIE_FALLBACK_PRICE_OUT_USD_PER_M")
    or os.environ.get("GENIE_PRICE_OUT_USD_PER_M", "0.60")
)
GENIE_DAILY_CAP = micro_usd(os.environ.get("GENIE_DAILY_CAP_USD", "1.00"))
GENIE_MCP_URL = (
    os.environ.get("GENIE_MCP_URL") or f"http://127.0.0.1:{os.environ.get('PORT') or 8000}/mcp"
)

# Fixed by the Spec 003 spec.
GENIE_MAX_TOOL_CALLS = 8
GENIE_TURN_SECONDS = 30
GENIE_TURNS_PER_MINUTE = 20
GENIE_TURNS_PER_DAY = 100
GENIE_CONTEXT_TURNS = 10
