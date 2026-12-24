"""G1B: a picture asked for in a chat whose model is weak (docs/plan/swarm/bar.md, section 1). The chat model is a script
and the image API is the local one of test_make_image.py. The person ends with the picture, or with one plain true sentence
and a next step; nothing is paid for twice."""
from __future__ import annotations

import base64
import json
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from meshpool_harness.agent import core, picture_rule as PRULE  # noqa: E402
from meshpool_harness.agent import make_image as MI  # noqa: E402
from test_make_image import _card, _png, api, turn  # noqa: E402,F401
from test_make_image_attack import _att  # noqa: E402
from test_rescore2_behaviour import _idle, chat, home  # noqa: E402,F401

FOX = "Make a picture of a fox"
DONE = "Here it is, I created the picture of a fox."
EN = PRULE._strings("en")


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
    """The reply the person is left with, without the app's own line below it."""
    return [e["text"] for e in turn.events("assistant") if e.get("text") and not e.get("merged")][-1]


def line(turn) -> str:  # noqa: F811
    """The app's own line below the reply."""
    got = [e["text"] for e in turn.events("assistant") if e.get("merged")]
    assert len(got) < 2, got
    return got[0] if got else ""


# ------------------------------------------------------------------------------------------------ the picture is made
@pytest.mark.parametrize("messages", [
    [DONE, [_call({"prompt": "a fox"})], DONE],
    ["I will now make the picture of a fox.", [_call({"prompt": "a fox"})], DONE],                                 # stops halfway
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
    assert "make_image(" not in _said(t) and line(t) == "", _said(t)
    assert not t.events("error"), t.events("error")


def test_a_wrong_name_for_the_one_attached_picture_still_means_it(weak):
    t = weak("make the sky purple", [_call({"prompt": "a purple sky", "image": "photo_1.jpg"})], "Done.",
             images=_att("beach.png", _png(120, 80)))
    assert len(t.pictures) == 1 and t.pictures[0].name == "beach edited.png"


# ------------------------------------------------------------------------------------------------ how many
@pytest.mark.parametrize("messages", [
    [[_call({"prompt": "a fox"})], [_call({"prompt": "A  fox"})], DONE],
    [[_call({"prompt": "a fox"}), _call({"prompt": "a fox"})], DONE],
    [[_call({"prompt": "a fox"})]],                                            # the same call for ever
])
def test_the_same_call_is_paid_for_once(weak, messages):
    t = weak(FOX, *messages)
    assert (len(t.pictures), _paid(t)) == (1, 1), t.result


def test_a_call_for_three_is_three(weak):
    t = weak("Make 3 pictures of a fox", [_call({"prompt": "a fox", "n": "three"})], "Here are your three pictures.")
    assert (len(t.pictures), _paid(t), t.events("approval"), line(t)) == (3, 3, [], "")


def test_different_calls_past_four_ask_first(weak):
    t = weak(FOX, *[[_call({"prompt": f"fox {i}"})] for i in range(5)], DONE, wait=False)
    card = _card(t)
    assert card and "$" in card["title"] and _paid(t) == 4
    t.s.answer(card["id"], "no")
    _idle(t.s)
    assert (len(t.pictures), len(t.events("approval")), line(t), _said(t)) == (4, 1, "", DONE)


def test_a_service_that_gives_too_few_is_told_to_the_model(weak, api):  # noqa: F811
    ok = []

    def once(path, ctype, raw):
        if not path.endswith("/images/generations") or ok:
            return 500, {"error": {"message": "boom"}}
        ok.append(1)
        return 200, {"data": [{"b64_json": base64.b64encode(_png(64, 64)).decode()}]}
    api.answer = once
    t = weak("Make 3 pictures of a fox", [_call({"prompt": "a fox", "n": 3})], "Here are your three pictures.")
    assert len(t.pictures) == 1 and "Only 1 of 3 were made." in t.result and "Tell the user how many" in t.result
    assert _said(t) == "Here are your three pictures." and line(t) == ""


# ------------------------------------------------------------------------------------------------ a true sentence instead
@pytest.mark.parametrize("ask,messages,says", [
    ("Make the logo.png blue", [[_call({"prompt": "blue", "image": "logo.png"})], "I made the logo blue."],
     "No picture was changed, because logo.png is not in this chat. Attach it to a message and ask again."),
    ("غيّر لون الصورة logo.png إلى الأزرق", [[_call({"prompt": "blue", "image": "logo.png"})], "تم، تفضل الصورة."], "أرفقه برسالة"),
])
def test_a_picture_that_is_not_there_is_said(weak, ask, messages, says):
    t = weak(ask, *messages)
    assert says in line(t) and _paid(t) == 0 and _said(t) == messages[-1]


def test_an_account_with_no_image_model_is_said_when_the_model_claims_it(weak, api):  # noqa: F811
    api.models = ["deepseek-v4.1-flash"]
    t = weak(FOX, [_call({"prompt": "a fox"})], DONE)
    assert (line(t), _said(t), t.pictures) == (EN["pic.no_model"], DONE, [])


@pytest.mark.parametrize("refuse,key", [
    ((400, "Your request was rejected by our safety system", "moderation_blocked"), "no_rules"), ((429, "Rate limit reached", None), "no_busy"),
    ((402, "Out of credit", "insufficient_quota"), "no_account"), ((500, "The server had an error.", None), "no_service")])
def test_a_refusal_by_the_service_is_said(weak, api, refuse, key):  # noqa: F811
    api.refuse = refuse
    t = weak(FOX, [_call({"prompt": "a fox"})], DONE)
    assert line(t) == EN["pic." + key] and _said(t) == DONE


@pytest.mark.parametrize("reply", ["Here are your six pictures.", "Here they are."])
def test_no_to_the_price_is_said(weak, reply):
    t = weak("Make 6 pictures of a fox", [_call({"prompt": "a fox", "n": 6})], reply, wait=False)
    t.s.answer(_card(t)["id"], "no")
    _idle(t.s)
    assert (line(t), _said(t), _paid(t), len(t.events("approval"))) == (EN["pic.no_agreed"], reply, 0, 1)


@pytest.mark.parametrize("messages", [[DONE], [[_call({"prompt": "a fox"})], DONE]])
def test_the_internet_off_is_said(weak, messages):
    t = weak(FOX, *messages, no_internet=True)
    assert line(t) == EN["pic.no_internet"] and _paid(t) == 0 and _said(t) == DONE


# ------------------------------------------------------------------------------------------------ the small points
def test_a_folder_that_is_gone_is_found_before_anything_is_paid(weak, turn, monkeypatch):  # noqa: F811
    real = MI.prepare

    def gone(agent, args):
        shutil.rmtree(turn.proj, ignore_errors=True)
        return real(agent, args)
    monkeypatch.setattr(MI, "prepare", gone)
    t = weak(FOX, [_call({"prompt": "a fox"})], DONE)
    assert _paid(t) == 0 and line(t) == EN["pic.no_folder"], t.s.events


def test_more_than_fifty_is_said_on_the_card_and_to_the_model(weak):
    t = weak("Make 80 pictures of a fox", [_call({"prompt": "a fox", "n": 80})], "Here they are.", wait=False)
    card = _card(t)
    assert "50" in card["title"] and "50 is the most for one message, not 80." in card["detail"]
    t.s.answer(card["id"], "yes")
    _idle(t.s)
    assert len(t.pictures) == 50 and "50 is the most for one message, not 80" in t.result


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
    assert "map.png is too large" in line(t)
