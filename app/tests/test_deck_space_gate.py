"""0.0.34 gate: a real deck (the water cycle, public figures) renders with no dead space, no thin slide, no text past
its box, no text laid over a shape and no glued accent bar. The user's review: half-empty slides and slices drawn for
unrelated figures shipped because the render checks reported them and nothing failed."""
import json
from pathlib import Path

import pytest

from engines.forge.common import find_soffice

FIX = Path(__file__).parent / "fixtures" / "water_deck_0034.json"
GATED = {("P20", "dead_space"), ("P20", "thin"), ("P20", "lopsided"), ("P1", "render_outside_box"),
         ("P17", "text_over_shape"), ("P9", "accent_bar")}


@pytest.mark.skipif(find_soffice() is None, reason="LibreOffice needed")
def test_the_water_deck_fills_every_slide(tmp_path):
    from engines.forge import render as R
    from engines.forge.validate_pptx import validate
    slides = json.loads(FIX.read_text())["slides"]
    out = tmp_path / "deck.pptx"
    r = R.render(slides, str(out))
    assert not r.get("errors"), r.get("errors")
    res = validate(str(out))
    bad = []
    for f in res.get("failures") or []:
        f = f if isinstance(f, dict) else f.__dict__
        if (f.get("rule"), f.get("check")) in GATED:
            bad.append(f"{f.get('rule')} {f.get('check')}: {f.get('message', '')[:160]}")
    assert not bad, "\n".join(bad)
    empty = res.get("stats", {}).get("empty_share_by_slide") or []
    assert empty and max(empty) <= 0.2, empty


def test_the_water_deck_keeps_its_compositions():
    from engines.forge import ringviz
    slides = json.loads(FIX.read_text())["slides"]
    kinds = {}
    for s in slides:
        if s.get("archetype") == "grid":
            parts = ringviz.as_composed([p for p in s["parts"] if isinstance(p, dict)])
            kinds[s["title"][:30]] = [p["type"] for p in parts]
    got = list(kinds.values())
    for kind in ("focus", "breakdown", "area", "duo"):   # the 99% share, the stores on two bases, ocean vs fresh,
        assert [kind] in got, (kind, got)                # drought shares beside what drought cost
    assert ringviz.flow_fits(next(s for s in slides if s.get("archetype") == "executive_summary"))


def test_share_slides_take_the_dot_grid_drawn_with_their_own_numbers(tmp_path):
    """The user: "use the templates". A part-of-whole slide (ocean / fresh, the stores of fresh water) is offered
    the 100-dot template, and the dots show the slide's shares, never the template's 35 / 57 / 79."""
    from engines.forge import library_pick as LP
    slides = json.loads(FIX.read_text())["slides"]
    stores = slides[5]
    kind, units, _side = LP.units_of(stores)
    assert kind == "figures" and [u["share"] for u in units] == [0.68, 0.30, 0.012]
    if not LP.on() or LP.kb.item(next(iter(LP.DATA_GRIDS))) is None:
        pytest.skip("slide library not available")
    lib = LP.choose(stores)
    assert lib and lib["item"] in LP.DATA_GRIDS and lib["shares"] == [0.68, 0.30, 0.012]


def test_a_right_to_left_slide_keeps_the_native_drawing():
    from engines.forge import library_pick as LP
    s = {"archetype": "grid", "title": "ثلاث أولويات للإدارة",
         "parts": [{"type": "chart", "chart": {"kind": "bar", "categories": ["أ", "ب"], "unit": "%",
                                               "series": [{"name": "x", "values": [97, 2.5]}]}}]}
    assert LP.choose(s) is None
