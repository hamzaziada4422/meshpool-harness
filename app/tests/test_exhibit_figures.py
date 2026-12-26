"""What a chart draws is what was meant: decimal commas, one unit and one scale for each chart, the page's own language, and colours
that mean something (engines/forge/amount.py, exhibits.py)."""
import re

import pytest

from engines.forge import amount as A, decide as DE, exhibits as X


@pytest.fixture
def lang():
    was = A.LANG.get()
    yield A.LANG.set
    A.LANG.set(was)


def cases(*vals, **kw):
    return {"kind": "cases", "head": "The return falls under what the capital costs", "unit": "", "rows": [{"label": f"Case {'ABCDEFGH'[i]}", "value": v} for i, v in enumerate(vals)], **kw}


def values(ex):
    return [r["value"] for r in X.settle(ex)["rows"]]


# ---- decimal commas -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("said, value, unit", [("8,9 %", 8.9, "%"), ("4,25 %", 4.25, "%"), ("13,40", 13.4, ""), ("1 240,0", 1240.0, ""), ("41,5 M€", 41.5, "€m"),
                                               ("1.31x", 1.31, "x"), ("(4.2)%", -4.2, "%"), ("€1.2bn", 1.2, "€bn"), ("٨٫٥٪", 8.5, "%"), ("25 bps", 25.0, "bps")])
def test_a_figure_with_a_comma_is_never_ten_times_itself(said, value, unit, lang):
    for tongue in ("fr", "en", "ar", ""):
        lang(tongue)
        assert A.read(said)[:2] == (value, unit)


@pytest.mark.parametrize("said, tongue", [("1,250", "fr"), ("1,250", ""), ("1.250", "de"), ("0,125", "en"), ("1.240,5 €", "de"), ("about 5", "en"), ("5–7%", "en"), ("3 of 4", "en")])
def test_a_figure_that_cannot_be_read_for_certain_is_not_drawn_and_goes_back(said, tongue, lang):
    lang(tongue)
    e = cases(said, 3.0, 2.0)
    got = X.faults(X.settle(e))
    assert said in got[0] and "in\"" in got[0], got
    assert not DE.drawable([{"title": "t", "exhibits": [e, e]}])


def test_french_figures_are_drawn_and_written_as_french_ones(lang):
    lang("fr")
    e = X.settle(cases("8,9 %", "6,8 %", "4,25 %", line={"label": "Coût du capital", "value": "8,5 %"}))
    assert values(e) == [8.9, 6.8, 4.25] and e["line"]["value"] == 8.5 and X.faults(e) == []
    assert X.show(e, 8.9) == "8,90\u00a0%"
    kept = DE._plain(e)                                                       # what slides.json keeps is read again by a page that is drawn later
    lang("en")
    assert X.settle(kept)["rows"][2]["value"] == 4.25 and X.show(X.settle(kept), 4.25) == "4,25\u00a0%"


def test_a_figure_keeps_the_decimals_it_was_given():
    e = X.settle(cases("4.125%", "4.25%", "4.5%"))
    assert X.show(e, 4.125) == "4.125%"


# ---- one unit, one scale --------------------------------------------------------------------------------------------
def test_billions_and_millions_stand_on_one_scale():
    assert values(cases("€1.2bn", "€900m", "€450m")) == [1200, 900, 450]
    assert values(cases("€1.2bn", "€900m", "€450m", unit="Value, € billion")) == [1.2, 0.9, 0.45]
    assert values(cases(1200, "€0.9bn", 450, **{"in": "€m"})) == [1200, 900, 450]
    assert values(cases("8%", "25 bps", "1%")) == [8, 0.25, 1]


@pytest.mark.parametrize("vals, said", [(("€5m", "£4m", "€3m"), "different units"), (("1.2x", "8%", "9%"), "different units"), ((1.2, "€900m", "€450m"), "some do not")])
def test_figures_that_do_not_share_a_unit_are_no_chart(vals, said):
    e = X.settle(cases(*vals))
    assert said in X.faults(e)[0]
    assert not DE.drawable([{"title": "t", "exhibits": [e, e]}])


def test_labels_carry_the_unit_when_the_line_above_does_not_say_it():
    assert X.show(X.settle(cases("€1.2bn", "€900m", unit="Value of the business")), 900) == "€900m"
    assert X.show(X.settle(cases("€1.2bn", "€900m", unit="Value, € million")), 900) == "900"


def test_a_name_of_the_workbook_is_drawn_from_its_value():
    bk = {"figures": [{"id": "Case!B2", "file": "m.xlsx", "sheet": "Case", "cell": "B2", "name": "Return", "case": "", "date": "", "value": 0.0891, "unit": "%", "format": "0.0"}]}
    page = {"title": "t {{Case!B2}}", "exhibits": [cases("{{Case!B2}}", "6,8 %")]}
    A.LANG.set("fr")
    try:
        got, used, unknown = DE.filled([page], bk)
    finally:
        A.LANG.set("en")
    assert got[0]["title"] == "t 8,9\u00a0%" and not unknown and {u["id"] for u in used} == {"Case!B2"}
    assert values(got[0]["exhibits"][0]) == [8.91, 6.8] and X.show(got[0]["exhibits"][0], 8.91) == "8,9\u00a0%"


# ---- what a colour means --------------------------------------------------------------------------------------------
def inks(ex):
    return next(s["colours"] for s in X._series(X.settle(ex), X.SLIDE_LOOK)[1] if s["role"] == "bar")


def test_a_fall_in_costs_is_not_bad_news_and_one_of_equals_is_not_the_worst():
    assert X.RED not in inks(cases(-0.8, -1.4, -2.1, good="below"))
    assert X.RED not in inks(cases(25, 25, 25, 25, good="below"))
    assert inks(cases(3, 9, 4, good="below")).count(X.RED) == 1


# ---- periods -------------------------------------------------------------------------------------------------------
def path(labels, vals):
    return {"kind": "path", "head": "Cash stays over its floor all the way", "unit": "Cash, € million", "rows": [{"label": t, "value": v} for t, v in zip(labels, vals)], "line": {"label": "Floor", "value": 1}}


def test_options_are_no_periods_and_a_starting_point_is_welcome():
    assert not X.faults(X.settle(cases(3, 4, 5, rows=[{"label": t, "value": v} for t, v in (("Option 1", 3), ("Option 2", 4), ("Status quo", 5))])))
    assert not X.faults(X.settle(path(["At close", "2027", "2028", "2029"], [5, 4, 3, 2])))
    for odd in ("Average", "Avg 27-29", "Total"):
        assert any("periods only" in m for m in X.faults(X.settle(path(["2027", "2028", "2029", odd], [4, 3, 2, 3]))))
    assert any("periods only" in m for m in X.faults(X.settle(path([*(f"W{i}" for i in range(1, 9)), "Mean"], range(2, 11)))))


def test_two_years_of_months_are_a_chart():
    from pptx import Presentation
    months = [f"{m} {y}" for y in (27, 28) for m in ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")]
    e = X.settle(path(months, [5 - i * 0.2 for i in range(24)]))
    assert X.faults(e) == []
    s = Presentation()
    ch = X.chart(s.slides.add_slide(s.slide_layouts[6]).shapes, e, 0, 0, 5.5, 2.4).chart
    assert list(ch.plots[0].categories) == months                             # none is left out of the data
    xml = ch._chartSpace.xml
    assert "tickLblSkip" in xml and 3 <= len(re.findall("<c:dLbl>", xml)) <= 8          # and few enough are written to be read


def test_an_arabic_exhibit_has_no_english_word_when_nobody_named_the_language():
    from engines.forge import decision_page as P
    ex = X.settle({"kind": "range", "head": "\u0627\u0644\u0633\u0639\u0631 \u0623\u0642\u0644 \u0645\u0646 \u0643\u0644 \u062a\u0642\u064a\u064a\u0645", "unit": "\u0645\u0644\u064a\u0648\u0646 \u0631\u064a\u0627\u0644",
                   "rows": [{"label": "\u0623", "low": 126, "high": 141}, {"label": "\u0628", "low": 129, "high": 138}]})
    assert ex["lang"] == "ar" and not any("a" <= c <= "z" for c in P.unit_line(ex))


def test_the_figures_of_two_years_do_not_run_into_one_another():
    """Fitted to the hundredth of an inch, 24 figures were one line: "4.0x4.0x4.1x4.1x"."""
    from pptx import Presentation
    months = [f"{m} {y}" for y in (25, 26) for m in ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")]
    e = X.settle({**path(months, [3.9 + i * 0.08 for i in range(24)]), "good": "below", "line": {"label": "Covenant", "value": 5.0}})
    for w in (8.8, 5.5, 4.0):
        s = Presentation()
        xml = X.chart(s.slides.add_slide(s.slide_layouts[6]).shapes, e, 0, 0, w, 2.4).chart._chartSpace.xml
        assert len(re.findall("<c:dLbl>", xml)) <= 8, w


def test_a_figure_inside_a_red_column_is_light_on_a_dark_template():
    """The page's own ground colour is dark there, and dark on red is hard to read. Only the theme's colours are used."""
    from pptx import Presentation
    e = {**path(["2027", "2028", "2029"], [1.42, 1.08, 1.35]), "line": {"label": "Covenant", "value": 1.2}}
    for look, ink in (({}, "bg1"), ({"on_bad": X.SLIDE_LOOK["text"]}, "tx1")):
        s = Presentation()
        xml = X.chart(s.slides.add_slide(s.slide_layouts[6]).shapes, e, 0, 0, 8.8, 2.4, look).chart._chartSpace.xml
        label = next(d for d in re.findall("<c:dLbl>.*?</c:dLbl>", xml, re.S) if 'val="inEnd"' in d)
        assert f'schemeClr val="{ink}"' in label


def test_a_step_up_has_no_plus_on_an_arabic_page():
    """The file said "+1.3" and marked it as read from the left, and the picture still showed "1.3+"."""
    b = {"kind": "bridge", "head": "h", "unit": "u", "start": {"label": "a", "value": 28.4}, "steps": [{"label": "b", "value": -9.2}, {"label": "c", "value": 1.3}], "end": {"label": "d", "value": 20.5}}
    said = lambda lang: [t.strip("\u200e") for s in X._series(X.settle({**b, "lang": lang}), X.SLIDE_LOOK)[1] if s["role"] == "words" for t in s["labels"]]     # noqa: E731
    assert said("en") == ["28.4", "\u22129.2", "+1.3", "20.5"] and said("ar") == ["28.4", "\u22129.2", "1.3", "20.5"]


BAKERY = {"kind": "table", "head": "October by line", "unit": "€ million", "columns": ["", "Actual", "Budget", "Difference"],
          "rows": [["Sales", 41.3, 42.0, -0.7], ["Flour and energy", 18.4, 18.5, 0.1], ["Wages", 12.2, 12.2, 0.0], ["Result", 10.7, 11.4, -0.7]]}


def table(rows, columns=("", "Actual", "Budget", "Difference")):
    return {**BAKERY, "columns": list(columns), "rows": rows}


@pytest.mark.parametrize("rows,off", [
    (BAKERY["rows"], True),                                                                     # 42.0 - 18.5 - 12.2 is 11.3, shown as 11.4
    ([["Sales", 41.3, 42.0, -0.7], ["Flour", 18.4, 18.5, 0.1], ["Wages", 12.2, 12.2, 0.0], ["Result", 10.7, 11.3, -0.6]], False),      # to the last digit
    ([["Sales", 41.3, 42.0, -0.7], ["Flour", 18.4, 18.5, 0.2], ["Wages", 12.2, 12.2, 0.0], ["Result", 10.7, 11.3, -0.6]], True),       # one row across
    ([["Sales", 41.3, 42.0, -0.7], ["Flour", 18.4, 18.5, 0.1], ["Wages", 12.2, 12.2, 0.0], ["Result", 10.7, 14.1, -3.4]], False),      # wrong, not rounded
    ([["North", 4.1, 4.0, 0.1], ["South", 9.3, 7.7, 1.6], ["West", 2.2, 5.0, -2.8]], False)])   # nothing is a sum here
def test_a_table_that_does_not_add_up_because_it_is_rounded_says_so(rows, off):
    assert X.rounded(table(rows)) is off


def test_the_line_about_rounding_stands_once_in_the_pages_language():
    page = {"title": "t", "exhibits": [BAKERY, {**BAKERY, "head": "Again"}], "source": "Ledger, October"}
    assert DE.slides([page])[0]["source"]["text"] == "Ledger, October. Rounded: shown figures can differ from their sum by the last digit."
    with A.speaks("fr"):
        said = DE.slides([page])[0]["source"]["text"]
        assert "Rounded" not in said and said.startswith("Ledger, October. Arrondi")
    with A.speaks("sv"):                                            # a language this code has no words for gets no English ones
        assert DE.slides([page])[0]["source"]["text"] == "Ledger, October"


def test_a_bridge_whose_labels_are_rounded_says_so():
    ex = {"kind": "bridge", "start": {"label": "Budget", "value": 11.4}, "steps": [{"label": "Sales", "value": -0.7}, {"label": "Flour", "value": 0.1}], "end": {"label": "Actual", "value": 10.7}}
    assert X.rounded(ex)
    assert not X.rounded({**ex, "end": {"label": "Actual", "value": 10.8}})


def test_a_usual_slide_gets_the_same_line_as_a_footnote():
    rows = [[str(c) for c in r] for r in BAKERY["rows"]]
    sl = [{"archetype": "table", "table": {"columns": BAKERY["columns"], "rows": rows}, "footnotes": ["One"]}, {"archetype": "table", "table": {"columns": ["a", "b"], "rows": [["x", "1"]]}}]
    DE.say_rounding(sl, "en")
    DE.say_rounding(sl, "en")
    assert sl[0]["footnotes"] == ["One", "Rounded: shown figures can differ from their sum by the last digit."] and "footnotes" not in sl[1]
