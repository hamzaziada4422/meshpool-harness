"""A price list with photos, written again in another order: the photos stay, and the answer says so (round 12 of the hunt)."""
import openpyxl
import pytest
from openpyxl.chart import BarChart, Reference
from openpyxl.drawing.image import Image as Photo
from PIL import Image

from meshpool_harness import docread
from meshpool_harness.agent import office_mcp_server as O

LINES = [["0101", "Mug", 90], ["0102", "Tray", 80], ["0103", "Box", 70], ["0104", "Lamp", 60]]
LIST = [["Photo", "Code", "Item", "Price"], *([None, *x] for x in LINES)]
TITLED = [["Price list 2026"], [], ["Code", "Item", "Price"], *LINES]


def _book(tmp_path, rows=LIST, photos=("A2", "A3", "A4", "A5"), chart=False):
    Image.new("RGB", (40, 40), (80, 9, 9)).save(tmp_path / "i.png")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Q & A"
    for r in rows:
        ws.append(r)
    for at in photos:
        ws.add_image(Photo(str(tmp_path / "i.png")), at)
    if chart:
        c = BarChart()
        c.add_data(Reference(ws, min_col=4, min_row=1, max_row=5))
        ws.add_chart(c, "B2")
    wb.save(tmp_path / "list.xlsx")
    return tmp_path / "list.xlsx"


def _range(start, *rows):
    return {"op": "set_range", "start": start, "values": [list(r) for r in rows]}


def _said(path, *steps):
    said, bad = O.edit_office_file(path=str(path), operations=list(steps), in_place=True)
    assert not bad, said
    return said


def test_a_reader_is_told_of_the_pictures(tmp_path):
    assert "[5 pictures over A2:A5, F9]" in docread.extract(_book(tmp_path, photos=("A2", "A3", "A4", "A5", "F9")))


@pytest.mark.parametrize("chart", [False, True])
def test_a_sheet_without_pictures_reads_as_before(tmp_path, chart, monkeypatch):
    path = _book(tmp_path, photos=(), chart=chart)
    now = docread._xlsx(path)
    monkeypatch.setattr(docread, "_pictures", lambda p: {})
    assert docread._xlsx(path) == now and "picture" not in now


@pytest.mark.parametrize("steps, told", [
    ([_range("B2", *reversed(LINES))], "4 pictures on Q & A did not move with the words: rows 2 to 5 have"),
    ([_range("B2", ["0102", "Tray"], ["0101", "Mug"])], "2 pictures on Q & A did not move with the words: rows 2 to 3 have"),
    ([{"op": "insert_rows", "row": 2}, _range("B2", ["0109", "Cup", 7]), _range("B3", LINES[1], LINES[0])], "rows 3 to 4 have"),
])
def test_photos_beside_other_words_are_told(tmp_path, steps, told):
    assert told in _said(_book(tmp_path), *steps)


@pytest.mark.parametrize("steps", [
    [_range("D2", [1], [2], [3], [4])], [_range("D2", ["80 EGP"], ["90 EGP"])], [_range("B2", *LINES)],
    [{"op": "set_cell", "cell": "C3", "value": "Brass tray"}], [{"op": "set_cell", "cell": "C1", "value": "Product"}],
    [{"op": "insert_rows", "row": 3}, _range("B3", ["0109", "Cup", 7])], [{"op": "delete_rows", "row": 3}],
    [{"op": "add_row", "values": [None, "0109", "Cup", 7]}],
    [_range("C2", ["Tray"], ["Mug"])],                                                          # the code still names the row
    [_range("B3", ["0109", "Cup", 7])], [_range("B2", ["0201", "فنجان"], ["0202", "صينية"], ["0203", "علبة"], ["0204", "مصباح"])],       # other words, none moved
])
def test_photos_that_are_still_right_are_not(tmp_path, steps):
    assert "picture" not in _said(_book(tmp_path), *steps)


@pytest.mark.parametrize("rows, photos, chart, steps", [
    (TITLED, ("A1",), False, [{"op": "set_cell", "cell": "A1", "value": "Price list 2027"}, _range("A4", *reversed(LINES))]),     # a logo
    ([["Invoice 12", "Date: 2 May"], ["Mug", 5]], ("A1",), False, [_range("A1", ["Invoice 13", "Date: 3 May"])]),                    # and one on an invoice
    ([["Photo", "Employee", "Shift"], [None, "Ali", "Morning"], [None, "Mona", "Night"]], ("A2", "A3"), False, [_range("C2", ["Night"], ["Morning"])]),
    ([["Photo", "Status", "Item"], [None, "new", "Mug"], [None, "sold", "Tray"]], ("A2", "A3"), False, [_range("B2", ["sold"], ["hold"])]),
    (TITLED, ("A1", "C1"), False, [{"op": "set_cell", "cell": "A2", "value": "Price list 2026"}, {"op": "set_cell", "cell": "A1", "value": None}]),      # the title put under the logos
    (LIST, (), True, [_range("B2", *reversed(LINES))]), (LIST, ("A3",), False, [_range("B4", LINES[3], LINES[2])])])
def test_a_logo_a_chart_and_rows_without_a_picture(tmp_path, rows, photos, chart, steps):
    assert "picture" not in _said(_book(tmp_path, rows, photos, chart), *steps)
