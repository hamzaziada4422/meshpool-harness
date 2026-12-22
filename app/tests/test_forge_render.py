"""Forge renderer regressions: charts draw what the data says (signs, zero baselines, precision, axis crossings),
and a bad slide never aborts the deck."""
import sys
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore")

from pptx import Presentation  # noqa: E402

from engines.forge import render as R  # noqa: E402


def _charts(path):
    return [shp.chart for sl in Presentation(path).slides for shp in sl.shapes if shp.has_chart]


def test_numeric_categories_fall_back_to_stats_without_aborting(tmp_path):
    line = {"archetype": "line_trend", "title": "Revenue rose every year since the 2022 relaunch",
            "chart": {"kind": "line", "categories": [2022, 2023, 2024],
                      "series": [{"name": "Revenue", "values": [1.5, 2.0, 2.4]}], "unit": "$m"},
            "takeaway": {"text": "Growth held"}, "bullets": ["Price rose"]}
    r = R.render([line], str(tmp_path / "d.pptx"))
    assert r["slides"] == 1
    st = R.stat_stack(line["chart"])
    assert [i["label"] for i in st["items"]] == ["2022", "2023", "2024"]
    assert st["items"][0]["value"] == "$1.5m"


def test_stat_stack_keeps_the_unit_and_sign():
    st = lambda unit, vals: [i["value"] for i in R.stat_stack(  # noqa: E731
        {"categories": ["A", "B"], "series": [{"name": "Metric", "values": vals}], "unit": unit})["items"]]
    assert st("%", [12.5, 3]) == ["12.5%", "3%"]
    assert st("x", [12.5, 3]) == ["12.5x", "3x"]
    assert st("pp", [1.5, 2]) == ["1.5 pp", "2 pp"]
    assert st("€bn", [2.5, 3]) == ["€2.5bn", "€3bn"]
    assert st("$m", [-4.2, 3]) == ["-$4.2m", "$3m"]
    assert st("stores", [450, 12]) == ["450 stores", "12 stores"]


def test_waterfall_below_zero_and_signed_labels(tmp_path):
    s = {"archetype": "waterfall_bridge", "title": "Losses turned the cash balance negative before the raise",
         "chart": {"kind": "waterfall", "categories": ["Start", "Loss", "Raise", "End"],
                   "series": [{"name": "Cash", "values": [5, -8, 4, 1]}], "unit": "$m"},
         "takeaway": {"text": "The raise restored a positive balance"}, "bullets": ["Burn was $8m"]}
    out = tmp_path / "w.pptx"
    r = R.render([s], str(out))
    assert not [e for e in r["errors"] if "malformed" in e], r["errors"]
    ch = _charts(str(out))[0]
    base, above, below = (list(se.values) for se in ch.plots[0].series)
    # running totals 5 -> -3 -> 1: Loss spans -3..5 (crosses zero), Raise spans -3..1 (crosses zero)
    assert (above[1], below[1]) == (5, -3) and (above[2], below[2]) == (1, -3)
    assert above[0] == 5 and above[3] == 1
    labels = [pt.data_label.text_frame.text for se in list(ch.plots[0].series)[1:]
              for j, pt in enumerate(se.points) if pt.data_label.has_text_frame]
    assert "(8)" in labels and "4" in labels and "+4" not in labels   # a money bridge: falls in parentheses
    from engines.forge.render import wf_label
    assert (wf_label(-8, "8", False), wf_label(4, "4", False)) == ("\u22128", "+4")   # elsewhere a true minus


def test_line_events_label_their_point_in_clear_space(tmp_path):
    cats = ["Jan", "Feb", "Mar", "Apr"]
    s = {"archetype": "line_trend", "title": "Shares fell after results while peers held up",
         "chart": {"kind": "line", "categories": cats,
                   "series": [{"name": "Co", "values": [100, 90, 80, 85]}, {"name": "Peers", "values": [100, 95, 98, 99]}],
                   "annotations": [{"category": "Mar", "text": "Q3 results"},
                                   {"category": "Jan", "text": "Investor day", "series": "Peers"}]},
         "takeaway": {"text": "Co ends 14 points behind peers"}}
    out = tmp_path / "e.pptx"
    R.render([s], str(out))
    co, peers = list(_charts(str(out))[0].plots[0].series)
    from pptx.enum.chart import XL_LABEL_POSITION as P
    ev = co.points[2].data_label
    assert ev.text_frame.text == "Q3 results" and ev.position == P.BELOW    # under the lowest line: clear space
    iv = peers.points[0].data_label
    assert iv.text_frame.text == "Investor day" and iv.position == P.ABOVE
    assert not co.points[1].data_label.has_text_frame or co.points[1].data_label.text_frame.text != "Q3 results"


def test_columns_start_at_zero_and_keep_decimals(tmp_path):
    s = {"archetype": "bar_takeaway", "title": "Margins sit in a narrow band across the four regions",
         "chart": {"kind": "column", "categories": ["N", "S", "E", "W"],
                   "series": [{"name": "Margin", "values": [30.25, 31.5, 32.75, 31.0]}]},
         "takeaway": {"text": "Narrow band"}, "bullets": ["East leads"]}
    out = tmp_path / "c.pptx"
    R.render([s], str(out))
    ch = _charts(str(out))[0]
    assert ch.value_axis.minimum_scale == 0
    assert ch.plots[0].series[0].data_labels.number_format == "#,##0.00"


def test_bubble_axes_cross_at_the_reference_values(tmp_path):
    s = {"archetype": "bar_takeaway", "title": "Two segments combine growth and margin above the portfolio",
         "chart": {"kind": "bubble", "x_range": [0, 10], "y_range": [0, 40], "x_cross": 5, "y_cross": 20,
                   "points": [{"x": 2, "y": 10, "size": 3, "label": "A"}, {"x": 8, "y": 30, "size": 5, "label": "B"},
                              {"x": 6, "y": 15, "size": 2, "label": "C"}]},
         "takeaway": {"text": "B leads"}, "bullets": ["B grows fastest"]}
    out = tmp_path / "b.pptx"
    R.render([s], str(out))
    ch = _charts(str(out))[0]
    assert ch.value_axis.crosses_at == 20                  # the x axis crosses the y axis at y = 20
    assert ch.category_axis.crosses_at == 5


def test_table_as_chart_never_drops_columns():
    t = {"columns": ["Region", "Revenue", "Margin"], "rows": [["N", "$10m", "30%"], ["S", "$12m", "28%"]]}
    assert R._table_as_chart(t) is None                    # mixed units: keep the table
    t = {"columns": ["Region", "2023", "2024", "2025", "2026"],
         "rows": [["N", "1", "2", "3", "4"], ["S", "2", "3", "4", "5"]]}
    assert R._table_as_chart(t) is None                    # four value columns: keep the table
    t = {"columns": ["Region", "2024", "2025"], "rows": [["N", "1.5", "2"], ["S", "2", "3"]]}
    c = R._table_as_chart(t)
    assert len(c["series"]) == 2 and c["decimals"] == 1


def test_benchmark_without_median_aligns_bars_with_labels(tmp_path):
    s = {"archetype": "benchmark", "title": "The company trades below its peers on both multiples",
         "benchmark": {"companies": ["A", "B", "C"],
                       "panels": [{"title": "EV/EBITDA", "values": [10, 12, 8]}]},
         "takeaway": {"text": "Discount"}, "bullets": ["Lowest multiple"]}
    out = tmp_path / "bm.pptx"
    r = R.render([s], str(out))
    assert not [e for e in r["errors"] if "malformed" in e], r["errors"]
    ch = _charts(str(out))[0]
    assert len(list(ch.plots[0].categories)) == 3          # the three companies; no median given: no empty row for one
    bad = dict(s, benchmark={"companies": ["A", "B", "C"], "panels": [{"title": "EV/EBITDA", "values": [10, 12]}]})
    assert any("one value per company" in e for e in R.schema_errors(bad))


def test_gap_marker_in_bold_leaves_no_empty_markup():
    """A model wrote 'implies roughly **[GAP: implied upside %]** upside'; the gap was removed but '****' reached the
    slide. The gap goes into the notes and nothing of it is shown."""
    from engines.forge.render import normalize
    s = normalize({"archetype": "grid", "bullets": [
        "Closing the gap implies roughly **[GAP: implied upside %]** upside to the price.",
        "Margin is **28.9%**, net debt [GAP: net debt]."]})
    assert [b["text"] for b in s["bullets"]] == ["Margin is **28.9%**."]   # a sentence with a hole goes whole
    qa = " ".join(s.get("_qa") or [])                    # for the checks, not the speaker notes (0.0.19)
    assert "implied upside %" in qa and "net debt" in qa


def test_benchmark_names_never_wrap_into_the_next_row(tmp_path):
    """'Meridian Gauges (Apex Capital, 2025)' wrapped onto three lines in the label column and overlapped the rows
    above and below (P1 render_collision). A name that needs more than two lines is cut with an ellipsis at full size;
    the full name stays in the shape's alt text."""
    long = ["Meridian Gauges (Apex Capital, 2025)", "Lumen Optics (Keystone Measurement, 2024)", "Keystone Measurement"]
    s = {"archetype": "benchmark", "title": "Precedent deals paid a median 12.7x EV/EBITDA in the last three years",
         "benchmark": {"companies": long + ["Ridge Sensors", "Polar Test"], "panels": [
             {"title": "EV / EBITDA (x)", "unit": "x", "values": [12.3, 13.2, 12.7, 12.7, 12.5], "median": 12.7}]},
         "takeaway": {"text": "Deals cluster at 12.5-13.2x"}, "bullets": ["Lumen Optics paid the most"]}
    p = tmp_path / "b.pptx"
    R.render([s], str(p))
    names = {sh.name: sh for sh in Presentation(str(p)).slides[0].shapes if sh.name.startswith("ov_BenchName")}
    txt = [names[f"ov_BenchName{i}"].text_frame.text for i in range(1, 4)]
    assert txt[2] == "Keystone Measurement"                          # two lines fit a row: left as written
    for i, t in enumerate(txt, 1):                                   # every name fits its row: as written when the
        box = names[f"ov_BenchName{i}"]                              # (thin page's taller) row holds it, else cut
        need = R._need([{"text": t, "size": R.T["body"]}], box.width / 914400)
        assert need <= box.height / 914400 + 0.06, (t, need)
        assert t == long[i - 1] or (t.endswith("…") and long[i - 1].startswith(t[:-1]))
        if t != long[i - 1]:
            assert box._element.find(".//{*}cNvPr").get("descr") == long[i - 1]
    s["bullets"] = ["Lumen Optics paid the most, at 13.2x, the top of the peer range and 0.5x above the median"] * 4
    s["benchmark"]["companies"] = long + ["Ridge Sensors", "Polar Test"]
    R.render([s], str(p))                                            # a full page keeps rows short: the long name
    names = {sh.name: sh for sh in Presentation(str(p)).slides[0].shapes if sh.name.startswith("ov_BenchName")}
    t1 = names["ov_BenchName2"].text_frame.text                      # that needs three lines is cut, not wrapped
    assert t1.endswith("…") and long[1].startswith(t1[:-1])
    assert names["ov_BenchName2"]._element.find(".//{*}cNvPr").get("descr") == long[1]


def test_each_exhibit_cites_its_own_source(tmp_path):
    sec, mkt = "Company Form 10-K filings", "Market data, close of 4-Dec-2026; LTM financials"
    s = {"archetype": "grid", "layout": "halves", "title": "Revenue grew every year while the shares lagged peers",
         "parts": [{"type": "chart", "heading": "Revenue, $m", "source": sec,
                    "chart": {"kind": "column", "categories": ["FY24", "FY25"], "series": [{"name": "Rev", "values": [5, 6]}]}},
                   {"type": "table", "heading": "Market snapshot", "source": mkt,
                    "table": {"columns": ["Metric", "Value"], "rows": [["Price", "$242"], ["Market cap", "$50bn"]]}}],
         "source": {"text": f"{sec}; {mkt}; Company investor presentation"}}
    out = tmp_path / "c.pptx"
    R.render([s], str(out))
    from pptx import Presentation
    sh = {x.name: x for x in Presentation(str(out)).slides[0].shapes}
    src = sh["Source"].text_frame.text
    assert src == f"Sources: (1) {sec}; (2) {mkt}; Company investor presentation", src
    tabs = [x for n_, x in sh.items() if n_.startswith("Tab") and x.has_text_frame]
    marks = {}
    for t in tabs:
        runs = [r for p_ in t.text_frame.paragraphs for r in p_.runs]
        marks[runs[0].text] = [r.text for r in runs if r.font._rPr.get("baseline")]
    assert marks == {"Revenue, $m": ["1"], "Market snapshot": ["2"]}, marks


def test_one_source_for_the_page_puts_no_marks(tmp_path):
    sec = "Company Form 10-K filings"
    s = {"archetype": "grid", "layout": "halves", "title": "Revenue and margins both rose every year since FY24",
         "parts": [{"type": "chart", "heading": "Revenue, $m", "source": sec,
                    "chart": {"kind": "column", "categories": ["FY24", "FY25"], "series": [{"name": "Rev", "values": [5, 6]}]}},
                   {"type": "chart", "heading": "Margin, %", "source": sec,
                    "chart": {"kind": "column", "categories": ["FY24", "FY25"], "series": [{"name": "M", "values": [20, 22]}]}}]}
    out = tmp_path / "o.pptx"
    R.render([s], str(out))
    from pptx import Presentation
    sl = Presentation(str(out)).slides[0]
    assert all(not r.font._rPr.get("baseline") for x in sl.shapes if x.name.startswith("Tab") and x.has_text_frame
               for p_ in x.text_frame.paragraphs for r in p_.runs)
    assert [x.text_frame.text for x in sl.shapes if x.name == "Source"] == [f"Source: {sec}"]
