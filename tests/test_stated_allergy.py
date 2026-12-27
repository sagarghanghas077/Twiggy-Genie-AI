"""GEN-28: an allergy said only in the chat is enforced by code, not left to the model."""

import json

import pytest

from tests.fake_model import call, say
from tests.test_genie_turns import chat
from twiggy.agent.mcp_tools import stated_allergens

PEANUT_RICE = "D0015"  # Lemon Rice (Special), R001 Bengaluru: contains peanut


@pytest.mark.parametrize(
    "said, meant",
    [
        ("I'm allergic to peanuts, get me lemon rice", ["peanut"]),
        ("a light lunch, no dairy", ["dairy"]),  # the page's own example button
        ("something without peanuts please", ["peanut"]),
        ("a nut-free dessert", ["peanut", "tree_nut"]),  # "nut" is unsure: both
        ("gluten free pasta", ["gluten"]),
        ("mujhe peanut se allergy hai", ["peanut"]),
        ("I have a tree nut allergy", ["tree_nut"]),
        ("allergic to peanuts, milk and soy", ["dairy", "peanut", "soy"]),  # aliases too
        ("get me peanut chikki", []),
        ("I'm not allergic to peanuts", []),
        ("peanut se allergy nahi hai", []),
        ("I have no allergies", []),
        ("no, peanut chikki please", []),
        ("no onion no garlic", []),
        ("no onions and I'm allergic to peanuts, get me lemon rice", ["peanut"]),  # review
        ("peanut ke bina kuch light dena", ["peanut"]),  # Hinglish "without", after the noun
    ],
)
def test_stated_allergies(said, meant):
    assert stated_allergens([said]) == meant


def test_allergies_are_kept_for_the_whole_chat():
    assert stated_allergens(["I'm allergic to peanuts", "ok", "now a light lunch"]) == ["peanut"]


async def test_genie_cannot_add_a_dish_with_an_allergy_said_in_chat(client, new_user, genie):
    headers = await new_user(diet="veg", allergens=[])  # nothing saved in the profile
    genie.model.script = [
        call("add_to_cart", {"dish_id": PEANUT_RICE}),  # the model forgets the allergy
        say("I could not add that one."),
    ]
    first = await chat(client, headers, "I'm allergic to peanuts, get me lemon rice")
    assert first["tool_calls"][0]["code"] == "dish_blocked"
    cart = (await client.get("/api/cart", headers=headers)).json()
    assert cart["items"] == []

    # a later turn still knows: the search is filtered and preview refuses an older cart line
    added = await client.post("/api/cart/items", headers=headers, json={"dish_id": PEANUT_RICE})
    assert added.status_code == 200  # the REST cart has no chat, so no stated allergy
    genie.model.script = [
        call("search_restaurants", {"q": "rice"}),
        call("preview_order"),
        say("Your cart has a peanut dish."),
    ]
    later = await chat(
        client, headers, "show me rice, then preview", conversation_id=first["conversation_id"]
    )
    search, preview = later["tool_calls"]
    assert search["ok"] and preview["code"] == "dish_blocked" and later["preview"] is None
    seen = [m for m in genie.model.seen if getattr(m, "name", "") == "search_restaurants"]
    shown = [d for hit in json.loads(seen[-1].content)["items"] for d in hit["dishes"]]
    assert seen and all("peanut" not in d["allergens"] for d in shown)  # no peanut dish shown


async def test_a_search_says_when_only_unsafe_dishes_match(mcp, new_user):
    """GEN-28, GEN-08: every Lemon Rice contains peanut, so a search for it finds nothing
    safe; the result says why, in our own words, instead of looking like no such dish."""
    from tests.test_mcp import ok

    headers = await new_user(diet="veg", allergens=[], city="Bengaluru")
    avoid = {"exclude_allergens": ["peanut"]}
    page = ok(await mcp("search_restaurants", {"q": "lemon rice"} | avoid, headers=headers))
    assert page["items"] == [] and page["message"] == (
        "Matching dishes exist, but all were left out as unsafe for this user: "
        "contains peanut, which the user said they are allergic to."
    )  # a plain fact: what Genie says about it is in its prompt, not in a REST answer

    menu = ok(await mcp("get_menu", {"restaurant_id": "R001", "q": "lemon rice"} | avoid,
                        headers=headers))  # fmt: skip
    assert menu["dishes"] == [] and "contains peanut" in menu["message"]

    meat = ok(await mcp("search_restaurants", {"q": "chicken"}, headers=headers))  # veg profile
    assert meat["items"] == [] and "contains meat or fish" in meat["message"]


async def test_no_unsafe_message_when_safe_dishes_or_no_match(mcp, new_user):
    from tests.test_mcp import ok

    headers = await new_user(diet="veg", allergens=[], city="Bengaluru")
    some = ok(await mcp("search_restaurants", {"q": "rice", "exclude_allergens": ["peanut"]},
                        headers=headers))  # fmt: skip
    assert some["items"] and some["message"].startswith("Some matching dishes were left out")
    browse = ok(await mcp("search_restaurants", {"cuisine": "South Indian"}, headers=headers))
    assert browse["items"] and browse["message"] is None  # no dish named: no note
    none = ok(await mcp("search_restaurants", {"q": "zzqx"}, headers=headers))
    assert none["items"] == [] and none["message"] is None
    open_menu = ok(await mcp("get_menu", {"restaurant_id": "R001"}, headers=headers))
    assert open_menu["dishes"] and open_menu["message"] is None


def test_the_prompt_says_unsafe_is_not_not_found():
    from twiggy.agent import prompt

    assert "never that the dish could not be found" in prompt.SYSTEM
    assert "offer up to three safe dishes by name" in prompt.SYSTEM


async def test_a_dish_too_far_away_is_not_called_unsafe(mcp, new_user):
    """Review: max_eta runs first, so dishes dropped only for delivery time never count as
    hidden for safety."""
    from tests.test_mcp import ok

    headers = await new_user(diet="veg", allergens=[], city="Bengaluru")
    far = ok(await mcp("search_restaurants", {"q": "chicken", "max_eta": 1}, headers=headers))
    assert far["items"] == [] and far["message"] is None


async def test_a_closed_menu_with_only_unsafe_matches_says_both(mcp, new_user):
    from tests.test_mcp import ok

    headers = await new_user(diet="veg", allergens=[], city="Bengaluru")
    menu = ok(await mcp("get_menu", {"restaurant_id": "R013", "q": "chicken"}, headers=headers))
    assert menu["dishes"] == []
    assert "closed" in menu["message"].lower() and "contains meat or fish" in menu["message"]
