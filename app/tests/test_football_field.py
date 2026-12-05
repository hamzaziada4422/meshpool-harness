"""A football field must draw bars and print each figure once; the checker says so plainly when it does not.

Repro: a live banker deck gave every method the same low and high, so the Range series was all zero (no bars) and
every figure was printed twice (as the low label and as the high label)."""
from __future__ import annotations

import sys
from pathlib import Path

from pptx import Presentation
from pptx.chart.data import CategoryChartData

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))

from engines.forge import render as R  # noqa: E402
from engines.forge.validate_pptx import load_rules, validate  # noqa: E402


def _slide(lows, highs, cats=("Low comp 8.5x", "Median comp 9.2x", "High comp 10.1x")):
    return {"archetype": "football_field", "id": "s", "node": "1", "title": "Peer multiples put enterprise value at $816m to $970m",
            "title_prov": ["F1"], "takeaway": {"text": "The peer range is tight", "prov": ["F1"]}, "source": "Source: company accounts",
            "chart": {"kind": "range", "unit": "$m", "decimals": 0, "categories": list(cats), "prov": ["F1"],
                      "series": [{"name": "Low", "values": list(lows)}, {"name": "High", "values": list(highs)}]}}


def _build(tmp_path, slide):
    out = tmp_path / "ff.pptx"
    R.render([slide], str(out))
    return out


def _range_charts(path):
    return [sh.chart for sl in Presentation(str(path)).slides for sh in sl.shapes if getattr(sh, "has_chart", False)
            and any(s.name == "Range" for s in sh.chart.plots[0].series)]


def test_all_equal_lows_and_highs_are_named_as_a_problem():
    msg = " ".join(R.range_problems(_slide([816, 883, 970], [816, 883, 970])["chart"]))
    assert "same low and high" in msg


def test_all_equal_lows_and_highs_never_draw_an_empty_football_field(tmp_path):
    out = _build(tmp_path, _slide([816, 883, 970], [816, 883, 970]))
    for ch in _range_charts(out):
        assert any(next(s for s in ch.plots[0].series if s.name == "Range").values)


def test_a_point_estimate_among_ranges_is_a_thin_bar_with_one_label(tmp_path):
    out = _build(tmp_path, _slide([800, 883, 900], [950, 883, 1000]))
    charts = _range_charts(out)
    assert charts
    rng = next(s for s in charts[0].plots[0].series if s.name == "Range")
    assert all(v > 0 for v in rng.values)
    names = [sh.name for sl in Presentation(str(out)).slides for sh in sl.shapes]
    assert sum(1 for n in names if "RangeLow" in n) == 2 and sum(1 for n in names if "RangeHigh" in n) == 3


def test_validator_says_plainly_when_the_football_field_bars_are_empty(tmp_path):
    out = _build(tmp_path, _slide([800, 850, 900], [950, 1000, 1050]))
    prs = Presentation(str(out))
    for sl in prs.slides:
        for sh in sl.shapes:
            if getattr(sh, "has_chart", False):
                cd = CategoryChartData()
                cd.categories = list(sh.chart.plots[0].categories)
                cd.add_series("Low", [800, 850, 900])
                cd.add_series("Range", [0, 0, 0])
                sh.chart.replace_data(cd)
    bad = tmp_path / "empty.pptx"
    prs.save(str(bad))
    res = validate(str(bad), load_rules(None), render=False)
    msgs = " ".join(f["message"] for f in res.get("failures", []) if f.get("check") == "football_field_empty")
    assert "the football field bars are empty" in msgs


def test_validator_flags_a_figure_printed_as_both_low_and_high(tmp_path):
    out = _build(tmp_path, _slide([800, 850, 900], [950, 1000, 1050]))
    prs = Presentation(str(out))
    for sl in prs.slides:
        for sh in sl.shapes:
            if sh.name.startswith("ov_RangeHigh") and sh.has_text_frame:
                low = next(x for x in sl.shapes if x.name == "ov_RangeLow" + sh.name.removeprefix("ov_RangeHigh"))
                sh.text_frame.paragraphs[0].runs[0].text = low.text_frame.text
    bad = tmp_path / "twice.pptx"
    prs.save(str(bad))
    res = validate(str(bad), load_rules(None), render=False)
    assert any(f.get("check") == "football_field_labels_twice" for f in res.get("failures", []))
