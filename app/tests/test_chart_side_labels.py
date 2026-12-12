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


def test_crowded_clustered_column_labels_turn_on_their_side_inside_the_bars(tmp_path):
    out = tmp_path / "d.pptx"
    R.render([SLIDE], str(out), fix_labels=False)
    with zipfile.ZipFile(out) as z:
        xml = "".join(z.read(n).decode() for n in z.namelist() if n.startswith("ppt/charts/chart"))
    assert xml.count('rot="-5400000"') == 8                 # every value of both series, on its side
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
