"""The pure rules. No database: these run in milliseconds and cover every safety decision."""

from datetime import UTC, datetime, time, timedelta
from types import SimpleNamespace as NS

import pytest

from twiggy import config, rules


def user(diet="nonveg", allergens=(), city="Bengaluru"):
    return NS(diet=diet, allergens=list(allergens), city=city)


def dish(veg_type="veg", jain=False, allergens=()):
    return NS(veg_type=veg_type, jain_friendly=jain, allergens=list(allergens))


# --- diet matrix -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("diet", "veg_type", "jain", "blocked"),
    [
        ("veg", "veg", False, False),
        ("veg", "egg", False, True),
        ("veg", "nonveg", False, True),
        ("eggetarian", "veg", False, False),
        ("eggetarian", "egg", False, False),
        ("eggetarian", "nonveg", False, True),
        ("nonveg", "veg", False, False),
        ("nonveg", "egg", False, False),
        ("nonveg", "nonveg", False, False),
        ("jain", "veg", True, False),
        ("jain", "veg", False, True),  # veg but not Jain-friendly
        ("jain", "egg", False, True),
        ("jain", "nonveg", False, True),
    ],
)
def test_diet_matrix(diet, veg_type, jain, blocked):
    reasons = rules.hide_reasons(user(diet=diet), dish(veg_type, jain))
    assert bool(reasons) is blocked


def test_diet_reason_texts():
    assert rules.hide_reasons(user("veg"), dish("nonveg")) == ["contains meat or fish"]
    assert rules.hide_reasons(user("veg"), dish("egg")) == ["contains egg"]
    assert rules.hide_reasons(user("jain"), dish("veg", jain=False)) == ["not Jain-friendly"]


# --- allergens ---------------------------------------------------------------------------------


def test_allergen_overlap_blocks_with_reason():
    reasons = rules.hide_reasons(
        user(allergens=["shellfish", "soy"]), dish(allergens=["shellfish"])
    )
    assert reasons == ["contains shellfish"]


def test_no_overlap_is_fine():
    assert rules.hide_reasons(user(allergens=["peanut"]), dish(allergens=["dairy"])) == []


def test_same_reason_is_not_repeated():
    # egg allergy and an egg dish for a veg user would say "contains egg" twice
    reasons = rules.hide_reasons(user("veg", ["egg"]), dish("egg", allergens=["egg"]))
    assert reasons == ["contains egg"]


# --- refuse-only reasons (these never hide a dish) ---------------------------------------------


def test_wrong_city_and_closed_are_refusals_not_hide_reasons():
    shop = NS(city="Mumbai", is_open=False)
    assert rules.refuse_code(user(city="Bengaluru"), shop) == "wrong_city"  # city checked first
    assert rules.refuse_code(user(city="Mumbai"), shop) == "restaurant_closed"
    assert rules.refuse_code(user(city="Mumbai"), NS(city="Mumbai", is_open=True)) is None
    assert rules.hide_reasons(user(), dish()) == []  # hide_reasons knows nothing about restaurants


# --- input clean-up ----------------------------------------------------------------------------


@pytest.mark.parametrize("raw", ["nonveg", "non-veg", "Non_Veg", " NONVEG "])
def test_diet_aliases(raw):
    assert rules.normalise_diet(raw) == "nonveg"


def test_bad_diet_rejected():
    with pytest.raises(ValueError, match="diet"):
        rules.normalise_diet("vegan")


def test_city_ignores_case_and_returns_dataset_spelling():
    assert rules.normalise_city("  bengaluru ") == "Bengaluru"
    assert rules.normalise_city("PUNE") == "Pune"
    with pytest.raises(ValueError, match="city"):
        rules.normalise_city("Atlantis")


def test_allergens_cleaned_and_unknown_rejected():
    assert rules.normalise_allergens(["Soy", "peanut", "soy"]) == ["peanut", "soy"]
    for spelling in ("tree nut", "Tree-Nut", "treenut", " tree_nut "):
        assert rules.normalise_allergens([spelling]) == ["tree_nut"]
    with pytest.raises(ValueError, match="unknown allergen"):
        rules.normalise_allergens(["gluten", "kryptonite"])


@pytest.mark.parametrize(
    ("written", "meant"),
    [
        ("Peanut", "peanut"), ("peanuts", "peanut"), ("Groundnut", "peanut"),
        ("groundnuts", "peanut"), ("Tree nuts", "tree_nut"), ("tree-nut", "tree_nut"),
        ("cashew", "tree_nut"), ("Almonds", "tree_nut"), ("walnut", "tree_nut"),
        ("pistachio", "tree_nut"), ("eggs", "egg"), ("milk", "dairy"), ("Lactose", "dairy"),
        ("paneer", "dairy"), ("cheese", "dairy"), ("butter", "dairy"), ("ghee", "dairy"),
        ("curd", "dairy"), ("wheat", "gluten"), ("MAIDA", "gluten"), ("soya", "soy"),
        ("soybean", "soy"), ("prawns", "shellfish"), ("shrimp", "shellfish"),
        ("crab", "shellfish"), ("lobster", "shellfish"),
    ],
)  # fmt: skip
def test_allergen_aliases_cases_and_plurals(written, meant):
    assert rules.normalise_allergens([written]) == [meant]


def test_nuts_means_both_nuts_and_duplicates_go():
    assert rules.normalise_allergens(["nuts"]) == ["peanut", "tree_nut"]
    assert rules.normalise_allergens(["Nut"]) == ["peanut", "tree_nut"]
    assert rules.normalise_allergens(["milk", "Paneer", "dairy", "groundnut"]) == [
        "dairy",
        "peanut",
    ]


def test_an_unknown_allergen_lists_the_accepted_names():
    with pytest.raises(ValueError, match="allowed: dairy, gluten, soy, peanut, tree_nut"):
        rules.normalise_allergens(["nutmeg"])


# --- distance and ETA --------------------------------------------------------------------------


def test_haversine_known_distance():
    # Bengaluru centre to Mumbai centre is roughly 845 km in a straight line
    assert 830 < rules.haversine_km(12.97, 77.59, 19.07, 72.88) < 860
    assert rules.haversine_km(12.97, 77.59, 12.97, 77.59) == 0


def test_eta_rounds_travel_up(monkeypatch):
    monkeypatch.setattr(config, "DELIVERY_KMH", 20)
    assert rules.eta_minutes(10, 0) == 10
    assert rules.eta_minutes(10, 5) == 25  # 5 km at 20 km/h = 15 minutes
    assert rules.eta_minutes(10, 5.01) == 26  # a bit over rounds up, never down
    monkeypatch.setattr(config, "DELIVERY_KMH", 30)
    assert rules.eta_minutes(10, 5) == 20


# --- money -------------------------------------------------------------------------------------


def test_over_budget():
    assert rules.over_budget(1200, 400) == (True, 800)
    assert rules.over_budget(400, 400) == (False, 0)
    assert rules.over_budget(1, 400) == (False, 0)
    assert rules.over_budget(99999, None) == (False, 0)


def test_cart_hash_changes_with_quantity_price_and_restaurant():
    def lines(*rows):
        return [NS(dish_id=d, quantity=q, unit_price=p) for d, q, p in rows]

    base = rules.cart_hash("R001", lines(("D0001", 2, 100), ("D0002", 1, 50)))
    assert base == rules.cart_hash("R001", lines(("D0002", 1, 50), ("D0001", 2, 100)))  # order-free
    assert base != rules.cart_hash("R001", lines(("D0001", 3, 100), ("D0002", 1, 50)))
    assert base != rules.cart_hash("R001", lines(("D0001", 2, 101), ("D0002", 1, 50)))
    assert base != rules.cart_hash("R002", lines(("D0001", 2, 100), ("D0002", 1, 50)))


# --- order status over time --------------------------------------------------------------------

T0 = datetime(2026, 12, 22, 10, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("seconds", "status"),
    [
        (-5, "PLACED"),
        (0, "PLACED"),
        (19, "PLACED"),
        (20, "ACCEPTED"),
        (39, "ACCEPTED"),
        (40, "PREPARING"),
        (60, "OUT_FOR_DELIVERY"),
        (79, "OUT_FOR_DELIVERY"),
        (80, "DELIVERED"),
        (500, "DELIVERED"),
    ],
)
def test_status_over_time(seconds, status):
    assert rules.status_at(T0, T0 + timedelta(seconds=seconds), 20) == status


def test_cancel_allowed_up_to_preparing():
    assert rules.can_cancel(T0, T0 + timedelta(seconds=0), 20)
    assert rules.can_cancel(T0, T0 + timedelta(seconds=59), 20)  # still PREPARING
    assert not rules.can_cancel(T0, T0 + timedelta(seconds=60), 20)  # OUT_FOR_DELIVERY
    assert not rules.can_cancel(T0, T0 + timedelta(seconds=500), 20)


def test_status_follows_the_step_length():
    assert rules.status_at(T0, T0 + timedelta(seconds=4), 2) == "PREPARING"
    assert rules.status_at(T0, T0 + timedelta(seconds=8), 2) == "DELIVERED"


# --- Spec 005 story 2: the meal slot (T020) -----------------------------------------------------


SLOT_AT = [  # IST time -> slot, at every boundary of data-model.md "Meal slot"
    ("05:59", "late night"), ("06:00", "breakfast"), ("10:59", "breakfast"), ("11:00", "lunch"),
    ("15:59", "lunch"), ("16:00", "snacks"), ("18:59", "snacks"), ("19:00", "dinner"),
    ("23:59", "dinner"), ("00:00", "late night"),
]  # fmt: skip


@pytest.mark.parametrize("ist, slot", SLOT_AT)
def test_meal_slot_at_every_boundary(ist, slot):
    hour, minute = map(int, ist.split(":"))
    # given in UTC, so the +05:30 offset is part of the test
    at = datetime(2026, 12, 26, hour, minute, tzinfo=rules.IST).astimezone(UTC)
    assert rules.meal_slot(at) == slot
    assert rules.meal_slot(rules.now(), time(hour, minute)) == slot  # a fixed time wins


def test_meal_slot_reads_ist_not_utc():
    assert rules.meal_slot(datetime(2026, 12, 26, 7, 0, tzinfo=UTC)) == "lunch"  # 12:30 IST
    assert rules.meal_slot(datetime(2026, 12, 26, 19, 0, tzinfo=UTC)) == "late night"  # 00:30
