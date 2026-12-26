"""Small marks on a chart that a reader relies on: which line an arrow is about, a growth rate that reads right on an Arabic page,
an average line in one piece, and forecast bars that do not look like actual ones."""
from __future__ import annotations

import pytest
from pptx import Presentation
from pptx.oxml.ns import qn

from engines.forge.render import render

YEARS = ["2022", "2023", "2024", "2025"]
PLAN = ["2024A", "2025A", "2026E", "2027E"]
TWO = [("Revenue", [100, 112, 121, 130]), ("Costs", [80, 82, 83, 85])]


def page(tmp_path, title, cats, series, **chart):
    p = tmp_path / "d.pptx"
    s = {"archetype": "bar_takeaway", "layout": "chart", "title": title, "takeaway": {"text": title}, "bullets": [{"text": title}],
         "chart": {"kind": "column", "unit": "$m", "categories": cats, "series": [{"name": n, "values": v} for n, v in series], **chart}}
    assert not render([s], str(p)).get("errors")
    return list(Presentation(str(p)).slides[0].shapes)


def label(shapes):
    return next(sh for sh in shapes if sh.name.startswith("ov_CagrLabel"))


def test_the_arrow_names_its_series_when_there_are_two(tmp_path):
    arrow = {"from": "2022", "to": "2025", "series": "Revenue", "style": "arrow"}
    assert label(page(tmp_path, "Revenue grows while costs hold", YEARS, TWO, cagr=arrow)).text_frame.text == "Revenue +9% p.a."
    assert label(page(tmp_path, "Revenue grows every year", YEARS, TWO[:1], cagr=arrow)).text_frame.text == "+9% p.a."
    named = dict(arrow, label="Revenue: +9% p.a.")
    assert label(page(tmp_path, "Revenue grows while costs hold", YEARS, TWO, cagr=named)).text_frame.text == "Revenue: +9% p.a."


def test_a_growth_rate_reads_left_to_right_on_an_arabic_page(tmp_path):
    series = [("الإيرادات", TWO[0][1]), ("التكاليف", TWO[1][1])]
    one = label(page(tmp_path, "الإيرادات تنمو كل عام", YEARS, series[:1], cagr={"from": "2022", "to": "2025", "style": "arrow"}))
    assert one.text_frame.paragraphs[0]._p.pPr.get("rtl") == "0"                          # left open, it was drawn ".p.a 9%+"
    two = label(page(tmp_path, "الإيرادات أسرع من التكاليف", YEARS, series, cagr={"from": "2022", "to": "2025", "series": "الإيرادات", "style": "arrow"}))
    assert two.text_frame.text == "الإيرادات \u200e+9% p.a.\u200e"


def test_a_unit_under_an_arabic_title_stands_on_the_right(tmp_path):
    shapes = page(tmp_path, "الإيرادات أسرع من التكاليف", YEARS, [("الإيرادات", TWO[0][1]), ("التكاليف", TWO[1][1])])
    unit = next(sh for sh in shapes if sh.has_text_frame and sh.text_frame.text.strip() == "$m")
    assert unit.text_frame.paragraphs[0]._p.pPr.get("algn") == "r"


@pytest.mark.parametrize("kind", ["column", "bar"])
def test_an_average_line_is_drawn_in_one_piece(tmp_path, kind):
    shapes = page(tmp_path, "Two stores sit below the average", ["Alder", "Birch", "Cedar", "Dale"], [("Sales", [102, 140, 98, 61])], kind=kind, _keep_bars=True,
                  value_line={"value": 100.25, "label": "Average 100"})
    assert sum(sh.name.startswith("ov_ValueLine") for sh in shapes) == 1
    chart = next(sh.chart for sh in shapes if sh.has_chart)
    inside = [d.find(qn("c:idx")).get("val") for d in chart._chartSpace.iter(qn("c:dLbl")) if d.find(qn("c:dLblPos")).get("val") == "inEnd"]
    assert inside == ["2"]                                                                # only the label that stood in its way
    colours = {c.get("val") for s in chart._chartSpace.iter(qn("c:ser")) for p in s.iter(qn("c:spPr")) for c in p.iter(qn("a:schemeClr"))}
    assert len(colours) == 1, colours                                                     # and its bar keeps the colour of the others


def fills(shapes):
    """The fill of every bar, by series: the tint of each."""
    chart = next(sh.chart for sh in shapes if sh.has_chart)
    out = []
    for ser in chart._chartSpace.iter(qn("c:ser")):
        own = {d.find(qn("c:idx")).get("val"): d for d in ser.findall(qn("c:dPt"))}
        out.append([next(iter(own[k].iter(qn("a:alpha"))), None) is not None if (k := str(j)) in own else False for j in range(4)])
    return out


@pytest.mark.parametrize(("kind", "series"), [("column", TWO[:1]), ("column", TWO), ("stacked_column", TWO), ("bar", TWO[:1])])
def test_forecast_bars_are_lighter_than_actual_ones(tmp_path, kind, series):
    assert fills(page(tmp_path, "Revenue grows to 2027", PLAN, series, kind=kind)) == [[False, False, True, True]] * len(series)
    assert not any(map(any, fills(page(tmp_path, "Revenue grew to 2025", YEARS, series, kind=kind))))
    assert not any(map(any, fills(page(tmp_path, "Revenue grows to 2027", ["2024E", "2025E", "2026E", "2027E"], series, kind=kind))))   # all of one sort


def test_a_figure_inside_a_light_bar_is_dark(tmp_path):
    chart = next(sh.chart for sh in page(tmp_path, "Revenue grows to 2027", PLAN, TWO, kind="stacked_column") if sh.has_chart)
    for ser in chart._chartSpace.iter(qn("c:ser")):
        got = {d.find(qn("c:idx")).get("val"): d for d in ser.iter(qn("c:dLbl"))}
        for j in ("2", "3"):
            assert next(got[j].iter(qn("a:schemeClr"))).get("val") == "tx1"
            assert got[j].find(qn("c:showVal")).get("val") == "1"


def test_a_client_template_shows_forecast_bars_lighter_too(tmp_path):
    from pathlib import Path

    from engines.forge.strict import render_strict
    p = tmp_path / "s.pptx"
    render_strict([{"archetype": "bar_takeaway", "layout": "chart", "title": "Revenue grows to 2027", "takeaway": {"text": "Growth holds"}, "bullets": [{"text": "Prices rise"}],
                    "chart": {"kind": "column", "unit": "$m", "categories": PLAN, "series": [{"name": "Revenue", "values": TWO[0][1]}]}}],
                  str(p), str(Path(__file__).parents[2] / "testkit" / "masters" / "hrc_master.potx"))
    assert fills(list(Presentation(str(p)).slides[0].shapes)) == [[False, False, True, True]]


@pytest.mark.parametrize("kind", ["stacked_column", "stacked_bar"])
def test_an_average_line_at_the_height_of_the_totals_is_in_one_piece(tmp_path, kind):
    shapes = page(tmp_path, "Two stores sit below the average", ["Alder", "Birch", "Cedar", "Dale"], [("Food", [60, 90, 58, 31]), ("Drink", [42, 50, 40, 30])], kind=kind,
                  value_line={"value": 104, "label": "Average 104"})
    line, = [sh for sh in shapes if sh.name.startswith("ov_ValueLine")]
    totals = [sh for sh in shapes if sh.name.startswith("ov_StackTotal")]
    assert len(totals) == 4
    up = kind == "stacked_column"
    for t in totals:                                                                      # and it runs through none of the totals
        a, b, at = (t.top, t.top + t.height, line.top) if up else (t.left, t.left + t.width, line.left)
        assert not a < at < b, (t.name, a, at, b)


def test_the_label_of_a_line_is_read_against_the_chart_unless_it_gives_the_lines_value(tmp_path):
    from engines.forge.validate_pptx import know, load_rules, validate
    four, facts = ["Alder", "Birch", "Cedar", "Dale"], [{"id": "F1", "text": "Alder 5.1, Birch 3.4, Cedar 2.2, Dale 4.0"}]
    for said, wrong in (("Average of the others 3.8x", False), ("Average 4.9x", True)):
        page(tmp_path, "Birch sits below its peers", four, [("Debt", [5.1, 3.4, 2.2, 4.0])], unit="x", value_line={"value": 11.3 / 3, "label": said})
        got = validate(str(tmp_path / "d.pptx"), know(load_rules(), facts), render=False)["failures"]
        assert any(f["check"] == "text_chart_mismatch" for f in got) == wrong, said


def test_the_average_of_the_others_says_so():
    from engines.forge.chart_auto import auto_annotate
    c = auto_annotate({"kind": "bar", "unit": "x", "categories": ["Alder", "Birch", "Cedar", "Dale"], "series": [{"name": "Debt", "values": [5.1, 3.4, 2.2, 4.0]}],
                       "highlight": "Birch"}, {"title": "Birch sits below the peers"})
    assert c["value_line"]["label"] == "Average of the others 3.8x"


def test_an_amount_with_its_sign_keeps_its_order_in_arabic_words(tmp_path):
    """In a line that reads right to left "$m" was drawn "m$", "$130m" as "130m$" and "+8" as "8+"."""
    from engines.forge import measure_pptx as M
    from engines.forge import quantity
    from engines.forge.deckedit import Deck
    said = "بلغت الإيرادات $130m في 2025، أي +8% (12%) خلال 2024-2025"
    shapes = page(tmp_path, "الإيرادات تنمو كل عام", YEARS, [("الإيرادات", [100, 112, 121, 130])])
    p = tmp_path / "d.pptx"
    s = {"archetype": "bar_takeaway", "title": "الإيرادات تنمو كل عام", "subtitle": "الإيرادات، $m", "bullets": [{"text": said}],
         "chart": {"kind": "column", "unit": "$m", "categories": YEARS, "series": [{"name": "الإيرادات", "values": [100, 112, 121, 130]}]}}
    assert shapes and not render([s], str(p)).get("errors")
    drawn = "\n".join(sh.text_frame.text for sh in Presentation(str(p)).slides[0].shapes if sh.has_text_frame)
    assert "الإيرادات، \u200e$m\u200e" in drawn and "$130\u200e" not in drawn and said.replace("$130m", "\u200e$130m\u200e").replace("+8%", "\u200e+8%\u200e") in drawn
    read = "\n".join(sh["text"] for sh in M.measure(str(p))["slides"][0]["shapes"] if sh.get("text"))
    assert said in read and "الإيرادات، $m" in read                                       # whoever reads the file sees the words alone
    assert [f.raw for f in quantity.read(drawn)] == [f.raw for f in quantity.read(read)]
    ed = Deck(str(p))
    assert ed.replace_text(1, "m في 2025", "m في 2026") == 1                 # words a person reads are found


@pytest.mark.parametrize("title, label", [("Birch sits below the peers", "Average of the others 3.6x"), ("Birch sits below the peers, Alder is on top", "Average 3.6x")])
def test_an_average_is_of_the_bars_that_its_label_names(title, label):
    """With two bars marked, both were left out of an average "of the others"."""
    from engines.forge.chart_auto import auto_annotate
    c = auto_annotate({"kind": "bar", "unit": "x", "categories": ["Alder", "Birch", "Cedar", "Dale", "Elm"], "series": [{"name": "Debt", "values": [5.1, 3.4, 2.2, 4.0, 3.2]}]}, {"title": title})
    assert c["value_line"]["label"] == label and c["value_line"]["own"]


def dashes(shapes):
    """For every line, by period: is the piece that leads to it dashed?"""
    chart = next(sh.chart for sh in shapes if sh.has_chart)
    return [[any(d.find(qn("c:idx")).get("val") == str(j) and d.find(qn("c:spPr")).find(".//" + qn("a:prstDash")) is not None for d in ser.findall(qn("c:dPt"))) for j in range(4)]
            for g in chart._chartSpace.iter(qn("c:lineChart")) for ser in g.findall(qn("c:ser"))]


@pytest.mark.parametrize("series", [TWO[:1], TWO])
def test_the_forecast_part_of_a_line_is_dashed(tmp_path, series):
    shapes = page(tmp_path, "Revenue grows to 2027", PLAN, series, kind="line")
    assert dashes(shapes) == [[False, False, True, True]] * len(series)
    chart = next(sh.chart for sh in shapes if sh.has_chart)
    for ser in chart._chartSpace.iter(qn("c:ser")):          # in the colour and the width of its line
        line = ser.find(qn("c:spPr")).find(qn("a:ln"))
        for d in ser.findall(qn("c:dPt")):
            part = d.find(qn("c:spPr")).find(qn("a:ln"))
            assert part.get("w") == line.get("w") and part.find(".//" + qn("a:schemeClr")).get("val") == line.find(".//" + qn("a:schemeClr")).get("val")
    assert not any(map(any, dashes(page(tmp_path, "Revenue grew to 2025", YEARS, series, kind="line"))))
    assert not any(map(any, dashes(page(tmp_path, "Revenue grows to 2027", ["2024E", "2025E", "2026E", "2027E"], series, kind="line"))))
