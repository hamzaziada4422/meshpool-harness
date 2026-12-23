"""G1B: a picture asked for in a chat whose model is weak (docs/plan/swarm/bar.md, section 1). The chat model is a script
and the image API is the local one of test_make_image.py. The person ends with the picture, or with one plain true sentence
and a next step; nothing is paid for twice."""
from __future__ import annotations

import base64
import json
import re
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from meshpool_harness.agent import core, picture_turn as PT  # noqa: E402
from meshpool_harness.agent import make_image as MI  # noqa: E402
from test_make_image import _card, _png, api, turn  # noqa: E402,F401
from test_make_image_attack import _att  # noqa: E402
from test_rescore2_behaviour import _idle, chat, home  # noqa: E402,F401

FOX = "Make a picture of a fox"
DONE = "Here it is, I created the picture of a fox."


def _call(args, name="make_image") -> tuple:
    return (name, args if isinstance(args, str) else json.dumps(args))


@pytest.fixture
def weak(turn, monkeypatch):  # noqa: F811
    """weak(ask, *messages): a message in a chat whose model sends these, one after the other, and the last one for ever. A
    text is a reply; a list is a step of calls. -> the turn."""
    def go(ask, *messages, wait=True, **kw):
        sent = []

        def fake(self_, base, key, body, stream):
            turn.bodies.append(body)
            m = messages[min(len(sent), len(messages) - 1)]
            sent.append(m)
            msg = {"role": "assistant", "content": m}
            if isinstance(m, list):
                msg = {"role": "assistant", "content": None, "tool_calls": [
                    {"id": f"c{len(sent)}_{i}", "type": "function", "function": {"name": n, "arguments": a}} for i, (n, a) in enumerate(m)]}
            return {"choices": [{"message": msg, "finish_reason": "tool_calls" if msg.get("tool_calls") else "stop"}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 3}}, False
        monkeypatch.setattr(core.Agent, "_post", fake)
        turn.start(ask, **kw)
        if wait:
            _idle(turn.s)
        return turn
    return go


def _paid(turn) -> int:  # noqa: F811
    return sum(int(c.get("n") or 1) for c in turn.api.images)


def _said(turn) -> str:  # noqa: F811
    """The reply the person is left with."""
    return [e["text"] for e in turn.events("assistant") if e.get("text")][-1]


# ------------------------------------------------------------------------------------------------ the picture is made
@pytest.mark.parametrize("messages", [
    [DONE],                                                                    # says so and has done nothing, twice
    [DONE, [_call({"prompt": "a fox"})], DONE],
    ["I made fox.png for you: ![fox](fox.png)"],
    ["I will now make the picture of a fox."],                                 # stops halfway
    [""],                                                                      # says nothing at all
    [[_call({})], DONE],
    [[_call({"promt": "a fox", "count": 1})], DONE],
    [[_call({"description": "a fox", "style": "vivid", "quality": "hd"})], DONE],
    [[_call({"prompt": ["a fox", "in snow"], "n": "one", "size": 1024, "image": None})], DONE],
    [[_call({"arguments": {"prompt": "a fox"}})], DONE],
    [[_call('{"prompt": "a fox"')], DONE],                                     # cut off
    [[_call({"prompt": "a fox"}, "generate_image")], DONE],
    ['make_image({"prompt": "a fox"})', DONE],
    ['I will make it now.\n\n```python\nmake_image(prompt="a fox", n=1)\n```', DONE],
    ['<tool_call>{"name": "make_image", "arguments": {"prompt": "a fox"}}</tool_call>', DONE],
    ['```json\n{"tool": "make_image", "prompt": "a fox"}\n```', DONE],
])
def test_one_picture_asked_for_is_one_picture_whatever_the_model_sends(weak, messages):
    t = weak(FOX, *messages)
    assert (len(t.pictures), _paid(t)) == (1, 1), t.s.events
    assert "make_image(" not in _said(t) and "will now" not in _said(t), _said(t)
    assert not t.events("error"), t.events("error")
    first = next(i for i, e in enumerate(t.s.events) if e["type"] == "tool_start")      # a false reply before it is off the page
    said = [i for i, e in enumerate(t.s.events[:first]) if e["type"] == "assistant" and e["text"]]
    assert not said or any(e.get("malformed") for e in t.s.events[said[-1]:first]) or "I will make it now." in t.s.events[said[-1]]["text"]


def test_the_users_own_words_in_arabic_make_it_too(weak):
    t = weak("ارسم لي ثعلب", "تفضل، هذه صورة الثعلب.")
    assert (len(t.pictures), _paid(t)) == (1, 1)


def test_an_attached_picture_the_model_only_says_it_changed_is_changed(weak):
    t = weak("make the sky purple", "Done! I changed the sky to purple.", images=_att("beach.png", _png(120, 80)))
    assert len(t.pictures) == 1 and t.api.images[0]["path"] == "/images/edits"
    assert t.api.images[0]["prompt"] == "make the sky purple"


def test_a_wrong_name_for_the_one_attached_picture_still_means_it(weak):
    t = weak("make the sky purple", [_call({"prompt": "a purple sky", "image": "photo_1.jpg"})], "Done.",
             images=_att("beach.png", _png(120, 80)))
    assert len(t.pictures) == 1 and t.pictures[0].name == "beach edited.png"


# ------------------------------------------------------------------------------------------------ how many
@pytest.mark.parametrize("messages", [
    [[_call({"prompt": "a fox"})], [_call({"prompt": "A  fox"})], DONE],
    [[_call({"prompt": "a fox"}), _call({"prompt": "a fox"})], DONE],
    [[_call({"prompt": "a fox", "n": 3})], DONE],
    [[_call({"prompt": "a fox"})]],                                            # the same call for ever
])
def test_one_picture_is_paid_for_once(weak, messages):
    t = weak(FOX, *messages)
    assert (len(t.pictures), _paid(t)) == (1, 1), t.result


@pytest.mark.parametrize("answer,made", [("no", 1), ("yes", 2)])
def test_a_second_picture_nobody_asked_for_is_a_question(weak, answer, made):
    t = weak(FOX, [_call({"prompt": "a fox"})], [_call({"prompt": "a red fox, oil painting"})], DONE, wait=False)
    card = _card(t)
    assert card and "$" in card["title"] and _paid(t) == 1
    t.s.answer(card["id"], answer)
    _idle(t.s)
    assert (len(t.pictures), _paid(t), len(t.events("approval"))) == (made, made, 1)


def test_three_asked_for_and_one_made_becomes_three(weak):
    """The model is asked for the others; the app does not buy them by itself (test_make_image_asks.py)."""
    t = weak("Make 3 pictures of a fox", [_call({"prompt": "a fox"})], "Here are your three pictures.", [_call({"prompt": "a fox", "n": 2})], "Here are your three pictures.")
    assert (len(t.pictures), _paid(t)) == (3, 3)


def test_three_different_ones_are_three_calls_with_no_question(weak):
    t = weak("Make 3 pictures: a fox, a cat and a dog", *[[_call({"prompt": p})] for p in ("a fox", "a cat", "a dog")], "Here they are.")
    assert (len(t.pictures), _paid(t), t.events("approval")) == (3, 3, [])


def test_a_reply_that_miscounts_is_put_right(weak):
    t = weak(FOX, [_call({"prompt": "a fox"})], "Here are your three pictures.")
    assert _said(t) == "Here is the picture." and _paid(t) == 1


def test_a_service_that_gives_too_few_is_said_plainly(weak, api):  # noqa: F811
    ok = []

    def once(path, ctype, raw):
        if not path.endswith("/images/generations") or ok:
            return 500, {"error": {"message": "boom"}}
        ok.append(1)
        return 200, {"data": [{"b64_json": base64.b64encode(_png(64, 64)).decode()}]}
    api.answer = once
    t = weak("Make 3 pictures of a fox", [_call({"prompt": "a fox", "n": 3})], "Here are your three pictures.")
    assert len(t.pictures) == 1, (t.result, t.s.events)
    assert _said(t) == "Pictures made: 1 of 3. Ask for the rest when you want them."


@pytest.mark.parametrize("text,n", [
    (FOX, 1), ("Draw me a cat", 1), ("Make 3 pictures of a fox", 3), ("Five versions of a fox logo", 5), ("Create two small red icons", 2),
    ("make a picture of three paintings on a wall", 1), ("Make some pictures of a fox", None), ("Make a picture of a fox and a logo", None),
    ("Draw a fox, then draw a cat", None), ("Make a few versions of my logo", None), ("make the sky purple", None),
    ("ارسم لي ثعلب", 1), ("أنشئ 3 صور لقهوة", 3), ("أنشئ ثلاث صور لقطة", 3), ("اعمل لي صورتين لقطة", 2), ("اعمل لي صور لقطة", None), ("أنشئ 80 صورة لثعلب", 80), ("أنشئ ١٢ صورة لثعلب", 12),
    ("Draw me a cat, 20 of them", None),
    ("Make another version of this picture: three boats, 5 pictures on a wall", 1)])
def test_how_many_a_message_asks_for(text, n):
    assert PT.asked(text) == n


# ------------------------------------------------------------------------------------------------ a true sentence instead
@pytest.mark.parametrize("ask,messages,says", [
    ("Make the logo.png blue", [[_call({"prompt": "blue", "image": "logo.png"})], "I made the logo blue."],
     "No picture was changed, because logo.png is not in this chat. Attach it to a message and ask again."),
    ("غيّر لون الصورة logo.png إلى الأزرق", [[_call({"prompt": "blue", "image": "logo.png"})], "تم، تفضل الصورة."], "أرفقه برسالة"),
])
def test_a_picture_that_is_not_there_is_said(weak, ask, messages, says):
    t = weak(ask, *messages)
    assert says in _said(t) and _paid(t) == 0


def test_an_account_with_no_image_model_is_said_when_the_model_claims_it(weak, api):  # noqa: F811
    api.models = ["deepseek-v4.1-flash"]
    t = weak(FOX, DONE)
    assert _said(t) == PT._strings("en")["pic.no_model"] and t.pictures == []


def test_a_refusal_by_the_service_is_said(weak, api):  # noqa: F811
    api.refuse = (400, "Your request was rejected by our safety system", "moderation_blocked")
    t = weak(FOX, [_call({"prompt": "a fox"})], DONE)
    assert _said(t) == PT._strings("en")["pic.no_rules"]


@pytest.mark.parametrize("reply", ["Here are your six pictures.", "Here they are."])
def test_no_to_the_price_is_not_called_done(weak, reply):
    t = weak("Make 6 pictures of a fox", [_call({"prompt": "a fox", "n": 6})], reply, wait=False)
    t.s.answer(_card(t)["id"], "no")
    _idle(t.s)
    assert _said(t) == PT._strings("en")["pic.no_agreed"] and _paid(t) == 0 and len(t.events("approval")) == 1


def test_the_internet_off_is_said(weak):
    t = weak(FOX, DONE, no_internet=True)
    assert "internet is turned off" in _said(t) and _paid(t) == 0


# ------------------------------------------------------------------------------------------------ and nothing else is touched
@pytest.mark.parametrize("ask,reply", [
    (FOX, "I am sorry, I cannot draw that."), (FOX, "What style would you like, a photo or a drawing?"),
    ("Draw me up a contract for a cleaner", "Here is a draft contract. " + "The cleaner works on Mondays. " * 40),
    ("What is in this picture?", "Here is what I see: a fox."), ("Write a letter to my landlord", "Here is the letter. Dear Sir."),
    ("How do I draw a cat?", "Here is how: start with two circles.")])
def test_an_honest_answer_a_question_or_another_job_is_left_alone(weak, ask, reply):
    t = weak(ask, reply)
    assert len(t.bodies) == 1 and _paid(t) == 0 and _said(t) == reply


def test_a_picture_drawn_with_code_is_an_answer(weak):
    t = weak("Draw me a cat", [("shell", json.dumps({"command": "echo '<svg/>' > cat.svg"}))], "Here is the cat: cat.svg", mode="bypass")
    assert _paid(t) == 0, t.result


# ------------------------------------------------------------------------------------------------ the small points
def test_a_folder_that_is_gone_is_found_before_anything_is_paid(weak, turn, monkeypatch):  # noqa: F811
    real = MI.prepare

    def gone(agent, args):
        shutil.rmtree(turn.proj, ignore_errors=True)
        return real(agent, args)
    monkeypatch.setattr(MI, "prepare", gone)
    t = weak(FOX, [_call({"prompt": "a fox"})], DONE)
    assert _paid(t) == 0 and _said(t) == PT._strings("en")["pic.no_folder"], t.s.events


def test_more_than_fifty_is_said_on_the_card_and_to_the_model(weak):
    t = weak("Make 80 pictures of a fox", [_call({"prompt": "a fox", "n": 80})], "Here they are.", wait=False)
    card = _card(t)
    assert "50" in card["title"] and "50 is the most for one message, not 80." in card["detail"]
    t.s.answer(card["id"], "yes")
    _idle(t.s)
    assert len(t.pictures) == 50 and "50 is the most for one message" in t.result
    assert "50 of 80" in _said(t)


@pytest.mark.parametrize("bg,clear", [("transparent", 1), ("a clear background", 1), ("none", 1), ("alpha", 1), ("no transparency", 0), ("not transparent", 0),
                                      ("non-transparent", 0), ("opaque, not clear", 0), ("without transparency", 0), ("white", 0), ("", 0)])
def test_only_a_clear_background_is_one(bg, clear):
    assert MI._clear(bg) == ("transparent" if clear else "")


@pytest.mark.parametrize("size,want", [("00x00", ""), ("0x1024", ""), ("10x10", ""), ("0:0", ""), ("1024x1024", "1024x1024"), ("wide", "1536x1024")])
def test_an_unusable_size_is_left_out(size, want):
    assert MI._size(size) == want


def test_a_very_large_picture_is_called_too_large(weak, turn):  # noqa: F811
    from PIL import Image
    Image.new("1", (16000, 12000)).save(turn.proj / "map.png")
    t = weak("Make map.png blue", [_call({"prompt": "blue", "image": "map.png"})], "I made it blue.")
    assert "too large" in t.result and _paid(t) == 0
    assert re.search("map.png is too large", _said(t))
