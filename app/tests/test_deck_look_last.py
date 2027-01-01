"""What the last blind comparison of the new look showed: a legend that kept the grey, a limit drawn as two bars, a marker a month late, 2.1x for
2.0497, and figures of titles and bridges behind "and 15 more places"."""
import contextlib
import io
import itertools
import re

import pytest

from deck_look import SIDES, IDS, charts, named, opened, plain, real_series, save, shapes, tables
import deck as D
from deck import Deck


def _made(tmp_path, draw, title="The lamp costs more than you may give", options=(), **look):
    d = Deck(**look)
    if options:
        d.options(*options)
        d.limits([])
    p = d.page(title, source="Accounts 2026")
    draw(p, p.body)
    faults, _ = save(d, tmp_path / "m.pptx")
    return opened(tmp_path / "m.pptx").slides[0], faults


def _hue(form):
    c = form.fill.fore_color
    return c.theme_color, round(c.brightness, 2)


# ------------------------------------------------------------------------------------------------ the legend and mark=
def _bars(chart):
    """[(colour in the legend, [the colour of each bar])] of each series."""
    from pptx.oxml.ns import qn
    out = []
    for s in chart.plots[0].series:
        own = {int(p.find(qn("c:idx")).get("val")) for p in s._element.iterfind(qn("c:dPt"))}
        out.append((_hue(s.format), [_hue(s.points[j].format) if j in own else _hue(s.format) for j in range(len(s.values))]))
    return out


TWO = {"Budget": [5, 7, 6], "Actual": [4, 8, 9]}
THREE = {**TWO, "Last year": [3, 5, 8]}


@pytest.mark.parametrize("look", SIDES, ids=IDS)
@pytest.mark.parametrize("series,mark,how,seen", [(TWO, ["York"], {}, {(0, 2), (1, 2)}), (THREE, ["Leeds", "York"], {}, {(i, j) for i in range(3) for j in (0, 2)}), (THREE, [("York", "Actual")], {}, {(1, 2)}),
                                                  (TWO, ["York"], {"across": True}, {(0, 2), (1, 2)}), (THREE, ["York"], {"stacked": True}, {(i, 2) for i in range(3)})], ids=["two", "three", "one bar", "lying", "stack"])
def test_the_legend_has_the_colour_of_what_is_brought_out(tmp_path, look, series, mark, how, seen):
    """With mark= it kept the grey, and nothing on the page explained the two blues of the marked bars."""
    slide, _ = _made(tmp_path, lambda p, box: p.bars(box, ["Leeds", "Hull", "York"], series, title="Sales, EUR m", mark=mark, **how), **look)
    for i, (key, bars) in enumerate(_bars(charts(slide)[0])):
        for j, hue in enumerate(bars):
            assert (hue == key) == ((i, j) in seen or not any(i == x for x, _ in seen)), (i, j, key, bars)


FIVE = {n: [3 + i, 9 - i, 4 + i] for i, n in enumerate(("North", "South", "West", "East", "Coast"))}


@pytest.mark.parametrize("look", SIDES, ids=IDS)
@pytest.mark.parametrize("how", [{}, {"stacked": True}, {"across": True}], ids=["beside", "stack", "lying"])
@pytest.mark.parametrize("series,mark,out", [
    (TWO, [("Leeds", "Budget"), ("York", "Actual")], {(0, 0), (1, 2)}),
    (THREE, ["Budget", ("York", "Last year")], {(0, 0), (0, 1), (0, 2), (2, 2)}),
    (THREE, ["Hull", ("York", "Budget")], {(0, 1), (1, 1), (2, 1), (0, 2)}),
    (THREE, ["Budget", "Hull"], {(0, 0), (0, 1), (0, 2), (1, 1), (2, 1)}),
    (FIVE, [("Leeds", n) for n in FIVE], {(i, 0) for i in range(5)})], ids=["two points", "series and point", "column and point", "series and column", "five points"])
def test_each_series_that_is_brought_out_has_a_colour_of_its_own(tmp_path, look, how, series, mark, out):
    """Points of two series had the same accent, in the bars and in the legend, and nobody could tell which was which."""
    slide, _ = _made(tmp_path, lambda p, box: p.bars(box, ["Leeds", "Hull", "York"], series, title="Sales, EUR m", mark=mark, **how), **look)
    got = _bars(charts(slide)[0])
    shown = {i for i, _ in out}
    assert len({got[i][0] for i in shown}) == len(shown), got
    for i, (key, bars) in enumerate(got):
        assert all((hue == key) == ((i, j) in out) for j, hue in enumerate(bars)) if i in shown else not {*bars} & {got[x][0] for x in shown}, (i, got)


def test_an_option_keeps_its_full_colour_in_the_legend(tmp_path):
    slide, _ = _made(tmp_path, lambda p, box: p.bars(box, ["2025", "2026"], {"Close Leeds": [2, 3], "Keep Leeds": [2.4, 1]}, title="Cash, EUR m", mark=["2026"]), options=("Close Leeds", "Keep Leeds"))
    got = _bars(charts(slide)[0])
    assert [key for key, _ in got] == [(D.MAIN, 0), (D.DARK, 0)] and all(bars[1] == key != bars[0] for key, bars in got)


# ------------------------------------------------------------------------------------------------ a limit over two names
@pytest.mark.parametrize("across", [False, True])
@pytest.mark.parametrize("name", ["Your limit", "Bank's covenant", "Limite de la banque", "الحد", "حد البنك", "Most you may give"])
def test_a_limit_is_a_line_over_two_names_as_well(tmp_path, name, across):
    slide, faults = _made(tmp_path, lambda p, box: p.bars(box, ["A wet book", "A broken lamp"], {name: [50, 50], "Damage": [30, 80]}, title="Damage, EUR", across=across))
    assert faults == [] and [s.name for s in charts(slide)[0].plots[0].series] == ["Damage"]
    assert [" ".join(s.text.split()) for s in named(slide, "Limit" if across else "Series name") if "50" in s.text] == [f"{name} 50"]


ORDINARY = ["Orders over the limit", "Budget", "Hull", "الوحدة", "Minimum rent", "Loyer minimum", "Up to the limit", "Above the limit", "Speed limit fines", "Limit orders", "Maximum price", "Ground floor", "Market cap",
            "مخالفات حد السرعة", "فوق الحد", "الحد الأدنى للإيجار"]


@pytest.mark.parametrize("look", SIDES, ids=IDS)
@pytest.mark.parametrize("name", ORDINARY)
def test_a_word_in_an_ordinary_name_makes_no_limit(tmp_path, look, name):
    """ "Minimum rent" became a line at 100 and was gone from its stack, with the totals over it."""
    for names, across in itertools.product((["2025", "2026"], ["2024", "2025", "2026"]), (False, True)):
        flat, other = [50] * len(names), [30, 80, 90][:len(names)]
        slide, _ = _made(tmp_path, lambda p, box: p.bars(box, names, {name: flat, "Leeds": other}, title="Orders", across=across), **look)
        assert [plain(s.name) for s in charts(slide)[0].plots[0].series] == [name, "Leeds"]


@pytest.mark.parametrize("look", SIDES, ids=IDS)
@pytest.mark.parametrize("across", [False, True])
@pytest.mark.parametrize("name", ["Minimum rent", "Up to the limit", "Limit", "الحد الأدنى للإيجار", "الحد"])
def test_nothing_in_a_stack_is_ever_a_line(tmp_path, look, name, across):
    slide, _ = _made(tmp_path, lambda p, box: p.bars(box, ["2025", "2026"], {name: [100, 100], "Turnover rent": [20, 60]}, title="Rent, EUR k", stacked=True, across=across), **look)
    chart = charts(slide)[0]
    assert [plain(s.name) for s in chart.plots[0].series] == [name, "Turnover rent"] and not named(slide, "Limit")
    assert across or dict(real_series(chart))["Total"] == [120, 160]


# ------------------------------------------------------------------------------------------------ a marked row
@pytest.mark.parametrize("rtl", [False, True])
def test_a_marked_row_breaks_no_heading_into_one_line_more(tmp_path, rtl):
    """The tint took 0.08 inches beside the last column of an older script, its heading broke over three lines and the page held too much."""
    heads = ["Year", "Ortho- paedics", "Eye care", "General surgery", "ENT", "Cardiology (days)", "All patients", "Within 18 weeks, %", "Patients treated", "Still waiting", "Waiting over 52 weeks"]
    rows = [heads, *[[f"20{i}/{i + 1}", "13.1", "9.0", "9.8", "8.9", "56", "10.2", "91.0", "41,200", "9,800", "1,240"] for i in range(16, 27)]]
    high = []
    for mark in ([], [7]):
        d = Deck(rtl=rtl)
        p = d.page("Waits are down since the count was changed in 2021", source="Waiting times 2016 to 2025")
        top, low = p.body.rows(8, 1)
        p.text(low, "**Old and new**: from the coloured row on, the wait counts from the consultant's decision; above it, from the family doctor's letter. **2025/26**: nine months.")
        p.table(top, rows, title="Typical (median) wait of patients treated in the year, in weeks unless stated", widths=[1.9, 1.2, .9, 1.1, .8, 1.2, 1.1, 1.2, 1.2, 1.1, 1.2], mark=mark)
        assert save(d, tmp_path / "m.pptx")[0] == []
        high.append(tables(opened(tmp_path / "m.pptx").slides[0])[0].rows[0].height)
    assert high[0] == high[1]


# ------------------------------------------------------------------------------------------------ names that have no room
@pytest.mark.parametrize("rtl", [False, True])
def test_names_that_are_left_out_are_said(tmp_path, rtl):
    """Of thirty ranges every second name was missing, and of thirty points 27, without a word."""
    def said(draw):
        d = Deck(rtl=rtl)
        draw(d.page("Leeds sells more than the plan for 2026 allows", source="Accounts 2026"))
        faults, remarks = save(d, tmp_path / "n.pptx")
        assert faults == []
        return [r for r in remarks if "name" in r and ("left out" in r or "without" in r)]
    few, many = ([f"{'الموقع' if rtl else 'Site'} {i}" for i in range(1, n + 1)] for n in (20, 30))
    for names in (few, many):
        ranges = said(lambda p: p.bars(p.body, names, {"Value": [(i, i + 9) for i in range(len(names))]}, title="EUR m"))
        lying = said(lambda p: p.bars(p.body, names, {"Value": [i + 9 for i in range(len(names))]}, title="EUR m", across=True))
        points = said(lambda p: p.scatter(p.body, {n: (i % 7, i * 1.3) for i, n in enumerate(names)}, x="Ease", y="Saving"))
        assert [len(x) for x in (ranges, lying, points)] == ([1, 1, 1] if names is many else [0, 0, 0])
    assert "30 rows" in ranges[0] and re.search(r" 2\d of the 30 points", points[0])


# ------------------------------------------------------------------------------------------------ a marker of a plan
def _gate(tmp_path, when, look):
    """Where the marker stands, as a share of the time from the start of the first task to the end of the last, 1 January 2027 to 31 December 2028."""
    tasks = {"Money": [("Raise the price", "January 2027", "December 2027", "Ada"), ("Look for funders", "January 2028", "December 2028", "Ben")]}
    slide, faults = _made(tmp_path, lambda p, box: p.plan(box, tasks, gates=[(when, "Cut starts")]), **look)
    bars, stone = [s for s in shapes(slide) if s.name.startswith("Bar, ")], named(slide, "Gate")[0]
    first, last = min(b.x for b in bars) - 0.01, max(b.r for b in bars) + 0.01
    at = (stone.mx - first) / (last - first)
    assert faults == []
    return 24 * (1 - at if look.get("rtl") else at)                          # months since 1 January 2027


@pytest.mark.parametrize("look", SIDES, ids=IDS)
@pytest.mark.parametrize("when,least,most", [("January 2028", 12.3, 12.7), ("1 January 2028", 11.95, 12.1), ("end of January 2028", 12.9, 13.1), ("Q1 2028", 13.3, 13.7), ("2028", 17.8, 18.2)])
def test_a_marker_stands_in_the_month_it_names(tmp_path, look, when, least, most):
    """ "January 2028" stood at the end of it, where one reads February, for a cut that starts on 1 January."""
    assert least <= _gate(tmp_path, when, look) <= most


# ------------------------------------------------------------------------------------------------ a sum and its rounding
def _said(tmp_path, figures, text="", draw=None, title="The debt stays below the limit of the bank"):
    d = Deck()
    d.given(text=text or "The notes of the finance team.")
    d.figures(figures)
    p = d.page(title, source="Accounts 2026")
    (draw or (lambda p: p.text(p.body, "Words without a figure.")))(p)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        d.save(tmp_path / "s.pptx")
    return out.getvalue().splitlines()


@pytest.mark.parametrize("says,how,right", [("2.1x", "310 / 151.239", "2.0x"), ("2.1x", "310 / (43 + 48 + 39 + 24 / 1.13 - 6 + 21 - 15)", "2.0x"), ("EUR 5.7m", "9.46 - 3.82", "EUR 5.6m"), ("35%", "35.62 / 100", "36%"),
                                            ("EUR 1,240", "1200 + 31.4", "EUR 1,230"), ("EUR 0.13m", "0.1 + 0.021", "EUR 0.12m"), ("-1.8%", "0.5 - 0.5173", "-1.7%"),
                                            ("2,1x", "310 / 151.239", "2,0x"), ("1.240,5", "1200 + 40.44", "1.240,4"), ("35,7%", "35.62 / 100", "35,6%"), ("٢٫١", "310 / 151.239", "٢٫٠"), ("٣٥٪", "35.62 / 100", "٣٦٪")])
def test_a_figure_that_its_sum_rounds_to_another_is_told(tmp_path, says, how, right):
    """A whole step of the last digit was let through, so 2.1x passed for 2.0497. It is said with both values, and it is no fault: some figures are rounded up on purpose."""
    told = [x for x in _said(tmp_path, {"now": (says, how)}) if "its sum gives" in x]
    assert len(told) == 1 and f"says {says}" in told[0] and f"which is {right} when rounded" in told[0], told


@pytest.mark.parametrize("says,how", [("2.0x", "310 / 151.239"), ("2.1x", "4.1 / 2"), ("2.0x", "4.1 / 2"), ("15%", "(10.5 - 8.9) / 10.5"), ("EUR 24.9m", "8.3 + 8.3 + 8.4"), ("EUR 1,200m", "1100 + 63"), ("EUR 950m", "900 + 47"),
                                      ("EUR 1.2m", "1200000 + 34000"), ("EUR 400,000", "380000 + 5200"), ("EUR 8m", "(310 + 89) / 2.5 - 151.2"), ("39%", "28 / (28 + 12 + 17 + 8 / 1.13 + 5 + 3)"), ("0.5%", "0.49 / 100"), ("EUR 3.8m", "4.7 - 0.9"), ("12", "12")])
def test_a_figure_rounded_as_people_round_raises_nothing(tmp_path, says, how):
    assert [x for x in _said(tmp_path, {"now": (says, how)}) if "its sum gives" in x] == []


def test_a_figure_that_the_source_says_itself_is_not_asked_for(tmp_path):
    """The source rounded it from more than the two figures in the sum."""
    lines = _said(tmp_path, {"margin": ("24%", "3.1 / 13.2")}, "The margin was 24% in 2026.", lambda p: p.text(p.body, "The margin was 24% in 2026."))
    assert not [x for x in lines if "its sum gives" in x], lines


# ------------------------------------------------------------------------------------------------ what save() lists first
def test_open_figures_of_titles_and_bridges_come_first_and_all_of_them(tmp_path):
    """-1.8 in a bridge, where -1.7 was right, was told as one of "15 more places"."""
    d = Deck()
    d.given(text="Notes without a figure.")
    d.figures({})
    for k in range(10):
        p = d.page(f"Site {'ABCDEFGHIJ'[k]} works on without a stop", source="Accounts 2026")
        p.text(p.body, f"The site has {311 + 7 * k} machines and {1411 + 13 * k} tools.")
    p = d.page("The gap falls by EUR 447m in one year", source="Accounts 2026")
    steps = [("Gap in 2028", 447.5), ("Ticket", -102.3), ("Friends", -40.1), ("Shop", -104.2), ("Pupils", -29.6), ("Officer", 63.2), ("Pumps", -66.4), ("Lights", -41.6), ("Posts", -126.5), ("Gap left", 0.0)]
    p.bridge(p.body, steps, title="Yearly gap, EUR thousand")
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        d.save(tmp_path / "s.pptx")
    lines = [plain(x) for x in out.getvalue().splitlines()]
    rest = lines[next(i for i, x in enumerate(lines) if x.startswith("Not traced")) + 1:]
    last = max(i for i, x in enumerate(rest) if x.startswith("slide 11:"))
    assert all(x.startswith("slide 11:") for x in rest[:last + 1]) and "The gap falls by EUR 447m" in rest[0], rest
    assert all(any(name in x for x in rest) for name, v in steps if v), rest


# ------------------------------------------------------------------------------------------------ what save() advises
@pytest.mark.parametrize("box", ["short", "under"])
def test_save_asks_for_the_reason_before_it_speaks_of_taking_words_out(tmp_path, box):
    """Pages that say why won against pages that only show: nothing that save() says starts with leaving the words out."""
    d = Deck()
    p = d.page("Leeds lost more in each of the last four years", source="Accounts 2026")
    a, b = p.body.cols(3, 2) if box == "short" else p.body.rows(3, 1)
    p.line(a, ["2023", "2024", "2025", "2026"], {"Loss": [2.1, 3.4, 5.2, 9.1]}, title="Loss of Leeds, EUR m")
    (p.text if box == "short" else p.panel)(b, "One customer left.")
    faults, remarks = save(d, tmp_path / "x.pptx")
    said = " ".join([*faults, *remarks])
    assert faults and "leave the words out" not in said and "leave it out" not in said and "leave the panel out" not in said
    assert ("say what caused the figures and what follows, or" if box == "short" else "give it a column of its own beside the exhibit") in said, said
