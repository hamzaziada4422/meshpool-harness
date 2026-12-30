"""The kinds of fault that whole decks showed in the check of the figures (defaults/skills/slides/deck.py): right figures that
were called wrong, and wrong ones that got through. The decks are in deck_trace_cases.py; testkit/deck_trace_bench.py measures
all of them. Each kind stands here with other sentences than the one it was found in, and with right ones that must stay silent."""
import os

import deck_trace_cases as K
import pytest
from trace_fixture import write_files

import deck as D


@pytest.fixture()
def here(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _trace(files, say=(), title="How the year went", tables=(), sheets=None):
    """The trace of one slide by hand: its title, lines of words, and tables as (what stands over it, rows)."""
    parts = [("table", head, rows) for head, rows in tables] + ([("words", list(say))] if say else [])
    c = K.Case("one", "", "", {}, [(title, parts)], made="plain", source="Files of the person")
    K.write_files(os.getcwd(), files) if any(not isinstance(b, (str, tuple)) for b in files.values()) else write_files(os.getcwd(), files)
    path = K.make(c, os.getcwd())
    from pptx import Presentation
    with D._books_open():
        return D._trace(Presentation(str(path)), [D._Source(n, n) for n in files], ())


def _wrong(t):
    return [D._wrong_said(x) for x in t.wrong]


def _states(t):
    return {x.item.shown: x.state for x in t.found}


# ------------------------------------------------------------------------------- right figures that were called wrong
@pytest.mark.parametrize("source,say", [
    ("40 volunteers, 31 of them are over 65\n", "31 of the 40 volunteers are over 65"),
    ("120 patients took part, 48 of them women\n", "48 of the 120 patients were women, most of them aged 70"),
    ("Residents: 18,420, of them 3,130 pensioners\n", "3,130 of 18,420 residents are pensioners, people over 65 who live at home"),
    ("We asked 600 members; 210 answered\n", "210 of 600 members answered, more of those under 30"),
])
def test_an_age_is_no_figure_to_look_up(here, source, say):
    """"Over 65" was held against the 40 volunteers of the source."""
    t = _trace({"n.md": source}, [say])
    assert not t.wrong, _wrong(t)
    assert not {"65", "70", "30"} & set(_states(t))


@pytest.mark.parametrize("rows,say", [
    ("Fuel (USD per tonne),842,768", "Fuel: USD 768 per tonne, 9% less than in 2024"),
    ("Orders (thousand),412,455", "Orders: 455 thousand, 10% more than in 2024"),
    ("Net debt (EUR m),31.5,28.2", "Net debt is EUR 28.2m, down from EUR 31.5m in 2024"),
    ("Price per ton (EUR),310,295", "Price per ton of EUR 295, compared with EUR 310 in 2024"),
])
def test_a_year_after_than_is_not_the_year_of_the_figure_before_it(here, rows, say):
    t = _trace({"traffic.csv": f"Metric,2024,2025\n{rows}\n"}, [say])
    assert not t.wrong, _wrong(t)


@pytest.mark.parametrize("name,sign,last,wrong", [("Debt paid down", "+", 323, False), ("Loan written down", "+", 323, False), ("Debt paid down", "+", 219, True), ("Prices down", "-", 219, False)])
def test_the_sign_of_a_step_counts_for_more_than_its_name(here, name, sign, last, wrong):
    """"Debt paid down, +52" lifts the value of the equity. It was taken off, and the right total was called wrong."""
    from trace_fixture import Deck, saved
    d = Deck()
    p = d.page("The value of the equity grows", source="Deal model")
    p.bridge(p.body, [("Entry", 114.0), ("Profit", 137.0), ("Multiple", 20.0), (name, 52.0 if sign == "+" else -52.0), ("Exit", last)], title="Equity value, EUR m")
    saved(d, "b.pptx")
    assert bool(d._trace.wrong) is wrong, _wrong(d._trace)
