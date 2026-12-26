"""The files of one piece of work read against each other: their figures go through the figure book, one check in place of two weak ones."""
import sys
from pathlib import Path

from docx import Document

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engines.review import together as T  # noqa: E402
from meshpool_harness import xl_values  # noqa: E402
from tests.test_figure_book_wired_0055 import model  # noqa: E402


def files(tmp_path, *paras, table=None):
    book = model(tmp_path / "Model.xlsx")
    xl_values.fill(book)
    d = Document()
    d.add_heading("Lend, with a rent reserve", 1)
    for t in paras:
        d.add_paragraph(t)
    if table:
        t = d.add_table(len(table), len(table[0]))
        for i, r in enumerate(table):
            for j, c in enumerate(r):
                t.cell(i, j).text = c
    d.save(tmp_path / "Memo.docx")
    return [book, tmp_path / "Memo.docx"]


def told(tmp_path, *a, **k):
    return [(f["rule"], f["said"], f["should"]) for v in T.check(files(tmp_path, *a, **k)).values() for f in v if f["rule"] in ("together:figure", "together:case", "together:assumed")]


def test_a_right_memo_is_left_alone(tmp_path):
    assert told(tmp_path, "The $150m loan pays 8% interest, $12.0m a year. DSCR is 1.31x in the base case and 0.92x if rents fall 30%.",
                table=[["Measure", "Base", "Rents fall 30%"], ["Debt service, $m", "18.0", "18.0"], ["DSCR", "1.31x", "0.92x"]]) == []


def test_a_figure_in_a_sentence_is_held_to_the_model_too(tmp_path):
    got = told(tmp_path, "DSCR is 1.45x in the base case.")
    assert [(r, s) for r, s, _ in got] == [("together:figure", "1.45x")] and "1.31x" in got[0][2]


def test_a_figure_beside_another_case(tmp_path):
    got = told(tmp_path, "If rents fall 30%, DSCR is still 1.31x.")
    assert [(r, s) for r, s, _ in got] == [("together:case", "1.31x")] and "0.92x" in got[0][2]


def test_an_assumption_told_as_a_fact(tmp_path):
    assert ("together:assumed", "$23.6m") in [(r, s) for r, s, _ in told(tmp_path, "Cash flow for debt service is $23.6m.")]
    assert told(tmp_path, "We assume cash flow for debt service of $23.6m.") == []
