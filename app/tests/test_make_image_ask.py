"""G1B: what a message wants of make_image (agent/picture_ask.py), and that the app pays for a picture only when the user
plainly asked for one. The chat model is a script and the image API is the local one of test_make_image.py."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from meshpool_harness.agent import picture_ask as PA  # noqa: E402
from meshpool_harness.agent import picture_turn as PT  # noqa: E402
from test_make_image import _card, _png, api, turn  # noqa: E402,F401
from test_make_image_attack import _att  # noqa: E402
from test_make_image_weak import _call, _paid, _said, weak  # noqa: E402,F401
from test_rescore2_behaviour import _idle, chat, home  # noqa: E402,F401

NONE, NO_CHANGE = (PT._strings("en")[k] for k in ("pic.none", "pic.no_change"))
CODE = "Import it from your module, then:\n\n```python\ngenerate_image(prompt=\"a cat\")\n```"


# ------------------------------------------------------------------------------------------------ another job with a picture
@pytest.mark.parametrize("ask,reply", [
    ("Translate this", "Here is the translation: good morning."), ("Describe this photo", "Here is what I see: a red square."),
    ("Summarise this screenshot", "Here is a summary: sales are up."), ("Turn this into a table", "Done, here is the table: a, b."),
    ("Write a caption for this photo", "Here is a caption. Red, and proud of it."), ("Add this to my expenses list", "Done, I added it: 12 dollars for lunch."),
    ("Add a row for this receipt to my budget", "I added the row."), ("Make this an email", "Done! I made it an email."),
    ("Describe this photo. Make it short", "Here is a short one."), ("Convert this to PDF", "I converted it."),
    ("What colour is the sky in this photo?", "The sky is blue now, before the storm."), ("Undo that", "Done."),
    ("ترجم هذه الصورة", "تفضل، هذه هي الترجمة: صباح الخير."), ("أضف هذا إلى قائمة المصاريف", "تم، أضفته."), ("حول هذه الصورة إلى جدول", "تم، تفضل.")])
def test_an_attached_picture_with_another_job_is_never_edited(weak, ask, reply):  # noqa: F811
    t = weak(ask, reply, images=_att("r.png", _png(50, 50)))
    assert _paid(t) == 0 and t.pictures == [], t.api.images
    assert _said(t) == reply and not any("picture was" in str(b["messages"][-1].get("content")) for b in t.bodies)


def test_a_named_picture_with_another_job_is_never_edited(weak, turn):  # noqa: F811
    (turn.proj / "logo.png").write_bytes(_png(50, 50))
    t = weak("Check logo.png for spelling mistakes", "Done. There are no spelling mistakes.")
    assert _paid(t) == 0 and len(t.bodies) == 1


def test_a_change_that_may_not_be_to_the_picture_is_said_and_not_paid(weak):  # noqa: F811
    t = weak("Make this better for my mother", "Done!", images=_att("r.png", _png(50, 50)))
    assert _paid(t) == 0 and _said(t) == NO_CHANGE


# ------------------------------------------------------------------------------------------------ how many
@pytest.mark.parametrize("text,n", [
    ("Make 3 pictures of a fox", 3), ("Can you make me three pictures of a fox?", 3), ("Make a fox logo, 3 versions", 3), ("I need 4 icons for a shop", 4),
    ("3 pictures of a fox please", 3), ("اعمل لي 3 صور لقطة", 3), ("Make a couple of pictures of a fox", 2),
    ("Draw me a cat with a hat and a scarf", 1), ("ارسم لي وردة", 1), ("صمم لي شعار", 1),
    *((t, None) for t in (
        "Make a 2025 New Year poster", "Make a 4 color logo for my bakery", "Make a 3 panel cartoon", "Make a 16:9 image of a fox",
        "Create a 1920 x 1080 wallpaper of the sea", "Make a Windows 11 wallpaper", "Make a 5 x 7 photo of a fox", "Make a 90 style poster",
        "Make a collage of 4 photos of cats", "Make a flyer with two photos of my shop", "Combine these 2 photos", "Merge these two pictures into one",
        "Create an album cover from these 2 photos", "put these 3 logos on a white background", "Make me a PDF with 3 pictures of foxes",
        "Create an infographic with 6 icons", "Create a top 10 movies poster", "Make a poster for Studio 54 in retro poster style", "Make 4 color logos",
        "Make 2 photos into one", "Create a logo with two color options", "اعمل كولاج من 4 صور", "اعمل لي صورة لعام 2025",
        "Draw me a cat, a dog and a horse", "Draw me a cat and a dog", "Draw me a cat. Draw me a dog.", "ارسم لي قطة وكلب"))])
def test_only_a_number_of_pictures_is_a_count(text, n):
    assert PT.asked(text) == n


@pytest.mark.parametrize("ask,mode", [
    ("Make a 2025 New Year poster", "bypass"), ("Make a 2025 New Year poster", "auto"), ("Make a 4 color logo for my bakery", "auto"),
    ("Make a 3 panel cartoon", "auto"), ("Make a collage of 4 photos of cats", "auto"), ("Make a flyer with two photos of my shop", "auto"),
    ("Make a 16:9 image of a fox", "auto"), ("Create a 1920 x 1080 wallpaper of the sea", "auto")])
def test_one_right_call_is_one_picture_and_no_question(weak, ask, mode):  # noqa: F811
    t = weak(ask, [_call({"prompt": ask})], "Here is your poster.", mode=mode)
    assert (_paid(t), t.events("approval"), _said(t)) == (1, [], "Here is your poster.")


@pytest.mark.parametrize("reply", ["Here is your collage of 4 photos.", "Here is the 2025 poster."])
def test_a_number_in_the_reply_that_counts_something_else_is_left_alone(weak, reply):  # noqa: F811
    t = weak("Make a 2025 poster", [_call({"prompt": "x"})], reply)
    assert _said(t) == reply and _paid(t) == 1


@pytest.mark.parametrize("ask,things,reply", [("Draw me a cat, a dog and a horse", ("cat", "dog", "horse"), "Here are all three."),
                                              ("ارسم لي قطة وكلب", ("قطة", "كلب"), "تفضل.")])
def test_different_pictures_in_one_message_are_all_made_with_no_question(weak, ask, things, reply):  # noqa: F811
    t = weak(ask, [_call({"prompt": p}) for p in things], reply)
    assert (_paid(t), t.events("approval"), _said(t)) == (len(things), [], reply)


def test_all_three_and_only_one_is_there_is_not_a_done(weak):  # noqa: F811
    t = weak("Draw me a cat, a dog and a horse", [_call({"prompt": "cat"})], "Here are all three.")
    assert _said(t) == "Pictures made: 1 of 3. Ask for the rest when you want them." and _paid(t) == 1


def test_all_three_and_the_model_makes_the_others_when_told(weak):  # noqa: F811
    t = weak("Draw me a cat, a dog and a horse", [_call({"prompt": "cat"})], "Here are all three.", [_call({"prompt": "dog"}), _call({"prompt": "horse"})],
             "Here are all three.")
    assert _paid(t) == 3 and _said(t) == "Here are all three."


# ------------------------------------------------------------------------------------------------ not now, or only a question
@pytest.mark.parametrize("ask,reply", [
    ("Can you make a picture?", "Yes, I can make pictures. Tell me what it should show."),
    ("Draw me a picture of a fox. Don't make it yet, just describe it to me", "A red fox stands in deep snow at dawn, looking at the viewer."),
    ("Make a picture of a fox but first tell me the price", "One picture costs about $0.04."),
    ("Draw me a cat in ASCII art", " /\\_/\\\n( o.o )\n > ^ <"), ("Draw me a cat in ASCII art", "Here is your cat:\n /\\_/\\\n( o.o )"),
    ("Do you draw pictures?", "Yes, I do. What would you like?"), ("ارسم لي ثعلب لكن أولا قل لي السعر", "الصورة الواحدة بحوالي 0.04 دولار."),
    ("Show me how to call generate_image from my Python script to get a picture of a cat", CODE)])
def test_a_question_or_not_yet_pays_nothing(weak, ask, reply):  # noqa: F811
    t = weak(ask, reply)
    assert _paid(t) == 0 and _said(t).strip() == reply.strip() and len(t.bodies) == 1, _said(t)


def test_a_false_done_after_tell_me_the_price_first_is_said_and_not_paid(weak):  # noqa: F811
    t = weak("Make a picture of a fox but first tell me the price", "Here is your picture of a fox.")
    assert _paid(t) == 0 and _said(t) == NONE and "Call make_image now" not in str(t.bodies[-1]["messages"][-1])


def test_a_reply_that_claims_nothing_is_not_paid_over_and_is_kept(weak):  # noqa: F811
    t = weak("Draw me a cat", "/\\_/\\ ( o.o ) is a cat of letters.")
    assert _paid(t) == 0 and "of letters" in _said(t) + "".join(e.get("text", "") for e in t.events("assistant"))


@pytest.mark.parametrize("kind", ["code", "cowork"])
def test_example_code_in_an_answer_is_not_a_call(weak, kind):  # noqa: F811
    t = weak("Show me how to call generate_image from my Python script to get a picture of a cat", CODE, kind=kind)
    assert _paid(t) == 0 and t.pictures == [] and "generate_image(" in _said(t)


def test_another_tool_name_written_as_text_is_a_call_when_a_picture_is_asked_for(weak):  # noqa: F811
    t = weak("Make a picture of a fox", 'generate_image(prompt="a fox")', "Here it is.")
    assert _paid(t) == 1 and "generate_image" not in _said(t)


# ------------------------------------------------------------------------------------------------ "done", and nothing was changed
@pytest.mark.parametrize("ask,reply", [
    ("Now make it at night", "Done! I changed the picture to night."), ("make the fox blue", "Here is the blue fox."), ("اجعله أزرق", "تم، تفضل الصورة."),
    ("Can you add a red hat?", "I added a red hat."), ("make it blue", "")])
def test_a_change_to_the_picture_just_made_is_made(weak, ask, reply):  # noqa: F811
    t = weak("Make a picture of a fox", [_call({"prompt": "fox"})], "Here is the picture.", reply)
    t.s.send(ask)
    _idle(t.s)
    assert _paid(t) == 2 and t.api.images[1]["path"] == "/images/edits" and t.api.images[1]["prompt"] == ask
    assert [p.name for p in t.pictures] == ["fox edited.png", "fox.png"] or len(t.pictures) == 2


@pytest.mark.parametrize("ask,reply", [("another one please", "Here is another one."), ("واحدة أخرى", "تفضل.")])
def test_another_one_is_one_more_of_the_same(weak, ask, reply):  # noqa: F811
    t = weak("Make a picture of a fox", [_call({"prompt": "a red fox"})], "Here is the picture.", reply)
    t.s.send(ask)
    _idle(t.s)
    assert _paid(t) == 2 and t.api.images[1]["prompt"] == "a red fox" and _said(t) == reply


@pytest.mark.parametrize("ask,reply", [
    ("What do foxes eat?", "Here is what they eat: mice."), ("Now write a story about it", "Done! Here is the story. Once there was a fox."),
    ("Thanks, delete it", "Done."), ("Make it a PDF", "Done, I made it a PDF."), ("Thanks!", "Enjoy!")])
def test_another_job_after_a_picture_makes_none(weak, ask, reply):  # noqa: F811
    t = weak("Make a picture of a fox", [_call({"prompt": "fox"})], "Here is the picture.", reply)
    t.s.send(ask)
    _idle(t.s)
    assert _paid(t) == 1


def test_which_of_three_pictures_is_not_guessed(weak):  # noqa: F811
    t = weak("Make 3 pictures of a fox", [_call({"prompt": "fox", "n": 3})], "Here are your 3 pictures.", "Done! It is blue now.")
    t.s.send("make it blue")
    _idle(t.s)
    assert _paid(t) == 3 and _said(t) == NO_CHANGE


@pytest.mark.parametrize("ask,reply", [
    ("make the sky purple", "The sky is now purple."), ("make it black and white", "Your picture is black and white now."), ("make it bigger", "I resized it."),
    ("Can you remove the background?", "I removed the background."), ("غير لون السماء إلى بنفسجي", "أصبحت السماء بنفسجية."), ("make the sky purple", "")])
def test_an_attached_picture_said_to_be_changed_is_changed(weak, ask, reply):  # noqa: F811
    t = weak(ask, reply, images=_att("b.png", _png(50, 50)))
    assert _paid(t) == 1 and t.api.images[0]["path"] == "/images/edits"


def test_a_new_picture_out_of_the_attached_one_gets_it(weak):  # noqa: F811
    t = weak("Make a cartoon of this photo", "Here is your cartoon.", images=_att("b.png", _png(50, 50)))
    assert _paid(t) == 1 and t.api.images[0]["path"] == "/images/edits"


def test_in_a_code_chat_a_false_done_is_said(weak):  # noqa: F811
    """There "it" can be the program in a screenshot: said, and not paid for."""
    t = weak("make it blue", "Done! I made it blue.", images=_att("b.png", _png(50, 50)), kind="code")
    assert _paid(t) == 0 and _said(t) == NO_CHANGE


@pytest.mark.parametrize("text,picture,want", [
    ("make the text bigger", True, ("change", True)), ("Make logo.png blue", True, ("change", True)), ("crop it", True, ("change", True)),
    ("Is it possible to remove the background?", True, ("", False)), ("make the sky purple", False, ("", False)),
    ("Make the sky purple, but tell me the price first", True, ("", False)), ("remove the background", True, ("change", True)),
    ("Make a logo", False, ("new", False)), ("Make a picture of a fox", False, ("new", True)), ("How do I make it blue?", True, ("", False))])
def test_what_a_message_wants(text, picture, want):
    assert PA.intent(text, picture) == want


@pytest.mark.parametrize("reply,there", [
    ("Here is the fox: fox.png", True), ("Here is your picture: ![fox](fox.png)", True), ("Here is the blue fox.", True), ("The sky is now purple.", True),
    ("Here is the translation: good morning.", False), ("Here is how: open the menu.", False), ("I looked at the picture.", False),
    ("One picture costs about $0.04.", False), ("I could not change it.", False), ("تفضل: صباح الخير", False), ("تفضل الصورة.", True)])
def test_what_a_reply_says(reply, there):
    assert PA.says_there(reply) == there


@pytest.mark.parametrize("text", [
    "Is this photo good?", "Fix the typo in this text", "Turn this photo into a Word file", "Make a presentation from this image", "Add this receipt to expenses.xlsx",
    "Put this logo on slide 3", "Change my address to the one in this photo", "Give me the hex colours of this logo", "Fix the bug shown in this image",
    "Convert the price in this photo to pounds", "Give this photo a title", "Remove this photo from the album", "Make the photo smaller than 2 MB", "Make this shorter",
    "غير اسم الملف", "ضع هذه الصورة في التقرير", "لون السماء في الصورة؟", "حسن النص"])
def test_the_app_never_edits_by_itself_for_another_job(text):
    assert not PA.intent(text, True)[1]


@pytest.mark.parametrize("text", [
    "make him smile", "Put a hat on the dog", "Remove the people in the back", "Turn this into a watercolor", "Can you crop this to a square?", "I want the sky purple",
    "the sky should be purple", "Change the background to a beach", "احذف الخلفية", "حول الصورة إلى كرتون", "ممكن تغير لون السيارة إلى أحمر"])
def test_a_plain_change_to_the_attached_picture_is_known(text):
    assert PA.intent(text, True) == ("change", True) and PA.intent(text, False) == ("", False)


@pytest.mark.parametrize("text,kind", [
    ("now with a hat", "change"), ("at night", "change"), ("bigger please", "change"), ("again but blue", "change"), ("make another one with a dog", "change"),
    ("في الليل", "change"), ("try again", "new"), ("كمان واحدة", "new"), ("Make me a coffee", ""), ("Make it the first slide", ""), ("Add a meeting tomorrow at 5", ""),
    ("Fix the bug in main.py", ""), ("remove it", ""), ("Put it in my folder", ""), ("What is night?", "")])
def test_a_few_words_after_a_picture(text, kind):
    assert PA.intent(text, False, before=True)[0] == kind


@pytest.mark.parametrize("text,want", [("Draw me a helicopter", ("new", True)), ("Draw me up a contract for a cleaner", ("", False)), ("Draw me a contract", ("", False)),
                                       ("هل يمكنك أن ترسم لي قطة؟", ("new", True))])
def test_a_drawing_of_anything_is_a_picture_and_a_contract_is_not(text, want):
    assert PA.intent(text, False) == want


def test_a_shorter_text_from_a_photo_is_kept(weak):  # noqa: F811
    reply = "Here is a shorter version.\n\nWe open at nine."
    t = weak("Make this shorter", reply, images=_att("r.png", _png(50, 50)))
    assert _paid(t) == 0 and _said(t) == reply and len(t.bodies) == 1


@pytest.mark.parametrize("ask,price,yes,prompt", [
    ("Make a picture of a fox but first tell me the price", "One picture costs about $0.04. Say yes and I will make it.", "Yes please", "Make a picture of a fox"),
    ("ارسم لي ثعلب لكن أولا قل لي السعر", "الصورة الواحدة بحوالي 0.04 دولار.", "نعم", "ارسم لي ثعلب")])
def test_yes_after_the_price_makes_it(weak, ask, price, yes, prompt):  # noqa: F811
    t = weak(ask, price, "Here it is.")
    assert _paid(t) == 0
    t.s.send(yes)
    _idle(t.s)
    assert _paid(t) == 1 and t.api.images[0]["prompt"] == prompt


def test_yes_to_something_else_makes_nothing(weak):  # noqa: F811
    t = weak("Should I water the plants?", "Shall I remind you?", "Done, I will remind you.")
    t.s.send("yes")
    _idle(t.s)
    assert _paid(t) == 0
