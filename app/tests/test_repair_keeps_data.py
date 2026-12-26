"""A repair of a sentence never changes data: the values of the charts and tables of a file stand as they were, or the file goes back to
what it was (one_review.Kept, figures.data_moved). A reviewer's case: "never fell in four years" came true by drawing 14 for 11."""
import json

import pytest
from test_chart_part import YEARS, plain

from meshpool_harness.one_review import Kept

SALES = "Net sales rose every year"
ASKED = ("- slide 1: \u201cNet sales rose every year\u201d. The chart on slide 1 shows 2022: $10m, 2023: $12m, 2024: $14m, 2025: $11m. The reader proposes: "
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


# ---- a file saved under a new name
def renamed(tmp_path, *after, asked=ASKED, other=None, before=None):
    """The deck is gone and `after` are the new ones. (what was put back, what the person is told)"""
    old = tmp_path / "d.pptx"
    plain(old, *(before or [(SALES, ["In 2024 they reached $14m"], chart(10, 12, 14, 11))]))
    was = old.read_bytes()
    keep = Kept([old], lambda p: 0, asked=asked, strict=True)
    old.unlink()
    new = [tmp_path / f"{n}.pptx" for n in ("Net sales", "Zebra")[:len(after)]]
    for p, slides in zip(new, after):
        plain(p, *slides)
    if other:
        other(tmp_path / "Notes.docx")
        new.append(tmp_path / "Notes.docx")
    return [p.name for p in keep.settle(lambda p: 0, new)], keep.unsure, {p.name for p in tmp_path.glob("*.*") if p.read_bytes() == was}


OK = [(GOOD, ["In 2024 they reached $14m"], chart(10, 12, 14, 11))]
BAD = [(SALES, ["In 2024 they reached $14m"], chart(10, 12, 14, 14))]


def test_a_repair_under_a_new_name_is_held_to_the_same(tmp_path):
    assert renamed(tmp_path, OK) == ([], [], set())
    assert not (tmp_path / "d.pptx").exists()


def test_a_changed_value_under_a_new_name_is_put_back_there(tmp_path):
    assert renamed(tmp_path, BAD) == (["Net sales.pptx"], [], {"Net sales.pptx"})       # the reply speaks of the new name
    assert not (tmp_path / "d.pptx").exists()


def test_when_two_files_could_be_it_the_person_is_told(tmp_path):
    from meshpool_harness.office_finish import renamed_note
    back, told, _ = renamed(tmp_path, OK, BAD)
    assert back == [] and told == [{"file": "d.pptx", "now": ["Net sales.pptx", "Zebra.pptx"], "what": ["net sales 2025: 11 became 14"]}]
    assert "11 became 14" in renamed_note(told) and "Zebra.pptx" in renamed_note(told, "ar") and renamed_note([]) == ""


def test_two_files_that_hold_the_same_values_are_nothing_to_tell(tmp_path):
    assert renamed(tmp_path, OK, OK)[:2] == ([], [])


def test_a_file_of_something_else_does_not_take_the_place_of_one_that_is_gone(tmp_path):
    other = [("Staff costs by region", ["Wages went up in the north"], [(["North", "South"], {"Wages": (3, 4)}, "0")])]
    assert renamed(tmp_path, other) == (["d.pptx"], [], {"d.pptx"})


def test_a_deck_that_became_a_document_is_left(tmp_path):
    def memo(p):
        from docx import Document
        d = Document()
        d.add_paragraph("Net sales rose every year until 2024. In 2024 they reached $14m, then fell to $11m.")
        d.save(p)
    assert renamed(tmp_path, other=memo) == ([], [], set())


# ---- what the engine works out itself
@pytest.mark.parametrize("name, back", [("ov_ValueLabelOwn", False), ("ov_CagrLabel", False), ("ov_ValueLabel", True), ("TextBox 9", True)])
def test_a_line_that_the_engine_worked_out_may_go_and_one_that_was_given_may_not(tmp_path, name, back):
    from pptx import Presentation
    from pptx.util import Inches
    p = tmp_path / "d.pptx"
    plain(p, (SALES, [], chart(10, 12, 14, 11)))
    d = Presentation(p)
    box = d.slides[0].shapes.add_textbox(Inches(1), Inches(1), Inches(3), Inches(.4))
    box.name, box.text_frame.text = name, "Average of the others 13.5"
    d.save(p)
    keep = Kept([p], lambda q: 0, asked=ASKED, strict=True)
    plain(p, (GOOD, [], chart(10, 12, 14, 11)))
    assert (keep.settle(lambda q: 0) == [p]) is back


def test_a_share_is_worked_out_in_its_own_row():
    """The impaired loans of 18, 9 and 13 stood beside the row of all loans: 45% of 40 was taken for a figure that nobody can work out."""
    from engines.review import figures as F
    said = "The chart on slide 1 shows All loans Small business: $310m, Corporate: $480m, Consumer: $210m; Impaired loans Small business: $18m, Corporate: $9m, Consumer: $13m."
    follows = lambda t: F.worked_out(F.numbers(t)[0], said)      # noqa: E731
    assert follows("45%") and follows("$40m") and follows("31%") and not follows("$77m")
    said = "Alder: 9.4%, Birch: 8.6%, Marlowe: 8.1%, Cedar: 7.2%, Dogwood: 6.0%"
    assert follows("7.8%") and not follows("7.1%")          # the average of the four others than Marlowe
