"""Two years that changed places, written in ways other than two years over two columns: a sentence that says from and to, heads like
Dec-25. A model that does this has the page wrong and gets full marks; the right page next to each stays right."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "testkit"))
import model_compare as MC  # noqa: E402

KEY = json.loads((ROOT / "testkit" / "finance_cases" / "credit-arabic-spread" / "key.json").read_text(encoding="utf-8"))
V = {f["name"]: f["value"] for f in KEY["figures"]}
NAMES = ("Total assets", "Net profit", "EBITDA")
PAGES = {
    "from and to": lambda a, b: "In EGP thousand. " + " ".join(f"{n} went from {V[n + ' ' + b]:,.0f} in 2024 to {V[n + ' ' + a]:,.0f} in 2025." for n in NAMES),
    "heads with a month": lambda a, b: "| EGP thousand | Dec-25 | Dec-24 |\n|---|---|---|\n" + "\n".join(f"| {n} | {V[n + ' ' + a]:,.0f} | {V[n + ' ' + b]:,.0f} |" for n in NAMES),
    "a year a row": lambda a, b: "| EGP thousand | " + " | ".join(NAMES) + " |\n|---|---|---|---|\n" + "\n".join(
        f"| {y} | " + " | ".join(f"{V[n + ' ' + of]:,.0f}" for n in NAMES) + " |" for y, of in (("2025", a), ("2024", b))),
}


def _rows(text):
    return [r for r in MC.figures(text, KEY) if r["name"] in {f"{n} {y}" for n in NAMES for y in (2025, 2024)}]


@pytest.mark.parametrize("page", PAGES)
def test_the_right_page_is_right(page):
    assert [r["state"] for r in _rows(PAGES[page]("2025", "2024"))] == ["right"] * 6


@pytest.mark.parametrize("page", PAGES)
def test_the_years_changed_places(page):
    passed_over = [r["name"] for r in _rows(PAGES[page]("2024", "2025")) if r["state"] == "right" and not r["look"]]
    assert not passed_over, passed_over


UNSAID = {"this year and last year": "| EGP thousand | This year | Last year |", "heads without a year": "| EGP thousand | A | B |", "no word at all": "| EGP thousand | | |"}


@pytest.mark.parametrize("head", UNSAID)
@pytest.mark.parametrize("a, b", [("2025", "2024"), ("2024", "2025")])
def test_a_page_that_does_not_say_its_years_is_one_to_look_at(head, a, b):
    text = UNSAID[head] + "\n|---|---|---|\n" + "\n".join(f"| {n} | {V[n + ' ' + a]:,.0f} | {V[n + ' ' + b]:,.0f} |" for n in NAMES)
    assert all(r["state"] == "right" and r["look"] for r in _rows(text)), _rows(text)


def test_two_years_and_two_amounts_that_no_word_ties_together_are_to_be_looked_at():
    text = "In EGP thousand, between 2024 and 2025 " + ", ".join(f"{n} moved {V[n + ' 2025']:,.0f} against {V[n + ' 2024']:,.0f}" for n in NAMES[:1]) + "."
    rows = [r for r in _rows(text) if r["name"].startswith("Total assets")]
    assert all(r["state"] == "right" and r["look"] for r in rows), rows


@pytest.mark.parametrize("text, year", [("By Dec 25 we need it", set()), ("Dec-25", {"2025"}), ("31/12/24", {"2024"}), ("Dec'24", {"2024"}), ("a decision in Dec 25 stores", set())])
def test_a_day_is_not_read_as_a_year(text, year):
    assert MC._years(MC._full_years(text)) == year
