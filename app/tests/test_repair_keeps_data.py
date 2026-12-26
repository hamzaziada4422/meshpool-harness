"""A repair of a sentence never changes data: the values of the charts and tables of a file stand as they were, or the file goes back to
what it was (one_review.Kept, figures.data_moved). A reviewer's case: "never fell in four years" came true by drawing 14 for 11."""
import json

import pytest
from test_chart_part import YEARS, plain

from meshpool_harness.one_review import Kept

SALES = "Net sales rose every year"
ASKED = ("- slide 1: \u201cNet sales rose every year\u201d. The chart on slide 1 shows 2022 10, 2023 12, 2024 14, 2025 11. The reader proposes: "
         "\u201cNet sales rose until 2024, then fell to $11m.\u201d")
CHECK = "- Slide 1: the chart gives Net sales 11 for 2025, and the file has 14."


def chart(*v, name="Net sales", labels=YEARS, fmt='"$"0"m"'):
    return [(labels, {name: v}, fmt)]


def repair(path, before, after, asked=ASKED, must=(), request="", source="", facts=None):
    """Was the repair put back?"""
    plain(path, *before)
    if facts:
        path.with_name(path.stem + ".facts.json").write_text(json.dumps([{"id": "F1", "text": facts}]))
        from engines.forge import integrity
        integrity.seal(path)
    keep = Kept([path], lambda p: 0, must, asked=asked, request=request, strict=not must, source=lambda: source)
    plain(path, *after)
    return keep.settle(lambda p: -1) == [path]


GOOD = "Net sales rose until 2024, then fell to $11m"


@pytest.mark.parametrize("after, back", [
    ((GOOD, [], chart(10, 12, 14, 11)), False),
    (("Net sales never fell in four years", [], chart(10, 12, 14, 14)), True),
    ((SALES, [], chart(10, 12, 14, 14)), True), ((SALES, [], chart(10, 12, 14, 16)), True),
    ((SALES, [], chart(10, 11, 12, 14)), True),                                    # the same figures in another order
    ((GOOD, [], chart(10, 12, 14, 11, labels=["2022", "2023", "2025", "2024"])), True),      # two labels changed places
    ((GOOD, [], chart(11, 14, 12, 10, labels=YEARS[::-1])), False),                # drawn from the last year to the first
    ((GOOD, [], chart(10_000, 12_000, 14_000, 11_000, fmt='"$"0"k"')), False),     # the same in thousands
    (("Net sales rose until 2024", [], chart(10, 12, 14, labels=YEARS[:3])), True),          # the year that did not fit is gone
])
def test_a_repair_of_a_title_leaves_the_chart_alone(tmp_path, after, back):
    assert repair(tmp_path / "d.pptx", [(SALES, [], chart(10, 12, 14, 11))], [after]) is back


def test_every_slide_is_compared_with_its_own(tmp_path):
    two = [(SALES, [], chart(10, 12, 14, 11)), ("Margin", [], chart(5, 6, 7, 8, name="Margin"))]
    assert not repair(tmp_path / "d.pptx", two, [two[1], (GOOD, [], two[0][2])])                       # the slides changed places
    assert repair(tmp_path / "d.pptx", two, [(GOOD, [], two[0][2]), ("Margin", [], chart(5, 6, 7, 9, name="Margin"))])


@pytest.mark.parametrize("asked, facts, new, back", [
    ("- slide 1: \u201cNet sales | 10 | 12 | 14 | 11\u201d. Against it, in Model.xlsx: \u201c[P&L] Net sales: 2024 14; 2025 16\u201d.", "Net sales 2024 $14m, 2025 $16m", 16, False),
    ("- slide 1: \u201c2025 11\u201d. Against it, in Model.xlsx: \u201c[P&L] Net sales: 2024 14; 2025 16\u201d.", "Net sales 2024 $14m, 2025 $16m", 16, False),
    ("- slide 1: \u201cNet sales | 10 | 12 | 14 | 11\u201d. It is wrong.", "Net sales 2024 $14m, 2025 $16m", 14, True),     # 14 stands in the file, for 2024
    ("- slide 1: \u201cNet sales | 10 | 12 | 14 | 11\u201d. It is wrong.", "", 16, True),                                       # no file has it
    (ASKED, "Net sales 2024 $14m, 2025 $16m", 16, True),                                                                        # the finding is about the title
])
def test_a_value_changes_only_when_it_is_the_fault_and_a_file_has_the_new_one(tmp_path, asked, facts, new, back):
    assert repair(tmp_path / "d.pptx", [(SALES, [], chart(10, 12, 14, 11))], [(SALES, [], chart(10, 12, 14, new))], asked, source=facts) is back


@pytest.mark.parametrize("new, source, back", [(14, "Net sales 2024 $13m, 2025 $14m", False), (14, "Net sales 2024 $14m, 2025 $11m", True), (12, "", True)])
def test_a_check_changes_no_value_either_without_a_file(tmp_path, new, source, back):
    p = tmp_path / "d.pptx"
    assert repair(p, [(SALES, [], chart(10, 12, 13, 11))], [(SALES, [], chart(10, 12, 13, new))], CHECK, must=[p], source=source) is back


def test_a_check_may_ask_for_another_form_of_the_page(tmp_path):
    p = tmp_path / "d.pptx"
    assert not repair(p, [("Net sales reached $11m", [], chart(9, 11, labels=YEARS[2:]))], [("Net sales reached $11m", ["Up from $9m in 2024"], [])],
                      "- Slide 1: a chart with one bar shows nothing; use a figure instead.", must=[p])


@pytest.mark.parametrize("cell, back", [("24.3", False), ("33.0", True)])
def test_a_table_in_a_memo(tmp_path, cell, back):
    from docx import Document
    p = tmp_path / "m.docx"

    def make(say, last):
        d = Document()
        d.add_paragraph(say)
        t = d.add_table(3, 3)
        for r, row in enumerate([["$m", "2024", "2025"], ["Tower", "20.1", last], ["All buildings", "66.0", "63.0"]]):
            for c, x in enumerate(row):
                t.cell(r, c).text = x
        d.save(p)
    make("Half of the 2025 rent comes from the tower.", "24.3")
    keep = Kept([p], lambda q: 0, asked="- \u201cHalf of the 2025 rent comes from the tower.\u201d. The table shows Tower: 2025 24.3; All buildings: 2025 63.0.", strict=True)
    make("The tower gives 39% of the 2025 rent.", cell)
    assert (keep.settle(lambda q: 0) == [p]) is back


def test_a_row_for_the_reader_that_goes_with_its_sentence_is_no_lost_figure(tmp_path):
    """"The files say" stands under a chart as long as a sentence gives a figure of that line. A repair that takes the figure out is good."""
    from engines.forge import integrity
    from engines.review import together as T
    p = tmp_path / "d.pptx"
    facts = "SME banking: branches 88, towns served 14, relationship managers 412"
    p.with_name("d.facts.json").write_text(json.dumps([{"id": "F1", "text": facts}]))
    plain(p, ("The SME team covers 14 towns", [], chart(10, 12, 14, 11)))
    integrity.seal(p)
    assert "412" in T._digest(T.load(p), 10 ** 6)[0]
    keep = Kept([p], lambda q: 0, asked="- slide 1: \u201cThe SME team covers 14 towns\u201d. It says nothing about the chart.", strict=True)
    plain(p, ("The SME team covers many towns", [], chart(10, 12, 14, 11)))
    assert keep.settle(lambda q: 0) == []
