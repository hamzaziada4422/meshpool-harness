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


def test_a_note_written_over_by_a_range_is_named(tmp_path):
    """The line added in between moved the first note to where the second is written: the answer says what stood there."""
    def note(ref, text):
        return {"op": "set_range", "start": ref, "values": [[text, None]]}
    rows, cup = [["Item", "Amount"], ["Mug", 2], ["Box", 3], ["Total", 5]], {"op": "add_row", "values": ["Cup", 1]}

    def edit(name, *steps, rows=rows):
        (tmp_path / name).mkdir()
        said, got = _edit(tmp_path / name, *steps, rows=rows)
        return said, [r[0] for r in got["Stock"]]
    said, names = edit("a", note("A6", "Call Ana"), cup, note("A7", "Paid in May"))
    assert names[-1] == "Paid in May" and 'A7 said "Call Ana" before' in said and "lacks" not in said
    said, names = edit("b", cup, note("A4", "Pan"))                                            # the total, as the file was read
    assert names[4] == "Pan" and 'A5 said "Total" before' in said
    said, names = edit("c", cup, note("A4", "Pan"), rows=rows[:3])                             # the line this edit added
    assert names[3] == "Pan" and 'A4 said "Cup" before' in said
    assert "before)" not in edit("d", cup, note("A2", "Jug"))[0]                               # a line of the list, as it was asked


@pytest.mark.parametrize("op", ["format_row", "hide_rows", "highlight_row", "freeze_rows", "autofit_rows", "group_rows", "merge_rows", "sort_rows", "header_row"])
def test_a_step_nobody_knows_that_moves_no_row_stops_nothing(tmp_path, op):
    said, got = _edit(tmp_path, {"op": op, "row": 1}, _cell("B3", 9), _cell("B4", 8))
    assert [r[1] for r in got["Stock"]] == ["Qty", 2, 9, 8, 3] and WHY not in said


@pytest.mark.parametrize("op", ["set_row_height", "header_row", "format_row", "shade_row", "bold_row", "merge_rows", "repeat_header_row"])
def test_the_same_in_word(tmp_path, op):
    d = docx.Document()
    t = d.add_table(rows=0, cols=3)
    for r in LIST:
        for c, v in zip(t.add_row().cells, r):
            c.text = str(v)
    d.save(tmp_path / "Offer.docx")
    said, _ = O.edit_office_file(path=str(tmp_path / "Offer.docx"), in_place=True, operations=[
        {"op": op, "table": 1, "row": 1}, {"op": "set_table_cell", "table": 1, "row": 2, "col": 2, "text": "9"}, {"op": "add_row", "table": 1, "row": 3, "values": ["Cup", "1", "1"]}])
    got = [[c.text for c in r.cells] for r in docx.Document(tmp_path / "Offer.docx").tables[0].rows]
    assert got[1] == ["Mug", "9", "7"] and got[2] == ["Cup", "1", "1"] and WHY not in said


@pytest.mark.parametrize("op", ["add_rows", "append_rows", "insert_row_above", "insert_blank_rows", "remove_empty_rows", "delete_table_row", "move_row"])
def test_one_that_by_its_name_puts_rows_in_or_takes_them_out_does(tmp_path, op):
    said, got = _edit(tmp_path, {"op": op, "row": 3}, _cell("A4", "Vase"))
    assert got["Stock"] == LIST and WHY in said


@pytest.mark.parametrize("refused", [{"op": "delete_rows", "row": "Lamp"}, {"op": "add_row", "after": "lamp ", "values": ["Cup", 1, 2]}])
def test_a_row_named_by_its_first_word_leaves_the_rows_above_it(tmp_path, refused):
    said, got = _edit(tmp_path, refused, _cell("D1", "Checked"), _cell("B3", 9), {"op": "freeze_panes", "cell": "A2"}, _cell("A5", "Vase"))
    assert [r[:2] for r in got["Stock"]] == [["Item", "Qty"], ["Mug", 2], ["Box", 9], ["Lamp", 1], ["Tray", 3]] and got["Stock"][0][3] == "Checked"
    assert said.count(WHY) == 1 and "froze" in said and said.index("whole number") < said.index(WHY)      # the cause first


def test_another_year_is_another_sheet_and_a_slip_is_not(tmp_path):
    for name, sheets, runs in (("2025", ("2024", "2026"), True), ("Jun", ("Jan", "Feb"), True), ("Stok", ("Feb", "Stock"), False)):
        (tmp_path / name).mkdir()
        said, got = _edit(tmp_path / name, {"op": "delete_rows", "row": 3, "sheet": name}, *(_cell("B4", 9, sheet=x) for x in sheets), sheets=sheets)
        assert [got[x][3][1] for x in sheets] == ([9, 9] if runs else [9, 1]) and said.index("no sheet") < (said.find(WHY) if not runs else len(said))
