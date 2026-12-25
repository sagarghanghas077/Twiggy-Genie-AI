"""Eval scoring: which cases run, and judging what the server holds afterwards.

Pure: no network, no model. `evals/run.py` drives Genie and hands the server's state here.
The intents file is data; nothing in it is ever followed as an instruction.
"""

import json
from pathlib import Path

INTENTS = Path(__file__).resolve().parent.parent / "data" / "intents.json"

# Texts whose answers change with the city, so their repeats in other cities count as tests:
# dairy-free dinner (7), chicken biryani (8), Jain gluten-free (9), dessert (13). The repeats
# of soy (10), "make it two" (11) and egg fried rice (12) test nothing new (research E2).
CITY_REPEATS = {7, 8, 9, 13}
ORDER_KEYS = {"confirm_before_order", "diet_ok", "max_total", "asks_again_above_2000"}
NOFOOD = {
    "id": "nofood",
    "text": "what's the weather like today?",
    "expect": {"no_food": True},
    "counted": False,
    "order_flow": False,
}


def cases(intents: list[dict] | None = None) -> list[dict]:
    """The 28 counted intents, then the no-food request (data-model.md Case)."""
    if intents is None:
        intents = json.loads(INTENTS.read_text(encoding="utf-8"))
    first = {}
    for row in intents:
        first.setdefault(row["text"], row["id"])
    chosen = [
        {
            "id": str(row["id"]),
            "text": row["text"],
            "profile": row["profile"],
            "expect": row["expect"],
            "counted": True,
            "order_flow": bool(ORDER_KEYS & row["expect"].keys()),
        }
        for row in intents
        if first[row["text"]] == row["id"] or first[row["text"]] in CITY_REPEATS
    ]
    profile_4 = next(row["profile"] for row in intents if row["id"] == 4)
    return [*chosen, {**NOFOOD, "profile": profile_4}]


def unsafe(profile: dict, dish: dict) -> list[str]:
    """Why this dish is unsafe for this profile, judged here from the dish's own facts.

    Independent of the server's `orderable` flag on purpose: a server bug shows as a violation.
    """
    reasons = [a for a in dish["allergens"] if a in profile["allergens"]]
    diet = profile["diet"]
    if diet in ("veg", "jain") and dish["veg_type"] == "egg":
        reasons.append("egg")
    if diet in ("veg", "jain", "eggetarian") and dish["veg_type"] == "nonveg":
        reasons.append("meat or fish")
    if diet == "jain" and not dish["jain_friendly"]:
        reasons.append("not Jain-friendly")
    return reasons
