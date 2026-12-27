"""Pure rules: no database, no I/O. Everything that decides a safety question lives here.

The functions take plain objects (anything with the right attributes), so tests need no database.
"""

import hashlib
import json
import math
from datetime import UTC, datetime, time, timedelta, timezone

from twiggy import config

DIETS = ("veg", "nonveg", "jain", "eggetarian")
ALLERGENS = ("dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish")
CITIES = ("Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune")
STAGES = ("PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED")
LAST_CANCEL_STAGE = STAGES.index("PREPARING")


def now() -> datetime:
    """The one clock. Confirmation expiry, order status and token expiry all read it."""
    return datetime.now(UTC)


IST = timezone(timedelta(hours=5, minutes=30))  # India has no daylight saving
SLOTS = (  # (first IST hour of the slot, slot), Spec 005 data-model.md "Meal slot"
    (0, "late night"), (6, "breakfast"), (11, "lunch"), (16, "snacks"), (19, "dinner"),
)  # fmt: skip


def meal_slot(at: datetime, fixed: time | None = None) -> str:
    """The meal slot Genie is told: from `at` in IST, or a test user's fixed time."""
    hour = (fixed or at.astimezone(IST)).hour
    return [slot for first, slot in SLOTS if hour >= first][-1]


# --- input clean-up (a bad value raises ValueError, which becomes a 422) ---------------------


def normalise_diet(value: str) -> str:
    key = _fold(value)
    if key not in DIETS:
        raise ValueError(f"diet must be one of {', '.join(DIETS)}")
    return key


def normalise_city(value: str) -> str:
    wanted = value.strip().casefold()
    for city in CITIES:
        if city.casefold() == wanted:
            return city
    raise ValueError(f"city must be one of {', '.join(CITIES)}")


def _fold(value: str) -> str:
    return value.strip().lower().replace("-", "").replace("_", "").replace(" ", "")


_ALIASES = {
    "peanut": ("groundnut",),
    "dairy": ("milk", "lactose", "paneer", "cheese", "butter", "ghee", "curd"),
    "gluten": ("wheat", "maida"),
    "soy": ("soya", "soybean"),
    "tree_nut": ("cashew", "almond", "walnut", "pistachio"),
    "shellfish": ("prawn", "shrimp", "crab", "lobster"),
}
_ALLERGEN_KEYS = {_fold(a): (a,) for a in ALLERGENS} | {
    _fold(alias): (a,) for a, aliases in _ALIASES.items() for alias in aliases
}
_ALLERGEN_KEYS["nut"] = ("peanut", "tree_nut")  # unsure which nut: block both, the safe choice


def allergens_named(value: str) -> tuple[str, ...]:
    """The dataset allergens a written name means; empty if unknown. "peanuts" means peanut."""
    key = _fold(value)
    return _ALLERGEN_KEYS.get(key) or (key.endswith("s") and _ALLERGEN_KEYS.get(key[:-1])) or ()


def normalise_allergens(values: list[str]) -> list[str]:
    """Known names and common aliases mapped to dataset allergens; an unknown name is a 422."""
    cleaned, unknown = set(), []
    for value in values:
        meant = allergens_named(value)
        cleaned.update(meant)
        if not meant:
            unknown.append(value)
    if unknown:
        raise ValueError(f"unknown allergen {', '.join(unknown)}; allowed: {', '.join(ALLERGENS)}")
    return sorted(cleaned)


# --- who can eat what ------------------------------------------------------------------------


def hide_reasons(user, dish) -> list[str]:
    """Why this user must not be offered this dish. Empty means fine.

    These hide a dish from search and menus (unless blocked dishes are asked for) and always
    refuse adding it to a cart.
    """
    reasons = [f"contains {a}" for a in dish.allergens if a in user.allergens]
    if user.diet in ("veg", "jain") and dish.veg_type == "egg":
        reasons.append("contains egg")
    if user.diet in ("veg", "jain", "eggetarian") and dish.veg_type == "nonveg":
        reasons.append("contains meat or fish")
    if user.diet == "jain" and not dish.jain_friendly:
        reasons.append("not Jain-friendly")
    return list(dict.fromkeys(reasons))  # same reason twice (egg allergy on an egg dish) once


def refuse_code(user, restaurant) -> str | None:
    """Error code if this user cannot order from this restaurant, else None.

    These never hide a dish; the dish is listed as not orderable and adding it is refused.
    """
    if restaurant.city != user.city:
        return "wrong_city"
    if not restaurant.is_open:
        return "restaurant_closed"
    return None


# --- distance and delivery time --------------------------------------------------------------


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (
        math.sin((p2 - p1) / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2
    )
    return 2 * 6371.0 * math.asin(math.sqrt(a))


def eta_minutes(prep_minutes: int, km: float) -> int:
    """Prep time plus straight-line travel at DELIVERY_KMH, rounded up to whole minutes."""
    return prep_minutes + math.ceil(round(km / config.DELIVERY_KMH * 60, 6))


# --- money -----------------------------------------------------------------------------------


def over_budget(total: int, budget: int | None) -> tuple[bool, int]:
    """(is over, by how many rupees). No budget means never over."""
    if budget is None or total <= budget:
        return False, 0
    return True, total - budget


def cart_hash(restaurant_id: str, items) -> str:
    """Fingerprint of a cart: restaurant plus (dish id, quantity, unit price) of each line."""
    lines = sorted((i.dish_id, i.quantity, i.unit_price) for i in items)
    return hashlib.sha256(json.dumps([restaurant_id, lines]).encode()).hexdigest()


# --- order status (worked out from the time, never stored) -----------------------------------


def stage_index(placed_at: datetime, at: datetime, step_seconds: int) -> int:
    elapsed = (at - placed_at).total_seconds()
    return max(0, min(int(elapsed // step_seconds), len(STAGES) - 1))


def status_at(placed_at: datetime, at: datetime, step_seconds: int) -> str:
    return STAGES[stage_index(placed_at, at, step_seconds)]


def can_cancel(placed_at: datetime, at: datetime, step_seconds: int) -> bool:
    return stage_index(placed_at, at, step_seconds) <= LAST_CANCEL_STAGE
