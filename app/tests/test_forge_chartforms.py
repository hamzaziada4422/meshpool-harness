"""Chart forms draw as themselves (never a clustered column in place of a 100% stacked, pie, doughnut, Mekko,
tornado, combo, area or scatter), and the think-cell annotation grammar works on every bar and column form with
numbers computed from the data that the derived-number check (P14) accepts."""
import json
import sys
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore")

import pytest  # noqa: E402
from pptx import Presentation  # noqa: E402

from engines.forge import render as R  # noqa: E402
from engines.forge import validate_pptx as V  # noqa: E402
from engines.forge import visual_check as VC  # noqa: E402

YRS = ["2022", "2023", "2024", "2025", "2026", "2027"]
EMEA = [32.0, 33.5, 34.2, 36.3, 37.1, 35.2]
AMER = [8.0, 8.2, 10.9, 16.7, 13.8, 25.1]
SCHEMA = json.loads((Path(R.__file__).parent / "schemas" / "slide.schema.json").read_text())
C_NS = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"


def _slide(chart, arch="column_trend", **kw):
    s = {"archetype": arch, "id": "s", "node": "1", "title": "Revenue grew in every year since 2022",
         "chart": dict(chart, prov=["F1"]), "takeaway": {"text": "Growth held", "prov": ["F1"]},
         "bullets": [{"text": "Price rose", "prov": ["F1"]}, {"text": "Volume rose", "prov": ["F1"]}],
         "source": "Source: company accounts", "title_prov": ["F1"]}
    s.update(kw)
    return s


def _render(slides, tmp_path, name="d.pptx"):
    out = tmp_path / name
    r = R.render(slides, str(out))
    return r, Presentation(str(out)), out


def _xml(gf) -> str:
    return gf.chart._chartSpace.xml


SAMPLE = {
    "bar": {"categories": ["North", "South", "East"], "series": [{"name": "Sales", "values": [3, 5, 4]}]},
    "column": {"categories": YRS, "series": [{"name": "Sales", "values": EMEA}]},
    "stacked_column": {"categories": YRS, "series": [{"name": "EMEA", "values": EMEA},
                                                     {"name": "Americas", "values": AMER}]},
    "stacked_bar": {"categories": ["A", "B", "C"], "series": [{"name": "x", "values": [1, 2, 3]},
                                                            {"name": "y", "values": [2, 2, 2]}]},
    "pct_stacked_column": {"categories": YRS, "series": [{"name": "EMEA", "values": EMEA},
                                                         {"name": "Americas", "values": AMER}]},
    "pct_stacked_bar": {"categories": ["A", "B", "C"], "series": [{"name": "x", "values": [1, 2, 3]},
                                                                {"name": "y", "values": [2, 2, 2]}]},
    "line": {"categories": YRS, "series": [{"name": "Sales", "values": EMEA}]},
    "area": {"categories": YRS, "series": [{"name": "Sales", "values": EMEA}]},
    "stacked_area": {"categories": YRS, "series": [{"name": "EMEA", "values": EMEA},
                                                   {"name": "Americas", "values": AMER}]},
    "pct_stacked_area": {"categories": YRS, "series": [{"name": "EMEA", "values": EMEA},
                                                       {"name": "Americas", "values": AMER}]},
    "combo": {"categories": YRS, "series": [{"name": "Revenue", "values": EMEA},
                                            {"name": "Margin", "kind": "line", "unit": "%",
                                             "values": [18, 19, 21, 20, 19, 22]}]},
    "waterfall": {"categories": ["Start", "Price", "Cost", "End"], "series": [{"name": "EBIT", "values": [10, 3, -2,
                                                                                                         11]}]},
    "marimekko": {"categories": ["Asia", "America", "Europe"],
                  "series": [{"name": "P1", "values": [27, 32, 20]}, {"name": "P2", "values": [37, 42, 24]}]},
    "scatter": {"categories": ["A", "B", "C", "D"], "x": [1, 4, 6, 9],
                "series": [{"name": "Return", "values": [3, 8, 5, 9]}]},
    "bubble": {"points": [{"x": 2, "y": 10, "size": 3, "label": "A"}, {"x": 8, "y": 30, "size": 5, "label": "B"},
                          {"x": 6, "y": 15, "size": 2, "label": "C"}], "x_range": [0, 10], "y_range": [0, 40]},
    "tornado": {"categories": ["Price", "Volume", "Mix"], "series": [{"name": "Low", "values": [-8, -5, -2]},
                                                                    {"name": "High", "values": [7, 4, 3]}]},
    "pie": {"categories": ["A", "B", "C"], "series": [{"name": "Share", "values": [50, 30, 20]}]},
    "doughnut": {"categories": ["A", "B", "C"], "series": [{"name": "Share", "values": [50, 30, 20]}]},
    "diverging_bar": {"categories": ["A", "B", "C", "D"], "series": [{"name": "vs plan", "values": [4, -2, 6, -5]}]},
    "histogram": {"values": [8, 9, 9.5, 10, 10, 10.5, 11, 11, 11.5, 12, 12.5, 13, 9, 10.2, 10.8, 14]},
    "dot_plot": {"categories": ["A", "B", "C", "D"], "series": [{"name": "Us", "values": [4, 8, 6, 9]},
                                                            {"name": "Peers", "values": [5, 6, 7, 8]}]},
    "box_summary": {"categories": ["A", "B"], "stats": [{"min": 1, "q1": 2, "median": 3, "q3": 5, "max": 8},
                                                       {"min": 2, "q1": 3, "median": 4, "q3": 6, "max": 9}]},
    "range": {"categories": ["DCF", "Comparables", "Precedents"], "series": [{"name": "Low", "values": [17, 16, 19]},
                                                                             {"name": "High", "values": [23, 21, 25]}]},
}
NATIVE_TAG = {"bar": "barChart", "column": "barChart", "stacked_column": "barChart", "stacked_bar": "barChart",
              "pct_stacked_column": "barChart", "pct_stacked_bar": "barChart", "line": "lineChart",
              "area": "areaChart", "stacked_area": "areaChart", "pct_stacked_area": "areaChart",
              "combo": "barChart", "waterfall": "barChart", "scatter": "scatterChart", "bubble": "bubbleChart", "tornado": "barChart",
              "pie": "pieChart", "doughnut": "doughnutChart", "diverging_bar": "barChart", "histogram": "barChart",
              "range": "barChart"}
GROUPING = {"stacked_column": "stacked", "stacked_bar": "stacked", "pct_stacked_column": "percentStacked",
            "pct_stacked_bar": "percentStacked", "stacked_area": "stacked", "pct_stacked_area": "percentStacked",
            "column": "clustered", "bar": "clustered"}


@pytest.mark.parametrize("kind", SCHEMA["$defs"]["chart"]["properties"]["kind"]["enum"])
def test_every_schema_kind_draws_as_itself_or_is_a_clear_content_error(kind, tmp_path):
    data = SAMPLE.get(kind)
    c = dict(data or {"categories": ["A", "B", "C"], "series": [{"name": "x", "values": [1, 2, 3]}]}, kind=kind,
             unit="$m")
    s = _slide(c, arch="football_field" if kind == "range" else "column_trend")
    errs = R.schema_errors(s)
    if data is None:                                      # gantt, harvey balls, 2x2: diagrams, said so
        assert errs and any("not a chart kind" in e for e in errs), errs
        with pytest.raises(ValueError):
            R._chart(R.Ctx({}), Presentation().slides.add_slide(Presentation().slide_layouts[6]), 1, c, 0, 0, 8, 5)
        return
    assert errs == [], errs
    r, prs, _ = _render([s], tmp_path)
    assert not [e for e in r["errors"] if "malformed" in e], r["errors"]
    sl = prs.slides[0]
    charts = [sh for sh in sl.shapes if getattr(sh, "has_chart", False) and sh.has_chart]
    if kind == "marimekko":                               # native shapes, column widths from the totals
        segs = [sh for sh in sl.shapes if sh.name.startswith("ov_MekkoSeg")]
        assert len(segs) == 6 and not charts
        w_asia = next(sh for sh in segs if sh.name == "ov_MekkoSeg1_1").width
        w_eur = next(sh for sh in segs if sh.name == "ov_MekkoSeg3_1").width
        assert abs(w_asia / w_eur - (27 + 37) / (20 + 24)) < 0.02
        return
    if kind in ("dot_plot", "box_summary"):               # drawn shapes on a shared axis, no chart object
        prefix = "ov_Dot" if kind == "dot_plot" else "ov_Box"
        assert not charts and any(sh.name.startswith(prefix) for sh in sl.shapes), kind
        return
    xml = _xml(charts[0])
    assert f"<c:{NATIVE_TAG[kind]}>" in xml, kind
    if kind in GROUPING:
        assert f'<c:grouping val="{GROUPING[kind]}"/>' in xml, kind
    if kind == "combo":
        assert "<c:barChart>" in xml and "<c:lineChart>" in xml and 'c:crosses val="max"' in xml
    if kind == "tornado":
        assert len(charts) == 2                           # mirrored halves on one scale
        assert {ch.chart.value_axis.maximum_scale for ch in charts} == {charts[0].chart.value_axis.maximum_scale}
    if kind == "doughnut":
        assert '<c:holeSize val="65"/>' in xml


def test_unknown_kind_names_the_supported_kinds():
    errs = R.chart_problems({"kind": "radar", "categories": ["A", "B", "C"], "unit": "",
                             "series": [{"name": "x", "values": [1, 2, 3]}]})
    assert errs and "use one of" in errs[0] and "pct_stacked_column" in errs[0]


def test_pie_and_doughnut_limits_are_content_errors():
    six = {"kind": "doughnut", "unit": "%", "categories": list("ABCDEFG"),
           "series": [{"name": "s", "values": [1, 2, 3, 4, 5, 6, 7]}]}
    assert any("2 to 6 slices" in e for e in R.chart_problems(six))
    two = {"kind": "pie", "unit": "%", "categories": ["A", "B"], "series": [{"name": "s", "values": [1, 2]},
                                                                           {"name": "t", "values": [1, 2]}]}
    assert any("exactly one series" in e for e in R.chart_problems(two))


def test_layouts_donut_and_pie_slots_draw_their_form(tmp_path):
    chart = {"kind": "column", "categories": ["A", "B", "C"], "series": [{"name": "Share", "values": [46, 32, 22]}],
             "unit": "%"}
    for lid, tag in (("12ed48", "doughnutChart"), ("a31663", "pieChart")):
        s = {"archetype": "layout", "id": "s", "node": "1", "title": "One slice is almost half of the total",
             "layout": lid, "slots": {"1": chart, "2": "46%", "3": "Online", "4": "32%", "5": "Retail"},
             "source": "Source: survey"}
        r, prs, _ = _render([s], tmp_path, f"{lid}.pptx")
        charts = [sh for sh in prs.slides[0].shapes if getattr(sh, "has_chart", False) and sh.has_chart]
        assert charts and f"<c:{tag}>" in _xml(charts[0]), lid
        assert "<c:barChart>" not in _xml(charts[0])
        if lid == "12ed48":                                # slices in the colours of the layout's legend swatches
            from pptx.enum.dml import MSO_THEME_COLOR as TC
            pts = charts[0].chart.plots[0].series[0].points
            assert [pts[j].format.fill.fore_color.theme_color for j in range(3)] == [TC.ACCENT_1, TC.ACCENT_5,
                                                                                    TC.TEXT_1]


def test_bubble_ticks_are_round_numbers_lying_flat(tmp_path):
    s = _slide(dict(SAMPLE["bubble"], kind="bubble", x_range=[0, 115], y_range=[-3, 20]), "bar_takeaway")
    r, prs, _ = _render([s], tmp_path)
    gf = next(sh for sh in prs.slides[0].shapes if getattr(sh, "has_chart", False) and sh.has_chart)
    xml = _xml(gf)
    assert "16.428" not in xml
    for ax in (gf.chart.category_axis, gf.chart.value_axis):
        assert ax.major_unit in (1, 2, 2.5, 5, 10, 20, 25, 50)
        assert not ax.tick_labels.number_format_is_linked
    assert 'rot="0"' in xml


def test_pct_stacked_labels_shares_and_absolute_totals(tmp_path):
    s = _slide(dict(SAMPLE["pct_stacked_column"], kind="pct_stacked_column", unit="$bn"), "stacked_composition")
    r, prs, _ = _render([s], tmp_path)
    sl = prs.slides[0]
    gf = next(sh for sh in sl.shapes if getattr(sh, "has_chart", False) and sh.has_chart)
    labels = [pt.data_label.text_frame.text for se in gf.chart.plots[0].series for pt in
              [se.points[j] for j in range(len(YRS))] if pt.data_label.has_text_frame]
    assert "80%" in labels and "20%" in labels               # 32 / 40 and 8 / 40
    totals = sorted((sh.name, sh.text_frame.text) for sh in sl.shapes if sh.name.startswith("ov_StackTotal"))
    assert ("ov_StackTotal1", "40.0") in totals and len(totals) == len(YRS)
    assert gf.chart.plots[0].gap_width >= 80 and gf.chart.plots[0].overlap == 100


def test_stacked_grammar_cagr_arrow_deltas_and_derived_check(tmp_path):
    c = dict(SAMPLE["stacked_column"], kind="stacked_column", unit="$bn",
             cagr={"style": "arrow"}, deltas=[{"from": "2026", "to": "2027"}, {"from": "2022", "to": "2027",
                                                                              "implied": True}],
             brackets=[{"from": "2025", "to": "2027"}])
    s = _slide(c, title="Revenue rose to $60bn by 2027")
    r, prs, out = _render([s], tmp_path)
    sl = prs.slides[0]
    txt = {sh.name: sh.text_frame.text for sh in sl.shapes if sh.has_text_frame}
    tots = [a + b for a, b in zip(EMEA, AMER)]
    g = (tots[-1] / tots[0]) ** (1 / 5) - 1
    # one bracket per chart (0.0.33): the difference arrows already span the same ends, so the CAGR is left out
    assert "ov_CagrLabel" not in txt and g > 0
    deltas = [t for k, t in txt.items() if k.startswith("ov_DeltaLabel")]
    assert f"+{(tots[5] / tots[4] - 1) * 100:.0f}%" in deltas                  # +18%
    assert f"+{(tots[5] / tots[0] - 1) * 100:.0f}%" in deltas                  # +51%
    assert txt["ov_BracketLabel"] == f"{sum(tots[3:6]):,.1f}"
    dashed = [sh for sh in sl.shapes if sh.name.startswith("ov_DeltaArrow") and 'prstDash val="dash"' in
              sh._element.xml]
    assert dashed                                                              # the implied difference
    prov = json.loads((tmp_path / "d.provenance.json").read_text())
    res = V.validate(str(out), provenance=prov, render=False)
    bad = [f for f in res["failures"] if f["rule"] in ("P13", "P14") and f.get("status", "fail") == "fail"]
    assert not bad, bad
    vis = [f for f in VC.check(str(out)) if f["rule"] in ("P23", "P31")]
    assert not vis, vis


def test_classic_single_series_cagr_is_unchanged(tmp_path):
    c = {"kind": "column", "categories": ["2022", "2023", "2024", "2025"], "unit": "$M",
         "series": [{"name": "Revenue", "values": [410, 452, 489, 577]}]}
    r, prs, _ = _render([_slide(c)], tmp_path)
    lab = next(sh for sh in prs.slides[0].shapes if sh.name == "ov_CagrLabel").text_frame.text
    assert lab == "CAGR +12.1%"


def test_clustered_and_bar_forms_take_deltas_and_value_lines(tmp_path):
    c = {"kind": "column", "categories": ["North", "South", "East", "West"], "unit": "%",
         "series": [{"name": "2024", "values": [38, 41, 35, 44]}, {"name": "2025", "values": [41, 44, 38, 47]}],
         "deltas": [{"from": "North", "to": "West", "series": "2025"}], "value_line": {"value": 45,
                                                                                    "label": "Target 45%"}}
    # a gap between two categories of a grouped chart is drawn when the slide makes that point (Edita: "-4,970.2"
    # between two segments the slide never compared)
    r, prs, out = _render([_slide(c, takeaway={"text": "West leads North by 6 points", "prov": ["F1"]})], tmp_path)
    txt = {sh.name: sh.text_frame.text for sh in prs.slides[0].shapes if sh.has_text_frame}
    assert txt["ov_DeltaLabel"] == "+6 pp" and txt["ov_ValueLabel"] == "Target 45%"
    assert [f for f in VC.check(str(out)) if f["rule"] in ("P23", "P31")] == []
    b = {"kind": "stacked_bar", "categories": ["A", "B", "C"], "unit": "$m",
         "series": [{"name": "x", "values": [1, 2, 3]}, {"name": "y", "values": [2, 2, 2]}],
         "deltas": [{"from": "A", "to": "C"}]}
    r, prs, _ = _render([_slide(b, "bar_takeaway")], tmp_path, "b.pptx")
    names = {sh.name for sh in prs.slides[0].shapes}
    assert {"ov_StackTotal1", "ov_DeltaLabel"} <= names


def test_line_level_difference_between_two_series(tmp_path):
    c = {"kind": "line", "categories": YRS, "unit": "x",
         "series": [{"name": "EV/EBITDA", "values": [5, 6, 6.5, 11, 9, 12]},
                    {"name": "EV/EBIT", "values": [3.8, 4.8, 5, 7, 5, 8]}],
         "level_delta": {"at": "2027", "from_series": "EV/EBIT", "to_series": "EV/EBITDA"}}
    r, prs, _ = _render([_slide(c, "line_trend")], tmp_path)
    txt = {sh.name: sh.text_frame.text for sh in prs.slides[0].shapes if sh.has_text_frame}
    assert txt["ov_LevelLabel"] == "+4.0x"
    assert any(sh.name == "ov_ArrowLevel" for sh in prs.slides[0].shapes)


def test_annotation_naming_a_missing_category_is_a_content_error():
    c = dict(SAMPLE["stacked_column"], kind="stacked_column", unit="$bn", deltas=[{"from": "2019", "to": "2027"}])
    assert any("2019" in e for e in R.chart_problems(c))


def test_tornado_names_sit_in_the_centre_and_combo_line_rides_on_its_own_axis(tmp_path):
    r, prs, _ = _render([_slide(dict(SAMPLE["tornado"], kind="tornado", unit="$m"), "bar_takeaway")], tmp_path)
    sl = prs.slides[0]
    left, right = (sh for sh in sl.shapes if getattr(sh, "has_chart", False) and sh.has_chart)
    names = [sh for sh in sl.shapes if sh.name.startswith("ov_TornadoName")]
    assert len(names) == 3 and all(left.left + left.width <= nm.left <= right.left for nm in names)
    assert left.chart.value_axis.reverse_order and not right.chart.value_axis.reverse_order
    labels = [pt.data_label.text_frame.text for pt in (left.chart.plots[0].series[0].points[j] for j in range(3))]
    assert labels == ["−8", "−5", "−2"]          # the signed value on a bar of its size


def test_doughnut_and_ring_hole_sizes(tmp_path):
    from engines.forge import parts as P
    s = {"archetype": "grid", "id": "s", "node": "1", "title": "Two of three targets are already met",
         "layout": "full", "parts": [{"type": "stats", "style": "ring", "items": [
             {"value": "80%", "label": "Branches digital", "prov": ["F1"]},
             {"value": "45%", "label": "Loans approved in a day", "prov": ["F1"]}]}], "source": "Source: bank"}
    r, prs, _ = _render([s], tmp_path)
    rings = [sh for sh in prs.slides[0].shapes if getattr(sh, "has_chart", False) and sh.has_chart]
    assert len(rings) == 2 and all('<c:holeSize val="90"/>' in _xml(g) for g in rings)
    vals = [list(g.chart.plots[0].series[0].values) for g in rings]
    assert vals[0] == [0.8, pytest.approx(0.2)]
    assert P is not None


def test_progress_bars_for_stats(tmp_path):
    s = {"archetype": "grid", "id": "s", "node": "1", "title": "Two of three targets are already met",
         "layout": "full", "parts": [{"type": "stats", "style": "progress", "items": [
             {"value": "80%", "label": "Branches digital", "prov": ["F1"]},
             {"value": "45%", "label": "Loans approved in a day", "prov": ["F1"]}]}], "source": "Source: bank"}
    r, prs, _ = _render([s], tmp_path)
    sl = prs.slides[0]
    track = next(sh for sh in sl.shapes if sh.name == "ov_ProgressTrack1_1")
    fill = next(sh for sh in sl.shapes if sh.name == "ov_ProgressFill1_1")
    assert abs(fill.width / track.width - 0.8) < 0.01


def test_focus_style_puts_one_accent_on_grey_context(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_BUILTIN_KB", "off")        # the engine's own style: a library chart style would recolour it
    from pptx.enum.dml import MSO_THEME_COLOR as TC
    c = dict(SAMPLE["stacked_column"], kind="stacked_column", unit="$bn", style="focus")
    r, prs, _ = _render([_slide(c)], tmp_path)
    gf = next(sh for sh in prs.slides[0].shapes if getattr(sh, "has_chart", False) and sh.has_chart)
    cols = [se.format.fill.fore_color.theme_color for se in gf.chart.plots[0].series]
    assert cols == [TC.ACCENT_1, TC.ACCENT_6]
    from engines.forge import chartforms as CF
    assert CF.style_of({}) == "classic"                    # the default look is unchanged


def test_a_mekko_name_in_a_narrow_column_never_drops_under_10pt(tmp_path):
    c = {"kind": "marimekko", "unit": "$m", "categories": ["Asia", "Telecommunications", "Europe", "Africa"],
         "series": [{"name": "P1", "values": [60, 2, 30, 25]}, {"name": "P2", "values": [70, 1, 35, 20]}]}
    r, prs, _ = _render([_slide(c)], tmp_path)
    sizes = [run.font.size.pt for sh in prs.slides[0].shapes if sh.name.startswith("ov_Mekko") and sh.has_text_frame
             for p in sh.text_frame.paragraphs for run in p.runs if run.font.size]
    assert sizes and min(sizes) >= 10, sizes


def test_a_doughnut_centre_that_repeats_a_slice_names_it_once(tmp_path):
    s = {"archetype": "grid", "id": "s", "node": "1", "title": "Contract logistics is 52% of revenue",
         "layout": "full", "parts": [{"type": "chart", "heading": "Revenue mix 2025", "chart": {
             "kind": "doughnut", "categories": ["Contract logistics", "Freight forwarding", "Last-mile", "Other"],
             "series": [{"name": "Share", "values": [52, 28, 14, 6]}], "unit": "%", "center": "52%",
             "highlight_categories": ["Contract logistics"], "prov": ["F1"]}}], "source": "Source: board paper"}
    r, prs, _ = _render([s], tmp_path)
    sl = prs.slides[0]
    centre = next(sh for sh in sl.shapes if sh.name == "ov_DonutCentre")
    assert centre.text_frame.text.split("\n") == ["52%", "Contract logistics"]
    g = next(sh for sh in sl.shapes if getattr(sh, "has_chart", False) and sh.has_chart)
    labels = [p.data_label.text_frame.text if p.data_label.has_text_frame else ""
              for p in g.chart.plots[0].series[0].points]
    assert "52%" not in labels and "28%" in labels


def test_a_doughnut_centre_with_its_share_and_name_drops_that_slice_label(tmp_path):
    s = {"archetype": "grid", "id": "s", "node": "1", "title": "Institutions hold 46% of the register",
         "layout": "full", "parts": [{"type": "chart", "heading": "Shareholders 2025", "chart": {
             "kind": "doughnut", "categories": ["Institutional", "Founders", "Retail"],
             "series": [{"name": "Share", "values": [46, 34, 20]}], "unit": "%", "center": "46% institutional",
             "prov": ["F1"]}}], "source": "Source: register"}
    r, prs, _ = _render([s], tmp_path)
    sl = prs.slides[0]
    centre = next(sh for sh in sl.shapes if sh.name == "ov_DonutCentre")
    assert centre.text_frame.text == "46% institutional"
    g = next(sh for sh in sl.shapes if getattr(sh, "has_chart", False) and sh.has_chart)
    labels = [p.data_label.text_frame.text if p.data_label.has_text_frame else ""
              for p in g.chart.plots[0].series[0].points]
    assert "46%" not in labels and "34%" in labels and "20%" in labels
