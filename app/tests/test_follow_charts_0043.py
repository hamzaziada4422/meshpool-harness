"""Following an example deck to a T, part two (0.0.43): its charts take the new data the way the example drew them
(waterfalls, fixed axes, value labels), charts over time end at the latest period, the words keep to what the brief
says (a fact check and a rewrite of only the flagged boxes), and longer text is fitted to the room the example's took
(engines/forge/follow.py)."""
from __future__ import annotations

import json

import pytest
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import MSO_CONNECTOR
from pptx.util import Inches, Pt

from engines.forge import follow as FD

pytestmark = pytest.mark.fast


def _charts(path):
    """Slide 1: a waterfall (stacked columns on an invisible base) with a hand-typed label, a number drawn over it and
    a connector line. Slide 2: a line on an axis fixed from 54. Slide 3: a three-series stack with a legend."""
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    lay = prs.slide_layouts[5]
    s = prs.slides.add_slide(lay)
    s.shapes.title.text = "Enterprise added $3.1m of the $5m revenue increase"
    cd = CategoryChartData()
    cd.categories = ["Q2", "Enterprise", "Churn", "Mid-market", "Q3"]
    cd.add_series("Base", (None, 43.0, 45.6, 45.6, None))
    cd.add_series("Up", (43.0, 3.1, None, 1.6, 47.2))
    cd.add_series("Down", (None, None, 0.5, None, None))
    gf = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_STACKED, Inches(0.5), Inches(1.5), Inches(8), Inches(5), cd)
    gf.chart.plots[0].series[0].format.fill.background()
    gf.chart.plots[0].series[1].points[0].data_label.text_frame.text = "43.0"
    tb = s.shapes.add_textbox(Inches(2.0), Inches(3.0), Inches(0.6), Inches(0.3))
    tb.text_frame.text = "3.1"
    s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(1.6), Inches(3.4), Inches(2.2), Inches(3.4))
    s = prs.slides.add_slide(lay)
    s.shapes.title.text = "Gross margin rose 3 points"
    cd = CategoryChartData()
    cd.categories = ["Q1", "Q2", "Q3"]
    cd.add_series("Margin", (57, 58, 61))
    gf = s.shapes.add_chart(XL_CHART_TYPE.LINE_MARKERS, Inches(0.5), Inches(1.5), Inches(8), Inches(5), cd)
    gf.chart.value_axis.minimum_scale, gf.chart.value_axis.maximum_scale = 54, 63
    s = prs.slides.add_slide(lay)
    s.shapes.title.text = "Revenue by segment"
    cd = CategoryChartData()
    cd.categories = ["Q1", "Q2", "Q3"]
    for nm, v in (("Enterprise", (12, 14, 17)), ("Mid-market", (19, 19.5, 21)), ("SMB", (10, 9.5, 9.8))):
        cd.add_series(nm, v)
    gf = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_STACKED, Inches(0.5), Inches(1.5), Inches(8), Inches(5), cd)
    gf.chart.has_legend = True
    prs.save(path)
    return str(path)


@pytest.fixture
def cx(tmp_path):
    return _charts(tmp_path / "charts_example.pptx")


def _chart(path, n):
    return [sh for sh in Presentation(path).slides[n].shapes if sh.has_chart][0]


def test_a_waterfall_is_rebuilt_from_its_signed_steps(cx, tmp_path):
    bp = FD.blueprint(cx)
    ch = [s for s in FD.slots_of(bp, 1) if s["kind"] == "chart"][0]
    assert ch["bridge"] == 0
    assert any(s.get("on_chart") == ch["id"] for s in FD.slots_of(bp, 1) if s["kind"] == "text")
    assert "Give ONE series" in FD._compact(bp)
    out = str(tmp_path / "deck.pptx")
    data = {"categories": ["Q3", "Contract", "Pricing", "Last-mile", "Q4"],
            "series": [{"name": "Revenue", "values": [33.9, 1.4, -0.2, 0.7, 35.8]}]}
    FD.fill(cx, {"slides": [{"from": 1, "texts": {"1.2": "Contract logistics added $1.4m"}, "charts": {ch["id"]: data}}]}, out, bp)
    gf = _chart(out, 0)
    base, up, down = [list(s.values) for s in gf.chart.plots[0].series]
    assert base == [None, 33.9, pytest.approx(35.1), pytest.approx(35.1), None]
    assert up == [33.9, 1.4, None, 0.7, 35.8] and down == [None, None, pytest.approx(0.2), None, None]
    slide = Presentation(out).slides[0]
    assert not any(sh.has_text_frame and sh.text_frame.text == "3.1" for sh in slide.shapes)   # the drawn-over number
    assert not any(sh.shape_type == 9 for sh in slide.shapes)                                  # the connector
    xml = gf.chart._chartSpace.xml
    assert "43.0" not in xml and "<c:tx>" not in xml.split("<c:dLbls>")[-1].split("</c:ser>")[0]


def test_bridge_helpers():
    assert FD._bridge([10, 2, -3, 9]) == ([None, 10, 9, None], [10, 2, None, 9], [None, None, 3, None])
    assert FD._signed({"series": [{"name": "Base", "values": [0, 1]}, {"name": "Up", "values": [10, 2, None]},
                                  {"name": "Down", "values": [None, None, 3]}]}, "Base") == [10, 2, -3]


def test_a_fixed_axis_moves_to_keep_the_new_values_on_the_chart(cx, tmp_path):
    out = str(tmp_path / "deck.pptx")
    data = {"categories": ["Q2", "Q3", "Q4"], "series": [{"name": "Margin", "values": [38, 39, 41]}]}
    FD.fill(cx, {"slides": [{"from": 2, "texts": {"2.2": "Margin rose"}, "charts": {"2.3": data}}]}, out)
    ax = _chart(out, 0).chart.value_axis
    assert ax.minimum_scale <= 38 and ax.maximum_scale >= 41


def test_one_series_in_place_of_several_drops_the_legend(cx, tmp_path):
    out = str(tmp_path / "deck.pptx")
    data = {"categories": ["Q2", "Q3", "Q4"], "series": [{"name": "Revenue", "values": [32.4, 33.9, 36.2]}]}
    FD.fill(cx, {"slides": [{"from": 3, "texts": {"3.2": "Revenue"}, "charts": {"3.3": data}}]}, out)
    assert not _chart(out, 0).chart.has_legend


def test_a_chart_over_time_must_end_at_the_latest_period():
    brief = "Q4 2026 board update. Revenue Q1-Q4 2026: 31.0, 32.4, 33.9, 36.2."
    def plan(cats):
        return {"slides": [{"charts": {"3.1": {"categories": cats, "series": [{"name": "r", "values": [1, 2, 3]}]}}}]}
    assert "ends at Q3 2026" in FD.stale_periods(plan(["Q1 2026", "Q2 2026", "Q3 2026"]), brief)[0]
    assert "ends at Q3" in FD.stale_periods(plan(["Q1", "Q2", "Q3"]), brief)[0]      # bare quarters: the brief's year
    assert FD.stale_periods(plan(["Q2 26", "Q3 26", "Q4 26"]), brief) == []
    assert FD.stale_periods(plan(["Q3 revenue", "Pricing", "Q4 revenue"]), brief) == []   # not a time axis
    assert "2025" in FD.stale_periods(plan(["2023", "2024", "2025"]), "Revenue 2024 to 2026: 1, 2, 3")[0]
    assert FD._period("FY2025") == ("y", 2025, 0) and FD._period("Q2'25") == ("q", 2025, 2)


def test_the_figure_guard_reads_signs_and_plain_percent_changes():
    brief = "Revenue Q3 $33.9M, Q4 $36.2M. Pricing -$0.2M. Churn 2.8%, 2.6%."
    plan = {"slides": [{"texts": {"1.1": "Revenue grew 7% (+6.8%); churn fell 7%",
                                  "1.2": "Pricing gave back $0.2m, 62% of the change"},
                        "charts": {"1.3": {"categories": ["a"], "series": [{"name": "s", "values": [-0.2]}]}}}]}
    bad = FD.unsupported(plan, brief)
    assert len(bad) == 1 and "62 in 1.2" in bad[0] and "0.2" not in bad[0] and "7 in" not in bad[0]
    assert FD.unsupported(plan, brief, for_user=True) == ["slide 1: 62%"]


def test_text_is_cleaned_for_the_slide():
    assert FD._clean("in Q4, \vled by") == "in Q4, led by"
    assert FD._clean("a\x07b  c ") == "ab c" and FD._clean(None) == ""


def test_the_fit_counts_wrapped_lines_at_each_paragraphs_own_size():
    assert FD._wrap("aaaa bbbb cccc", 9) == 2 and FD._wrap("x" * 30, 9) == 1
    sample = ["Margin came from cost, not price",
              "Hosting fell from 21% to 18% of revenue after the July repricing; list prices did not change"]
    longer = [sample[0], "Fuel costs fell 6% and the new routing software cut empty miles by 9%; pricing was slightly negative"]
    assert FD._fit_factor(sample, sample, 4.98, [16, 15]) == 1.0
    assert FD._fit_factor(longer, sample, 4.98, [16, 15]) < 1.0
    assert FD._fit_factor(longer * 4, sample, 4.98, [16, 15]) == 0.7


def test_a_row_of_columns_shares_one_text_size(tmp_path):
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    for k in range(3):
        tb = s.shapes.add_textbox(Inches(0.5 + 3 * k), Inches(4), Inches(2.5), Inches(1.5))
        tb.text_frame.word_wrap = True
        tb.text_frame.text = "Churn fell fastest in mid-market after onboarding changes"
        tb.text_frame.paragraphs[0].runs[0].font.size = Pt(12)
    ex = str(tmp_path / "cols.pptx")
    prs.save(ex)
    bp = FD.blueprint(ex)
    ids = [s["id"] for s in FD.slots_of(bp, 1) if s["kind"] == "text"]
    texts = {ids[0]: "Revenue rose", ids[1]: "Churn fell", ids[2]: "A much longer point that runs on " * 4}
    out = str(tmp_path / "deck.pptx")
    FD.fill(ex, {"slides": [{"from": 1, "texts": texts}]}, out, bp)
    sizes = [sh.text_frame.paragraphs[0].runs[0].font.size.pt for sh in Presentation(out).slides[0].shapes]
    assert len(set(sizes)) == 1 and sizes[0] < 12


def test_text_far_longer_than_its_box_held_goes_back_to_the_writer(cx):
    bp = FD.blueprint(cx)
    title = FD.slots_of(bp, 1)[0]
    plan = {"slides": [{"from": 1, "texts": {title["id"]: "x " * 60}, "charts": {"1.3": None}}]}
    assert any("cut it to about" in b for b in FD.check(bp, plan))


class _Script:
    """A model that answers each call with the next reply, recording what it was asked."""

    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    def chat(self, **kw):
        self.calls.append(kw)
        return {"choices": [{"message": {"content": json.dumps(self.replies.pop(0))}, "finish_reason": "stop"}]}


def test_statements_the_brief_does_not_support_are_rewritten_in_their_own_boxes(cx, tmp_path):
    bp = FD.blueprint(cx)
    title = FD.slots_of(bp, 2)[0]["id"]
    brief = "Q4 2026 update. Gross margin Q2-Q4 2026: 38%, 39%, 41%."
    plan = {"slides": [{"from": 2, "texts": {title: "Margin rose on the July repricing"},
                        "charts": {"2.3": {"categories": ["Q2 2026", "Q3 2026", "Q4 2026"],
                                           "series": [{"name": "Margin", "values": [38, 39, 41]}]}}}]}
    flagged = {"items": [{"slide": 1, "slot": title, "says": "on the July repricing", "check": "no repricing in brief",
                          "supported": False, "why": "the brief gives no cause"},
                         {"slide": 1, "slot": title, "says": "Margin rose", "check": "38 to 41", "supported": True}]}
    c = _Script(plan, flagged, {"fixes": [{"slide": 1, "slot": title, "text": "Gross margin rose from 38% to 41%"}]},
                {"items": []})
    r = FD.build(brief, cx, str(tmp_path), c, model="m", slides=1)
    asked = [k["messages"][0]["content"][:40] for k in c.calls]
    assert len(c.calls) == 4 and asked[1] == FD.FACTS[:40] and asked[2] == FD.REWRITE[:40]
    assert "the brief gives no cause" in c.calls[2]["messages"][1]["content"]
    assert "Margin rose" not in c.calls[2]["messages"][1]["content"].split("TEXTS TO FIX")[1].split("problem")[1]
    slide = Presentation(r["pptx"]).slides[0]
    assert slide.shapes.title.text == "Gross margin rose from 38% to 41%"
    assert not any("Check these words" in n for n in r["notes"])


def test_what_the_rewrite_could_not_fix_is_named_in_the_reply(cx, tmp_path, monkeypatch):
    monkeypatch.setenv("MH_FOLLOW_ROUNDS", "1")
    bp = FD.blueprint(cx)
    title = FD.slots_of(bp, 2)[0]["id"]
    plan = {"slides": [{"from": 2, "texts": {title: "Margin rose on the July repricing"}, "charts": {"2.3": None}}]}
    still = {"items": [{"slide": 1, "slot": title, "says": "the July repricing", "supported": False, "why": "not given"}]}
    c = _Script(plan, still, {"fixes": [{"slide": 1, "slot": title, "text": ["two", "parts"]}]}, still)
    r = FD.build("Gross margin 38%, 41%.", cx, str(tmp_path), c, model="m", slides=1)
    assert len(c.calls) == 4
    assert Presentation(r["pptx"]).slides[0].shapes.title.text == "Margin rose on the July repricing"  # wrong shape: kept
    assert any("Check these words" in n and "the July repricing" in n for n in r["notes"])
