"""0.0.52: no reply of the model can end a build. The first real build of the water cycle deck stopped after ten minutes
because one chart was written "series": [1, {...}]: the check that reads the figures took the 1 for a series."""
import copy
import json
import random

import pytest

from engines.forge import build as B
from engines.forge import common as C
from engines.forge import consistency as K
from engines.forge import engine as E
from engines.forge import quantifiers as QT
from engines.forge import render as RN
from engines.forge import sizing as SZ
from engines.forge import synthesis as SY
from engines.forge.shape import settle
from meshpool_harness import checkpoint as CP

SLIDES = [
    {"archetype": "bar_takeaway", "node": "2", "section": "The cycle", "title": "Oceans supply 86% of evaporation", "subtitle": "Share, %",
     "chart": {"kind": "bar", "categories": ["Oceans", "Land"], "series": [{"name": "Share", "values": [86, 14]}], "unit": "%",
               "highlight_categories": ["Oceans"], "callout": {"text": "Oceans lead", "category": "Oceans"}},
     "takeaway": {"text": "**Oceans** drive the cycle"}, "bullets": [{"text": "86% rises from the sea", "prov": ["F1"]}, "14% from land"],
     "calcs": [{"label": "Ratio", "formula": "86/14", "value": 6.1, "from": ["F1"]}], "title_prov": ["F1"],
     "source": {"text": "Source: USGS", "prov": ["F1"]}, "footnotes": ["Long-run average."]},
    {"archetype": "cycle", "node": "3", "title": "Four stages repeat", "steps": [
        {"title": "Evaporation", "text": "Heat lifts water."}, {"title": "Condensation", "text": "Vapour cools."},
        {"title": "Precipitation", "text": "Drops fall."}, {"title": "Collection", "text": "Rivers fill."}],
     "takeaway": {"text": "No water is lost"}, "bullets": [{"text": "It takes nine days"}]},
    {"archetype": "table_focus", "node": "4", "title": "Most water is salt", "table": {"columns": ["Store", "Share"],
     "rows": [["Ocean", "97%"], ["Ice", "2%"], ["Fresh", "1%"]], "highlight_rows": [2]}, "takeaway": {"text": "1% is usable"},
     "bullets": [{"text": "Ice holds 2%"}]},
    {"archetype": "grid", "node": "5", "title": "Two pressures", "layout": "two_col", "parts": [
        {"type": "text", "heading": "Demand", "bullets": ["Up 1% a year"]},
        {"type": "chart", "chart": {"kind": "column", "categories": ["2020", "2030"], "series": [{"name": "Use", "values": [4, 5]}]}}]},
    {"archetype": "challenge_matrix", "node": "6", "title": "Three risks", "columns": ["Risk", "Today", "Later"], "rows": [
        {"icon": "risk", "label": "**Drought**", "cells": [{"lead": "Rising", "bullets": ["5 basins"]}, {"lead": "Worse", "bullets": ["9 basins"]}]}]},
    {"archetype": "closing", "node": "7", "title": "Remember three things", "steps": [
        {"action": "Know the stages", "detail": "Four of them", "milestones": ["Learn"], "prov": ["F1"]}]},
]
FACTS = [{"id": f"F{i}", "text": f"fact {i}", "value": i * 3.5, "unit": "%"} for i in range(1, 9)]
JUNK = [None, 0, 1, -3.5, True, "", "x", "12%", [], {}, [None], [1, 2], ["a", "b"], [[1], [2]], {"text": "t"},
        [{"text": "a"}, 3, None], "word " * 200, [{}], {"a": {"b": [1]}}, 1e18, float("nan")]


def _spots(x):
    got = []
    for k, v in (x.items() if isinstance(x, dict) else enumerate(x) if isinstance(x, list) else ()):
        got.append((x, k))
        got += _spots(v)
    return got


def _damaged(s, rnd):
    s = copy.deepcopy(s)
    for _ in range(rnd.choice((1, 1, 2, 3))):
        c, k = rnd.choice(_spots(s))
        how = rnd.random()
        if how < .7:
            c[k] = copy.deepcopy(rnd.choice(JUNK))
        elif how < .85 and isinstance(c, dict):
            c.pop(k)
        elif how < .85:
            c.insert(k, copy.deepcopy(rnd.choice(JUNK)))
        else:
            c[k] = [c[k]]
        if not _spots(s):
            break
    return s


def _checks():
    rules = B.load_rules()
    one = [B.date_checks, B.tracker_checks, B.repeat_checks, B.restated_figures, B.lone_exhibits, B.chart_checks, B.arith_checks,
           B.multiple_checks, B.table_multiple_checks, B.tile_checks, B.table_checks, B.tie_checks, B.prose_checks,
           B.variety_checks, B._consistency_text, K.check, SY.deck_checks, SZ.slide_checks, QT.slide_checks, QT.arith_slide_checks]
    return one + [lambda s: B.number_checks(s, FACTS, rules), lambda s: B.fill_checks(s, "read", FACTS),
                  lambda s: B.range_checks(s, FACTS), lambda s: B.chart_fact_checks(s, FACTS, rules),
                  lambda s: B.verify_calcs(s, FACTS, rules)]


def test_the_chart_that_ended_the_water_cycle_build():
    ch = {"kind": "line", "categories": ["a", "b"], "series": [1, {"name": "Trend", "values": [41.5, 25.3]}]}
    s = B._settled({"title": "t", "chart": ch})
    assert s["chart"]["series"] == [{"name": "Trend", "values": [41.5, 25.3]}]
    B._consistency_text([dict(s, chart=ch)])                    # and the reader takes the raw one too


def test_a_reply_in_shape_is_left_alone():
    for s in SLIDES:
        assert settle(s) == s and json.dumps(settle(s)) == json.dumps(s)


@pytest.mark.parametrize("given,want", [
    ([1, 2], [{"name": "", "values": [1, 2]}]),
    ({"name": "x", "values": [1, 2]}, [{"name": "x", "values": [1, 2]}]),
    ({"Low": [1, 2], "High": [3, 4]}, [{"name": "Low", "values": [1, 2]}, {"name": "High", "values": [3, 4]}]),
])
def test_a_series_written_another_way_keeps_its_figures(given, want):
    assert settle({"categories": ["a", "b"], "series": given})["series"] == want


@pytest.mark.parametrize("seed", range(4))
def test_every_check_takes_damaged_slides(seed):
    rnd, checks = random.Random(seed), _checks()
    for _ in range(120):
        slides = [x for x in (B._settled(_damaged(rnd.choice(SLIDES), rnd)) for _ in range(3)) if isinstance(x, dict)]
        for f in checks:
            f(copy.deepcopy(slides))                            # CHECKS_RAISE is on in tests: an error fails here


@pytest.mark.parametrize("seed", range(3))
def test_the_drawing_takes_damaged_slides_and_none_is_blank(seed, tmp_path):
    from pptx import Presentation
    rnd = random.Random(100 + seed)
    slides = [_damaged(s, rnd) for s in SLIDES * 2]
    RN.render(slides, str(tmp_path / "d.pptx"), carry=False, density="balanced", notes=True)
    prs = Presentation(str(tmp_path / "d.pptx"))
    assert len(prs.slides) == len(slides)
    for i, sl in enumerate(prs.slides, 1):
        assert [sh for sh in sl.shapes if sh.has_text_frame and sh.text_frame.text.strip()], f"slide {i} is blank"


def test_a_check_that_breaks_is_skipped_in_the_app(monkeypatch, capsys):
    monkeypatch.setattr(C, "CHECKS_RAISE", False)
    assert B.prose_checks([{"title": "x"}, 7]) == {} and "CHECK prose_checks: skipped" in capsys.readouterr().err


def test_a_build_that_breaks_goes_on_from_its_journal(tmp_path, monkeypatch):
    monkeypatch.delenv("MH_RESUME", raising=False)
    cp, seen = CP.Checkpoint(tmp_path), []
    for s in ("intent", "storyline", "call:a:1", "slide:01", "slide:02", "call:b:1", "clarity", "call:c:1", "call:d:1"):
        cp.put(s, {})

    def run():
        import os
        seen.append((os.environ.get("MH_RESUME"), CP.Checkpoint(tmp_path, read=True).steps()))
        if len(seen) < 3:
            raise TypeError("unhashable type: 'list'")
        return {"pptx": "deck.pptx"}
    assert E._steady(run, str(tmp_path)) == {"pptx": "deck.pptx"}
    assert seen[0][0] is None and seen[1] == ("1", ["intent", "storyline", "call:a:1", "slide:01", "slide:02"])
    assert seen[2] == ("1", ["intent", "storyline"])            # and then nothing written since the plan
    import os
    assert "MH_RESUME" not in os.environ


def test_a_build_that_always_breaks_still_says_why(tmp_path):
    CP.Checkpoint(tmp_path).put("intent", {})
    with pytest.raises(TypeError):
        E._steady(lambda: (_ for _ in ()).throw(TypeError("x")), str(tmp_path))


def test_a_visual_that_is_a_list_is_a_word_for_the_storyline_check():
    """0.0.52: 'list' object has no attribute 'strip' ended a build at its storyline."""
    slides = [{"archetype": "grid", "title": f"T{i}", "visual": v, "dashes": d} for i, (v, d) in enumerate(
        [(["bar chart"], None), ({"text": "roadmap"}, "one"), (3, [1, None]), ("table", {"text": "x"}), (None, [["a"], "b"])])]
    got = B._settled({"slides": slides})["slides"]
    assert [x.get("visual") for x in got] == ["bar chart", "roadmap", "3", "table", None]
    B.story_variety(got, "should we?")


def test_values_that_have_two_right_shapes_keep_the_one_they_have():
    good = {"rows": [{"from": {"text": "old"}, "to": {"text": "new", "value": "98%", "prov": ["F1"]}}], "center": 352,
            "deltas": [{"series": "Snowfall loss", "text": "-43%"}], "value": 3.5, "date": "2026"}
    assert B._settled(copy.deepcopy(good)) == good
