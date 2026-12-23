"""Charts that explain: annotations the engine adds from the data and the takeaway, the extra chart kinds, the catalogue."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from pptx import Presentation

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))

from engines.forge import chart_auto as CA  # noqa: E402
from engines.forge import chartextra as CX  # noqa: E402
from engines.forge.render import render  # noqa: E402


def col(cats, vals, **kw):
    return {"kind": kw.pop("kind", "column"), "unit": kw.pop("unit", "$m"), "categories": cats,
            "series": [{"name": "Revenue", "values": vals}], **kw}


def test_two_series_over_years_gets_a_cagr_arrow():
    c = {"kind": "column", "unit": "$m", "categories": ["2021", "2022", "2023", "2024", "2025"],
         "series": [{"name": "Revenue", "values": [100, 110, 125, 140, 160]}, {"name": "Cost", "values": [80, 85, 90, 95, 100]}]}
    out = CA.auto_annotate(c, {"title": "Revenue grew"})
    assert out["cagr"]["from"] == "2021" and out["cagr"]["to"] == "2025" and out["cagr"]["series"] == "Revenue"
    assert "cagr" not in c                                  # the input is untouched


def test_explicit_keys_are_never_overridden_and_auto_false_opts_out():
    c = {"kind": "column", "unit": "$m", "categories": ["2021", "2022", "2023"],
         "series": [{"name": "A", "values": [10, 12, 15]}, {"name": "B", "values": [5, 6, 7]}], "cagr": False}
    assert CA.auto_annotate(c, {})["cagr"] is False
    c2 = dict(c, auto=False)
    c2.pop("cagr")
    assert "cagr" not in CA.auto_annotate(c2, {})


def test_named_category_is_highlighted_and_the_stated_average_drawn():
    c = col(["Falcon", "Alpha", "Beta", "Gamma", "Delta"], [12.0, 9.0, 10.0, 11.0, 10.0], unit="x")
    out = CA.auto_annotate(c, {"title": "Falcon trades above the peer average of 10.6x"})
    assert out["highlight_categories"] == ["Falcon"]
    assert out["value_line"] == {"value": 10.6, "label": "Peer average 10.6x"}      # the slide's figure and words
    assert "value_line" not in CA.auto_annotate(c, {"title": "Falcon trades above the peer average"})   # none stated


def test_two_bars_compared_get_a_difference_arrow():
    out = CA.auto_annotate(col(["2024", "2025"], [100, 130]), {"title": "Revenue up versus last year"})
    assert out["delta"] == {"from": "2024", "to": "2025"}


def test_waterfall_biggest_step_is_highlighted():
    c = col(["Start", "Price", "Volume", "Cost", "End"], [100, 10, 30, -15, 125], kind="waterfall")
    assert CA.auto_annotate(c, {})["highlight_categories"] == ["Volume"]


def test_other_kinds_are_left_alone():
    c = {"kind": "pie", "unit": "%", "categories": ["A", "B", "C"], "series": [{"name": "s", "values": [50, 30, 20]}]}
    assert CA.auto_annotate(c, {"title": "A is the largest"}) is c


def _build(tmp_path, slide):
    slide = dict(slide, chart=dict(slide["chart"], prov=["F1"]), source="Source: company accounts", title_prov=["F1"])
    out = tmp_path / "d.pptx"
    render([slide], str(out))
    return list(Presentation(str(out)).slides[0].shapes)


def test_callout_is_drawn_and_stays_clear_of_the_title(tmp_path):
    s = {"archetype": "column_trend", "id": "s", "node": "1", "title": "Revenue grew steadily to $160m", "takeaway": {"text": "Growth is broad based", "prov": ["F1"]},
         "chart": {"kind": "column", "unit": "$m", "categories": ["2021", "2022", "2023", "2024", "2025"],
                   "series": [{"name": "Revenue", "values": [100, 110, 125, 140, 160]}],
                   "callout": {"text": "Strongest year on record", "category": "2025"}}}
    shapes = _build(tmp_path, s)
    call = [sh for sh in shapes if sh.name.startswith("ov_Callout")]
    assert call, [sh.name for sh in shapes]
    title = next(sh for sh in shapes if sh.is_placeholder and sh.has_text_frame and "Revenue grew" in sh.text_frame.text)
    for sh in call:
        apart = (sh.left >= title.left + title.width or sh.left + sh.width <= title.left or
                 sh.top >= title.top + title.height or sh.top + sh.height <= title.top)
        assert apart


def test_extra_kinds_have_problems_messages():
    assert CX.problems({"kind": "histogram", "values": [1, 2]})                     # too few raw values
    assert CX.problems({"kind": "box_summary", "categories": ["A"]})                # no five-number summary
    assert not CX.problems({"kind": "diverging_bar", "categories": ["A", "B", "C"],
                            "series": [{"name": "s", "values": [1, -2, 3]}]})


EXTRA = {
    "diverging_bar": {"categories": ["A", "B", "C", "D"], "series": [{"name": "vs plan", "values": [4, -2, 6, -5]}]},
    "histogram": {"values": [8, 9, 9.5, 10, 10, 10.5, 11, 11, 11.5, 12, 12.5, 13, 9, 10.2, 10.8, 14]},
    "dot_plot": {"categories": ["A", "B", "C", "D"], "series": [{"name": "Us", "values": [4, 8, 6, 9]},
                                                            {"name": "Peers", "values": [5, 6, 7, 8]}]},
    "box_summary": {"categories": ["A", "B"], "stats": [{"min": 1, "q1": 2, "median": 3, "q3": 5, "max": 8},
                                                       {"min": 2, "q1": 3, "median": 4, "q3": 6, "max": 9}]},
}


@pytest.mark.parametrize("kind", list(EXTRA))
def test_extra_kinds_render(tmp_path, kind):
    s = {"archetype": "column_trend", "id": "s", "node": "1", "title": f"A {kind} chart", "chart": {"kind": kind, "unit": "x", **EXTRA[kind]}}
    shapes = _build(tmp_path, s)
    native = [sh for sh in shapes if getattr(sh, "has_chart", False)]
    if kind in CX.NATIVE_EXTRA:
        assert native
    else:
        assert not native and any(sh.name.startswith("ov_") for sh in shapes)


def test_catalogue_lists_every_kind_with_its_shape():
    cat = CA.chart_catalogue()
    kinds = {e["kind"] for e in cat}
    assert set(CX.EXTRA_KINDS) <= kinds and {"column", "bar", "waterfall", "line", "pie"} <= kinds
    for e in cat:
        assert e["needs"] and isinstance(e["annotations"], list) and e["message"]
        assert set(e["annotations"]) <= set(CA.ANNOTATIONS)
    assert next(e for e in cat if e["kind"] == "histogram")["needs"] == ["raw_values"]
