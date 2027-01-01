"""A drop-down that lists exactly this list takes the new line, on whatever sheet it is, or the reply names it."""
from __future__ import annotations

import re
import zipfile
from pathlib import Path

import openpyxl
import pytest
from openpyxl.worksheet.datavalidation import DataValidation
from tests.test_excel_edit_breaker_r1 import _here, words  # noqa: F401 (the fixture shuts LibreOffice off)

from meshpool_harness.agent.office_mcp_server import edit_office_file

NEW = ("<extLst><ext xmlns:x14=\"http://schemas.microsoft.com/office/spreadsheetml/2009/9/main\" uri=\"{CCE6A557-97BC-4b89-ADB6-D9C93CAAB3DF}\"><x14:dataValidations "
       "xmlns:xm=\"http://schemas.microsoft.com/office/excel/2006/main\" count=\"1\"><x14:dataValidation type=\"list\" allowBlank=\"1\"><x14:formula1><xm:f>%s</xm:f></x14:formula1>"
       "<xm:sqref>B1</xm:sqref></x14:dataValidation></x14:dataValidations></ext></extLst>")
ADD = [{"op": "add_row", "sheet": "List", "values": ["Aswan", 9]}]
INSERT = [{"op": "insert_rows", "sheet": "List", "row": 7}, {"op": "set_range", "sheet": "List", "start": "A7", "values": [["Aswan", 9]]}]


def _book(text: str, kind: str, total=True, at="Out", where="B1", n=5):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "List"
    ws.append(["Shop", "Sales"])
    for r in range(2, n + 2):
        ws.append([f"Shop {r}", r * 10])
    if total:
        ws.append(["Total", f"=SUM(B2:B{n + 1})"])
    wb.create_sheet("Out")["A1"] = "Shop"
    if kind == "plain":
        dv = DataValidation(type="list", formula1=text)
        dv.add(where)
        wb[at].add_data_validation(dv)
    wb.save("b.xlsx")
    if kind == "newer":
        with zipfile.ZipFile("b.xlsx") as z:
            parts = {x: z.read(x) for x in z.namelist()}
        part = "xl/worksheets/sheet2.xml"
        parts[part] = parts[part].replace(b"</worksheet>", (NEW % text).encode() + b"</worksheet>")
        with zipfile.ZipFile("b.xlsx", "w") as z:
            for x, data in parts.items():
                z.writestr(x, data)


def _edit(steps) -> tuple[str, list]:
    """(the reply, the ranges of all drop-downs afterwards)"""
    msg, bad = edit_office_file("b.xlsx", steps, in_place=True)
    assert not bad, msg
    with zipfile.ZipFile(Path("b.xlsx")) as z:
        return words(msg), [x for n in z.namelist() if n.startswith("xl/worksheets/sheet") for x in re.findall(r"<(?:x14:)?formula1>(?:<xm:f>)?([^<]*)<", z.read(n).decode())]


@pytest.mark.filterwarnings("ignore:Data Validation extension")
@pytest.mark.parametrize("kind", ["plain", "newer"])
@pytest.mark.parametrize("steps,total", [(ADD, True), (ADD, False), (INSERT, True)], ids=["add_row", "add_row, no total", "insert_rows at its end"])
def test_it_offers_the_new_line(kind, steps, total):
    _book("List!$A$2:$A$6", kind, total)
    msg, got = _edit(steps)
    assert got == ["List!$A$2:$A$7"] and "the drop-down in Out!B1 offers it too" in msg, msg


def test_several_lines_at_once_and_rows_that_move_afterwards():
    _book("List!$A$2:$A$6", "plain")
    msg, got = _edit([*ADD * 3, {"op": "insert_rows", "sheet": "List", "row": 1, "count": 2}])
    assert got == ["List!$A$4:$A$11"], msg
    _book("List!$A$2:$A$6", "plain")
    msg, got = _edit([{**INSERT[0], "count": 3}, {**INSERT[1], "values": [["Aswan", 9], ["Minya", 8]]}])
    assert got == ["List!$A$2:$A$8"], msg                                                   # the third row is still empty


@pytest.mark.parametrize("steps", [ADD, INSERT], ids=["add_row", "insert_rows"])
@pytest.mark.parametrize("text,at,where", [("List!$A$4:$A$6", "Out", "B1"), ("$A$4:$A$6", "List", "D2"), ("List!A2:A6", "Out", "B1:B9")], ids=["a part", "its own sheet", "without $ for nine cells"])
def test_what_nobody_can_tell_is_named_and_left(text, at, where, steps):
    _book(text, "plain", at=at, where=where)
    msg, got = _edit(steps)
    assert got == [text] and f"the drop-down in {at}!{where} ({text}) does not offer the new row 7 of List" in msg, msg


@pytest.mark.parametrize("text,steps", [("List!$A$2:$A$60", ADD), ("List!$A$2:$A$5", ADD), ("List!$D$2:$D$6", ADD), ('"a,b"', ADD), ("List!$A$2:$A$6", INSERT[:1])],
                         ids=["with room", "a shorter one", "another column", "typed", "left empty"])
def test_others_stay_without_a_word(text, steps):
    _book(text, "plain")
    msg, got = _edit(steps)
    assert got == [text.replace("60", "61")] and "drop-down" not in msg, msg


def test_many_of_them_are_one_sentence():
    _book("List!$A$2:$A$6", "plain")
    wb = openpyxl.load_workbook("b.xlsx")
    for r in range(2, 30):
        dv = DataValidation(type="list", formula1="List!$A$2:$A$6")
        dv.add(f"B{r}")
        wb["Out"].add_data_validation(dv)
    wb.save("b.xlsx")
    msg, got = _edit(ADD)
    assert set(got) == {"List!$A$2:$A$7"} and "the drop-down in Out!B1 and 28 more offer it too" in msg, msg
