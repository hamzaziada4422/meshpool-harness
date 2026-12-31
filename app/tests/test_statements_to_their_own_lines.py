"""A report spread to the person's own line items, each total beside the printed one (31 Dec 2026: statements were spread to our lines only).

Door: engines.sheets.own_lines.spread(fins, into, out, map=None). map: {their line: [the printed lines it is made of]}. The result names their
lines and printed lines that found no partner, and printed lines used nowhere or twice; how it is kept is free (build_desk.said)."""
import re

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font

import build_desk as D
import report_pages as P
from engines.forge.common import find_soffice

pytestmark = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
MAP = {"Overheads": ["Selling expenses", "Administrative expenses"], "Tax": ["Income tax"]}
LINES = [("Net sales", None), ("Cost of sales", None), ("Gross profit", "={c}4+{c}5"), ("Overheads", None), ("Operating profit", "={c}6+{c}7"), ("Finance costs", None),
         ("Tax", None), ("Net profit", "={c}8+{c}9+{c}10")]


def theirs(path, lines=LINES, unit="EGP thousand", years=(2024, 2025), rtl=False):
    """Their own sheet: lines down, years across from column B, totals as formulas."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Our view"
    ws["A1"], ws["A2"] = "الشركة" if rtl else "Statements in our lines", unit
    ws.sheet_view.rightToLeft = rtl
    for k, y in enumerate(years):
        ws.cell(3, 2 + k, y)
    for r, (label, f) in enumerate(lines, 4):
        ws.cell(r, 1, label)
        for k in range(len(years)):
            c = ws.cell(r, 2 + k)
            c.number_format = "#,##0"
            if f:
                c.value, c.font = f.format(c="BC"[k]), Font(bold=True)
            else:
                c.font = Font(color="0000FF")
    wb.save(path)
    return str(path)


def _spread(tmp_path, fin=None, lines=LINES, map=MAP, **kw):
    from engines.sheets import own_lines as O
    out = tmp_path / "out.xlsx"
    got = O.spread([fin or P.report()], theirs(tmp_path / "ours.xlsx", lines, **kw), str(out), map=map)
    return D.said(got), out


def _row(wb, label) -> list:
    ws = wb["Our view"]
    r = D.find(ws, label, exact=True).row
    return [ws.cell(r, 2).value, ws.cell(r, 3).value]


def test_equal_lines_find_each_other_and_the_rest_is_asked(tmp_path):
    said, out = _spread(tmp_path, map=None)
    for label in ("Overheads", "Tax", "Selling expenses", "Administrative expenses", "Income tax"):
        assert label in said, (label, said)
    if out.exists():
        wb = D.worked(out)
        assert _row(wb, "Net sales") == [11300, 11500] and _row(wb, "Cost of sales") == [-6900, -7200]


def test_their_lines_are_made_of_the_printed_ones_by_formula(tmp_path):
    _, out = _spread(tmp_path)
    wb, live = D.worked(out), load_workbook(out)
    assert _row(wb, "Overheads") == [-1500, -1600] and _row(wb, "Tax") == [-600, -560] and _row(wb, "Net profit") == [2120, 1940]
    assert _row(live, "Gross profit") == ["=B4+B5", "=C4+C5"]                                        # their formulas stay
    for label in ("Net sales", "Overheads", "Finance costs"):
        assert all(str(v).startswith("=") and "As printed" in v for v in _row(live, label)), _row(live, label)
    printed = live["As printed"]
    line = " | ".join(str(c.value) for c in printed[D.find(printed, "Administrative expenses").row] if c.value is not None)
    assert "report.pdf" in line and re.search(r"(?<!\d)14(?!\d)", line) and "-650" in line and "-700" in line, line


def test_each_total_stands_beside_the_printed_one(tmp_path):
    """Finance costs left out of their view: net profit is 200 away from the printed 1,940, and the workbook says so."""
    lines = [x for x in LINES if x[0] != "Finance costs"]
    lines[-1] = ("Net profit", "={c}8+{c}9")
    said, out = _spread(tmp_path, lines=lines)
    assert "Finance costs" in said, said                                                              # a printed line used nowhere
    wb = D.worked(out)
    beside = [[c.value for c in row] for ws in wb.worksheets for row in ws.iter_rows() if any(c.value == "Net profit" for c in row)]
    assert any({2140, 1940} <= set(v for v in row if isinstance(v, (int, float))) and any(abs(abs(v) - 200) < 1e-6 for v in row if isinstance(v, (int, float))) for row in beside), beside


def test_a_printed_line_used_twice_is_named(tmp_path):
    said, _ = _spread(tmp_path, map={**MAP, "Finance costs": ["Finance costs", "Selling expenses"]})
    assert re.search(r"(?i)twice|more than once", said) and "Selling expenses" in said, said


def test_thousands_go_into_millions(tmp_path):
    _, out = _spread(tmp_path, unit="EGP million")
    wb = D.worked(out)
    assert _row(wb, "Net sales") == pytest.approx([11.3, 11.5]) and _row(wb, "Net profit") == pytest.approx([2.12, 1.94])


def test_an_arabic_report_goes_into_arabic_lines(tmp_path):
    lines = [("الايرادات", None), ("تكلفة المبيعات", None), ("مجمل الربح", "={c}4+{c}5")]              # written without the hamza
    fin = P.report("تقرير.pdf", pl=P.AR, bs=None, units="(بالألف جنيه مصري)", east=True)
    _, out = _spread(tmp_path, fin, lines, None, unit="ألف جنيه", rtl=True)
    wb = D.worked(out)
    assert _row(wb, "الايرادات") == [11300, 11500] and _row(wb, "مجمل الربح") == [4400, 4300]


# ------------------------------------------------------------------------------------------ right files: nothing is raised
def test_a_clean_match_raises_nothing(tmp_path):
    lines = [(lab, None) for lab, *_ in P.PL]
    fin = P.report(bs=None)
    said, out = _spread(tmp_path, fin, lines, None)
    assert "?" not in said, said
    assert _row(D.worked(out), "Net profit") == [2120, 1940]


def test_rounding_by_one_unit_of_the_print_is_no_difference(tmp_path):
    """The parts add up to 1,939 where 1,940 is printed: the print rounds each line by itself."""
    pl = P.change(P.PL, **{"Finance costs": (-201, -180)})
    said, out = _spread(tmp_path, P.report(pl=pl, bs=None))
    assert "?" not in said, said
    wb = D.worked(out)
    assert _row(wb, "Net profit")[1] == 1939
    assert not [c.coordinate for c in D.cells(wb) if str(c.value).strip().lower() == "check"]


def test_a_file_that_would_be_damaged_is_filled_and_the_print_goes_beside_it(tmp_path):
    """Parts that openpyxl drops: their file gets values and keeps every part, "As printed" is a workbook of its own, and that is said."""
    import zipfile
    from engines.sheets import own_lines as O
    src = theirs(tmp_path / "ours.xlsx")
    with zipfile.ZipFile(src, "a") as z:
        z.writestr("customXml/item1.xml", '<?xml version="1.0"?><plan xmlns="urn:example:plan"/>')
    said = D.said(O.spread([P.report()], src, str(tmp_path / "out.xlsx"), map=MAP))
    with zipfile.ZipFile(tmp_path / "out.xlsx") as z:
        assert "customXml/item1.xml" in z.namelist()
    assert _row(D.worked(tmp_path / "out.xlsx"), "Net sales") == [11300, 11500]
    others = [p for p in tmp_path.glob("*.xlsx") if p.name not in ("ours.xlsx", "out.xlsx")]
    assert len(others) == 1 and "As printed" in load_workbook(others[0]).sheetnames and others[0].name in said, (others, said)
