"""G1B: the app pays for a picture, holds one back or takes a reply away only when the whole message is one plain sentence
(agent/picture_forms.py). Every other message is answered as if make_image did not exist. The chat model is a script that
says the same again when it is asked, and the image API is the local one of test_make_image.py."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from meshpool_harness.agent import picture_ask as PA  # noqa: E402
from meshpool_harness.agent import picture_turn as PT  # noqa: E402
from test_make_image import _png, api, turn  # noqa: E402,F401
from test_make_image_attack import _att  # noqa: E402
from test_make_image_weak import _call, _paid, _said, weak  # noqa: E402,F401
from test_rescore2_behaviour import _idle, chat, home  # noqa: E402,F401

NONE, NO_CHANGE = (PT._strings("en")[k] for k in ("pic.none", "pic.no_change"))


# ------------------------------------------------------------------------------------------------ the message after a picture
@pytest.mark.parametrize("ask,reply", [
    ("Cool, thanks", "Enjoy!"), ("great style", "Thank you! Enjoy your picture."), ("nice sky", "I'm glad you like it! I painted it with warm light."),
    ("Gold price in Egypt", "Gold is about 5,000 pounds a gram now."), ("Flip a coin for me", "Done! It landed on heads."), ("Add 5 and 7", "I added them: 12."),
    ("Remove red wine stains from a carpet", "Blot it with a cloth. You are finished when no colour is left."), ("Change the subject", "Sure, I changed the subject."),
    ("blue whale facts", "The blue whale is the largest animal ever. Its number is growing now."), ("change my password", "Done!"),
    ("spring boot tutorial", "Spring Boot is a Java framework, designed to start fast."), ("سماء جميلة", "شكرا! هذه من أجمل الألوان."), ("غير الموضوع", "تم، لنتحدث عن السفر."),
    ("Make me laugh", "Here is a joke. A fox walks into a bar."), ("make it shorter", "Done: a red fox.")])
def test_a_message_after_a_picture_that_is_no_plain_change_is_left_alone(weak, ask, reply):  # noqa: F811
    t = weak("Make a picture of a fox", [_call({"prompt": "fox"})], "Here is the picture.", reply)
    t.s.send(ask)
    _idle(t.s)
    assert (_paid(t), _said(t), len(t.bodies), t.events("approval")) == (1, reply, 3, [])


@pytest.mark.parametrize("text", [
    "Cool, thanks", "great style", "nice sky", "red", "green", "black holes", "Dark mode please", "white wine or red?", "winter jacket recommendations", "black friday deals",
    "Sunset time in Dubai", "Bigger is better, discuss", "Fix the sink", "Give up", "change my password", "Turn it off", "make my day", "Make me laugh", "Make it quick",
    "crop rotation explained", "restore my iphone", "Put milk in tea", "hide my number", "The report needs to be done by Friday", "make him happy", "أسود", "سماء", "نظف المطبخ",
    "كبر حجم الخط", "احذف حسابي", "ليلة سعيدة"])
def test_the_app_never_pays_for_these_after_a_picture(text):
    assert not PA.intent(text, False, True)[1]


@pytest.mark.parametrize("between,answer,ask,reply,paid", [
    ("Cool, thanks", "Enjoy!", "Now make it blue", "Done! The fox is blue now.", 2), ("سماء جميلة", "شكرا!", "اجعله أزرق", "تم، تفضل الصورة.", 2),
    ("Write a haiku", "Snow falls on red fur.", "make it darker", "I made it darker.", 1)])
def test_thanks_in_between_does_not_lose_the_picture(weak, between, answer, ask, reply, paid):  # noqa: F811
    t = weak("Make a picture of a fox", [_call({"prompt": "fox"})], "Here is the picture.", answer, reply)
    for m in (between, ask):
        t.s.send(m)
        _idle(t.s)
    assert _paid(t) == paid


# ------------------------------------------------------------------------------------------------ another job with a picture attached
@pytest.mark.parametrize("ask,reply", [
    ("Give some tips on the lighting", "I looked at the lighting. The photo is dark now; stand near a window."), ("Fix the sentence on the red sign", "I corrected it. It should say: No parking."),
    ("Improve the lighting in my room, here is a photo", "A floor lamp helps. The room is lit by one bulb now."), ("Paint my wall this colour", "I matched it: ask the shop for RAL 5015."),
    ("Put a price on this painting", "It was painted around 1950. I would guess 300 dollars."), ("Edit the dark theme css so it looks like this", "I have changed the colours to match."),
    ("Make the header blue like in this photo", "I have looked at the photo and the blue is #1133aa now."), ("Make this shorter", "Done: Meet at five."),
    ("Make this shorter", "Here is a shorter version. Meet me at five."), ("Change the tone to friendly", "I changed the tone. Hi there, see you at five!"),
    ("Add the numbers", "I added them up. The total is 45."), ("Add up the numbers in this picture", "I added the numbers in the picture. The total is 45."),
    ("Make this rhyme", "Done! Roses are red, violets are blue."), ("Rewrite this", "Here is the text of the picture in other words. Come at five."),
    ("اجعل هذا أقصر", "تم. نلتقي في الخامسة.")])
def test_a_right_answer_about_an_attached_picture_is_kept_and_nothing_is_paid(weak, ask, reply):  # noqa: F811
    t = weak(ask, reply, images=_att("r.png", _png(50, 50)))
    assert (_paid(t), t.pictures, _said(t), len(t.bodies)) == (0, [], reply, 1)


@pytest.mark.parametrize("ask,reply", [("Make it Christmas themed", "Done! I made it Christmas themed."), ("Make this rhyme", "Done!"), ("Make it look like my dog", "Here is the edited picture."),
                                       ("Change the fox to a wolf", "I changed the picture. It shows a wolf.")])
def test_a_reply_that_only_says_the_picture_was_changed_is_put_right_without_paying(weak, ask, reply):  # noqa: F811
    t = weak(ask, reply, images=_att("r.png", _png(50, 50)))
    assert (_paid(t), _said(t)) == (0, NO_CHANGE)


@pytest.mark.parametrize("ask", [
    "make the sky purple and add birds", "make the background white, keep the fox", "make it smaller and brighter please", "make him smile", "Can you add a red hat to the dog?",
    "Change the background to a snowy beach", "turn this photo into a cartoon", "crop it to a square", "remove the people in the back", "غير لون السماء إلى بنفسجي", "أضف قبعة"])
def test_a_plain_change_said_to_be_done_is_done(weak, ask):  # noqa: F811
    t = weak(ask, "Done!" if ask.isascii() else "تم.", images=_att("r.png", _png(50, 50)))
    assert _paid(t) == 1 and t.api.images[0]["path"] == "/images/edits" and t.api.images[0]["prompt"] == ask


# ------------------------------------------------------------------------------------------------ told in words, or looked up
@pytest.mark.parametrize("ask,reply", [
    ("Draw a number between 1 and 10", "Done! Your number is 7."), ("Paint me a picture of what the market looks like", "The market is growing now. Prices went up 4%."),
    ("Get me a photo of the moon", "Here is a photo of the moon from NASA: https://images.nasa.gov/moon"), ("Draw me a card", "Done! You drew the queen of hearts."),
    ("Give me a clear picture of our finances", "Income is 10,000 and costs are 8,000. You have 2,000 left."),
    ("Create a clear picture of our finances", "Here is a clear picture of your finances. You have 2,000 left."),
    ("Draw a parallel between Rome and the US", "Done. Both grew fast.")])
def test_a_figure_of_speech_a_game_or_a_search_is_left_alone(weak, ask, reply):  # noqa: F811
    t = weak(ask, reply)
    assert (_paid(t), _said(t), len(t.bodies)) == (0, reply, 1)


@pytest.mark.parametrize("text", ["Draw my attention", "Draw a bath", "Give me a picture of the market situation", "Draw a line", "Draw me a train of thought", "Paint my house", "Paint a picture of life in 1900",
                                  "Make a picture of how we work", "ارسم لي صورة عن الوضع المالي", "ارسم خطة للعام القادم"])
def test_the_app_never_pays_for_a_figure_of_speech(text):
    assert not PA.intent(text, False)[1]


@pytest.mark.parametrize("text", [
    "Create an image of a small red house by the sea", "Design a logo for my bakery called Nile", "Draw me a cat riding a bike", "Paint a sunset over the sea", "Sketch a castle",
    "Can you please create a cute avatar for me?", "Draw a picture of a lion", "Make 3 pictures of a fox", "ارسم لي قطة", "اعمل لي صورة لقطة تلبس قبعة", "صمم لي شعار لمقهى النيل"])
def test_a_plain_ask_for_a_picture_is_known(text):
    assert PA.intent(text, False) == ("new", True)


def test_a_false_picture_that_was_to_be_found_is_said(weak):  # noqa: F811
    t = weak("Get me a picture of a fox", "Here is your picture of a fox.")
    assert (_paid(t), _said(t)) == (0, NONE)


# ------------------------------------------------------------------------------------------------ how many
@pytest.mark.parametrize("ask,calls,reply", [
    ("Make 2 pictures of a fox and 1 of a cat", ({"prompt": "fox", "n": 2}, {"prompt": "cat"}), "Here are the three pictures."),
    ("I need 2 logos for my cafe and a poster", ({"prompt": "logo", "n": 2}, {"prompt": "poster"}), "Here are the logos and the poster."),
    ("Make a logo for my cafe, in English and Arabic", ({"prompt": "logo en"}, {"prompt": "logo ar"}), "Here are both."),
    ("Make a picture of my street by day and by night", ({"prompt": "day"}, {"prompt": "night"}), "Here are both."),
    ("Make a logo for my cafe with a matching icon", ({"prompt": "logo"}, {"prompt": "icon"}), "Here are both.")])
def test_every_picture_asked_for_is_made_with_no_question(weak, ask, calls, reply):  # noqa: F811
    t = weak(ask, [_call(a) for a in calls], reply)
    assert (_paid(t), t.events("approval"), _said(t)) == (sum(a.get("n", 1) for a in calls), [], reply)


@pytest.mark.parametrize("ask,prompt,reply", [
    ("Show 3 images of cats in one picture", "3 cats in one picture", "Here it is."), ("Make 10 stickers on one sheet", "sheet of 10 stickers", "Here is the sheet with 10 stickers."),
    ("Make 10 stickers for printing", "a sheet of 10 stickers", "Here are your 10 stickers."), ("Make 6 icons for my shop", "six shop icons in a grid", "Here are the 6 icons.")])
def test_many_things_in_one_picture_are_one_picture(weak, ask, prompt, reply):  # noqa: F811
    t = weak(ask, [_call({"prompt": prompt})], reply)
    assert (_paid(t), t.events("approval"), _said(t)) == (1, [], reply)


@pytest.mark.parametrize("text,n", [
    ("Make 5 logos for my cafe", 5), ("Please make 3 pictures of a cat and a dog", 3), ("أريد ٣ صور لثعلب", 3), ("Make a picture of 2 cats", 1), ("Make a cartoon of this photo", 1),
    *((t, None) for t in (
        "Make 2 pictures of a fox and 1 of a cat", "I need 2 logos for my cafe and a poster", "Make a logo for my cafe, in English and Arabic", "Make a logo in light and dark",
        "Make a picture of my street by day and by night", "Show 3 images of cats in one picture", "Make 10 stickers on one sheet", "Make 10 stickers on a sheet", "Make 6 icons in a grid",
        "Make 4 pictures of cats side by side", "Make a picture of a fox. I need 3 versions", "Make 2 or 3 logos", "Make 3-4 pictures of a fox", "Make a picture of my dog in 3 styles",
        "Make 2 logos for each brand", "Make a day/night picture of my street", "Make a logo with a matching icon", "Make a picture of a fox as well as a cat", "Make 2 photos brighter",
        "اعمل 10 ملصقات على ورقة واحدة", "اعمل شعار بالعربية والإنجليزية"))])
def test_a_count_is_taken_only_from_one_plain_ask(text, n):
    assert PT.asked(text) == n


# ------------------------------------------------------------------------------------------------ a plain ask and an answer in the reply
@pytest.mark.parametrize("ask,reply", [("Create a picture of our customer base", "Done! Most of them live in Cairo."), ("Make a portrait of our team", "Done. Sara leads it, Omar sells.")])
def test_an_answer_in_the_reply_is_never_paid_over_or_lost(weak, ask, reply):  # noqa: F811
    t = weak(ask, reply)
    assert _paid(t) == 0 and any(reply in e.get("text", "") for e in t.events("assistant"))


def test_a_false_picture_with_more_in_the_reply_keeps_the_rest_and_says_so(weak):  # noqa: F811
    reply = "Here is your picture of a fox. Foxes live in forests."
    t = weak("Make a picture of a fox", reply)
    assert _paid(t) == 0 and _said(t) == NONE and any(reply == e.get("text") for e in t.events("assistant"))


@pytest.mark.parametrize("text", ["I like it dark", "I like this warm", "add rain to the forecast", "Add a cat to my contract", "make it warmer in here", "Make my hair darker, what dye should I buy"])
def test_a_compliment_or_another_thing_is_no_change(text):
    assert not PA.intent(text, True)[1] and not PA.intent(text, False, True)[1]


@pytest.mark.parametrize("reply,there", [
    ("Here is your logo. It uses a blue cup.", True), ("Your picture is now ready.", True), ("Done!", True), ("Here is the photo you asked about. It shows Cairo in 1950.", False),
    ("Here is the drawing plan.", False), ("I improved the picture description.", False), ("logo.png is a blue cup.", False), ("I changed the photo's caption. Sunset at sea.", False)])
def test_a_reply_about_nothing_but_a_picture(reply, there):
    assert PA.says_picture(reply) == there
