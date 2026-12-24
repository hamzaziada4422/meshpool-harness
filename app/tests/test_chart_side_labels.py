"""Live run 10 Dec 2026: in a narrow card a two-series column chart printed "1,319" over "1,335", and the growth
arrow's head sat on the neighbour's "2,010". The labels go on their side inside the bars; the legs stop above them."""
import zipfile

from engines.forge import render as R

SLIDE = {"id": "s1", "archetype": "grid", "title": "Revenue rose each quarter but finished at 94.8% of plan",
         "layout": "main_stack", "look": "panel",
         "parts": [{"type": "chart", "heading": "Quarterly revenue rose, but every quarter missed plan",
                    "chart": {"kind": "column", "categories": ["Q1", "Q2", "Q3", "Q4"],
                              "series": [{"name": "Revenue", "values": [1319, 1487, 1636, 1899], "unit": "$k"},
                                         {"name": "Plan", "values": [1335, 1560, 1785, 2010], "unit": "$k"}],
                              "unit": "$k", "decimals": 0, "highlight_categories": ["Q4"],
                              "delta": {"from": "Q1", "to": "Q4", "label": "+$580k"}, "style": "focus"}},
                   {"type": "kpi_tiles", "heading": "Annual delivery", "items": [
                       {"value": "94.8%", "label": "Plan attainment"}, {"value": "$6,341k", "label": "Revenue"},
                       {"value": "$6,690k", "label": "Plan"}, {"value": "-$349k", "label": "Variance"}]},
                   {"type": "bullets", "heading": "Customers", "items": ["391 added", "69 lost", "322 net"]}]}


# six quarters: with four, PowerPoint's bars are wider than their labels (the gap is a share of one bar, not of the pair)
CROWDED = {**SLIDE, "parts": [dict(SLIDE["parts"][0], chart=dict(
    SLIDE["parts"][0]["chart"], categories=["Q1", "Q2", "Q3", "Q4", "Q5", "Q6"], highlight_categories=["Q6"], delta=None, series=[
        {"name": "Revenue", "values": [1319, 1487, 1636, 1899, 1950, 2015], "unit": "$k"},
        {"name": "Plan", "values": [1335, 1560, 1785, 2010, 1990, 2020], "unit": "$k"}])), *SLIDE["parts"][1:]]}


def test_crowded_clustered_column_labels_turn_on_their_side_inside_the_bars(tmp_path):
    out = tmp_path / "d.pptx"
    R.render([CROWDED], str(out), fix_labels=False)
    with zipfile.ZipFile(out) as z:
        xml = "".join(z.read(n).decode() for n in z.namelist() if n.startswith("ppt/charts/chart"))
    assert xml.count('rot="-5400000"') == 12                # every value of both series, on its side
    assert 'dLblPos val="inEnd"' in xml


def test_labels_that_do_not_touch_stay_flat(tmp_path):
    s = {**SLIDE, "parts": [dict(SLIDE["parts"][0], chart=dict(SLIDE["parts"][0]["chart"], series=[
        {"name": "Revenue", "values": [100, 300, 500, 900], "unit": "$k"},
        {"name": "Plan", "values": [400, 100, 900, 300], "unit": "$k"}]))]}
    s["layout"] = "full"
    out = tmp_path / "d.pptx"
    R.render([s], str(out), fix_labels=False)
    with zipfile.ZipFile(out) as z:
        xml = "".join(z.read(n).decode() for n in z.namelist() if n.startswith("ppt/charts/chart"))
    assert 'rot="-5400000"' not in xml


def test_the_difference_arrow_stands_on_the_bars_of_the_series_it_measures(tmp_path):
    """"+$580k" is what revenue gained; its legs stood between the revenue and the plan bars, the head on "2,010"."""
    from pptx import Presentation
    out = tmp_path / "d.pptx"
    R.render([SLIDE], str(out), fix_labels=False)
    shapes = list(Presentation(str(out)).slides[0].shapes)
    gf = next(sh for sh in shapes if getattr(sh, "has_chart", False) and sh.has_chart)
    legs = sorted(sh.left for sh in shapes if (sh.name or "").startswith("ov_Delta") and sh.width == 0)
    x, w = (float(next(gf.chart._chartSpace.iter("{http://schemas.openxmlformats.org/drawingml/2006/chart}" + t)).get("val")) for t in ("x", "w"))
    band = gf.width * w / 4
    bar = band / (2 + gf.chart.plots[0].gap_width / 100)
    assert len(legs) >= 2
    for j, leg in ((0, legs[0]), (3, legs[-1])):
        assert abs(leg - (gf.left + gf.width * x + band * (j + 0.5) - bar / 2)) < 0.03 * 914400
