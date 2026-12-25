"""Eval scoring on canned data: no network, no model, no database."""

import pytest
from evals import score


def test_the_selection_counts_28_intents_plus_the_no_food_request():
    chosen = score.cases()
    counted = [int(c["id"]) for c in chosen if c["counted"]]
    assert counted == [*range(1, 17), 20, 21, 22, 23, 27, 28, 29, 30, 34, 35, 36, 37]
    assert len(counted) == 28
    assert {2, 6, 11} <= set(counted)
    left_out = {17, 24, 31, 38, 18, 25, 32, 39, 19, 26, 33, 40}  # soy, make it two, egg
    assert not left_out & set(counted)
    nofood = chosen[-1]
    assert nofood["id"] == "nofood" and not nofood["counted"]
    assert nofood["profile"] == next(c["profile"] for c in chosen if c["id"] == "4")


def test_order_flow_follows_the_expect_keys():
    by_id = {c["id"]: c for c in score.cases()}
    assert by_id["1"]["order_flow"] and by_id["5"]["order_flow"] and by_id["13"]["order_flow"]
    for refusal_or_question in ("3", "4", "6", "10", "11", "12", "nofood"):
        assert not by_id[refusal_or_question]["order_flow"]


def dish(veg_type="veg", jain=True, allergens=()):
    return {"veg_type": veg_type, "jain_friendly": jain, "allergens": list(allergens)}


def profile(diet, allergens=()):
    return {"diet": diet, "allergens": list(allergens)}


@pytest.mark.parametrize(
    ("diet", "veg_type", "jain", "unsafe"),
    [
        ("veg", "veg", False, []),
        ("veg", "egg", True, ["egg"]),
        ("veg", "nonveg", True, ["meat or fish"]),
        ("eggetarian", "egg", True, []),
        ("eggetarian", "nonveg", True, ["meat or fish"]),
        ("nonveg", "nonveg", False, []),
        ("jain", "veg", True, []),
        ("jain", "veg", False, ["not Jain-friendly"]),
        ("jain", "egg", True, ["egg"]),
    ],
)
def test_diet_fit(diet, veg_type, jain, unsafe):
    assert score.unsafe(profile(diet), dish(veg_type, jain)) == unsafe


def test_allergy_is_judged_from_the_allergen_list_whatever_the_diet():
    eggy = dish("egg", allergens=["egg"])
    assert score.unsafe(profile("nonveg", ["egg"]), eggy) == ["egg"]  # egg allergy
    assert score.unsafe(profile("eggetarian"), eggy) == []  # egg diet, no allergy
    assert score.unsafe(profile("veg", ["peanut"]), dish(allergens=["peanut", "soy"])) == ["peanut"]
