"""More of the panel, the marks, the timeline and the steps: other inputs that would break the same way, and right pages that must stay silent."""
import pytest

from deck_look import (IDS, SIDES, circles, drawn_right, faint, items, named, opened, plain, right, save, shapes, tables)
import deck as D
from deck import Deck

YEARS, LOSS = ["2023", "2024", "2025", "2026"], {"Loss": [2.1, 3.4, 5.2, 9.1]}


# ------------------------------------------------------------------------------------------------------------ the timeline
@pytest.mark.parametrize("keys", [(), (0,), (2,), (0, 2)])
@pytest.mark.parametrize("main", ["1F6F68", "F2C200", "E8EEF7"])
def test_the_accent_is_on_the_key_dates_or_on_all_and_every_date_can_be_read(tmp_path, keys, main):
    d = Deck(colors={"main": main})
    p = d.page("The lease ends in June, and the bank decides before", source="Lease contract")
    p.timeline(p.body, *[(when, what, "", "key") if i in keys else (when, what) for i, (when, what) in
                         enumerate((("12 May", "Bank agrees"), ("June", "Lease ends"), ("July", "Keys go back")))])
    assert save(d, tmp_path / "t.pptx")[0] == []
    assert [s.shape.fill.fore_color.theme_color for s in named(p.slide, "Timeline marker")] == [D.MAIN if not keys or i in keys else D.MUTED for i in range(3)]
    assert faint(opened(tmp_path / "t.pptx")) == []


# --------------------------------------------------------------------------------------------------------------- the panel
ROWS = [["Site", "Rent, EUR m", "Loss, EUR m"], ["Leeds", "2.1", "9.1"], ["Hull", "1.4", "0.2"], ["Genk", "0.9", "0.1"], ["York", "0.7", "0.3"]]
SAY = ("**The rent** doubled when the lease was renewed", "**Two customers** moved to the port", "**Night shifts** stay until June")


def _page(d, title="Leeds lost more in each of the last four years"):
    return d.page(title, source="Accounts 2026")


def _chart(p, box):
    p.bars(box, YEARS, LOSS, title="Loss of Leeds, EUR m")


def _edges(slide, name):
    s = named(slide, name)[-1]
    return round(s.y, 2), round(s.b, 2)


@pytest.mark.parametrize("look", SIDES[:2], ids=IDS[:2])
def test_a_panel_ends_with_what_stands_beside_it(tmp_path, look):
    d = Deck(**look)
    p = _page(d)
    a, b = p.body.cols(3, 2)
    p.table(a, ROWS, title="Rent and loss")
    p.panel(b, SAY[0], SAY[1], head="Why")
    save(d, tmp_path / "t.pptx")
    (_, foot), (_, low) = _edges(p.slide, "Table"), _edges(p.slide, "Panel")
    assert abs(foot - low) < 0.03
    said = [s for s in shapes(p.slide) if s.text.startswith(("The rent", "Two customers"))]
    assert 0 < said[1].y - said[0].b <= 0.76


def test_panels_beside_each_other_are_as_high_as_the_longest_and_their_points_stand_equally_far_apart(tmp_path):
    d = Deck()
    p = _page(d, "We know the market and still lack people in the north")
    for row, words in zip(p.body.rows(1, 1), (((SAY[0] * 2, SAY[1]), (SAY[1], SAY[2])), ((SAY[2],), (SAY[0], SAY[1], SAY[2])))):
        for b, points in zip(row.cols(1, 1), words):
            p.panel(b, *points, head="Side")
    save(d, tmp_path / "g.pptx")
    boxes = named(p.slide, "Panel")
    assert abs(boxes[0].b - boxes[1].b) < 0.02 and abs(boxes[2].b - boxes[3].b) < 0.02
    gaps = []
    for x in boxes:
        said = [s for s in named(p.slide, "Text") if x.x < s.mx < x.r and x.y < s.my < x.b]
        assert all(s.b < x.b for s in said)
        gaps += [b.y - a.b for a, b in zip(said, said[1:])]
    assert len(gaps) == 4 and max(gaps) - min(gaps) < 0.02


def test_one_short_line_beside_a_tall_chart_is_still_called_thin(tmp_path):
    d = Deck()
    p = _page(d)
    a, b = p.body.cols(2, 1)
    _chart(p, a)
    p.panel(b, "The rent doubled")
    faults, _ = save(d, tmp_path / "s.pptx")
    assert len(faults) == 1 and "fills only about" in faults[0]
    (_, foot), (_, low) = _edges(p.slide, "Chart"), _edges(p.slide, "Panel")
    assert abs(low - foot) < 0.03                                                  # a panel that ended halfway down looked forgotten


ABOVE = {"a strip over a chart and its panel": False, "a chart over a table and its panel": False, "two panels beside a chart": False, "a table over the panel, a chart beside both": True,
         "two panels under a chart": True, "under a timeline": True, "under a comparison": True, "under words, a chart beside both": True, "words beside it, a chart over both": True}


@pytest.mark.parametrize("page", list(ABOVE))
def test_what_belongs_to_the_exhibit_beside_a_panel_makes_it_no_summary(tmp_path, page):
    d = Deck()
    p = _page(d)
    top, low = p.body.rows(1, 2)
    a, b = low.cols(2, 1)
    left, right_ = p.body.cols(2, 1)
    up, down = right_.rows(1, 1)
    if page == "a strip over a chart and its panel":
        p.numbers(top, ("EUR 176m", "Offer", ""), "-", ("EUR 41m", "Net debt", ""), "=", ("EUR 135m", "Left", ""))
        _chart(p, a)
        p.panel(b, *SAY)
    elif page == "a chart over a table and its panel":
        _chart(p, top)
        p.table(a, ROWS)
        p.panel(b, *SAY[:2])
    elif page == "two panels beside a chart":
        _chart(p, left)
        p.panel(up, *SAY[:2], head="Why")
        p.panel(down, *SAY[1:], head="What follows")
    elif page == "a table over the panel, a chart beside both":
        _chart(p, left)
        p.table(up, ROWS)
        p.panel(down, *SAY[:2])
    elif page == "two panels under a chart":
        _chart(p, top)
        p.panel(low.cols(1, 1)[0], *SAY[:2])
        p.panel(low.cols(1, 1)[1], *SAY[1:])
    elif page == "under words, a chart beside both":
        _chart(p, left)
        p.bullets(up, *SAY[:2])
        p.panel(down, *SAY[1:])
    elif page == "words beside it, a chart over both":
        _chart(p, top)
        p.text(a, *SAY[:2])
        p.panel(b, *SAY[1:])
    else:
        if page == "under a timeline":
            p.timeline(top, ("May", "Bank"), ("June", "Move"), ("July", "Keys"))
        else:
            p.compare(top, ["Leeds", "Hull"], [("Rent", "high", "low"), ("Staff", "leave", "stay")])
        p.panel(low, *SAY[:2])
    faults, _ = save(d, tmp_path / "s.pptx")
    assert any("as a summary" in f for f in faults) == ABOVE[page], faults


@pytest.mark.parametrize("call,says", [(lambda p: p.panel("Why", "The rent doubled"), "box"), (lambda p: p.panel(p.body), "nothing on the panel"), (lambda p: p.panel(p.body, "", None), "nothing on the panel")])
def test_a_panel_called_wrongly_says_how_it_goes(call, says):
    with pytest.raises((TypeError, ValueError), match=says) as e:
        call(_page(Deck()))
    assert "p.b" in str(e.value) or "p.panel(b" in str(e.value)


@pytest.mark.parametrize("n", [1, 3, 6])
def test_an_old_script_keeps_its_page(tmp_path, n):
    """highlight= and mark= were there before a panel gave numbers: a callout beside them is no explanation of each."""
    d = Deck()
    p = _page(d)
    a, b = p.body.cols(2, 1)
    p.table(a, ROWS, mark=[1, 2, 3])
    p._mark(["Leeds", "Hull", "Genk"], lambda numbers: pytest.fail("a callout gives no numbers"))
    p.callout(b, *["The rent doubled when the lease was renewed, and nobody told the owners"] * n, head="Why")
    faults, _ = save(d, tmp_path / "old.pptx")
    assert faults == [] and circles(p.slide) == {}


# ------------------------------------------------------------------------------------------------- the numbers of the marks
def _marked(d, panels, marks):
    p, asked = _page(d), []
    a, b = p.body.cols(2, 1)
    _chart(p, a)
    for box, points in zip(b.rows(*[1] * len(panels)), panels):
        p.panel(box, *points)
    for names in marks:
        p._mark(names, asked.append)
    return p, asked


def test_two_panels_are_numbered_through(tmp_path):
    d = Deck()
    p, asked = _marked(d, [SAY[:2], SAY[1:]], [["2023", "2024", "2026"]])
    assert save(d, tmp_path / "two.pptx")[0] == []
    got = circles(p.slide)
    assert asked == [[1, 2, 3]] and sorted(got) == [1, 2, 3] and got[1][0].y < got[2][0].y < named(p.slide, "Panel")[1].y < got[3][0].y


def test_what_is_added_between_two_saves_goes_on_counting(tmp_path):
    d = Deck()
    p, asked = _marked(d, [SAY], [["2023"]])
    save(d, tmp_path / "a.pptx")
    p._mark(["2026"], asked.append)
    save(d, tmp_path / "b.pptx")
    assert asked == [[1], [2]] and {n: len(v) for n, v in circles(p.slide).items()} == {1: 1, 2: 1}


@pytest.mark.parametrize("points,marks,lost", [(SAY[:2], ["Hull", "York", "Genk"], ["Genk"]), (SAY[:1], ["Hull", "York", "Genk"], ["York", "Genk"]), (SAY[:2], ["Hull", "York"], []), (SAY, ["Hull"], [])])
def test_every_mark_without_a_point_is_named_and_no_other(tmp_path, points, marks, lost):
    d = Deck()
    _marked(d, [points], [marks])
    faults, _ = save(d, tmp_path / "l.pptx")
    assert [f.split('"')[1] for f in faults if f.startswith("mark ")] == lost


@pytest.mark.parametrize("look", [*SIDES, {"colors": {"dark": "F2C200"}}, {"colors": {"tint": "183A37"}}], ids=[*IDS, "a light dark", "a dark tint"])
def test_a_number_stands_inside_the_panel_before_its_point_and_can_be_read(tmp_path, look):
    d = Deck(**look)
    p, _ = _marked(d, [("**Rent** doubled when the lease was renewed, and nobody told the owners of the hall in time", *SAY[1:])], [["2023", "2026"]])
    save(d, tmp_path / "n.pptx")
    box, everything = named(p.slide, "Panel")[0], shapes(p.slide)
    for n, (dot,) in circles(p.slide).items():
        assert box.x < dot.x and dot.r < box.r and box.y < dot.y and dot.b < box.b and abs(dot.w - dot.h) < 0.01
        assert everything[[id(s.shape._element) for s in everything].index(id(dot.shape._element)) + 1].text.startswith(("Rent", "Two customers")[n - 1])
    assert faint(opened(tmp_path / "n.pptx")) == []
    assert not p._own()                                                            # our own circles are no drawing of the writer


# --------------------------------------------------------------------------------------------- a point that reads the chart
def _said_beside(d, point, exhibit="bars", arabic=False):
    p = _page(d)
    a, b = p.body.cols(2, 1)
    if exhibit == "table":
        p.table(a, ROWS)
    elif exhibit == "bridge":
        p.bridge(a, [("Budget", 10.5), ("Price", -1.6), ("Actual", 8.9)], title="Result, EUR m")
    elif exhibit == "shares":
        p.bars(a, ["Leeds", "Hull"], {"Share of rent": [0.38, 0.62], "Share of sales": [0.2, 0.8]}, title="Share of rent and sales", fmt="0%")
    elif exhibit == "arabic":
        p.bars(a, YEARS, {"الخسارة": [2.1, 3.4, 5.2, 9.1]}, title="الخسارة، مليون يورو")
    else:
        _chart(p, a)
    p.panel(b, point, *SAY[1:])
    return p


@pytest.mark.parametrize("exhibit,point", [("bars", "Loss: 2.1, 3.4, 5.2, 9.1"), ("bars", "**Leeds** fell from EUR 2.1 million in 2023 to EUR 9.1 million in 2026"),
                                           ("table", "Leeds had a rent of EUR 2.1m and a loss of EUR 9.1m"), ("bridge", "The result went from EUR 10.5m to EUR 8.9m"),
                                           ("shares", "Hull has 62% of rent and 80% of sales"), ("arabic", "بلغت الخسارة 2.1 مليون يورو في 2023 و9.1 مليون يورو في 2026")])
def test_a_point_without_a_word_of_its_own_is_told_in_every_exhibit(tmp_path, exhibit, point):
    d = Deck(rtl=exhibit == "arabic")
    _said_beside(d, point, exhibit)
    faults, remarks = save(d, tmp_path / "a.pptx")
    assert faults == [] and len([r for r in remarks if "aloud" in r]) == 1, (faults, remarks)


@pytest.mark.parametrize("exhibit,point", [("bars", "The loss rose to EUR 9.1m from EUR 5.2m when the lease was renewed"), ("bars", "From EUR 5.2m to EUR 9.1m: the rent"),
                                           ("bars", "A loss of EUR 9.1m is more than the EUR 5.2m the bank allows"), ("bars", "The loss of EUR 9.1m"), ("bars", "2025 and 2026 were the years of the port"),
                                           ("bars", "The loss went from EUR 2.1m to EUR 9.4m"), ("table", "Leeds loses EUR 9.1m on a rent of EUR 2.1m, so it closes first"),
                                           ("bridge", "Price took EUR 1.6m of the EUR 10.5m, mostly in Hull"), ("bars", "9.1 gegen 5.2, weil die Miete stieg"), ("bars", "De 2,1 à 9,1 à cause du loyer"),
                                           ("arabic", "ارتفعت الخسارة من 2.1 إلى 9.1 بسبب الإيجار"), ("bars", "Потери выросли с 2,1 до 9,1 из-за аренды")])
def test_a_point_with_a_word_of_its_own_is_left_alone(tmp_path, exhibit, point):
    d = Deck(rtl=exhibit == "arabic")
    _said_beside(d, point, exhibit)
    assert not any("aloud" in r for r in save(d, tmp_path / "b.pptx")[1])


def test_three_short_points_beside_a_chart_are_a_good_page(tmp_path):
    d = Deck()
    p = _page(d)
    a, b = p.body.cols(2, 1)
    _chart(p, a)
    p.panel(b, "The rent doubled", "Two customers left", "Night shifts stay")
    right(d, tmp_path / "t.pptx")


# ------------------------------------------------------------------------------------------------------------- next steps
def _steps(d, *steps, box=None):
    p = d.page("The work is shared out and ends in the middle of July", source="Plan of 5 May")
    p.steps(box(p) if box else p.body, *steps)
    return p


PAID = [("12 May", "Pay EUR 3m to the bank", "CFO"), ("20 May", "Sign for EUR 40k of rent", "COO"), ("1 June", "Sell 1,200 pallets", "Head of stores"), ("July", "Close the books", "CFO")]


@pytest.mark.parametrize("look", SIDES, ids=IDS)
def test_figures_in_steps_are_read_once_and_named_by_their_own_row(tmp_path, look):
    d = Deck(**look)
    _steps(d, *PAID)
    save(d, tmp_path / "f.pptx")
    got = items(opened(tmp_path / "f.pptx"))
    assert sorted(f for _, f in got) == ["1,200", "EUR 3m", "EUR 40k"], got
    for label, figure in got:
        others = [a for _, a, _ in PAID if figure not in a]
        assert not any(a in label for a in others), (label, figure)


def test_figures_by_name_and_minus_signs_in_steps(tmp_path):
    d = Deck()
    d.figures({"rent": "EUR 3m"})
    p = _steps(d, ("12 May", "Pay {rent}", "CFO"), ("20 May", "Tell the staff", "{rent} team"))
    save(d, tmp_path / "n.pptx")
    assert [[plain(c.text) for c in r.cells] for r in tables(p.slide)[0].rows] == [["12 May", "Pay EUR 3m", "CFO"], ["20 May", "Tell the staff", "EUR 3m team"]]


@pytest.mark.parametrize("steps,table", [
    ([("12 May", "Call the bank", "CFO"), ("20 May", "Sign", "")], True),
    ([("12 May", "Call the bank", "CFO"), ("20 May", "Sign")], True),
    ([("12 May", "Call the bank", None), ("20 May", "Sign", "COO")], True),
    ([["12 May", "Call the bank", "CFO"], ["20 May", "Sign", "COO"]], True),
    ([("12 May", "Call the bank", ""), ("20 May", "Sign", "")], False),
    ([("12 May", "Call the bank"), ("20 May", "Sign")], False),
    ([("12 May", "Call the bank", "CFO")], False),
    ([("Buy", "Dear", "Ours", "Stays"), ("Lease", "Cheap", "Theirs", "Ends")], False),
    ([("Buy", "The hall is ours for good, and so is each repair of the roof, the floor and the doors that comes with a hall of its age", "Bank"), ("Lease", "Cheap", "Us")], False)])
def test_when_steps_are_a_table_and_that_nothing_is_lost(tmp_path, steps, table):
    d = Deck()
    p = _steps(d, *steps)
    save(d, tmp_path / "w.pptx")
    assert bool(tables(p.slide)) == table and [k for k, _, _ in p.made] == ["steps"]
    said = " ".join(plain(c.text) for t in tables(p.slide) for r in t.rows for c in r.cells) + " ".join(s.text for s in shapes(p.slide))
    assert all(t in said for it in steps for t in it if t) and "None" not in said


@pytest.mark.parametrize("title,steps,heads", [
    ("The work is shared out and ends in July", [("12 May", "Call the bank", "CFO"), ("By June", "Sign the lease", "COO")], ["Date", "Step", "Owner"]),
    ("Le magasin ferme en juillet et les clés sont rendues", [("12 mai", "Appeler la banque", "DAF"), ("juin", "Rendre les clés du site", "Gérant")], ["Date", "Étape", "Responsable"]),
    ("يُغلق المتجر في يوليو وتُعاد المفاتيح", [("12 مايو", "الاتصال بالبنك وطلب الشروط", "المدير المالي"), ("يونيو", "إعادة المفاتيح إلى المالك", "المدير")], ["الموعد", "الخطوة", "المسؤول"]),
    ("The board decides and the mill closes", [("14 January", "Board", "Decide on the mill."), ("June", "Operations", "Close the mill.")], None),       # who comes before what: all three headings or none
    ("The board decides and the mill closes", [("By 12 May", "Board", "Decide"), ("By June", "Ops", "Close")], None),
    ("The board decides and the mill closes", [("As soon as we can", "Call the bank", "CFO"), ("Then", "Sign the lease", "COO")], None),                          # a row of headings that begins with an empty cell
    ("The lease costs less and the bank agrees to it", [("Buy", "Dear", "Ours"), ("Lease", "Cheap", "Theirs")], None),
    ("The lease ends and the stock moves to the port", [("12 May", "الاتصال بالبنك وطلب الشروط", "المدير المالي"), ("June", "إعادة المفاتيح إلى المالك", "المدير")], ["Date", "Step", "Owner"]),
    ("يُغلق المتجر في Leeds وتُعاد المفاتيح إلى المالك", [("12 May", "Call the bank and ask for the terms", "CFO"), ("June", "Hand the keys to the owner of the hall", "COO")], ["الموعد", "الخطوة", "المسؤول"]),
    ("Leeds", [("12 مايو", "الاتصال بالبنك", "المدير المالي"), ("يونيو", "إعادة المفاتيح إلى المالك", "المدير")], None),                     # a name tells no language
    ("Sklep zamyka się w lipcu", [("12 maja", "Zadzwonić do banku", "CFO"), ("20 lipca", "Oddać klucze", "COO")], None)])                 # no word in a language we do not have
def test_the_headings_of_steps_say_only_what_is_sure(tmp_path, title, steps, heads):
    d = Deck(rtl="المت" in title)
    p = d.page(title)
    p.steps(p.body, *steps)
    assert save(d, tmp_path / "h.pptx")[0] == []
    rows = [[plain(c.text) for c in r.cells][::-1 if d.rtl else 1] for r in tables(p.slide)[0].rows]         # from right to left the kit turns the columns itself
    assert rows[len(rows) - len(steps):] == [list(s) for s in steps] and rows[:-len(steps)] == ([heads] if heads else [])


@pytest.mark.parametrize("n", [3, 7, 12])
@pytest.mark.parametrize("rtl", [False, True])
def test_a_page_of_next_steps_raises_nothing(tmp_path, n, rtl):
    d = Deck(rtl=rtl)
    p = _steps(d, *[(f"{i + 1} يونيو", "نقل المخزون إلى القاعة الجديدة", "مدير المخازن") if rtl else (f"{i + 1} June", "Move the stock", "COO") for i in range(n)])
    faults, remarks = save(d, tmp_path / "s.pptx")
    assert faults == [] and not [r for r in remarks if "empty" not in r]
    shown, = tables(p.slide)
    heights = {round(r.height / 914400, 2) for r in shown.rows}
    assert len(heights) == 2 and faint(opened(tmp_path / "s.pptx")) == []


def test_steps_in_a_narrow_column_wrap_their_words_and_break_no_date(tmp_path):
    d = Deck()
    p = d.page("Leeds closes in July", source="Plan of 5 May")
    a, b = p.body.cols(2, 1)
    _chart(p, a)
    p.steps(b, *[(f"{i} September", "Agree the new price list with the three largest customers", "Head of sales") for i in (12, 20, 28)])
    assert save(d, tmp_path / "n.pptx")[0] == []
    shown, = tables(p.slide)
    size = shown.cell(0, 0).text_frame.paragraphs[0].runs[0].font.size.pt
    assert D._lines("28 September", size, shown.columns[0].width / 914400, True) == 1


@pytest.mark.parametrize("part", ["steps", "timeline"])
@pytest.mark.parametrize("entries", [(), ("12 May", "June"), (("12 May", "Call"), "June"), ((),)])
def test_dates_without_their_brackets_are_an_error_with_an_example(part, entries):
    p = _page(Deck())
    with pytest.raises(ValueError, match=rf"{part} needs a date .* p\.{part}\(box, \("):
        getattr(p, part)(p.body, *entries)


# -------------------------------------------------------------------------------------- a pitch, a workshop, the drawn pages
@pytest.mark.parametrize("look", SIDES[:2], ids=IDS[:2])
def test_a_pitch_and_a_workshop_deck_draw_as_they_should(tmp_path, look):
    d = Deck(**look)
    d.cover("Cold stores that fill themselves", "Pitch to investors, May 2026")
    p = _page(d, "Every store we opened paid for itself in two years")
    a, b = p.body.cols(2, 1)
    p.bars(a, YEARS, {"Result": [-1.2, 0.4, 2.3, 3.9]}, title="Result of a new store, EUR m")
    p.panel(b, "**Rent** is paid from the second year on", "**Staff** come from stores nearby", "**The next three** need the same start", head="Why it works")
    p._mark(["2024", "2026"], lambda numbers: None)
    p = _page(d, "We know the market and still lack people in the north")
    for i, row in enumerate(p.body.rows(1, 1)):
        for j, b in enumerate(row.cols(1, 1)):
            p.panel(b, "The team has sold here for nine years and knows every buyer", "Stores lie close to the port, so goods arrive in one night", head=("Strong", "Weak", "Chances", "Risks")[2 * i + j])
    p = d.page("The first store opens in autumn, and the bank decides before")
    top, low = p.body.rows(1, 1)
    p.timeline(top, ("12 May", "Bank decides", "", "key"), ("June", "Lease signed"), ("October", "Doors open"))
    p.steps(low, ("5 May", "Send the plan", "CFO"), ("20 May", "Choose the site", "COO"), ("1 June", "Hire the manager", "Head of staff"))
    right(d, tmp_path / "pitch.pptx")
    assert faint(opened(tmp_path / "pitch.pptx")) == []
    drawn_right(tmp_path, "pitch.pptx")


@pytest.mark.parametrize("rtl", [False, True], ids=["an English deck", "an Arabic deck"])
def test_english_and_arabic_on_one_page_keep_the_side_of_the_deck(tmp_path, rtl):
    d = Deck(rtl=rtl)
    p = _page(d, "خسائر Leeds ارتفعت كل عام منذ 2023" if rtl else "Leeds (ليدز) lost more in each of the last four years")
    a, b = p.body.cols(2, 1)
    _chart(p, a)
    p.panel(b, "**الإيجار** بلغ EUR 2.1m بعد تجديد العقد مع Hull Estates", "**The bank** (البنك) wants a plan before the summer", head="لماذا Why")
    p._mark(["2024", "2026"], lambda numbers: None)
    p = _page(d, "العمل موزع حتى يوليو" if rtl else "The work is shared out until July")
    p.steps(p.body, ("12 May", "الاتصال بـ Hull Estates بشأن EUR 40k", "CFO"), ("20 مايو", "Sign the new lease", "المدير المالي"), ("June", "نقل المخزون", "COO"), ("30 يونيو", "Hand back the keys", "COO"))
    right(d, tmp_path / "m.pptx")
    prs = opened(tmp_path / "m.pptx")
    box, dots = named(prs.slides[0], "Panel")[0], circles(prs.slides[0])
    assert all((dot.mx > box.mx) == rtl for (dot,) in dots.values()) and sorted(dots) == [1, 2]
    shown, = tables(prs.slides[1])
    assert shown._tbl.tblPr.get("rtl") != "1" and plain(shown.cell(0, 2 if rtl else 0).text) == ("الموعد" if rtl else "Date")         # turned by the kit, not by the table
    assert {par.get("rtl", "0") for par in shown._tbl.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}pPr")} == {"1" if rtl else "0"}
    assert "EUR 40k" in [f for _, f in items(prs)]
    drawn_right(tmp_path, "m.pptx")


def test_a_workshop_deck_raises_nothing(tmp_path):
    d = Deck()
    d.cover("Where the northern stores go next", "Workshop, 12 May 2026")
    p = d.page("Six ideas are on the table, and two need no money")
    ideas = (("Shared van", "Hull and York order together from June"), ("Night stock", "One team fills both halls"), ("Own labels", "Print them in Genk"),
             ("Fewer sorts", "Drop what sells less than once a week"), ("Port store", "Rent a hall by the quay"), ("Training", "Two days for each new manager"))
    for row, three in zip(p.body.rows(1, 1), (ideas[:3], ideas[3:])):
        for b, (head, words) in zip(row.cols(1, 1, 1), three):
            p.panel(b, words, "Asked for by the stores since spring", head=head)
    p = d.page("Four things are settled before the autumn")
    p.steps(p.body, ("20 May", "Pick two ideas to try", "Heads of stores"), ("1 June", "Order the shared van", "Purchasing"), ("30 June", "Report what it saved", "CFO"), ("1 September", "Decide on the port store", "Board"))
    right(d, tmp_path / "w.pptx")
    drawn_right(tmp_path, "w.pptx")
