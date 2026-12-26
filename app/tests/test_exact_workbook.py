"""One change in a model somebody works with: the cells asked for change, what depends on them is worked out again, and
every other part of the file is the same byte for byte."""
from __future__ import annotations

import re

import pytest

from meshpool_harness.agent import office_mcp_server as O
from tests.exact_book import WORDS, build, held, shown
from tests.exact_parts import differs, parts, says


_BUILT: dict = {}


@pytest.fixture(params=["en", "fr", "ar"])
def model(request, tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    monkeypatch.setattr(O._CALL, "asked", None, raising=False)
    path = tmp_path / "Model.xlsx"
    if request.param not in _BUILT:
        build(path, request.param)
        _BUILT[request.param] = path.read_bytes()
    path.write_bytes(_BUILT[request.param])
    return path, WORDS[request.param]


def edit(path, *ops):
    was = path.read_bytes()
    msg, err = O.edit_office_file(path.name, [dict(o) for o in ops])
    assert not err and "Not done" not in msg and "(edited)" not in msg, msg
    assert [p.name for p in path.parent.glob("*.xls*")] == [path.name]
    return was, msg


def test_an_input_changes_and_the_results_that_read_it(model):
    path, w = model
    before, cells = shown(path), held(path)
    was, _ = edit(path, {"op": "set_cell", "sheet": w["inputs"], "cell": "B3", "value": 0.025})
    assert differs(was, path, exact=True) == {"xl/workbook.xml", "xl/worksheets/sheet1.xml", "xl/worksheets/sheet2.xml"}
    now, after = held(path), shown(path)
    assert {k for k in cells.keys() | now.keys() if cells.get(k) != now.get(k)} == {(w["inputs"], "B3")}
    moved = {k for k in before if before[k] != after[k]}
    assert (w["model"], "B7") in moved and (w["model"], "AR10") in moved and (w["model"], "B13") not in moved and after.keys() == before.keys()
    assert after[(w["model"], "F5")] == pytest.approx(210000.5 * (1 + 0.025 / 12))
    book = parts(path)["xl/workbook.xml"]
    assert b'iterate="1"' in book and says(book.replace(b' fullCalcOnLoad="1"', b"")) == says(parts(was)["xl/workbook.xml"])


def test_an_input_nothing_reads_changes_one_cell_of_one_part(model):
    path, w = model
    was, _ = edit(path, {"op": "set_cell", "sheet": w["model"], "cell": "A12", "value": "Tax memo 2027"})
    assert differs(was, path, exact=True) == {"xl/worksheets/sheet2.xml"}
    a, b = (says(parts(x)["xl/worksheets/sheet2.xml"]).split(b"<c ") for x in (was, path))
    assert len(a) == len(b) and sum(x != y for x, y in zip(a, b)) == 1


def test_a_number_format_adds_a_style_and_moves_none(model):
    path, w = model
    was, _ = edit(path, {"op": "set_format", "sheet": w["inputs"], "range": "B6", "format": '#,##0.0,,"m"'})
    assert differs(was, path, exact=True) == {"xl/styles.xml", "xl/worksheets/sheet1.xml"}
    a, b = (re.findall(rb"<xf .*?(?:/>|</xf>)", says(parts(x)["xl/styles.xml"])) for x in (was, path))
    assert len(b) == len(a) + 1 and b"indexedColors" in parts(path)["xl/styles.xml"] and b"mruColors" in parts(path)["xl/styles.xml"]
    import openpyxl
    c = openpyxl.load_workbook(path)[w["inputs"]]["B6"]
    assert c.number_format == '#,##0.0,,"m"' and c.font.color.rgb == "000000FF" and c.hyperlink.target == "https://example.com/facility"


def test_a_row_put_in_takes_everything_with_it(model):
    path, w = model
    before = shown(path)
    was, _ = edit(path, {"op": "insert_rows", "sheet": w["model"], "row": 5, "count": 2})
    x = parts(path)
    now = shown(path)
    assert {(s, c): v for (s, c), v in before.items() if s == w["inputs"]} == {(s, c): v for (s, c), v in now.items() if s == w["inputs"]}
    assert all(now[(s, re.sub(r"\d+", lambda m: str(int(m.group()) + 2), c))] == v for (s, c), v in before.items()
               if s == w["model"] and int(re.search(r"\d+", c).group()) >= 5 and v is not None)
    assert "E9:AR9" in x["xl/worksheets/sheet1.xml"].decode()                                   # the sparkline
    assert "house style 7" in x["xl/charts/chart1.xml"].decode() and "$11" in x["xl/charts/chart1.xml"].decode()
    assert "Draft for the lenders" in x["xl/drawings/drawing1.xml"].decode() and "<xdr:row>24</xdr:row>" in x["xl/drawings/drawing1.xml"].decode()
    assert {"xl/styles.xml", "xl/tables/table1.xml", "xl/worksheets/sheet3.xml", "xl/theme/theme1.xml"}.isdisjoint(differs(was, path, exact=True))


def test_a_row_put_in_over_the_inputs_moves_the_names_the_note_and_the_sensitivity(model):
    path, w = model
    before = shown(path)
    edit(path, {"op": "insert_rows", "sheet": w["inputs"], "row": 3})
    x = {k: v.decode("utf-8", "replace") for k, v in parts(path).items()}
    assert "!$B$4<" in x["xl/workbook.xml"] and "!$B$7<" in x["xl/workbook.xml"]
    assert 'ref="B14:C14"' in x["xl/worksheets/sheet1.xml"] and 'r1="B5"' in x["xl/worksheets/sheet1.xml"] and 'r2="B4"' in x["xl/worksheets/sheet1.xml"]
    import openpyxl
    ws = openpyxl.load_workbook(path)[w["inputs"]]
    assert ws["B4"].comment.text == "From the broker's letter" and ws.row_dimensions[9].hidden and not ws.row_dimensions[8].hidden
    assert ws["B7"].hyperlink.target == "https://example.com/facility" and str(ws.data_validations.dataValidation[0].sqref) == "B10"
    assert "x14:sparkline" in x["xl/worksheets/sheet1.xml"] and "<xm:sqref>B8" in x["xl/worksheets/sheet1.xml"]
    after = shown(path)
    assert {k: v for k, v in before.items() if k[0] == w["model"]} == {k: v for k, v in after.items() if k[0] == w["model"]}


def test_a_sheet_gets_another_name(model):
    path, w = model
    before = shown(path)
    was, _ = edit(path, {"op": "rename_sheet", "sheet": w["model"], "name": "Model 2027"})
    x = {k: v.decode("utf-8", "replace") for k, v in parts(path).items()}
    assert "'Model 2027'!E7:AR7" in x["xl/worksheets/sheet1.xml"] and "'Model 2027'!" in x["xl/charts/chart1.xml"] and "house style 7" in x["xl/charts/chart1.xml"]
    assert "Print_Titles" in x["xl/workbook.xml"] and w["model"] not in x["xl/workbook.xml"]
    assert "xl/worksheets/sheet2.xml" not in differs(was, path)
    assert {(s if s != w["model"] else "Model 2027", c): v for (s, c), v in before.items()} == shown(path)


def test_a_sheet_and_a_note_are_added_and_nothing_else_moves(model):
    path, w = model
    was, _ = edit(path, {"op": "add_sheet", "name": "Bridge"}, {"op": "set_range", "sheet": "Bridge", "start": "A1", "values": [["EBITDA", f"='{w['model']}'!E9"]]},
                  {"op": "add_comment", "sheet": w["inputs"], "cell": "B4", "text": "Check with the manager"})
    changed = differs(was, path, exact=True)
    assert {"xl/worksheets/sheet2.xml", "xl/worksheets/sheet3.xml", "xl/worksheets/sheet1.xml", "xl/charts/chart1.xml", "xl/drawings/drawing1.xml"}.isdisjoint(changed), changed
    import openpyxl
    wb = openpyxl.load_workbook(path)
    assert [ws.title for ws in wb] == [w["inputs"], w["model"], w["hidden"], "Bridge"] and wb[w["hidden"]].sheet_state == "hidden"
    assert wb[w["inputs"]]["B3"].comment.text == "From the broker's letter" and wb[w["inputs"]]["B4"].comment.text == "Check with the manager"
    assert shown(path)[("Bridge", "B1")] == shown(path)[(w["model"], "E9")]


def test_a_column_put_in_before_the_months_takes_everything_with_it(model):
    path, w = model
    before = shown(path)
    edit(path, {"op": "insert_columns", "sheet": w["model"], "column": "E"})
    x = {k: v.decode("utf-8", "replace") for k, v in parts(path).items()}
    assert "F7:AS7" in x["xl/worksheets/sheet1.xml"] and "$AS$9" in x["xl/charts/chart1.xml"] and "house style 7" in x["xl/charts/chart1.xml"]
    now = shown(path)
    assert now[(w["model"], "AS10")] == before[(w["model"], "AR10")] and now[(w["model"], "B7")] == before[(w["model"], "B7")]
    import openpyxl
    ws = openpyxl.load_workbook(path)[w["model"]]
    assert ws["B7"].value == "=SUM(F7:AS7)" and ws["G5"].value == "=F5*(1+Rent_growth/12)" and ws.column_dimensions["C"].hidden
    assert [str(c.sqref) for c in ws.conditional_formatting] == ["F10:AS10"] and str(ws.print_area).endswith("$AS$13")


def test_a_column_and_a_row_taken_out(model):
    path, w = model
    edit(path, {"op": "delete_columns", "sheet": w["model"], "column": "C"}, {"op": "delete_rows", "sheet": w["model"], "row": 12, "count": 2})
    import openpyxl
    ws = openpyxl.load_workbook(path)[w["model"]]
    assert ws["B7"].value == "=SUM(D7:AQ7)" and not ws.column_dimensions["C"].hidden and ws["A12"].value is None and [str(m) for m in ws.merged_cells.ranges] == ["A2:B2"]
    assert "D7:AQ7" in parts(path)["xl/worksheets/sheet1.xml"].decode()


def test_a_big_model_keeps_every_result_it_showed(tmp_path, monkeypatch):
    """More formulas than meshpool works out for a file made here: the edit put them all in without their results."""
    import openpyxl
    from openpyxl.utils import get_column_letter as L

    from meshpool_harness import xl_values
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    path = tmp_path / "Units.xlsx"
    wb = openpyxl.Workbook()
    wb.active.title = "Inputs"
    wb.active["A1"], wb.active["B1"] = "Growth", 0.03
    for s in ("North", "South"):
        ws = wb.create_sheet(s)
        for r in range(1, 61):
            ws.append([f"Unit {r}", 100 + r, *[f"={L(c - 1)}{r}*(1+Inputs!$B$1/12)" for c in range(3, 55)]])
    wb.save(path)
    xl_values.fill(path, most=10_000, timeout=80)
    before = shown(path)
    was, _ = edit(path, {"op": "set_cell", "sheet": "South", "cell": "B7", "value": 500})
    after = shown(path)
    assert differs(was, path, exact=True) <= {"xl/worksheets/sheet3.xml", "xl/workbook.xml"} and len(before) > 6000 and before.keys() == after.keys()
    assert {(s, c[-1]) for s, c in before if before[(s, c)] != after[(s, c)]} == {("South", "7")}
    edit(path, {"op": "set_cell", "sheet": "Inputs", "cell": "B1", "value": 0.04})
    assert shown(path).keys() == before.keys() and shown(path)[("North", "C1")] == pytest.approx(101 * (1 + 0.04 / 12))


def test_the_words_of_the_three_models_differ():
    assert len({w["model"] for w in WORDS.values()}) == 3
