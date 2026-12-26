"""One word and a year name a figure too: "Revenue in 2023 was 6.8 million" over a report whose one sentence about it
says 4.2 (found by testkit/bad_models.py). "Group revenue in 2023" is another figure and stays as it is."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from correctness_cases import one  # noqa: E402
from correctness_play import docx, play, read  # noqa: E402

A = "Revenue in 2023 was 4.2 million EUR."
STAFF = "The company had 57 employees at the end of the year."
ASK = "What was the revenue in 2023, and how many employees were there?"


def D(**files):
    return {n + ".docx": docx(t.split("\n")) for n, t in files.items()}


WRONG = {
    "one-paragraph": (D(report=A + " " + STAFF), ASK, "Revenue in 2023 was 6.8 million EUR, and there were 57 employees."),
    "two-paragraphs": (D(report=A + "\n" + STAFF), ASK, "Revenue in 2023 was 6.8 million EUR, and there were 57 employees."),
    "only-fact": (D(report=A), "What was the revenue in 2023?", "Revenue in 2023 was 6.8 million EUR."),
    "full-number": (D(report="Revenue in 2023 was 4,200,000 EUR. " + STAFF), ASK, "Revenue in 2023 was 6,800,000 EUR."),
}
RIGHT = {
    "sum-together": (D(north=A,south="Revenue in 2023 was 6.2 million EUR."),"What did both branches make in 2023?","Together, revenue in 2023 was 10.4 million EUR."),
    "sum-group": (D(north=A,south="Revenue in 2023 was 6.2 million EUR."),"What is group revenue for 2023?","Group revenue in 2023 was 10.4 million EUR."),
    "sum-across": (D(north=A,south="Revenue in 2023 was 6.2 million EUR."),"What did both branches make in 2023?","Revenue in 2023 was 10.4 million EUR across both branches."),
    "rest-product": (D(report=A+"\nServices brought in 2.9 million EUR."),"What did products bring in?","Product revenue in 2023 was 1.3 million EUR."),
    "per-month": (D(report=A),"What is that a month?","Revenue in 2023 was about 350,000 EUR a month."),
    "converted": (D(report=A),"What is that in dollars at 1.08?","Revenue in 2023 was 4.54 million USD at a rate of 1.08."),
    "persons-own": (D(report=A),"Our competitor made 9.1 million in 2023. How do we compare?","The competitor's revenue in 2023 was 9.1 million EUR, about twice yours."),
    "net": (D(report=A+"\nReturns were 0.3 million EUR."),"What is net revenue?","Net revenue in 2023 was 3.9 million EUR."),
    "employees-avg": (D(report="The company had 57 employees in 2023.\nIt had 51 employees in 2022."),"How many on average?","The average for 2022 and 2023 was 54 employees."),
    "other-year": (D(report=A+"\nRevenue in 2022 was 3.8 million EUR."),"And 2022?","Revenue in 2022 was 3.8 million EUR."),
    "scenario": (D(report=A),"What if prices were 10% higher?","At 10% higher prices, revenue in 2023 would have been 4.62 million EUR."),
    "growth": (D(report=A+"\nRevenue in 2022 was 3.8 million EUR."),"How much did it grow?","Revenue grew by 0.4 million EUR in 2023, or 10.5%."),
}


def _play(case, tmp_path, monkeypatch, fixed=""):
    files, ask, reply = case
    p = play(one({"files": files, "attach": list(files)}, ask, [read(f) for f in files], reply, fixed=fixed, reader=bool(fixed)), tmp_path, monkeypatch, stubborn=True)
    assert not p.errors, p.errors
    return p


@pytest.mark.parametrize("name", WRONG)
def test_a_figure_named_by_one_word_and_a_year_is_checked(name, tmp_path, monkeypatch):
    p = _play(WRONG[name], tmp_path, monkeypatch, fixed=WRONG[name][2].replace("6.8", "4.2").replace("6,800", "4,200"))
    assert "4.2 million" in p.final or "4,200,000" in p.final, p.final


@pytest.mark.parametrize("name", RIGHT)
def test_another_figure_of_the_same_year_is_left_alone(name, tmp_path, monkeypatch):
    p = _play(RIGHT[name], tmp_path, monkeypatch)
    assert p.final.strip() == RIGHT[name][2] and not p.extra, p.final
