"""All parts of a consulting deck together: the marks of the charts with the points of a real panel, one deck with every part, and what only
showed when the exhibits and the words around them met."""
import pytest
from pptx.oxml.ns import qn

from deck_look import IDS, SIDES, Colours, cells, charts, circles, drawn_right, faint, items, lum, mark_points, off_the_page, opened, plain, right, save, tables
from deck import DARK, MAIN, Deck
from test_deck_look_words_template import their_file

YEARS = ["2023", "2024", "2025", "2026"]
WHY = ("**The rent** doubled when the lease was renewed", "**Two customers** moved to the port", "**Night shifts** stay until June")


def _bars(p, box, mark):
    p.bars(box, YEARS, {"Loss": [2.1, 3.4, 5.2, 9.1]}, title="Loss of Leeds, EUR million", mark=mark)


def _stack(p, box, mark):
    p.bars(box, YEARS, {"Rent": [3, 4, 5, 6], "Staff": [5, 5, 6, 6], "Energy": [4, 2, 2, 2]}, title="Cost of Leeds, EUR million", stacked=True, mark=[(m, "Rent") for m in mark])


def _line(p, box, mark):
    p.line(box, YEARS, {"Leeds": [4.2, 3.1, 2.4, 1.6], "Hull": [2.1, 2.9, 3.8, 4.4]}, title="Result, EUR million", mark=[(m, "Leeds") for m in mark])


def _across(p, box, mark):
    p.bars(box, YEARS, {"Loss": [2.1, 3.4, 5.2, 9.1]}, title="Loss of Leeds, EUR million", across=True, mark=mark)


def _table(p, box, mark):
    p.table(box, [["Year", "Rent, EUR m", "Loss, EUR m"], ["2023", "3.0", "2.1"], ["2024", "4.0", "3.4"], ["2025", "5.0", "5.2"], ["2026", "6.0", "9.1"]], title="Leeds", mark=mark)


def _scatter(p, box, mark):
    p.scatter(box, {"2023": (3, 0.6), "2024": (7, 4.1), "2025": (8, 1.2), "2026": (2, 3.0)}, title="Saving by ease", x="Ease, 0 to 10", y="Saving, EUR million", mark=mark)


def _why(exhibit, mark):
    """Points that name what mark= brings out, as the exhibit names it."""
    return [{(m, "Rent") if exhibit == "stack" else (m, "Leeds") if exhibit == "line" else m: t for m, t in zip(mark, ("The lease was renewed at twice the price", "Two customers moved to the port", "Night shifts stay"))}]


EXHIBITS = {"bars": _bars, "stack": _stack, "line": _line, "lying bars": _across, "table": _table, "scatter": _scatter}


def _page(d, exhibit, mark, points, panel_first=False):
    p = d.page("Leeds loses more each year since the lease was renewed", source="June accounts")
    a, b = p.body.cols(2, 1)
    if panel_first:
        p.panel(b, *points, head="What lies behind it")
    EXHIBITS[exhibit](p, a, mark)
    if not panel_first:
        p.panel(b, *points, head="What lies behind it")
    return p


def _numbers(slide):
    """The numbers an exhibit shows: circles over it, circles inside the chart, or the first column of the table."""
    out = [n for n, dots in circles(slide).items() for _ in dots]
    out += [int(n) for ch in charts(slide) for n in mark_points(ch)]
    return sorted(out + [int(r[0]) for t in tables(slide) for r in cells(t) if r[0] in ("1", "2", "3")])


@pytest.mark.parametrize("panel_first", [False, True], ids=["exhibit first", "panel first"])
@pytest.mark.parametrize("exhibit", list(EXHIBITS))
def test_the_marks_of_every_exhibit_and_the_points_have_the_same_numbers(tmp_path, exhibit, panel_first):
    d = Deck()
    _page(d, exhibit, ["2026", "2024"], _why(exhibit, ["2026", "2024"]), panel_first)
    assert save(d, tmp_path / "a.pptx")[0] == []
    assert _numbers(opened(tmp_path / "a.pptx").slides[0]) == [1, 1, 2, 2]
    save(d, tmp_path / "b.pptx")                                                     # a second save brings no second set
    assert _numbers(opened(tmp_path / "b.pptx").slides[0]) == [1, 1, 2, 2]


@pytest.mark.parametrize("exhibit", list(EXHIBITS))
def test_marks_beside_points_that_do_not_name_them_have_no_number(tmp_path, exhibit):
    d = Deck()
    _page(d, exhibit, ["2024", "2026"], WHY[:2])
    assert save(d, tmp_path / "a.pptx")[0] == [] and _numbers(opened(tmp_path / "a.pptx").slides[0]) == []


@pytest.mark.parametrize("exhibit", list(EXHIBITS))
@pytest.mark.parametrize("n", [1, 2, 3])
def test_no_number_of_a_mark_is_read_as_a_figure(tmp_path, exhibit, n):
    """A circle was read as a headline figure and listed as not traced."""
    marks, got = ["2026", "2024", "2025"][:n], []
    for mark in (marks, []):
        d = Deck()
        _page(d, exhibit, mark, _why(exhibit, marks))
        save(d, tmp_path / "a.pptx")
        got.append(sorted(items(opened(tmp_path / "a.pptx"))))
    assert got[0] == got[1] and got[0]


def test_the_numbers_of_the_reasons_are_no_figures(tmp_path):
    d = Deck()
    p = d.page("Three reasons speak for closing Leeds", source="June accounts")
    p.reasons(p.body, ("The rent doubled", "It is EUR 6m since the lease was renewed."), ("Two customers left", "They moved to the port."), ("Hull has room", "The hall stands half empty."))
    save(d, tmp_path / "a.pptx")
    assert [shown for _, shown in items(opened(tmp_path / "a.pptx"))] == ["EUR 6m"]


# ------------------------------------------------------------------------------------------------------ what the two halves say together
def test_the_columns_of_every_arabic_table_are_written_from_the_right(tmp_path):
    """LibreOffice does not know the mark rtl="1" and drew tables and comparisons with the first column on the left. PowerPoint turns the
    columns only of a table with that mark. So the columns are written the other way round, without it: both start at the right."""
    d, title = Deck(rtl=True), "جدة تكلف أقل من الدمام في كل سنة"
    for part in ("table", "numbered", "compare", "scored", "steps"):
        p = d.page(title, source="تقرير الإدارة")
        if part == "compare":
            p.compare(p.body, ["جدة", "الدمام"], [("الكلفة", "6.2", "5.8"), ("المدة", "3", "5")], pick=0)
        elif part == "scored":
            p.compare(p.body, ["جدة", "الدمام"], [("الكلفة", 9, 4), ("المدة", 8, 5)], weights=[60, 40])
        elif part == "steps":
            p.steps(p.body, ("12 مايو", "الاتصال بالبنك", "المدير المالي"), ("20 مايو", "إبلاغ الموظفين", "المدير العام"))
        else:
            p.table(p.body, [["البند", "2025", "2026"], ["الإيجار", "5.0", "6.0"], ["الخسارة", "5.2", "9.1"]], **({"mark": ["الإيجار", "الخسارة"]} if part == "numbered" else {}))
    d.save(tmp_path / "a.pptx")
    first = {"table": "البند", "numbered": "البند", "compare": "الكلفة", "scored": "جدة", "steps": "12 مايو"}
    for (part, name), slide in zip(first.items(), opened(tmp_path / "a.pptx").slides):
        table, = tables(slide)
        assert table._tbl.tblPr.get("rtl") is None
        rows = [[plain(c.text) for c in r.cells] for r in table.rows]                     # as the file has them, which is as both programs draw them
        assert any(row[-1] == name for row in rows) and not any(row[0] == name for row in rows), part
        assert any(row[0] == name for row in cells(table))


def test_a_scatter_whose_axes_say_what_they_measure_needs_no_title(tmp_path):
    """The guide's own line has none, and nobody has to guess what the points show."""
    d, points = Deck(), {"Leeds": (3, 0.6), "Hull": (7, 4.1), "York": (8, 1.2), "Genk": (2, 3.0)}
    p = d.page("Hull saves most and is easy to move", source="Site visits")
    p.scatter(p.body, points, x="Ease, 0 to 10", y="Saving, EUR million")
    right(d, tmp_path / "a.pptx")
    assert ("Hull, Saving, EUR million", "4.1") in items(opened(tmp_path / "a.pptx"))
    d = Deck()
    p = d.page("Hull saves most and is easy to move", source="Site visits")
    p.scatter(p.body, points, x="Ease, 0 to 10")
    assert [f for f in save(d, tmp_path / "b.pptx")[0] if "nobody can tell" in f and "y=" in f]


@pytest.mark.parametrize("weights", [(), (60, 40)], ids=["words", "scores"])
@pytest.mark.parametrize("look", ["house", "yellow", "black", "near white", "dark page", "yellow on a dark page", "black on a dark page"])
def test_the_picked_option_can_be_read_in_every_look(tmp_path, look, weights):
    """Its name was 2.2 to 1 on a dark template and 1.5 to 1 with a black brand colour."""
    main = {"yellow": "FFD400", "black": "000000", "near white": "F4F6D8"}.get(look.split(" on ")[0])
    theirs = {"template": str(their_file(tmp_path / "t.pptx", dark="map"))} if "dark" in look else {}
    d = Deck(**theirs, **({"colors": {"main": main}} if main else {}))
    p = d.page("Closing Leeds wins on cost and on risk", source="June accounts")
    rows = [("Cost", 8, 4), ("Risk", 6, 5)] if weights else [("Cost", "EUR 0.4m", "EUR 0.6m"), ("Risk", "One lease", "Two leases")]
    p.compare(p.body, ["Close Leeds", "Keep Leeds"], rows, title="What each choice costs", pick=0, weights=weights)
    save(d, tmp_path / "a.pptx")
    assert faint(opened(tmp_path / "a.pptx")) == []


def test_the_lines_of_an_arabic_table_have_the_height_of_arabic(tmp_path):
    rows = [["البند", "السبب"], ["الإيجار", "تضاعف الإيجار بعد تجديد العقد مع المالك في ربيع العام الماضي ولم يكن أمام الشركة وقت كاف للبحث عن مكان آخر " * 2], ["النقل", "قصير"]]
    high = {}
    for rtl in (False, True):
        d = Deck(rtl=rtl)
        p = d.page("الإيجار وحده يفسر الخسارة", source="تقرير الإدارة")
        p.table(p.body, rows, title="أسباب الخسارة")
        save(d, tmp_path / "a.pptx")
        high[rtl] = tables(opened(tmp_path / "a.pptx").slides[0])[0].rows[1].height
    assert 1.04 < high[True] / high[False] < 1.12                                    # 1.3 against 1.2 for each line


# ------------------------------------------------------------------------------------------------------------- one deck with every part
def whole(look):
    """A decision paper of an invented company with every part of the kit, thirteen content pages and three sections."""
    d = Deck(**look)

    def page(title, source="June accounts 2026"):
        return d.page(title, source=source)
    titles = [("Closing Leeds ends a loss of EUR 9.1m a year", "reasons"), ("Leeds loses more each year since the lease was renewed", "bars"), ("Rent takes a larger part of each euro spent in Leeds", "bars"),
              ("The rent explains most of the fall in the result", "bridge"), ("Leeds is the only site that falls", "line"), ("Hull saves most and is easy to move to", "scatter"),
              ("Closing scores highest because the saving counts for half", "compare"), ("A dairy in the group did the same in ten weeks", "case"), ("The move leaves EUR 3.0m for the first year in Hull", "numbers"),
              ("The offer for the building lies within all three ranges", "bars"), ("The lease ends only when the board has voted twice", "plan"), ("Four things have to happen before the end of January", "steps"),
              ("Two things could still change the advice", "compare")]
    d.outline("Close Leeds by June 2027.", titles)
    d.cover("Close Leeds by June 2027", "Paper for the board of Norrgate Foods")
    p = page("Closing Leeds ends a loss of EUR 9.1m a year")
    p.reasons(p.body, ("The rent will not come down", "It doubled when the lease was renewed, and the landlord holds a contract until 2031.", "Rent takes a larger part"),
              ("Hull can take the work", "One of its two halls has stood empty since the spring, and most of the staff would move.", "Hull saves most"),
              ("The move pays back within a year", "It costs less than twelve months of the loss, and the bank has agreed to pay for it.", "The move leaves"))
    d.section("Why Leeds loses")
    p = page("Leeds loses more each year since the lease was renewed")
    a, b = p.body.cols(2, 1)
    p.bars(a, YEARS, {"Loss": [2.1, 3.4, 5.2, 9.1]}, title="Loss of Leeds, EUR million", mark=["2024", "2026"])
    p.panel(b, "**The lease** was renewed at twice the old price", "**Two customers** moved to the port and took their orders along", head="What lies behind it")
    p = page("Rent takes a larger part of each euro spent in Leeds")
    a, b = p.body.cols(2, 1)
    p.bars(a, YEARS, {"Rent": [19, 29, 40, 50], "Staff": [56, 53, 45, 37], "Energy": [25, 18, 15, 13]}, title="Share of cost, %", stacked="100%", mark=[("2026", "Rent")])
    p.panel(b, "The landlord follows the price of new halls at the port", "Staff and energy have hardly moved", head="Why it grows")
    p = page("The rent explains most of the fall in the result")
    p.bridge(p.body, [("2025", -5.2), ("Rent", -2.9), ("Orders", -1.4), ("Energy", 0.4), ("2026", -9.1)], title="Result of Leeds, EUR million")
    p = page("Leeds is the only site that falls")
    p.line(p.body, YEARS, {"Leeds": [-2.1, -3.4, -5.2, -9.1], "Hull": [2.0, 2.9, 3.8, 4.4], "York": [3.0, 3.2, 3.5, 3.9]}, title="Result, EUR million", split=True)
    d.section("What we advise")
    p = page("Hull saves most and is easy to move to", "Site visits, spring 2026")
    a, b = p.body.cols(7, 5)
    p.scatter(a, {"Hull": (7.6, 4.1), "York": (8.4, 1.2), "Genk": (2.4, 3.0), "Lille": (3.4, 0.6)}, title="Four places for the work of Leeds", x="Ease, 0 to 10", y="Saving, EUR million", mark=["Hull"], corners=["Later", "Now", "Leave", "Refit"])
    p.panel(b, "The empty hall in Hull has the cold rooms that Leeds would need", "Genk would need a new permit first", head="What decides it")
    p = page("Closing scores highest because the saving counts for half", "Site visits, spring 2026")
    p.compare(p.body, ["Keep Leeds", "Close Leeds", "Sell Leeds", "Share it with Norr", "Move it to York"], [("Yearly saving", 2, 9, 7, 5, 6), ("Risk for customers", 8, 7, 3, 5, 6), ("Speed", 9, 6, 4, 3, 5)], title="Marks out of ten", pick=1, weights=(50, 30, 20))
    p = page("A dairy in the group did the same in ten weeks", "Project files, 2024")
    p.case(p.body, "Two dairies did the work of one, forty miles apart.", ["Told the customers before the staff heard it elsewhere", "Moved one line each weekend", "Kept the old hall for a month"],
           ("98%", "of customers stayed", "a year later"), ("10 weeks", "from decision to move", "planned: 12"))
    p = page("The move leaves EUR 3.0m for the first year in Hull")
    top, low = p.body.rows(1, 2)
    p.numbers(top, ("EUR 9.1m", "Loss that ends", "2026"), "-", ("EUR 6.1m", "Cost of the move", "offers of three firms"), "=", ("EUR 3.0m", "Left in year one", "before tax"))
    p.table(low, [["Cost of the move, EUR million", "Low", "Expected", "High"], ["Transport", "0.8", "1.1", "1.3"], ["Refit of the hall", "2.9", "3.4", "4.2"], ["Staff", "1.2", "1.6", "2.0"], ["Total", "4.9", "6.1", "7.5"]], total=True, mark=["Refit of the hall"])
    p = page("The offer for the building lies within all three ranges", "Valuation, June 2026")
    p.bars(p.body, ["Rents nearby", "Sales nearby", "Cost to rebuild"], {"Value": [(62, 84), (70, 95), (66, 90)], "Offer": [76, 76, 76]}, title="Value of the building, EUR million")
    d.section("What happens next")
    p = page("The lease ends only when the board has voted twice", "Operations")
    p.plan(p.body, {"Site": [("Sign the hall in Hull", "Jan", "Mar", "COO"), ("Move the lines", "Apr", "Jun", "COO")], "People": [("Offer each person a place", "Jan", "Feb", "Head of staff"), ("Train the new shifts", "Mar", "May", "Head of staff")],
                    "Customers": [("Call the ten largest", "Jan", "Jan", "CEO")]}, gates=[("Mar", "Vote on the hall"), ("Jun", "Vote to close")])
    p = page("Four things have to happen before the end of January", "Operations")
    top, low = p.body.rows(1, 1)
    p.timeline(top, ("12 January", "The board decides"), ("20 January", "The bank signs", "", "key"), ("31 January", "Hull is ours"))
    p.steps(low, ("12 January", "Decide on the hall", "Board"), ("13 January", "Call the ten largest customers", "CEO"), ("20 January", "Sign the loan", "CFO"), ("31 January", "Take the keys in Hull", "COO"))
    p = page("Two things could still change the advice", "Operations")
    a, b = p.body.cols(2, 1)
    p.compare(a, ["Close Leeds", "Keep Leeds"], [("If the rent halves", "EUR 1.1m better", "EUR 6.0m better"), ("If Hull gets no permit", "Six months later", "No change"), ("If a customer leaves", "Two lines stop", "One line stops"),
                  ("If energy costs double", "Hull pays half of it", "Leeds pays it all"), ("If the bank says no", "The move waits a year", "No change")], title="What each event would change", pick=0)
    p.panel(b, "Ask the landlord for his last price by 9 January", "Ask the city for its answer in writing", head="What we do about it")
    return d


@pytest.mark.parametrize("look", SIDES[:2], ids=IDS[:2])
def test_a_deck_with_every_part_raises_nothing(tmp_path, look):
    d = whole(look)
    right(d, tmp_path / "all.pptx")
    prs = opened(tmp_path / "all.pptx")
    assert off_the_page(prs) == [] and faint(prs) == []
    drawn_right(tmp_path, "all.pptx")


def test_every_part_stands_on_a_sheet_and_on_a_dark_page_of_theirs(tmp_path):
    """On a sheet one part leaves most of the page white, and save() says so rightly: that alone may be said here."""
    for look in ({"paper": "A4"}, {"template": str(their_file(tmp_path / "t.pptx", dark="map"))}):
        d = whole(look)
        faults, _ = save(d, tmp_path / "all.pptx")
        assert [f for f in faults if "empty" not in f] == []
        prs = opened(tmp_path / "all.pptx")
        assert off_the_page(prs) == [] and faint(prs) == []


def test_a_figure_in_an_arabic_table_does_not_break(tmp_path):
    """Its digits are drawn in the typeface of the Arabic, wider than Calibri's: "14,057" stood as "14,05" over "7" in every cell."""
    d = Deck(rtl=True)
    p = d.page("Leeds and Hull hold their cost through the year", source="Accounts, 2026")
    p.table(p.body, [["Site", *[f"M{i}" for i in range(1, 15)]], *[[f"Site {n}", *[f"{14005 + 13 * i * n:,}" for i in range(14)]] for n in range(1, 9)]], title="Cost by month, EUR")
    right(d, tmp_path / "t.pptx")
    table = tables(opened(tmp_path / "t.pptx").slides[0])[0]
    for i, col in enumerate(table.columns):
        cell = table.cell(1, i)
        size = next(r.font.size.pt for r in cell.text_frame.paragraphs[0].runs)
        digits = sum(c.isdigit() for c in cell.text)
        if i:
            assert (0.556 * digits + 0.278 * (len(cell.text) - digits)) * size / 72 < (col.width - cell.margin_left - cell.margin_right) / 914400


def test_a_low_mark_on_a_dark_page_is_nearer_to_the_page_and_not_black(tmp_path):
    d = Deck(template=str(their_file(tmp_path / "t.pptx", dark="map")))
    p = d.page("Closing scores highest because the saving counts for half", source="Site visits")
    p.compare(p.body, ["Close Leeds", "Keep Leeds"], [("Saving", 9, 1), ("Risk", 7, 8)], title="Marks out of ten", weights=(60, 40))
    save(d, tmp_path / "s.pptx")
    prs = opened(tmp_path / "s.pptx")
    colours, shade = Colours(prs), {}
    for c in tables(prs.slides[0])[0].iter_cells():
        solid = c._tc.find(qn("a:tcPr") + "/" + qn("a:solidFill"))
        if solid is not None and c.text in ("1", "9"):
            shade[c.text] = lum(colours.hex(solid))
    page = lum(colours.page(prs.slides[0]))
    assert page <= shade["1"] + 0.002 < shade["9"]


@pytest.mark.parametrize("near", [False, True], ids=["on its dot", "beside its dot"])
def test_the_number_of_a_point_stands_on_a_circle_of_its_own_colour(tmp_path, near):
    """LibreOffice draws the dot over the circle: a dark number stood on a blue dot, where PowerPoint shows it on a pale circle.
    The dot that a circle covers has its colour, and one beside its circle keeps the accent."""
    d = Deck(template=str(their_file(tmp_path / "t.pptx", dark="map")))
    p = d.page("Hull saves most and is easy to move to", source="Site visits")
    a, b = p.body.cols(3, 1)
    p.scatter(a, {"Hull": (7.6, 4.1), "Hull north": (7.65 if near else 3, 4.1), "York": (8.4, 1.2)}, title="Saving by ease", x="Ease, 0 to 10", y="Saving, EUR million", mark=["Hull", "Hull north"])
    p.panel(b, {"Hull": "It has the cold rooms", "Hull north": "It has the staff"})
    save(d, tmp_path / "s.pptx")
    fills = {s.name: s.marker.format.fill.fore_color.theme_color for s in charts(opened(tmp_path / "s.pptx").slides[0])[0].plots[0].series if s.name in ("Hull", "Hull north")}
    assert fills == {"Hull": DARK, "Hull north": MAIN if near else DARK}
