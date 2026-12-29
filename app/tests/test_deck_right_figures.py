"""Figures that are right are never called wrong: rounding, signs behind the number, and limits met to the last unit."""
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP / "defaults" / "skills" / "slides"))
from deck import Deck  # noqa: E402


def _notes(tmp_path, figure):
    d = Deck()
    d.figures({"it": figure})
    d.page("The page says what it shows", source="Ledger").text(d.pages[0].body, "Words.")
    d.save(tmp_path / "deck.pptx")
    return [what for _, what in d.notes if "its sum gives" in what]


@pytest.mark.parametrize("figure", [
    ("13%", "(1.125 ** 2) ** 0.5 - 1"), ("12%", "(1.125 ** 2) ** 0.5 - 1"), ("13%", "1 / 8"), ("EUR 3", "5 / 2"), ("EUR 2", "5 / 2"),
    ("4,535.15- EUR", "-5000 / 1.05 ** 2"), ("EUR 4,535.15-", "-5000 / 1.05 ** 2"), ("\u0664\u066c\u0665\u0663\u0665\u066b\u0661\u0665\u2212", "-5000 / 1.05 ** 2"),
    ("-4,535.15 EUR", "-5000 / 1.05 ** 2"), ("(4,535.15) EUR", "-5000 / 1.05 ** 2"), ("CHF 1\u2019900.00", "1000 + 900"), ("(1.250,00) Euro", "1000 - 2250"),
    ("\u0661\u066c\u0662\u0665\u0660\u066b\u0660\u0660\u2212 \u0631\u064a\u0627\u0644", "1000 - 2250"), ("2025 (59% of plan)", "1900 + 125"), ("EUR 1 250,00", "1000 + 250"),
    ("12.5% of sales", "1 / 8"), ("1.250.000 EUR", "2500000 / 2"), ("12,50,000", "2500000 / 2"), ("FY 2026: 28", "55 / 2"), ("\u201372 \u0631\u064a\u0627\u0644", "-144 / 2"),
    ("Q3 2026 568\u202f761,28", "568000 + 761.28"), ("(68) in 2026", "-136 / 2"),
    ("1\u2009234.5%", "(2669 - 200) / 200"), ("FY 2026: 0 EUR", "50 - 50")])
def test_a_right_figure_is_left_alone(tmp_path, figure):
    assert _notes(tmp_path, figure) == []


@pytest.mark.parametrize("figure, said", [
    (("14%", "(1.125 ** 2) ** 0.5 - 1"), "12%"), (("11%", "1 / 8"), "12%"), (("4,600.00- EUR", "-5000 / 1.05 ** 2"), "-4535.15"),
    (("\u0664\u066c\u0666\u0660\u0660\u066b\u0660\u0660\u2212", "-5000 / 1.05 ** 2"), "-4535.15"), (("4,535.15 EUR", "-5000 / 1.05 ** 2"), "-4535.15 EUR"),
    (("CHF 1\u2019800.00", "1000 + 900"), "CHF 1900.00"), (("(1,300) EUR", "1000 - 2250"), "-1250"), (("2024 (59% of plan)", "1900 + 125"), "2025"), (("EUR 1,250", "100 + 25"), "EUR 125"),
    (("EUR 1,900", "1000 + 800"), "EUR 1800"), (("Q3 2026: EUR 45", "60 / 2"), "30"),
    (("-1,250", "1000 + 250"), "1250"), (("8.90", "8.90 / 10"), "0.89"), (("EUR 47 (budget EUR 40)", "20 + 20"), "40")])
def test_a_wrong_one_is_told_with_the_right_one_in_its_place(tmp_path, figure, said):
    (what,) = _notes(tmp_path, figure)
    assert what.endswith(f"its sum gives {said}")


def _limit(tmp_path, direction, bound, first, second):
    d = Deck()
    d.options("Nord", "Sued")
    d.limits([("Cost", direction, bound, {"Nord": first, "Sued": second})])
    d.page("Nord is what we advise here", source="Ledger").text(d.pages[0].body, "Words.")
    return [w for _, w in d.save(tmp_path / "deck.pptx") if "breaks a limit" in w], [w for _, w in d.notes]


@pytest.mark.parametrize("direction, bound, value", [
    ("at most", 110000000, "100000000 * 1.1"), ("at most", 0.01, "20000000.01 - 20000000"), ("at most", 12500.05, "50000012500.05 - 50000000000"),
    ("at least", "0.1 + 0.2", 0.3), ("at least", "3 * 1100000.1", 3300000.3), ("at most", 0.3, "0.1 + 0.2"), ("at most", 1.1e12, "1e12 * 1.1".replace("1e12", "1000000000000"))])
def test_a_choice_that_just_meets_the_limit_keeps_it(tmp_path, direction, bound, value):
    assert _limit(tmp_path, direction, bound, value, value)[0] == []


@pytest.mark.parametrize("value", ["100000000 * 1.1 + 0.01", 110000001])
def test_a_little_more_still_breaks_it(tmp_path, value):
    assert len(_limit(tmp_path, "at most", 110000000, value, 1)[0]) == 1


def test_a_number_that_reads_two_ways_is_asked_about_and_no_fault(tmp_path):
    faults, notes = _limit(tmp_path, "at least", 1200, "1.250", 1300)
    assert faults == [] and any("Cannot work out the value" in w and "1250 or 1.25" in w for w in notes)
    assert len(_limit(tmp_path, "at least", 1200, "1.25", 1300)[0]) == 1
    faults, notes = _limit(tmp_path, "at most", 0, "(1250)", -1000)
    assert faults == [] and any("Cannot work out the value" in w and "-1250" in w for w in notes)


NAMES = ("Folded frame", "Raised tray", "Flat shell")


def _swaps(*pages):
    d = Deck()
    for title, values in pages:
        p = d.page(title, source="Ledger")
        p.table(p.body, [("Option", "Profit"), *zip(NAMES, values)])
    return [n for n, w in d._reader_advice() if "may be swapped" in w]


ONE, TWO = ("EUR 83", "EUR 147", "EUR 256"), ("EUR 147", "EUR 83", "EUR 256")


@pytest.mark.parametrize("a, b", [
    ("Profit in Q1", "Profit in Q2"), ("Gewinn im 1. Quartal", "Gewinn im 2. Quartal"), ("Profit in the first half", "Profit in the second half"),
    ("\u0627\u0644\u0631\u0628\u062d \u0641\u064a \u0627\u0644\u0631\u0628\u0639 \u0627\u0644\u0623\u0648\u0644", "\u0627\u0644\u0631\u0628\u062d \u0641\u064a \u0627\u0644\u0631\u0628\u0639 \u0627\u0644\u062b\u0627\u0646\u064a")])
def test_two_parts_of_a_year_are_no_swap(a, b):
    assert _swaps((a, ONE), (b, TWO)) == [] and _swaps((a, ONE), (a, TWO)) == [2]


def test_a_year_and_a_quarter_are_no_swap():
    assert _swaps(("Profit by option", ONE), ("Profit in Q1", TWO)) == []


def test_the_slide_that_has_it_right_again_is_not_blamed():
    assert _swaps(("Profit by option", ONE), ("Profit by option", TWO), ("Profit by option", ONE)) == [2]


def test_a_larger_table_does_not_make_the_words_beside_it_too_short(tmp_path):
    d = Deck()
    p = d.page("Three regions carry the growth", source="Ledger")
    left, right = p.body.cols(2, 1)
    p.table(left, [("Region", "Sales"), *((f"Region {i}", str(20 + i)) for i in range(6))])
    p.bullets(right, "North grew.", "South held.", "West fell.")
    q = d.page("All regions in one table", source="Ledger")
    q.table(q.body, [("Region", "Sales"), *((f"Region {i}", str(20 + i)) for i in range(13))])
    assert [w for n, w in d.save(tmp_path / "deck.pptx") if n == 1] == []


def test_one_more_than_a_trillion_breaks_it(tmp_path):
    assert len(_limit(tmp_path, "at most", 1000000000000, 1000000000001, 1)[0]) == 1
    assert len(_limit(tmp_path, "at most", 1e12, 1000000000001, 1)[0]) == 1
    assert len(_limit(tmp_path, "at most", "9007199254740992", "9007199254740992 + 1", 1)[0]) == 1
