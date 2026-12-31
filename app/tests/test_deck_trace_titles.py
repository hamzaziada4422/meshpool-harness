"""What stands around a figure may say that it is of one month, one place or one group, where the source has the whole. "EUR 48.2m net sales, 2025"
under the title "A strong December" was told as differing from the 455.1 of the year. No list of such words is complete, so any word that the source does
not have leaves the figure "not traced", with the source's value beside it. All companies and figures are invented."""
import os

import deck_trace_cases as K
import pytest
from pptx import Presentation
from test_deck_trace_breaker import here  # noqa: F401 (a fixture)

import deck as D

FIN = {"fin.xlsx": K.Book({"Group": [["EUR m", 2024, 2025], ["Net sales", 432.9, 455.1], ["Gross profit", 162.0, 176.8], ["Staff costs", 96.0, 102.0], ["EBITDA", 40.5, 50.9]]})}
FR = {"resultats.xlsx": K.Book({"Groupe": [["M€", 2024, 2025], ["Chiffre d'affaires", 432.9, 455.1], ["EBITDA", 40.5, 50.9]]})}
AR = {"النتائج.xlsx": K.Book({"المجموعة": [["مليون ريال", 2024, 2025], ["المبيعات", 432.9, 455.1], ["الأرباح", 40.5, 50.9]]})}
FACTS = {"facts.md": "We have 38 stores. The lease runs for 9 years. Orders grew 12% in 2025.\n"}
WHOLE = [["EUR m", "2024", "2025"], ["Net sales", "432.9", "455.1"], ["Gross profit", "162.0", "176.8"], ["EBITDA", "40.5", "50.9"]]


def _look(files, title, *parts):
    path = K.make(K.Case("one", "", "", files, [(title, list(parts))], made="plain", source="Company files"), os.getcwd())
    with D._books_open():
        return D._trace(Presentation(str(path)), [D._Source(n, n) for n in files], ())


def _said(t):
    return [(x.item.label, x.item.shown, x.state, x.why) for x in t.found]


def _open(t, *shown):
    """Not told as differing, not traced, and the writer sees what the source has."""
    assert not t.differs, [D._wrong_said(x) for x in t.differs]
    for one in shown:
        x = next(x for x in t.found if x.item.shown == one)
        assert x.state == "untraced" and any(name in x.why for name in (*FIN, *FR, *AR, *FACTS)), _said(t)


SALES = lambda shown, name="net sales": ("numbers", [(shown, name, "2025")])


@pytest.mark.parametrize("files,title,part,shown", [
    (FIN, "A strong December", SALES("EUR 48.2m"), "EUR 48.2m"),
    (FIN, "Christmas saved us", SALES("EUR 72.0m"), "EUR 72.0m"),
    (FIN, "What a single store brings in", SALES("EUR 4.6m"), "EUR 4.6m"),
    (FIN, "Online net sales rose", SALES("EUR 55.0m"), "EUR 55.0m"),
    (FIN, "EBITDA excluding fuel rose", SALES("EUR 61.0m", "EBITDA"), "EUR 61.0m"),
    (FIN, "Net sales, gross profit and EBITDA in Lyon", SALES("EUR 45.5m"), "EUR 45.5m"),
    (FIN, "Net sales, gross profit and EBITDA, H1", SALES("EUR 220.0m"), "EUR 220.0m"),
    (FACTS, "The picture in 2030", ("words", ["We have 60 stores"]), "60"),
    (FACTS, "Leeds", ("words", ["We have 14 stores"]), "14"),
    (FIN, "Ein starker Dezember", SALES("EUR 48,2 Mio."), "EUR 48,2 Mio."),
    (FR, "Un trimestre moyen en 2025", SALES("113,8 M€", "chiffre d'affaires"), "113,8 M€"),
    (FR, "Le chiffre d'affaires et l'EBITDA de décembre", SALES("48,2 M€", "chiffre d'affaires"), "48,2 M€"),
    (AR, "الربع الأخير من العام", SALES("131.0 مليون ريال", "المبيعات"), "131.0 مليون ريال"),
    (AR, "ما يحققه الفرع الواحد", SALES("4.6 مليون ريال", "المبيعات"), "4.6 مليون ريال"),
])
def test_a_title_that_names_a_part_leaves_the_figure_open(here, files, title, part, shown):
    _open(_look(files, title, part), shown)


def test_a_card_of_one_month_beside_the_table_of_the_year(here):
    t = _look(FIN, "A strong December", SALES("EUR 48.2m"), ("table", "The whole year, EUR m", WHOLE))
    _open(t, "EUR 48.2m")
    assert len(t.traced) == 6, _said(t)


@pytest.mark.parametrize("lines", [["Lyon alone, without the other plants", "Net sales were EUR 45.5m in 2025"], ["Net sales were EUR 45.5m in 2025", "This is the web shop only"]])
def test_the_line_before_or_after_a_figure_names_a_part(here, lines):
    _open(_look(FIN, "Results 2025", ("words", lines)), "EUR 45.5m")


def test_the_line_under_a_title_with_a_figure_names_a_part(here):
    _open(_look(FACTS, "We have 14 stores", ("words", ["That is Leeds alone, more than any other region"])), "14")


@pytest.mark.parametrize("block", ["Lyon", "Per employee, EUR m", "Fourth quarter", "Same exchange rates"])
def test_a_block_of_rows_under_a_heading_of_its_own(here, block):
    t = _look(FIN, "Results 2025", ("table", "Key figures, EUR m", [*WHOLE, [block, "", ""], ["Net sales", "42.9", "45.5"], ["EBITDA", "4.5", "5.9"]]))
    _open(t, "42.9", "45.5", "4.5", "5.9")
    assert len(t.traced) == 6, _said(t)


@pytest.mark.parametrize("title", ["Stress test", "Restated under the new lease rules", "EBITDA without the one-off costs"])
def test_a_title_of_another_basis_over_figures_that_are_mostly_the_sources(here, title):
    rows = [*WHOLE[:3], ["EBITDA", "40.5", "54.4"]]
    _open(_look(FIN, title, ("table", "Key figures, EUR m", rows)), "54.4")


@pytest.mark.parametrize("title", ["Results 2025", "Key figures 2025", "Net sales and EBITDA rose", "Net sales, staff costs and EBITDA grew faster"])
def test_a_title_that_only_speaks_of_the_figures_hides_no_difference(here, title):
    """The other side of it: the words are the source's own, or most are and the figures beside it are too."""
    t = _look(FIN, title, ("table", "Key figures, EUR m", [*WHOLE[:3], ["EBITDA", "40.5", "54.4"]]))
    assert [x.item.shown for x in t.differs] == ["54.4"] and "50.9" in D._wrong_said(t.differs[0]), _said(t)


def test_the_same_title_is_no_statement_when_nothing_under_it_is_the_sources(here):
    t = _look(FIN, "Net sales, staff costs and EBITDA of one store", ("table", "EUR m", [["EUR m", "2024", "2025"], ["Net sales", "4.3", "4.6"], ["Staff costs", "0.9", "1.0"], ["EBITDA", "0.4", "0.5"]]))
    _open(t, "4.6", "1.0", "0.5")
