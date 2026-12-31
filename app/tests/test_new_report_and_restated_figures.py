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


# ------------------------------------------------------------------- the same unit, period, company and sign, or a question
def _asks(tmp_path, src, fin=None, **kw):
    """The notes, after looking that nothing was written."""
    from engines.sheets import new_report as N
    got = N.bring_in([fin or _new()], src, str(tmp_path / "out.xlsx"), **kw)
    assert not got["xlsx"] and not (tmp_path / "out.xlsx").exists() and not got["changes"] and not got["fill"], got["notes"]
    said = " ".join(got["notes"])
    assert "?" in said and "prints the same figures" not in said, said
    return said


def _scaled(path, f, unit=None):
    src = _model(path, unit=unit)
    wb = load_workbook(src)
    for r in (4, 5):
        for c in "BC":
            wb["Results"][f"{c}{r}"] = round(wb["Results"][f"{c}{r}"].value * f, 6)
    wb.save(src)
    return src


@pytest.mark.parametrize("f, unit, seems", [(1000, None, "in EGP ("), (0.001, None, "in EGP million"), (1000, "EGP thousand", "in EGP ("), (1000, "EGP", "")])
def test_a_workbook_in_another_unit_than_it_says_is_a_question(f, unit, seems, tmp_path):
    """31 Dec 2026: a model in full pounds without a unit got 11,500 over 11,300,000, and that was called a restated figure."""
    from engines.sheets import new_report as N
    new = P.report("AR 2025.pdf", (2025, 2024), P.change(NEW, **{"Net sales": (12900, 11500), "Cost of sales": (-7900, -6900), "Gross profit": (5000, 4600)}), None)
    if seems:
        assert seems in _asks(tmp_path, _scaled(tmp_path / "m.xlsx", f, unit), new) and "11,300,000" in _asks(tmp_path, _scaled(tmp_path / "m.xlsx", 1000, unit), new)
    else:                                                      # the unit is there: thousands go into full pounds
        got = N.compare(_scaled(tmp_path / "m.xlsx", f, unit), new)
        assert [x["now"] for x in got["changes"]] == [11500000] and [x["now"] for x in got["fill"]] == [12900000, -7900000] and "?" not in " ".join(got["notes"]), got["notes"]


def test_a_workbook_without_a_unit_whose_figures_are_the_printed_ones_needs_no_question(tmp_path):
    from engines.sheets import new_report as N
    got = N.compare(_model(tmp_path / "m.xlsx", unit=None), _new())
    assert [x["now"] for x in got["changes"]] == [11500, -7100] and len(got["fill"]) == 2 and "?" not in " ".join(got["notes"]), got["notes"]


def test_no_unit_and_no_year_in_common_is_a_question(tmp_path):
    src = _model(tmp_path / "m.xlsx", unit=None)
    wb = load_workbook(src)
    wb["Results"]["C4"] = wb["Results"]["C5"] = None
    wb.save(src)
    assert "names no unit" in _asks(tmp_path, src)


def _columns(tmp_path, *heads, half=True):
    src = _model(tmp_path / "m.xlsx")
    wb = load_workbook(src)
    ws = wb["Results"]
    for c, h in zip("BCD", heads):
        ws[f"{c}3"] = h
        for r in (4, 5) if c != "D" and half else ():
            ws[f"{c}{r}"] = round(ws[f"{c}{r}"].value / 2)
    wb.save(src)
    return src


@pytest.mark.parametrize("heads", [("H1 2023", "H1 2024", "H1 2025"), ("1H23", "1H24", "1H25"), ("30 Jun 2023", "30 Jun 2024", "30 Jun 2025"), ("Mar 2023", "Mar 2024", "Mar 2025"), ("Q1 2023", "Q1 2024", "Q1 2025"),
                                   ("30/06/2023", "30/06/2024", "30/06/2025"), ("Jun 2024", "Dec 2024", "Jun 2025")])
def test_a_half_year_column_is_no_year(heads, tmp_path):
    """31 Dec 2026: the full year stood in H1 2025, and H1 2024 was overwritten as restated."""
    said = _asks(tmp_path, _columns(tmp_path, *heads))
    assert heads[0] in said and heads[2] in said, said


def _closing(day, first="for the year ended "):
    """The report with the day its years end on over its columns, or only in its title."""
    fin = _new()
    for p in fin.pages:
        p.columns = [f"{day} {y}" for y in (2025, 2024)] if day else p.columns
    return fin


@pytest.mark.parametrize("day, heads", [("30 June", ("30 Jun 2023", "30 Jun 2024", "30 Jun 2025")), ("31 December", ("31 Dec 2023", "31 Dec 2024", "31 Dec 2025")), ("30 June", ("FY23", "FY24", "FY25")),
                                        ("31 March", ("2022/23", "2023/24", "2024/25")), ("Year ended 30 June", ("Jun-23", "Jun-24", "Jun-25")), ("", ("Dec 2023", "Dec 2024", "Dec 2025")),
                                        ("Twelve months ended 31 December", ("2023A", "2024A", "2025A"))])
def test_a_column_of_the_year_end_of_the_report_is_its_year(day, heads, tmp_path):
    from engines.sheets import new_report as N
    got = N.compare(_columns(tmp_path, *heads, half=False), _closing(day))
    assert [x["cell"] for x in got["changes"]] == ["Results!C4", "Results!C5"] and len(got["fill"]) == 2 and "?" not in " ".join(got["notes"]), got["notes"]


def test_dates_as_headings_are_read_by_their_day_and_their_look(tmp_path):
    import datetime as dt
    from engines.sheets import new_report as N
    for month, day, look, right in ((12, 31, "d mmm yyyy", True), (1, 1, "yyyy", True), (6, 30, "d mmm yyyy", False)):
        src = _columns(tmp_path, *(dt.date(y, month, day) for y in (2023, 2024, 2025)), half=not right)
        wb = load_workbook(src)
        for c in "BCD":
            wb["Results"][f"{c}3"].number_format = look
        wb.save(src)
        if right:
            assert len(N.compare(src, _closing("31 December"))["fill"]) == 2, look
        else:
            _asks(tmp_path, src, _closing("31 December"))


@pytest.mark.parametrize("heads, title", [(("Six months ended 30 June 2025", "Six months ended 30 June 2024"), ""), (("30 June 2025", "30 June 2024"), "Statement of profit or loss for the six months ended 30 June 2025"),
                                          (("2025", "2024"), "قائمة الدخل عن الستة أشهر المنتهية في 30 يونيو 2025")])
def test_a_half_year_report_changes_no_years(heads, title, tmp_path):
    fin = _new()
    fin.pages[0].columns, fin.pages[0].title = list(heads), title
    assert "part of a year" in _asks(tmp_path, _model(tmp_path / "m.xlsx"), fin)


def test_the_balance_sheet_of_a_half_year_report_changes_no_years(tmp_path):
    fin = P.report("H1 2025.pdf", (2025, 2024), None)
    fin.pages[0].columns = ["30 June 2025", "31 December 2024"]
    src = _model(tmp_path / "m.xlsx")
    wb = load_workbook(src)
    for r, (lab, *v) in enumerate((("Inventories", 1300, 1400), ("Trade receivables", 1650, 1700)), 4):
        for c, x in zip((1, 2, 3), (lab, *v)):
            wb["Results"].cell(r, c, x)
    wb.save(src)
    assert "30 June 2025" in _asks(tmp_path, src, fin)


def test_the_plan_beside_the_actuals_is_no_actual(tmp_path):
    from engines.sheets import new_report as N
    said = _asks(tmp_path, _columns(tmp_path, "2023B", "2024B", "2025B"))
    assert "2024B" in said and "plan" in said, said
    got = N.compare(_columns(tmp_path, "2023A", "2024A", "2025E", half=False), _new())
    assert [x["cell"] for x in got["changes"]] == ["Results!C4", "Results!C5"] and not got["fill"] and any("2025E" in n and "?" in n for n in got["notes"]), got["notes"]


def _two_companies(tmp_path, **other):
    src = _model(tmp_path / "m.xlsx")
    wb = load_workbook(src)
    ws = wb.copy_worksheet(wb["Results"])
    ws.title = "Beta"
    for at, v in other.items():
        ws[at] = v
    wb.save(src)
    return src


def test_the_figures_of_another_company_are_not_restated(tmp_path):
    """A sheet for each company, the same lines on both: the report of one says nothing of the other."""
    from engines.sheets import new_report as N
    src = _two_companies(tmp_path, B4=52000, C4=57000, B5=-30000, C5=-33000)
    got = N.compare(src, _new())
    assert {x["cell"].split("!")[0] for x in got["changes"] + got["fill"]} == {"Results"} and any("Beta" in n and "same company" in n and "?" in n for n in got["notes"]), got["notes"]
    got = N.compare(src, _new(), {"Net sales": ["Net sales"]})                                                       # the person says that it is
    assert {x["cell"].split("!")[0] for x in got["changes"] + got["fill"]} == {"Results", "Beta"}


def test_each_sheet_has_its_own_unit_and_currency(tmp_path):
    from engines.sheets import new_report as N
    got = N.compare(_two_companies(tmp_path, A2="EGP", B4=10100000, C4=11300000, B5=-6100000, C5=-6900000), _new())
    assert {x["cell"]: x["now"] for x in got["fill"]} == {"Results!D4": 12900, "Results!D5": -7900, "Beta!D4": 12900000, "Beta!D5": -7900000} and "?" not in " ".join(got["notes"]), got["notes"]
    got = N.compare(_two_companies(tmp_path, A2="USD thousand", B4=330, C4=230, B5=-200, C5=-140), _new())
    assert {x["cell"].split("!")[0] for x in got["changes"] + got["fill"]} == {"Results"} and any("Beta" in n and "USD" in n and "?" in n for n in got["notes"]), got["notes"]


def test_one_figure_in_another_unit_or_with_another_sign_is_asked_about(tmp_path):
    from engines.sheets import new_report as N
    same = P.report("AR 2025.pdf", (2025, 2024), P.change(NEW, **{"Net sales": (12900, 11300), "Cost of sales": (-7900, -6900)}), None)

    def put(**cells):
        def change(wb):
            for at, v in cells.items():
                wb["Results"][at] = v
        return change
    got = N.compare(_with(tmp_path, put(C5=-6900000)), same)
    assert not got["changes"] and got["ask"][0]["cell"] == "Results!C5" and "another unit" in got["ask"][0]["why"], got
    src = _with(tmp_path, put(A7="Operating profit", B7=2600, C7=2900))
    loss = P.report("AR 2025.pdf", (2025, 2024), P.change(NEW, **{"Net sales": (12900, 11300), "Cost of sales": (-7900, -6900), "Operating profit": (2700, -2900)}), None)
    got = N.compare(src, loss)                                 # a profit of 2,900 or a loss of 2,900
    assert not got["changes"] and {x["cell"] for x in got["ask"]} == {"Results!C7", "Results!D7"} and "sign" in got["ask"][0]["why"], got


@needs_office
def test_what_could_not_be_compared_is_not_called_the_same(tmp_path):
    from engines.sheets import new_report as N
    src = _model(tmp_path / "m.xlsx")
    wb = load_workbook(src)
    wb["Results"]["A4"], wb["Results"]["A5"], wb["Results"]["A6"] = "Tickets", "Trains", "Buses"
    wb.save(src)
    said = " ".join(N.compare(src, _new())["notes"])
    assert "prints the same figures" not in said and "Tickets" in said, said


@pytest.mark.parametrize("text", ["H1", "H2 2025", "1. Halbjahr 2025", "Zweites Halbjahr", "الربع الأول 2025", "الربع الرابع", "النصف الثاني 2025", "Quarter ended 31 March 2025", "2e trimestre 2025"])
def test_a_part_of_a_year_is_known_in_each_language(text):
    from engines.sheets.own_lines import short
    assert short(text)


@pytest.mark.parametrize("text", ["2025", "FY2025", "Year ended 30 June 2025", "Twelve months ended 31 December 2025", "Four quarters to 31 March 2025", "السنة المنتهية في 31 ديسمبر 2025", "31 December 2025"])
def test_a_whole_year_is_no_part_of_one(text):
    from engines.sheets.own_lines import short
    assert not short(text)


# --------------------------------------------------------------------- the page of the old figure beside the page of the new one
def _brought(tmp_path, fins, src, name="new.xlsx"):
    """(the rows of the sheet Changes as {(line, year): [cells]}, what the tool says, the file)."""
    from engines.sheets import new_report as N
    got = N.bring_in(fins, str(src), str(tmp_path / name))
    wb = load_workbook(tmp_path / name)
    rows = [[c.value for c in row] for row in wb[[s for s in wb.sheetnames if s.startswith("Changes")][-1]].iter_rows()]
    return {(r[0], r[1]): r for r in rows if r[1] and str(r[1]).startswith("FY")}, " ".join(got["notes"]), tmp_path / name


def _unfilled(path):
    src = _model(path)
    wb = load_workbook(src)
    for at in ("B4", "C4", "B5", "C5"):
        wb["Results"][at] = None
    wb.save(src)
    return src


def _both_places(rows, said):
    for line in ("Net sales", "Cost of sales"):
        r = rows[line, "FY2024"]
        assert "AR 2025.pdf, page 14" in r[6] and re.search(r"AR 2024\.pdf, page 21\b", r[7]), r
        assert re.search(rf"{line} 2024: -?[\d,]+ here \(AR 2024\.pdf, page 21\b[^)]*\), -?[\d,]+ in AR 2025\.pdf, page 14\b", said), said


def test_a_workbook_that_the_first_report_filled_names_both_pages(tmp_path):
    from engines.sheets import new_report as N
    new, old = _two()
    N.bring_in([old], _unfilled(tmp_path / "m.xlsx"), str(tmp_path / "first.xlsx"))
    _both_places(*_brought(tmp_path, [new], tmp_path / "first.xlsx")[:2])


def test_the_older_report_that_came_along_gives_the_page_of_the_old_figure(tmp_path):
    new, old = _two()
    _both_places(*_brought(tmp_path, [old, new], _model(tmp_path / "m.xlsx"))[:2])


def test_a_source_that_names_only_a_note_is_joined_by_the_page_that_the_workbook_has_elsewhere(tmp_path):
    from engines.sheets import new_report as N
    new, old = _two()
    N.bring_in([old], _unfilled(tmp_path / "m.xlsx"), str(tmp_path / "first.xlsx"))
    wb = load_workbook(tmp_path / "first.xlsx")
    ws = wb["Results"]
    ws["E3"] = "Source"
    for r, note in ((4, "note 3"), (5, "note 4")):
        ws.cell(r, 2, OLD[r - 4][2])
        ws.cell(r, 3, OLD[r - 4][1])
        ws.cell(r, 5, note)
    wb.save(tmp_path / "first.xlsx")
    got = [x for x in N.compare(str(tmp_path / "first.xlsx"), new)["changes"] if x["cell"].startswith("Results!")]
    assert len(got) == 2 and all("AR 2024.pdf, page 21" in x["before_from"] and "note" in x["before_from"] for x in got), got


def test_a_source_that_names_the_file_alone_gets_its_page(tmp_path):
    new, old = _two()
    src = _model(tmp_path / "m.xlsx")
    wb = load_workbook(src)
    wb["Results"]["E3"] = "Source"
    for r in (4, 5):
        wb["Results"].cell(r, 5, "AR 2024.pdf")
    wb.save(src)
    _both_places(*_brought(tmp_path, [new, old], src)[:2])


def test_a_figure_that_a_report_replaced_before_is_of_that_report(tmp_path):
    """The row still names the first report: the note that was written with the figure says where it is from."""
    from engines.sheets import new_report as N
    new, old = _two()
    N.bring_in([old], _unfilled(tmp_path / "m.xlsx"), str(tmp_path / "first.xlsx"))
    N.bring_in([new], str(tmp_path / "first.xlsx"), str(tmp_path / "second.xlsx"))
    third = P.report("AR 2026.pdf", (2026, 2024), P.change(NEW, **{"Net sales": (14000, 11700)}), None, first=30)
    rows, _, _ = _brought(tmp_path, [third], tmp_path / "second.xlsx", "third.xlsx")
    r = rows["Net sales", "FY2024"]
    assert "AR 2026.pdf, page 31" in r[6] and "AR 2025.pdf, page 14" in r[7] and "AR 2024.pdf" not in r[7], r


def test_no_page_is_named_that_nothing_proves(tmp_path):
    """Their figure is neither printed in the older report nor has it a source: that is said, and no page is made up."""
    new, old = _two()
    src = _model(tmp_path / "m.xlsx")
    wb = load_workbook(src)
    wb["Results"]["C4"], wb["Results"]["C6"] = 11250, 4400
    wb.save(src)
    rows, said, _ = _brought(tmp_path, [new, old], src)
    assert "AR 2024.pdf" not in rows["Net sales", "FY2024"][7] and "no source" in rows["Net sales", "FY2024"][7], rows
    assert "AR 2024.pdf, page 21" in rows["Cost of sales", "FY2024"][7] and re.search(r"no source[^.]*Net sales 2024", said) and not re.search(r"no source[^.]*Cost of sales", said), said


def test_the_old_page_is_found_across_units_and_not_in_another_currency(tmp_path):
    new, _ = _two()
    in_full = P.report("AR 2024.pdf", (2024, 2023), [(lab, a * 1000, b * 1000) for lab, a, b in OLD], None, units="(EGP)", first=20)
    _both_places(*_brought(tmp_path, [new, in_full], _model(tmp_path / "m.xlsx"))[:2])
    dollars = P.report("AR 2024.pdf", (2024, 2023), OLD, None, units="(USD thousand)", first=20)
    rows, _, _ = _brought(tmp_path, [new, dollars], _model(tmp_path / "m2.xlsx"), "new2.xlsx")
    assert "AR 2024.pdf" not in rows["Net sales", "FY2024"][7], rows


def test_a_figure_that_is_asked_about_names_its_old_page_too(tmp_path):
    new, old = _two()
    new.pages[0].rows[0].cells[1].status = "unsure"
    rows, said, _ = _brought(tmp_path, [new, old], _model(tmp_path / "m.xlsx"))
    assert "hard to read" in rows["Net sales", "FY2024"][7] and "AR 2024.pdf, page 21" in rows["Net sales", "FY2024"][7], rows
    assert "AR 2024.pdf, page 21" in said.partition("Left as they are")[2], said


# ------------------------------------------------------------------------------- a figure stands only under the report that prints it
def _printed_rows(path) -> list:
    """[(file, page, line, {year: figure}, goes into, row)] of the sheet As printed."""
    ws = load_workbook(path)["As printed"]
    years = {c.column: int(c.value[2:]) for c in ws[3] if str(c.value).startswith("FY")}
    return [(r[1].value, r[2].value, r[3].value, {years[c.column]: c.value for c in r if c.column in years and c.value is not None}, r[max(years)].value, r[0].row)
            for r in ws.iter_rows(min_row=4) if r[1].value]


def _only_what_they_print(path, **reports):
    """Every figure on As printed is one that the file named in its row prints for that line and year."""
    for file, page, line, vals, *_ in _printed_rows(path):
        fin = next(f for f in reports.values() if f.path == file)
        p = fin.pages[0]
        row = next(r for r in p.rows if r.label == line)
        for y, v in vals.items():
            assert page == f"page {p.index + 1}" and P.shown(v) == row.cells[[int(c) for c in p.columns].index(y)].pick, (file, page, line, y, v)


def _worked(path, sheet="Results", col="C"):
    ws = D.worked(path)[sheet]
    return [ws[f"{col}{r}"].value for r in (4, 5, 6)]


@needs_office
def test_a_restated_figure_gets_a_row_of_its_own_on_the_sheet_as_printed(tmp_path):
    from engines.sheets import new_report as N
    new, old = _two()
    N.bring_in([old], _unfilled(tmp_path / "m.xlsx"), str(tmp_path / "first.xlsx"))
    before = _printed_rows(tmp_path / "first.xlsx")
    got = N.bring_in([new], str(tmp_path / "first.xlsx"), str(tmp_path / "second.xlsx"))
    after = _printed_rows(tmp_path / "second.xlsx")
    assert after[:len(before)] == before                                                         # the old print stands as it was
    assert [x[:5] for x in after[len(before):]] == [("AR 2025.pdf", "page 14", "Net sales", {2024: 11500}, "Net sales"), ("AR 2025.pdf", "page 14", "Cost of sales", {2024: -7100}, "Cost of sales")]
    _only_what_they_print(tmp_path / "second.xlsx", a=new, b=old)
    wb = load_workbook(tmp_path / "second.xlsx")
    assert wb["Results"]["C4"].value == f"='As printed'!F{after[-2][5]}" and wb["Results"]["B4"].value == "='As printed'!E5"
    assert _worked(tmp_path / "second.xlsx") == [11500, -7100, 4400] and _worked(tmp_path / "second.xlsx", col="B") == [10100, -6100, 4000]
    row = [c.value for c in D.worked(tmp_path / "second.xlsx")["Changes"][5]]
    assert row[2:5] == [11300, 11500, 200] and row[5] == f"F{after[-2][5]} on As printed", row
    assert "below" in D.said(got["notes"]) and wb["As printed"].cell(after[-2][5], 6).number_format == wb["As printed"]["F5"].number_format


@needs_office
def test_a_restated_total_is_set_against_the_new_print(tmp_path):
    from engines.sheets import new_report as N
    new, old = _two()
    new = P.report("AR 2025.pdf", (2025, 2024), P.change(NEW, **{"Net sales": (12900, 11700), "Gross profit": (5000, 4600)}), None)
    N.bring_in([old], _unfilled(tmp_path / "m.xlsx"), str(tmp_path / "first.xlsx"))
    N.bring_in([new], str(tmp_path / "first.xlsx"), str(tmp_path / "second.xlsx"))
    rows = [[c.value for c in r] for r in D.worked(tmp_path / "second.xlsx")["Against the print"].iter_rows(min_row=4)]
    assert [r[1:5] + r[6:8] for r in rows if r[0]] == [["FY2023", 4000, 4000, 0, "OK", "AR 2024.pdf, page 21"], ["FY2024", 4600, 4600, 0, "OK", "AR 2025.pdf, page 14"]], rows
    _only_what_they_print(tmp_path / "second.xlsx", a=new, b=old)


@needs_office
def test_a_second_and_a_third_update_start_from_the_newest_figure(tmp_path):
    from engines.sheets import new_report as N
    new, old = _two()
    N.bring_in([old], _unfilled(tmp_path / "m.xlsx"), str(tmp_path / "1.xlsx"))
    N.bring_in([new], str(tmp_path / "1.xlsx"), str(tmp_path / "2.xlsx"))
    same = P.report("AR 2026.pdf", (2026, 2024), NEW, None, first=30)
    got = N.bring_in([same], str(tmp_path / "2.xlsx"), str(tmp_path / "same.xlsx"))
    assert not got["changes"] and "restated" not in D.said(got["notes"]), got["notes"]
    third = P.report("AR 2026.pdf", (2026, 2024), P.change(NEW, **{"Net sales": (14000, 11700)}), None, first=30)
    got = N.bring_in([third], str(tmp_path / "2.xlsx"), str(tmp_path / "3.xlsx"))
    assert [(x["line"], x["before"], x["now"]) for x in got["changes"]] == [("Net sales", 11500, 11700)] and "AR 2025.pdf, page 14" in got["changes"][0]["before_from"], got["changes"]
    _only_what_they_print(tmp_path / "3.xlsx", a=new, b=old, c=third)
    wb = D.worked(tmp_path / "3.xlsx")
    assert _worked(tmp_path / "3.xlsx") == [11700, -7100, 4600]
    first = next(r for r in wb["Changes"].iter_rows(values_only=True) if r[0] == "Net sales")
    assert first[2:4] == (11300, 11500)                                                         # the list of the update before still says what that one brought


@needs_office
def test_a_workbook_filled_from_two_reports_is_brought_up_to_date_once_for_each_line(tmp_path):
    from engines.sheets import new_report as N
    new, old = _two()
    N.bring_in([old, new], _unfilled(tmp_path / "m.xlsx"), str(tmp_path / "1.xlsx"))
    third = P.report("AR 2026.pdf", (2026, 2025, 2024), [(lab, a + 1000, a + 10 * (lab == "Net sales"), b) for lab, a, b in NEW], None, first=30)
    got = N.bring_in([third], str(tmp_path / "1.xlsx"), str(tmp_path / "2.xlsx"))
    assert [(x["line"], x["year"], x["before"], x["now"]) for x in got["changes"]] == [("Net sales", 2025, 12900, 12910)] and not got["fill"], (got["changes"], got["fill"])
    _only_what_they_print(tmp_path / "2.xlsx", a=new, b=old, c=third)


@needs_office
def test_a_report_in_another_unit_stands_as_printed_and_is_turned_over_in_the_formula(tmp_path):
    from engines.sheets import new_report as N
    _, old = _two()
    new = P.report("AR 2025.pdf", (2025, 2024), [(lab, a * 1000, b * 1000) for lab, a, b in NEW], None, units="(EGP)")
    for unit, k in (("EGP thousand", 1), ("EGP million", 1000)):
        src = _unfilled(tmp_path / "m.xlsx")
        wb = load_workbook(src)
        wb["Results"]["A2"] = unit
        wb.save(src)
        N.bring_in([old], src, str(tmp_path / "1.xlsx"))
        N.bring_in([new], str(tmp_path / "1.xlsx"), str(tmp_path / "2.xlsx"))
        _only_what_they_print(tmp_path / "2.xlsx", a=new, b=old)
        assert _worked(tmp_path / "2.xlsx") == pytest.approx([11500 / k, -7100 / k, 4400 / k])
        assert [c.value for c in D.worked(tmp_path / "2.xlsx")["Changes"][5]][2:5] == pytest.approx([11300, 11500, 200])
        again = N.bring_in([P.report("AR 2026.pdf", (2026, 2024), NEW, None, first=30)], str(tmp_path / "2.xlsx"), str(tmp_path / "3.xlsx"))
        assert not again["changes"] and not again["ask"], again["notes"]


@needs_office
def test_a_cost_printed_without_brackets_keeps_its_sign_in_the_statement(tmp_path):
    from engines.sheets import new_report as N
    _, old = _two()
    new = P.report("AR 2025.pdf", (2025, 2024), [(lab, abs(a), abs(b)) for lab, a, b in NEW], None)
    N.bring_in([old], _unfilled(tmp_path / "m.xlsx"), str(tmp_path / "1.xlsx"))
    N.bring_in([new], str(tmp_path / "1.xlsx"), str(tmp_path / "2.xlsx"))
    _only_what_they_print(tmp_path / "2.xlsx", a=new, b=old)
    assert _worked(tmp_path / "2.xlsx") == [11500, -7100, 4400] and [c.value for c in D.worked(tmp_path / "2.xlsx")["Changes"][6]][2:5] == [-6900, -7100, -200]


@needs_office
def test_a_file_with_a_chart_keeps_the_old_print_too(tmp_path):
    import zipfile
    from openpyxl.chart import BarChart, Reference
    from engines.sheets import new_report as N
    new, old = _two()
    N.bring_in([old], _unfilled(tmp_path / "m.xlsx"), str(tmp_path / "1.xlsx"))
    wb = load_workbook(tmp_path / "1.xlsx")
    c = BarChart()
    c.add_data(Reference(wb["Results"], min_col=2, max_col=4, min_row=6), from_rows=True)
    wb["Results"].add_chart(c, "F3")
    wb.save(tmp_path / "1.xlsx")
    before = _printed_rows(tmp_path / "1.xlsx")
    N.bring_in([new], str(tmp_path / "1.xlsx"), str(tmp_path / "2.xlsx"))
    after = _printed_rows(tmp_path / "2.xlsx")
    assert after[:len(before)] == before and len(after) == len(before) + 2
    _only_what_they_print(tmp_path / "2.xlsx", a=new, b=old)
    assert _worked(tmp_path / "2.xlsx") == [11500, -7100, 4400] and any(n.startswith("xl/charts/") for n in zipfile.ZipFile(tmp_path / "2.xlsx").namelist())


@needs_office
def test_the_source_beside_a_typed_figure_follows_it(tmp_path):
    from engines.sheets import new_report as N
    new, _ = _two()
    src = _model(tmp_path / "m.xlsx")
    wb = load_workbook(src)
    ws = wb["Results"]
    ws["E3"], ws["E4"], ws["E5"], ws["B5"] = "Source", "AR 2024.pdf, page 21", "AR 2024.pdf, page 21", None
    wb.save(src)
    N.bring_in([new], src, str(tmp_path / "2.xlsx"))
    ws = load_workbook(tmp_path / "2.xlsx")["Results"]
    assert ws["E4"].value.startswith("AR 2024.pdf, page 21; C4: AR 2025.pdf, page 14"), ws["E4"].value          # 2023 is still of the first report
    assert "AR 2024.pdf" not in ws["E5"].value and "AR 2025.pdf, page 14" in ws["E5"].value, ws["E5"].value


@needs_office
def test_the_trace_of_a_restated_figure_leads_to_the_new_page_and_the_audit_finds_nothing_wrong(tmp_path):
    from engines.office_kits import tools as KT
    from engines.sheets import new_report as N
    new, old = _two()
    N.bring_in([old], _unfilled(tmp_path / "m.xlsx"), str(tmp_path / "1.xlsx"))
    N.bring_in([new], str(tmp_path / "1.xlsx"), str(tmp_path / "2.xlsx"))
    said = KT.excel_trace(str(tmp_path / "2.xlsx"), "Results!C4")[0]
    assert "AR 2025.pdf" in said and "page 14" in said and "AR 2024.pdf" not in said, said
    text, bad = KT.excel_audit(str(tmp_path / "2.xlsx"))
    assert not bad and "Nothing wrong found" in text, text


# ------------------------------------------------------------------------------------- an empty workbook filled from two reports at once
def _filled(tmp_path, fins, change=None, map=None):
    from engines.sheets import new_report as N
    src = _unfilled(tmp_path / "m.xlsx")
    if change:
        wb = load_workbook(src)
        change(wb)
        wb.save(src)
    got = N.bring_in(fins, src, str(tmp_path / "out.xlsx"), map)
    return got, D.worked(tmp_path / "out.xlsx")


def _changes(wb) -> dict:
    return {(r[0], r[1]): r for r in wb["Changes"].iter_rows(values_only=True) if str(r[1]).startswith("FY")} if "Changes" in wb.sheetnames else {}


@needs_office
def test_two_reports_that_differ_are_told_when_they_fill_a_workbook_together(tmp_path):
    new, old = _two()
    got, wb = _filled(tmp_path, [old, new])
    assert [wb["Results"][c].value for c in ("C4", "C5", "C6")] == [11500, -7100, 4400]
    rows = _changes(wb)
    assert set(rows) == {("Net sales", "FY2024"), ("Cost of sales", "FY2024")}, rows
    r = rows["Net sales", "FY2024"]
    assert r[2:5] == (11300, 11500, 200) and "AR 2025.pdf, page 14" in r[6] and "AR 2024.pdf, page 21" in r[7], r
    said = next(n for n in got["notes"] if "restated" in n)
    assert re.search(r"Net sales 2024: 11,300 in AR 2024\.pdf, page 21, 11,500 in AR 2025\.pdf, page 14", said) and "-7,100" in said and "Gross profit" not in said, said


@needs_office
def test_a_restated_total_and_a_line_of_several_printed_ones_are_told_too(tmp_path):
    new, old = _two()
    new = P.report("AR 2025.pdf", (2025, 2024), P.change(NEW, **{"Net sales": (12900, 11300), "Cost of sales": (-7900, -6900), "Gross profit": (5000, 4400), "Selling expenses": (-900, -870)}), None)
    got, wb = _filled(tmp_path, [new, old], lambda w: w["Results"].cell(5, 1, "Overheads"), {"Overheads": ["Selling expenses", "Administrative expenses"], "Gross profit": "Operating profit"})
    assert set(_changes(wb)) == {("Overheads", "FY2024")} and _changes(wb)["Overheads", "FY2024"][2:4] == (-1500, -1520), _changes(wb)
    new = P.report("AR 2025.pdf", (2025, 2024), P.change(NEW, **{"Net sales": (12900, 11700), "Gross profit": (5000, 4600)}), None)
    _, wb = _filled(tmp_path, [new, old])
    assert _changes(wb)["Gross profit", "FY2024"][2:4] == (4400, 4600)


SAME = P.change(NEW, **{"Net sales": (12900, 11300), "Cost of sales": (-7900, -6900)})


@needs_office
@pytest.mark.parametrize("why", ["the same figures", "in full", "in millions, rounded", "without brackets", "a line moved within one of theirs", "no year in common", "half a year"])
def test_two_reports_that_say_the_same_raise_no_word(why, tmp_path):
    _, old = _two()
    kw, rows, years = {}, SAME, (2025, 2024)
    if why == "in full":
        rows, kw = [(lab, a * 1000 + 3, b * 1000 + 3) for lab, a, b in SAME], {"units": "(EGP)"}
    elif why == "in millions, rounded":
        rows, kw = [(lab, round(a / 1000, 1), round(b / 1000, 1)) for lab, a, b in SAME], {"units": "(EGP million)"}
    elif why == "without brackets":
        rows = [(lab, abs(a), abs(b)) for lab, a, b in SAME]
    elif why == "a line moved within one of theirs":
        rows = P.change(SAME, **{"Selling expenses": (-900, -800), "Administrative expenses": (-700, -700)})
    elif why == "no year in common":
        years, rows = (2026, 2025), NEW
    new = P.report("AR 2025.pdf", years, rows, None, **kw)
    if why == "in millions, rounded":                          # the reader of figures of this file prints whole ones
        for p, (_, *vals) in zip(new.pages[0].rows, rows):
            for c, v in zip(p.cells, vals):
                c.pick = f"({abs(v):.1f})" if v < 0 else f"{v:.1f}"
        new = P.SN.financials_from_pages("AR 2025.pdf", new.pages)
        new.currency = "EGP"
    if why == "half a year":
        new = P.report("H1 2025.pdf", ("Six months ended 30 June 2025", "Six months ended 30 June 2024"), [(lab, a // 2, b // 2) for lab, a, b in SAME], None)
    change = (lambda w: w["Results"].cell(5, 1, "Overheads")) if why == "a line moved within one of theirs" else None
    got, wb = _filled(tmp_path, [new, old], change, {"Overheads": ["Selling expenses", "Administrative expenses"]} if change else None)
    assert "Changes" not in wb.sheetnames and "restated" not in D.said(got["notes"]) and "Hardly" not in D.said(got["notes"]), got["notes"]


@needs_office
def test_two_companies_are_a_question_and_not_restated(tmp_path):
    new, _ = _two()
    other = P.report("Other 2024.pdf", (2024, 2023), [(lab, round(a * 0.37) + 11, round(b * 0.41) + 7) for lab, a, b in OLD], None, first=20)
    got, wb = _filled(tmp_path, [new, other])
    said = D.said(got["notes"])
    assert "Changes" not in wb.sheetnames and "restated" not in said and "same company" in said and "AR 2025.pdf" in said and "Other 2024.pdf" in said and "?" in said, said


@needs_office
def test_a_figure_that_was_hard_to_read_is_told_as_such(tmp_path):
    new, old = _two()
    old.pages[0].rows[0].cells[0].status = "unsure"
    got, _ = _filled(tmp_path, [new, old])
    assert re.search(r"Net sales 2024: 11,300 in AR 2024\.pdf[^;]*hard to read", D.said(got["notes"])), got["notes"]


@needs_office
def test_a_file_with_a_chart_gets_the_list_beside_it_and_the_audit_finds_nothing_wrong(tmp_path):
    from openpyxl.chart import BarChart, Reference
    from engines.office_kits import tools as KT
    new, old = _two()
    _filled(tmp_path, [new, old])
    text, bad = KT.excel_audit(str(tmp_path / "out.xlsx"))
    assert not bad and "Nothing wrong found" in text, text

    def chart(wb):
        c = BarChart()
        c.add_data(Reference(wb["Results"], min_col=2, max_col=4, min_row=6), from_rows=True)
        wb["Results"].add_chart(c, "F3")
    got, _ = _filled(tmp_path, [new, old], chart)
    assert _changes(D.worked(got["beside"]))["Net sales", "FY2024"][2:4] == (11300, 11500)
