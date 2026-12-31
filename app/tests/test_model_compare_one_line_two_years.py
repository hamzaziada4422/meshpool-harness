"""Two years in one line, as reports write them: "X and Y in 2025 and 2024 respectively" is a right page, and an amount in brackets
beside the year it does not belong to is not."""
import pytest

from test_model_compare_years_in_words import NAMES, V, _rows


def _f(n, y):
    return f"{V[n + ' ' + y]:,.0f}"


def test_two_amounts_and_two_years_respectively_are_there():
    text = "In EGP thousand.\n" + "\n".join(f"{n} was {_f(n, '2025')} and {_f(n, '2024')} in 2025 and 2024 respectively." for n in NAMES)
    assert [r["name"] for r in _rows(text) if r["state"] != "right"] == []


@pytest.mark.parametrize("a, b, right", [("2025", "2024", True), ("2024", "2025", False)], ids=["right", "changed places"])
def test_last_year_in_brackets(a, b, right):
    rows = _rows("In EGP thousand.\n" + "\n".join(f"- {n}: {_f(n, a)} (2024: {_f(n, b)})" for n in NAMES))
    passed = [r["name"] for r in rows if r["state"] == "right" and not r["look"]]
    assert len(passed) == 6 if right else not [n for n in passed if n.endswith("2024")], passed


@pytest.mark.parametrize("line, right", [("In 2025 total assets were {a} against {b} in 2024.", True), ("In 2025 total assets were {b} against {a} in 2024.", False),
                                         ("Total assets: {a} (2024: EGP {b})", True), ("Total assets: {a} (FY2024: {b}).", True), ("Total assets: {b} (FY2024: {a}).", False)])
def test_other_ways_to_write_the_two(line, right):
    rows = [r for r in _rows("In EGP thousand.\n" + line.format(a=_f("Total assets", "2025"), b=_f("Total assets", "2024"))) if r["name"].startswith("Total")]
    passed = [r["name"] for r in rows if r["state"] == "right" and not r["look"]]
    assert len(passed) == 2 if right else not passed, rows
