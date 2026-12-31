"""A plan by workstream, the harder cases: every way to write a date and those that can be read two ways, plans over new year, gates that
stand close or moved, long names, and whether the rows are as high as their words so that the bars stay on them."""
import datetime as dt
import itertools

import pytest
from pptx.oxml.ns import qn

from deck_look import SIDES, IDS, Colours, cells, contrast, items, named, off_the_page, opened, right, save, saying, shapes, tables, words_over_words
import deck as D
from test_deck_look_exhibits_plan import AR, GATES, STREAMS, _bar, _bars, _diamonds, _grid, _plan, _prs, _spans

NAMES = ["Move the stock", "Train the drivers", "Close the hall", "Pay the lease"]


def _dated(dates, **more):
    return {"Sites": [(n, a, b, "Ada") for n, (a, b) in zip(NAMES, dates)], **more}


def _months(slide):
    """The heads over the columns of time, a break within one as a space."""
    table = tables(slide)[0]
    return next(r[-(len(table.columns) - 3):] for r in cells(table) if all(r[-(len(table.columns) - 3):]))


# ------------------------------------------------------------------------------------------------------- reading a date
@pytest.mark.parametrize("text,first,last", [
    ("12 May 2027", (2027, 5, 12), (2027, 5, 12)), ("May 12, 2027", (2027, 5, 12), (2027, 5, 12)), ("the 12th of May 2027", (2027, 5, 12), (2027, 5, 12)),
    ("Wed 12 May 2027", (2027, 5, 12), (2027, 5, 12)), ("2027-05-12", (2027, 5, 12), (2027, 5, 12)), ("14/5/2027", (2027, 5, 14), (2027, 5, 14)),
    ("12.05.2027", (2027, 5, 12), (2027, 5, 12)), ("May 2027", (2027, 5, 1), (2027, 5, 31)), ("May '27", (2027, 5, 1), (2027, 5, 31)), ("05/2027", (2027, 5, 1), (2027, 5, 31)),
    ("end of June 2027", (2027, 6, 30), (2027, 6, 30)), ("mid-June 2027", (2027, 6, 11), (2027, 6, 20)), ("by end of Feb 2028", (2028, 2, 29), (2028, 2, 29)),
    ("week of 4 May 2027", (2027, 5, 4), (2027, 5, 10)), ("Q3 2027", (2027, 7, 1), (2027, 9, 30)), ("3Q27", (2027, 7, 1), (2027, 9, 30)), ("H2 2027", (2027, 7, 1), (2027, 12, 31)),
    ("2027", (2027, 1, 1), (2027, 12, 31)), ("1er mai 2027", (2027, 5, 1), (2027, 5, 1)), ("15 août 2027", (2027, 8, 15), (2027, 8, 15)), ("sept. 2027", (2027, 9, 1), (2027, 9, 30)),
    ("fin juin 2027", (2027, 6, 30), (2027, 6, 30)), ("2e trimestre 2027", (2027, 4, 1), (2027, 6, 30)), ("3. März 2027", (2027, 3, 3), (2027, 3, 3)),
    ("١٥ مايو ٢٠٢٧", (2027, 5, 15), (2027, 5, 15)), ("نهاية مايو 2027", (2027, 5, 31), (2027, 5, 31)), ("الربع الثالث 2027", (2027, 7, 1), (2027, 9, 30)),
    ("النصف الثاني 2027", (2027, 7, 1), (2027, 12, 31))])
def test_a_date_is_read_as_people_write_it(text, first, last):
    _, year, span = D._plan_date(text)
    lo, hi = span(year)
    assert (dt.date.fromordinal(lo), dt.date.fromordinal(hi - 1)) == (dt.date(*first), dt.date(*last))


@pytest.mark.parametrize("text,said", [("4/5/2027", "month as a word"), ("May 27", "a day or a year"), ("31 June 2027", "does not exist"), ("2027-13-01", "does not exist"),
                                       ("FY27", "begins"), ("Q1 FY2027", "begins"), ("Q5 2027", "no date"), ("TBC", "no date"), ("Week 0", "no date"), ("  ", "missing"), ("May or June", "no date")])
def test_a_date_that_can_be_read_two_ways_is_asked_for_and_never_guessed(text, said):
    with pytest.raises(ValueError) as e:
        unit, year, span = D._plan_date(text)
        span(year)
    assert said in str(e.value) and "\n" not in str(e.value)


def test_dates_can_be_given_as_dates(tmp_path):
    days = [(dt.date(2027, 5, 4), dt.date(2027, 5, 17)), (dt.datetime(2027, 5, 11, 9), dt.date(2027, 6, 7)), (dt.date(2027, 6, 1), dt.date(2027, 6, 28))]
    slide, faults, remarks = _plan(tmp_path, _dated(days), [(dt.date(2027, 6, 7), "Board decides")])
    assert (faults, remarks) == ([], []) and _months(slide)[:2] == ["4 May", "11 May"] and items(_prs(slide)) == []


def test_may_12_is_a_day_when_the_others_are_days(tmp_path):
    slide, faults, _ = _plan(tmp_path, _dated([("May 4", "May 27"), ("May 11", "June 5"), ("June 1", "June 26")]), ())
    assert faults == [] and _months(slide)[0] == "4 May"


# --------------------------------------------------------------------------------------------------------------- years
def test_a_plan_over_new_year_takes_the_year_that_is_named(tmp_path):
    slide, faults, _ = _plan(tmp_path, _dated([("Nov 2026", "Jan"), ("Jan", "Feb 2027"), ("Mar 2027", "Mar 2027")]), [("Feb", "Hull runs alone"), ("Dec", "Bank pays")], title="Plan")
    assert faults == [] and _months(slide) == ["Nov", "Dec", "Jan", "Feb", "Mar"] and {"2026", "2027"} <= set(cells(tables(slide)[0])[0])
    _spans(slide, "Move the stock", "Nov", "Jan")
    bank, hull = _diamonds(slide)
    across = _grid(slide)[0]
    assert abs(bank.mx - across["Dec"][1]) < 0.05 and abs(hull.mx - across["Feb"][1]) < 0.05


@pytest.mark.parametrize("dates,said", [([("Nov", "Jan"), ("Jan", "Feb"), ("Mar", "Mar")], "over new year"),
                                        ([("Jan 2026", "Dec 2027"), ("Jan", "Feb"), ("Mar 2027", "Mar 2027")], "say the year"),
                                        ([("Week 1", "Week 4"), ("Week 3", "Week 6"), ("May", "June")], "another way")], ids=["no year", "two years", "weeks and months"])
def test_dates_that_do_not_fit_together_are_one_fault(tmp_path, dates, said):
    _, faults, _ = _plan(tmp_path, _dated(dates), ())
    assert len(faults) == 1 and said in faults[0], faults


def test_months_without_a_year_that_seem_to_run_over_new_year_are_remarked_on(tmp_path):
    order = [("Nov", "Dec"), ("Jan", "Feb"), ("Mar", "Mar")]
    _, faults, remarks = _plan(tmp_path, _dated(order), ())
    assert faults == [] and len([r for r in remarks if "new year" in r]) == 1
    _, faults, remarks = _plan(tmp_path, _dated([(a, b) for a, b in reversed(order)]), ())              # in the order of the months: a long pause, and right
    assert (faults, remarks) == ([], [])


def test_the_year_is_named_once(tmp_path):
    dates = [("Jan 2027", "Mar 2027"), ("Mar 2027", "Jun 2027"), ("Jun 2027", "Aug 2027")]
    said = [sum("2027" in c for r in cells(tables(_plan(tmp_path, _dated(dates), (), title=t)[0])[0]) for c in r) for t in ("Plan for 2027", "Plan")]
    assert said == [0, 1]


def test_many_faults_in_the_dates_are_one_message(tmp_path):
    streams = _dated([("soon", "later"), ("TBC", "May"), ("Jan", "Mar"), ("31 June", "July")])
    _, faults, _ = _plan(tmp_path, streams, ())
    assert len(faults) == 1 and "and 1 more" in faults[0] and '"12 May"' in faults[0] and len(faults[0]) < 500, faults
    _, faults, _ = _plan(tmp_path, {"المواقع": [("نقل المخزون", "قريباً", "مايو", "سارة"), *AR["المواقع"], *AR["الموظفون"]]}, (), {"rtl": True})
    assert len(faults) == 1 and "12 مايو" in faults[0]


# ------------------------------------------------------------------------------------------------------ columns and names
@pytest.mark.parametrize("dates,heads", [
    ([("Week 1", "Week 10"), ("Week 8", "Week 25"), ("Week 30", "Week 40")], ["W1\u20134", "W5\u20138"]), ([("Month 1", "Month 3"), ("Month 2", "Month 6"), ("Month 5", "Month 9")], ["M1", "M2"]),
    ([("Q1 2027", "Q2 2027"), ("Q2 2027", "Q4 2027"), ("Q3 2027", "Q1 2028")], ["Q1", "Q2"]), ([("2027", "2030"), ("2031", "2040"), ("2040", "2060")], ["2027\u201331", "2032\u201336"]),
    ([("1 June 2027", "3 June 2027"), ("4 June 2027", "5 June 2027"), ("6 June 2027", "10 June 2027")], ["1 Jun", "2 Jun"])], ids=["40 weeks", "counted months", "quarters", "34 years", "ten days"])
def test_the_heads_say_what_they_count_and_are_no_figures(tmp_path, dates, heads):
    slide, faults, _ = _plan(tmp_path, _dated(dates), ())
    assert faults == [] and _months(slide)[:2] == heads and 4 <= len(_months(slide)) <= 16 and items(_prs(slide)) == []


def test_twelve_arabic_months_are_written_out_and_whole(tmp_path):
    months = D._PLAN_MONTHS["ar"].split()
    slide, faults, _ = _plan(tmp_path, {"المواقع": [(n, a, b, "سارة") for n, a, b in (("نقل المخزون", months[0], months[4]), ("تدريب السائقين", months[3], months[8]), ("تسليم القاعة", months[7], months[11]))]},
                             [(months[7], "قرار المجلس")], {"rtl": True}, "الخطة")
    row = cells(tables(slide)[0])[0]
    assert faults == [] and row[:12] == months[::-1]
    for cell, column in zip(list(tables(slide)[0].rows[0].cells)[:12], tables(slide)[0].columns):
        run = cell.text_frame.paragraphs[0].runs[0]
        assert D._wide(run.text, run.font.size.pt) <= column.width / 914400


def test_the_heads_are_in_the_language_of_the_dates(tmp_path):
    german, _, _ = _plan(tmp_path, {"Standorte": [("Lager verlegen", "Januar", "März", "Ute"), ("Fahrer schulen", "Februar", "Mai", "Ute"), ("Halle räumen", "Juni", "Oktober", "Ute")]}, ())
    assert _months(german)[2] == "Mär" and _months(german)[9] == "Okt"
    arabic, _, _ = _plan(tmp_path, {"المواقع": [("نقل المخزون", "٤ مايو", "١٥ مايو", "سارة"), ("تدريب السائقين", "١١ مايو", "٥ يونيو", "سارة"), ("تسليم القاعة", "١ يونيو", "٢٦ يونيو", "سارة")]}, (), {"rtl": True})
    assert cells(tables(arabic)[0])[0][-4] == "٤ مايو"


# --------------------------------------------------------------------------------------------------------------- gates
def _over_nothing(slide):
    """The names of the gates cross neither each other, nor the title, nor a line that runs to a gate."""
    lines = [s for s in shapes(slide) if s.shape._element.tag == qn("p:cxnSp") and s.w < 0.01 and s.h > 0.05]
    tags = [s for s in shapes(slide) if s.text and s.shape._element.getparent().tag == qn("p:grpSp")]
    assert tags and words_over_words(slide) == []
    return [(t.text, x.mx) for t in tags for x in lines if t.x + 0.02 < x.mx < t.r - 0.02 and x.y < t.b - 0.02 and x.b > t.y + 0.02]


@pytest.mark.parametrize("look", SIDES, ids=IDS)
@pytest.mark.parametrize("gates", [[(m, f"Board decides on part {i}") for i, m in enumerate(D._PLAN_MONTHS["en"].split()[:8], 1)],
                                   [("Jul", "The supervisory board decides on the lease of the new hall and on the closing of the two old ones")],
                                   [("Jun", "Board decides", "Mar"), ("Jul", "Hull runs alone", "Apr")],
                                   [("30 Apr", "The board decides on the hall in Leeds"), ("9 May", "The bank agrees to the terms"), ("19 May", "The first lorry leaves for Hull")]],
                         ids=["eight", "long", "two that moved", "days apart"])
def test_names_of_gates_have_a_place_of_their_own(tmp_path, look, gates):
    slide, faults, _ = _plan(tmp_path, gates=gates, look=look)
    assert faults == [] and _over_nothing(slide) == [] and off_the_page(_prs(slide)) == []


def test_gates_on_one_day_share_a_diamond(tmp_path):
    slide, faults, _ = _plan(tmp_path, gates=[("Jun", "Board decides"), ("30 June", "Bank agrees")])
    assert faults == [] and len(_diamonds(slide)) == 1 and len(saying(slide, "Board decides, Bank agrees")) == 1


def test_too_many_gates_are_told_and_not_drawn_over_each_other_in_silence(tmp_path):
    _, faults, _ = _plan(tmp_path, gates=[(f"{d} {m}", f"The board and the bank decide on step {m} {d}") for m in ("Jan", "Feb", "Mar", "Apr", "May", "Jun") for d in (5, 12, 19, 26)])
    assert len([f for f in faults if "gates" in f]) == 1, faults


def test_a_gate_that_moved_says_when_it_was(tmp_path):
    slide, faults, _ = _plan(tmp_path, gates=[("Jul", "Hull runs alone", "May")])
    assert faults == [] and len(saying(slide, "(was May)")) == 1 and len(named(slide, "Gate before")) == 1
    slide, faults, _ = _plan(tmp_path, gates=[("Jul", "Hull runs alone", "July")])                                # it did not move
    assert faults == [] and saying(slide, "was") == [] and named(slide, "Gate before") == []


def test_when_all_of_it_comes_after_the_last_gate_nothing_is_grey(tmp_path):
    slide, faults, _ = _plan(tmp_path, _dated([("Mar", "May"), ("Apr", "Jul"), ("Jul", "Aug")]), [("Feb", "Board decides")])
    assert faults == [] and {c for _, c in _bars(slide)} == {D.COLORS["main"]}


def test_the_plan_says_what_its_grey_means_and_nothing_else_is_tinted(tmp_path):
    slide, faults, _ = _plan(tmp_path)
    grey = {c for _, c in _bars(slide)} - {D.COLORS["main"]}
    assert faults == [] and bool(grey) == (len(saying(slide, "grey: not decided yet")) + len(saying(slide, "Grey: not decided yet")) == 1)
    assert grey and named(slide, "Between the gates") == []
    slide, _, _ = _plan(tmp_path, _dated([("Mar", "May"), ("Apr", "Jul"), ("Jul", "Aug")]), [("Feb", "Board decides")])
    assert saying(slide, "not decided yet") == []


def test_a_gate_has_its_name_on_one_line_while_there_is_room(tmp_path):
    slide, faults, _ = _plan(tmp_path, gates=[("Mar", "Board decides on the hall"), ("Jul", "Go or stop for the night shift")])
    said = [s for t in ("Board decides", "Go or stop") for s in saying(slide, t)]
    assert faults == [] and len(said) == 2 and {round(s.h, 2) for s in said} == {round(D._high(D.LABEL), 2)}


# ------------------------------------------------------------------------------------------------ rows as high as their words
LONG = {"Commercial and customer operations": [("Agree prices with the largest", "Jan", "Jun", "Head of property"), ("Write to all the others", "Mar", "May", "Head of sales")],
        "IT": [("Join the stock lists", "Feb", "Aug", "Cem")]}


@pytest.mark.parametrize("look", SIDES, ids=IDS)
@pytest.mark.parametrize("streams", [STREAMS, LONG, {f"Commercial and customer {i}": [("Prepare the new site", "Jan", "Jun", "Ada")] for i in range(14)},
                                     {f"Stream {i}": [(f"Prepare the new site, part {k}", "Jan", "Jun", "Head of property") for k in "ab"] for i in range(7)}],
                         ids=["six", "long names", "fourteen streams", "fourteen tasks"])
def test_no_row_grows_and_every_bar_stays_on_its_task(tmp_path, look, streams):
    """A row that is lower than its words is made higher by the program that shows it, and the bars over it are not."""
    slide, faults, _ = _plan(tmp_path, streams, look=look)
    assert faults == []
    _rows_hold(slide)


def test_rows_hold_their_words_when_the_page_is_full(tmp_path):
    """Then they are as low as they get."""
    tight = 0
    for n in range(4, 15):
        d = D.Deck()
        p = d.page("The hall is handed over in May, once the board has agreed", source="Project office")
        top, low = p.body.rows(3, 1)
        p.plan(top, {"Commercial and customer": [(f"Prepare the new site, part {i + 1}", "Jan", "Jun", "Ada") for i in range(n)]}, gates=GATES[:1], title="Plan for 2027")
        p.text(low, *["The board decides on the hall in April, and Hull runs alone from July, with its own drivers and its own stock list."] * 4)
        faults, _ = save(d, tmp_path / "t.pptx")
        slide = opened(tmp_path / "t.pptx").slides[0]
        _rows_hold(slide)
        tight += not faults and _grid(slide)[1]["Prepare the new site, part 1"][1] - _grid(slide)[1]["Prepare the new site, part 1"][0] < 0.35
    assert tight


def _rows_hold(slide):
    table = tables(slide)[0]
    tall, wide = [r.height / 914400 for r in table.rows], [c.width / 914400 for c in table.columns]
    for i, row in enumerate(table.rows):
        for j, cell in enumerate(row.cells):
            runs = cell.text_frame.paragraphs[0].runs
            if cell.is_spanned:
                continue
            text, size = "".join(r.text for r in runs), runs[0].font.size.pt if runs else float(cell._tc.find(".//" + qn("a:endParaRPr")).get("sz")) / 100
            room = sum(wide[j:j + cell.span_width]) - (cell.margin_left + cell.margin_right) / 914400
            high = sum(tall[i:i + cell.span_height])
            assert max(1, D._lines(text, size, room, bool(runs and runs[0].font.bold))) * size * 1.2 / 72 + (cell.margin_top + cell.margin_bottom) / 914400 <= high + 0.01, text
    tops = list(itertools.accumulate(tall, initial=next(s for s in shapes(slide) if s.name == "Plan").y))
    lines = [(i, r) for i, r in enumerate(cells(table))][-len(_bars(slide)):]
    for (i, _), (bar, _) in zip(lines, sorted(_bars(slide), key=lambda b: b[0].my)):
        assert bar.my == pytest.approx((tops[i] + tops[i + 1]) / 2, abs=0.02)


def test_a_sheet_is_narrower_so_a_long_task_fits_a_page_and_not_a_sheet(tmp_path):
    streams = {**LONG, "IT": [("Join the stock lists of the forty largest", "Feb", "Aug", "Head of systems")]}
    assert _plan(tmp_path, streams)[1] == []
    faults = _plan(tmp_path, streams, look={"paper": "A4"})[1]
    assert len(faults) == 1 and "letters too long" in faults[0], faults


def test_one_letter_too_many_is_one_letter(tmp_path):
    said = set()
    for n in range(28, 48):
        said |= {f.split(" is ")[1].split(" too long")[0] for f in _plan(tmp_path, {**LONG, "IT": [("n" * n, "Feb", "Aug", "Cem")]})[1] if "too long" in f}
    assert "1 letter" in said and "2 letters" in said and "1 letters" not in said, said


def test_the_file_says_where_the_groups_are(tmp_path):
    """Boxes of groups are written once, and a program that moves them goes by those."""
    slide, _, _ = _plan(tmp_path)
    for g in (s for s in slide.shapes if s.name in ("Bars", "Gates")):
        inside = [x for x in g.shapes]
        assert g.left == min(x.left for x in inside) and g.top == min(x.top for x in inside) and g.left + g.width == max(x.left + x.width for x in inside)


# --------------------------------------------------------------------------------------------------------- owners, width, colours
def test_a_task_without_owner_is_named(tmp_path):
    streams = {"Sites": [("Move the stock", "Jan", "Mar", "Ada"), ("Train the drivers", "Feb", "May", None), ("Close the hall", "May", "Jun", "Ben")]}
    slide, faults, remarks = _plan(tmp_path, streams, ())
    assert faults == [] and len(remarks) == 1 and "Train the drivers" in remarks[0] and "None" not in repr(cells(tables(slide)[0]))


def test_no_owner_at_all_leaves_the_column_out(tmp_path):
    slide, _, _ = _plan(tmp_path, {"Sites": [(n, a, b) for n, a, b in (("Move the stock", "Jan", "Mar"), ("Train the drivers", "Feb", "May"), ("Close the hall", "May", "Jun"))]}, ())
    assert "Owner" not in cells(tables(slide)[0])[0] and len(tables(slide)[0].columns) == 2 + 6


def test_a_box_too_narrow_for_the_months_is_told(tmp_path):
    d = D.Deck()
    p = d.page("The hall is handed over in May, once the board has agreed", source="Project office")
    p.plan(p.body.cols(1, 1, 1, 1)[0], STREAMS, title="Plan")
    p.text(p.body.cols(1, 3)[1], "The board has seen the plan.")
    faults, _ = save(d, tmp_path / "n.pptx")
    assert any("too narrow" in f or "letters too long" in f for f in faults), faults


@pytest.mark.parametrize("main", ["F5C400", "F4F4F0", "14213D"], ids=["yellow", "nearly white", "nearly black"])
def test_bars_are_seen_in_every_house_colour(tmp_path, main):
    slide, _, _ = _plan(tmp_path, look={"colors": {"main": main}})
    colours = Colours(_prs(slide))
    for s in shapes(slide):
        if s.name.startswith("Bar, "):
            line = s.shape._element.spPr.find(qn("a:ln"))
            edge = colours.hex(line) if line is not None else None
            assert max(contrast(c, "FFFFFF") for c in (colours.fill(s.shape), edge) if c) >= 1.6, s.name


def test_a_deck_saved_twice_keeps_the_plan_in_place(tmp_path):
    d = D.Deck()
    p = d.page("The hall is handed over in May, once the board has agreed", source="Project office")
    p.plan(p.body, STREAMS, gates=GATES, title="Plan for 2027")
    at = []
    for name in ("a.pptx", "b.pptx"):
        save(d, tmp_path / name)
        at.append([(s.name, round(s.x, 3), round(s.y, 3), round(s.w, 3), round(s.h, 3)) for s in shapes(opened(tmp_path / name).slides[0])])
    assert at[0] == at[1]


def test_a_plan_shares_its_page_with_words(tmp_path):
    d = D.Deck()
    p = d.page("The hall is handed over in May, once the board has agreed", source="Project office")
    top, low = p.body.rows(3, 1)
    p.plan(top, STREAMS, gates=GATES, title="Plan for 2027")
    p.text(low, "The board decides on the hall in April, and Hull runs alone from July.", head="What we ask")
    faults, _ = save(d, tmp_path / "w.pptx")
    slide = opened(tmp_path / "w.pptx").slides[0]
    assert faults == [] and words_over_words(slide) == [] and off_the_page(_prs(slide)) == []
    assert _bar(slide, "Close the old one")[0].b < saying(slide, "What we ask")[0].y


def test_a_figure_of_the_deck_is_written_into_a_task_and_a_gate(tmp_path):
    d = D.Deck()
    d.figures({"drivers": "64", "notice": "90 days"})
    p = d.page("The hall is handed over in May, once the board has agreed", source="Project office")
    p.plan(p.body, _dated([("Jan", "Mar"), ("Feb", "May"), ("May", "Jun")], People=[("Train {drivers} drivers", "Feb", "Apr", "Ben")]), gates=[("Apr", "{notice} on time")], title="Plan for 2027")
    faults, _ = save(d, tmp_path / "f.pptx")
    slide = opened(tmp_path / "f.pptx").slides[0]
    assert faults == [] and "Train 64 drivers" in [c for r in cells(tables(slide)[0]) for c in r] and len(saying(slide, "90 days on time")) == 1


def test_a_whole_status_page_on_a4_raises_nothing(tmp_path):
    """One plan is little for a sheet, and save() says so of any part. With what else such a page holds there is nothing to say."""
    d = D.Deck(paper="A4")
    p = d.page("The move is on time, and the board decides on the hall in April", source="Project office, December 2026")
    top, middle, low = p.body.rows(5, 3, 2)
    p.plan(top, {**STREAMS, "Customers": [("Write to the largest", "Feb", "Mar", "Dora"), ("Move the first orders", "Apr", "Jun", "Dora")]}, gates=GATES, title="Plan for 2027")
    p.table(middle, [["What is open", "Who decides", "By when"], ["The lease of the hall in Leeds", "The board", "April"], ["The shifts from May on", "Ben and the works council", "April"],
                     ["The date on which Hull runs alone", "Cem", "July"], ["The last day of the old stock list", "Cem", "August"], ["Who trains the night shift", "Ben", "May"]], title="What is still open")
    p.bullets(low, "The stock has begun to move to Hull, and nothing was lost on the way.", "The shifts are agreed with one of the two teams, the other answers in April.",
              "The two stock lists are joined in June, a month before Hull runs alone.", head="Where we stand")
    right(d, tmp_path / "w.pptx")
    slide = opened(tmp_path / "w.pptx").slides[0]
    assert words_over_words(slide) == [] and off_the_page(_prs(slide)) == [] and items(_prs(slide)) == []
