"""Chart styles (workstream L7): every chart kind borrows the closest library style or is native only, a styled chart
keeps the theme's colour roles and reads in the default theme and in a learned company theme, and the chart's
annotations are drawn after (on top of) the styled chart."""
from __future__ import annotations

import re
import sys
import warnings
from pathlib import Path

import pytest
from pptx import Presentation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent))
warnings.filterwarnings("ignore")

from engines.forge import brand as B  # noqa: E402
from engines.forge import chartextra as CX  # noqa: E402
from engines.forge import chartforms as CF  # noqa: E402
from engines.forge import library as L  # noqa: E402
from engines.forge import render as R  # noqa: E402
from engines.forge.component import _ratio, target_theme  # noqa: E402
from test_brand import make_deck, make_logo  # noqa: E402
from test_forge_chartforms import SAMPLE, _render, _slide  # noqa: E402

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
ALL_KINDS = set(CF.CHART_KINDS) | set(CX.EXTRA_KINDS) | set(CF.INTERNAL_KINDS)
FULL = [k for k, (b, m) in L.STYLE_BORROW.items() if m == "full"]
GAP = [k for k, (b, m) in L.STYLE_BORROW.items() if m == "gap"]
NATIVE = [k for k, (b, m) in L.STYLE_BORROW.items() if m == "native"]


@pytest.fixture(autouse=True)
def _default_library(monkeypatch):
    monkeypatch.delenv("MESHPOOL_KB", raising=False)
    monkeypatch.delenv("MESHPOOL_BUILTIN_KB", raising=False)
    monkeypatch.setenv("MH_LIBRARY_THUMBS", "0")


# ------------------------------------------------------------------ the mapping
def test_every_chart_kind_has_a_mapped_style_or_is_native_only():
    assert ALL_KINDS <= set(L.STYLE_BORROW), sorted(ALL_KINDS - set(L.STYLE_BORROW))
    for k, (base, mode) in L.STYLE_BORROW.items():
        assert mode in ("full", "gap", "native")
        if mode == "native":
            assert base is None
        else:
            assert base in L.KIND_SPEC, (k, base)               # it borrows a style type the library really has
            assert L.style_source(k) == (base, mode)
    assert L.style_source("made_up") == (None, "native")
    assert len(FULL) + len(GAP) == 13 and len(NATIVE) == 11


@pytest.mark.parametrize("kind", [k for k in L.STYLE_BORROW if L.STYLE_BORROW[k][1] != "native"])
def test_borrowed_kinds_find_a_preset_in_the_builtin_library(kind):
    base, _ = L.style_source(kind)
    assert L.chart_presets(base, 1), base


def _plain_chart(kind, gap=200, n=2):
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    cd = CategoryChartData()
    cd.categories = ["2023", "2024", "2025"]
    for i in range(n):
        cd.add_series(f"S{i}", (1 + i, 2, 3))
    gf = sl.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, 0, 0, Inches(6), Inches(4), cd)
    gf.chart.plots[0].gap_width = gap
    return sl, gf


def test_native_only_kinds_are_left_alone(monkeypatch):
    monkeypatch.setattr(L, "chart_presets", lambda k, n: [{"gap": 30, "colors": ["scheme:accent1"] * 4}])
    for kind in NATIVE:
        sl, gf = _plain_chart("column")
        assert L.style_chart(sl, gf, kind, 2) is False
        assert gf.chart.plots[0].gap_width == 200


def test_gap_only_kinds_take_the_gap_and_keep_their_colours(monkeypatch):
    monkeypatch.setattr(L, "chart_presets", lambda k, n: [{"gap": 120, "colors": ["scheme:accent3", "scheme:accent4"]}])
    for kind in GAP:
        sl, gf = _plain_chart("column", gap=100)
        assert L.style_chart(sl, gf, kind, 2)
        plot = gf.chart.plots[0]
        assert plot.gap_width == 120
        assert not any(s._element.find(f"{C}spPr") is not None for s in plot.series)      # colours untouched


def test_hundred_percent_stacked_and_area_borrow_their_base_style(monkeypatch):
    asked = []
    monkeypatch.setattr(L, "chart_presets", lambda k, n: asked.append(k) or [])
    for kind, want in (("pct_stacked_column", "stacked_column"), ("pct_stacked_bar", "stacked_bar"),
                       ("area", "stacked_area"), ("pct_stacked_area", "stacked_area"), ("combo", "column"),
                       ("waterfall", "stacked_column"), ("diverging_bar", "column"), ("bar", "column")):
        sl, gf = _plain_chart("column")
        L.style_chart(sl, gf, kind, 2)
        assert asked[-1] == want, kind


def test_histogram_bars_keep_touching(tmp_path):
    c = dict(SAMPLE["histogram"], kind="histogram", unit="x")
    _, prs, _ = _render([_slide(c)], tmp_path)
    gf = next(s for s in prs.slides[0].shapes if getattr(s, "has_chart", False) and s.has_chart)
    assert gf.chart.plots[0].gap_width == 8


# ------------------------------------------------------------------ contrast, default and company theme
def _chart_of(slide):
    return next(s for s in slide.shapes if getattr(s, "has_chart", False) and s.has_chart)


def _fills(gf):
    """Series colour slots in the chart xml, one per series (fill, or line for a line chart); None for a hard colour."""
    out = []
    line = gf.chart._chartSpace.find(f".//{C}lineChart") is not None
    for ser in gf.chart._chartSpace.iter(f"{C}ser"):
        sp = ser.find(f"{C}spPr")
        el = None
        if sp is not None:                                   # a bar or area fill; a line's colour; never the white edge
            el = sp.find(f"{A}ln/{A}solidFill") if line else sp.find(f"{A}solidFill")
        out.append(None if el is None or len(el) == 0 else el[0])
    return out


def _check_styled(prs, kind):
    sl = prs.slides[0]
    gf = _chart_of(sl)
    theme = target_theme(sl)
    page = theme["lt1"]
    slots, hexes = [], []
    for el in _fills(gf):
        if el is None:                                       # no fill written: PowerPoint's own theme accents
            continue
        assert el.tag == f"{A}schemeClr", (kind, "series colour must stay a theme slot")
        v = el.get("val")
        slots.append(v)
        hexes.append(theme.get({"bg1": "lt1", "bg2": "lt2", "tx1": "dk1", "tx2": "dk2"}.get(v, v), "808080"))
    assert slots or kind == "stacked_bar" or kind == "pct_stacked_bar", kind
    assert len(set(slots)) == len(slots), (kind, slots)                     # never the same slot twice
    assert "bg1" not in slots                                              # never the page colour
    for h in hexes:
        assert _ratio(h, page) >= 1.5, (kind, slots, h)
    return slots


STYLED_KINDS = ["stacked_column", "stacked_bar", "pct_stacked_column", "pct_stacked_bar", "line", "stacked_area",
                "pct_stacked_area"]


@pytest.mark.parametrize("kind", STYLED_KINDS)
def test_styled_chart_keeps_theme_roles_and_reads_in_the_default_theme(kind, tmp_path):
    c = dict(SAMPLE[kind], kind=kind, unit="$m")
    r, prs, _ = _render([_slide(c)], tmp_path)
    assert not [e for e in r["errors"] if "malformed" in e]
    _check_styled(prs, kind)


@pytest.fixture()
def company(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    logo = make_logo(tmp_path / "logo.png")
    deck = make_deck(tmp_path / "wide.pptx", logo)
    return B.save(B.learn([deck]), activate=True)


@pytest.mark.parametrize("kind", STYLED_KINDS)
def test_styled_chart_keeps_theme_roles_and_reads_in_a_learned_company_theme(kind, company, tmp_path):
    from engines.forge.engine import brand_from
    look, prof = brand_from("A deck on the market")
    assert prof and B.check_roles(prof["colors"]) == []                   # the learned roles read on white
    c = dict(SAMPLE[kind], kind=kind, unit="$m")
    out = tmp_path / "co.pptx"
    R.render([_slide(c)], str(out), **look)
    prs = Presentation(str(out))
    theme = target_theme(prs.slides[0])
    assert theme["accent1"] == "00594F"                                    # the company's green is the theme's accent
    _check_styled(prs, kind)


# ------------------------------------------------------------------ annotations stay on top
ANNOTATED = {
    "column": {"deltas": [{"from": "2022", "to": "2027"}]},
    "bar": {"deltas": [{"from": "North", "to": "East"}]},
    "stacked_column": {"cagr": {"style": "arrow"}, "deltas": [{"from": "2026", "to": "2027"}]},
    "stacked_bar": {"deltas": [{"from": "A", "to": "C"}]},
    "pct_stacked_column": {"deltas": [{"from": "2026", "to": "2027"}]},
    "pct_stacked_bar": {"deltas": [{"from": "A", "to": "C"}]},
    "line": {"cagr": {"style": "arrow"}},
    "waterfall": {"delta": {"from": "Start", "to": "End"}},
}
ANNOTATION_NAME = re.compile(r"^ov_(Cagr|Delta|Level|Value|Bracket|StackTotal)")


@pytest.mark.parametrize("kind", sorted(ANNOTATED))
def test_annotations_come_after_the_styled_chart_in_z_order(kind, tmp_path):
    c = dict(SAMPLE[kind], kind=kind, unit="$m", **ANNOTATED[kind])
    r, prs, _ = _render([_slide(c)], tmp_path)
    shapes = list(prs.slides[0].shapes)
    frames = [i for i, s in enumerate(shapes) if getattr(s, "has_chart", False) and s.has_chart]
    notes = [i for i, s in enumerate(shapes) if ANNOTATION_NAME.match(s.name)]
    assert len(frames) == 1 and notes, (kind, frames, [s.name for s in shapes])
    assert min(notes) > frames[0], (kind, frames, notes)                    # every annotation is drawn over the chart
    assert shapes.index(shapes[frames[0]]) == frames[0]


def test_auto_annotations_also_land_on_top(tmp_path):
    from engines.forge import chart_auto as CA
    c = CA.auto_annotate({"kind": "column", "unit": "x", "categories": ["Falcon", "Alpha", "Beta", "Gamma", "Delta"],
                          "series": [{"name": "Multiple", "values": [12.0, 9.0, 10.0, 11.0, 10.0]}]},
                         {"title": "Falcon trades above the peer average", "takeaway": "Falcon is above the average"})
    _, prs, _ = _render([_slide(c)], tmp_path)
    shapes = list(prs.slides[0].shapes)
    fi = next(i for i, s in enumerate(shapes) if getattr(s, "has_chart", False) and s.has_chart)
    notes = [i for i, s in enumerate(shapes) if ANNOTATION_NAME.match(s.name)]
    assert notes and min(notes) > fi


def test_two_horizontal_bars_are_not_slivers_under_a_column_preset(tmp_path, monkeypatch):
    """0.0.50: a two-bar comparison (7% then 20%, +13 pp) borrowed a column preset's 300% gap and drew 0.15in slivers
    with an inch of air between them (the user's Vietnam coffee slide)."""
    monkeypatch.setattr(L, "chart_presets", lambda k, n: [{"gap": 300, "colors": ["scheme:accent1"] * 4}])
    a, b = "Share of world exports thirty years ago, all origins", "Share of world exports in the last full decade"
    c = {"kind": "bar", "categories": [a, b], "unit": "%",
         "series": [{"name": "Share", "values": [7, 20]}], "deltas": [{"from": a, "to": b}]}
    _, prs, _ = _render([_slide(c)], tmp_path)
    gf = next(s for s in prs.slides[0].shapes if getattr(s, "has_chart", False) and s.has_chart)
    gap = gf.chart.plots[0].gap_width
    slot = gf.height / 914400 * 0.85 / 2
    assert gap <= 130 and slot / (1 + gap / 100) >= 0.25          # bars about 0.3in thick or more


def test_a_few_short_annotated_bars_stand_up_and_fill_their_panel(tmp_path):
    """0.0.50: the +13 pp chart was drawn as two flat bars 1.7in tall at the top of a 4.5in panel, the rest empty
    (the user's Vietnam coffee slide). A few short bars stand up as columns, full height, as the layout assumes."""
    c = {"kind": "bar", "categories": ["Thirty years ago", "Last decade"], "unit": "%",
         "series": [{"name": "Share", "values": [7, 20]}], "deltas": [{"from": "Thirty years ago", "to": "Last decade"}]}
    _, prs, _ = _render([_slide(c)], tmp_path)
    gf = next(s for s in prs.slides[0].shapes if getattr(s, "has_chart", False) and s.has_chart)
    assert "COLUMN" in str(gf.chart.chart_type) and gf.height / 914400 > 2.5
