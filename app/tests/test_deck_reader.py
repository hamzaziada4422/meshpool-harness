"""One colour per option, and what a reader notices: Deck.options(), Deck._hue(), chart colours, Deck._reader_advice()."""
import sys
import zipfile
from pathlib import Path

import pytest
from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.oxml.ns import qn

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP / "defaults" / "skills" / "slides"))
from deck import DARK, MAIN, MARK, MUTED, Deck  # noqa: E402

SRC = "Mill accounts, December 2026"


def _advice(d):
    return d._reader_advice()


def _said(d, slide=None):
    rows = _advice(d)
    return [w for n, w in rows if slide is None or n == slide]


def _chart_parts(path):
    with zipfile.ZipFile(path) as z:
        return {n: z.read(n) for n in z.namelist() if "/charts/chart" in n and n.endswith(".xml")}


def _fill(series, j=None):
    if j is None:
        return series.format.fill.fore_color.theme_color
    fill = series.points[j].format.fill
    if fill.type is None:                                   # a bar with no colour of its own keeps the row's
        return series.format.fill.fore_color.theme_color
    return fill.fore_color.theme_color


def _line(series):
    return series.format.line.color.theme_color


def _bars_xml(ch):
    return ch._chartSpace.findall(".//" + qn("c:barChart") + "/" + qn("c:ser"))


# --------------------------------------------------------------------------------------------------------- options
def test_hue_is_none_until_options_are_named():
    d = Deck()
    assert d._hue("Close the mill") is None
    assert d._hue("Keep the mill") is None


def test_options_keep_one_colour_each_recommended_first():
    d = Deck()
    d.options("Close the mill", "Keep the mill", "Sell the mill", "Lease the mill")
    assert d._hue("Close the mill") == MAIN
    assert d._hue("Keep the mill") == DARK
    assert d._hue("Sell the mill") == MARK
    assert d._hue("Lease the mill") == MUTED
    assert d._hue("close the mill") == MAIN
    assert d._hue("Close the mill by June") == MAIN
    assert d._hue("Keep the mill or Close the mill") is None
    assert d._hue("North shop") is None
    assert d._hue("Close") is None


def test_two_options_are_enough():
    d = Deck()
    d.options("Close the mill", "Keep the mill")
    assert (d._hue("Close the mill"), d._hue("Keep the mill")) == (MAIN, DARK)


def test_one_series_bars_take_the_option_colour_and_win_over_highlight():
    d = Deck()
    d.options("Close the mill", "Keep the mill")
    p = d.page("Closing costs less cash", source=SRC)
    ch = p.bars(p.body, ["Close the mill", "Keep the mill", "Other"], {"Cash": [0.85, 0.10, 0.40]},
                title="Cash headroom, EUR million", highlight="Keep the mill")
    s = ch.plots[0].series[0]
    assert _fill(s, 0) == MAIN
    assert _fill(s, 1) == DARK
    assert _fill(s, 2) == MUTED                                        # a bar that is no option keeps today's highlight rule


def test_one_series_bars_that_are_no_option_keep_todays_rule():
    d = Deck()
    d.options("Close the mill", "Keep the mill")
    p = d.page("Two shops still earn", source=SRC)
    ch = p.bars(p.body, ["North", "South"], {"Result": [1.2, 0.8]}, title="Result, EUR million")
    s = ch.plots[0].series[0]
    assert _fill(s) == MAIN
    assert not _bars_xml(ch)[0].findall(qn("c:dPt"))


def test_several_series_take_the_option_colour():
    d = Deck()
    d.options("Close the mill", "Keep the mill")
    p = d.page("Cash after each choice", source=SRC)
    ch = p.bars(p.body, ["2026", "2027"], {"Close the mill": [3.3, 3.1], "Keep the mill": [2.6, 2.4], "Floor": [2.5, 2.5]},
                title="Cash, EUR million")
    names = {s.name: s for s in ch.plots[0].series}
    assert _fill(names["Close the mill"]) == MAIN
    assert _fill(names["Keep the mill"]) == DARK


def test_line_series_take_the_option_colour():
    d = Deck()
    d.options("Close the mill", "Keep the mill")
    p = d.page("Cash over the next two years", source=SRC)
    ch = p.line(p.body, ["2026", "2027", "2028"], {"Close the mill": [3.3, 3.4, 3.5], "Keep the mill": [2.6, 2.5, 2.4]},
                title="Cash, EUR million")
    names = {s.name: s for s in ch.plots[0].series}
    assert _line(names["Close the mill"]) == MAIN
    assert _line(names["Keep the mill"]) == DARK


def test_without_options_the_chart_parts_stay_as_today(tmp_path):
    def build(path):
        d = Deck()
        p = d.page("Result by shop", source=SRC)
        p.bars(p.body, ["North", "South", "East"], {"Result": [1.2, 0.8, -0.3]}, title="Result, EUR million", highlight="North")
        q = d.page("Cash over time", source=SRC)
        q.line(q.body, ["2024", "2025", "2026"], {"Cash": [3.1, 3.4, 3.8], "Floor": [2.5, 2.5, 2.5]}, title="Cash, EUR million")
        d.save(path)
        return d

    a, b = tmp_path / "a.pptx", tmp_path / "b.pptx"
    build(a)
    build(b)
    assert _chart_parts(a) == _chart_parts(b)
    d = Deck()
    p = d.page("Result by shop", source=SRC)
    ch = p.bars(p.body, ["North", "South", "East"], {"Result": [1.2, 0.8, -0.3]}, title="Result, EUR million")
    assert _fill(ch.plots[0].series[0]) == MAIN
    assert d._hue("North") is None


def test_a_negative_option_bar_keeps_invert_if_negative_off(tmp_path):
    d = Deck()
    d.options("Close the mill", "Keep the mill")
    p = d.page("The mill still loses money", source=SRC)
    ch = p.bars(p.body, ["Close the mill", "Keep the mill"], {"Result": [-0.64, -0.20]}, title="Result, EUR million")
    d.save(tmp_path / "loss.pptx")
    for ser in _bars_xml(ch):
        for owner in [ser, *ser.findall(qn("c:dPt"))]:
            own = owner.find(qn("c:invertIfNegative"))
            assert own is not None and own.get("val") == "0"
    assert _fill(ch.plots[0].series[0], 0) == MAIN
    assert _fill(ch.plots[0].series[0], 1) == DARK


def test_rtl_options_still_colour_the_bars():
    d = Deck(rtl=True)
    d.options("Close the mill", "Keep the mill")
    p = d.page("Closing costs less cash", source=SRC)
    ch = p.bars(p.body, ["Close the mill", "Keep the mill"], {"Cash": [0.85, 0.10]}, title="Cash, EUR million")
    assert _fill(ch.plots[0].series[0], 0) == MAIN
    assert _fill(ch.plots[0].series[0], 1) == DARK


# ------------------------------------------------------------------------------------------------ reader: chart
def test_a_chart_of_one_or_two_bars_is_remarked():
    d = Deck()
    p = d.page("Closing leaves more cash", source=SRC)
    left, right = p.body.cols(3, 2)
    p.bars(left, ["Close the mill", "Keep the mill"], {"Cash": [0.85, 0.10]}, title="Cash headroom, EUR million")
    p.bullets(right, "Closing leaves EUR 0.85m.", "Keeping leaves EUR 0.10m.")
    said = " ".join(_said(d, p.n)).lower()
    assert "leave the chart out" in said
    assert "over time" in said


def test_a_chart_whose_values_already_stand_in_the_table_is_remarked():
    d = Deck()
    p = d.page("Each shop's result", source=SRC)
    top, low = p.body.rows(1, 1)
    p.bars(top, ["North", "South", "East", "West"], {"Result": [1.31, 0.72, 0.41, -0.64]}, title="Result, EUR million")
    p.table(low, [["Shop", "Result"], ["North", "1.31"], ["South", "0.72"], ["East", "0.41"], ["West", "-0.64"]])
    said = " ".join(_said(d, p.n)).lower()
    assert "leave the chart out" in said


def test_a_chart_whose_values_already_stand_in_the_headline_figures_is_remarked():
    d = Deck()
    p = d.page("Cash after the outlay", source=SRC)
    top, low = p.body.rows(1, 2)
    p.numbers(top, ("EUR 3.35m", "after closing"), ("EUR 2.60m", "after keeping"), ("EUR 2.50m", "bank floor"))
    p.bars(low, ["Close", "Keep", "Floor"], {"Cash": [3.35, 2.60, 2.50]}, title="Cash, EUR million")
    said = " ".join(_said(d, p.n)).lower()
    assert "leave the chart out" in said


def test_a_chart_over_time_or_against_a_limit_stays_silent():
    d = Deck()
    p = d.page("Cash stayed above the floor", source=SRC)
    p.line(p.body, ["2024", "2025", "2026"], {"Cash": [3.1, 3.4, 3.8], "Floor": [2.5, 2.5, 2.5]}, title="Cash, EUR million")
    q = d.page("Four shops, four results", source=SRC)
    q.bars(q.body, ["North", "South", "East", "West"], {"Result": [1.31, 0.72, 0.41, 0.26]}, title="Result, EUR million")
    assert not [w for w in _said(d) if "chart" in w.lower()]


# ------------------------------------------------------------------------------------------------ reader: shape
def _same_shape(d, title):
    p = d.page(title, source=SRC)
    left, right = p.body.cols(3, 2)
    p.bars(left, ["North", "South", "East", "West"], {"Result": [1.3, 0.7, 0.4, 0.2]}, title="Result, EUR million")
    p.bullets(right, "North still earns the most.", "West is the weak shop.")
    return p


def test_three_pages_in_a_row_with_the_same_shape_are_remarked_on_the_third():
    d = Deck()
    d.cover("Mill review", "December 2026")
    a, b, c = _same_shape(d, "North still earns"), _same_shape(d, "South holds"), _same_shape(d, "East holds")
    rows = [(n, w) for n, w in _advice(d) if "shape" in w.lower() or "same" in w.lower()]
    assert rows and rows[0][0] == c.n
    text = rows[0][1]
    assert str(a.n) in text and str(b.n) in text and str(c.n) in text
    assert not any(n == a.n for n, _ in rows)


def test_over_half_of_six_pages_with_the_same_shape_are_remarked():
    d = Deck()
    pages = [_same_shape(d, f"Shop page {i}") for i in range(4)]
    p = d.page("The table of shops", source=SRC)
    p.table(p.body, [["Shop", "Result"], ["North", "1.3"], ["South", "0.7"], ["East", "0.4"]])
    q = d.page("Next dated steps", source=SRC)
    q.steps(q.body, ("By 12 May", "Board", "Decide"), ("By 29 May", "Finance", "Pay"), ("By June", "Ops", "Close"))
    rows = [(n, w) for n, w in _advice(d) if "shape" in w.lower() or "same page" in w.lower() or "same layout" in w.lower()]
    assert rows
    assert str(pages[0].n) in rows[0][1]


def test_a_full_width_table_or_chart_alone_does_not_count_as_the_same_page():
    d = Deck()
    for title in ("Shops in a table", "Shops again", "Shops once more"):
        p = d.page(title, source=SRC)
        p.table(p.body, [["Shop", "Result"], ["North", "1.3"], ["South", "0.7"], ["East", "0.4"]])
    assert not [w for w in _said(d) if "shape" in w.lower() or "same page" in w.lower()]


def test_varied_pages_stay_silent_on_shape():
    d = Deck()
    p = d.page("Four shops, four results", source=SRC)
    p.bars(p.body, ["North", "South", "East", "West"], {"Result": [1.3, 0.7, 0.4, 0.2]}, title="Result, EUR million")
    q = d.page("The table of shops", source=SRC)
    left, right = q.body.cols(3, 2)
    q.table(left, [["Shop", "Result"], ["North", "1.3"], ["South", "0.7"]])
    q.bullets(right, "North still earns.", "South holds.")
    r = d.page("Cash over time", source=SRC)
    r.line(r.body, ["2024", "2025", "2026"], {"Cash": [3.1, 3.4, 3.8]}, title="Cash, EUR million")
    assert not [w for w in _said(d) if "shape" in w.lower()]


def _beside(d, title, part, side=0):
    """A chart or table in one column and words in the other."""
    p = d.page(title, source=SRC)
    boxes = p.body.cols(*((3, 2) if side == 0 else (2, 3)))
    a, b = boxes if side == 0 else boxes[::-1]
    if part == "table":
        p.table(a, [["Shop", "Result"], ["North", "1.3"], ["South", "0.7"], ["East", "0.4"]])
    elif part == "bridge":
        p.bridge(a, [("Budget", 6.3), ("Sales", -4.4), ("Actual", 1.9)], title="Profit, EUR million")
    elif part == "compare":
        p.compare(a, ["Close", "Keep"], [("Cost", "none", "some"), ("Staff", "move", "stay")], pick=0)
    else:
        p.bars(a, ["North", "South", "East", "West"], {"Result": [1.3, 0.7, 0.4, 0.2]}, title="Result, EUR million")
    p.bullets(b, "North still earns the most.", "West is the weak shop.")
    return p


def _alike(d):
    return [(n, w) for n, w in _advice(d) if "same shape" in w]


def test_pages_are_alike_whatever_chart_or_table_stands_in_them():
    """28 Dec 2026: table, bridge, bars, compare, bars, each left of three points. Nobody was told, a reader saw one page five times."""
    d = Deck()
    d.cover("Mill review", "December 2026")
    for i, part in enumerate(("table", "bridge", "bars", "compare", "bars")):
        _beside(d, f"Page number {i} says this", part)
    for title in ("The mill should close", "Four things happen next"):
        p = d.page(title, source=SRC)
        p.steps(p.body, ("By 12 May", "Board", "Decide"), ("By 29 May", "Finance", "Pay"))
    (n, said), = _alike(d)
    assert n == 4 and "slides 2, 3, 4, 5, 6" in said and "rebuild 4 and 6" in said


def test_a_deck_that_does_what_the_remark_asks_hears_no_second_one():
    d = Deck()
    d.cover("Mill review", "December 2026")
    for i, (part, side) in enumerate((("table", 0), ("bridge", 0), ("bars", 1), ("compare", 0), ("bars", 1))):
        _beside(d, f"Page number {i} says this", part, side)
    for title in ("The mill should close", "Four things happen next"):
        p = d.page(title, source=SRC)
        p.steps(p.body, ("By 12 May", "Board", "Decide"), ("By 29 May", "Finance", "Pay"))
    assert not _alike(d)


@pytest.mark.parametrize("sides", ["RRLRLLL", "RRLRLLR", "LLRRLLR"])
def test_two_layouts_in_turn_send_no_page_to_and_fro(sides):
    d = Deck()
    for i, side in enumerate(sides):
        _beside(d, f"Page number {i} says this", "bars", "RL".index(side))
    said = [w for _, w in _alike(d)]
    assert not said if "LLL" not in sides else "rebuild 7" in said[0] and len(said) == 1


def test_the_order_of_the_script_changes_nothing_and_a_section_ends_a_row():
    for section in (False, True):
        d = Deck()
        for i in range(3):
            if section and i == 2:
                d.section("What follows")
            p = d.page(f"Page number {i} says this", source=SRC)
            a, b = p.body.cols(3, 2)
            parts = [lambda: p.bars(a, ["North", "South", "East"], {"Result": [3, 2, 1]}, title="Result"), lambda: p.bullets(b, "North leads.", "East is weak.")]
            for draw in parts if i != 1 else parts[::-1]:
                draw()
        assert bool(_alike(d)) is not section


# ------------------------------------------------------------------------------------------------ reader: a choice, its answer and its measures
def _choice(cover, second, options=("Close Cork", "Extend lease")):
    d = Deck()
    if options:
        d.options(*options)
    d.outline("Close Cork when the lease ends in June 2027.", [(t, "table", [], *(["neither"] if options else [])) for t in (second, "Cork lost the most of all", "Recommendation: close Cork when the lease ends in June 2027")])
    d.cover(cover, "Board meeting, 14 January 2027")
    for title in (second, "Cork lost the most of all", "Recommendation: close Cork when the lease ends in June 2027"):
        p = d.page(title, source=SRC)
        p.table(p.body, [["Shop", "Result"], ["North", "1.3"], ["South", "0.7"], ["East", "0.4"]])
    return [(n, w) for n, w in _advice(d) if "answer" in w]


def test_a_choice_whose_answer_comes_late_is_told():
    (n, said), = _choice("Cork: close or extend the lease?", "Operating profit fell to EUR 1.8m")
    assert n == 1 and "slide 4" in said


@pytest.mark.parametrize("cover, second", [("Close Cork at lease end", "Operating profit fell"), ("Cork: close or extend?", "Closing Cork in June 2027 ends the loss"),
                                           ("The Cork lease", "We advise to close Cork at the end of the lease")])
def test_a_choice_answered_on_the_cover_or_the_first_page_is_not(cover, second):
    assert not _choice(cover, second)


@pytest.mark.parametrize("options", [(), ("\u0625\u063a\u0644\u0627\u0642 Cork", "Extend lease")])
def test_a_deck_without_a_choice_or_in_another_script_builds_up_as_it_likes(options):
    assert not _choice("Cork: close or extend the lease?", "Operating profit fell to EUR 1.8m", options)


@pytest.mark.parametrize("told", ["We recommend acquiring Acme", "pick"])
def test_advice_in_other_words_is_an_answer(told):
    d = Deck()
    d.options("Buy Acme", "Lease Acme")
    d.cover(told if told != "pick" else "Acme", "Board meeting")
    p = d.page("The two ways side by side", source=SRC)
    p.compare(p.body, ["Buy Acme", "Lease Acme"], [("Cost", "some", "more")], pick=0 if told == "pick" else None)
    for title in ("Costs fall in both cases", "Risks are small in both", "The team should buy Acme"):
        q = d.page(title, source=SRC)
        q.text(q.body, "One line of words.")
    assert not [w for w in _said(d) if "answer" in w]


FACTS = """| Shop | Revenue | Result | Staff | Lease ends |
|---|---|---|---|---|
| Dublin Quay | 14,200 | 1,310 | 61 | 2031 |
| Galway | 9,850 | 720 | 44 | 2030 |
| Limerick | 8,300 | 415 | 39 | 2029 |
| Cork | 5,400 | -640 | 31 | June 2027 |
"""


def _shops(tmp_path, monkeypatch, text=FACTS, name="facts.md", table=False, series=None):
    monkeypatch.chdir(tmp_path)
    (tmp_path / name).write_text(text, encoding="utf-8")
    d = Deck()
    d.given(name)
    names = ["Dublin Quay", "Galway", "Limerick", "Cork"]
    p = d.page("Cork lost the most", source=SRC)
    p.bars(p.body, names, series or {"Result": [1310, 720, 415, -640]}, title="Result, EUR thousand")
    if table:
        q = d.page("The shops side by side", source=SRC)
        q.table(q.body, [["Shop", "Revenue", "Staff"], *([n, "1", "2"] for n in names)])
    d._checked()
    return [(n, w) for n, w in _advice(d) if "side by side" in w]


@pytest.mark.parametrize("text, name", [(FACTS, "facts.md"), (FACTS.replace("14,200", "14200").replace(" | ", ";").replace("| ", "").replace(" |", ""), "facts.csv")])
def test_measures_left_out_of_a_comparison_are_told(tmp_path, monkeypatch, text, name):
    (n, said), = _shops(tmp_path, monkeypatch, text, name)
    assert n == 1 and "Dublin Quay" in said and "table" in said


def test_a_long_export_is_no_comparison_and_costs_no_time(tmp_path, monkeypatch):
    assert not _shops(tmp_path, monkeypatch, text=FACTS + "| Sale 1 | 2 | 3 | 4 | 5 |\n" * 20_000)


def test_the_measures_may_stand_in_columns_or_beside_the_chart_that_brings_one_out(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "facts.md").write_text(FACTS, encoding="utf-8")
    names = ["Dublin Quay", "Galway", "Limerick", "Cork"]
    for turned in (False, True):
        d = Deck()
        d.given("facts.md")
        p = d.page("Cork lost the most", source=SRC)
        a, b = p.body.cols(1, 1)
        p.bars(a, names, {"Result": [1310, 720, 415, -640]}, title="Result, EUR thousand")
        if turned:
            p = d.page("The shops in columns", source=SRC)
            b = p.body
        rows = [["Shop", "Revenue", "Result", "Staff"], ["Dublin Quay", "14,200", "1,310", "61"], ["Galway", "9,850", "720", "44"], ["Limerick", "8,300", "415", "39"], ["Cork", "5,400", "-640", "31"]]
        p.table(b, [list(x) for x in zip(*rows)] if turned else rows)
        d._checked()
        assert not [w for w in _said(d) if "side by side" in w or "leave the chart out" in w]


def test_a_comparison_that_shows_them_or_has_no_more_to_show_is_not(tmp_path, monkeypatch):
    assert not _shops(tmp_path, monkeypatch, table=True)
    assert not _shops(tmp_path, monkeypatch, text="| Shop | Result |\n| Dublin Quay | 1,310 |\n| Galway | 720 |\n| Limerick | 415 |\n| Cork | -640 |\n")
    assert not _shops(tmp_path, monkeypatch, text="In 2026 Dublin Quay made 1,310 with 61 staff until 2031, Galway 720 and Cork lost 640.\n")


# ------------------------------------------------------------------------------------------------ reader: figures
def test_one_figure_told_three_times_is_named():
    d = Deck()
    p = d.page("The mill lost EUR 0.64m in 2026", source=SRC)
    p.numbers(p.body.rows(1, 2)[0], ("EUR 0.64m", "lost in 2026"), ("EUR 0.45m", "one-off cost"))
    p.bullets(p.body.rows(1, 2)[1], "The mill lost EUR 0.64m on sales.", "Closing ends the EUR 0.64m yearly loss.")
    said = " ".join(_said(d, p.n))
    assert "0.64" in said
    assert "once" in said.lower() or "three" in said.lower() or "again" in said.lower()


def test_years_dates_and_small_counts_do_not_count_as_a_figure_told_thrice():
    d = Deck()
    p = d.page("The board meets on 14 January 2027", source=SRC)
    p.bullets(p.body, "Decide by 14 January 2027.", "Tell the landlord by 29 January 2027.", "The lease ends in June 2027.",
              "Three shops still earn, and 4 stay open.")
    assert not [w for w in _said(d, p.n) if "told" in w.lower() or "once" in w.lower() or "figure" in w.lower()]


def test_a_figure_said_twice_stays_silent():
    d = Deck()
    p = d.page("The mill lost EUR 0.64m", source=SRC)
    p.bullets(p.body, "Closing ends the EUR 0.64m yearly loss.", "The one-off cost is EUR 0.45m.")
    assert not [w for w in _said(d, p.n) if "0.64" in w]


# ------------------------------------------------------------------------------------------------ reader: words
def test_more_than_110_words_are_remarked_with_the_count():
    d = Deck()
    p = d.page("The case in full", source=SRC)
    words = " ".join(["word"] * 120)
    p.text(p.body, words)
    said = " ".join(_said(d, p.n)).lower()
    assert "120" in said or "at most about 110" in said
    assert "at most about 110" in said


def test_a_short_page_stays_silent_on_word_count():
    d = Deck()
    p = d.page("The case in brief", source=SRC)
    p.bullets(p.body, "Closing ends the yearly loss.", "The one-off cost is paid once.", "Cash stays above the floor.")
    assert not [w for w in _said(d, p.n) if "110" in w]


# ------------------------------------------------------------------------------------------------ reader: source
@pytest.mark.parametrize("caveat", ("not included", "excluding", "excludes", "excluded", "assumes", "assumed",
                                    "assumption", "estimate", "estimated", "unaudited", "provisional", "before tax",
                                    "does not include"))
def test_a_caveat_in_the_source_line_is_remarked(caveat):
    d = Deck()
    p = d.page("Cash after the outlay", source=f"Mill accounts, December 2026; 2027 trading {caveat}")
    p.bullets(p.body, "Cash stays above the floor.", "The outlay is paid once.")
    said = " ".join(_said(d, p.n)).lower()
    assert "source line" in said
    assert "page" in said


def test_a_plain_source_line_stays_silent():
    d = Deck()
    p = d.page("Cash after the outlay", source="Mill accounts, December 2026")
    p.bullets(p.body, "Cash stays above the floor.", "The outlay is paid once.")
    assert not [w for w in _said(d, p.n) if "source" in w.lower() or "caveat" in w.lower()]


def test_an_arabic_source_line_is_not_checked_for_english_caveats():
    d = Deck(rtl=True)
    p = d.page("النقد بعد الإغلاق", source="حسابات المطحنة، ديسمبر 2026; not included")
    p.bullets(p.body, "النقد يبقى فوق الحد.", "التكلفة تدفع مرة واحدة.")
    assert not [w for w in _said(d, p.n) if "source line" in w.lower() and "caveat" in w.lower()]


@pytest.mark.parametrize("name", ("facts.md", "accounts_v3.xlsx"))
def test_a_source_that_is_only_a_file_name_is_remarked(name):
    d = Deck()
    p = d.page("Cash after the outlay", source=name)
    p.bullets(p.body, "Cash stays above the floor.", "The outlay is paid once.")
    said = " ".join(_said(d, p.n)).lower()
    assert "file" in said or "words" in said
    assert "date" in said


def test_a_named_source_with_a_date_stays_silent_on_the_file_name_rule():
    d = Deck()
    p = d.page("Cash after the outlay", source="Mill accounts, December 2026")
    p.bullets(p.body, "Cash stays above the floor.")
    assert not [w for w in _said(d, p.n) if "file name" in w.lower()]


# ------------------------------------------------------------------------------------------------ reader: currency
def test_money_units_without_a_currency_are_remarked_once():
    d = Deck()
    p = d.page("Profit and revenue", source=SRC)
    p.numbers(p.body.rows(1, 2)[0], ("1.8m", "operating profit"), ("48.6m", "revenue"), ("46.8m", "costs"))
    p.bullets(p.body.rows(1, 2)[1], "Revenue was 4.4m below budget.", "Profit was 4.5m under budget.")
    q = d.page("The same figures again in words", source=SRC)
    q.bullets(q.body, "Revenue 48.6m.", "Costs 46.8m.")
    rows = [(n, w) for n, w in _advice(d) if "currency" in w.lower()]
    assert len(rows) == 1 and rows[0][0] == p.n


def test_amounts_with_a_currency_stay_silent():
    d = Deck()
    p = d.page("Profit and revenue", source=SRC)
    p.numbers(p.body, ("EUR 1.8m", "operating profit"), ("EUR 48.6m", "revenue"), ("EUR 46.8m", "costs"))
    q = d.page("The gap", source=SRC)
    q.bullets(q.body, "Revenue was EUR 4.4m below budget.", "Profit was EUR 4.5m under budget.")
    assert not [w for w in _said(d) if "currency" in w.lower()]


def test_other_units_are_not_taken_for_money():
    d = Deck()
    p = d.page("Volume by mill", source=SRC)
    p.numbers(p.body, ("12k", "tonnes milled"), ("8k", "tonnes sold"), ("3k", "tonnes stored"))
    q = d.page("The rest of the year", source=SRC)
    q.bullets(q.body, "The mill handled 12k tonnes.", "Sales were 8k tonnes.", "Stock was 3k tonnes.")
    assert not [w for w in _said(d) if "currency" in w.lower()]


# ------------------------------------------------------------------------------------------------ reader: scope
def test_paper_and_hidden_slides_get_no_reader_remark():
    d = Deck(paper="A4")
    p = d.page("Closing leaves more cash", source="facts.md")
    p.bars(p.body, ["Close the mill", "Keep the mill"], {"Cash": [0.85, 0.10]}, title="Cash, EUR million")
    assert _advice(d) == []

    e = Deck()
    q = e.page("Closing leaves more cash", source="facts.md")
    q.bars(q.body, ["Close the mill", "Keep the mill"], {"Cash": [0.85, 0.10]}, title="Cash, EUR million")
    q.slide._element.set("show", "0")
    assert _advice(e) == []


def test_reader_advice_is_never_a_fault(tmp_path):
    d = Deck()
    p = d.page("Closing leaves more cash", source="facts.md")
    left, right = p.body.cols(3, 2)
    p.bars(left, ["Close the mill", "Keep the mill"], {"Cash": [0.85, 0.10]}, title="Cash headroom, EUR million")
    p.bullets(right, "Closing leaves more cash.", "Keeping leaves less.")
    faults = d.save(tmp_path / "advice.pptx")
    assert faults == d.faults
    assert not any("leave the chart out" in w for _, w in faults)
    assert any("leave the chart out" in w for _, w in d._advice())


def test_cover_and_section_pages_are_left_out():
    d = Deck()
    d.cover("Mill review", "facts.md")
    d.section("The year", "facts.md")
    p = d.page("Four shops, four results", source=SRC)
    p.bars(p.body, ["North", "South", "East", "West"], {"Result": [1.3, 0.7, 0.4, 0.2]}, title="Result, EUR million")
    assert not [n for n, _ in _advice(d) if n in (1, 2)]


# ------------------------------------------------------------------------------------------------ a good deck
def test_an_ordinary_good_eight_page_deck_gets_no_reader_remark():
    d = Deck()
    d.cover("Mill review", "Board meeting, December 2026")
    d.options("Close the mill", "Keep the mill")

    p = d.page("Operating profit fell to EUR 1.8m, EUR 4.5m under budget", source=SRC)
    top, low = p.body.rows(1, 2)
    p.numbers(top, ("EUR 1.8m", "operating profit 2026", "budget EUR 6.3m"),
              ("EUR 4.5m", "below budget"), ("EUR 5.8m", "operating profit 2025"))
    left, right = low.cols(3, 2)
    p.bridge(left, [("Budget", 6.3), ("Revenue", -4.4), ("Goods", 0.9), ("Staff", -0.5), ("Rent", -0.5), ("Actual", 1.8)],
             title="Operating profit, EUR million")
    p.bullets(right, "Revenue came in EUR 4.4m under budget.", "Staff cost was EUR 0.5m over.", "Rent and energy EUR 0.5m over.")

    q = d.page("North still earns the most of any mill", source=SRC)
    top, low = q.body.rows(3, 2)
    q.bars(top, ["North", "South", "East", "West", "Mill"], {"Result": [1.31, 0.72, 0.41, 0.26, -0.64]},
           title="Result, EUR million")
    q.table(low, [["Mill", "Revenue", "Staff"],
                  ["North", "14.2", "61"], ["South", "9.8", "44"],
                  ["East", "8.3", "39"], ["West", "7.1", "34"],
                  ["Mill", "5.4", "31"]], title="Mills, EUR million")

    r = d.page("Cash stayed above the EUR 2.5m floor through 2026", source=SRC)
    left, right = r.body.cols(3, 2)
    r.line(left, ["Q1", "Q2", "Q3", "Q4"], {"Cash": [3.6, 3.4, 3.5, 3.8], "Floor": [2.5, 2.5, 2.5, 2.5]},
           title="Cash, EUR million")
    r.bullets(right, "Cash ended the year at EUR 3.8m.", "The bank asks for EUR 2.5m at each quarter end.")

    s = d.page("Closing ends a yearly loss for a one-off cost", source=SRC)
    left, right = s.body.cols(3, 2)
    s.table(left, [["", "Close the mill", "Keep the mill"],
                   ["Upfront cash", "EUR 0.45m once", "EUR 1.2m refit"],
                   ["Each year after", "The loss ends", "The loss continues"],
                   ["Staff", "11 can move", "31 stay"]], title="The two choices")
    s.callout(right, "The landlord needs an answer by 29 January 2027.", head="The deadline")

    t = d.page("Headcount fell in the mill and held elsewhere", source=SRC)
    t.bars(t.body, ["2023", "2024", "2025", "2026"], {"Staff": [240, 236, 228, 221]}, title="Staff, people")

    u = d.page("Decide in January and close by June", source=SRC)
    u.steps(u.body, ("14 January 2027", "Board", "Decide on the mill."),
            ("29 January 2027", "Chief executive", "Tell the landlord."),
            ("June 2027", "Operations", "Close the mill if that is the choice."))

    v = d.page("What would change the answer", source=SRC)
    v.bullets(v.body, "A plan that adds EUR 0.64m a year before the rent rise.",
              "A refit cheaper than EUR 1.2m.", "No such plan is in the accounts.")

    assert d._reader_advice() == []
