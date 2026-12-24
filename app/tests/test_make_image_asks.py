"""G1B: a model that asks something first keeps its question and nothing is paid; a wording that may mean several pictures
holds none back; and the app never buys "the rest" of pictures that one picture may hold already. The chat model is a
script and the image API is the local one of test_make_image.py."""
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

NONE = PT._strings("en")["pic.none"]
LOGO = "Make a logo for my cafe"
ONCE = "What is the name of your cafe? I'll draw it once I know."


# ------------------------------------------------------------------------------------------------ a question first
@pytest.mark.parametrize("ask,reply", [
    (LOGO, ONCE), (LOGO, "I need the name first. Then I will make it."), (LOGO, "Please send me the name. I will draw the logo next."),
    (LOGO, "As you asked, I'll design a logo. What is the name?"), (LOGO, "Tell me the name and it is done in a minute."),
    (LOGO, "Here are three styles. Modern, classic and playful. Which one do you like?"),
    ("Make a poster for the school party", "When and where is the party? I will then create the poster."),
    (LOGO, "Sure! Which style do you prefer, modern or classic? Tell me the name too."),
    ("I need a logo for my cafe", "Happy to help. Please tell me:\n\n1. The name of the cafe\n2. The colours you like\n3. The style"),
    ("Create an icon for my app", "What does your app do? Tell me in a few words and I will create the icon."),
    ("ممكن تعمل لي شعار لمطعم", "ما اسم المطعم وما الألوان التي تفضلها؟ أخبرني وسأصمم الشعار."), ("صمم لي شعار لمطعم", "هل تفضل صورة واقعية أم رسما؟"),
    ("Create a portrait of our ideal customer", "She is 35, lives in Cairo and has two children. She buys online.")])
def test_a_question_or_an_answer_stays_on_the_page_and_nothing_is_paid(weak, ask, reply):  # noqa: F811
    t = weak(ask, reply)
    assert (_paid(t), _said(t), len(t.bodies)) == (0, reply, 1)
    assert len([e for e in t.events("assistant") if e.get("text")]) == 1 and not t.events("review_round")       # it does not go and come back


@pytest.mark.parametrize("ask,reply", [
    (LOGO, "To make a great logo, a few details would help: the name and the style. I'll draw it right after."), (LOGO, "I'll make it as soon as you give the name."),
    (LOGO, "I'll make a logo for your cafe. The name is missing though."), (LOGO, "I'll create the logo now, but the name would help."), (LOGO, "I will create a logo with your cafe's name. Just type the name below."),
    (LOGO, "Let me create that logo. Which name goes on it"), (LOGO, "Waiting for the name of the cafe, and then the logo is done."), (LOGO, "Your logo is almost ready. I only miss the name."),
    ("صمم لي شعار لمطعم", "سأصمم الشعار فور معرفة اسم المطعم."), ("صمم لي شعار لمطعم", "من فضلك اكتب اسم المطعم وسأبدأ.")])
def test_a_question_in_any_other_form_is_never_paid_over_or_called_missing(weak, ask, reply):  # noqa: F811
    t = weak(ask, reply)
    assert (_paid(t), _said(t)) == (0, reply)


def test_a_question_about_an_attached_picture_is_no_paid_change(weak):  # noqa: F811
    reply = "Which text do you mean, the title or the footer? I'll remove it now."
    t = weak("Remove the text", reply, images=_att("r.png", _png(50, 50)))
    assert (_paid(t), _said(t), len(t.bodies)) == (0, reply, 1)


def test_a_false_done_and_then_a_question_ends_on_the_question(weak):  # noqa: F811
    t = weak(LOGO, "Here is your logo.", ONCE)
    assert (_paid(t), _said(t)) == (0, ONCE)


def test_the_answer_to_the_question_makes_it(weak):  # noqa: F811
    t = weak(LOGO, ONCE, [_call({"prompt": "a logo for the cafe Luna"})], "Here is the logo.")
    t.s.send("Luna")
    _idle(t.s)
    assert _paid(t) == 1 and _said(t) == "Here is the logo." and not t.events("approval")


def test_in_plan_mode_nothing_is_missing(weak):  # noqa: F811
    reply = "Here is my plan: first the name, then the colours. I will make the logo once you agree."
    t = weak(LOGO, reply, mode="plan")
    assert (_paid(t), _said(t), len(t.bodies)) == (0, reply, 1)


@pytest.mark.parametrize("reply", ["I'll draw it now.", "Sure! I'm making the logo now.", "سأرسم الشعار الآن.", "Let me create that for you.", "Creating your picture now...", "One moment please.",
                                   "Sure!", "I will use make_image to draw a logo."])
def test_a_model_that_only_says_it_will_is_still_helped(weak, reply):  # noqa: F811
    t = weak(LOGO if reply.isascii() else "صمم لي شعار لمطعم", reply)
    assert _paid(t) == 1 and _said(t) == PT.say(t.s.agent, "pic.here")


@pytest.mark.parametrize("reply,there", [
    ("Here is your fox! Want it at night?", True), ("Done! What do you think?", True), ("I changed the sky, I'll do more if you like.", True), ("Here is your picture, do you like it?", True),
    ("What does it look like now?", False), ("Which name goes on it when the logo is ready?", False), ("Here is your fox. Let me know if you want changes.", True), ("Here is your fox, tell me if you like it.", True), ("Is it done?", False), ("هل تفضل هذه الألوان؟", False), ("تفضل، هل أعجبتك؟", True)])
def test_a_question_claims_nothing(reply, there):
    assert PA.says_there(reply) == there and PA.waits(reply) != there


# ------------------------------------------------------------------------------------------------ several, in words that nobody listed
@pytest.mark.parametrize("ask,n", [
    ("Make a picture of a fox from various angles", 3), ("Make a picture of a tree through the seasons", 4), ("Make a cartoon of a cat learning to ride a bike step by step", 3)])
def test_what_may_be_several_pictures_is_not_held_back(weak, ask, n):  # noqa: F811
    t = weak(ask, [_call({"prompt": f"part {i}"}) for i in range(n)], "Here are the pictures.")
    assert (_paid(t), t.events("approval"), _said(t)) == (n, [], "Here are the pictures.")


@pytest.mark.parametrize("text", [
    "Draw a cat growing up", "Draw a seed becoming a tree", "Make a picture of a man front to back", "Make a picture of my shop morning to night", "Make a picture of two angles of a fox",
    "Make a picture of a fox in the seasons", "Draw a frog frame by frame", "Make a picture of my street across the years", "Make a picture of a fox as a storyline", "Make a picture of a cat in a range of moods",
    "Make 3 pictures of a fox as a triptych", "Make 4 cartoons of a cat for a comic", "Make 4 pictures of a fox in a tiled layout", "Make 3 pictures of a fox to form a frieze",
    "ارسم مراحل النمو", "ارسم ثعلب من زوايا كثيرة", "ارسم شجرة في الفصول الأربعة"])
def test_no_count_is_taken_from_these(text):
    assert PT.asked(text) is None


@pytest.mark.parametrize("text,n", [
    ("Create an image of a small red house by the sea", 1), ("Design a logo for my bakery called Nile", 1), ("Draw a cat riding a bike", 1), ("Make a picture of a fox in the snow", 1),
    ("صمم لي شعار لمقهى النيل", 1), ("Make 3 pictures of foxes in a forest", 3)])
def test_a_plain_ask_still_has_a_count(text, n):
    assert PT.asked(text) == n


def test_no_to_more_and_a_reply_that_says_there_are_several(weak):  # noqa: F811
    t = weak(LOGO, [_call({"prompt": "modern"}), _call({"prompt": "classic"})], "Here are the pictures of the logo.", wait=False)
    from test_make_image import _card
    t.s.answer(_card(t)["id"], "no")
    _idle(t.s)
    assert (_paid(t), _said(t)) == (1, "Here is the picture.")


# ------------------------------------------------------------------------------------------------ several in one picture
@pytest.mark.parametrize("ask,prompt,reply", [
    ("Make 3 pictures of a fox as a triptych", "triptych of a fox", "Here is the triptych."), ("Make 4 cartoons of a cat for a comic", "comic with 4 cartoons", "Here is the comic."),
    ("Make 4 pictures of a fox in a tiled layout", "4 foxes tiled", "Here is the picture."), ("Make 4 pictures of a fox for a frieze", "a long band of foxes", "Here is the frieze."),
    ("Make 3 pictures of a fox", "3 pictures of a fox in one row", "Here is the picture.")])
def test_one_picture_that_holds_them_all_is_enough(weak, ask, prompt, reply):  # noqa: F811
    t = weak(ask, [_call({"prompt": prompt})], reply)
    assert (_paid(t), _said(t), t.events("approval"), len(t.bodies)) == (1, reply, [], 2)


@pytest.mark.parametrize("reply", ["Here is the fox.", "Here are your three pictures.", "Done!"])
def test_the_app_never_buys_the_rest_by_itself(weak, reply):  # noqa: F811
    t = weak("Make 3 pictures of a fox", [_call({"prompt": "a fox"})], reply)
    assert _paid(t) == 1 and _said(t) == "Pictures made: 1 of 3. Ask for the rest when you want them."


def test_the_model_can_say_that_one_picture_has_them_all(weak):  # noqa: F811
    t = weak("Make 3 pictures of a fox", [_call({"prompt": "foxes"})], "Here are the foxes.", "It is one picture with all three foxes.")
    assert _paid(t) == 1 and _said(t) == "It is one picture with all three foxes."


def test_the_reply_that_counts_them_in_one_picture_is_left(weak):  # noqa: F811
    t = weak("Make 3 pictures of a fox", [_call({"prompt": "fox front, side and back view"})], "Here is the fox from three sides.")
    assert _paid(t) == 1 and _said(t) == "Here is the fox from three sides."


@pytest.mark.parametrize("prompt", ["an old man", "my street before the repair"])
def test_a_made_picture_is_never_tidied_away_as_a_working_copy(weak, prompt):  # noqa: F811
    t = weak(f"Make a picture of {prompt}", [_call({"prompt": prompt})], "Here is the picture.")
    assert _paid(t) == 1 and len(t.pictures) == 1 and t.pictures[0].is_file() and t.pictures[0].parent == t.proj
