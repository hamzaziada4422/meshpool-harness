"""Found in use, 1 January 2027, ninth round: a line added to a workbook `after` a row. Stand-ins, no model."""
from __future__ import annotations

import openpyxl
import pytest
from test_hunt_b6 import shared  # noqa: F401

from meshpool_harness.agent import office_mcp_server as S

ONE = [["Item", "EUR"], ["Bread", 10], ["Milk", 20], ["Eggs", 30], ["Total", "=SUM(B2:B4)"]]
TWO = [["Item", "EUR"], ["Food", None], ["Bread", 10], ["Milk", 20], ["Eggs", 30], ["Transport", None], ["Bus", 5], ["Fuel", 7]]
TAXED = [*ONE[:4], ["Subtotal", "=SUM(B2:B4)"], ["VAT", "=B5*0.2"], ["Total", "=B5+B6"]]
INVOICE = [*ONE[:4], ["Subtotal", "=SUM(B2:B4)"], [None, None], ["VAT 20%", 12], [None, None], ["Total due", "=B5+B7"], [None, None], ["Thank you", None],
           ["Pay within 30 days", None]]
NOTED = [*ONE[:4], [None, None], ["Prices from January", None]]
PHONES = [*ONE, [None, None], ["Person", "Phone"], ["Ann", "030 1"], ["Bob", "030 2"]]
ARABIC = [["البند", "المبلغ"], ["خبز", 10], ["حليب", 20], ["المجموع", "=SUM(B2:B3)"]]


def edit(folder, rows, *steps):
    """(what the tool said, whether it refused, the first column, the formula in the last row)"""
    f = folder / "b.xlsx"
    wb = openpyxl.Workbook()
    wb.active.title = "S"
    for r in rows:
        wb.active.append(r)
    wb.save(f)
    said, bad = S.edit_office_file(str(f), list(steps))[:2]
    ws = openpyxl.load_workbook(f)["S"]
    return said, bad, [c.value for c in ws["A"]], ws.cell(ws.max_row, 2).value


def line(name, **more):
    return {"op": "add_row", "sheet": "S", "values": [name, 9], **more}


@pytest.mark.parametrize("rows,after", [(TWO, 5), (ONE, 2), (ONE, 0), (ONE, -1), (ARABIC, 2), (TAXED, 3), (PHONES, 7), (PHONES, 8), ([*NOTED, ["Ann", "x"]], 6)])
def test_a_line_wanted_after_another_row_is_not_put_elsewhere_without_a_word(shared, rows, after):  # noqa: F811
    """"Butter" after the last line of Food stood under Transport, and the reply said "row 9 added to S"."""
    first = {"op": "set_cell", "sheet": "S", "cell": "B3", "value": 11}
    said, bad, names, _ = edit(shared, rows, first, line("Butter", after=after))
    row = max(after, 0) + 1
    assert bad and f"insert_rows{{row: {row}}}, then set_range{{start: \"A{row}\"}}" in said and "nothing was done" in said
    assert names == [r[0] for r in rows]


def test_the_way_the_refusal_names_works(shared):  # noqa: F811
    _, bad, names, _ = edit(shared, TWO, {"op": "insert_rows", "sheet": "S", "row": 6}, {"op": "set_range", "sheet": "S", "start": "A6", "values": [["Butter", 9]]})
    assert not bad and names[4:7] == ["Eggs", "Butter", "Transport"]


@pytest.mark.parametrize("rows,after", [
    *[(rows, [a]) for rows in (TAXED, INVOICE, NOTED) for a in range(4, len(rows) + 3)], (TAXED, [7, 8, 9]), (TAXED, [7, 7]), (PHONES, [5]), (PHONES, [10]),
    (ONE, [4]), (ONE, ["4"]), (ONE, [None]), (ONE, [5]), (ONE, [900000]), (ONE, [4, 5, 6]), (ONE, [4, 4, 4]), (ONE[:4], [4, 5]), (ONE[:4], [30]),
    (ONE[:4] + [[None, None]] + ONE[4:], [4]), (ARABIC, [3]), (TWO, [8])])
def test_after_the_last_line_of_the_list_goes_on_as_before(shared, rows, after):  # noqa: F811
    _, bad, names, total = edit(shared, rows, *[line(f"new {i}", after=a) for i, a in enumerate(after)])
    last = 4 if rows in (TAXED, INVOICE, NOTED, PHONES) else max(i for i, r in enumerate(rows) if r[0] and not str(r[1]).startswith("=")) + 1
    assert not bad and names[last:last + len(after)] == [f"new {i}" for i in range(len(after))]
    if rows is TAXED:
        total = openpyxl.load_workbook(shared / "b.xlsx")["S"].cell(5 + len(after), 2).value
    assert not str(rows[-1][1]).startswith("=") or total == f"=SUM(B2:B{last + len(after)})"


def test_after_on_a_sheet_made_in_the_same_call(shared):  # noqa: F811
    made = {"op": "add_sheet", "name": "N"}
    rows = [{**line(n, after=i), "sheet": "N"} for i, n in enumerate("abc")]
    assert not edit(shared, ONE, made, *rows)[1]
    rows[2]["after"] = 1                                     # under "a", where "b" is
    assert edit(shared, ONE, made, *rows)[1]


def test_a_renamed_sheet_does_not_lose_the_workbook_as_it_was(shared, monkeypatch):  # noqa: F811
    """A result LibreOffice can't work out is kept from the workbook before the edit; rename_sheet had put the sheet's name there."""
    from meshpool_harness import xl_values
    seen, fill = [], xl_values.fill
    monkeypatch.setattr(xl_values, "fill", lambda *a, before=None, **k: seen.append(before) or fill(*a, before=before, **k))
    edit(shared, TWO, {"op": "rename_sheet", "sheet": "S", "name": "Costs"}, {"op": "add_sheet", "name": "S"})
    assert [b[:2] for b in seen] == [b"PK"]
