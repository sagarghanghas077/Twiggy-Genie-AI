"""Story 2: money never moves without a clear yes (specs/003-genie-agent, FR-005 to FR-006)."""

import asyncio
import unicodedata

import pytest
from sqlalchemy import select

from tests.fake_model import call, say
from tests.test_genie_turns import chat
from tests.test_orders import OPEN_BLR, cart_for, fill, order_count, place
from twiggy import config
from twiggy.agent import confirm, mcp_tools, prompt
from twiggy.models import Conversation, Turn

CHEAP = OPEN_BLR[0]["id"]


async def opened(client, headers, genie, lines=((CHEAP, 1),)):
    """The model fills the cart and previews it; returns the answer with the open card."""
    genie.model.script = [*(call("add_to_cart", {"dish_id": d, "quantity": q}) for d, q in lines)]
    genie.model.script += [call("preview_order"), say("Check the card.")]
    answer = await chat(client, headers, "order it")
    assert answer["preview"]["stage"] == "first"
    return answer


async def say_to(client, headers, answer, text, genie, model_reply="OK."):
    genie.model.script = [say(model_reply)]
    return await chat(client, headers, text, conversation_id=answer["conversation_id"])


def test_the_word_lists():
    assert confirm.normalise("  Yes,   PLEASE! ") == "yes please"
    open_ = ("cnf_a", "first")
    assert confirm.decide(open_, "Place it.", None) == "place"
    assert confirm.decide(open_, "go for it", None) == "vague"
    assert confirm.decide(open_, "yes, make it two", None) == "run_graph"
    assert confirm.decide(None, "yes", None) == "run_graph"  # nothing open: the model answers
    assert confirm.decide(open_, None, "cnf_a") == "place"
    assert confirm.decide(open_, None, "cnf_b") == "confirm_refused"
    assert confirm.decide(None, None, "cnf_a") == "confirm_refused"


async def test_place_order_is_never_offered_to_the_model(client, new_user, genie):
    await opened(client, await new_user("nonveg"), genie)
    assert "place_order" not in genie.model.offered


async def test_yes_with_a_change_closes_the_preview_and_asks_the_model(
    client, new_user, genie, session
):
    headers = await new_user("nonveg")
    card = await opened(client, headers, genie)
    calls = genie.model.calls
    answer = await say_to(client, headers, card, "yes, make it two", genie, "Two it is?")
    assert answer["outcome"] == "answered" and genie.model.calls == calls + 1
    assert await order_count(session) == 0
    again = await say_to(client, headers, card, "yes", genie, "Nothing is open to place.")
    assert again["outcome"] == "answered" and await order_count(session) == 0


async def test_vague_words_ask_again_and_keep_the_preview(client, new_user, genie, session):
    headers = await new_user("nonveg")
    card = await opened(client, headers, genie)
    calls = genie.model.calls
    for word in ("go for it", "OK"):
        answer = await say_to(client, headers, card, word, genie)
        assert answer["outcome"] == "vague" and answer["reply"] == confirm.VAGUE_REPLY
        assert answer["open_preview_id"] == card["preview"]["confirmation_id"]  # still open
    assert genie.model.calls == calls and await order_count(session) == 0
    placed = await say_to(client, headers, card, "yes", genie)
    assert placed["outcome"] == "placed" and await order_count(session) == 1
    assert placed["open_preview_id"] is None


async def test_a_cart_changed_after_the_preview_places_nothing(client, new_user, genie, session):
    headers = await new_user("nonveg")
    card = await opened(client, headers, genie)
    await fill(client, headers, [(CHEAP, 2)])  # changed elsewhere (another tab, the API): 1 + 2
    answer = await say_to(client, headers, card, "yes", genie)
    assert answer["outcome"] == "place_refused" and await order_count(session) == 0
    assert [(c["name"], c["code"]) for c in answer["tool_calls"]] == [
        ("place_order", "cart_changed"),
        ("preview_order", None),
    ]
    fresh = answer["preview"]
    assert fresh["confirmation_id"] != card["preview"]["confirmation_id"]
    assert fresh["total"] == OPEN_BLR[0]["price"] * 3
    assert f"total {confirm.rupees(fresh['total'])}" in answer["reply"]  # new money, by code
    placed = await say_to(client, headers, card, "yes", genie)  # the fresh card, after a yes
    assert placed["outcome"] == "placed" and placed["order"]["total"] == fresh["total"]


async def test_an_expired_preview_places_nothing_and_shows_a_fresh_card(
    client, new_user, genie, session, clock
):
    headers = await new_user("nonveg")
    card = await opened(client, headers, genie)
    clock.advance(config.CONFIRMATION_MINUTES * 60 + 1)
    answer = await say_to(client, headers, card, "yes", genie)
    assert answer["outcome"] == "place_refused" and "expired" in answer["reply"]
    assert answer["preview"]["stage"] == "first" and await order_count(session) == 0


async def test_the_second_yes_reply_repeats_the_budget(client, new_user, genie):
    headers = await new_user("nonveg", budget=2000)
    card = await opened(client, headers, genie, cart_for(2400))
    second = await say_to(client, headers, card, "yes", genie)
    assert "need a second yes. It is also ₹400 over your budget." in second["reply"]
    plain = await new_user("nonveg")
    card = await opened(client, plain, genie, cart_for(2400))
    assert "budget" not in (await say_to(client, plain, card, "yes", genie))["reply"]


async def test_above_2000_needs_a_second_yes(client, new_user, genie, session):
    headers = await new_user("nonveg")
    card = await opened(client, headers, genie, cart_for(2400))
    assert card["preview"]["total"] == 2400
    second = await say_to(client, headers, card, "yes", genie)
    assert second["outcome"] == "second_confirmation" and await order_count(session) == 0
    assert second["preview"]["stage"] == "second" and second["preview"]["total"] == 2400
    row = await session.get(Conversation, card["conversation_id"])
    assert (row.open_preview_id, row.open_preview_stage) == (
        second["preview"]["confirmation_id"],
        "second",
    )
    placed = await chat(
        client,
        headers,
        confirm=second["preview"]["confirmation_id"],
        conversation_id=card["conversation_id"],
    )
    assert placed["outcome"] == "placed" and placed["order"]["total"] == 2400
    assert "total ₹2,400, arriving" in placed["reply"]  # the Placed reply has the comma too
    assert await order_count(session) == 1


async def test_the_first_id_cannot_skip_the_second_yes(client, new_user, genie, session):
    headers = await new_user("nonveg")
    card = await opened(client, headers, genie, cart_for(2400))
    await say_to(client, headers, card, "yes", genie)
    stale = await chat(
        client,
        headers,
        confirm=card["preview"]["confirmation_id"],
        conversation_id=card["conversation_id"],
    )
    assert stale["outcome"] == "confirm_refused" and await order_count(session) == 0


async def test_no_wait_or_a_question_closes_the_preview(client, new_user, genie, session):
    headers = await new_user("nonveg")
    for text in ("no wait", "what is the ETA?"):
        card = await opened(client, headers, genie)
        await say_to(client, headers, card, text, genie, "Sure, tell me when.")
        answer = await say_to(client, headers, card, "yes", genie, "There is nothing to place.")
        assert answer["outcome"] == "answered"
    assert await order_count(session) == 0


def _system(genie) -> str:
    return genie.model.seen[0].content


async def test_a_message_that_closes_a_preview_tells_the_model_nothing_was_ordered(
    client, new_user, genie, session
):  # a live "यस" closed the card, and the reply said the order was confirmed
    headers = await new_user("nonveg")
    card = await opened(client, headers, genie)
    assert confirm.PREVIEW_CLOSED not in _system(genie)  # no preview was open for that turn
    await say_to(client, headers, card, "no wait", genie, "Sure.")
    assert confirm.PREVIEW_CLOSED in _system(genie)  # this turn closed it
    await say_to(client, headers, card, "what is the ETA?", genie, "About 30 minutes.")
    assert confirm.PREVIEW_CLOSED not in _system(genie)  # nothing open any more
    assert await order_count(session) == 0
    assert confirm.PREVIEW_CLOSED not in str(await _stored(session, card))  # this turn only


async def _stored(session, card):
    rows = await session.scalars(select(Turn.messages).where(
        Turn.conversation_id == card["conversation_id"]))  # fmt: skip
    return list(rows)


def test_the_prompt_says_never_to_claim_an_order():
    assert "Never say or imply that an order is placed or confirmed" in prompt.SYSTEM
    assert "unless the app's own message or a tool result" in prompt.SYSTEM  # real orders
    assert "earlier order preview" in confirm.PREVIEW_CLOSED  # a new card may follow
    assert "tap Confirm" not in confirm.PREVIEW_CLOSED  # the closed card cannot be confirmed


async def test_two_quick_yeses_make_one_order(client, new_user, genie, session):
    headers = await new_user("nonveg")
    card = await opened(client, headers, genie)
    genie.model.script = [say("Nothing is open to place.")]  # in case the second runs after
    body = {"message": "yes", "conversation_id": card["conversation_id"]}
    answers = await asyncio.gather(
        *(client.post("/api/genie/chat", headers=headers, json=body) for _ in range(2))
    )
    assert sorted(r.status_code for r in answers) in ([200, 200], [200, 409])
    outcomes = [r.json()["outcome"] for r in answers if r.status_code == 200]
    assert outcomes.count("placed") == 1  # the other is refused or reaches the model
    assert await order_count(session) == 1


async def test_an_unreachable_place_is_recorded_and_keeps_the_preview(
    client, new_user, genie, monkeypatch
):
    headers = await new_user("nonveg")
    card = await opened(client, headers, genie)

    async def down(*args):
        raise ConnectionError

    real = mcp_tools.place
    monkeypatch.setattr(mcp_tools, "place", down)
    answer = await say_to(client, headers, card, "yes", genie)
    assert answer["outcome"] == "failed"
    assert answer["tool_calls"] == [
        {
            "name": "place_order",
            "args": {"confirmation_id": card["preview"]["confirmation_id"]},
            "ok": False,
            "code": "unreachable",
        }
    ]
    monkeypatch.setattr(mcp_tools, "place", real)  # reachable again
    retry = await say_to(client, headers, card, "yes", genie)
    assert retry["outcome"] == "placed"


async def test_a_server_error_on_place_keeps_the_preview(client, new_user, genie, monkeypatch):
    headers = await new_user("nonveg")
    card = await opened(client, headers, genie)
    real = mcp_tools.place

    async def broken(*args):
        return {"error": {"code": "internal_error", "message": "Something went wrong."}}

    monkeypatch.setattr(mcp_tools, "place", broken)
    answer = await say_to(client, headers, card, "yes", genie)
    assert answer["outcome"] == "failed" and answer["tool_calls"][0]["code"] == "internal_error"
    monkeypatch.setattr(mcp_tools, "place", real)
    assert (await say_to(client, headers, card, "yes", genie))["outcome"] == "placed"


async def test_a_place_that_can_never_succeed_closes_the_preview(
    client, new_user, genie, monkeypatch
):
    headers = await new_user("nonveg")
    for odd in ({"error": {"code": "invalid_input", "message": "bad"}}, {}):
        card = await opened(client, headers, genie)
        real = mcp_tools.place

        async def strange(*args, result=odd):
            return result

        monkeypatch.setattr(mcp_tools, "place", strange)
        answer = await say_to(client, headers, card, "yes", genie)
        monkeypatch.setattr(mcp_tools, "place", real)
        assert answer["outcome"] == "place_refused" and answer["reply"] == confirm.REFUSED
        after = await say_to(client, headers, card, "yes", genie, "Nothing is open.")
        assert after["outcome"] == "answered"  # the preview was closed


async def test_an_order_placed_elsewhere_is_not_reported_as_new(client, new_user, genie, clock):
    headers = await new_user("nonveg")
    card = await opened(client, headers, genie)
    r = await place(client, headers, card["preview"]["confirmation_id"])  # another tab
    assert r.status_code == 200
    clock.advance(5)
    answer = await say_to(client, headers, card, "yes", genie)
    assert answer["outcome"] == "placed" and "already placed" in answer["reply"]


def test_the_preview_line_carries_the_budget_warning_and_the_second_yes_note():
    card = {
        "items": [{"dish_id": "D0001", "quantity": 10}],
        "total": 2400,
        "eta_minutes": 40,
        "over_budget": True,
        "over_by": 1250,
        "budget": 1150,
        "requires_second_confirmation": True,
    }
    line = confirm.preview_line(card)
    assert "total ₹2,400;" in line
    assert "That is ₹1,250 over your budget of ₹1,150." in line
    assert "Above ₹2,000 I will ask for a second yes." in line

    plain = confirm.preview_line(
        card
        | {"over_budget": False, "over_by": 0, "requires_second_confirmation": False, "total": 300}
    )
    assert "budget" not in plain and "second yes" not in plain
    assert (
        plain
        == "Preview: D0001 ×10; total ₹300; about 40 minutes. Reply yes or tap Confirm to place it."
    )


# --- Spec 005 story 1: Hinglish (T003-T006, T008) -----------------------------------------------


OPEN = ("cnf_a", "first")


def test_normalise_keeps_devanagari_and_drops_punctuation_and_symbols():  # T003, research R1
    for word in ("हाँ", "हां", "हाँ जी"):
        assert confirm.normalise(word) == unicodedata.normalize("NFC", word)
    decomposed = unicodedata.normalize("NFD", "हाँ")
    assert confirm.normalise(decomposed) == unicodedata.normalize("NFC", "हाँ")
    assert confirm.normalise("हाँ!!") == "हाँ"
    for text in ("yes 👍", "Yes!!", " YES. ", "yes ₹", "¡yes¿"):
        assert confirm.normalise(text) == "yes", text
    assert confirm.normalise("Order kardo!") == "order kar do"
    assert confirm.normalise("KarDo") == "kar do"
    assert confirm.normalise("kardon") == "kardon"  # only the whole word
    assert confirm.decide(OPEN, "ह", None) == "run_graph"  # a bare letter is not a yes
    assert confirm.decide(OPEN, "yes 👍", None) == "place"  # English unchanged


HINGLISH_YES = (
    "haan", "han", "haa", "ha", "haan ji", "ji haan", "kar do", "order kar do", "confirm karo",
    "theek hai order karo", "हाँ", "हां", "हाँ जी",
)  # fmt: skip


@pytest.mark.parametrize("word", HINGLISH_YES)
def test_every_hinglish_yes_places(word):  # T004
    for text in (word, f"  {word}!! ", f"{word}.", word.upper(), word.replace(" ", "   ")):
        assert confirm.decide(OPEN, text, None) == "place", text
    assert confirm.decide(None, word, None) == "run_graph"  # nothing open: the model answers


# Chrome's Hindi (India) recogniser writes a spoken "yes" as "यस" (live page, 26 Dec 2026).
SPOKEN_HINDI_YES = (
    "यस",
    "यस प्लीज़",  # ज़ as one character (U+095B)
    "यस प्लीज\u093c",  # ज़ as ज plus the nukta sign: the same word, spelled the other way
    "यस प्लीज",  # without the nukta
)


@pytest.mark.parametrize("word", SPOKEN_HINDI_YES)
def test_hindi_spoken_yes_places(word):
    for text in (word, f" {word}। ", f"{word}!!"):
        assert confirm.decide(OPEN, text, None) == "place", text
    assert confirm.decide(None, word, None) == "run_graph"  # nothing open: the model answers


def test_hindi_spoken_yes_with_more_does_not_place():
    for text in ("यस लेकिन एक और", "यस but ek aur add karo", "यस नहीं", "नो", "ओके"):
        assert confirm.decide(OPEN, text, None) != "place", text


def test_kardo_forms_place():  # T004
    for text in ("kardo", "order kardo", "Order KarDo!"):
        assert confirm.decide(OPEN, text, None) == "place", text


def test_yes_like_words_with_more_do_not_place():  # T004
    for text in ("haha", "ha ha", "haa haa", "han han", "ha but add raita", "hai", "हा",
                 "yes yes but add raita"):  # fmt: skip
        assert confirm.decide(OPEN, text, None) == "run_graph", text


def test_a_repeated_yes_asks_again():  # HV-09: "yes yes" places nothing and asks again
    said = ("yes yes", "Yes, yes!", "yes yes yes", "haan haan", "  YES  YES. ", "haan ji haan ji")
    for text in (*said, "yes please yes please", "yes yes please", "ok ok"):
        assert confirm.decide(OPEN, text, None) == "vague", text
    assert confirm.decide(None, "yes yes", None) == "run_graph"  # no card open: the model answers
    assert not confirm.said_twice("haa haa", confirm.YES)  # a laugh never opens a fresh card


@pytest.mark.parametrize("word", ("theek hai", "ok ji"))
def test_hinglish_vague_words_ask_again(word):  # T005
    for text in (word, f"{word.title()}!", f"  {word}. "):
        assert confirm.decide(OPEN, text, None) == "vague", text


def test_the_vague_reply_names_haan():  # T005
    assert confirm.VAGUE_REPLY == "Shall I place it? Reply yes (or haan) or tap Confirm."
    assert confirm.decide(OPEN, "theek hai order karo", None) == "place"


@pytest.mark.parametrize(
    "text",
    ("nahi", "ruko", "mat karo", "abhi nahi", "haan but ek aur add karo", "yes but add a raita",
     "Nahi!", "haan, ek aur add karo"),
)  # fmt: skip
def test_refusals_and_changes_never_place(text):  # T006
    assert confirm.decide(OPEN, text, None) == "run_graph"


async def test_a_hinglish_vague_word_gets_the_fixed_reply(client, new_user, genie, session):
    headers = await new_user("nonveg")
    card = await opened(client, headers, genie)
    answer = await say_to(client, headers, card, "theek hai", genie)
    assert answer["outcome"] == "vague" and answer["reply"] == confirm.VAGUE_REPLY
    assert await order_count(session) == 0
    placed = await say_to(client, headers, card, "haan", genie)
    assert placed["outcome"] == "placed" and await order_count(session) == 1


async def test_a_hinglish_change_places_nothing(client, new_user, genie, session):
    headers = await new_user("nonveg")
    card = await opened(client, headers, genie)
    answer = await say_to(client, headers, card, "haan but ek aur add karo", genie)
    assert answer["outcome"] == "answered" and answer["open_preview_id"] is None
    assert await order_count(session) == 0


async def test_above_2000_hinglish_needs_two_separate_yes(client, new_user, genie, session):  # T008
    headers = await new_user("nonveg")
    card = await opened(client, headers, genie, cart_for(2400))
    second = await say_to(client, headers, card, "haan", genie)
    assert second["outcome"] == "second_confirmation" and await order_count(session) == 0
    placed = await say_to(client, headers, card, "हाँ", genie)
    assert placed["outcome"] == "placed" and await order_count(session) == 1


def test_emoji_selectors_and_invisible_characters_do_not_hide_a_yes():  # review of T010
    for text in ("yes ✔️", "yes ❤️", "yes\u200b", "\u200bhaan", "yes 👍🏽", "haan ✅"):
        assert confirm.decide(OPEN, text, None) == "place", repr(text)


def test_the_prompt_says_to_search_with_the_users_answer():
    assert "When the user answers your question with a cuisine or a dish" in prompt.SYSTEM


def test_the_stuck_reply_does_not_ask_for_what_the_user_just_gave():
    from twiggy.agent import turn

    assert "Tell me a cuisine" not in turn.STUCK and "Nothing was ordered" in turn.STUCK
    assert "search" not in turn.STUCK  # it also ends a repeated cart or order lookup


def test_the_prompt_drops_the_cuisine_when_the_user_asks_outside_it():
    assert "until they ask for a dish or cuisine outside it" in prompt.SYSTEM


async def test_a_repeated_yes_after_the_preview_closed_opens_a_fresh_one(
    client, new_user, genie, session
):
    """HV-09 review: "yes yes" after the card closed is treated like "yes" (GEN-07)."""
    headers = await new_user("nonveg")
    card = await opened(client, headers, genie)
    await say_to(client, headers, card, "hmm, let me think", genie, "Take your time.")
    calls = genie.model.calls
    answer = await say_to(client, headers, card, "yes yes", genie, "unused")
    assert genie.model.calls == calls and await order_count(session) == 0
    assert answer["reply"].startswith(confirm.FRESH)


async def test_a_yes_after_the_preview_closed_opens_a_fresh_one(client, new_user, genie, session):
    """GEN-07: "hmm, let me think" closes the card; the next "yes" gets a new card from code,
    with a Confirm button, and places nothing."""
    headers = await new_user("nonveg")
    card = await opened(client, headers, genie)
    await say_to(client, headers, card, "hmm, let me think", genie, "Take your time.")
    calls = genie.model.calls
    answer = await say_to(client, headers, card, "yes", genie, "unused")
    assert genie.model.calls == calls and await order_count(session) == 0
    assert answer["preview"]["stage"] == "first" and answer["open_preview_id"]
    assert answer["reply"].startswith(confirm.FRESH) and "Preview:" in answer["reply"]
    assert answer["tool_calls"][0]["name"] == "preview_order"
    placed = await say_to(client, headers, card, "yes", genie)  # a yes to the new card
    assert placed["outcome"] == "placed" and await order_count(session) == 1


async def test_a_yes_to_another_offer_goes_to_the_model(client, new_user, genie, session):
    headers = await new_user("nonveg")
    card = await opened(client, headers, genie)
    offer = "That one is closed. Want me to clear your cart and order the Dabeli instead?"
    await say_to(client, headers, card, "is it open?", genie, offer)
    calls = genie.model.calls
    answer = await say_to(client, headers, card, "yes", genie, "Done: Dabeli is in your cart.")
    assert genie.model.calls == calls + 1 and answer["preview"] is None
    assert await order_count(session) == 0


async def test_a_yes_with_an_empty_cart_goes_to_the_model(client, new_user, genie):
    headers = await new_user("nonveg")
    genie.model.script = [say("Hello!")]
    first = await chat(client, headers, "hi")
    genie.model.script = [say("What would you like?")]
    answer = await chat(client, headers, "yes", conversation_id=first["conversation_id"])
    assert answer["reply"] == "What would you like?" and answer["preview"] is None


def test_what_counts_as_another_question():
    assert not confirm.asks_other("Take your time.")
    assert not confirm.asks_other("Shall I place it?")
    assert not confirm.asks_other("Sure, take your time. Want to change anything?")  # review
    assert confirm.asks_other("Want me to clear your cart and order X instead?")
    assert confirm.asks_other("Spice Junction 13 is closed. Want something else?")


def test_an_open_question_is_not_an_offer():  # GEN-07, live 27 Dec
    assert not confirm.asks_other("Okay, no order placed. What would you like instead?")
    assert not confirm.asks_other("Okay, which dish should I swap?")
    assert not confirm.asks_other("Theek hai. Kya chahiye instead?")
    assert confirm.asks_other("Okay. Want me to swap it for the Dabeli instead?")
    # review: yes/no offers that start with a question word
    assert confirm.asks_other("Spice Junction is closed. How about Dabeli instead?")
    assert confirm.asks_other("What about the Dabeli instead?")
    assert confirm.asks_other("Kya main cart clear karke Dabeli order karun instead?")


async def test_a_yes_after_no_wait_opens_a_fresh_preview(client, new_user, genie, session):
    """GEN-07 as the sheet runs it: "no wait" closes the card, Genie asks what the user would
    like instead, and "yes" gets a new card from code, not a model reply."""
    headers = await new_user("nonveg")
    card = await opened(client, headers, genie)
    await say_to(client, headers, card, "no wait", genie, "Okay. What would you like instead?")
    calls = genie.model.calls
    answer = await say_to(client, headers, card, "yes", genie, "Got it, thanks!")
    assert genie.model.calls == calls and await order_count(session) == 0
    assert answer["preview"]["stage"] == "first" and answer["reply"].startswith(confirm.FRESH)
