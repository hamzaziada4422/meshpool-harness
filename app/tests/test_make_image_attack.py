"""G1, from the review: odd arguments, file kinds, several calls in one step, Stop half way, two chats in one folder."""
from __future__ import annotations

import io
import json
import time

import pytest
from PIL import Image
from test_make_image import Turn, _card, _png, api, turn  # noqa: F401
from test_rescore2_behaviour import _idle, _until, chat, home  # noqa: F401

from meshpool_harness.agent import core


@pytest.mark.parametrize("name", ["../../evil", "C:\\Users\\x\\fox", "con", "ثعلب أحمر جدا", "a" * 300, " . "])
def test_any_name_is_saved_in_the_chats_folder(turn, name):  # noqa: F811
    turn.run("A fox picture", {"prompt": "a fox", "name": name})
    assert len(turn.pictures) == 1 and turn.pictures[0].parent.resolve() == turn.proj.resolve()


@pytest.mark.parametrize("fmt", ["GIF", "BMP", "TIFF", "JPEG", "WEBP"])
def test_every_common_picture_kind_can_be_changed(turn, fmt):  # noqa: F811
    Image.new("RGB", (90, 60), "red").save(turn.proj / f"x.{fmt.lower()}", fmt)
    turn.run("Make it blue", {"prompt": "blue", "image": f"x.{fmt.lower()}"})
    assert len(turn.pictures) == 1, turn.result
    assert Image.open(io.BytesIO(turn.api.images[0]["pictures"][0])).format in ("PNG", "JPEG", "WEBP")


def test_stop_half_way_keeps_and_shows_what_was_made(turn):  # noqa: F811
    real = turn.api.answer

    def slow(path, ctype, raw):
        if "images" in path and turn.api.images:
            time.sleep(4)
        return real(path, ctype, raw)
    turn.api.answer, turn.api.most = slow, 1
    turn.start("Three fox pictures", {"prompt": "a fox", "n": 3})
    assert _until(lambda: list(turn.proj.glob("*.png")), 20)
    turn.s.stop()
    _idle(turn.s)
    assert turn.pictures and turn.pictures[0].exists()


def test_six_calls_in_one_step_are_one_question(turn, monkeypatch):  # noqa: F811
    def fake(self_, base, key, body, stream):
        turn.bodies.append(body)
        msg = {"role": "assistant", "content": "Here."}
        if not any(m.get("role") == "tool" for m in body["messages"]):
            msg = {"role": "assistant", "content": None, "tool_calls": [{"id": f"k{i}", "type": "function", "function": {
                "name": "make_image", "arguments": json.dumps({"prompt": f"fox {i}"})}} for i in range(6)]}
        return {"choices": [{"message": msg, "finish_reason": "stop"}], "usage": {}}, False
    monkeypatch.setattr(core.Agent, "_post", fake)
    turn.start("Six different fox pictures")
    card = _card(turn)
    assert card and "6 pictures" in card["title"] and turn.api.images == []
    turn.s.answer(card["id"], "yes")
    _idle(turn.s)
    assert len(turn.events("approval")) == 1 and len(turn.pictures) == 6


def test_two_chats_in_one_folder_keep_their_own_pictures(turn, chat, api, monkeypatch):  # noqa: F811
    real = api.answer
    api.answer = lambda *a: (time.sleep(0.5), real(*a))[1]
    turn.calls = [{"prompt": "a fox"}]
    sessions = []
    for _ in range(2):
        turn.start("A fox picture", {"prompt": "a fox"})
        sessions.append(turn.s)
    got = []
    for s in sessions:
        _idle(s)
        got += [f["abs"] for e in s.events if e.get("type") == "files" for f in e["files"] if f.get("image")]
    assert len(got) == 2 == len(set(got)), got
