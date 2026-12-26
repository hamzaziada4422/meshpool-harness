"""Figures as people write them, in four languages: engines/forge/quantity.py. It reads units, never what a sentence means."""
from __future__ import annotations

import pytest

from engines.forge.quantity import read, unit


@pytest.mark.parametrize(("text", "kind", "scale", "value"), [
    ("Net debt is $613m", "money", 1e6, 613), ("Revenue of $1.2bn", "money", 1e9, 1.2), ("EUR 24M was paid", "money", 1e6, 24),
    ("une marge de 37,5 %", "%", None, 37.5), ("115 Mio. € Umsatz", "money", 1e6, 115), ("un loyer de 610 €/m²", "money", None, 610),
    ("بلغت ٤٠٠ مليون ريال", "money", 1e6, 400), ("Cover falls to 0.4x", "x", None, 0.4), ("wider by 412 bps", "bp", None, 412),
    ("1,2 million tonnes", "scale", 1e6, 1.2), ("455 stores", "", None, 455), ("12 345 678 clients", "", None, 12345678)])
def test_a_figure_with_its_unit(text, kind, scale, value):
    f, = read(text)
    assert (f.kind, f.scale) == (kind, scale) and value in f.values


@pytest.mark.parametrize(("text", "sign", "bracket"), [("a change of -8%", -1, False), ("a change of +9%", 1, False), ("a loss of (8)", 0, True), ("a gain of 8%", 0, False)])
def test_its_sign(text, sign, bracket):
    f, = read(text)
    assert (f.sign, f.bracket) == (sign, bracket)


def test_a_point_or_a_comma_before_three_digits_can_mean_two_things():
    assert set(read("1.234 Stück")[0].values) == {1.234, 1234} == set(read("1,234 units")[0].values)
    assert read("1.234,5")[0].values == (1234.5,) and read("1,234,567")[0].values == (1234567,)


def test_years_are_not_amounts():
    assert [f.year() for f in read("From 2023 to 2025 it cost $2,025 and 2025 units")] == [True, True, False, True]


@pytest.mark.parametrize(("said", "want"), [("$m", ("money", 1e6)), ("% of loans", ("%", None)), ('"€"#,##0"m"', ("money", 1e6)), ("basis points", ("", None)), ("", ("", None))])
def test_what_a_unit_measures(said, want):
    assert unit(said) == want
