"""0.0.46 slide polish from a live cost-programme deck (Halvard Logistics, five levers):

- a saving-against-capex tornado fell back to figure tiles because "SG&A shared services" read as a "share" unit and
  "Energy (solar)" as a unit in brackets;
- the tiles drew "17 EUR m a year" beside "EUR 38m": a rate after the unit belongs in the label;
- the fit pass cut numbered insight columns down to "01", "02", "04" alone;
- the executive summary's overflow loop cut row 01's evidence to nothing, leaving one bare row without its cell.
"""
from __future__ import annotations

import copy

import pytest
from pptx import Presentation
from pptx.util import Inches

from engines.forge import fit as F
from engines.forge import render as R

pytestmark = pytest.mark.fast

TORNADO = {"kind": "tornado", "unit": "EUR m a year", "decimals": 0,
           "categories": ["Warehouse automation", "Site consolidation", "Transport re-tender", "SG&A shared services",
                          "Energy (solar)"],
           "series": [{"name": "Saving", "values": [38, 17, 12, 9, 6]},
                      {"name": "Capex and one-off cost", "values": [95, 22, 0, 8, 18]}]}


def test_a_word_in_a_category_is_not_a_unit():
    assert R.chart_problems(copy.deepcopy(TORNADO)) == []
    c = {"kind": "column", "categories": ["North (solar)", "South (wind)", "East"], "series": [{"name": "MW", "values": [40, 12, 50]}]}
    assert R.chart_problems(c) == []


@pytest.mark.parametrize("cats", [["Revenue (EUR m)", "Margin (%)", "Stores"], ["Revenue (Million)", "Share of market", "C"],
                                  ["Sales ($)", "Time (hours)", "C"]])
def test_real_units_in_categories_are_still_mixed(cats):
    c = {"kind": "column", "categories": cats, "series": [{"name": "x", "values": [400, 12, 50]}]}
    assert any("mixes different measures" in p for p in R.chart_problems(c))


def test_a_rate_after_the_unit_goes_to_the_label():
    items = R.stat_stack(copy.deepcopy(TORNADO))["items"]
    assert items[1] == {"value": "EUR 17m", "label": "Site consolidation: Saving a year"}
    assert not any("EUR m" in it["value"] for it in items)
    capex = next(it for it in items if it["label"].startswith("Energy (solar): Capex") or it["label"].startswith("Energy: Capex"))
    assert capex["value"] == "EUR 18m" and "a year" not in capex["label"]          # a one-off cost has no rate
    for unit, want in (("EUR m per year", "EUR 3m"), ("$m p.a.", "$3m"), ("$m/yr", "$3m")):
        it = R.stat_stack({"unit": unit, "categories": ["A", "B"], "series": [{"name": "x", "values": [3, 4]}]})["items"][0]
        assert it["value"] == want and it["label"] == "A a year", (unit, it)
    plain = R.stat_stack({"unit": "stores", "categories": ["A", "B"], "series": [{"name": "x", "values": [3, 4]}]})["items"]
    assert plain[0] == {"value": "3 stores", "label": "A"}


def _box(paras):
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    tb = sl.shapes.add_textbox(Inches(1), Inches(1), Inches(2.4), Inches(1.5))
    tf = tb.text_frame
    tf.text = paras[0]
    for t in paras[1:]:
        tf.add_paragraph().text = t
    return tb


def test_a_numbered_item_is_never_cut_to_its_marker():
    tb = _box(["01", "Biggest lever, biggest bet", "EUR 38m a year for EUR 95m of capex, a 2.5 year payback"])
    cut: list = []
    F._cut_text(tb, 8, cut)
    left = [p.text for p in tb.text_frame.paragraphs]
    assert left[0] == "01" and len(left) == 2 and left[1] != "01"
    assert "EUR 38m" in left[1]                                  # the line with the figure stays, the plain lead goes
    assert "Biggest lever, biggest bet" in cut


def test_a_box_of_points_still_loses_its_last_points():
    tb = _box(["First point with 12 words of text that runs on and on",
               "Second point that is plain and has no figure at all", "Third point closes the box"])
    F._cut_text(tb, 12, [])
    assert [p.text for p in tb.text_frame.paragraphs][0].startswith("First point")
    assert len(tb.text_frame.paragraphs) < 3


def test_every_summary_row_keeps_its_evidence(tmp_path):
    long = "Labour cost per pallet rose from EUR 4.10 to EUR 4.85 while volume stayed flat at about 128m pallets a year"
    pts = [{"lead": f"Point {i} says something about the margin and why it fell over two years",
            "bullets": [{"text": long}, {"text": long}, {"text": long}]} for i in range(1, 6)]
    s = {"archetype": "executive_summary", "title": "The answer | Five levers restore the 9.5% margin by FY2028",
         "points": pts, "decision": "Decision today: approve the EUR 143m programme and start the works council talks",
         "source": {"text": "Company data"}}
    out = tmp_path / "s.pptx"
    R.render([s], str(out))
    names = {sh.name for sh in Presentation(str(out)).slides[0].shapes}
    for i in range(1, 6):
        assert f"Evidence{i}" in names and f"Claim{i}" in names, sorted(names)
