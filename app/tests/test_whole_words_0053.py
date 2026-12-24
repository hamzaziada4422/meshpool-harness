"""Text in a drawn shape never breaks inside a word, and the labels of a Venn slide stay between its lines (seen on
24 December 2026: "Sustainabilit" over "y", and "Halden sweet spot" across the edges of the circles)."""
from __future__ import annotations

import copy

import pytest
from pptx import Presentation

from engines.forge import render as R

SETS = [{"title": "Technical performance", "text": "Gear tested in alpine conditions"}, {"title": "Sustainability", "text": "Recycled fabrics and free repair"},
        {"title": "Everyday style", "text": "Worn in town as well as outdoors"}]


def _fits(b, w):
    return max(R._need_w(x, b["size"], b.get("bold")) for x in b["text"].replace("-", " ").split()) <= w


@pytest.mark.parametrize("text, w", [("Sustainability", 1.3), ("Internationalisation of procurement", 1.6), ("Low-carbon manufacturing", 1.2)])
def test_a_word_wider_than_its_box_gets_a_smaller_size(text, w):
    blocks = [{"text": text, "size": 20, "bold": True}, {"text": "short one", "size": 12}]
    before = copy.deepcopy(blocks)
    out, _ = R._fit(blocks, w, 3.0, 10)
    assert _fits(out[0], w) and out[1]["size"] == 12 and blocks == before


def test_text_that_fits_keeps_its_size():
    assert R._fit([{"text": "Everyday style", "size": 16, "bold": True}], 3.0, 2.0, 10)[0][0]["size"] == 16


@pytest.mark.parametrize("k", [2, 3])
def test_a_venn_slide_keeps_its_words_whole_and_inside(tmp_path, k):
    s = {"archetype": "venn", "title": "Where the three meet", "sets": SETS[:k], "overlap": {"title": "Halden sweet spot", "text": "34% of buyers"},
         "bullets": ["Rivals lead on one need at most", "Our range already covers all three"], "takeaway": "34% of buyers want all three"}
    p = tmp_path / "v.pptx"
    R.render([s], str(p))
    sh = {x.name: x for x in Presentation(str(p)).slides[0].shapes}
    rounds, mid = [sh[f"ov_VennSet1_{j + 1}"] for j in range(k)], sh["ov_VennOverlap1"]
    sizes = [[q.runs[0].font.size.pt for q in r.text_frame.paragraphs] for r in rounds]
    assert all(x == sizes[0] for x in sizes)
    for r in rounds:
        tf = r.text_frame
        w = (r.width * 0.7072 - tf.margin_left - tf.margin_right) / 914400
        for q in tf.paragraphs:
            assert _fits({"text": q.text, "size": q.runs[0].font.size.pt, "bold": q.runs[0].font.bold}, w)
        # the middle of every side of the shared label is inside every circle
        cx, cy, rad = r.left + r.width / 2, r.top + r.height / 2, r.width / 2
        for px, py in ((mid.left, mid.top + mid.height / 2), (mid.left + mid.width, mid.top + mid.height / 2)):
            assert (px - cx) ** 2 + (py - cy) ** 2 <= (rad * 1.02) ** 2
