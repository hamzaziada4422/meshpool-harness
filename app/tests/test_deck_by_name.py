"""The safest figure is one nobody typed: a figure straight from a cell, and charts, tables and words that take it by its name
in d.figures() (defaults/skills/slides/deck.py). Every form a script uses today keeps working."""
import copy
import datetime as dt
import json
import re
import sys
import tempfile
from pathlib import Path

import pytest
from pptx import Presentation
from trace_fixture import WORDS, Deck, book, saved

import deck as D

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture()
def here(tmp_path, monkeypatch):
    work, temp = tmp_path / "work", tmp_path / "temp"
    work.mkdir()
    temp.mkdir()
    monkeypatch.chdir(work)
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Valuation"
    for r in (["EUR m", "2025", "2026"], ["Revenue", 7.62, 8.94], ["EBITDA", 1.21, 1.63], ["EBITDA margin", 0.158, 0.183], ["Loads", 11250, 12480], ["Backlog", None, "=C2*2"]):
        ws.append(r)
    for cell, fmt in {"B2": '"EUR "0.0"m"', "C2": '"EUR "0.0"m"', "B3": "0.0", "C3": "0.0", "B4": "0.0%", "C4": "0.0%", "B5": "#,##0", "C5": "#,##0"}.items():
        ws[cell].number_format = fmt
    wb.save("model.xlsx")
    return work


def _chart_values(path):
    return [[list(s.values) for s in sh.chart.plots[0].series] for sl in Presentation(path).slides for sh in sl.shapes if sh.has_chart]


def _texts(path):
    out = []
    for sh in Presentation(path).slides[0].shapes:
        out += [sh.text_frame.text] if sh.has_text_frame else [c.text for c in sh.table.iter_cells()] if sh.has_table else []
    return [x.replace("\u00a0", " ") for x in out]          # the page holds a figure and its unit together with a space that doesn't break


def test_a_figure_comes_straight_from_a_cell(here):
    f = Deck().figures({"revenue": ("model.xlsx", "Valuation!C2"), "margin": ("model.xlsx", "Valuation!C4"), "loads": ("model.xlsx", "Valuation!C5"),
                        "short margin": ("model.xlsx", "Valuation!C4", "0%")})
    assert dict(f) == {"revenue": "EUR 8.9m", "margin": "18.3%", "loads": "12,480", "short margin": "18%"}
    assert all(isinstance(v, str) for v in f.values())


def test_a_pair_of_text_and_sum_is_still_a_pair(here):
    f = Deck().figures({"gap": ("8 points", "26 - 18"), "rent": ("EUR 40k", "assumed"), "staff": "120", "sites": 45})
    assert dict(f) == {"gap": "8 points", "rent": "EUR 40k", "staff": "120", "sites": "45"}


@pytest.mark.parametrize("cell,says", [
    (("missing.xlsx", "Valuation!C2"), "missing.xlsx"), (("model.xlsx", "Budget!C2"), "Budget"), (("model.xlsx", "Valuation!B6"), "B6"),
    (("model.xlsx", "Valuation!C6"), "C6"), (("model.xlsx", "Valuation!nowhere"), "nowhere")],
    ids=["no file", "no sheet", "an empty cell", "a formula without a result", "no cell"])
def test_a_cell_that_gives_nothing_is_one_clear_error(here, cell, says):
    """("model.xlsx", "Valuation!C2") used to put the words "model.xlsx" on the slide, without a word."""
    with pytest.raises(Exception) as e:
        Deck().figures({"revenue": cell})
    assert says in str(e.value) and "revenue" in str(e.value) and len(str(e.value)) < 300


def test_charts_take_a_figure_a_name_or_a_text(here):
    d = Deck()
    f = d.figures({"now": ("model.xlsx", "Valuation!C2"), "before": ("model.xlsx", "Valuation!B2"), "small": "EUR 900k", "margin": ("model.xlsx", "Valuation!C4")})
    p = d.page("Revenue grew while the margin held", source="Model")
    a, b, c = p.body.cols(1, 1, 1)
    p.bars(a, ["2025", "2026", "New shop"], {"Revenue": [f["before"], "now", "small"]}, title="Revenue, EUR m")
    p.bars(b, ["Margin", "Goal"], {"Margin": [f["margin"], "20%"]}, title="EBITDA margin, %")
    p.line(c, ["2025", "2026"], {"Margin": ["15.8%", "margin"]}, title="EBITDA margin", fmt="0%")
    saved(d, "charts.pptx")
    got = _chart_values("charts.pptx")
    assert got[0][0] == pytest.approx([7.62, 8.94, 0.9]) and got[1][0] == pytest.approx([18.3, 20]) and got[2][0] == pytest.approx([0.158, 0.183])


def test_a_bridge_takes_figures_by_name(here):
    d = Deck()
    d.figures({"start": "EUR 10.5m", "price": "EUR -1.6m", "end": "EUR 8.9m"})
    p = d.page("Lower prices took the result down", source="Model")
    p.bridge(p.body, [("Budget", "start"), ("Price", "price"), ("Actual", "end")], title="EBITDA, EUR m")
    faults, _ = saved(d, "bridge.pptx")
    assert not [w for _, w in faults if "add up" in w] and _chart_values("bridge.pptx")[0][0] == pytest.approx([0, 8.9, 0])


def test_a_word_that_is_no_figure_is_a_clear_error_in_a_chart(here):
    d = Deck()
    d.figures({"now": "EUR 8.9m"})
    p = d.page("Revenue", source="Model")
    with pytest.raises(Exception) as e:
        p.bars(p.body, ["2025", "2026"], {"Revenue": ["then", "now"]}, title="Revenue, EUR m")
    assert "then" in str(e.value) and "could not convert string to float" not in str(e.value)


def test_words_and_cells_take_a_name_in_braces(here):
    d = Deck()
    d.figures({"revenue": ("model.xlsx", "Valuation!C2"), "loads": "12,480"})
    p = d.page("Revenue reached {revenue} in 2026", source="Model")
    a, b = p.body.cols(1, 1)
    p.table(a, [["Item", "2026"], ["revenue", "{revenue}"], ["loads", "{loads}"], ["Code", "{other}"]], title="Key figures")
    p.bullets(b, "**Demand:** {revenue} from {loads} loads, and {a set, or b} stays as it is written", *WORDS[1:], head="What moved")
    saved(d, "braces.pptx")
    said = _texts("braces.pptx")
    assert "Revenue reached EUR 8.9m in 2026" in said
    assert any("EUR 8.9m from 12,480 loads, and {a set, or b} stays" in x for x in said)
    assert [x for x in said if x in ("revenue", "loads", "EUR 8.9m", "12,480", "{other}")] == ["revenue", "EUR 8.9m", "loads", "12,480", "{other}"]     # a row's name is not its figure


def test_a_deck_without_one_typed_figure_holds_the_cells(here):
    d = Deck()
    d.given("model.xlsx")
    f = d.figures({f"{n} {y}": ("model.xlsx", f"Valuation!{c}{r}") for r, n in ((2, "revenue"), (3, "ebitda"), (4, "margin"), (5, "loads")) for c, y in (("B", 2025), ("C", 2026))})
    p = d.page("Revenue reached {revenue 2026} in 2026", source="Model")
    a, b = p.body.cols(1, 1)
    p.table(a, [["Item", "2025", "2026"], *([n.capitalize(), f[f"{n} 2025"], f[f"{n} 2026"]] for n in ("revenue", "ebitda", "margin", "loads"))], title="Key figures")
    p.bars(b, ["2025", "2026"], {"Revenue": [f["revenue 2025"], f["revenue 2026"]]}, title="Revenue, EUR m")
    faults, _ = saved(d, "typed.pptx")
    assert faults == [] and _chart_values("typed.pptx")[0][0] == pytest.approx([7.62, 8.94])
    assert {"EUR 8.9m", "18.3%", "12,480"} <= set(_texts("typed.pptx"))


def test_the_script_hands_its_claims_to_the_app_outside_the_folder(here):
    d = Deck()
    d.given("model.xlsx")
    d.figures({"revenue": ("model.xlsx", "Valuation!C2"), "gap": ("8 points", "26 - 18")})
    p = d.page("Revenue held", source="Model")
    p.text(p.body, "The gap is 8 points.")
    before = {x.name for x in here.iterdir()}
    saved(d, "claims.pptx")
    assert {x.name for x in here.iterdir()} - before == {"claims.pptx"}
    files = list((Path(tempfile.gettempdir()) / "meshpool-figures").glob("*.json"))
    assert len(files) == 1
    said = files[0].read_text(encoding="utf-8")
    json.loads(said)
    assert all(x in said for x in ("revenue", "Valuation!C2", "26 - 18", "model.xlsx"))
    claims = {c["name"]: c for c in d._claims()}
    assert set(claims["revenue"]) >= {"name", "text", "how", "file", "cell", "value"}
    assert claims["revenue"]["value"] == pytest.approx(8.94) and claims["gap"]["how"] == "26 - 18" and claims["gap"]["cell"] is None


def test_a_temp_folder_that_cannot_be_written_never_stops_a_save(here, monkeypatch):
    (Path(tempfile.gettempdir()) / "meshpool-figures").write_text("a file stands where the folder belongs")
    d = Deck()
    d.figures({"revenue": "EUR 8.9m"})
    p = d.page("Revenue held", source="Model")
    p.text(p.body, "Revenue came to EUR 8.9m.")
    saved(d, "still.pptx")
    assert Path("still.pptx").is_file() and callable(getattr(d, "_hand_over", None))


def test_the_guide_of_each_release_is_replaced_by_this_one():
    """An installed slides folder is renewed only when the hash of its SKILL.md is known: without these no install got this deck.py."""
    from meshpool_harness import skills as SK
    assert {"73079d9b0608a93eafa88bf88389a178ef296ec32de9de1dad0a488157552ceb",                  # 0.0.55
            "6ee37ee9dbc87f4d07802cee0ed7c07484d4e958c583f5d6ff8b2bbc30880a4a",                  # 0.0.56 and 0.0.57
            "ec550e74aa6ce59a0fc58b9aa2e37a86bfecf721b5903d29a68aa7ba7bcd85fa",                  # at a29a50e5
            "0ad5db6fd0dffc13034f2b05e4cbbc3994e5a985ecc1a942f6190aa538a01eda"} <= SK.REFRESHED_DEFAULTS["slides"]      # at 3ed64b6c


def test_the_guide_shows_a_cell_and_a_name():
    guide = (Path(__file__).resolve().parents[1] / "defaults" / "skills" / "slides" / "SKILL.md").read_text(encoding="utf-8")
    assert re.search(r'\("[\w ]+\.xlsx", "\w+![A-Z]+\d+"\)', guide)


# ------------------------------------------------------------------------------------------- the same faults with other inputs
@pytest.mark.parametrize("value,fmt,text", [
    (8.94, '"EUR "0.0"m"', "EUR 8.9m"), (8940000, '0.0,,"m"', "8.9m"), (0.1834, "0.0%", "18.3%"), (18.3, '0.0"%"', "18.3%"), (9.4, '0.0"x"', "9.4x"),
    (-1234.5, "#,##0.00;(#,##0.00)", "(1,234.50)"), (-1234.5, "#,##0.0;[Red]-#,##0.0", "-1,234.5"), (-1.6, "0.0", "-1.6"), (-0.04, "0.0", "0.0"),
    (0, '#,##0;-#,##0;"-"', "-"), (1.005, "0.00", "1.01"), (2.5, "0", "3"), (0.1 + 0.2, "General", "0.3"), (12480, "General", "12480"), (1e-7, "General", "0.0000001"),
    (12480, "_-* #,##0.00\\ [$€-407]_-;\\-* #,##0.00\\ [$€-407]_-", "12,480.00 €"), (12480, "# ##0", "12 480"), (3, "#,##0.0#", "3.0"), (12, "000", "012"),
    (1234567, '[>=1000000]0.0,,"m";[>=1000]0.0,"k";0', "1.2m"), (2500, '[>=1000000]0.0,,"m";[>=1000]0.0,"k";0', "2.5k"), (0.5, "# ?/?", "0.5"), (1.5e6, "0.00E+00", "1.50E+06")])
def test_a_cell_is_written_as_its_format_shows_it(value, fmt, text):
    assert D._written(value, fmt)[0] == text


@pytest.mark.parametrize("text,number,scale", [
    ("EUR 8.9m", 8.9, 1e6), ("-EUR 1.6m", -1.6, 1e6), ("EUR (1.6)m", -1.6, 1e6), ("(1,250) EUR", -1250, 1), ("- 1.6", -1.6, 1), ("120,000-", -120000, 1), ("\u22124.3%", -4.3, 1),
    ("8,9 Mio. €", 8.9, 1e6), ("1 234 EUR", 1234, 1), ("EUR 1.250.000", 1250000, 1), ("٣٨٪", 38, 1), ("8.9 مليون", 8.9, 1e6), ("12,34,567", 1234567, 1), ("Rs 3.2 crore", 3.2, 1e7),
    ("9.4x", 9.4, 1), ("about 40", 40, 1), ("8 points", 8, 1), ("12.345%", 12.345, 1)])
def test_a_text_with_one_amount_is_a_number(text, number, scale):
    assert [w[:2] for w in D._amounts_read(text)] == [(number, scale)]


@pytest.mark.parametrize("text", ["4-5", "10 to 15%", "H1", "not given", "", "1.250", "EUR 8.9m or 9.1m"])
def test_no_amount_or_more_than_one_is_no_number(text):
    assert len(D._amounts_read(text)) != 1


@pytest.mark.parametrize("title,scale", [
    ("Revenue, EUR m", 1e6), ("Revenue (€k)", 1e3), ("In EUR 000", 1e3), ("£'000", 1e3), ("TEUR", 1e3), ("Umsatz in Mrd. €", 1e9), ("الإيرادات، مليون درهم", 1e6), ("Sales in INR crore", 1e7),
    ("M&A fees, EUR", None), ("Rent per m, EUR", None), ("Cost per thousand views, EUR", None), ("Gross margin, %", None), ("5,000 loads", None), ("EUR/m2", None), ("Milliken sales", None), ("Year 2000", None),
    ("Raised EUR 2.1 million in May", None), ("Loan of 40 thousand", None), ("Mio. EUR", 1e6), ("(EUR thousands)", 1e3)])
def test_what_a_title_says_its_figures_are_in(title, scale):
    assert D._scale_said(title) == scale


@pytest.fixture()
def units(here):
    """Sheets in thousands, in full euros and in millions, with the cells people get wrong."""
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "P&L"
    for r in (["Amounts in EUR thousand"], [], ["", "2025", "2026"], ["Revenue", 7620, 8940], ["Loads", 11250, 12480], ["Margin %", 18.3, 0.9], ["Share", 0.31, "n/a"], ["As text", "8.94", "EUR 8.9m"], ["Error", "#DIV/0!"]):
        ws.append(r)
    full = wb.create_sheet("Full")
    for r in (["Item", "2026"], ["Revenue", 8940000], ["Fee", 45000], ["Cash", -1600000]):
        full.append(r)
    odd = wb.create_sheet("It's m")
    for r in (["EUR m", 2026], ["Revenue", 8.94], ["Lease end", dt.date(2026, 6, 30)], ["Audited", True]):
        odd.append(r)
    wb.save("units.xlsx")
    return here


@pytest.mark.parametrize("cell,form,text", [
    ("P&L!C4", "EUR 0.0m", "EUR 8.9m"), ("P&L!C4", "EUR #,##0k", "EUR 8,940k"), ("P&L!C5", "0.0,k", "12.5k"), ("P&L!B6", "0.0%", "18.3%"), ("P&L!B7", "0%", "31%"), ("P&L!C6", '0.0"%"', "0.9%"),
    ("Full!B2", "EUR 0.0m", "EUR 8.9m"), ("Full!B3", "EUR 0,k", "EUR 45k"), ("Full!B4", "EUR 0.0 million", "EUR -1.6 million"), ("'It''s m'!$B$2", "EUR 0.0m", "EUR 8.9m"),
    ("It's m!B2", "0.0", "8.9"), ("full!b2", "#,##0", "8,940,000"), ("P&L!C8", None, "EUR 8.9m")])
def test_a_form_turns_the_figure_into_its_unit(units, cell, form, text):
    """8,940 on a sheet in thousands and 8,940,000 on one in euros are both EUR 8.9m, not EUR 8940.0m."""
    assert Deck().figures({"x": ("units.xlsx", cell, form) if form else ("units.xlsx", cell)})["x"] == text


def test_an_amount_in_a_note_over_the_table_is_not_its_unit(here):
    """A line "raised EUR 2.1 million in May" over a table in euros made 8,940,000 into EUR 8940000.0m."""
    book("noted.xlsx", [["Raised EUR 2.1 million in May", ""], ["Item", "2026"], ["Revenue", 8940000]])
    assert Deck().figures({"x": ("noted.xlsx", "Model!B3", "EUR 0.0m")})["x"] == "EUR 8.9m"


@pytest.mark.parametrize("cell,form,says", [
    ("Full!B3", "EUR 0.0m", "EUR 0.0,,m"), ("P&L!C5", "0.0k", "0.0,k"), ("P&L!C6", "0.0%", '0.0"%"'), ("P&L!C7", "0%", "n/a"), ("P&L!B9", "0%", "#DIV/0!"), ("P&L!C8", "0.0", "third item"),
    ("'It''s m'!B3", "0", "2026-06-30"), ("'It''s m'!B4", "0", "True"), ("Full!B2:B4", "0", "one cell"), ("B2", "0", "which sheet"), ("Full!B2", "words", "form")])
def test_what_can_be_read_two_ways_is_asked_not_guessed(units, cell, form, says):
    with pytest.raises(ValueError) as e:
        Deck().figures({"x": ("units.xlsx", cell, form)})
    assert says in str(e.value) and '"x"' in str(e.value) and len(str(e.value)) < 300


def test_every_bad_cell_is_told_at_once(units):
    Path("broken.xlsx").write_text("no workbook")
    Path("old.csv").write_text("a,b\n1,2\n")
    with pytest.raises(ValueError) as e:
        Deck().figures({"a": ("units.xlsx", "Full!B9"), "b": ("broken.xlsx", "Full!B2"), "c": ("old.csv", "B2"), "good": ("units.xlsx", "Full!B2"), "d": ("units.xlsx", "Plan!B2")})
    lines = str(e.value).split("\n")
    assert len(lines) == 4 and all(any(f'"{n}"' in x for x in lines) for n in "abcd") and "good" not in str(e.value)


def test_a_sum_that_names_a_cell_is_still_a_pair(here):
    """Only a first item that is a workbook makes a cell: the second item was always free words."""
    f = Deck().figures({"a": ("EUR 8.9m", "Valuation!C2"), "b": ("EUR 8.9m", "model.xlsx, Valuation"), "c": ["18%", "assumed"]})
    assert dict(f) == {"a": "EUR 8.9m", "b": "EUR 8.9m", "c": "18%"}


def test_a_figure_is_a_text_that_knows_its_number(here):
    f = Deck().figures({"revenue": ("model.xlsx", "Valuation!C2"), "margin": ("model.xlsx", "Valuation!C4"), "gap": ("8 points", "26 - 18"), "who": "not given"})
    r = f["revenue"]
    assert isinstance(r, str) and r + " a year" == "EUR 8.9m a year" and json.dumps(f["gap"]) == '"8 points"' and copy.deepcopy(r).number == r.number
    assert (r.number, r.unit, r.name, r.origin) == (pytest.approx(8.94), "EUR m", "revenue", "model.xlsx, Valuation!C2")
    assert (f["margin"].number, f["margin"].unit) == (pytest.approx(18.3), "%") and f["gap"].number == 8 and f["gap"].origin == "26 - 18" and f["who"].number is None


@pytest.mark.parametrize("value,title,fmt,number", [
    ("38%", "Margin, %", "", 38), ("38%", "Margin", "0%", 0.38), ("38%", "Margin", '0"%"', 38), ("38%", "Margin", "{:.0%}", 0.38), ("EUR 900k", "Revenue, EUR m", "", 0.9), ("EUR 900k", "Revenue", '0.0"m"', 0.9),
    ("EUR 900k", "Revenue", "0.0,,", 900000), ("USD 1.2bn", "Revenue, USD m", "", 1200), ("EUR 45", "Rent per m, EUR", "", 45), ("EUR 40,000", "M&A fees, EUR", "", 40000), ("EUR (1.6)m", "Result, EUR m", "", -1.6),
    ("40 bps", "Change, %", "", 0.4), ("40 bps", "Change, bps", "", 40), ("120 staff", "Staff", "", 120), ("9.4x", "Net debt to EBITDA", "", 9.4), ("8,9 Mio. EUR", "Umsatz, Mio. EUR", "", 8.9), ("٣٨٪", "الهامش، %", "", 38)])
def test_a_text_takes_the_unit_of_the_chart(value, title, fmt, number):
    p = Deck().page("Revenue")
    assert p._plotted("bars", ["2026"], {"Revenue": [value]}, title, fmt)["Revenue"] == [pytest.approx(number)]


def test_without_a_unit_in_the_title_the_largest_one_counts():
    p = Deck().page("Revenue")
    assert p._plotted("bars", ["a", "b", "c"], {"Revenue": ["EUR 900k", "EUR 8.9m", None]}, "Revenue", "") == {"Revenue": [0.9, 8.9, None]}


def test_a_bare_cell_is_turned_by_the_heading_of_its_sheet(units):
    """8,940 on a sheet in thousands stood at 8,940 in a chart in EUR m. A count on that sheet is no money and stays."""
    d = Deck()
    d.figures({"revenue": ("units.xlsx", "P&L!C4"), "loads": ("units.xlsx", "P&L!C5"), "full": ("units.xlsx", "Full!B2")})
    p = d.page("Revenue")
    assert p._plotted("bars", ["2026"], {"Revenue": ["revenue"]}, "Revenue, EUR m", "")["Revenue"] == [8.94]
    assert p._plotted("bars", ["2026"], {"Loads": ["loads"]}, "Loads, thousand", "")["Loads"] == [12480]
    with pytest.raises(ValueError) as e:
        p._plotted("bars", ["2026"], {"Revenue": ["full"]}, "Revenue, EUR m", "")
    assert "form" in str(e.value) and "full" in str(e.value)


def test_a_large_figure_in_millions_of_a_small_currency_is_right(here):
    book("japan.xlsx", [["JPY m", "2026"], ["Revenue", 45095325]], "#,##0")
    d = Deck()
    d.figures({"revenue": ("japan.xlsx", "Model!B2")})
    assert d.page("Revenue")._plotted("bars", ["2026"], {"Revenue": ["revenue"]}, "Revenue, JPY m", "")["Revenue"] == [45095325]


def test_plain_numbers_reach_the_chart_as_they_were_given():
    given = {"Budget": [10.5, None, 0.1 + 0.2], "Actual": (8, 9, 1e-9)}
    p = Deck().page("Revenue")
    got = p._plotted("bars", ["a", "b", "c"], given, "Revenue, EUR m", "")
    assert got == given and all(got[k] is given[k] for k in given)


def test_a_text_that_is_two_things_says_so_in_a_chart():
    p = Deck().page("Revenue")
    for value, says in (("1.250 EUR", "two ways"), ("4-5", "one figure"), ("", "one figure"), ("nan", "one figure")):
        with pytest.raises(ValueError) as e:
            p.bridge(p.body, [("Budget", 10), ("Price", value), ("Actual", 12)], title="Result, EUR m")
        assert says in str(e.value) and "Price" in str(e.value)


def test_names_in_braces_work_wherever_words_come_in(here):
    d = Deck()
    d.figures({"rev": ("model.xlsx", "Valuation!C2"), "goal": "EUR 9.5m"})
    d.cover("Grow from {rev}", "To {goal} by 2027")
    d.section("Now {rev}")
    p = d.page("We reach {rev} in 2026", source="Model, {rev}", notes="Say {goal}")
    a, b, c = p.body.rows(1, 1, 2)
    p.numbers(a, ("{rev}", "against {goal}", ""), ("{goal}", "goal", ""))
    p.callout(b, "If {goal} holds", head="Goal {goal}")
    l, r = c.cols(1, 1)
    p.bars(l, ["Now {rev}", "Goal"], {"Revenue": ["rev", "goal"]}, title="Revenue against {goal}, EUR m")
    p.text(r, "From {rev}", ["to {goal}"], head="Path to {goal}")
    saved(d, "all.pptx")
    prs = Presentation("all.pptx")
    said = " | ".join(sh.text_frame.text for sl in prs.slides for sh in sl.shapes if sh.has_text_frame).replace("\u00a0", " ") + prs.slides[2].notes_slide.notes_text_frame.text
    chart = next(sh.chart for sh in prs.slides[2].shapes if sh.has_chart)
    assert "{" not in said and said.count("EUR 9.5m") >= 8 and list(chart.plots[0].categories)[0] == "Now EUR 8.9m" and "Revenue against EUR 9.5m, EUR m" in said


def test_names_in_braces_work_on_steps_timelines_and_comparisons(here):
    """{revenue} stood on the slide as it was typed in these three parts."""
    d = Deck()
    d.figures({"revenue": "EUR 8.9m", "Cost": "EUR 0.4m"})
    p = d.page("Three steps to the new plan", source="Model")
    a, b = p.body.rows(1, 1)
    p.steps(a, ("By June", "Freight", "Revenue of {revenue} is kept"), ("By July", "Rates", "{unknown name} stays"))
    p.timeline(b, ("June 2027", "Lease ends", "{revenue}"), ("July 2027", "New site", "Notice"))
    p = d.page("Leasing costs less than buying", source="Model")
    p.compare(p.body, ["Buy", "Lease"], [("Cost", "EUR 0.6m", "{Cost}"), ("Revenue", "{revenue}", "{revenue}")], title="Of {revenue}")
    saved(d, "parts.pptx")
    words = " ".join(_texts("parts.pptx")).replace("\xa0", " ")
    assert "{revenue}" not in words and "{Cost}" not in words and "{unknown name}" in words and "Revenue of EUR 8.9m is kept" in words
    made = str([d.pages[0].made, d.pages[1].made])
    assert "{revenue}" not in made and "{Cost}" not in made and made.count("EUR 8.9m") == 5          # and a page drawn again says the same


def test_no_name_in_deck_py_is_defined_twice():
    """The second _told hid the first, and every remark on the look of the pages was gone."""
    import ast
    from collections import Counter
    tree = ast.parse(Path(D.__file__).read_text(encoding="utf-8"))
    for body in (tree.body, *(n.body for n in tree.body if isinstance(n, ast.ClassDef))):
        names = Counter(n.name for n in body if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and not n.decorator_list)
        assert [n for n, k in names.items() if k > 1] == []


def test_a_name_in_braces_that_is_misspelt_or_too_early_is_a_fault(here):
    d = Deck()
    d.page("We reach {goal} soon enough")
    d.figures({"revenue": "EUR 8.9m", "goal": "EUR 9.5m"})
    p = d.page("We made {revnue} this year")
    p.text(p.body, "The set {a, b} and the key {id} and {revenue}.")
    faults = [f for f in d.faults if "typed" in f[1]]
    assert sorted(n for n, _ in faults) == [1, 2]
    assert any("{revnue}" in w and '"revenue"' in w for _, w in faults) and any("{goal}" in w for _, w in faults)


def test_a_figure_from_a_cell_is_not_looked_for_in_other_files(here):
    """The cell is its source. With only facts.md given, a right figure from the workbook was "not found in facts.md"."""
    Path("facts.md").write_text("Prices rose 3%.")
    d = Deck()
    d.given("facts.md")
    d.figures({"revenue": ("model.xlsx", "Valuation!C2")})
    p = d.page("Revenue reached {revenue} in 2026", source="Model")
    p.text(p.body, *WORDS)
    saved(d, "cells.pptx")
    assert not [w for _, w in d.notes if "not found" in w]


def test_a_workbook_in_a_folder_is_found_by_the_name_given(here):
    Path("data").mkdir()
    Path("model.xlsx").rename("data/model.xlsx")
    d = Deck()
    d.given("data/model.xlsx")
    assert d.figures({"revenue": ("model.xlsx", "Valuation!C2")})["revenue"] == "EUR 8.9m"


def test_hand_over_keeps_the_last_word_with_full_paths(here):
    d = Deck()
    d.given("model.xlsx")
    d.figures({"revenue": ("model.xlsx", "Valuation!C2"), "rent": ("EUR 40k", "assumed")})
    d._hand_over("a deck.pptx")
    d.figures({"revenue": "EUR 9.0m"})                        # typed now: the cell is no longer its source
    d._hand_over(here / "a deck.pptx")
    files = list((Path(tempfile.gettempdir()) / "meshpool-figures").iterdir())
    assert [str(f) for f in files] == [D._claims_file("a deck.pptx")]
    word = json.loads(files[0].read_text(encoding="utf-8"))
    assert word["given"] == [str(here / "model.xlsx")] and word["claims"][0] == {"name": "revenue", "text": "EUR 9.0m", "how": None, "file": None, "cell": None, "value": None}
    assert word["claims"][1]["how"] == "assumed" and {x.name for x in here.iterdir()} == {"model.xlsx"}


def test_hand_over_never_raises(here, monkeypatch):
    (Path(tempfile.gettempdir()) / "meshpool-figures").write_text("a file stands where the folder belongs")
    d = Deck()
    d.figures({"revenue \ud800": "EUR 8.9m"})
    d._hand_over("x.pptx")
    monkeypatch.setattr(D.tempfile, "gettempdir", lambda: (_ for _ in ()).throw(FileNotFoundError("no temp folder")))
    d._hand_over("x.pptx")


def test_a_deck_with_no_typed_number_in_any_part(here):
    d = Deck()
    d.given("model.xlsx")
    d.figures({"before": ("model.xlsx", "Valuation!B2"), "now": ("model.xlsx", "Valuation!C2"), "was": ("model.xlsx", "Valuation!B4"), "margin": ("model.xlsx", "Valuation!C4"), "loads": ("model.xlsx", "Valuation!C5")})
    p = d.page("Revenue reached {now}, and the margin {margin}", source="Model")
    top, low = p.body.rows(1, 2)
    p.numbers(top, ("{now}", "revenue", "{before} the year before"), ("{loads}", "loads", ""))
    a, b = low.cols(1, 1)
    p.line(a, ["2025", "2026"], {"Margin": ["was", "margin"]}, title="EBITDA margin, %")
    p.table(b, [["Item", "2025", "2026"], ["Revenue", "{before}", "{now}"], ["Margin", "{was}", "{margin}"]], title="Key figures")
    faults, _ = saved(d, "none.pptx")
    assert faults == [] and _chart_values("none.pptx") == [[[pytest.approx(15.8), pytest.approx(18.3)]]]
    assert {"EUR 7.6m", "EUR 8.9m", "15.8%", "18.3%", "12,480"} <= set(_texts("none.pptx"))
