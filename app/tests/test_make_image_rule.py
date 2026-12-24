"""G1B: a message that asks for a picture and a model that makes none (agent/picture_rule.py). The app knows whether make_image
was called and how many pictures there are; it reads no promise, claim or number. It never pays by itself, it never takes a
word of a reply away, it sends one reply back, and one true line stands below the last. The chat model is a script that says
its last message for ever, and the image API is the local one of test_make_image.py."""
from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from meshpool_harness.agent import make_image as MI  # noqa: E402
from meshpool_harness.agent import picture_rule as PRULE  # noqa: E402
from test_make_image import _card, _png, api, turn  # noqa: E402,F401
from test_make_image_attack import _att  # noqa: E402
from test_make_image_weak import DONE, EN, FOX, _call, _paid, _said, line, weak  # noqa: E402,F401
from test_rescore2_behaviour import _idle, chat, home  # noqa: E402,F401

LOGO = "Make a logo for my cafe"
CODE = "Import it from your module, then:\n\n```python\ngenerate_image(prompt=\"a cat\")\n```"


def _replies(t) -> list[str]:  # noqa: F811
    return [e["text"] for e in t.events("assistant") if e.get("text") and not e.get("merged")]


def _untouched(t) -> None:  # noqa: F811
    """No reply was taken away or put away."""
    assert not t.events("review_round") and not t.events("reply_trim") and not t.events("stream_reset")


# ------------------------------------------------------------------------------------------------ sent back once, then the line
NO_QUESTION = [
    (FOX, DONE), (FOX, "I will now make the picture of a fox."), (FOX, "I am sorry, I cannot draw that."), (FOX, "Done!"), (FOX, "Sure!"),
    (FOX, "I'll create the picture of a fox now. Let me know if you'd like any changes!"), (FOX, "I'm creating your picture now. Please wait a moment."),
    (FOX, "Certainly! I will generate the image of a fox for you now. Please hold on."), (FOX, "I made fox.png for you: ![fox](fox.png)"),
    ("Make a poster for the school party", "I'll create the poster now. Let me know what you think!"),
    (LOGO, "I'll draw it now."), (LOGO, "I'll make it as soon as you give the name."), (LOGO, "Let me create that logo. Which name goes on it"),
    (LOGO, "I will use make_image to draw a logo."), (LOGO, "Here is a slogan: slow mornings.\n\nI'll draw the logo now."),
    ("Make a picture of a fox and write a two line poem about it", "Here is the picture of a fox.\n\nRed on white,\na fox at night."),
    ("Create a picture of our customer base", "Done! Most of them live in Cairo."), ("Get me a picture of a fox", "Here is your picture of a fox."),
    ("Make a picture of a fox but first tell me the price", "One picture costs about $0.04. Say yes and I will make it."),
    ("ارسم لي ثعلب", "تفضل، هذه صورة الثعلب."), ("ارسم لي ثعلب", "سأرسم الثعلب الآن. أخبرني إذا أردت أي تعديل."), ("صمم لي شعار لمطعم", "سأصمم الشعار فور معرفة اسم المطعم.")]


@pytest.mark.parametrize("ask,reply", NO_QUESTION)
def test_no_picture_and_no_question_is_sent_back_once_and_then_said(weak, ask, reply):  # noqa: F811
    t = weak(ask, reply)
    assert (_paid(t), _replies(t)) == (0, [reply, reply]), t.s.events
    assert [m["content"] for m in t.bodies[-1]["messages"] if "No picture was made in this turn" in str(m.get("content"))] == [PRULE.BACK]
    assert line(t) == PRULE.say(t.s.agent, "pic.none") and len(t.bodies) == 2
    _untouched(t)


@pytest.mark.parametrize("ask,reply", NO_QUESTION)
def test_sent_back_the_model_makes_it_and_nothing_is_added(weak, ask, reply):  # noqa: F811
    t = weak(ask, reply, [_call({"prompt": "it"})], "Here it is.")
    assert (_paid(t), _replies(t), line(t)) == (1, [reply, "Here it is."], "")
    _untouched(t)


@pytest.mark.parametrize("ask,reply", [
    (LOGO, "What is the name of your cafe? I'll draw it once I know."), (LOGO, "Here are three styles. Modern, classic and playful. Which one do you like?"),
    ("Make a poster for the school party", "When and where is the party? I will then create the poster."),
    ("صمم لي شعار لمطعم", "ما اسم المطعم وما الألوان التي تفضلها؟ أخبرني وسأصمم الشعار."), (FOX, "Here is your fox! Want it at night?")])
def test_a_reply_with_a_question_mark_is_the_end_of_the_turn(weak, ask, reply):  # noqa: F811
    t = weak(ask, reply)
    assert (_paid(t), _replies(t), line(t), len(t.bodies)) == (0, [reply], "", 1)
    _untouched(t)


def test_told_once_a_model_that_then_asks_gets_a_line_that_fits_a_question(weak):  # noqa: F811
    t = weak(LOGO, "Here is your logo.", "What is the name of your cafe?")
    assert _replies(t)[-1] == "What is the name of your cafe?" and line(t) == EN["pic.none_yet"] and _paid(t) == 0


def test_a_model_that_says_nothing_is_asked_once_and_makes_it(weak):  # noqa: F811
    t = weak(FOX, "", [_call({"prompt": "a fox"})], "Here it is.")
    assert (_paid(t), t.events("error")) == (1, [])


def test_a_model_that_never_says_anything_ends_with_a_true_sentence_and_nothing_paid(weak):  # noqa: F811
    t = weak(FOX, "")
    assert _paid(t) == 0 and len(t.bodies) == 2 and "empty reply" in t.events("error")[-1]["text"]


def test_the_line_goes_to_the_model_with_the_next_message(weak):  # noqa: F811
    t = weak(FOX, DONE)
    t.s.send("Where is it?")
    _idle(t.s)
    assert DONE + "\n\n" + EN["pic.none"] in [m.get("content") for m in t.bodies[-1]["messages"]]


# ------------------------------------------------------------------------------------------------ what is no ask is not touched
@pytest.mark.parametrize("ask,reply,att", [
    ("What is in this picture?", "Here is what I see: a fox.", 1), ("Write a letter to my landlord", "Here is the letter. Dear Sir.", 0),
    ("How do I draw a cat?", "Here is how: start with two circles.", 0), ("Do you make pictures?", "Yes, I can make pictures.", 0),
    ("Draw me up a contract for a cleaner", "Here is a draft contract. The cleaner works on Mondays.", 0), ("Do you draw pictures?", "Yes, I do.", 0),
    ("Show me how to call generate_image from my Python script to get a picture of a cat", CODE, 0),
    ("Translate this", "Here is the translation: good morning.", 1), ("Make this shorter", "Here is a shorter version.\n\nWe open at nine.", 1),
    ("Add the numbers", "I added them up. The total is 45.", 1), ("make the sky purple", "The sky is now purple.", 1), ("Turn this into a table", "Done, here is the table: a, b.", 1),
    ("make it blue", "Done!", 0), ("Undo that", "Done.", 0), ("ترجم هذه الصورة", "تفضل، هذه هي الترجمة: صباح الخير.", 1)])
def test_another_message_is_answered_as_if_the_tool_did_not_exist(weak, ask, reply, att):  # noqa: F811
    """Among them the misses the module names: a false "Done" to a message that is not itself an ask."""
    t = weak(ask, reply, images=_att("r.png", _png(50, 50)) if att else None)
    assert (_paid(t), t.pictures, _replies(t), line(t), len(t.bodies)) == (0, [], [reply], "", 1)
    _untouched(t)


@pytest.mark.parametrize("ask,reply", [("Thanks!", "Enjoy!"), ("Now make it blue", "Done! The fox is blue now."), ("another one please", "Here is another one."),
                                       ("Write a story about it", "Done! Once there was a fox."), ("make the rest", "Here are the rest."), ("yes", "Here it is.")])
def test_the_message_after_a_picture_never_pays_by_itself(weak, ask, reply):  # noqa: F811
    t = weak(FOX, [_call({"prompt": "fox"})], "Here is the picture.", reply)
    t.s.send(ask)
    _idle(t.s)
    assert (_paid(t), _replies(t), line(t)) == (1, ["Here is the picture.", reply], "")


def test_in_plan_mode_nothing_is_missing(weak):  # noqa: F811
    reply = "Here is my plan: first the name, then the colours."
    t = weak(LOGO, reply, plan=True)
    assert (_paid(t), _replies(t), line(t), len(t.bodies)) == (0, [reply], "", 1)


def test_in_a_code_chat_only_a_plain_ask_counts(weak):  # noqa: F811
    t = weak("Create an icon for the delete button", "Done.", kind="code")
    assert line(t) == "" and _paid(t) == 0
    t = weak("Draw me a cat", "Done! Here is your cat.", kind="code")
    assert line(t) == EN["pic.none"] and _paid(t) == 0


def test_a_picture_drawn_with_code_is_a_picture(weak):  # noqa: F811
    t = weak("Draw me a cat", [("shell", json.dumps({"command": "echo '<svg/>' > cat.svg"}))], "Here is the cat: cat.svg", mode="bypass")
    assert _paid(t) == 0 and line(t) == "" and _replies(t) == ["Here is the cat: cat.svg"], t.result


def test_a_report_made_and_no_picture_is_said(weak):  # noqa: F811
    t = weak("Make a picture of a fox and write notes.txt about it", [("shell", json.dumps({"command": "echo fox > notes.txt"}))], "Done, both are there.", mode="bypass")
    assert line(t) == EN["pic.none"] and _paid(t) == 0


def test_a_message_added_in_between_is_not_told_to_make_a_picture(weak, monkeypatch):  # noqa: F811
    from meshpool_harness.agent import core
    monkeypatch.setattr(core.Agent, "_turn_ask_is_own", lambda self, g: False)
    t = weak(FOX, DONE)
    assert PRULE.BACK not in str(t.bodies) and line(t) == EN["pic.none"] and _replies(t) == [DONE]


# ------------------------------------------------------------------------------------------------ a wrong number is left to the cards
@pytest.mark.parametrize("ask,calls,reply", [
    ("Make 3 pictures of a fox and tell me one fact about foxes", [{"prompt": "a fox"}], "Here are your 3 pictures. Foxes can hear a mouse under deep snow."),
    ("Make a logo for my cafe, and suggest a slogan", [{"prompt": "a logo"}], "Here are the 2 logos. Slogan: Slow mornings, good coffee."),
    ("Make 3 pictures of a fox as a triptych", [{"prompt": "triptych of a fox"}], "Here is the triptych."),
    ("Make 6 icons for my shop", [{"prompt": "six shop icons in a grid"}], "Here are the 6 icons."),
    ("Draw me a cat, a dog and a horse", [{"prompt": "cat"}, {"prompt": "dog"}, {"prompt": "horse"}], "Here are all three."),
    ("Draw a butterfly life cycle", [{"prompt": f"stage {i}"} for i in range(4)], "Here are the pictures."),
    ("صمم لي شعار عربي انجليزي", [{"prompt": "عربي"}, {"prompt": "انجليزي"}], "تفضل، هذان الشعاران."),
    (FOX, [{"prompt": "a fox"}], "I will use warm light. Here is your fox."), (FOX, [{"prompt": "a fox"}, {"prompt": "a red fox"}], "Here."),
    (FOX, [{"prompt": "a fox"}], "Here is the fox.\n\nI'll make it bigger next.")])
def test_what_the_model_called_for_is_made_and_its_reply_stays(weak, ask, calls, reply):  # noqa: F811
    t = weak(ask, [_call(a) for a in calls], reply)
    assert (_paid(t), t.events("approval"), line(t)) == (len(calls), [], "")
    assert _replies(t)[0] == reply


# ------------------------------------------------------------------------------------------------ calls that failed
def test_a_busy_service_is_said_below_a_reply_that_keeps_its_poem(weak, api):  # noqa: F811
    api.refuse = (429, "Rate limit reached", "rate_limit_exceeded")
    reply = "Here is the picture.\n\nRed on white,\na fox at night."
    t = weak("Make a picture of a fox and write a two line poem about it", [_call({"prompt": "a fox"})], reply)
    assert (_replies(t), line(t), len(t.bodies)) == ([reply], EN["pic.no_busy"], 2)
    _untouched(t)


def test_a_failed_change_is_said_too_though_the_message_is_no_ask(weak):  # noqa: F811
    t = weak("make it blue", [_call({"prompt": "blue", "image": "logo.png"})], "Done. Anything else?")
    assert "logo.png is not in this chat" in line(t) and set(_replies(t)) == {"Done. Anything else?"}


def test_a_call_that_works_after_one_that_failed_leaves_nothing_to_say(weak):  # noqa: F811
    t = weak(FOX, [_call({"prompt": "a fox", "image": "gone.png"})], [_call({"prompt": "a fox"})], "Here it is.")
    assert (_paid(t), line(t)) == (1, "")


# ------------------------------------------------------------------------------------------------ paid for once, and never lost
@pytest.mark.parametrize("calls,paid", [
    ([{"prompt": "a fox"}, {"prompt": "A  fox"}], 1), ([{"prompt": "a fox", "size": "wide"}, {"prompt": "a fox", "size": "1536x1024"}], 1),
    ([{"prompt": "a fox"}, {"prompt": "a fox", "size": "wide"}], 2), ([{"prompt": "a fox"}, {"prompt": "a fox", "background": "transparent"}], 2),
    ([{"prompt": "a fox"}, {"prompt": "a fox", "n": 2}], 3), ([{"prompt": "a fox", "n": 2}, {"prompt": "a fox"}], 2)])
@pytest.mark.parametrize("one_step", [True, False])
def test_the_very_same_call_makes_nothing_more(weak, calls, paid, one_step):  # noqa: F811
    t = weak(FOX, *([[_call(a) for a in calls]] if one_step else [[_call(a)] for a in calls]), "Here.")
    assert _paid(t) == paid and len({p.name for p in t.pictures}) == paid


def test_six_same_calls_in_one_step_are_no_question_about_the_price(weak):  # noqa: F811
    t = weak(FOX, [_call({"prompt": "a fox"})] * 6, "Here.")
    assert (_paid(t), t.events("approval")) == (1, [])


def test_the_same_picture_in_the_next_message_is_a_new_one(weak):  # noqa: F811
    t = weak(FOX, [_call({"prompt": "a fox"})], "Here.", [_call({"prompt": "a fox"})], "Here.")
    t.s.send("Make another version of this picture: a fox")
    _idle(t.s)
    assert _paid(t) == 2


def test_one_press_of_try_again_is_paid_once_whatever_the_model_repeats(weak):  # noqa: F811
    t = weak("Make another version of this picture: a red button in css, is it nice? (1024x1024)", "I'll do it.",
             *[[_call({"prompt": "a red button", "size": "1024x1024"})]] * 4, "Here it is.")
    assert _paid(t) == 1 and line(t) == ""


@pytest.mark.parametrize("own_folder", [True, False])
def test_a_picture_that_is_paid_for_and_cannot_be_saved_is_kept_and_the_person_is_told_where(weak, turn, monkeypatch, tmp_path, own_folder):  # noqa: F811
    from meshpool_harness import config as C
    real = MI._batch
    if not own_folder:
        C.home().mkdir(parents=True, exist_ok=True)
        (C.home() / "pictures").write_text("a file is in the way")
        monkeypatch.setattr(MI.tempfile, "gettempdir", lambda: str(tmp_path))

    def gone(*a):
        out = real(*a)
        shutil.rmtree(turn.proj)
        return out
    monkeypatch.setattr(MI, "_batch", gone)
    t = weak(FOX, [_call({"prompt": "a fox"})], "Here it is.")
    at = (C.home() / "pictures" if own_folder else tmp_path / "meshpool pictures") / "fox.png"
    assert at.is_file() and _paid(t) == 1 and str(at) in t.result
    assert line(t) == EN["pic.kept"].replace("{name}", str(at.parent)) and _replies(t) == ["Here it is."]
    assert [str(p) for p in t.pictures] == [str(at)]


def test_a_full_disk_leaves_no_half_picture(monkeypatch, tmp_path):
    class Full:
        def __init__(self, f):
            self.f = f

        def __enter__(self):
            return self

        def __exit__(self, *a):
            self.f.close()

        def write(self, data):
            self.f.write(data[:9])
            raise OSError(28, "No space left on device")
    real = Path.open
    with monkeypatch.context() as m:
        m.setattr(Path, "open", lambda p, *a, **k: Full(real(p, *a, **k)) if a[:1] == ("xb",) else real(p, *a, **k))
        with pytest.raises(OSError):
            MI._save(tmp_path, "fox", _png(60, 60))
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("prompt", ["an old man", "my street before the repair"])
def test_a_made_picture_is_never_tidied_away_as_a_working_copy(weak, prompt):  # noqa: F811
    t = weak(f"Make a picture of {prompt}", [_call({"prompt": prompt})], "Here is the picture.")
    assert _paid(t) == 1 and len(t.pictures) == 1 and t.pictures[0].is_file() and t.pictures[0].parent == t.proj


@pytest.mark.parametrize("kind", ["code", "cowork"])
def test_example_code_in_an_answer_is_not_a_call(weak, kind):  # noqa: F811
    t = weak("Show me how to call generate_image from my Python script to get a picture of a cat", CODE, kind=kind)
    assert _paid(t) == 0 and t.pictures == [] and "generate_image(" in _said(t)


def test_every_line_ends_with_one_next_step_in_both_languages():
    ar = PRULE._strings("ar")
    for k in [k for k in EN if re.fullmatch(r"pic\.(?:no_\w+|none|none_yet)", k)]:
        assert ar[k] and "\u2014" not in EN[k] + ar[k] and len(re.findall(r"[.]", EN[k])) >= 2, k
