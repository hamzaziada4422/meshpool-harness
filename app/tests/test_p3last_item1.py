"""Text arithmetic (P36): "SME added 20m of the 30m rise since 2023" while the chart's totals rose 38."""
import sys
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.util import Inches

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engines.forge import quantifiers as QT  # noqa: E402
from engines.forge import visual_check as VC  # noqa: E402

CHART = {"kind": "stacked_column", "categories": ["2021", "2022", "2023", "2024", "2025"],
         "series": [{"name": "Retail", "values": [40, 46, 52, 60, 70]},
                    {"name": "SME", "values": [10, 14, 20, 28, 40]}], "unit": "m"}


def _slide(text):
    return {"title": "Revenue reached 110m in 2025", "bullets": [text], "chart": CHART}


def test_wrong_total_is_caught_before_drawing():
    got = QT.arith_slide_checks([_slide("SME added 20m of the 30m rise since 2023")])
    assert 1 in got and "38" in got[1][0] and "30m" in got[1][0], got


def test_wrong_part_is_caught():
    got = QT.arith_slide_checks([_slide("SME added 25m of the 38m rise since 2023")])
    assert 1 in got and "SME changes by 20" in got[1][0], got


@pytest.mark.parametrize("text", [
    "SME added 20m of the 38m rise since 2023",
    "SME contributed 30m of the 60m growth from 2021 to 2025",       # 40-10 of 110-50
    "Retail drove 18m of the 38m increase since 2023",
    "SME added 20 of the 38 rise since 2023",
    "SME added about 20m of the 37.5m rise since 2023",              # rounding
    "SME added 20m of the 30m rise since 2019",                      # a period off the axis: not computed
    "Revenue rose 30m, and SME added most of it",                    # no part of a change
    "Retail and SME added 38m of the 38m rise since 2023",           # two series: a comparison
])
def test_true_or_unclear_sentences_pass(text):
    assert QT.arith_slide_checks([_slide(text)]) == {}


def test_units_are_compared_in_the_charts_unit():
    c = dict(CHART, unit="£bn")
    assert QT.arith_issues("SME added 20m of the 38m rise since 2023", c)       # millions against billions
    assert not QT.arith_issues("SME added 20bn of the 38bn rise since 2023", c)


def test_p36_on_the_built_deck(tmp_path):
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[5])
    sl.shapes.title.text = "Revenue reached 110m"
    tb = sl.shapes.add_textbox(Inches(1), Inches(6), Inches(8), Inches(0.5))
    tb.text_frame.text = "SME added 20m of the 30m rise since 2023"
    cd = CategoryChartData()
    cd.categories = CHART["categories"]
    for se in CHART["series"]:
        cd.add_series(se["name"], se["values"])
    sl.shapes.add_chart(52, Inches(1), Inches(1.5), Inches(8), Inches(4.4), cd)
    prs.save(str(tmp_path / "d.pptx"))
    got = [f for f in VC.check(str(tmp_path / "d.pptx")) if f["rule"] == "P36"]
    assert got and got[0]["status"] == "fail" and "38" in got[0]["message"], got
