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


# ------------------------------------------------------------------------------------------------- as people have it
def test_costs_printed_without_brackets_go_in_as_their_totals_need_them(tmp_path):
    """The print takes costs off without a bracket; "Cost of sales (minus)" is added up in their file, another file takes "Costs" off."""
    fin = P.report(pl=[(lab, abs(a), abs(b)) for lab, a, b in P.PL], bs=None)
    added = [(f"{lab} (minus)" if lab in ("Cost of sales", "Finance costs") else lab, f) for lab, f in LINES]
    _, out = _spread(tmp_path, fin, added)
    wb = D.worked(out)
    assert _row(wb, "Cost of sales (minus)") == [-6900, -7200] and _row(wb, "Net profit") == [2120, 1940]
    taken_off = [("Net sales", None), ("Cost of sales", None), ("Gross profit", "={c}4-{c}5"), ("Overheads", None), ("Operating profit", "={c}6-{c}7")]
    said, out = _spread(tmp_path, P.report(bs=None), taken_off, {"Overheads": MAP["Overheads"]})                   # printed with brackets
    wb = D.worked(out)
    assert _row(wb, "Overheads") == [1500, 1600] and _row(wb, "Operating profit") == [2900, 2700]


def test_years_that_are_counted_back_and_two_reports(tmp_path):
    from engines.sheets import own_lines as O
    old = P.report("AR 2024.pdf", (2024, 2023), P.change(P.PL, **{"Net sales": (11300, 10100)}), None, first=20)
    src = theirs(tmp_path / "t.xlsx", LINES[:2], years=("FY-2", "FY-1", "FY"))
    O.spread([old, P.report(bs=None)], src, str(tmp_path / "out.xlsx"))
    ws = D.worked(tmp_path / "out.xlsx")["Our view"]
    assert [ws.cell(4, c).value for c in (2, 3, 4)] == [10100, 11300, 11500]
    live = load_workbook(tmp_path / "out.xlsx")
    row = int(re.search(r"\d+$", live["Our view"]["B4"].value)[0])
    assert live["As printed"].cell(row, 2).value == "AR 2024.pdf"


def test_another_currency_is_a_question_and_nothing_is_written(tmp_path):
    said, out = _spread(tmp_path, unit="USD thousand")
    assert "?" in said and "USD" in said and "EGP" in said and not out.exists(), said


def test_the_same_words_twice_are_told_apart_by_their_total(tmp_path):
    bs = [("Borrowings", 1600, 1700), ("Total non-current liabilities", 1600, 1700), ("Borrowings", 400, 300), ("Total current liabilities", 400, 300)]
    said, out = _spread(tmp_path, P.report(pl=None, bs=bs), [("Long-term debt", None), ("Bank debt due", None)],
                        {"Long-term debt": ["Borrowings (Total non-current liabilities)"], "Bank debt due": ["Borrowings (Total current liabilities)"]})
    wb = D.worked(out)
    assert _row(wb, "Long-term debt") == [1700, 1600] and _row(wb, "Bank debt due") == [300, 400] and "?" not in said, said


def test_an_empty_line_that_a_total_reads_is_told(tmp_path):
    """EBITDA is no printed total: without depreciation it is too small, and nothing but this sentence says so."""
    lines = [*LINES, ("Depreciation", None), ("EBITDA", "={c}8+{c}12")]
    said, _ = _spread(tmp_path, P.report(bs=None), lines)
    assert "Depreciation" in said and re.search(r"without them[^.]*EBITDA", said), said


def test_the_audit_and_the_trace_find_nothing_wrong_in_the_result(tmp_path):
    from engines.office_kits import tools as KT
    _, out = _spread(tmp_path)
    text, bad = KT.excel_audit(str(out))
    assert not bad and "Nothing wrong found" in text and "question" not in text.split("Checked")[0], text
    line = next(x for x in KT.excel_trace(str(out), "Our view!C7")[0].splitlines() if "source:" in x)
    assert "report.pdf" in line and "page 14" in line, line


def test_a_year_that_holds_only_a_part_of_the_line_is_told(tmp_path):
    """The older report has one line for both kinds of expenses under another name: 800 alone would pass for the overheads of 2023."""
    from engines.sheets import own_lines as O
    old = P.report("AR 2024.pdf", (2024, 2023), [r if r[0] != "Administrative expenses" else ("Office costs", -650, -600) for r in P.change(P.PL, **{"Selling expenses": (-850, -800)})], None, first=20)
    src = theirs(tmp_path / "t.xlsx", [("Net sales", None), ("Overheads", None)], years=(2023, 2024))
    notes = O.spread([P.report(bs=None), old], src, str(tmp_path / "out.xlsx"), MAP)["notes"]
    line = next(n for n in notes if "holds only" in n)
    assert "Overheads 2023" in line and "Selling expenses" in line and "Administrative expenses" in line and "AR 2024.pdf" in line and "2024 holds" not in line, notes


@pytest.mark.parametrize("words", ['=HYPERLINK("http://evil.example","Net sales")', "=1+1", "Net\x0c sales, other"])
def test_what_a_page_prints_is_never_a_formula(words, tmp_path):
    """31 Dec 2026: a printed label that begins with "=" stood on As printed as a live formula, and one with a page break in it stopped the work."""
    from engines.sheets import new_report as N
    pl = [(words, 11500, 11300), *P.PL[1:]]
    said, out = _spread(tmp_path, P.report(pl=pl, bs=None), LINES, {**MAP, "Net sales": [words]})
    wb = load_workbook(out)
    hit = [c for ws in wb for row in ws.iter_rows() for c in row if str(c.value).startswith(words[:3]) and c.coordinate[0] == "D" and ws.title == "As printed"]
    assert hit and hit[0].data_type == "s" and _row(D.worked(out), "Gross profit") == [4400, 4300]
    src = theirs(tmp_path / "held.xlsx", LINES, years=(2023, 2024, 2025)[:2])
    wb = load_workbook(src)
    for r, v in ((4, 11000), (5, -6900)):
        wb["Our view"].cell(r, 3, v)
    wb.save(src)
    N.update(src, P.report(pl=pl, bs=None), str(tmp_path / "new.xlsx"), {**MAP, "Net sales": [words]})
    row = next(row for row in load_workbook(tmp_path / "new.xlsx")["Changes"].iter_rows() if row[0].value == "Net sales" and row[2].value == 11000)
    assert row[6].data_type == "s" and "page 14" in row[6].value


def test_the_name_of_a_file_is_never_a_formula(tmp_path):
    _, out = _spread(tmp_path, P.report("=1+1.pdf", bs=None))
    assert not [c.coordinate for ws in load_workbook(out) for row in ws.iter_rows() for c in row if c.data_type == "f" and "pdf" in str(c.value)]


# ------------------------------------------------------------------------------------------------- what stands in brackets
DEBT = [("Trade receivables", 1800, 1700), ("Borrowings (non-current)", 1600, 1700), ("Trade payables", 900, 800)]


@pytest.mark.parametrize("label", ["Borrowings (current)", "Trade payables (related parties)", "Trade receivables (Egypt)", "Trade payables (Level 3)", "Borrowings"])
def test_a_line_whose_brackets_say_something_else_is_asked_about(label, tmp_path):
    """31 Dec 2026: "Borrowings (current)" got the non-current ones, and "Trade payables (related parties)" all payables, without a word."""
    printed = [x for x in DEBT if x[0].split(" (")[0] == label.split(" (")[0]]
    said, out = _spread(tmp_path, P.report(pl=None, bs=DEBT), [("Cash", None), (label, None), ("Sum", "={c}4+{c}5")], None)
    assert _row(load_workbook(out), label) == [None, None] and label in said and printed[0][0] in said and "?" in said, said


@pytest.mark.parametrize("theirs_, printed", [("Trade payables (note 12)", "Trade payables"), ("Trade payables", "Trade payables (12)"), ("Trade payables (EGP thousand)", "Trade payables"),
                                              ("Trade payables (Notes 3, 12)", "Trade payables (note 14)"), ("الموردون (إيضاح 12)", "الموردون"), ("Trade payables (related parties)", "Trade payables (related parties)")])
def test_a_note_or_a_unit_in_brackets_is_the_same_line(theirs_, printed, tmp_path):
    said, out = _spread(tmp_path, P.report(pl=None, bs=[(printed, 900, 800)]), [(theirs_, None)], None)
    assert _row(D.worked(out), theirs_) == [800, 900] and "?" not in said, said


def test_brackets_that_a_printed_total_proves_are_the_same_line(tmp_path):
    """Their total comes to the printed one only with this figure in it, so "Trade payables (suppliers)" is what the print calls trade payables."""
    bs = [("Trade payables", 900, 800), ("Accrued expenses", 300, 250), ("Total current liabilities", 1200, 1050)]
    lines = [("Trade payables (suppliers)", None), ("Accrued expenses", None), ("Total current liabilities", "={c}4+{c}5")]
    said, out = _spread(tmp_path, P.report(pl=None, bs=bs), lines, None)
    assert _row(D.worked(out), "Trade payables (suppliers)") == [800, 900] and "?" not in said, said


def test_a_map_names_one_of_two_lines_that_differ_in_brackets(tmp_path):
    lines = [("Borrowings (current)", None), ("Borrowings (non-current)", None)]
    _, out = _spread(tmp_path, P.report(pl=None, bs=[("Trade receivables", 5, 4), ("Loans due in a year", 400, 300), ("Loans due later", 1600, 1700)]), lines, {"Borrowings (current)": ["Loans due in a year"]})
    wb = load_workbook(out)
    assert _row(D.worked(out), "Borrowings (current)") == [300, 400] and _row(wb, "Borrowings (non-current)") == [None, None]


# ----------------------------------------------------------------------------------------------- unit, currency and period
def _two_sheets(path, unit2):
    wb = load_workbook(theirs(path, LINES[:3]))
    ws = wb.create_sheet("Balance")
    for row in (["Balance sheet"], [unit2], ["Line", 2024, 2025], ["Trade receivables", None, None], ["Inventories", None, None], ["Sum", "=B4+B5", "=C4+C5"]):
        ws.append(row)
    wb.save(path)
    return str(path)


def test_each_sheet_of_the_template_gets_its_own_unit(tmp_path):
    """31 Dec 2026: the unit of the first sheet was used for all, so a sheet in millions got thousands."""
    from engines.sheets import own_lines as O
    got = O.spread(P.report(), _two_sheets(tmp_path / "t.xlsx", "EGP million"), str(tmp_path / "o.xlsx"))
    wb = D.worked(tmp_path / "o.xlsx")
    assert _row(wb, "Net sales") == [11300, 11500] and [wb["Balance"][c].value for c in ("B4", "C4", "C6")] == pytest.approx([1.7, 1.8, 3.3]), got["notes"]


def test_a_sheet_in_another_currency_stays_empty_and_is_asked_about(tmp_path):
    from engines.sheets import own_lines as O
    got = O.spread(P.report(), _two_sheets(tmp_path / "t.xlsx", "USD thousand"), str(tmp_path / "o.xlsx"))
    wb = load_workbook(tmp_path / "o.xlsx")
    assert wb["Balance"]["B4"].value is None and _row(wb, "Net sales")[0] and any("Balance is in USD" in n and "?" in n for n in got["notes"]), got["notes"]


def test_two_reports_in_two_units_stand_in_one(tmp_path):
    """No unit in the template: the older report, in full pounds, comes into the thousands of the newer one."""
    from engines.sheets import own_lines as O
    old = P.report("AR 2023.pdf", (2023, 2022), [("Net sales", 10100000, 9000000), ("Cost of sales", -6100000, -5500000)], None, units="(EGP)")
    src = theirs(tmp_path / "t.xlsx", LINES[:3], unit=None, years=(2023, 2024))
    O.spread([P.report(bs=None), old], src, str(tmp_path / "o.xlsx"))
    assert _row(D.worked(tmp_path / "o.xlsx"), "Net sales") == [10100, 11300]
    old.currency = "USD"
    got = O.spread([P.report(bs=None), old], src, str(tmp_path / "p.xlsx"))
    assert not got["xlsx"] and not (tmp_path / "p.xlsx").exists() and "USD" in got["notes"][0] and "?" in got["notes"][0]


def test_half_years_in_a_template_or_a_report_are_asked_about(tmp_path):
    from engines.sheets import own_lines as O
    with pytest.raises(ValueError, match="H1 2024, H1 2025.*part of a year.*\\?"):
        O.spread(P.report(bs=None), theirs(tmp_path / "t.xlsx", LINES[:3], years=("H1 2024", "H1 2025")), str(tmp_path / "o.xlsx"))
    fin = P.report("H1.pdf", bs=None)
    fin.pages[0].title = "Statement of profit or loss for the six months ended 30 June 2025"
    said, _ = _spread(tmp_path, fin, LINES[:3], None)
    assert "covers a part of a year" in said and "Is that meant?" in said, said
