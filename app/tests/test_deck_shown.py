"""The first amount shown in a figure and the precision of its sum check."""
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP / "defaults" / "skills" / "slides"))
from deck import _shown, _sum_fits, _sum_said  # noqa: E402


@pytest.mark.parametrize("text, shown", [
    ("42", (42, 0, 1, False)),
    ("0.00", (0, 2, 1, False)),
    ("-15", (-15, 0, 1, False)),
    ("−8.90", (-8.9, 2, 1, False)),
    ("+15", (15, 0, 1, False)),
    ("(8.90)", (-8.9, 2, 1, False)),
    ("EUR (8.90m)", (-8.9, 2, 1e6, False)),
    ("(8.90m) EUR", (-8.9, 2, 1e6, False)),
    ("EUR -4.5k", (-4.5, 1, 1e3, False)),
    ("-EUR 4.5k", (-4.5, 1, 1e3, False)),
    ("14%", (14, 0, 1, True)),
    ("-2.50%", (-2.5, 2, 1, True)),
    ("(3.1%)", (-3.1, 1, 1, True)),
    ("2.5k", (2.5, 1, 1e3, False)),
    ("8.90m", (8.9, 2, 1e6, False)),
    ("1.20bn", (1.2, 2, 1e9, False)),
    ("EUR 6.70m", (6.7, 2, 1e6, False)),
    ("6.70m EUR", (6.7, 2, 1e6, False)),
    ("8,9 Mio. EUR", (8.9, 1, 1e6, False)),
    ("EUR 1,234.50", (1234.5, 2, 1, False)),
    ("1.234,50 EUR", (1234.5, 2, 1, False)),
    ("1.234 kg", (1.234, 3, 1, False)),
    ("phase 5 300 people", (5, 0, 1, False)),
    ("10-15%", (10, 0, 1, True)),
    ("1.5-2.5m", (1.5, 1, 1e6, False)),
    ("7 to 9", (7, 0, 1, False)),
    ("2027 seats", (2027, 0, 1, False)),
    ("2027 seats and 14% growth", (2027, 0, 1, False)),
    ("2027", (2027, 0, 1, False)),
    ("2027-14%", (2027, 0, 1, True)),
    ("EUR 2027", (2027, 0, 1, False)),
    ("2027 EUR", (2027, 0, 1, False)),
    ("2027%", (2027, 0, 1, True)),
    ("1 2.50", (1, 0, 1, False)),
    ("3.5x", (3.5, 1, 1, False)),
    ("not given", None),
    ("", None),
    (None, None),
])
def test_shown_keeps_existing_readings(text, shown):
    assert _shown(text) == shown


@pytest.mark.parametrize("text", ["phase 2027 14%", "2027: 14:30", "2027 300 seats and 14% growth", "in 2027 2028"])
def test_shown_keeps_the_first_number_when_the_year_reading_is_doubtful(text):
    assert _shown(text) == (2027, 0, 1, False)


@pytest.mark.parametrize("text, shown", [
    ("in 2027 EUR 8.9m", (8.9, 1, 1e6, False)),
    ("in 2027, EUR 8.9m", (8.9, 1, 1e6, False)),
    ("2027, EUR 8.9m", (8.9, 1, 1e6, False)),
    ("2026: 14%", (14, 0, 1, True)),
    ("FY2027 EUR 3.2m", (3.2, 1, 1e6, False)),
    ("in 2027 EUR -8.90m", (-8.9, 2, 1e6, False)),
    ("in 2027 -8.90m", (-8.9, 2, 1e6, False)),
    ("in 2027 EUR -0.0000001", (-0.0000001, 7, 1, False)),
    ("in 2027 (8.90m) EUR", (-8.9, 2, 1e6, False)),
    ("in 2027 300 seats", (300, 0, 1, False)),
    ("in 2027 1 234.50 kg", (1234.5, 2, 1, False)),
])
def test_shown_reads_the_amount_after_a_year(text, shown):
    assert _shown(text) == shown


@pytest.mark.parametrize("space", [" ", "\u202f", "\u00a0"])
@pytest.mark.parametrize("text, shown", [
    ("1{}230 tonnes", (1230, 0, 1, False)),
    ("1{}234.5 kg", (1234.5, 1, 1, False)),
    ("(1{}234,50) EUR", (-1234.5, 2, 1, False)),
    ("1{}234.567 kg", (1234.567, 3, 1, False)),
])
def test_shown_reads_space_grouped_thousands(text, shown, space):
    assert _shown(text.format(space)) == shown


@pytest.mark.parametrize("text, got, fits", [
    ("in 2027 EUR 8.9m", 8.9, True),
    ("in 2027 EUR 8.9m", 9.4, False),
    ("1 230 tonnes", 1230, True),
])
def test_sum_fits_the_shown_amount(text, got, fits):
    assert _sum_fits(text, got) is fits


@pytest.mark.parametrize("text", ["9" * 400, 10**5000], ids=["oversized text", "oversized integer"])
def test_shown_ignores_amounts_outside_float_range(text):
    assert _shown(text) is None


@pytest.mark.parametrize("text, got, said", [
    ("in 2024 EUR 8.9m", 9.4, "in 2024 EUR 9.4m"), ("2024: EUR 8.9m", 9.4, "2024: EUR 9.4m"), ("EUR 8.9m in 2024", 9.4, "EUR 9.4m in 2024"),
    ("EUR 8.9m", 9.4, "EUR 9.4m"), ("8.9m to 9.9m", 9.4, "9.4m to 9.9m"), ("1 200 crates", 1250, "1250 crates"), ("12%", 0.13, "13%"),
])
def test_the_sum_is_said_in_place_of_the_amount_not_of_the_year(text, got, said):
    assert _sum_said(text, got) == said
