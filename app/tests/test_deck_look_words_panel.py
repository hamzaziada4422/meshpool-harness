"""The panel that reads an exhibit, the numbers it shares with the marks, panels in a two-by-two, the timeline, and steps with an
owner as a table."""
import pytest

from deck_look import (IDS, SIDES, Colours, brought_out, cells, circles, drawn_right, faint, items, named, off_the_page, opened, plain, right,
                       save, saying, shapes, tables, words_over_words)
import deck as D
from deck import Deck, Page

YEARS, LOSS = ["2023", "2024", "2025", "2026"], {"Loss": [2.1, 3.4, 5.2, 9.1]}
WHY = ("**The rent** doubled when the lease was renewed", "**Two customers** moved to the port", "**Night shifts** stay until June")


def _sheet(p):
    """The room for a chart and its panel. On an upright sheet something stands under them, or most of it would be empty, as save() says."""
    if D.W > D.H:
        return p.body
    top, low = p.body.rows(1, 1)
    p.table(low, [["Step", "What happens", "Who"],
                  *[["Move" if i % 2 else "Count", "The stock of one hall goes to the port", "Head of stores"] for i in range(10)]], title="How the halls are emptied")
    return top


def _beside(points=WHY, head="Why it grew", chart=True, marks=(), first=False, **look):
    """A chart with a panel beside it. marks: what a part says it brought out. Returns the deck, the page and the numbers asked for."""
    d, asked = Deck(**look), []
    p = d.page("Leeds lost more in each of the last four years", source="Accounts 2026")
    a, b = _sheet(p).cols(*((3, 2) if look.get("paper") else (2, 1)))

    def exhibit():
        if chart:
            p.bars(a, YEARS, LOSS, title="Loss of Leeds, EUR m")
        else:
            p.table(a, [["Site", "Loss, EUR m"], *[[y, str(v)] for y, v in zip(YEARS, LOSS["Loss"])]])
        for names in marks:
            brought_out(p, names, asked)
    if first:
        p.panel(b, *points, head=head)
        exhibit()
    else:
        exhibit()
        p.panel(b, *points, head=head)
    return d, p, asked


# -------------------------------------------------------------------------------------------------------------- the panel
@pytest.mark.parametrize("look", SIDES, ids=IDS)
def test_a_panel_beside_a_chart_is_a_good_page(tmp_path, look):
    d, p, _ = _beside(**look)
    right(d, tmp_path / "p.pptx")
    said = [saying(p.slide, words)[0] for words in ("Why it grew", "The rent doubled", "Two customers", "Night shifts")]
    assert len({round(s.x, 2) for s in said}) == 1 and all(a.b <= b.y for a, b in zip(said, said[1:]))
    assert circles(p.slide) == {}                                                  # nothing is marked, so nothing is numbered
    prs = opened(tmp_path / "p.pptx")
    assert faint(prs) == [] and off_the_page(prs) == [] and words_over_words(prs.slides[0]) == []


@pytest.mark.parametrize("points", [WHY[:2], WHY], ids=["two", "three"])
def test_a_panel_is_as_high_as_its_words_and_has_no_ground(tmp_path, points):
    """It was a grey box down to the foot of the chart with its points pulled apart to fill it."""
    d, p, _ = _beside(points)
    save(d, tmp_path / "h.pptx")
    said, chart = [saying(p.slide, t.split("**")[1])[0] for t in points], named(p.slide, "Chart")[0]
    colours = Colours(opened(tmp_path / "h.pptx"))
    assert not named(p.slide, "Panel") and all(colours.fill(s.shape) is None for s in said)
    assert all(abs(b.y - a.b - 0.2) < 0.01 for a, b in zip(said, said[1:])) and said[-1].b < chart.b - 1


def test_a_panel_is_remembered_in_one_word(tmp_path):
    d, p, _ = _beside()
    given = next(g for k, _, g in p.made if k == "panel")
    assert given["head"] == "Why it grew" and len(given["words"]) == 3


@pytest.mark.parametrize("n,fine", [(1, True), (2, True), (4, True), (5, False), (7, False)])
def test_five_points_are_too_many_for_a_panel(tmp_path, n, fine):
    d, p, _ = _beside([f"Reason {w} is that costs in the north rose with the price of power" for w in "one two three four five six seven".split()[:n]])
    faults, _ = save(d, tmp_path / "n.pptx")
    assert (not any("points" in f for f in faults)) == fine, faults


@pytest.mark.parametrize("points", [("The rent doubled in the spring", ""), ("The rent doubled in the spring", "", "Two customers moved"), ("The rent doubled in the spring", None)])
def test_an_empty_point_leaves_nothing_behind(tmp_path, points):
    d, p, _ = _beside(points)
    save(d, tmp_path / "e.pptx")
    assert circles(p.slide) == {} and all(s.text for s in named(p.slide, "Text"))


def test_a_panel_takes_figures_by_name(tmp_path):
    d = Deck()
    d.figures({"rent": "EUR 3m"})
    p = d.page("Leeds lost more in each of the last four years", source="Accounts 2026")
    a, b = p.body.cols(2, 1)
    p.bars(a, YEARS, LOSS, title="Loss of Leeds, EUR m")
    p.panel(b, "The rent rose to {rent} when the lease was renewed", "Two customers moved to the port", head="Rent of {rent}")
    right(d, tmp_path / "f.pptx")
    assert saying(p.slide, "rose to EUR 3m") and saying(p.slide, "Rent of EUR 3m") and not saying(p.slide, "{")


def test_the_old_name_still_draws_a_panel(tmp_path):
    d = Deck()
    p = d.page("Leeds lost more in each of the last four years", source="Accounts 2026")
    a, b = p.body.cols(2, 1)
    p.bars(a, YEARS, LOSS, title="Loss of Leeds, EUR m")
    p.callout(b, "The rent doubled when the lease was renewed.", "Two customers moved to the port.", head="Why")
    right(d, tmp_path / "old.pptx")
    assert saying(p.slide, "The rent doubled")
    assert "callout" not in vars(Page)                                             # an old name is no part of the guide
    with pytest.raises(AttributeError):
        p.calout


# ------------------------------------------------------------------------------------------------- the numbers of the marks
@pytest.mark.parametrize("first", [False, True], ids=["exhibit first", "panel first"])
@pytest.mark.parametrize("look", SIDES, ids=IDS)
def test_marks_and_points_have_the_same_numbers(tmp_path, look, first):
    d, p, asked = _beside([{"2026": "Two customers moved to the port", "2024": "The rent doubled when the lease was renewed"}, WHY[2]], marks=[["2026", "2024"]], first=first, **look)
    right(d, tmp_path / "m.pptx")
    assert asked == [[(1, "2026"), (2, "2024")]]                                   # as they stand in the exhibit, from the left
    got = circles(p.slide)
    assert sorted(got) == [1, 2] and all(len(v) == 1 for v in got.values())
    for n, words in ((1, "2026: Two customers"), (2, "2024: The rent doubled")):   # the third point is what follows and has none
        dot, said = got[n][0], saying(p.slide, words)[0]
        assert said.y - 0.1 <= dot.my <= said.y + 0.45                             # level with the first line
        assert dot.x > said.r - 0.05 if look.get("rtl") else dot.r < said.x + 0.05
    prs = opened(tmp_path / "m.pptx")
    assert faint(prs) == [] and [f for _, f in items(prs)] == ["2.1", "3.4", "5.2", "9.1"]


def test_two_exhibits_are_numbered_through(tmp_path):
    d, p, asked = _beside([{"Hull": "The hall stands half empty", "2024": "The rent doubled", "Leeds": "Two customers left"}], marks=[["2024"], ["Leeds", "Hull"]])
    save(d, tmp_path / "two.pptx")
    assert asked == [[(1, "2024")], [(2, "Leeds"), (3, "Hull")]] and sorted(circles(p.slide)) == [1, 2, 3]
    assert [s.text.split(":")[0] for s in sorted(named(p.slide, "Text"), key=lambda s: s.y)] == ["2024", "Leeds", "Hull"]          # the points follow the numbers


def test_a_deck_saved_twice_has_its_circles_once(tmp_path):
    d, p, asked = _beside([{"2024": "The rent doubled", "2026": "Two customers left"}], marks=[["2024", "2026"]])
    save(d, tmp_path / "a.pptx")
    once = len(shapes(p.slide))
    save(d, tmp_path / "b.pptx")
    assert len(asked) == 1 and sorted(circles(p.slide)) == [1, 2] and len(shapes(p.slide)) == once


@pytest.mark.parametrize("points", [WHY, [{"Leeds": "Its largest customer left"}, *WHY[1:]]], ids=["points without a name", "one with a name"])
def test_marks_and_points_get_no_number_unless_both_name_the_same_two_things(tmp_path, points):
    """The first points of a panel had the numbers of the marks by themselves, so a point about something else explained the wrong bar."""
    d, p, asked = _beside(points, marks=[["Leeds", "Hull"]])
    right(d, tmp_path / "g.pptx")
    assert asked == [] and circles(p.slide) == {} and (points is WHY or saying(p.slide, "Leeds: Its largest customer left"))


def test_a_point_that_names_what_no_exhibit_brings_out_is_remarked_on(tmp_path):
    d, p, asked = _beside([{"Leeds": "Its largest customer left", "Hull": "The hall stands half empty", "Genk": "The lease ends in June"}], marks=[["Leeds", "Hull"]])
    faults, remarks = save(d, tmp_path / "n.pptx")
    assert faults == [] and len(remarks) == 1 and "Genk" in remarks[0] and "mark=" in remarks[0] and "Hull" not in remarks[0]
    assert sorted(circles(p.slide)) == [1, 2] and saying(p.slide, "Genk: The lease ends")


# --------------------------------------------------------------------------------------------- a point that reads the chart
ALOUD = ["The loss was EUR 2.1m in 2023 and EUR 9.1m in 2026", "It went from 3.4 in 2024 to 5.2 in 2025 and 9.1 in 2026"]


@pytest.mark.parametrize("point", ALOUD)
def test_a_point_that_only_reads_the_chart_aloud_is_remarked_on(tmp_path, point):
    d, p, _ = _beside((point, "Two customers moved to the port", "Night shifts stay until June"))
    faults, remarks = save(d, tmp_path / "l.pptx")
    assert faults == [] and any("aloud" in r for r in remarks), remarks


@pytest.mark.parametrize("point", ["The loss went from EUR 2.1m to EUR 9.1m because the rent doubled",
                                   "The rent rose by EUR 3m, which explains half of the step to EUR 9.1m",
                                   "Leeds would need 5,200 more pallets to cover EUR 9.1m",
                                   "By 2026 the rent alone cost more than the staff",
                                   "ارتفعت الخسارة من 2.1 إلى 9.1 لأن الإيجار تضاعف"])
def test_a_point_that_explains_is_left_alone(tmp_path, point):
    d, p, _ = _beside((point, "Two customers moved to the port", "Night shifts stay until June"))
    right(d, tmp_path / "x.pptx")


def test_the_words_on_a_panel_count_like_all_others(tmp_path):
    long = " ".join(["the price of power rose and nobody told the owners in time"] * 4)
    d, p, _ = _beside([f"First {long}", f"Second {long}", f"Third {long}"])
    _, remarks = save(d, tmp_path / "w.pptx")
    assert any(" words" in r for r in remarks)


# -------------------------------------------------------------------------------------------------------- panels in a grid
def _grid(part, rows, cols, **look):
    d = Deck(**look)
    p = d.page("We know the market and still lack people in the north", source="Workshop, 12 May 2026")
    for i, row in enumerate(p.body.rows(*[1] * rows)):
        for j, b in enumerate(row.cols(*[1] * cols)):
            getattr(p, part)(b, "The team has sold here for nine years and knows every buyer",
                             "Stores lie close to the port, so goods arrive in one night", head=f"Side {'ABCDEF'[i * cols + j]}")
    return d, p


@pytest.mark.parametrize("part", ["callout", "panel"])
@pytest.mark.parametrize("rows,cols", [(2, 2), (2, 3), (3, 2)])
def test_panels_under_panels_are_no_summary(tmp_path, rows, cols, part):
    d, p = _grid(part, rows, cols)
    faults, _ = save(d, tmp_path / "grid.pptx")
    assert not any("summary" in f for f in faults), faults


@pytest.mark.parametrize("look", SIDES, ids=IDS)
def test_a_two_by_two_of_panels_raises_nothing(tmp_path, look):
    d, p = _grid("panel", 2, 2, **look)
    faults, remarks = save(d, tmp_path / "swot.pptx")
    assert [f for f in faults if not (look.get("paper") and "empty" in f)] == [] and not any(" words" in r for r in remarks)      # a sheet needs more than this
    assert len([s for s in shapes(p.slide) if s.name == "Heading"]) == 4 and words_over_words(p.slide) == []


@pytest.mark.parametrize("above", ["bars", "table", "text", "numbers", "mixed"])
def test_a_panel_right_across_under_the_page_is_still_a_summary(tmp_path, above):
    d = Deck()
    p = d.page("Leeds lost more in each of the last four years", source="Accounts 2026")
    top, low = p.body.rows(3, 1)
    if above == "bars":
        p.bars(top, YEARS, LOSS, title="Loss of Leeds, EUR m")
    elif above == "table":
        p.table(top, [["Year", "Loss, EUR m"], ["2023", "2.1"], ["2024", "3.4"], ["2025", "5.2"], ["2026", "9.1"]])
    elif above == "text":
        p.text(top, "The rent doubled when the lease was renewed.", "Two customers moved to the port.", "Night shifts stay until June.")
    elif above == "numbers":
        p.numbers(top, ("EUR 9.1m", "loss in 2026"), ("EUR 2.1m", "loss in 2023"))
    else:                                                                          # a panel and a chart side by side, and a panel under both
        a, b = top.cols(1, 2)
        p.panel(a, "The rent doubled when the lease was renewed")
        p.bars(b, YEARS, LOSS, title="Loss of Leeds, EUR m")
    p.panel(low, "Leeds should close in June, when the lease ends")
    faults, _ = save(d, tmp_path / "foot.pptx")
    assert any("summary" in f for f in faults), faults


# -------------------------------------------------------------------------------------------------------- timeline and steps
def test_the_key_date_has_the_accent_and_the_others_are_grey(tmp_path):
    d = Deck()
    p = d.page("The lease ends in June, and the bank decides before", source="Lease contract")
    p.timeline(p.body, ("12 May", "Bank agrees"), ("June", "Lease ends", "", "key"), ("July", "Keys go back"))
    assert save(d, tmp_path / "t.pptx")[0] == []
    assert [s.shape.fill.fore_color.theme_color for s in named(p.slide, "Timeline marker")] == [D.MUTED, D.MAIN, D.MUTED]
    prs = opened(tmp_path / "t.pptx")
    assert faint(prs) == []                                                        # a grey dot, and dates that can still be read
    warm = Colours(prs).slot["accent2"]
    assert all(Colours(prs).hex(r._r.find(".//{*}solidFill")) != warm for s in shapes(prs.slides[0]) if s.text and not s.shape.is_placeholder
               for q in s.shape.text_frame.paragraphs for r in q.runs if r._r.find(".//{*}solidFill") is not None)


NEXT = [("12 May", "Call the bank", "CFO"), ("20 May", "Sign the lease in Hull", "COO"), ("1 June", "Move the stock", "Head of stores"),
        ("30 June", "Hand back the keys", "COO"), ("15 July", "Close the books of Leeds", "CFO")]


@pytest.mark.parametrize("look", SIDES, ids=IDS)
def test_steps_with_an_owner_are_a_table(tmp_path, look):
    d = Deck(**look)
    p = d.page("Five steps close Leeds by the middle of July")                     # no figures, so no source is missing
    p.steps(p.body, *NEXT)
    faults, _ = save(d, tmp_path / "s.pptx")
    assert [f for f in faults if not (look.get("paper") and "empty" in f)] == []       # five rows are little for a sheet
    assert [k for k, _, _ in p.made] == ["steps"]
    table, = tables(p.slide)
    turned = bool(look.get("rtl"))                                                  # from right to left the kit turns the columns itself, the date stands on the right
    rows = cells(table)
    assert [r for r in rows if r[0] == "12 May"] == [["12 May", "Call the bank", "CFO"]]
    assert [r[0] for r in rows if r[0][:1].isdigit()] == [x[0] for x in NEXT]
    assert not named(p.slide, "Panel") and items(opened(tmp_path / "s.pptx")) == []
    first = table.cell(len(rows) - 1, 2 if turned else 0).text_frame.paragraphs[0].runs[0]
    assert first.font.bold and first.font.color.theme_color == D.MAIN


def test_steps_of_an_old_script_lose_nothing(tmp_path):
    d = Deck()
    p = d.page("Three things are done before Christmas")
    p.steps(p.body, ("By 15 December", "Freight", "Rebook the two invoices"), ("By 18 December", "Stock", "Count the two halls"),
            ("By 20 December", "Bank", "Send the letter"), ("By 21 December", "Rent", ""))
    save(d, tmp_path / "old.pptx")
    said = " ".join(c for t in tables(p.slide) for r in cells(t) for c in r) + " ".join(s.text for s in shapes(p.slide))
    for words in ("By 15 December", "Freight", "Rebook the two invoices", "Count the two halls", "Send the letter", "Rent"):
        assert words in said


@pytest.mark.parametrize("steps", [(("By 12 May", "Call the bank and ask for the terms"), ("June", "Move the stock to Hull in one weekend")),
                                   (("Move", "The stock goes first, the people follow a week later.", "Nobody works on two sites at a time, so the night shift stays in Leeds until the last pallet has left."),
                                    ("Close", "The keys go back on 30 June.", "The landlord takes the hall as it stands and pays for the racks that stay behind for the next tenant."))])
def test_two_things_or_long_ones_stay_on_panels(tmp_path, steps):
    d = Deck()
    p = d.page("Leeds closes in two steps, and the stock goes first")
    a, b = p.body.rows(1, 1)
    p.steps(a, *steps)
    p.timeline(b, ("May", "Bank"), ("June", "Move"), ("July", "Keys"))
    save(d, tmp_path / "two.pptx")
    assert tables(p.slide) == [] and len(named(p.slide, "Panel")) == 2


# ----------------------------------------------------------------------------------------------------------- whole pages
@pytest.mark.parametrize("look", SIDES, ids=IDS)
def test_good_pages_raise_nothing(tmp_path, look):
    """A pitch and a workshop: an exhibit with its panel, a two-by-two, dates with what happens beside them, and next steps."""
    ar = look.get("rtl")

    def w(en, arabic):
        return arabic if ar else en
    d = Deck(**look)
    p = d.page(w("Every store we opened paid for itself in two years", "كل متجر افتتحناه غطى تكلفته خلال سنتين"), source=w("Store accounts, 2026", "حسابات المتاجر، 2026"))
    a, b = _sheet(p).cols(*((3, 2) if look.get("paper") else (2, 1)))
    p.bars(a, ["2023", "2024", "2025", "2026"], {w("Result", "النتيجة"): [-1.2, 0.4, 2.3, 3.9]}, title=w("Result of a new store, EUR m", "نتيجة المتجر الجديد، مليون يورو"))
    p.panel(b, w("**Rent** is paid from the second year on", "**الإيجار** يُدفع من السنة الثانية"),
            w("**Staff** come from stores nearby", "**الموظفون** يأتون من متاجر قريبة"),
            w("**The next three** need the same start", "**المتاجر الثلاثة القادمة** تحتاج البداية نفسها"), head=w("Why it works", "لماذا ينجح"))
    p = d.page(w("The bank decides in May, and the first store opens in autumn", "يقرر البنك في مايو ويُفتتح المتجر الأول في الخريف"))
    top, low = p.body.rows(1, 1)
    p.timeline(top, (w("12 May", "12 مايو"), w("Bank decides", "قرار البنك"), "", "key"), (w("June", "يونيو"), w("Lease signed", "توقيع العقد")),
               (w("October", "أكتوبر"), w("Doors open", "الافتتاح")))
    p.steps(low, (w("5 May", "5 مايو"), w("Send the plan", "إرسال الخطة"), w("CFO", "المدير المالي")), (w("20 May", "20 مايو"), w("Choose the site", "اختيار الموقع"), w("COO", "مدير العمليات")),
            (w("1 June", "1 يونيو"), w("Hire the manager", "تعيين المدير"), w("Head of staff", "مدير الموظفين")))
    right(d, tmp_path / "good.pptx")
    prs = opened(tmp_path / "good.pptx")
    assert faint(prs) == [] and off_the_page(prs) == [] and all(words_over_words(s) == [] for s in prs.slides)
    assert [f for _, f in items(prs)] == ["-1.2", "0.4", "2.3", "3.9"]
    assert not any(plain(s.text).isupper() and len(s.text) > 4 for sl in prs.slides for s in shapes(sl))
    drawn_right(tmp_path, "good.pptx")
