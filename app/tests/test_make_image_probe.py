"""Independent probes for G1B: paths as Windows writes them, a small talk reply, and shapes of a weak model's call."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_make_image import _png, api, turn  # noqa: E402,F401
from test_make_image_attack import _att  # noqa: E402
from test_make_image_weak import _call, _paid, _said, weak  # noqa: E402,F401
from test_rescore2_behaviour import _idle, chat, home  # noqa: E402,F401


@pytest.mark.parametrize("name", [r"C:\Users\Sara\Pictures\beach.png", r"uploads\beach.png", "file:///C:/Users/Sara/beach.png",
                                  ["beach.png"], {"path": "beach.png"}])
def test_a_windows_path_or_an_odd_value_for_the_attached_picture_still_means_it(weak, name):  # noqa: F811
    t = weak("make the sky purple", [_call({"prompt": "a purple sky", "image": name})], "Done.",
             images=_att("beach.png", _png(120, 80)))
    assert [p.name for p in t.pictures] == ["beach edited.png"] and _paid(t) == 1


@pytest.mark.parametrize("said,reply", [
    ("Thanks!", "Enjoy!"), ("What is the capital of France?", "Paris. Done!"), ("شكرا", "تفضل في أي وقت."),
    ("Write a poem about it", "Here is a poem. A fox in snow, painted by the moon.")])
def test_another_message_after_a_picture_pays_for_nothing(weak, said, reply):  # noqa: F811
    t = weak("Make a picture of a fox", [_call({"prompt": "a fox"})], "Here is the picture.", reply)
    t.s.send(said)
    _idle(t.s)
    assert _paid(t) == 1 and _said(t) == reply


@pytest.mark.parametrize("n", [0, -3, "0", None, "a few", 1.0])
def test_a_count_that_is_none_makes_one(weak, n):  # noqa: F811
    t = weak("Make a picture of a fox", [_call({"prompt": "a fox", "n": n})], "Here is the picture.")
    assert _paid(t) == 1 and len(t.pictures) == 1
