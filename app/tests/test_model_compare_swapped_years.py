"""The comparison of models counts a figure as right when the number stands anywhere near some of its words. Two years that
changed places in a table are the classic wrong page, and both numbers do stand there."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "testkit"))
import model_compare as MC  # noqa: E402

KEY = json.loads((ROOT / "testkit" / "finance_cases" / "credit-arabic-spread" / "key.json").read_text(encoding="utf-8"))
NAMES = ("Total assets", "Net profit", "EBITDA")


def _states(text):
    return {r["name"]: r["state"] for r in MC.figures(text, KEY) if r["name"] in {f"{n} {y}" for n in NAMES for y in (2025, 2024)}}


def _table(a, b):
    v = {f["name"]: f["value"] for f in KEY["figures"]}
    return f"| EGP thousand | {a} | {b} |\n|---|---|---|\n" + "\n".join(f"| {n} | {v[n + ' 2025']:,.0f} | {v[n + ' 2024']:,.0f} |" for n in NAMES)


def test_a_right_table_is_right():
    assert set(_states(_table(2025, 2024)).values()) == {"right"}


@pytest.mark.parametrize("text", [_table(2024, 2025), "Total assets 2025: 892,940\nTotal assets 2024: 1,073,195\nNet profit 2025: 43,100\nNet profit 2024: 33,100\n"
                                  "EBITDA 2025: 140,325\nEBITDA 2024: 150,390"], ids=["a table", "lines"])
def test_two_years_that_changed_places_are_not_right(text):
    got = _states(text)
    assert len(got) == 6 and "right" not in got.values(), got


@pytest.mark.parametrize("line", ["Total assets 2025: EGP 1,073,195 million", "Total assets 2025: EGP 1,073,195"], ids=["a thousand times too much", "a thousand times too little"])
def test_a_figure_in_the_wrong_unit_is_not_right(line):
    assert _states(line)["Total assets 2025"] != "right"


def test_dates_and_fiscal_years_in_the_heads_count_as_years():
    v = {f["name"]: f["value"] for f in KEY["figures"]}
    rows = "".join(f"| {n} | {v[n + ' 2025']:,.0f} | {v[n + ' 2024']:,.0f} |\n" for n in NAMES)
    for right, wrong in (("31/12/2025 | 31/12/2024", "31/12/2024 | 31/12/2025"), ("FY25 | FY24", "FY24 | FY25"), ("2025 | 2024", "2024 | 2025")):
        table = "| EGP thousand | {} |\n|---|---|---|\n" + rows
        assert set(_states(table.format(right)).values()) == {"right"}, right
        assert "right" not in _states(table.format(wrong)).values(), wrong


@pytest.mark.parametrize("line", ["Total assets rose from EGP 892,940 thousand to EGP 1,073,195 thousand in 2025.",
                                  "Total assets 2025: 1,073,195 (EGP thousand). Total assets 2024: 892,940.",
                                  "In EGP thousand, total assets were 1,073,195 at the end of 2025 against 892,940 a year before.",
                                  "Total assets 2025: EGP 1,073 million. Total assets 2024: EGP 893 million."])
def test_right_sentences_with_both_years_stay_right(line):
    got = _states(line)
    assert (got["Total assets 2025"], got["Total assets 2024"]) == ("right", "right"), got


def test_a_number_without_any_unit_is_one_to_look_at():
    row = next(r for r in MC.figures("Total assets 2025: 1,073,195", KEY) if r["name"] == "Total assets 2025")
    assert row["look"] == ["Total assets 2025: 1,073,195"]
    row = next(r for r in MC.figures("Total assets 2025: EGP 1,073,195", KEY) if r["name"] == "Total assets 2025")
    assert (row["state"], row["look"]) == ("missing", ["Total assets 2025: EGP 1,073,195"])
