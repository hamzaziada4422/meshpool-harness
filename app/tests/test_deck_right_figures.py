"""Figures that are right are never called wrong: rounding, signs behind the number, and limits met to the last unit."""
import sys
import time
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP / "defaults" / "skills" / "slides"))
import deck  # noqa: E402
from deck import Deck, _money_without_currency  # noqa: E402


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
    ("1\u2009234.5%", "(2669 - 200) / 200"), ("FY 2026: 0 EUR", "50 - 50"),
    ("125 bps", "1.02515625 ** 0.5 - 1"), ("25 bps", "0.0125 - 0.01"), ("USD 1.21 trillion", "1000000000000 * 1.1 ** 2"), ("USD 1.2tn", "1000000000000 * 1.1 ** 2"),
    ("Phase 2: EUR 20", "5 * 4"), ("Phase 2 EUR 20", "5 * 4"), ("EUR 5.8m: up from EUR 5.1m", "5.1 + 0.7"), ("Dec 2026", "2026-12")])
def test_a_right_figure_is_left_alone(tmp_path, figure):
    assert _notes(tmp_path, figure) == []


@pytest.mark.parametrize("figure", [
    ("EUR 1,200", "1000 + 180"), ("EUR 2.50", "100 + 150"), ("40", "25 + 17"), ("9.4x", "62 / 6.6"), ("EUR 5", "2026-12-31"),
    ("1.250", "1000 + 250"), ("12.500 EUR", "12000 + 500"), ("about EUR 5m", "2 + 2"), ("EUR 40k a year", "20 + 10"), ("5% lower", "-1 / 20"), ("-5%", "1 / 20"),
    ("two thirds", "1 / 3"), ("EUR 1.5 lakh", "100 + 50"), ("Phase 2: EUR 25", "5 * 4"), ("\u0664\u0660", "20 + 9")])
def test_a_figure_that_may_be_right_or_reads_two_ways_is_left_alone(tmp_path, figure):
    assert _notes(tmp_path, figure) == []


@pytest.mark.parametrize("figure, said", [
    (("14%", "(1.125 ** 2) ** 0.5 - 1"), "12.5%"), (("EUR 1,250", "100 + 35"), "135"), (("EUR 1,900m", "1000 + 700"), "1,700"), (("8.90", "8.90 / 2"), "4.45"),
    (("24", "14 + 6"), "20"), (("EUR 8.9 million", "4 + 1"), "5"), (("38.5%", "38 * 1"), "38%"), (("GBP 12.1m", "38.5 * 0.4"), "15.4"), (("11.2x", "62 / 6.6"), "9.393939394")])
def test_a_plain_figure_that_cannot_be_its_sum_is_told(tmp_path, figure, said):
    (what,) = _notes(tmp_path, figure)
    assert what.endswith(f"its sum gives {said} ({figure[1]})")


def test_a_figure_rounded_to_another_last_digit_than_its_sum_gives_is_a_note_with_both(tmp_path):
    """9.3x for 9.39 was left alone, as 2.1x for 2.0497 was in the blind comparison. It may be meant, so it is no fault."""
    (what,) = _notes(tmp_path, ("9.3x", "62 / 6.6"))
    assert "says 9.3x" in what and "which is 9.4x when rounded" in what and what.endswith("on purpose, it is right")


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


@pytest.mark.parametrize("direction, bound, value", [
    ("at least", 50000000, "10000000000 * (1.010025 ** 0.5 - 1)"), ("at most", 200000, "10000000000 * (1.0000400004 ** 0.5 - 1)")])
def test_a_root_that_meets_the_limit_keeps_it(tmp_path, direction, bound, value):
    test_a_choice_that_just_meets_the_limit_keeps_it(tmp_path, direction, bound, value)


@pytest.mark.parametrize("value", ["100000000 * 1.1 + 1", 110000001])
def test_a_little_more_still_breaks_it(tmp_path, value):
    assert len(_limit(tmp_path, "at most", 110000000, value, 1)[0]) == 1


def test_a_number_that_reads_two_ways_is_asked_about_and_no_fault(tmp_path):
    faults, notes = _limit(tmp_path, "at least", 1200, "1.250", 1300)
    assert faults == [] and any("Cannot work out the value" in w and "1250 or 1.25" in w for w in notes)
    assert len(_limit(tmp_path, "at least", 1200, "1.25", 1300)[0]) == 1
    faults, notes = _limit(tmp_path, "at most", 0, "(1250)", -1000)
    assert faults == [] and any("Cannot work out the value" in w and "-1250" in w for w in notes)


def test_a_larger_table_does_not_make_the_words_beside_it_too_short(tmp_path):
    d = Deck()
    p = d.page("Three regions carry the growth", source="Ledger")
    left, right = p.body.cols(2, 1)
    p.table(left, [("Region", "Sales"), *((f"Region {i}", str(20 + i)) for i in range(6))])
    p.bullets(right, "North grew.", "South held.", "West fell.")
    q = d.page("All regions in one table", source="Ledger")
    q.table(q.body, [("Region", "Sales"), *((f"Region {i}", str(20 + i)) for i in range(13))])
    assert [w for n, w in d.save(tmp_path / "deck.pptx") if n == 1] == []


def test_people_counted_with_a_word_between_are_no_money():
    def first(words):
        d = Deck()
        p = d.page("The app grows in every market", source="Ledger")
        p.bullets(p.body, *[f"{n}k {words} in {c}" for n, c in ((140, "Canada"), (220, "Germany"), (90, "Spain"), (75, "Italy"), (60, "Chile"))])
        return _money_without_currency(d.pages)
    assert first("active users") is None and first("newly signed members") is None
    assert first("rent") == 1 and first("rent for the staff") == 1


@pytest.mark.parametrize("total, bound", [("30000000000 * 1.44 ** 0.5 - 36000000000", 0), ("8 ** (1 / 3) - 2", 0), ("100000000000 * 1.0201 ** 0.5 - 100000000000", 1000000000)])
def test_a_root_that_comes_out_even_is_exact(total, bound):
    assert deck._safe_sum(total) == bound


@pytest.mark.parametrize("amount", [10 ** 6, 10 ** 8, 10 ** 10, 10 ** 12])
@pytest.mark.parametrize("parts", [2, 4, 12, 52, 365])
@pytest.mark.parametrize("rate", ["1.05", "1.075", "1.12"])
def test_a_yearly_rate_taken_apart_and_put_together_is_the_same_rate(amount, parts, rate):
    left = deck._safe_sum(f"{amount} * ({rate} ** (1 / {parts})) ** {parts} - {amount} * {rate}")
    assert abs(left) < 1e-9 and not deck._breaks_limit(left, "at most", 0)


@pytest.mark.parametrize("how", ["10 ** 999.5", "0 ** (-0.5)", "(-8) ** (1 / 3)", "9 ** 9 ** 9.5"])
def test_a_root_or_power_without_a_usable_value_is_none(how):
    assert deck._safe_sum(how) is None


@pytest.mark.parametrize("how", [
    "100 + 10000 * (1 - 3 * (1 / 9) ** 0.5) ** (1 / 12)", "100 + (3 * (1 / 9) ** 0.5 - 1) ** 0.5", "100 + 10000 * (2 - (2 ** 0.5) ** 2) ** (1 / 12)",
    "100 + 10000 * (1000000 * 1.05 - 1000000 * (1.05 ** (1 / 12)) ** 12) ** (1 / 4)"])
def test_the_root_of_what_a_root_left_over_is_nothing(how):
    assert deck._safe_sum(how) == 100


@pytest.mark.parametrize("how, value", [
    ("(0.02 * 0.018 * 0.021 * 0.019 * 0.02 * 0.022 * 0.018 * 0.02 * 0.019 * 0.021 * 0.02 * 0.018) ** (1 / 12)", 0.0196272),
    ("((1 / 50) ** 12) ** (1 / 12)", 0.02), ("(0.02 ** 52) ** (1 / 52)", 0.02), ("100 * (0.01 ** 40) ** 0", 100), ("20000000.01 - 20000000", 0.01)])
def test_the_mean_of_many_small_rates_is_not_nothing(how, value):
    assert deck._safe_sum(how) == pytest.approx(value, rel=1e-5)


def test_a_root_that_does_not_come_out_even_still_works():
    assert abs(deck._safe_sum("2 ** 0.5") - 2 ** 0.5) < 1e-15 and deck._safe_sum("(-8) ** 0.5") is None


def test_a_limit_full_of_spaces_is_read_at_once():
    start = time.perf_counter()
    assert deck._limit_number("(" + " " * 40000) is None
    assert time.perf_counter() - start < 0.5


@pytest.mark.parametrize("text", ["2026-11-30", "30/11/2026", "11/30/26", "2026-11", "11/2026", "12-15", "1940-1610", "2026-11-30 + 14", "11/15/26 + 7",
                                  "2026-11 + 2", "11/2026 + 2", "2 * 12-15", "=2026-11-30", "2026\u201311\u201330", "25/4"])
def test_signs_tight_between_digits_are_no_sum_for_a_limit(text):
    """They may be a date, a range or a sum. What is not sure is asked about."""
    assert deck._limit_number(text) is None


@pytest.mark.parametrize("kept, bound", [("2026-11-30", "2026-12-31"), ("30/11/2026", "31/12/2026"), ("11/15/26 + 7", "11/30/26 + 7")])
def test_a_date_as_a_limit_is_asked_about_and_never_called_broken(tmp_path, kept, bound):
    faults, notes = _limit(tmp_path, "at most", bound, kept, bound)
    assert faults == []
    assert any("Cannot work out the limit" in n for n in notes) and any('the value for "Nord"' in n for n in notes)


@pytest.mark.parametrize("text, value", [("2.1 - 0.4", 1.7), ("81 / 3", 27), ("1.05 ** (1 / 12)", 1.05 ** (1 / 12)), ("= 30 - 12", 18), ("-1250", -1250),
                                         ("25+15", 40), ("3*-2", -6), ("1e-3", 0.001), ("100 * 45 / 2000", 2.25), ("2000 - 12 - 30", 1958)])
def test_a_sum_as_a_limit_is_still_worked_out(text, value):
    assert deck._limit_number(text) == pytest.approx(value)
