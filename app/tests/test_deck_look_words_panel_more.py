"""More of the panel, the marks, the timeline and the steps: other inputs that would break the same way, and right pages that must stay silent."""
import pytest

from deck_look import IDS, SIDES, Colours, circles, faint, named, opened, right, save, saying, shapes, tables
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
    assert low < foot - 2                                                          # and no tint without words down to its foot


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
