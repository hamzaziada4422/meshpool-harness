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


# ------------------------------------------------------------------------------------------------- as people have it
def _with(tmp_path, change):
    src = _model(tmp_path / "m.xlsx")
    wb = load_workbook(src)
    change(wb)
    wb.save(src)
    return src


def test_a_figure_in_the_year_of_the_report_is_asked_about_and_a_budget_is_left_alone(tmp_path):
    """12,000 for 2025 can't be restated by the report of 2025: it is a forecast or a first count. A budget of 2024 is no restated 2024."""
    from engines.sheets import new_report as N

    def change(wb):
        wb["Results"]["D4"] = 12000
        b = wb.create_sheet("Budget")
        for r in (["EGP thousand", 2023, 2024], ["Net sales", 10000, 11000]):
            b.append(r)
    got = N.compare(_with(tmp_path, change), _new())
    assert [x["cell"] for x in got["ask"]] == ["Results!D4"] and "?" in " ".join(got["notes"])
    assert {x["cell"] for x in got["changes"]} == {"Results!C4", "Results!C5"} and {x["cell"] for x in got["fill"]} == {"Results!D5"}


def test_a_figure_that_was_hard_to_read_replaces_nothing(tmp_path):
    from engines.sheets import new_report as N
    fin = _new()
    fin.pages[0].rows[0].cells[1].status = "unsure"
    got = N.compare(_model(tmp_path / "m.xlsx"), fin)
    assert [x["cell"] for x in got["changes"]] == ["Results!C5"] and got["ask"][0]["cell"] == "Results!C4" and "hard to read" in got["ask"][0]["why"]


@needs_office
def test_a_file_with_a_chart_keeps_it_and_the_changes_stand_beside_it(tmp_path):
    import zipfile
    from openpyxl.chart import BarChart, Reference
    from engines.sheets import new_report as N

    def change(wb):
        c = BarChart()
        c.add_data(Reference(wb["Results"], min_col=2, max_col=4, min_row=6), from_rows=True)
        wb["Results"].add_chart(c, "F3")
    src = _with(tmp_path, change)
    got = N.update(src, _new(), str(tmp_path / "new.xlsx"))
    with zipfile.ZipFile(src) as a, zipfile.ZipFile(tmp_path / "new.xlsx") as b:
        assert all(b.read(n) == a.read(n) for n in a.namelist() if n.startswith(("xl/charts/", "xl/drawings/")))
    assert load_workbook(tmp_path / "new.xlsx")["Results"]["C4"].value == 11500
    assert got["beside"].endswith("new, changes.xlsx") and "new, changes.xlsx" in D.said(got["notes"]) and "Changes" in load_workbook(got["beside"]).sheetnames


@needs_office
def test_the_audit_finds_nothing_wrong_and_the_trace_leads_to_the_page(tmp_path):
    from engines.office_kits import tools as KT
    from engines.sheets import new_report as N
    N.update(_model(tmp_path / "m.xlsx"), _new(), str(tmp_path / "new.xlsx"))
    text, bad = KT.excel_audit(str(tmp_path / "new.xlsx"))
    assert not bad and "Nothing wrong found" in text, text
    line = next(x for x in KT.excel_trace(str(tmp_path / "new.xlsx"), "Results!C6")[0].splitlines() if "AR 2025.pdf" in x)
    assert "page 14" in line and "11,300" in line, line


@needs_office
def test_an_empty_file_is_spread_and_one_with_figures_is_brought_up_to_date(tmp_path):
    import test_statements_to_their_own_lines as T
    from engines.sheets import new_report as N
    got = N.bring_in([P.report(bs=None)], T.theirs(tmp_path / "ours.xlsx"), str(tmp_path / "a.xlsx"), T.MAP)
    assert "As printed" in load_workbook(tmp_path / "a.xlsx").sheetnames and got["made"]
    got = N.bring_in([_new()], _model(tmp_path / "m.xlsx"), str(tmp_path / "b.xlsx"))
    assert "Changes" in load_workbook(tmp_path / "b.xlsx").sheetnames and got["changes"]


@needs_office
def test_a_file_of_the_persons_with_the_name_of_the_second_file_stays(tmp_path):
    """31 Dec 2026: "new, changes.xlsx" was written over whatever stood there."""
    from openpyxl.chart import BarChart, Reference
    import test_statements_to_their_own_lines as T
    from engines.sheets import new_report as N, own_lines as O

    def chart(path, sheet):
        wb, c = load_workbook(path), BarChart()
        c.add_data(Reference(wb[sheet], min_col=2, max_col=3, min_row=6), from_rows=True)
        wb[sheet].add_chart(c, "F3")
        wb.save(path)
        return str(path)
    mine = Workbook()
    mine.active["A1"] = "my own"
    for name in ("new, changes.xlsx", "lines, as printed.xlsx"):
        mine.save(tmp_path / name)
    got = N.update(chart(_model(tmp_path / "m.xlsx"), "Results"), _new(), str(tmp_path / "new.xlsx"))
    also = O.spread(P.report(bs=None), chart(T.theirs(tmp_path / "t.xlsx"), "Our view"), str(tmp_path / "lines.xlsx"), T.MAP)
    for x, name, sheet in ((got, "new, changes", "Changes"), (also, "lines, as printed", "As printed")):
        assert load_workbook(tmp_path / f"{name}.xlsx").active["A1"].value == "my own"
        assert x["beside"].endswith(f"{name} (2).xlsx") and f"{name} (2).xlsx" in D.said(x["notes"]) and sheet in load_workbook(x["beside"]).sheetnames


@needs_office
def test_a_template_file_becomes_a_workbook_when_it_is_brought_up_to_date(tmp_path):
    """Excel refuses an .xlsx that calls itself a template inside."""
    import zipfile
    from engines.sheets import new_report as N
    wb = load_workbook(_model(tmp_path / "m.xlsx"))
    wb.template = True
    wb.save(tmp_path / "m.xltx")
    for out, kind in (("new.xlsx", "sheet"), ("new.xltx", "template")):
        N.update(str(tmp_path / "m.xltx"), _new(), str(tmp_path / out))
        assert f"spreadsheetml.{kind}.main+xml" in zipfile.ZipFile(tmp_path / out).read("[Content_Types].xml").decode(), out


def test_a_line_that_differs_in_its_brackets_is_the_printed_one_only_when_its_figures_say_so(tmp_path):
    from engines.sheets import new_report as N

    def name(words):
        return lambda wb: wb["Results"].cell(5, 1, words) and None
    new = P.report("AR 2025.pdf", (2025, 2024), P.change(NEW, **{"Cost of sales": (-7900, -6900)}), None)
    got = N.compare(_with(tmp_path, name("Cost of sales (minus)")), new)
    assert {x["cell"] for x in got["fill"]} == {"Results!D4", "Results!D5"} and "?" not in D.said(got["notes"]), got["notes"]
    got = N.compare(_with(tmp_path, name("Cost of sales (exports)")), _new())
    assert {x["cell"] for x in got["changes"]} == {"Results!C4"} and "Cost of sales (exports)" in next(n for n in got["notes"] if "?" in n)
