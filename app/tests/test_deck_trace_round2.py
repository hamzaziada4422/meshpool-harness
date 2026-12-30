"""The second review's findings on the trace of a deck, each with other inputs of the same kind. Every company is invented. No model, no network."""
from __future__ import annotations

import deck_trace_cases as K
import pytest
from test_deck_trace_breaker import D, _by_hand, _pages, _raised, _trace, _wrong, here  # noqa: F401 - here is a fixture

FIN = {"p.csv": "EUR m,2024,2025\nRevenue,231.0,247.7\nEBITDA,41.2,44.6\n"}


# ------------------------------------------------------------------------------- what is read
def _line(slide, *parts):
    from pptx.util import Inches
    _raised(slide.shapes.add_textbox(Inches(1), Inches(2), Inches(8), Inches(.6)).text_frame.paragraphs[0], *parts)


@pytest.mark.parametrize("mark", ["1", "12", "*", "a", "1,2", "(3)", "†"])
def test_a_raised_mark_neither_hides_a_figure_nor_joins_it(here, mark):
    t = _by_hand(FIN, lambda s: _line(s, ("Revenue rose to EUR 247.7m", 0), (mark, 1), (" in 2025", 0)))
    assert t.total == 1 and len(t.traced) == 1, [(x.item.shown, x.state) for x in t.found]
    t = _by_hand(FIN, lambda s: _line(s, ("Revenue rose to EUR 274.7m", 0), (mark, 1), (" in 2025", 0)))
    assert t.total == 1 and not t.traced


@pytest.mark.parametrize("typed", ["¹", "²", "¹²"])
def test_a_mark_typed_as_a_small_digit(here, typed):
    t = _trace(FIN, ("table", "Key figures, EUR m", [["EUR m", "2024", f"2025{typed}"], [f"Revenue{typed}", "231.0", f"247.7{typed}"], ["EBITDA", "41.2", "44.6"]]))
    assert len(t.traced) == t.total == 4, [(x.item.shown, x.state, x.why) for x in t.found]


def test_a_raised_mark_in_a_table_cell_and_over_a_year(here):
    from pptx.util import Inches

    def build(slide):
        table = slide.shapes.add_table(3, 3, Inches(1), Inches(2), Inches(8), Inches(2)).table
        for i, row in enumerate([["EUR m", "2024", "2025"], ["Revenue", "231.0", "247.7"], ["EBITDA", "41.2", "44.6"]]):
            for j, text in enumerate(row):
                _raised(table.cell(i, j).text_frame.paragraphs[0], (text, 0), *([("1", 1)] if text in ("2025", "247.7", "EBITDA") else []))
    t = _by_hand(FIN, build)
    assert len(t.traced) == t.total == 4, [(x.item.shown, x.state, x.why) for x in t.found]


@pytest.mark.parametrize("parts,unit", [((("The hall has 1,200 m", 0), ("2", 1), (" of floor", 0)), "sqm")])
def test_the_raised_2_of_a_square_metre_is_no_note(here, parts, unit):
    t = _by_hand({"p.csv": "Item,2025\nFloor of the hall (sqm),1200\n"}, lambda s: _line(s, *parts))
    assert [x.item.unit for x in t.found] == [unit]


def test_raised_marks_in_the_sources(here, tmp_path):
    from docx import Document
    doc = Document()
    p = doc.add_paragraph("Revenue was EUR 247.7m")
    for text, up in (("1", True), (" in 2025. The company has 1,310", False), ("2", True), (" staff.", False)):
        r = p.add_run(text)
        r.font.superscript = up or None
    doc.save("r.docx")
    (tmp_path / "r.html").write_text("<p>Revenue was EUR 247.7m<sup>1</sup> in 2025. The company has 1,310<sup>2</sup> staff.</p>", encoding="utf-8")
    for name in ("r.docx", str(tmp_path / "r.html")):
        facts, why, _ = D._facts(D._Source("r", name))
        assert not why and [f.value for f in facts] == [247.7e6, 1310], (name, [(f.shown, f.value) for f in facts])


JOINED = [["Region", "Product", "2024", "2025"], ["North", "Pumps", "40", "44"], ["", "Valves", "21", "19"], ["South", "Pumps", "33", "35"], ["", "Valves", "12", "16"]]


@pytest.mark.parametrize("swap", [False, True])
def test_a_joined_name_cell_names_every_row_it_covers(here, swap):
    from pptx.util import Inches
    rows = [list(r) for r in JOINED]
    if swap:
        rows[2][2:], rows[4][2:] = rows[4][2:], rows[2][2:]

    def build(slide):
        table = slide.shapes.add_table(5, 4, Inches(1), Inches(2), Inches(8), Inches(3)).table
        for i, row in enumerate(rows):
            for j, text in enumerate(row):
                table.cell(i, j).text = text
        table.cell(1, 0).merge(table.cell(2, 0))
        table.cell(3, 0).merge(table.cell(4, 0))
    t = _by_hand({"r.csv": "Region,Product,2024,2025\nNorth,Pumps,40,44\nNorth,Valves,21,19\nSouth,Pumps,33,35\nSouth,Valves,12,16\n"}, build)
    assert len(t.traced) == (4 if swap else 8), [(x.item.shown, x.state, x.why) for x in t.found]
    assert len(t.wrong) == (4 if swap else 0), _wrong(t)


def test_a_joined_name_cell_in_a_workbook_and_a_word_file(here):
    import docx
    import openpyxl
    wb = openpyxl.Workbook()
    for row in JOINED:
        wb.active.append([int(v) if v.isdigit() and len(v) < 4 else v or None for v in row])
    wb.active.merge_cells("A2:A3")
    wb.active.merge_cells("A4:A5")
    wb.save("r.xlsx")
    doc = docx.Document()
    table = doc.add_table(5, 4)
    for i, row in enumerate(JOINED):
        for j, text in enumerate(row):
            table.cell(i, j).text = text
    table.cell(1, 0).merge(table.cell(2, 0))
    table.cell(3, 0).merge(table.cell(4, 0))
    doc.save("r.docx")
    for name in ("r.xlsx", "r.docx"):
        facts = D._facts(D._Source(name, name))[0]
        assert [f.label.split(",")[0].split(" ")[0] for f in facts] == ["North"] * 4 + ["South"] * 4, (name, [f.quote for f in facts])


def test_a_message_names_the_file_and_the_unit_of_the_column(here):
    """"uploads/a1b2/hospital.csv says 3,120 (CHF k)" for visits in thousands."""
    import os
    os.makedirs("uploads/a1b2")
    files = {"uploads/a1b2/hospital.csv": "\"All amounts in CHF k\"\n\nSite,Visits 2025 (thousand),Income 2025\nLenz,3120,84200\nMurg,2475,61300\n"}
    t = _trace(files, ("table", "Sites in 2025", [["Site", "Visits (thousand)", "Income, CHF m"], ["Lenz", "3,210", "84.2"], ["Murg", "2,475", "61.3"]]))
    assert len(t.wrong) == 1 and len(t.traced) == 3, [(x.item.shown, x.state, x.why) for x in t.found]
    said = _wrong(t)[0]
    assert "hospital.csv says 3120 (k)" in said and "uploads" not in said and "CHF" not in said, said


ANSWERS = [("shares", "Question,Yes,No\nWould buy again,62%,38%\nPrice is fair,55%,45%\n", "38%", "45%", "54%"), ("counts", "Question,Yes,No\nWould buy again,620,380\nPrice is fair,550,450\n", "380", "450", "540"),
           ("only no", "Question,No\nWould buy again,380\nPrice is fair,450\n", "380", "450", "540"), ("not sure", "Question,In favour,No,Not sure\nWould buy again,620,310,70\nPrice is fair,550,390,60\n", "310", "390", "930")]


@pytest.mark.parametrize("name,csv,first,second,wrong", ANSWERS, ids=[a[0] for a in ANSWERS])
def test_a_column_of_the_answer_no_is_no_row_number(here, name, csv, first, second, wrong):
    head, *rows = [r.split(",") for r in csv.strip().split("\n")]
    many = sum(len(r) - 1 for r in rows)
    t = _trace({"s.csv": csv}, ("table", "Answers", [head, *rows]))
    assert len(t.traced) == t.total == many
    rows[1][head.index("No")] = wrong
    t = _trace({"s.csv": csv}, ("table", "Answers", [head, *rows]))
    assert t.total == many and [x.item.shown for x in t.wrong] == [wrong] and second in _wrong(t)[0]


@pytest.mark.parametrize("head,ids", [("No", ["1", "2", "3"]), ("No.", ["104", "271", "330"]), ("Nr", ["1001", "1002", "1005"]), ("Shop no.", ["12", "7", "31"])])
@pytest.mark.parametrize("first", [True, False])
def test_a_column_of_numbers_of_rows_is_still_left_out(here, head, ids, first):
    rows = [["Shop", "Sales"], ["Alba", "42"], ["Brisa", "30"], ["Cala", "12"]]
    rows = [[n, *r] if first else [r[0], n, r[1]] for n, r in zip([head, *ids], rows)]
    t = _trace({"s.csv": "\n".join(",".join(r) for r in rows)}, ("table", "Shops", rows))
    assert [x.item.shown for x in t.traced] == ["42", "30", "12"] and t.total == 3


@pytest.mark.parametrize("ours,theirs", [("Queue time hours", "Queue time, hours"), ("Queue time (hours)", "Queue time hours"), ("Queue time in hours", "Queue time hours"), ("Queue time hours", "Queue time hours")])
def test_a_name_that_ends_in_its_unit_of_time(here, ours, theirs):
    files = {"s.csv": f'Measure,2024,2025\n"{theirs}",24.1,22.8\nAverage stay days,5.2,4.9\n'}
    for shown, state in (("22.8", "traced"), ("28.2", "wrong")):
        t = _trace(files, ("table", "Service", [["", "2024", "2025"], [ours, "24.1", shown], ["Average stay (days)", "5.2", "4.9"]]))
        assert [x.state for x in t.found] == ["traced", state, "traced", "traced"], [(x.item.shown, x.state, x.why) for x in t.found]


def test_sick_days_are_still_a_name(here):
    t = _trace({"s.csv": "Measure,2024,2025\nSick days,9.1,8.4\nWorking days,251,250\n"}, ("table", "People", [["", "2024", "2025"], ["Sick days", "9.1", "8.4"], ["Working days", "251", "250"]]))
    assert len(t.traced) == 4
