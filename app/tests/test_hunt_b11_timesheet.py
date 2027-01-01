"""A customer's office, round 11: times in a workbook made with the sheet kit (defaults/skills/excel-model/sheet.py). They showed as ###
under "Every column shows its text", the hour of a date was hidden, and a length of time ended the script."""
import datetime as dt
import sys
from pathlib import Path

import openpyxl
import pytest

KIT = Path(__file__).resolve().parents[1] / "defaults/skills/excel-model"
T, H = dt.time, lambda h, m=0: dt.timedelta(hours=h, minutes=m)


@pytest.fixture
def table(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(KIT))
    sys.modules.pop("sheet", None)
    import sheet

    def make(values, total="", **formats):
        book = sheet.Book()
        book.sheet("Rota", "Rota").table(["Name", "At"], [["x", v] for v in values], total=total, formats=formats)
        faults = book.save(str(tmp_path / "r.xlsx"))
        ws = openpyxl.load_workbook(tmp_path / "r.xlsx").active
        cells = [c for c in ws["B"] if c.value is not None][1:]
        return faults, [c.number_format for c in cells], ws.column_dimensions["B"].width, cells[-1].value
    yield make
    sys.modules.pop("sheet", None)


@pytest.mark.parametrize("values,shape,room", [
    ([T(18), T(9, 5)], "h:mm", 5), ([T(18, 0, 5), T(9)], "h:mm:ss", 8), ([H(8, 30), H(120)], "[h]:mm", 6),
    ([dt.datetime(2027, 1, 9, 22), dt.datetime(2027, 1, 10)], "d mmm yyyy h:mm", 17), ([dt.datetime(2027, 1, 9), dt.date(2027, 1, 10)], "d mmm yyyy", 11),
])
def test_times_show_and_have_room(table, values, shape, room):
    faults, shapes, width, _ = table(values)
    assert faults == [] and shapes == [shape] * 2 and width >= room + 1.5


def test_what_a_time_is_worth_in_a_total(table):
    assert table([H(20), H(8)], "Total")[1:] == (["[h]:mm"] * 3, 11, "=SUM(B4:B5)")
    assert table([T(20), T(8)], "Total", At="h:mm")[1][-1] == "[h]:mm"            # hours worked, as the script says: 28:00, not 4:00
    assert table([T(20), T(8)], "Total")[3] == T(8)                               # times of day have no sum
    assert table([T(9), 3])[1][0] == "h:mm" and "h" not in table([T(9), 3])[1][1]
    assert any("below zero" in x for x in table([H(-1)])[0])


def test_a_sheet_made_by_hand_has_room_for_its_times(table):
    import sheet
    wb = openpyxl.Workbook()
    for r in (["Name", "From", "At", "Long"], ["a", T(9), dt.datetime(2027, 1, 9, 22), H(30)], ["b", T(10), dt.datetime(2027, 1, 9, 22), H(3)]):
        wb.active.append(r)
    sheet.finish(wb)
    assert [wb.active.column_dimensions[c].width >= w for c, w in (("B", 9), ("C", 20), ("D", 9))] == [True] * 3
