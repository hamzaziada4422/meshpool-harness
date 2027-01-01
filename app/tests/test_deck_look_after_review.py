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
    if panel:                                                # numbers stand only where the panel names what is marked
        p.panel(b, dict(zip(marks, WHY)) if len(marks) > 1 else WHY)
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
    prs.slides[0].shapes.title.text_frame.text = "انخفض هامش الربح من الإيرادات"          # a title that has the words of the heading
    prs.save(str(tmp_path / "c.pptx"))
    assert over("c.pptx") == []
    head = next(s for s in prs.slides[0].shapes if s.has_text_frame and s.text_frame.text == title)
    box = prs.slides[0].shapes.add_textbox(head.left + head.width - Inches(3), head.top, Inches(3), head.height)
    box.text_frame.text = "التكلفة ارتفعت في كل عام"
    prs.save(str(tmp_path / "b.pptx"))
    assert over("b.pptx")


# ------------------------------------------------------------------------------------------------------------- marks on one part
def _alone(tmp_path, draw, marks=(), **kw):
    faults, remarks = _deck(tmp_path, draw, marks, **kw)
    return opened(tmp_path / "a.pptx").slides[0], faults, remarks


@pytest.mark.parametrize("rtl", [False, True])
@pytest.mark.parametrize("stacked", [True, "100%", False])
def test_the_number_of_one_part_stands_at_that_part_and_its_series_alone_is_loud(tmp_path, stacked, rtl):
    """mark=("2024", "Rent") put the circle over the sum of the column, and gave the accent to another series."""
    slide, faults, _ = _alone(tmp_path, lambda p, a, m: p.bars(a, YEARS, COST, title="Cost, EUR m", stacked=stacked, mark=m), [("2024", "Rent"), ("2025", "Rent")], rtl=rtl)
    ch, = charts(slide)
    dots = named(slide, "Mark")
    assert faults == [] and [d.text for d in dots] == ["1", "2"]
    loud = {s.name: {c.get("val") for q in s._element.findall(qn("c:dPt")) for c in q.iter(qn("a:schemeClr"))} for s in ch.plots[0].series}
    assert loud == {"Rent": {"accent1"}, "Pay": set(), "Fuel": set()}                              # the two marked parts have the accent, and all others step back to grey
    assert not {s.format.fill.fore_color.theme_color for s in ch.plots[0].series} & {D.MAIN, D.DARK}
    frame, = named(slide, "Chart")
    if stacked:                                              # Rent is the lowest part of its column
        assert all(d.my > frame.y + 0.5 * frame.h for d in dots)
    assert dots[0].mx < dots[1].mx
    assert not [1 for d in dots for t in named(slide, "Name") if d.x < t.r and t.x < d.r and d.y < t.b and t.y < d.b]


# ------------------------------------------------------------------------------------------------------------- limits
@pytest.mark.parametrize("more", [{}, {"stacked": True}])
def test_a_limit_over_lying_bars_is_a_dashed_line_and_no_bar(tmp_path, more):
    series = {"2024": [4.1, 3.7, 2.0], "2025": [5.0, 3.7, 3.0], "Limit": [9.5, 9.5, 9.5]}
    slide, faults, _ = _alone(tmp_path, lambda p, a, m: p.bars(a, ["Leeds", "Hull", "York"], series, title="EBITDA, EUR m", across=True, mark=m, **more), [("Leeds", "2025"), "Limit"])
    ch, = charts(slide)
    assert faults == [] and [s.name for s in ch.plots[0].series] == ["2024", "2025"]
    tag, = named(slide, "Limit")
    assert plain(tag.text) == "Limit 9.5" and [d.text for d in named(slide, "Mark")] == ["1", "2"]
    lines = [x for x in slide.shapes._spTree.iter(qn("a:prstDash")) if x.get("val") == "dash"]
    assert lines and 9.5 < ch.value_axis.maximum_scale
    dot = named(slide, "Mark")[1]
    assert abs(dot.my - tag.my) < 0.05 and dot.x >= tag.r - 0.02


def test_the_line_of_a_limit_leaves_a_gap_for_a_figure(tmp_path):
    slide, faults, _ = _alone(tmp_path, lambda p, a, m: p.bars(a, ["Leeds", "Hull", "York"], {"EBITDA": [5.0, 3.9, 2.0], "Limit": [4, 4, 4]}, title="EBITDA, EUR m", across=True))
    assert faults == [] and sum(x.tag == qn("p:cxnSp") for x in slide.shapes._spTree.iter()) == 2


@pytest.mark.parametrize("series", [{"Value": [(167, 211), (178, 222), (150, 190)], "Offer": [186] * 3}, {"Low": [167, 178, 150], "Offer": [186] * 3}])
def test_a_limit_laid_over_the_chart_is_a_figure_like_any_other(tmp_path, series):
    """An offer of 186 where the workbook says 176 stood on the slide, and the check of the figures said "All 6 figures traced"."""
    _deck(tmp_path, lambda p, a, m: p.bars(a, ["Peers", "Past deals", "Cash flow"], series, title="Value, EUR m", across=True, mark=m), ["Offer"])
    prs = opened(tmp_path / "a.pptx")
    seen = [x for x in D._slide_items(prs) if x.shown == "186"]
    assert [(x.label, x.value, x.cur) for x in seen] == [("Offer", 186e6, "EUR")]
    assert len(D._slide_items(prs)) == sum(2 if isinstance(v, tuple) else 1 for v in next(iter(series.values()))) + 1


# ------------------------------------------------------------------------------------------------------------- thin parts
def test_figures_that_a_stack_has_no_room_for_are_told(tmp_path):
    parts = {"Staff": [5.9, 7.1], "Buildings": [1.5, 1.6], "Food": [0.1, 0.1]}
    _, faults, remarks = _alone(tmp_path, lambda p, a, m: p.bars(a, ["2022", "2025"], parts, title="Cost, EUR m", stacked=True), panel=False)
    assert faults == [] and len([r for r in remarks if "Food: 2022, 2025" in r and "Staff" not in r]) == 1
    _, _, remarks = _alone(tmp_path, lambda p, a, m: p.bars(a, YEARS, COST, title="Cost, EUR m", stacked=True), panel=False)
    assert not [r for r in remarks if "thin parts" in r]


# ------------------------------------------------------------------------------------------------------------- comparisons
def _compared(tmp_path, rows, main="1F6F68", **kw):
    d = Deck(colors={"main": main})
    d.options("Renew Leeds", "Buy Hull", "Move to York")
    p = d.page("Renew Leeds: it costs least", source="Offers")
    p.compare(p.body, ["Renew Leeds", "Buy Hull", "Move to York"], rows, **kw)
    assert save(d, tmp_path / "c.pptx")[0] == []
    return opened(tmp_path / "c.pptx")


def test_the_options_of_a_comparison_stand_alike_and_only_the_pick_has_a_colour(tmp_path):
    t, = tables(_compared(tmp_path, [("What it costs", "EUR 5m", "EUR 9m", "eight weeks"), ("Risk", "Rent rises", "Long build", "Staff leave")], pick="Renew Leeds").slides[0])
    assert len({t.cell(i, c).text_frame.paragraphs[0].alignment for i in range(3) for c in (1, 2, 3)}) == 1
    inks = [t.cell(0, c).text_frame.paragraphs[0].runs[0].font.color.theme_color for c in (1, 2, 3)]
    assert inks == [D.MAIN, D.INK, D.INK]


@pytest.mark.parametrize("main", ["000000", "0B1F3A", "1F6F68", "7F7F7F", "FFD400", "C2571A"])
def test_every_mark_of_a_scored_comparison_can_be_read(tmp_path, main):
    prs = _compared(tmp_path, [("Cost", 9, 4, 3), ("Access", 6, 7, 3), ("Staff", 7, 5, 10)], main, weights=[50, 30, 20])
    assert faint(prs) == []


# ------------------------------------------------------------------------------------------------------------- right to left
def test_a_sign_stays_before_its_figure_from_right_to_left(tmp_path):
    """A renderer draws "\u221235%" as "35%\u2212" in such a line."""
    d = Deck(rtl=True)
    p = d.page("انخفض الربح بنسبة -35% هذا العام", source="حسابات يونيو")
    p.table(p.body, [["البند", "2025"], ["الربح", "-6.0"], ["التغير", "+3%"], ["مبيعات 2024-2025", "9.1"]])
    save(d, tmp_path / "s.pptx")
    prs = opened(tmp_path / "s.pptx")
    cells = [c.text for r in tables(prs.slides[0])[0].rows for c in r.cells]
    assert "\u200e\u22126.0" in cells and "\u200e+3%" in cells and "مبيعات 2024-2025" in [c.replace("\u2060", "") for c in cells]
    assert "\u200e" in prs.slides[0].shapes.title.text_frame.text
    assert {"-6.0", "+3%", "9.1"} <= {f.replace("\u200e", "") for _, f in items(prs)}


@pytest.mark.parametrize("ends,turned", [(("2024", "2025"), False), (("Budget", "Actual"), True)])
def test_a_bridge_over_time_runs_as_the_lines_beside_it(tmp_path, ends, turned):
    slide, faults, _ = _alone(tmp_path, lambda p, a, m: p.bridge(a, [(ends[0], 10.5), ("Price", -1.6), ("Cost", 0.8), (ends[1], 9.7)], title="EBITDA, EUR m"), rtl=True)
    assert faults == [] and charts(slide)[0].category_axis.reverse_order is turned


# ------------------------------------------------------------------------------------------------------------- steps
@pytest.mark.parametrize("look", [{}, {"rtl": True}])
def test_steps_without_headings_keep_the_figure_of_the_first_one(tmp_path, look):
    d = Deck(**look)
    p = d.page("The work is shared out and ends in July", source="Plan of 5 May")
    p.steps(p.body, ("Phase 1", "Pay EUR 3m to the bank", "CFO"), ("Phase 2", "Sell 1,200 pallets", "Head of stores"))
    save(d, tmp_path / "f.pptx")
    prs = opened(tmp_path / "f.pptx")
    assert [c.text for c in tables(prs.slides[0])[0].rows[0].cells][-1 if look else 0] == "Phase 1"          # from the right the kit turns the columns itself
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


# ------------------------------------------------------------------------------------------------------------- small
def test_a_range_whose_ends_round_alike_says_a_decimal(tmp_path):
    slide, _, _ = _alone(tmp_path, lambda p, a, m: p.bars(a, ["Peers", "Deals"], {"Value": [(162.5, 163.2), (150, 190)]}, title="Value, EUR m"), panel=False)
    shown = [f.get("formatCode") for labels in charts(slide)[0]._chartSpace.iter(qn("c:dLbls")) for f in labels.iter(qn("c:numFmt"))]
    assert shown and all(f.startswith("#,##0.0") for f in shown)


def test_the_circles_grow_with_the_type_of_a_wall(tmp_path):
    small = named(_alone(tmp_path, DRAWN["lying"], ["2023", "2025"])[0], "Mark")[0]
    large = named(_alone(tmp_path, DRAWN["lying"], ["2023", "2025"], paper="wall")[0], "Mark")[0]
    assert large.h > 1.5 * small.h


def test_a_mark_that_is_no_row_is_told_with_the_rows(tmp_path):
    faults, _ = _deck(tmp_path, lambda p, a, m: p.table(a, [["", "2025"], ["Leeds", "4.1"], ["Hull", "3.0"]], title="EBITDA, EUR m", mark=["York"]))
    assert any("no such row: it has Leeds, Hull" in f for f in faults), faults


def test_small_figures_beside_a_long_part_are_told_with_a_cure_that_works(tmp_path):
    """The advice was to give "the chart" the whole width, on a page without any chart."""
    def page(p, a, b):
        p.numbers(a, ("EUR 3.4m", "Loss in 2025", "two sites"), ("38", "People at both sites", ""))
        p.reasons(b, ("The rent ends in June", "Both leases end on 30 June 2026 and need no notice."), ("The orders move to Leeds", "Leeds has room for the 1,200 orders a week."),
                  ("The staff can follow", "26 of 38 have said that they would move."))
    said = []
    for way, how in (("cols", (2, 1)), ("rows", (1, 3))):              # in a narrow column they stand under each other and fill it
        d = Deck()
        p = d.page("Two sites carry the loss and both can be closed by June", source="Accounts, 2025")
        page(p, *getattr(p.body, way)(*how))
        said.append(d.save(tmp_path / f"{way}.pptx"))
    assert len(said[0]) == 1 and "p.body.rows(1, 3)" in said[0][0][1] and "chart" not in said[0][0][1] and not said[1], said


@pytest.mark.parametrize("last,heads", [(12, ["12 May"]), (13, ["12 May", "13 May"]), (14, ["12 May", "13 May", "14 May"]), (15, ["12 May", "13 May", "14 May", "15 May"])])
def test_a_plan_of_a_few_days_has_a_head_for_each_day(tmp_path, last, heads):
    """12 to 14 May had the one head "12 May", in the middle of a week."""
    d = Deck()
    p = d.page("The office moves in May", source="Plan of the move, 2026")
    p.plan(p.body, {"Move": [("Pack the archive", "12 May 2026", "12 May 2026", "COO"), ("Load the vans", "12 May 2026", f"{last} May 2026", "COO"), ("Unpack in Leeds", f"{last} May 2026", f"{last} May 2026", "CFO")]})
    d.save(tmp_path / "a.pptx")
    table = next(s.table for s in d.prs.slides[0].shapes if s.has_table)
    assert [c.text for row in list(table.rows)[:2] for c in row.cells if c.text.endswith(" May")] == heads
