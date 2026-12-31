"""A newer report that prints another figure for a year than the older one did, and a workbook that a new report brings up to date (31 Dec 2026:
11,300 became 11,500 and nobody was told).

Doors: scanned.merge_financials and Financials.restated, scanned.build_spread; engines.sheets.new_report.compare(workbook, fin) and
new_report.update(workbook, fin, out), which writes a sheet Changes."""
import re

import pytest
from openpyxl import Workbook, load_workbook

import build_desk as D
import report_pages as P
from engines.forge.common import find_soffice
from engines.sheets import scanned as SN

needs_office = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
OLD = P.change(P.PL, **{"Net sales": (11300, 10100), "Cost of sales": (-6900, -6100), "Gross profit": (4400, 4000), "Selling expenses": (-850, -800), "Administrative expenses": (-650, -600),
                        "Operating profit": (2900, 2600), "Finance costs": (-180, -160), "Profit before tax": (2720, 2440), "Income tax": (-600, -540), "Net profit": (2120, 1900)})
NEW = P.change(P.PL, **{"Net sales": (12900, 11500), "Cost of sales": (-7900, -7100), "Gross profit": (5000, 4400)})       # 2024: 11,300 became 11,500


def _two():
    return P.report("AR 2025.pdf", (2025, 2024), NEW, None), P.report("AR 2024.pdf", (2024, 2023), OLD, None, first=20)


def _restated(fin) -> str:
    return D.said(getattr(fin, "restated", None) or [])


# ------------------------------------------------------------------------------------------- two reports, one history
def test_a_restated_figure_is_kept_with_both_places():
    new, old = _two()
    m = SN.merge_financials(new, [old])
    assert m.value("revenue", 2024) == 11500 and m.value("revenue", 2023) == 10100                    # the newer print is used, as before
    said = _restated(m)
    for word in ("11300", "11500", "2024", "AR 2024.pdf", "AR 2025.pdf", "21", "14"):
        assert word in said.replace(".0", ""), (word, said)
    assert "7100" in said.replace(".0", "") and "4400" not in said.replace(".0", "")                  # cost of sales too, gross profit is the same


@needs_office
def test_the_spread_shows_what_was_restated(tmp_path):
    new, old = _two()
    p = SN.build_spread(SN.merge_financials(new, [old]), tmp_path / "s.xlsx")["path"]
    rows = [" | ".join(str(c.value) for c in row if c.value is not None) for ws in D.worked(p).worksheets for row in ws.iter_rows()]
    hit = [r for r in rows if "11300" in r.replace(".0", "") and "11500" in r.replace(".0", "") and "AR 2024.pdf" in r and "AR 2025.pdf" in r]
    assert hit and "2024" in hit[0], rows


def test_a_line_that_is_no_standard_line_is_compared_too_and_a_doubtful_reading_is_told():
    new, old = _two()
    for f, v in ((new, (90, 75)), (old, (60, 55))):
        f.pages[0].rows += P.page(0, "pl", [("Impairment of goodwill", *v)], (0, 0), "", "").rows
    new.pages[0].rows[-1].cells[1].status = "unsure"
    m = SN.merge_financials(new, [old])
    x = next(x for x in m.restated if x["line"] == "Impairment of goodwill")
    assert (x["year"], x["before"], x["now"], x["sure"]) == (2024, 60, 75, False)


@needs_office
def test_each_line_of_two_reports_says_which_file_its_page_is_of(tmp_path):
    new, old = _two()
    ws = load_workbook(SN.build_spread(SN.merge_financials(new, [old]), tmp_path / "s.xlsx")["path"])["Historicals"]
    said = [c.value for row in ws.iter_rows() for c in row if isinstance(c.value, str) and "page 14" in c.value and "page 21" in c.value]
    assert said and all("AR 2025.pdf page 14" in t and "AR 2024.pdf page 21" in t for t in said if t.startswith("AR")), said
    assert not [c.coordinate for row in ws.iter_rows() for c in row if "$" in c.number_format]        # the reports are in EGP


@pytest.mark.parametrize("why", ["the same figures", "another unit", "rounded in the print", "signs turned"])
def test_figures_that_say_the_same_are_not_called_restated(why, tmp_path):
    same = P.change(P.PL, **{lab: (0, vals[0]) for lab, *vals in OLD})
    if why == "another unit":                                                       # printed in full pounds
        new = P.report("AR 2025.pdf", (2025, 2024), [(lab, a * 1000, b * 1000) for lab, a, b in P.change(same, **{"Net sales": (12900, 11300)})], None, units="(EGP)")
    elif why == "rounded in the print":                                             # in millions, one place lost
        new = P.report("AR 2025.pdf", (2025, 2024), [(lab, round(a / 1000), round(b / 1000)) for lab, a, b in P.change(same, **{"Net sales": (12900, 11300)})], None, units="(EGP million)")
    elif why == "signs turned":                                                     # costs printed without brackets
        new = P.report("AR 2025.pdf", (2025, 2024), [(lab, abs(a), abs(b)) for lab, a, b in same], None)
    else:
        new = P.report("AR 2025.pdf", (2025, 2024), same, None)
    m = SN.merge_financials(new, [P.report("AR 2024.pdf", (2024, 2023), OLD, None)])
    assert not m.restated, m.restated


# ---------------------------------------------------------------------------------- a workbook and the report that arrives
def _model(path, unit="EGP thousand", column=True, sign=1):
    """Their model: the years 2023 and 2024 filled, a blank column for 2025, a margin that reads them."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Results"
    ws["A1"], ws["A2"] = "Results", unit
    years = [2023, 2024, *([2025] if column else [])]
    ws.append(["Line", *years])
    for lab in ("Net sales", "Cost of sales"):
        vals = next([b, a] for n, a, b in OLD if n == lab)
        ws.append([lab, *(v * (sign if v < 0 else 1) for v in vals)])
    op = "+" if sign == 1 else "-"
    ws.append(["Gross profit", *(f"={c}4{op}{c}5" for c in "BCD"[:len(years)])])
    s = wb.create_sheet("Summary")
    s["A1"], s["B1"] = "Gross profit 2024", "=Results!C6"
    wb.save(path)
    return str(path)


def _new():
    return P.report("AR 2025.pdf", (2025, 2024), NEW, None)


def test_the_figures_that_changed_are_listed(tmp_path):
    from engines.sheets import new_report as N
    said = D.said(N.compare(_model(tmp_path / "m.xlsx"), _new())).replace(".0", "")
    for word in ("11300", "11500", "-6900", "-7100", "Net sales", "AR 2025.pdf", "14", "Results!C4"):
        assert word in said, (word, said)


@needs_office
def test_the_new_period_is_filled_and_the_changes_stand_on_a_sheet(tmp_path):
    from engines.sheets import new_report as N
    src, out = _model(tmp_path / "m.xlsx"), tmp_path / "new.xlsx"
    before = open(src, "rb").read()
    N.update(src, _new(), str(out))
    assert open(src, "rb").read() == before
    wb = D.worked(out)
    ws = wb["Results"]
    assert [ws[c].value for c in ("D4", "D5", "D6")] == [12900, -7900, 5000] and [ws[c].value for c in ("C4", "C5", "C6")] == [11500, -7100, 4400]
    rows = [" | ".join(str(c.value) for c in row if c.value is not None) for row in wb["Changes"].iter_rows()]
    line = next(r for r in rows if "Net sales" in r and "11300" in r.replace(",", ""))
    assert "11500" in line and "AR 2025.pdf" in line and "14" in line, line


@needs_office
def test_the_move_of_the_main_results_is_told(tmp_path):
    from engines.sheets import new_report as N
    src, out = _model(tmp_path / "m.xlsx"), tmp_path / "new.xlsx"
    N.update(src, P.report("AR 2025.pdf", (2025, 2024), P.change(NEW, **{"Cost of sales": (-7900, -6900), "Gross profit": (5000, 4600)}), None), str(out))
    rows = [[c.value for c in row] for row in D.worked(out)["Changes"].iter_rows()]
    assert any(4400 in r and 4600 in r and any("Gross profit" in str(v) for v in r) for r in rows), rows


def test_a_missing_column_is_said_and_not_added(tmp_path):
    from engines.sheets import new_report as N
    src, out = _model(tmp_path / "m.xlsx", column=False), tmp_path / "new.xlsx"
    said = D.said(N.update(src, _new(), str(out)))
    assert "2025" in said and re.search(r"(?i)column", said), said
    assert load_workbook(out)["Results"].max_column == 3


# ------------------------------------------------------------------------------------------ right files: nothing is raised
@pytest.mark.parametrize("why", ["the same figures", "signs turned", "rounded in the print"])
def test_a_report_that_says_the_same_changes_nothing(why, tmp_path):
    from engines.sheets import new_report as N
    new = P.report("AR 2025.pdf", (2025, 2024), P.change(NEW, **{"Net sales": (12900, 11300), "Cost of sales": (-7900, -6900)}), None)
    if why == "rounded in the print":
        new = P.report("AR 2025.pdf", (2025, 2024), [(lab, round(a / 1000), round(b / 1000)) for lab, a, b in P.change(NEW, **{"Net sales": (12900, 11300), "Cost of sales": (-7900, -6900)})], None, units="(EGP million)")
    said = D.said(N.compare(_model(tmp_path / "m.xlsx", sign=-1 if why == "signs turned" else 1), new))
    assert "Results!C4" not in said and "Results!C5" not in said and "?" not in said, said


def test_another_currency_is_a_question_and_nothing_is_changed(tmp_path):
    from engines.sheets import new_report as N
    src, out = _model(tmp_path / "m.xlsx", unit="USD thousand"), tmp_path / "new.xlsx"
    said = D.said(N.update(src, _new(), str(out)))
    assert "?" in said and "USD" in said and "EGP" in said, said
    ws = load_workbook(out if out.exists() else src)["Results"]
    assert ws["C4"].value == 11300 and ws["D4"].value is None
