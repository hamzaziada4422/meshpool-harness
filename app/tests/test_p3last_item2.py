"""validate_pptx derived numbers: a CAGR between year columns runs over the years (2025 to 2032 is 7 periods)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engines.forge import validate_pptx as V  # noqa: E402


def test_cagr_over_year_columns_uses_years():
    c = {"categories": ["2025", "2032"], "series": [{"name": "Revenue", "values": [410.0, 1260.0]}]}
    g = (1260 / 410) ** (1 / 7) - 1
    from engines.forge.chart_text import Plot
    assert any(abs(x - g * 100) < 1e-9 for x in Plot(c).pct)
    assert Plot(c)._years(0, 1) == 7.0
    assert Plot({"categories": ["Q1", "Q2", "Q3"]})._years(0, 2) == 2.0
    assert Plot({"categories": []})._years(0, 3) == 3.0


def test_p14_accepts_the_year_cagr(tmp_path):
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.util import Inches
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[5])
    sl.shapes.title.text = "Revenue compounds at 17% a year to 2032"
    cd = CategoryChartData()
    cd.categories = ["2025", "2032"]
    cd.add_series("Revenue", [410, 1260])
    sl.shapes.add_chart(51, Inches(1), Inches(1.5), Inches(8), Inches(5), cd)
    prs.save(str(tmp_path / "d.pptx"))
    res = V.validate(str(tmp_path / "d.pptx"), render=False)
    bad = [f for f in res["failures"] if f["rule"] == "P14" and f.get("status", "fail") == "fail"
           and "17" in f.get("message", "")]
    assert not bad, bad


def test_p14_counts_a_figure_that_names_a_category(tmp_path):
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.util import Inches
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[5])
    sl.shapes.title.text = "Returns stay above 13% at exit multiples of 7.5x to 9.5x"
    cd = CategoryChartData()
    cd.categories = ["7.5x", "8.4x (entry)", "9.5x"]
    cd.add_series("IRR", [13, 19, 25])
    sl.shapes.add_chart(51, Inches(1), Inches(1.5), Inches(8), Inches(5), cd)
    prs.save(str(tmp_path / "d.pptx"))
    res = V.validate(str(tmp_path / "d.pptx"), render=False)
    bad = [f for f in res["failures"] if f["rule"] == "P14" and f.get("status", "fail") == "fail"]
    assert not bad, bad


def test_p14_skips_an_amount_beside_a_chart_of_shares_but_still_checks_shares(tmp_path):
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.util import Inches
    for body, ok in (("Institutional mandates brought +$3.4B of net flows", True),
                     ("Institutional mandates are 97% of revenue", False)):
        prs = Presentation()
        sl = prs.slides.add_slide(prs.slide_layouts[5])
        sl.shapes.title.text = body
        cd = CategoryChartData(number_format='0"%"')
        cd.categories = ["Institutional", "Retail", "Wealth", "Advisory"]
        cd.add_series("Share of revenue", [46, 31, 15, 8])
        gf = sl.shapes.add_chart(57, Inches(1), Inches(1.5), Inches(5), Inches(4), cd)
        gf.chart.plots[0].has_data_labels = True
        gf.chart.plots[0].data_labels.number_format = '0"%"'
        gf.chart.plots[0].data_labels.number_format_is_linked = False
        prs.save(str(tmp_path / "d.pptx"))
        facts = [{"id": "F1", "text": "Share of revenue: institutional 46%, retail 31%, wealth 15%, advisory 8%"}, {"id": "F2", "text": "Institutional mandates brought $3.4B of net flows"}]
        res = V.validate(str(tmp_path / "d.pptx"), V.know(V.load_rules(), facts), render=False)
        bad = [f for f in res["failures"] if f["rule"] == "P14" and f.get("status", "fail") == "fail"]
        assert (not bad) == ok, (body, bad)
