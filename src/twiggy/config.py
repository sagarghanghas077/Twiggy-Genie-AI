"""Settings. Plain environment reads, no settings library.

Other modules use `from twiggy import config` and read `config.X` at call time, so tests can
change a value with monkeypatch.
"""

import os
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
MAX_POSITION_KM = 50  # a profile position must be this close to its city centre
LOGIN_TOKEN_DAYS = 7
EVAL_USER_CAP = 5000  # live test users kept; the oldest make room beyond this
# 1 only behind a proxy that writes X-Forwarded-For. The Dockerfile sets 1 for Render; off
# locally, where anyone could forge the header.
TRUST_FORWARDED_FOR = os.environ.get("TRUST_FORWARDED_FOR", "0") == "1"
RATE_LIMIT_PER_MINUTE = int(os.environ.get("RATE_LIMIT_PER_MINUTE", "30"))  # per IP, per route
EVAL_TOKEN_HOURS = 24
