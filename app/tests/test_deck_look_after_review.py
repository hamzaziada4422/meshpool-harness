"""What the first review of the page parts found, each case as the reviewer built it: marks that were read as figures, strips that add up and
were called wrong, a series that bears the name of the kit's own sum, and pages whose parts were drawn or judged in two ways."""
import re

import pytest
from pptx.oxml.ns import qn

from deck_look import D, charts, contrast, faint, items, named, opened, plain, save, saying, tables

Deck = D.Deck
YEARS = ["2022", "2023", "2024", "2025"]
WHY = ("The lease was renewed at twice the price", "Two customers left because delivery took longer")
COST = {"Rent": [3, 4, 5, 6], "Pay": [5, 5, 6, 6], "Fuel": [4, 2, 2, 2]}
DRAWN = {
    "line": lambda p, a, m: p.line(a, YEARS, {"Leeds": [4.2, 3.1, 2.4, 1.6], "Hull": [2.1, 2.9, 3.8, 4.4]}, title="Result, EUR m", mark=m),
    "columns": lambda p, a, m: p.bars(a, YEARS, {"Loss": [2.1, 3.4, 5.2, 9.1]}, title="Loss, EUR m", mark=m),
    "stack": lambda p, a, m: p.bars(a, YEARS, COST, title="Cost, EUR m", stacked=True, mark=m),
    "lying": lambda p, a, m: p.bars(a, YEARS, {"Loss": [2.1, 3.4, 5.2, 9.1]}, title="Loss, EUR m", across=True, mark=m),
    "panes": lambda p, a, m: p.bars(a, YEARS, COST, title="Cost, EUR m", split=True, mark=m),
    "scatter": lambda p, a, m: p.scatter(a, {"2022": (3, 0.6), "2023": (7, 4.1), "2024": (8, 1.2), "2025": (2, 3.0)}, x="Ease, 0 to 10", y="Saving, EUR m", mark=m),
}


def _deck(tmp_path, draw, marks=(), panel=True, cols=(3, 2), **kw):
    d = Deck(**kw)
    p = d.page("Leeds costs more than it earns", source="June accounts")
    a, b = p.body.cols(*cols) if panel else (p.body, None)
    draw(p, a, list(marks))
    if panel:
        p.panel(b, *WHY)
    return save(d, tmp_path / "a.pptx")


# ------------------------------------------------------------------------------------------------------------- marks
@pytest.mark.parametrize("kind", DRAWN)
def test_no_reader_of_the_file_takes_the_place_of_a_mark_for_a_figure(tmp_path, kind):
    """The circle over a column is a point of the chart at, say, 18.4363. The check of an answer read "| 1 | | 18.4363 | |" and asked for its source."""
    from meshpool_harness import figures_match, one_review
    from meshpool_harness.agent import honesty
    from meshpool_harness.ui import page_words
    from pptx import Presentation
    got = []
    for marks in ((), ("2023", "2025")):
        _deck(tmp_path, DRAWN[kind], marks)
        shapes = list(Presentation(str(tmp_path / "a.pptx")).slides[0].shapes)
        got.append(([f["line"] for f in honesty.figures([tmp_path / "a.pptx"]) if "|" in f["line"]], [x for x in one_review._on_slide(shapes) if x.startswith("CHART")],
                    [x for s in shapes if getattr(s, "has_chart", False) and s.has_chart for x in page_words._lines(s)], re.findall(r"\d+\.\d\d", figures_match.text_of(tmp_path / "a.pptx")),
                    sorted(items(opened(tmp_path / "a.pptx")))))
    assert got[0] == got[1] and got[0][4]


def test_a_line_that_a_person_named_with_a_number_is_still_read(tmp_path):
    from meshpool_harness.figures_match import shown_series
    _deck(tmp_path, lambda p, a, m: p.line(a, YEARS, {"1": [4, 3, 2, 1], "2": [2, 3, 4, 5]}, title="Result of store, EUR m", mark=m), ["2023"])
    assert [s.name for s in shown_series(charts(opened(tmp_path / "a.pptx").slides[0])[0].plots[0])] == ["1", "2"]


# ------------------------------------------------------------------------------------------------------------- strips
def _strip(tmp_path, *parts):
    return _deck(tmp_path, lambda p, a, m: p.numbers(a.rows(1, 3)[0], *parts), panel=False)[0]


RIGHT = {
    "share under the figure": (("98.5", "On time in 2025, %"), "-", ("97.2", "On time in 2024, %"), "=", ("1.3 pp", "better")),
    "points under the figure": (("98.5%", "2025"), "-", ("97.2%", "2024"), "=", ("1.3", "points better")),
    "hundredths of a percent": (("20", "bps"), "x", ("EUR 500m", "Loans"), "=", ("EUR 1m", "a year")),
    "a share of loans": (("0.8", "% of loans"), "x", ("EUR 500m", "Loans"), "=", ("EUR 4m", "a year")),
    "growth of an index": (("104", "index"), "-", ("100", "index"), "=", ("4%", "growth")),
    "growth of sales": (("EUR 214m", "2025"), "/", ("EUR 190m", "2024"), "=", ("+13%", "growth")),
    "a share among the words": (("400", "jobs"), "-", ("40", "jobs, 10% of all"), "=", ("360", "jobs"))}
WRONG = {
    "share under the figure": (("98.5", "On time in 2025, %"), "-", ("97.2", "On time in 2024, %"), "=", ("5.3 pp", "better")),
    "a share of loans": (("0.8", "% of loans"), "x", ("EUR 500m", "Loans"), "=", ("EUR 9m", "a year")),
    "growth of sales": (("EUR 214m", "2025"), "/", ("EUR 190m", "2024"), "=", ("+31%", "growth"))}


@pytest.mark.parametrize("case", RIGHT)
def test_a_strip_with_its_percent_sign_in_the_words_is_right(tmp_path, case):
    assert not [f for f in _strip(tmp_path, *RIGHT[case]) if "the page says" in f]


@pytest.mark.parametrize("case", WRONG)
def test_and_a_wrong_one_is_told(tmp_path, case):
    assert [f for f in _strip(tmp_path, *WRONG[case]) if "the page says" in f]


# ------------------------------------------------------------------------------------------------------------- a stack
@pytest.mark.parametrize("stacked", [True, "100%"])
@pytest.mark.parametrize("series, parts", [({"Rent": [3, 4, 5, 6], "Total": [4, 3, 4, 4]}, ["Rent", "Total"]), ({**COST, "Total": [12, 11, 13, 14]}, list(COST)), ({**COST, "total": [12, 11, 13, 14]}, list(COST))],
                         ids=["a part", "the sum", "the sum in small letters"])
def test_a_series_named_total_in_a_stack(tmp_path, stacked, series, parts):
    """The kit writes the height of a column as a series of its own named Total, and one that was there already ended in an IndexError."""
    faults, _ = _deck(tmp_path, lambda p, a, m: p.bars(a, YEARS, series, title="Cost, EUR m, and share, %", stacked=stacked), panel=False)
    ch = charts(opened(tmp_path / "a.pptx").slides[0])[0]
    names = [s.name for s in ch.plots[0].series]
    assert not faults and names == parts
    sums = [list(s.values) for plot in list(ch.plots)[1:] for s in plot.series]
    assert sums == ([] if stacked == "100%" else [[sum(c) for c in zip(*(series[n] for n in parts))]])


# ------------------------------------------------------------------------------------------------------------- an Arabic heading
def test_the_pieces_of_an_arabic_heading_are_one_text_and_two_texts_are_two(tmp_path):
    """The heading comes back from the drawn page as "% of" and "% profit margin, of the reve..", with a word cut, and the box of the title
    reaches over it: a right deck had a proved overlap. A text laid over the heading is still one."""
    from meshpool_harness import office_finish
    from pptx import Presentation
    from pptx.util import Inches
    title = "هامش الربح، % من الإيرادات"
    _deck(tmp_path, lambda p, a, m: p.line(a, YEARS, {"هامش الربح": [12, 11, 9, 8]}, title=title), panel=False, rtl=True, font="Arial")

    def over(name):
        return [f["message"] for f in office_finish.check_file(str(tmp_path), name, render=True, request="")["fails"] if "overlaps other text" in f["message"]]
    assert over("a.pptx") == []
    prs = Presentation(str(tmp_path / "a.pptx"))
    head = next(s for s in prs.slides[0].shapes if s.has_text_frame and s.text_frame.text == title)
    box = prs.slides[0].shapes.add_textbox(head.left + head.width - Inches(3), head.top, Inches(3), head.height)
    box.text_frame.text = "التكلفة ارتفعت في كل عام"
    prs.save(str(tmp_path / "b.pptx"))
    assert over("b.pptx")


# ------------------------------------------------------------------------------------------------------------- steps
@pytest.mark.parametrize("look", [{}, {"rtl": True}])
def test_steps_without_headings_keep_the_figure_of_the_first_one(tmp_path, look):
    d = Deck(**look)
    p = d.page("The work is shared out and ends in July", source="Plan of 5 May")
    p.steps(p.body, ("Phase 1", "Pay EUR 3m to the bank", "CFO"), ("Phase 2", "Sell 1,200 pallets", "Head of stores"))
    save(d, tmp_path / "f.pptx")
    prs = opened(tmp_path / "f.pptx")
    assert [c.text for c in tables(prs.slides[0])[0].rows[0].cells][0] == "Phase 1"
    assert sorted(f for _, f in items(prs)) == ["1,200", "EUR 3m"]


# ------------------------------------------------------------------------------------------------------------- pages
def test_the_last_page_of_next_steps_is_not_called_empty_and_an_early_one_is(tmp_path):
    def told(last):
        d = Deck()
        for i in range(3):
            p = d.page(f"Leeds costs more than it earns in part {i + 1}", source="June accounts")
            if i == (2 if last else 1):
                p.steps(p.body, ("12 May", "Call the bank", "CFO"), ("20 May", "Sign the lease", "COO"), ("1 June", "Move the stock", "Head of stores"))
            else:
                p.bars(p.body, YEARS, {"Loss": [2.1, 3.4, 5.2, 9.1]}, title="Loss, EUR m")
        faults, remarks = save(d, tmp_path / "e.pptx")
        return [x for x in faults + remarks if "empty" in x]
    assert told(True) == [] and len(told(False)) == 1
