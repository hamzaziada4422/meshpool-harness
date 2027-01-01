"""Steps that count on rows a step before them was to put in or take out, and that one was turned away. Round 13 of the hunt."""
import docx
import openpyxl
import pytest

from meshpool_harness.agent import office_mcp_server as O

LIST = [["Item", "Qty", "Price"], ["Mug", 2, 7], ["Box", 1, 4], ["Lamp", 1, 10], ["Tray", 3, 5]]
VASE = {"op": "set_range", "start": "A4", "values": [["Vase", 1, 9]]}
WHY = "not run, as a step before it that changes"


def _insert(**more):
    return {"op": "insert_rows", **more}


def _cell(ref, value, **more):
    return {"op": "set_cell", "cell": ref, "value": value, **more}


def _edit(tmp_path, *steps, sheets=("Stock",), rows=LIST):
    """(what the tool says, the rows of each sheet)"""
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name in sheets:
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
    wb.save(tmp_path / "Shop.xlsx")
    said, _ = O.edit_office_file(path=str(tmp_path / "Shop.xlsx"), operations=list(steps), in_place=True)
    return said, {ws.title: [[c.value for c in r] for r in ws.iter_rows()] for ws in openpyxl.load_workbook(tmp_path / "Shop.xlsx")}


@pytest.mark.parametrize("refused", [
    _insert(row="after Box"), _insert(row=-4), _insert(), _insert(row=4, sheet="Nope"), _insert(row=4, count=200000), {"op": "delete_rows", "row": "Box"},
    {"op": "add_rows", "values": [["Cup", 1, 2], ["Pan", 1, 2]]}])
@pytest.mark.parametrize("step", [VASE, {"op": "delete_rows", "row": 4}, _cell("A4", "Vase"), {"op": "clear_cell", "range": "A4:C4"}])
def test_no_line_is_lost_when_the_step_for_its_row_was_turned_away(tmp_path, refused, step):
    said, got = _edit(tmp_path, refused, step)
    assert got == {"Stock": LIST} and WHY in said and "nothing was done" in said


def test_what_does_not_count_on_these_rows_still_runs(tmp_path):
    said, got = _edit(tmp_path, _insert(row=4, count="two", sheet="Jan"), _cell("B2", 9, sheet="Jan"), _cell("B5", 9, sheet="Jan"), {**VASE, "sheet": "Feb"},
                      _cell("D1", "=Jan!B6", sheet="Feb"), {"op": "set_column_width", "sheet": "Jan", "column": "A", "width": 30},
                      {"op": "rename_sheet", "sheet": "Jan", "name": "January"}, sheets=("Jan", "Feb"))
    assert got["January"] == [LIST[0], ["Mug", 9, 7], *LIST[2:]] and got["Feb"] == [*LIST[:3], ["Vase", 1, 9], LIST[4]]
    assert said.count(WHY) == 2 and "set_cell (B5)" in said and "Jan!B6" in said


def test_a_sheet_that_is_not_there(tmp_path):
    _, got = _edit(tmp_path, _insert(row=4, sheet="jan"), {**VASE, "sheet": "Jan"}, {**VASE, "sheet": "Feb"}, sheets=("Jan", "Feb"))
    assert got == {"Jan": LIST, "Feb": [*LIST[:3], ["Vase", 1, 9], LIST[4]]}


def test_a_refused_add_row_leaves_the_lines_above_it_to_the_next_steps(tmp_path):
    total = ["Total", None, "=SUM(C2:C5)"]
    said, got = _edit(tmp_path, {"op": "add_row", "values": [["Cup", 1, 2], ["Pan", 1, 2]]}, _cell("B2", 9), _cell("A6", "Cup"), _cell("A8", "Note"),
                      {"op": "add_row", "values": ["Jug", 1, 3]}, rows=[*LIST, total])
    assert got["Stock"] == [LIST[0], ["Mug", 9, 7], *LIST[2:], ["Jug", 1, 3], ["Total", None, "=SUM(C2:C6)"]] and said.count(WHY) == 2


@pytest.mark.parametrize("steps", [[{"op": "set_cell", "value": 3}, VASE], [_insert(row="4"), VASE], [VASE, _insert(row="x")]])
def test_a_call_that_moves_no_row_or_moves_them_right_runs_on(tmp_path, steps):
    said, got = _edit(tmp_path, *steps)
    assert ["Vase", 1, 9] in got["Stock"] and WHY not in said


@pytest.mark.parametrize("refused", [{"op": "add_row", "table": 1, "values": ["Tray", "1", "5"], "after": "Box"}, {"op": "delete_rows", "table": 1, "row": "two"},
                                     {"op": "add_rows", "values": [["Tray", "1", "5"]]}, {"op": "add_row", "table": 2, "values": ["Tray", "1", "5"]}])
def test_word_table(tmp_path, refused):
    d = docx.Document()
    d.add_paragraph("Our offer")
    t = d.add_table(rows=0, cols=3)
    for r in [*LIST[:4], ["Total", "", "21"]]:
        for c, v in zip(t.add_row().cells, r):
            c.text = str(v)
    d.save(tmp_path / "Offer.docx")
    said, _ = O.edit_office_file(path=str(tmp_path / "Offer.docx"), in_place=True, operations=[
        refused, {"op": "set_table_cell", "table": "Lamp", "row": 5, "col": 2, "text": "10"}, {"op": "delete_rows", "row": 4},
        {"op": "set_table_cell", "table": 1, "find": "Total", "col": 3, "text": "26"}, {"op": "insert_after", "find": "Our offer", "text": "A note"}])
    d = docx.Document(tmp_path / "Offer.docx")
    assert [[c.text for c in r.cells] for r in d.tables[0].rows][3:] == [["Lamp", "1", "10"], ["Total", "", "26"]] and said.count(WHY) == 2
    assert "A note" in [p.text for p in d.paragraphs]


BOX = [["Item", "Amount"], ["Mug", 2], ["Box", 3]]
ENDS = [[], [["Total", "=SUM(B2:B3)"]], [[None, None], ["Total", "=SUM(B2:B3)"]]]
TRAY = {"op": "add_row", "values": ["Tray", 1]}


def _range(start, *rows):
    return {"op": "set_range", "start": start, "values": [list(r) for r in rows]}


def _as_cell(ref, text):
    return _cell(ref, text)


def _as_range(ref, text):
    return _range(ref, [text])


def _notes(got):
    return [r[0] for r in got["Stock"] if str(r[0]).startswith("Note")]


@pytest.mark.parametrize("end", ENDS)
@pytest.mark.parametrize("put", [_as_cell, _as_range])
def test_a_note_under_a_note_when_a_row_was_added_in_between(tmp_path, end, put):
    rows = [*BOX, *end]
    n = len(rows) + 2
    first = {"op": "add_row", "values": ["Cup", 1]}
    for i, (steps, notes, new) in enumerate([
        ([put(f"A{n}", "Note 1"), TRAY, put(f"A{n + 1}", "Note 2")], 2, ["Tray"]),
        ([first, put(f"A{n}", "Note 1"), TRAY, put(f"A{n + 1}", "Note 2")], 2, ["Cup", "Tray"]),
        ([put(f"A{n}", "Note 1"), first, TRAY, put(f"A{n + 1}", "Note 2"), put(f"A{n + 2}", "Note 3")], 3, ["Cup", "Tray"]),
        ([put(f"A{n}", "Note 1"), TRAY, put(f"A{n}", "Note 1 again")], 0, ["Tray"])]):                       # the same cell named again
        (tmp_path / str(i)).mkdir()
        said, got = _edit(tmp_path / str(i), *steps, rows=rows)
        assert _notes(got) == ([f"Note {n + 1}" for n in range(notes)] or ["Note 1 again"]), said
        assert [r[0] for r in got["Stock"]][3:3 + len(new)] == new and [r[0] for r in got["Stock"]].count("Total") == (1 if end else 0)


def test_gross_goes_under_the_vat_when_a_row_was_added_in_between(tmp_path):
    said, got = _edit(tmp_path, _range("A5", ["VAT", "=B4*0.1"]), TRAY, _range("A6", ["Gross", "=B4+B5"]), rows=[*BOX, *ENDS[1]])
    assert got["Stock"][3:] == [["Tray", 1], ["Total", "=SUM(B2:B4)"], ["VAT", "=B5*0.1"], ["Gross", "=B5+B6"]] and "from A6, row 7 now" in said


def test_a_cell_of_the_new_line_that_is_still_empty_is_written_there(tmp_path):
    got = _edit(tmp_path, _cell("A6", "Note 1"), TRAY, _cell("C7", "new"), rows=[*BOX, *ENDS[1]])[1]
    assert got["Stock"][3] == ["Tray", 1, "new"] and _notes(got) == ["Note 1"]
