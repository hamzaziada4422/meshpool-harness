"""One change in a large workbook. Of the sheets nobody names only the formulas are opened (xl_light), and only the results that rest on the change are worked out, from a
cut copy (xl_cut). Both have to give the very file that opening and calculating everything gives. Before, one figure in a million cells took a minute and more than a gigabyte."""
import re

import openpyxl
import pytest

from meshpool_harness import office_runtime, xl_carry, xl_light
from meshpool_harness.agent import office_mcp_server as OM
from tests import audit_books as AB
from tests import edit_books as EB
from tests.edit_books import BOOKS, change, edit, formulas, make, parts, stored
from tests.test_excel_results import alike, plain


@pytest.fixture
def no_office(monkeypatch):
    monkeypatch.setattr(office_runtime, "find_soffice", lambda *a, **k: None)


def both(tmp_path, monkeypatch, book, *steps):
    """(the parts, the reply, whether it was refused, [whether a part of it was left out, "again" when it had to be opened as a whole after all]) with the workbook opened thin and as a whole."""
    out, was, plan, once = [], book.read_bytes(), xl_light.plan, OM._edit_office_file
    for size, folder in ((0, "thin"), (1 << 40, "whole")):
        p = tmp_path / folder / book.name
        p.parent.mkdir(exist_ok=True)
        p.write_bytes(was)
        used, again = [], []
        monkeypatch.setattr(OM, "_edit_office_file", lambda *a, **k: k.get("whole") and again.append("again") or once(*a, **k))
        monkeypatch.setattr(xl_light, "LARGE", size)
        monkeypatch.setattr(xl_carry, "MANY", size)
        monkeypatch.setattr(xl_light, "plan", lambda *a: used.append(plan(*a)) or used[-1])
        msg, err = OM.edit_office_file(str(p), [dict(s) for s in steps], in_place=True)
        out.append((parts(p), msg.replace(str(p), ""), err, [u is not None for u in used] + again))
    return out


def steps_for(name, p):
    b = BOOKS[name]
    row, col = b.row, b.column
    yield "a figure", change(name, p)
    yield "a comment", {"op": "add_comment", "sheet": row[0], "cell": "B2", "text": "seen"}
    yield "a look", {"op": "set_format", "sheet": row[0], "range": "B2:C3", "format": "0.0%"}
    yield "a row", {"op": "insert_rows", "sheet": row[0], "row": row[1]}
    yield "a row out", {"op": "delete_rows", "sheet": row[0], "row": row[1]}
    yield "a column", {"op": "insert_columns", "sheet": col[0], "column": openpyxl.utils.get_column_letter(col[1])}
    yield "a column out", {"op": "delete_columns", "sheet": col[0], "column": openpyxl.utils.get_column_letter(col[1])}
    yield "a line", {"op": "add_row", "sheet": row[0], "values": ["Late", 1, 2]}
    yield "a name", {"op": "rename_sheet", "sheet": row[0], "name": "Another"}
    yield "a sheet", {"op": "add_sheet", "name": "New one"}


# ---------------------------------------------------------------- the same file, thin or whole
@pytest.mark.parametrize("name", BOOKS)
def test_a_thin_opening_gives_the_same_file(tmp_path, monkeypatch, no_office, name):
    for x in ("FIRST", "LAST", "NEAR"):                                 # these books are small: a few rows count, not hundreds
        monkeypatch.setattr(xl_light, x, 1)
    p = make(name, tmp_path)
    for what, step in steps_for(name, p):
        thin, whole = both(tmp_path, monkeypatch, p, step)
        assert thin[2] == whole[2] and thin[1] == whole[1], (what, thin[1], whole[1])
        assert [n for n in thin[0].keys() | whole[0].keys() if thin[0].get(n) != whole[0].get(n)] == [], what
        assert "again" not in thin[3], what


@pytest.fixture
def small_counts_as_large(monkeypatch):
    monkeypatch.setattr(xl_light, "LARGE", 0)
    for x in ("FIRST", "LAST", "NEAR"):
        monkeypatch.setattr(xl_light, x, 1)


def lines(n=40):
    wb = AB.book(Ledger=[("Date", "Text", "Amount", "Tax"), *[(f"2026-01-{i % 28 + 1:02}", f"line {i}", i, f"=C{i + 1}*0.2") for i in range(1, n)], ("Total", None, f"=SUM(C2:C{n})", f"=SUM(D2:D{n})")],
                 Other=[("typed", 1), ("sum", "=SUM(Ledger!C2:C10)"), ("words", "=[1]x!A1")], Third=[("a", 5), ("b", "=B1*2")])
    wb["Other"]["B3"] = 9
    return wb


def test_several_steps_in_one_call(tmp_path, monkeypatch, no_office):
    p = tmp_path / "l.xlsx"
    lines().save(p)
    EB.as_excel(p)
    for x in ("FIRST", "LAST", "NEAR"):
        monkeypatch.setattr(xl_light, x, 1)
    for steps in ([{"op": "set_cell", "sheet": "Ledger", "cell": "C20", "value": "1,250.50"}, {"op": "clear_cell", "sheet": "Ledger", "cell": "B21"}, {"op": "set_range", "sheet": "Ledger", "start": "E1", "values": [["Note"], ["x"], ["y"]]}],
                  [{"op": "insert_rows", "sheet": "Ledger", "row": 10}, {"op": "set_cell", "sheet": "Ledger", "cell": "C10", "value": 7}, {"op": "insert_columns", "sheet": "Other", "column": "B"}],
                  [{"op": "rename_sheet", "sheet": "Other", "name": "Notes"}, {"op": "set_cell", "sheet": "Notes", "cell": "B1", "value": 3}],
                  [{"op": "insert_rows", "sheet": "Ledger", "row": 20, "count": 3}], [{"op": "delete_rows", "sheet": "Ledger", "row": 20, "count": 2}], [{"op": "insert_columns", "sheet": "Ledger", "column": "C", "count": 2}]):
        thin, whole = both(tmp_path, monkeypatch, p, *steps)
        assert thin[1:3] == whole[1:3] and thin[0] == whole[0] and thin[3] == [True] and whole[3] == [False], (steps, thin[1:], whole[1:])


def test_the_results_in_a_long_list_are_right(tmp_path, small_counts_as_large, monkeypatch):
    monkeypatch.setattr(xl_carry, "MANY", 0)
    for i, step in enumerate(({"op": "set_cell", "sheet": "Ledger", "cell": "C20", "value": 1000}, {"op": "insert_rows", "sheet": "Ledger", "row": 5}, {"op": "delete_rows", "sheet": "Ledger", "row": 5},
                              {"op": "insert_columns", "sheet": "Ledger", "column": "C"}, {"op": "add_row", "sheet": "Ledger", "values": ["2026-03-01", "late", 70]})):
        p = tmp_path / f"{i}.xlsx"
        wb = lines()
        del wb["Other"]["B3"]
        wb["Other"]["A3"] = None                                         # the formula that reads another workbook
        wb.save(p)
        EB.as_excel(p)
        assert "left out" not in edit(p, step)
        vals = AB.recalculated(plain(p, tmp_path / "plain.xlsx"))
        assert [(k, v, vals[k[0]][k[1]].value) for k, v in stored(p).items() if not alike(v, vals[k[0]][k[1]].value)] == [], step


def test_when_a_part_isnt_enough_the_workbook_is_opened_as_a_whole(tmp_path, monkeypatch, small_counts_as_large):
    p = tmp_path / "l.xlsx"
    lines().save(p)
    EB.as_excel(p)
    save, saved = xl_carry.save, []

    def one(before, wb, *a, **k):
        saved.append(getattr(wb, "_light", None) is not None)
        return xl_carry.Carried(False, "the saver can't") if saved[-1] else save(before, wb, *a, **k)
    monkeypatch.setattr(xl_carry, "save", one)
    was = formulas(p)
    msg = edit(p, {"op": "insert_rows", "sheet": "Other", "row": 1})
    assert saved == [True, False] and "inserted 1 empty row" in msg
    now = formulas(p)
    assert len(now) == len(was) and now["Other", "B2"] == 1 and now["Third", "B1"] == 5 and now["Ledger", "B20"] == was["Ledger", "B20"]


def test_a_step_that_needs_more_opens_all_of_it(tmp_path, small_counts_as_large):
    p = tmp_path / "l.xlsx"
    lines().save(p)
    data = p.read_bytes()
    assert xl_light.plan(data, [{"op": "delete_sheet", "sheet": "Other"}]) is None
    assert not xl_light.plan(data, [{"op": "add_row", "sheet": "Ledger", "values": [1]}]).rows                               # a line is put where the list ends: all of its sheet is read
    assert not xl_light.plan(data, [{"op": "set_cell", "cell": "C3", "value": 1}]).rows                                     # the sheet that is open, by no name


def test_the_check_after_it_finds_the_same_faults(tmp_path, small_counts_as_large):
    wb = lines()
    wb["Third"]["C1"], wb["Third"]["C2"], wb["Third"]["C3"] = "=B1/0", "=SUM(B1:B2", "=Ledger!C2*2"
    p = tmp_path / "l.xlsx"
    wb.save(p)
    EB.as_excel(p, {("Third", "C1"): "#DIV/0!"})
    data = p.read_bytes()
    here = xl_light.load(data, xl_light.plan(data, [{"op": "set_cell", "sheet": "Other", "cell": "B1", "value": 2}]))
    got = xl_light.scan(p, here)
    assert got == OM._workbook_scan(p) and "#DIV/0!" in got and "Third!C2" in got


def test_a_sound_workbook_raises_nothing_and_what_wasnt_looked_at_is_said_only_when_it_counts(tmp_path, small_counts_as_large):
    p = tmp_path / "l.xlsx"
    lines().save(p)
    EB.as_excel(p)
    msg = edit(p, {"op": "set_cell", "sheet": "Other", "cell": "B1", "value": 2})
    assert "Not looked at" not in msg and "roblem" not in msg and "rror" not in msg
    wb = lines()
    wb["Third"]["C1"] = "Ledger!C2"                                      # typed as words: the formula that belongs there was never written
    wb.save(p)
    EB.as_excel(p)
    assert "Not looked at, because the workbook is large" in edit(p, {"op": "set_cell", "sheet": "Other", "cell": "B1", "value": 2})


def test_parts_that_dont_change_are_copied_as_they_are_packed(tmp_path):
    import zipfile
    p = tmp_path / "l.xlsx"
    lines().save(p)
    EB.as_excel(p)
    with zipfile.ZipFile(p) as z:
        was = {i.filename: (i.compress_size, i.CRC, i.date_time) for i in z.infolist()}
    edit(p, {"op": "add_comment", "sheet": "Other", "cell": "B1", "text": "seen"})
    with zipfile.ZipFile(p) as z:
        assert z.testzip() is None
        now = {i.filename: (i.compress_size, i.CRC, i.date_time) for i in z.infolist()}
    assert now["xl/worksheets/sheet1.xml"] == was["xl/worksheets/sheet1.xml"] and now["xl/sharedStrings.xml"] == was["xl/sharedStrings.xml"]
