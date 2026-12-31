"""Right pages with two awkward conditions at once, and sums that look nearly right. Each case came from a saved deck that was
read back or drawn: the legend of close lines, years on the axis of a scatter chart, a point in the corner of its axes, the remarks on a sheet, a lone point
between two gaps, a minus from right to left, the number of a mark in split panes, names that end in a figure, long names beside marks."""
import re
import subprocess

import pytest
from deck_look import D, charts, circles, items, opened, save, shapes

Deck = D.Deck
YEARS = ["2022", "2023", "2024", "2025"]
WHY = ["The lease was renewed at twice the price", "Two customers left because delivery took longer"]


def _page(tmp_path, draw, panel=True, points=(), **kw):
    d = Deck(**kw)
    p = d.page("Leeds costs more than it earns", source="June accounts")
    a, b = p.body.cols(3, 2) if panel else (p.body, None)
    draw(p, a)
    if panel:
        p.panel(b, *(points or WHY))
    faults, remarks = save(d, tmp_path / "h.pptx")
    return opened(tmp_path / "h.pptx"), faults, remarks


# ------------------------------------------------------------------------------------------------------------- scatter
def test_years_on_the_axis_of_a_scatter_chart_have_no_comma(tmp_path):
    prs, _, _ = _page(tmp_path, lambda p, a: p.scatter(a, {"Leeds": (2019, 3), "Hull": (2021, 2), "York": (2024, 9), "Ghent": (2025, 10)}, x="Opened", y="Sales, EUR m"))
    formats = [x.get("formatCode") for x in charts(prs.slides[0])[0]._chartSpace.iter(D.qn("c:numFmt"))]
    figures = [f for _, f in items(prs)]
    assert not [f for f in figures if re.match(r"[12],\d{3}$", f)], figures
    assert formats and "#,##0" not in formats[0], formats


@pytest.mark.parametrize("at", [(0, 0), (10, 0), (0, 10), (10, 10)], ids=str)
def test_a_point_in_the_corner_of_its_axes_keeps_its_name(tmp_path, at):
    _, faults, remarks = _page(tmp_path, lambda p, a: p.scatter(a, {"York": (4, 6), "Hull": (6, 3), "Tienen": at}, x="Ease, 0 to 10", y="Value, 0 to 10"), panel=False)
    assert not [r for r in faults + remarks if "Tienen" in r], (faults, remarks)


# ------------------------------------------------------------------------------------------------------------- on a sheet
@pytest.mark.parametrize("paper", ["", "A4"], ids=["screen", "A4"])
def test_weights_that_miss_a_tenth_are_told_on_every_paper(tmp_path, paper):
    _, faults, remarks = _page(tmp_path, lambda p, a: p.compare(a, ["Leeds", "Hull", "York"], [("Cost", 8, 4, 3), ("Access", 1, 4, 3), ("Staff", 7, 4, 3)], weights=[50, 30, 10]),
                               panel=False, **({"paper": paper} if paper else {}))
    assert [x for x in faults + remarks if "90" in x], (faults, remarks)


# ------------------------------------------------------------------------------------------------------------- lines
def test_a_lone_point_between_two_gaps_is_drawn(tmp_path):
    prs, _, _ = _page(tmp_path, lambda p, a: p.line(a, YEARS, {"Hull": [1, 2, 3, 4], "Leeds": [None, 2.5, None, 3.2]}, title="Cash, EUR m"))
    leeds = list(charts(prs.slides[0])[0]._chartSpace.iter(D.qn("c:ser")))[1]
    assert {m.get("val") for m in leeds.iter(D.qn("c:symbol"))} - {"none"}, "no line joins the two values of Leeds and no dot shows them"


@pytest.mark.parametrize("names", [("Phase 1", "Phase 2"), ("2024", "2025")], ids=["phases", "years"])
def test_a_name_that_ends_in_a_figure_does_not_run_into_its_value(tmp_path, names):
    """"Phase 2 12" reads as one name or as 212: the name and the value at the end of a line need more than a space between them."""
    prs, _, _ = _page(tmp_path, lambda p, a: p.line(a, ["Q1", "Q2", "Q3", "Q4"], dict(zip(names, ([1, 2, 3, 4], [2, 5, 9, 12]))), title="Orders, thousand"))
    both = [x for x in charts(prs.slides[0])[0]._chartSpace.iter(D.qn("c:dLbl")) if all((e := x.find(D.qn("c:" + k))) is not None and e.get("val") == "1" for k in ("showSerName", "showVal"))]
    assert not [x for x in both if (x.findtext(D.qn("c:separator")) or " ").strip(" ") == ""]


CLOSE = {"Leeds": [1, 2, 3, 4], "Hull": [1, 2.1, 3.1, 4.02], "York": [1, 2, 3, 3.98], "Limit": [4] * 4}


@pytest.mark.parametrize("paper", ["", "A4"], ids=["screen", "A4"])
@pytest.mark.parametrize("mark", [None, ["2024"]], ids=["no mark", "mark"])
def test_the_legend_of_close_lines_is_written_once_and_holds_no_mark(tmp_path, paper, mark):
    """Lines that end close together under a limit keep their legend. Two c:manualLayout in one c:layout break the format of the file, and
    a mark's own series must not stand in the legend as "1"."""
    d = Deck(paper=paper)
    p = d.page("Cash is close to the limit in all three", source="June accounts")
    a, b = p.body.rows(3, 1) if paper else p.body.cols(3, 2)
    p.line(a, YEARS, CLOSE, title="Cash, EUR m", **({"mark": mark} if mark else {}))
    p.panel(b, *WHY)
    save(d, tmp_path / "h.pptx")
    space = charts(opened(tmp_path / "h.pptx").slides[0])[0]._chartSpace
    legend = space.find(".//" + D.qn("c:legend"))
    hidden = {e.find(D.qn("c:idx")).get("val") for e in legend.findall(D.qn("c:legendEntry"))}
    listed = ["".join(v.text for v in s.find(D.qn("c:tx")).iter(D.qn("c:v"))) for s in space.iter(D.qn("c:ser")) if s.find(D.qn("c:idx")).get("val") not in hidden]
    assert [len(x.findall(D.qn("c:manualLayout"))) for x in legend.iter(D.qn("c:layout"))] in ([], [1])
    assert not [n for n in listed if n.isdigit()], listed


# ------------------------------------------------------------------------------------------------------------- right to left
def test_a_minus_stays_before_its_figure_from_right_to_left(tmp_path):
    """Between Arabic words a minus is drawn behind the figure, unless its line runs from left to right or a mark holds it."""
    d = Deck(rtl=True)
    p = d.page("مصنع الجيزة يكلف أكثر مما يربح", source="حسابات يونيو")
    p.numbers(p.body, ("-35%", "وقت التسليم", ""), ("8%", "النمو", ""))
    save(d, tmp_path / "h.pptx")
    for s in shapes(opened(tmp_path / "h.pptx").slides[0]):
        for para in s.shape.text_frame.paragraphs if s.shape.has_text_frame else ():
            if "35%" in para.text:
                held = para.text[0] in "\u200e\u202a\u2066"
                assert held or para._p.pPr is None or para._p.pPr.get("rtl") in (None, "0"), repr(para.text)
                return
    raise AssertionError("the figure is not on the page")


# ------------------------------------------------------------------------------------------------------------- the trace
def test_the_number_of_a_mark_in_split_panes_is_no_figure(tmp_path):
    prs, _, _ = _page(tmp_path, lambda p, a: p.bars(a, YEARS, {"Rent": [4, 5, 6, 7], "Pay": [21, 22, 23, 24], "Fuel": [11, 12, 13, 14]}, title="Cost, EUR m", split=True, mark=["Rent", "Pay"]), points=[{"Rent": "It doubled", "Pay": "The wage deal"}])
    assert circles(prs.slides[0]) and "1" not in [f for _, f in items(prs)], items(prs)


# ------------------------------------------------------------------------------------------------------------- strips
def _strip(tmp_path, *parts):
    d = Deck()
    p = d.page("Leeds costs more than it earns", source="June accounts")
    top, low = p.body.rows(1, 3)
    p.numbers(top, *parts)
    p.bars(low, YEARS, {"Loss": [2.1, 3.4, 5.2, 9.1]}, title="Loss, EUR m")
    return save(d, tmp_path / "h.pptx")


@pytest.mark.parametrize("a, by, b, end", [("EUR 120m", "-", "EUR 100m", "EUR 40m"), ("38%", "-", "29%", "7 points")], ids=["millions", "points"])
def test_a_strip_that_misses_its_sum_is_told(tmp_path, a, by, b, end):
    faults, _ = _strip(tmp_path, (a, "First", ""), by, (b, "Second", ""), "=", (end, "Left", ""))
    assert faults


@pytest.mark.parametrize("a, by, b, end", [
    ("EUR 120m", "-", "EUR 100m", "EUR 20m"), ("38%", "-", "29%", "9 points"), ("EUR 8.9m", "-", "EUR 10.5m", "(EUR 1.6m)"), ("1,200", "x", "EUR 14", "EUR 17k"),
    ("EUR 100m", "+", "5%", "EUR 105m"), ("INR 45 lakh", "+", "INR 55 lakh", "INR 1 crore"), ("8,9 M€", "-", "1,6 M€", "7,3 M€")],
    ids=["millions", "points", "brackets", "thousands", "growth", "lakh and crore", "decimal commas"])
def test_a_strip_that_adds_up_is_left_alone(tmp_path, a, by, b, end):
    assert _strip(tmp_path, (a, "First", ""), by, (b, "Second", ""), "=", (end, "Left", "")) == ([], [])


# ------------------------------------------------------------------------------------------------------------- long names
@pytest.mark.parametrize("name", ["Ghent", "Distribution centre at Ghent north with the second hall and yard"], ids=["short", "long"])
def test_marks_stay_off_the_names_as_drawn(tmp_path, name):
    """Bars that lie down, a loss among them, and one long name: the page as LibreOffice draws it."""
    fitz = pytest.importorskip("fitz")
    prs, _, _ = _page(tmp_path, lambda p, a: p.bars(a, ["Leeds", "Hull", "York", name], {"Saving": [4.1, -1.2, .6, 9.3]}, title="Saving, EUR m", across=True, mark=["Hull", "York"]), points=[{"Hull": "It took over the work", "York": "It moved in spring"}])
    subprocess.run(["soffice", f"-env:UserInstallation=file://{tmp_path}/office", "--headless", "--convert-to", "pdf", "--outdir", str(tmp_path), str(tmp_path / "h.pptx")],
                   check=True, capture_output=True, timeout=180)
    words = [(w[4], *(v / 72 for v in w[:4])) for w in fitz.open(tmp_path / "h.pdf")[0].get_text("words")]
    assert {"Hull", "0.6"} <= {w[0] for w in words}, words
    over = [(n, w[0]) for n, found in circles(prs.slides[0]).items() for c in found for w in words
            if w[0] != str(n) and min(c.r, w[3]) - max(c.x, w[1]) > 0.03 and min(c.b, w[4]) - max(c.y, w[2]) > 0.05]
    assert over == [], over
