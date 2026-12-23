"""H12: finding the formulas without a stored value reads the sheets as a stream, with the answers a whole open gave."""
import re
import tracemalloc
import zipfile

import openpyxl
import pytest
from openpyxl.chart import BarChart, Reference
from openpyxl.worksheet.formula import ArrayFormula

from meshpool_harness import xl_eval, xl_values as XV


def _whole_open(path):
    """The answer from the workbook opened twice in full: what xl_values did before."""
    wf, wv = openpyxl.load_workbook(path), openpyxl.load_workbook(path, data_only=True)
    out = {}
    for ws in wf.worksheets:
        for row in ws.iter_rows():
            for c in row:
                t = getattr(c.value, "text", c.value)
                if isinstance(t, str) and t.startswith("=") and wv[ws.title][c.coordinate].value is None:
                    out[(ws.title, c.coordinate)] = t
    return out


ODD_ROWS = ('<row r="20"><c r="A20"><f t="shared" ref="A20:A23" si="0">B20*2</f><v>4</v></c></row>'
            '<row r="21"><c r="A21"><f t="shared" si="0"/></c><c r="B21" t="str"><f>"a"&amp;"b"</f><v></v></c></row>'
            '<row r="22"><c r="A22"><f t="shared" si="0"/><v>8</v></c><c r="B22" t="b"><f>TRUE()</f><v>0</v></c></row>'
            '<row><c><f>1+1</f></c><c t="inlineStr"><f>"x"</f><is><t>x</t></is></c><c t="e"><f>1/0</f><v>#DIV/0!</v></c></row>')


def _odd(path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "P&L 'الربح'"
    ws.append(["name", 1, 2.5, "=B1+C1", "text", "'=not a formula"])
    ws["F2"].value, ws["F2"].data_type = "=typed text", "s"
    ws["A3"] = ArrayFormula("A3:A5", "=B1:B3*2")
    ws["C4"], ws["D4"], ws["D5"] = "=1", "=2", "=3"
    ws.merge_cells("C4:D5")
    chart = BarChart()
    chart.add_data(Reference(ws, min_col=2, min_row=1, max_row=1))
    wb.create_chartsheet("Chart").add_chart(chart)
    wb.create_sheet("Other")["B7"] = "='P&L ''الربح'''!D1"
    wb.create_sheet("Empty")
    wb.save(path)
    parts = {}
    with zipfile.ZipFile(path) as z:
        for n in z.namelist():
            parts[n] = z.read(n)
    x = parts["xl/worksheets/sheet1.xml"].decode()
    parts["xl/worksheets/sheet1.xml"] = x.replace("</sheetData>", ODD_ROWS + "</sheetData>").encode()
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in parts.items():
            z.writestr(n, b)


def test_the_answers_are_those_of_the_whole_workbook(tmp_path):
    p = tmp_path / "odd.xlsx"
    _odd(p)
    want, got = _whole_open(p), XV._uncached(p)
    assert got == want and list(got) == list(want)
    s = "P&L 'الربح'"
    assert got[(s, "A21")] == "=B21*2" and got[(s, "A3")] == "=B1:B3*2" and got[(s, "C4")] == "=1"
    assert not {(s, c) for c in ("A20", "A22", "B22", "D4", "D5", "F2")} & set(got)


def test_none_for_a_file_that_cannot_be_read_and_for_too_many(tmp_path, monkeypatch):
    bad = tmp_path / "bad.xlsx"
    bad.write_bytes(b"not a workbook")
    assert XV._uncached(bad) is None and XV._uncached(tmp_path / "gone.xlsx") is None
    wb = openpyxl.Workbook()
    for i in range(4):
        wb.active.append([f"={i}+1"])
        wb.create_sheet().append([f"={i}+1"])
    wb.save(tmp_path / "many.xlsx")
    assert len(XV._uncached(tmp_path / "many.xlsx")) == 8
    monkeypatch.setattr(XV, "MAX_FORMULAS", 8)
    assert len(XV._uncached(tmp_path / "many.xlsx")) == 8
    monkeypatch.setattr(XV, "MAX_FORMULAS", 7)
    assert XV._uncached(tmp_path / "many.xlsx") is None and "more than 7 formulas" in XV.skipped_reason(tmp_path / "many.xlsx")


@pytest.fixture
def export(tmp_path):
    p = tmp_path / "export.xlsx"
    wb = openpyxl.Workbook(write_only=True)
    ws = wb.create_sheet("Data")
    for i in range(4000):
        ws.append([i, f"Customer {i}", f"City {i % 50}", i * 3.5, "Paid", i % 7] + (["=SUM(A1:A4000)"] if i == 0 else []))
    wb.save(p)
    return p


def test_a_long_export_is_never_held_whole(export):
    XV._uncached(export)                                                    # imports done
    tracemalloc.start()
    try:
        assert XV._uncached(export) == {("Data", "G1"): "=SUM(A1:A4000)"}
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 3_000_000, peak                                          # opened whole, twice: about 15 MB


def test_the_total_of_an_export_opens_it_once(export, monkeypatch):
    opened, real = [], openpyxl.load_workbook
    monkeypatch.setattr(openpyxl, "load_workbook", lambda *a, **k: opened.append(k) or real(*a, **k))
    monkeypatch.setattr(XV, "_recalculated", lambda *a: pytest.fail("the calculator can do this one"))
    assert XV.values(export) == {("Data", "G1"): 7998000}
    assert opened == [{"data_only": True}]


def test_a_calculation_with_every_formula_given_is_the_same(tmp_path):
    p = tmp_path / "m.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    for i, r in enumerate(([1, "=A1*2", "=B1+B2"], [3, "=A2*2", "=IF(C1>5,\"big\",\"small\")"], [None, "=FOO(1)", "=1/0"])):
        ws.append(r)
    wb.save(p)
    need = XV._uncached(p)
    got = xl_eval.compute(p, need, whole=True)
    assert got == xl_eval.compute(p, need) and got[("Sheet", "C2")] == "big" and len(got) == 5
    assert re.fullmatch(r"#DIV/0!", got[("Sheet", "C3")])
