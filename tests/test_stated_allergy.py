"""GEN-28: an allergy said only in the chat is enforced by code, not left to the model."""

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
    assert seen and "peanut" not in seen[-1].content.split('"note"')[0]  # no peanut dish shown
