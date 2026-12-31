"""Several main results stand on the one sheet Cases, one below the other (31 Dec 2026: excel_cases for a second result took the first one's away, and
two results meant two files with a sheet each). A second run for the same result takes the place of its own part only.

Door: the office tool excel_cases, run on the copy that it made before."""
import pytest
from openpyxl import load_workbook

import build_desk as D
from engines.forge.common import find_soffice
from test_excel_cases import CASES, shop

pytestmark = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
COST = [{"input": "Inputs!B4", "low": 700, "high": 900, "reason": "=the ledger of two years, the longest reason that stands on this sheet so that it takes more than one line of it in the column where reasons are"}]


def _two(tmp_path, name="shop.xlsx"):
    shop().save(tmp_path / name)
    for out, src, result, cases in (("one.xlsx", name, "Summary!B1", CASES), ("two.xlsx", "one.xlsx", "Model!B3", COST)):
        text, bad = D.office("excel_cases", tmp_path, path=src, output=out, result=result, cases=cases)
        assert not bad, text
    return tmp_path / "two.xlsx"


def _parts(ws) -> list:
    """[(the row, the title)] of each part: a title stands two rows over the line that says whether the figures still fit."""
    return [(c.row - 2, ws.cell(c.row - 2, 1).value) for row in ws.iter_rows(max_col=1) for c in row if "figures fit" in str(c.value) or "has changed since" in str(c.value)]


def _look(ws, first, last) -> list:
    return [[(c.value if c.data_type != "f" else "formula", c.number_format, c.font.b, c.hyperlink.location if c.hyperlink else None, bool(c.quotePrefix)) for c in row[:6]] for row in ws.iter_rows(min_row=first, max_row=last)]


def test_a_second_result_stands_under_the_first(tmp_path):
    out = _two(tmp_path)
    one, two = load_workbook(tmp_path / "one.xlsx"), load_workbook(out)
    assert two.sheetnames == ["Inputs", "Model", "Summary", "Cases"]
    parts = _parts(D.worked(out)["Cases"])
    assert [t.split(":")[0] for _, t in parts] == ["Profit 2027", "Fixed cost"], parts
    end = one["Cases"].max_row
    assert _look(one["Cases"], 1, end) == _look(two["Cases"], 1, end)                       # the first part is as it was
    assert parts[1][0] > end


def test_each_part_says_by_itself_whether_it_still_fits(tmp_path):
    out = _two(tmp_path)
    wb = load_workbook(out)
    wb["Inputs"]["B2"] = 11                                                                  # the price: profit moves, the cost doesn't
    wb.save(tmp_path / "moved.xlsx")
    ws = D.worked(tmp_path / "moved.xlsx")["Cases"]
    said = [str(ws.cell(r + 2, 1).value) for r, _ in _parts(ws)]
    assert "run again" in said[0] and "fit the workbook" in said[1], said


def test_a_run_for_the_first_result_replaces_its_part_and_keeps_the_place(tmp_path):
    out = _two(tmp_path)
    text, bad = D.office("excel_cases", tmp_path, path="two.xlsx", output="three.xlsx", result="Summary!B1", cases=[{**CASES[0], "low": 5, "reason": "a third offer"}])
    assert not bad, text
    ws = D.worked(tmp_path / "three.xlsx")["Cases"]
    assert [t.split(":")[0] for _, t in _parts(ws)] == ["Profit 2027", "Fixed cost"]
    words = D.words_of(ws)
    assert "a third offer" in words and "the weakest and the best year" not in words and "the ledger of two years" in words
    before, after = load_workbook(out)["Cases"], load_workbook(tmp_path / "three.xlsx")["Cases"]
    a, z = (_parts(D.worked(p)["Cases"])[1][0] for p in (out, tmp_path / "three.xlsx"))
    n = before.max_row - a
    assert a != z and _look(before, a, a + n) == _look(after, z, z + n)                      # moved up as a whole
    said = [str(ws.cell(r + 2, 1).value) for r, _ in _parts(ws)]
    assert all("fit the workbook" in s for s in said), said


def test_a_reason_of_a_kept_part_is_still_seen_whole(tmp_path):
    ws = load_workbook(_two(tmp_path))["Cases"]
    from engines.sheets.cases import _kit
    K = _kit()
    for row in ws.iter_rows():
        for c in row:
            if isinstance(c.value, str) and c.alignment.wrap_text and c.data_type != "f" and c.coordinate not in ws.merged_cells:
                assert ws.row_dimensions[c.row].height >= 15 * K._rows(c.value, ws.column_dimensions[c.column_letter].width - 1), c.coordinate


def test_a_sheet_of_cases_from_before_keeps_its_part(tmp_path):
    """Files made before this have one part and the same hidden name."""
    out = _two(tmp_path)
    wb = load_workbook(tmp_path / "one.xlsx")
    assert "meshpool_cases" in wb.defined_names and len([n for n in wb.defined_names if n.startswith("meshpool")]) == 1
    assert out.exists()


def test_the_answer_and_the_audit_stay_quiet_with_two_parts(tmp_path):
    from engines.sheets import audit
    out = _two(tmp_path)
    assert not [f for f in audit.report(str(out))["findings"] if str(f.get("where", "")).startswith("Cases")]
    text, bad = D.office("excel_cases", tmp_path, path="two.xlsx", output="x.xlsx", cases=CASES)
    assert not bad and "Profit 2027 (Summary!B1)" in text, text


def test_an_arabic_workbook_keeps_both_parts_too(tmp_path):
    wb = shop()
    for ws in wb.worksheets:
        ws.sheet_view.rightToLeft = True
    wb.save(tmp_path / "a.xlsx")
    for out, src, result, cases in (("one.xlsx", "a.xlsx", "Summary!B1", CASES), ("two.xlsx", "one.xlsx", "Model!B3", COST)):
        text, bad = D.office("excel_cases", tmp_path, path=src, output=out, result=result, cases=cases)
        assert not bad, text
    ws = load_workbook(tmp_path / "two.xlsx")["الحالات"]
    assert ws.sheet_view.rightToLeft and D.words_of(ws).count("الحالة المنخفضة والحالة المرتفعة") == 2
