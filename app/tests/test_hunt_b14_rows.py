"""The rows of a Word table as read_document shows them are the rows the steps of edit_office_file count. Round 14 of the hunt."""
import io

import docx
import pytest
from PIL import Image

from meshpool_harness import docread
from meshpool_harness.agent import office_mcp_server as O

QUOTE = [["Item", "Amount"], ["Bricks", "2,944"], ["Labour", "7,410"], ["", ""], ["Net", "10,354"], ["VAT 20%", "2,070"], ["Total", "12,424"]]


def _photo():
    out = io.BytesIO()
    Image.new("RGB", (60, 40), "navy").save(out, "PNG")
    out.seek(0)
    return out


def _file(tmp_path, rows, merge=()):
    """A table of `rows`, PIC in a cell for a picture."""
    d = docx.Document()
    t = d.add_table(rows=0, cols=max(map(len, rows)))
    for r in rows:
        for c, v in zip(t.add_row().cells, r):
            if v.startswith("PIC"):
                c.paragraphs[0].add_run().add_picture(_photo())
            c.paragraphs[0].add_run(v.removeprefix("PIC"))
    for a, b in merge:
        t.cell(*a).merge(t.cell(*b))
    d.save(tmp_path / "Quote.docx")
    return tmp_path / "Quote.docx"


def _shown(path):
    return [[c.strip() for c in x.strip("|").split("|")] for x in docread.extract(path).splitlines() if x.startswith("|") and "---" not in x]


@pytest.mark.parametrize("rows", [
    QUOTE, [["", ""], *QUOTE], [*QUOTE, ["", ""], ["", ""]], [["Name", "Signature"], *[["", ""]] * 12],
    [["PIC", "PIC"], ["Photo 1", "Photo 2"], ["PIC", "PIC"], ["Photo 3", "Photo 4"]], [["Logo", ""], ["", ""], ["PIC", "Text beside"]]])
def test_every_row_is_shown_under_the_number_the_steps_use(tmp_path, rows):
    p = _file(tmp_path, rows)
    want = [[c.replace("PIC", "[picture]") for c in r] for r in rows]
    assert _shown(p) == want
    steps = [{"op": "set_table_cell", "table": 1, "row": n, "column": 2, "text": f"new {n}"} for n, r in enumerate(want, 1) if r[0] and "[" not in r[0]]
    O.edit_office_file(path=str(p), operations=steps, in_place=True)
    got = docx.Document(p).tables[0].rows
    assert [r.cells[1].text for r in got] == [f"new {n}" if r[0] and "[" not in r[0] else "" if "[" in r[1] else r[1] for n, r in enumerate(want, 1)]


def test_a_caption_goes_with_its_own_row_and_a_new_one_does_not_go_among_the_photos(tmp_path):
    rows = [["PIC", "PIC"], ["Photo 1", "Photo 2"], ["PIC", "PIC"], ["Photo 3", "Photo 4"]]
    p = _file(tmp_path, rows)
    said, _ = O.edit_office_file(path=str(p), operations=[{"op": "add_row", "table": 1, "values": ["Photo 5", ""]}], in_place=True)
    assert [r.cells[0].text for r in docx.Document(p).tables[0].rows] == ["", "Photo 1", "", "Photo 3", "Photo 5"] and "filled" not in said


def test_a_form_is_filled_row_by_row_as_before(tmp_path):
    p = _file(tmp_path, [["Name", "Signature"], *[["", ""]] * 3])
    O.edit_office_file(path=str(p), operations=[{"op": "add_row", "table": 1, "values": [["Ana", ""], ["Bo", ""]]}], in_place=True)
    assert [r.cells[0].text for r in docx.Document(p).tables[0].rows] == ["Name", "Ana", "Bo", ""]


def test_other_tables_read_as_they_did(tmp_path):
    p = _file(tmp_path, [["Item", "Qty", "EUR"], ["Desk", "PIC with a photo", "5"], ["Hall", "", "9"]], merge=[((2, 0), (2, 1))])
    assert _shown(p) == [["Item", "Qty", "EUR"], ["Desk", "with a photo", "5"], ["Hall", "Hall", "9"]]
    assert _shown(_file(tmp_path, [["", ""], ["", ""]])) == []
