"""A plan by workstream: who does what from when to when, and the dates on which somebody decides. The bars lie over a table, so
they are checked by where they stand: over the columns of their months and in the row of their task."""
import re

import pytest
from pptx.enum.shapes import MSO_SHAPE, MSO_SHAPE_TYPE
from pptx.oxml.ns import qn

from deck_look import (IDS, SIDES, Colours, cells, drawn_right, faint, items, named, off_the_page, opened, plain, right, save, saying, shapes, tables,
                       words_over_words)
import deck as D
from deck import Deck

STREAMS = {"Sites": [("Move the stock to Hull", "Jan", "Mar", "Ada"), ("Hand over the hall", "Apr", "May", "Ada")],
           "People": [("Agree the new shifts", "Feb", "Apr", "Ben"), ("Train the drivers", "May", "Jul", "Ben")],
           "Systems": [("Join the two stock lists", "Mar", "Jun", "Cem"), ("Close the old one", "Aug", "Aug", "Cem")]}
GATES = [("Apr", "Board decides on the hall"), ("Jul", "Hull runs alone")]


def _full(said):
    return [f for f in said if "empty" not in f and "fills only" not in f]


def _plan(tmp_path, streams=STREAMS, gates=GATES, look=None, title="Plan for 2027"):
    d = Deck(**(look or {}))
    p = d.page("The hall is handed over in May, once the board has agreed", source="Project office, December 2026")
    p.plan(p.body, streams, gates=gates, title=title)
    faults, remarks = save(d, tmp_path / "p.pptx")
    slide = opened(tmp_path / "p.pptx").slides[0]
    slide.made = p.made
    return slide, _full(faults), _full(remarks)


def _prs(slide):
    return slide.part.package.presentation_part.presentation


def _grid(slide):
    """({text of a head cell: (left, right)}, {text of any cell: (top, bottom)}) in inches, by the widths and heights in the file."""
    table, frame = tables(slide)[0], next(s for s in shapes(slide) if getattr(s.shape, "has_table", False) and s.shape.has_table)
    xs, ys = [frame.x], [frame.y]
    for c in table.columns:
        xs.append(xs[-1] + c.width / 914400)
    for r in table.rows:
        ys.append(ys[-1] + r.height / 914400)
    across, down = {}, {}
    for i, row in enumerate(table.rows):                     # where each stands on the page, which from right to left is not the order in which it is read
        for j, text in enumerate(plain(c.text) for c in row.cells):
            if text:
                across.setdefault(text, (xs[j], xs[j + 1]))
                down.setdefault(text, (ys[i], ys[i + 1]))
    return across, down


def _bars(slide):
    """[(box, colour)] of the bars: filled shapes without words that lie in the row of a task."""
    colours, table = Colours(_prs(slide)), next(s for s in shapes(slide) if getattr(s.shape, "has_table", False) and s.shape.has_table)
    kinds = (MSO_SHAPE.RECTANGLE, MSO_SHAPE.ROUNDED_RECTANGLE)
    out = [(s, colours.fill(s.shape)) for s in shapes(slide) if s.shape.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE and s.shape.auto_shape_type in kinds and not s.text]
    return [(s, c) for s, c in out if c in (D.COLORS["main"], D.COLORS["muted"]) and s.h < 0.5 and table.y < s.my < table.b + 0.05]


def _bar(slide, task):
    top, bottom = _grid(slide)[1][task]
    mine = [b for b in _bars(slide) if top - 0.01 <= b[0].y and b[0].b <= bottom + 0.01]
    assert len(mine) == 1, (task, len(mine))
    return mine[0]


def _spans(slide, task, first, last):
    """The bar of the task lies over the columns from first to last, and no further."""
    across, (bar, _) = _grid(slide)[0], _bar(slide, task)
    left, right_ = min(across[first][0], across[last][0]), max(across[first][1], across[last][1])
    wide = across[first][1] - across[first][0]
    assert left - 0.02 <= bar.x <= left + 0.3 * wide and right_ - 0.3 * wide <= bar.r <= right_ + 0.02, (task, (bar.x, bar.r), (left, right_))


def _diamonds(slide):
    return sorted((s for s in shapes(slide) if s.shape.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE and s.shape.auto_shape_type == MSO_SHAPE.DIAMOND), key=lambda s: s.x)


def _periods(slide):
    """The heads of the columns of time, as they stand from left to right."""
    across = _grid(slide)[0]
    heads = {c for c in cells(tables(slide)[0])[0] if c}
    tasks = {c for row in cells(tables(slide)[0])[1:] for c in row}
    return [h for h in sorted(heads - tasks, key=lambda h: across[h][0]) if re.search(r"\d|^\w{3,9}\.?$", h) and not re.match(r"(?i)(work)?stream|task|owner|who|what", h)]


# --------------------------------------------------------------------------------------------------------- bars and gates
def test_the_bars_lie_in_the_row_of_their_task_and_over_its_months(tmp_path):
    slide, faults, remarks = _plan(tmp_path)
    assert (faults, remarks) == ([], [])
    said = [c for r in cells(tables(slide)[0]) for c in r]
    assert all(w in said for w in ("Sites", "People", "Systems", "Ada", "Ben", "Cem")) and said.count("Sites") == 1
    assert _periods(slide) == ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug"]
    for tasks in STREAMS.values():
        for task, start, end, _ in tasks:
            _spans(slide, task, start, end)
    assert len(_bars(slide)) == 6 and off_the_page(_prs(slide)) == [] and faint(_prs(slide)) == []


@pytest.mark.parametrize("gate", ["Board decides on the hall", "Hall opens", "Contract signed"])
def test_all_bars_have_one_colour_whatever_the_gate_is(tmp_path, gate):
    """Work after the last gate was grey, and the page said "not decided yet": after an opening or a signature that is untrue, and nobody had written it."""
    slide, _, _ = _plan(tmp_path, gates=[("Apr", gate)])
    assert {c for _, c in _bars(slide)} == {D.COLORS["main"]} and saying(slide, "decided yet") == []


def test_a_gate_is_a_dark_diamond_with_a_dashed_line_and_its_words(tmp_path):
    slide, faults, _ = _plan(tmp_path)
    colours, across, table = Colours(_prs(slide)), _grid(slide)[0], next(s for s in shapes(slide) if getattr(s.shape, "has_table", False) and s.shape.has_table)
    stones = _diamonds(slide)
    lines = [s for s in shapes(slide) if s.shape._element.tag == qn("p:cxnSp") and s.shape._element.find(".//" + qn("a:prstDash")) is not None and s.shape._element.find(".//" + qn("a:prstDash")).get("val") != "solid"]
    assert faults == [] and len(stones) == len(lines) == 2
    from deck_look import lum
    for stone, month, line in zip(stones, ("Apr", "Jul"), sorted(lines, key=lambda s: s.x)):
        assert across[month][0] - 0.12 <= stone.mx <= across[month][1] + 0.12 and lum(colours.fill(stone.shape)) < 0.1
        assert line.mx == pytest.approx(stone.mx, abs=0.03) and line.h > 0.7 * table.h
    for _, words in GATES:
        assert sum(words in " ".join(s.text.split()) for s in shapes(slide)) == 1
    assert words_over_words(slide) == []


def test_the_bars_and_the_gates_can_be_moved_as_one(tmp_path):
    slide, _, _ = _plan(tmp_path)
    groups = [sh for sh in slide.shapes if sh.shape_type == MSO_SHAPE_TYPE.GROUP]
    inside = [x._element for g in groups for x in g.shapes]
    assert all(b.shape._element in inside for b, _ in _bars(slide)) and all(s.shape._element in inside for s in _diamonds(slide))
    assert all(g.name and not re.match(r"Group \d", g.name) for g in groups)


def test_a_gate_that_moved_shows_where_it_was(tmp_path):
    slide, faults, _ = _plan(tmp_path, gates=[("Jul", "Hull runs alone", "May")])
    across, stones, colours = _grid(slide)[0], _diamonds(slide), Colours(_prs(slide))
    assert faults == [] and len(stones) == 2
    old, new = stones
    assert across["May"][0] - 0.12 <= old.mx <= across["May"][1] + 0.12 and across["Jul"][0] - 0.12 <= new.mx <= across["Jul"][1] + 0.12
    hollow = colours.fill(old.shape)
    assert hollow in (None, colours.page(slide)) and colours.fill(new.shape) not in (None, colours.page(slide))


def test_gates_that_stand_close_do_not_run_into_each_other(tmp_path):
    slide, faults, _ = _plan(tmp_path, gates=[("Apr", "The board decides on the hall in Leeds"), ("May", "The bank agrees to the new terms"), ("Jul", "Hull runs alone")])
    assert faults == [] and words_over_words(slide) == [] and len(_diamonds(slide)) == 3


def test_a_plan_without_gates_is_fine(tmp_path):
    slide, faults, remarks = _plan(tmp_path, gates=())
    assert (faults, remarks) == ([], []) and _diamonds(slide) == [] and {c for _, c in _bars(slide)} == {D.COLORS["main"]}


# ----------------------------------------------------------------------------------------------------------------- time
@pytest.mark.parametrize("dates,first,last,least", [
    ([("4 May", "15 May"), ("11 May", "5 June"), ("1 June", "26 June")], None, None, 6),
    ([("Week 1", "Week 3"), ("Week 2", "Week 5"), ("Week 4", "Week 8")], "1", "8", 8),
    ([("January 2027", "March 2027"), ("March 2027", "June 2027"), ("June 2027", "August 2027")], "Jan", "Aug", 8),
    ([("Nov 2026", "Jan 2027"), ("Dec 2026", "Mar 2027"), ("Feb 2027", "Apr 2027")], "Nov", "Apr", 6),
    ([("Q1 2027", "Q3 2027"), ("Q2 2027", "Q1 2028"), ("Q4 2027", "Q4 2028")], "Q1", "Q4", 8),
    ([("2027", "2028"), ("2028", "2030"), ("2030", "2032")], "2027", "2032", 6),
    ([("January 2027", "December 2027"), ("June 2027", "June 2028"), ("July 2028", "December 2029")], None, None, 4),
], ids=["days", "weeks", "months", "over new year", "quarters", "years", "three years in months"])
def test_the_columns_are_four_to_sixteen_periods(tmp_path, dates, first, last, least):
    names = ["Move the stock", "Train the drivers", "Close the hall"]
    slide, faults, _ = _plan(tmp_path, {"Sites": [(n, a, b, "Ada") for n, (a, b) in zip(names, dates)]}, gates=())
    table, bars = tables(slide)[0], [_bar(slide, n)[0] for n in names]
    n = len(table.columns) - 3
    assert faults == [] and least <= n <= 16
    if first:
        heads = next(r[-n:] for r in cells(table) if all(r[-n:]))                        # the years may stand in a row above
        assert first in heads[0] and last in heads[-1], heads
    assert bars[0].x < bars[1].x < bars[2].x and bars[0].r < bars[1].r < bars[2].r
    frame = next(s for s in shapes(slide) if getattr(s.shape, "has_table", False) and s.shape.has_table)
    assert bars[2].r <= frame.r + 0.02
    wide = table.columns[len(table.columns) - 1].width / 914400
    assert frame.r - bars[2].r < wide                                                    # the last one ends in the last column


AR = {"المواقع": [("نقل المخزون", "يناير", "مارس", "سارة"), ("تسليم القاعة", "أبريل", "مايو", "سارة")], "الموظفون": [("الاتفاق على الورديات", "فبراير", "أبريل", "عمر"), ("تدريب السائقين", "مايو", "يوليو", "عمر")]}


def test_from_right_to_left_january_stands_at_the_right(tmp_path):
    slide, faults, _ = _plan(tmp_path, AR, [("أبريل", "قرار المجلس")], {"rtl": True}, "خطة 2027")
    across, table = _grid(slide)[0], tables(slide)[0]
    months = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو"]
    assert faults == [] and all(m in across for m in months), "months are written out"
    assert [across[m][0] for m in months] == sorted((across[m][0] for m in months), reverse=True)
    assert across["المواقع"][0] > across["نقل المخزون"][0] > across["يناير"][0]
    assert table._tbl.tblPr.get("rtl") in (None, "0")                                    # the columns are turned already; twice would put the bars on the wrong ones
    for tasks in AR.values():
        for task, start, end, _ in tasks:
            _spans(slide, task, start, end)
    stone, = _diamonds(slide)
    assert across["أبريل"][0] - 0.12 <= stone.mx <= across["أبريل"][1] + 0.12


@pytest.mark.parametrize("dates", [[("4 مايو", "15 مايو"), ("11 مايو", "5 يونيو"), ("1 يونيو", "26 يونيو")], [("٤ مايو", "١٥ مايو"), ("١١ مايو", "٥ يونيو"), ("١ يونيو", "٢٦ يونيو")],
                                   [("الربع الأول 2027", "الربع الثالث 2027"), ("الربع الثاني 2027", "الربع الرابع 2027"), ("الربع الثالث 2027", "الربع الثاني 2028")]], ids=["days", "Arabic digits", "quarters"])
def test_arabic_dates_are_read(tmp_path, dates):
    names = ["نقل المخزون", "تدريب السائقين", "تسليم القاعة"]
    slide, faults, _ = _plan(tmp_path, {"المواقع": [(n, a, b, "سارة") for n, (a, b) in zip(names, dates)]}, (), {"rtl": True}, "الخطة")
    bars = [_bar(slide, n)[0] for n in names]
    assert faults == [] and bars[0].r > bars[1].r > bars[2].r and bars[0].x > bars[1].x > bars[2].x


def test_french_months_are_read(tmp_path):
    months = [("janvier", "mars"), ("février", "mai"), ("juin", "août")]
    names = ["Déplacer le stock", "Former les chauffeurs", "Rendre le hall"]
    slide, faults, _ = _plan(tmp_path, {"Sites": [(n, a, b, "Léa") for n, (a, b) in zip(names, months)]}, [("mai", "Le conseil décide")], title="Plan 2027")
    bars = [_bar(slide, n)[0] for n in names]
    assert faults == [] and len(tables(slide)[0].columns) == 3 + 8 and bars[0].x < bars[1].x < bars[1].r < bars[2].x


# ---------------------------------------------------------------------------------------------------- too much, too little
def _tasks(n):
    return {f"Stream {s + 1}": [(f"Piece of work {s * 5 + i + 1}", "Jan", "Jun", "Ada") for i in range(min(5, n - s * 5))] for s in range((n + 4) // 5)}


def test_fourteen_tasks_fit_and_fifteen_are_a_fault(tmp_path):
    slide, faults, _ = _plan(tmp_path, _tasks(14))
    frame = next(s for s in shapes(slide) if getattr(s.shape, "has_table", False) and s.shape.has_table)
    assert faults == [] and len(_bars(slide)) == 14 and off_the_page(_prs(slide)) == [] and frame.b <= 7.0
    _, faults, _ = _plan(tmp_path, _tasks(15))
    assert len([f for f in faults if re.search(r"14|fourteen", f)]) == 1, faults


def test_one_task_is_no_plan(tmp_path):
    try:
        _, faults, remarks = _plan(tmp_path, {"Sites": [("Move the stock", "Jan", "May", "Ada")]}, ())
    except ValueError as e:
        faults, remarks = [str(e)], []
    assert any("steps" in x for x in faults + remarks), (faults, remarks)
    assert not any("steps" in x for x in sum(_plan(tmp_path, _tasks(3), ())[1:], []))


def test_a_task_that_does_not_fit_on_its_line_says_by_how_much(tmp_path):
    long = "Agree with the owner of the hall in Leeds on the date to leave"
    streams = {**STREAMS, "Sites": [(long, "Jan", "Mar", "Ada")]}
    slide, faults, _ = _plan(tmp_path, streams)
    assert len(faults) == 1 and "letters" in faults[0] and re.search(r"\d", faults[0]) and "Agree with the owner" in faults[0], faults


def test_no_line_of_the_table_grows_under_the_bars(tmp_path):
    slide, _, _ = _plan(tmp_path)
    table = tables(slide)[0]
    for i, row in enumerate(table.rows):
        for j, cell in enumerate(row.cells):
            for par in cell.text_frame.paragraphs:
                text = "".join(r.text for r in par.runs)
                if text and not cell.is_spanned and not cell.is_merge_origin:
                    size, room = par.runs[0].font.size.pt, (table.columns[j].width - cell.margin_left - cell.margin_right) / 914400
                    assert D._wide(text, size, bool(par.runs[0].font.bold)) <= room + 0.03, text
                    assert (size * 1.2 / 72) + (cell.margin_top + cell.margin_bottom) / 914400 <= row.height / 914400 + 0.01, text


@pytest.mark.parametrize("start,end", [("May", "Feb 2027"), ("soon", "May"), ("Jan", "when ready"), ("", "May")], ids=["ends before it starts", "no date", "no end", "nothing"])
def test_a_date_that_makes_no_sense_is_told_with_an_example(tmp_path, start, end):
    if start == "May":
        start = "May 2027"
    streams = {**STREAMS, "Sites": [("Move the stock to Hull", start, end, "Ada")]}
    try:
        faults = _plan(tmp_path, streams)[1]
    except ValueError as e:
        faults = [str(e)]
    assert len(faults) == 1 and "Move the stock to Hull" in faults[0] and re.search(r"\d|Jan|Mar", faults[0]), faults


@pytest.mark.parametrize("streams", [{}, {"Sites": []}, {"Sites": [("Move the stock", "Jan")]}, [("Move the stock", "Jan", "Mar", "Ada")]], ids=["nothing", "no task", "no end", "no streams"])
def test_a_plan_of_another_form_is_one_error_with_an_example(tmp_path, streams):
    with pytest.raises((ValueError, TypeError)) as said:
        _plan(tmp_path, streams)
    assert "p.plan(" in str(said.value) and "\n" not in str(said.value)


def test_nobody_named_is_remarked_on(tmp_path):
    _, faults, remarks = _plan(tmp_path, {"Sites": [("Move the stock", "Jan", "Mar", ""), ("Train the drivers", "Feb", "May", ""), ("Close the hall", "May", "Jun", "")]})
    assert faults == [] and len([r for r in remarks if "owner" in r or "who" in r]) == 1, remarks


# --------------------------------------------------------------------------------------------------- what others read of it
def test_dates_and_owners_are_no_figures(tmp_path):
    slide, _, _ = _plan(tmp_path, {"Sites": [("Move the stock", "4 May 2027", "15 May 2027", "Ada"), ("Train the drivers", "11 May 2027", "5 June 2027", "Ben"), ("Close the hall", "1 June 2027", "26 June 2027", "Cem")]},
                        [("5 June 2027", "Board decides")])
    assert items(_prs(slide)) == []


def test_made_holds_the_plan_as_it_was_given(tmp_path):
    slide, _, _ = _plan(tmp_path)
    given = [g for k, _, g in slide.made if k == "plan"]
    assert len(given) == 1 and len(slide.made) == 1 and set(given[0]) >= {"title", "items", "gates"} and given[0]["title"] == "Plan for 2027"
    said = repr(given[0])
    assert all(repr(x) in said for tasks in STREAMS.values() for t in tasks for x in t) and all(repr(w) in said for g in GATES for w in g)


@pytest.mark.parametrize("look", SIDES, ids=IDS)
def test_a_status_update_raises_nothing(tmp_path, look):
    ar, sheet = look.get("rtl"), look.get("paper")

    def w(en, arabic):
        return arabic if ar else en
    jan, feb, mar, apr, may, jun, jul, aug = (w(*m) for m in (("Jan", "يناير"), ("Feb", "فبراير"), ("Mar", "مارس"), ("Apr", "أبريل"), ("May", "مايو"), ("Jun", "يونيو"), ("Jul", "يوليو"), ("Aug", "أغسطس")))
    ada, ben, cem = w("Ada", "سارة"), w("Ben", "عمر"), w("Cem", "ليلى")
    d = Deck(**look)
    p = d.page(w("The move is on time, and the board decides on the hall in April", "النقل في موعده، ويقرر المجلس بشأن القاعة في أبريل"), source=w("Project office, December 2026", "مكتب المشروع، ديسمبر 2026"))
    p.plan(p.body, {w("Sites", "المواقع"): [(w("Move the stock", "نقل المخزون"), jan, mar, ada), (w("Clear the hall", "إخلاء القاعة"), mar, apr, ada), (w("Hand over the hall", "تسليم القاعة"), may, jun, ada)],
                    w("People", "الموظفون"): [(w("Agree the shifts", "الاتفاق على الورديات"), feb, apr, ben), (w("Train the drivers", "تدريب السائقين"), apr, jul, ben)],
                    w("Systems", "الأنظمة"): [(w("Join the stock lists", "دمج قوائم المخزون"), feb, jun, cem), (w("Close the old one", "إيقاف النظام القديم"), jul, aug, cem)]},
           gates=[(apr, w("Board decides", "قرار المجلس")), (jul, w("Hull runs alone", "هال تعمل وحدها"))], title=w("Plan for 2027", "خطة 2027"))
    if sheet:                                                                            # one plan is little for a whole sheet
        faults, remarks = save(d, tmp_path / "s.pptx")
        assert (_full(faults), _full(remarks)) == ([], [])
    else:
        right(d, tmp_path / "s.pptx")
    prs = opened(tmp_path / "s.pptx")
    assert off_the_page(prs) == [] and faint(prs) == [] and words_over_words(prs.slides[0]) == [] and named(prs.slides[0], "Chart") == []
    assert len(_bars(prs.slides[0])) == 7 and len(_diamonds(prs.slides[0])) == 2
    if not sheet:
        drawn_right(tmp_path, "s.pptx")
