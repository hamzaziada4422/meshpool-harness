"""edit_office_file keeps formulas honest (audit M50): no silent overwrite, references follow deleted rows."""
from openpyxl import Workbook, load_workbook

from meshpool_harness.agent import office_mcp_server as OM


def _book(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Budget"
    for i, (a, b) in enumerate([("Item", "Amount"), ("Revenue", 100), ("Cost", 40), ("Tax", 10), ("Profit", "=B2-B3-B4"),
                                ("Total", "=SUM(B2:B4)"), ("Check", "=Budget!B5*2")], start=1):
        ws.cell(row=i, column=1, value=a)
        ws.cell(row=i, column=2, value=b)
    other = wb.create_sheet("Other")
    other["A1"] = "=Budget!B5+1"
    p = tmp_path / "b.xlsx"
    wb.save(p)
    return p


def test_a_typed_value_does_not_overwrite_a_formula(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    p = _book(tmp_path)
    msg, failed = OM.edit_office_file(str(p), [{"op": "set_cell", "sheet": "Budget", "cell": "B5", "value": 50}])
    assert failed is True and "replace_formula" in msg
    assert load_workbook(p)["Budget"]["B5"].value == "=B2-B3-B4"


def test_a_typed_value_replaces_a_formula_only_when_asked(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    p = _book(tmp_path)
    OM.edit_office_file(str(p), [{"op": "set_cell", "sheet": "Budget", "cell": "B5", "value": 50, "replace_formula": True}])
    assert load_workbook(p)["Budget"]["B5"].value == 50


def test_set_range_and_clear_cell_leave_formulas_alone(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    p = _book(tmp_path)
    msg, _ = OM.edit_office_file(str(p), [{"op": "set_range", "sheet": "Budget", "start": "B4", "values": [[11], [22]]},
                                          {"op": "clear_cell", "sheet": "Budget", "cell": "B6"}])
    ws = load_workbook(p)["Budget"]
    assert ws["B4"].value == 11 and ws["B5"].value == "=B2-B3-B4" and ws["B6"].value == "=SUM(B2:B4)"
    assert "formulas" in msg


def test_deleting_a_row_moves_references_below_it_and_flags_the_ones_it_hit(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    p = _book(tmp_path)
    msg, _ = OM.edit_office_file(str(p), [{"op": "delete_rows", "sheet": "Budget", "row": 3, "count": 1}])
    wb = load_workbook(p)
    ws = wb["Budget"]
    assert ws["B4"].value == "=B2-#REF!-B3"             # Profit moved up; Cost is gone, Tax is now B3
    assert ws["B5"].value == "=SUM(B2:B3)"              # the range shrinks, as in Excel
    assert ws["B6"].value == "=Budget!B4*2"             # a reference to Profit follows it
    assert wb["Other"]["A1"].value == "=Budget!B4+1"
    assert "Budget!B4" in msg and "#REF!" in msg


def test_a_clean_delete_reports_no_broken_formula(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    p = _book(tmp_path)
    msg, _ = OM.edit_office_file(str(p), [{"op": "delete_rows", "sheet": "Budget", "row": 7, "count": 1}])
    assert "Broken formula" not in msg


def test_no_key_failure_is_one_plain_sentence_without_a_config_path():
    from meshpool_harness.agent import office_jobs as J
    J.JOBS["t-nokey"] = {"done": True, "out": __import__("pathlib").Path("/tmp/t-nokey-out"), "delivered": [], "engine": "sheets", "result": {}, "files": [],
                         "stderr": "error: no API key. Put MESHPOOL_API_KEY=... in /home/u/.local/share/meshpool/meshpool.config"}
    try:
        text, failed = J.report("t-nokey")
    finally:
        J.JOBS.pop("t-nokey", None)
    assert failed is True and "config" not in text.lower() and "/home" not in text and "Settings" in text
