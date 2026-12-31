"""A small job is a small workbook (31 Dec 2026: a small question came back in five to twelve tabs and 10 to 18 printed pages, with tabs of sources,
notes and checks that nobody asked for). Book(small=True) writes a source beside its input and the checks of the balances under the working;
Book(file=...) builds beside the person's own sheets, which stay as they are and are read by formula.

Doors: sheet.py of the skill excel-model, save(), and excel_trace on what it wrote. All companies are invented."""
import datetime as dt
import importlib.util
import shutil
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Font, PatternFill

import build_desk as D
from engines.forge.common import find_soffice

FILE = Path(__file__).resolve().parents[1] / "defaults" / "skills" / "excel-model" / "sheet.py"
spec = importlib.util.spec_from_file_location("sheet", FILE)
K = importlib.util.module_from_spec(spec)
spec.loader.exec_module(K)
needs_office = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")


def _loan(tmp_path, small, checks=False, **kw):
    """Two inputs from a file and a website, one of them with a second source that differs, and a balance."""
    (tmp_path / "lease.pdf").write_bytes(b"%PDF-1.4")
    b = K.Book(**({"small": True} if small else {}), **kw)
    b.periods([2027, 2028, 2029])
    s = b.sheet("Loan", "The loan is paid back in 2029", "EGP")
    x = s.inputs([("Loan", 1200, "#,##0", b.source("Lease of Maadi", file=tmp_path / "lease.pdf", page=7, quote="a deposit of EGP 1,200")),
                  ("Rate", 0.031, "0.0%", b.source("Nile Bank", url="nilebank.example/rates", read=dt.date(2026, 12, 4), other=(0.0285, "Investor deck", "the bank sets it")))])
    s.roll("Loan", "=" + x["Loan"], [("Repaid", [-400] * 3), ("Interest", "=[Opening]*" + x["Rate"]), ("Interest paid", "=-[Interest]")])
    if checks:
        s.checks([("Nothing is owed at the end", "=" + "D13", 0)])
    said = b.save(tmp_path / "Loan.xlsx")
    return said, load_workbook(tmp_path / "Loan.xlsx")


# ------------------------------------------------------------------------------------ sources beside the input, checks under the working
def test_a_small_book_makes_no_sheet_of_its_own_for_sources_and_checks(tmp_path):
    said, wb = _loan(tmp_path, small=True)
    ws = wb["Loan"]
    assert wb.sheetnames == ["Loan"] and said == []
    last = max(c.row for row in ws.iter_rows() for c in row if str(c.value).startswith("Repaid"))
    assert D.find(ws, "Checks", exact=True).row > last and D.find(ws, "All checks", exact=True)
    assert 'COUNTIF' in ws.cell(D.find(ws, "All checks", exact=True).row, 5).value


def test_the_source_beside_the_input_says_the_place_the_words_and_what_was_not_used(tmp_path):
    ws = _loan(tmp_path, small=True)[1]["Loan"]
    lease, bank = D.find(ws, "Lease of Maadi"), D.find(ws, "Nile Bank")
    assert ws.cell(lease.row, 1).value == "Loan" and all(x in lease.value for x in ("lease.pdf", "page 7", "a deposit of EGP 1,200"))
    assert D.leads_to(lease) == "lease.pdf" and D.leads_to(bank) == "https://nilebank.example/rates"
    assert all(x in bank.value for x in ("4 Dec 2026", "2.85%", "Investor deck", "the bank sets it"))         # the figure of the other source, in the format of its input
    assert ws.row_dimensions[bank.row].height > 15 or ws.column_dimensions["C"].width >= len(bank.value)


def test_a_script_as_it_was_gives_what_it_gave(tmp_path):
    said, wb = _loan(tmp_path, small=False)
    assert wb.sheetnames == ["Loan", "Checks", "Sources"] and D.leads_to(D.find(wb["Loan"], "Lease of Maadi")).startswith("Sources!")
    assert "a deposit of EGP 1,200" not in D.find(wb["Loan"], "Lease of Maadi").value


def test_the_checks_a_script_writes_take_the_balances_with_them_in_a_small_book_too(tmp_path):
    wb = _loan(tmp_path, small=True, checks=True)[1]
    assert wb.sheetnames == ["Loan"] and sum(c.value == "All checks" for row in wb["Loan"].iter_rows() for c in row) == 1


def test_a_small_book_saved_twice_says_each_source_once(tmp_path):
    (tmp_path / "copies").mkdir()
    b = K.Book(small=True)
    (tmp_path / "lease.pdf").write_bytes(b"%PDF-1.4")
    s = b.sheet("Rent", "Rent")
    x = s.inputs([("Rent", 1200, "#,##0", b.source("Lease", file=tmp_path / "lease.pdf", page=7, quote="EGP 1,200", other=(1100, "Letter", "the lease is signed")))])
    s.table(["Line", "Year"], [["Rent", "=" + x["Rent"] + "*12"]])
    b.save(tmp_path / "a.xlsx")
    b.save(tmp_path / "copies" / "a.xlsx")
    for f, to in (("a.xlsx", "lease.pdf"), ("copies/a.xlsx", "../lease.pdf")):
        c = D.find(load_workbook(tmp_path / f)["Rent"], "Lease")
        assert D.leads_to(c) == to and c.value.count("Letter") == 1 and c.value.count("EGP 1,200") == 1


def test_a_small_book_still_names_an_input_without_a_source_and_a_page_without_a_day(tmp_path):
    b = K.Book(small=True)
    s = b.sheet("Rent", "Rent")
    x = s.inputs([("Rent", 1200, "#,##0"), ("Index", 3, "0", b.source("Office of statistics", url="stats.example/index")), ("Area", 90, "0", b.source("Plan", file=tmp_path / "none.pdf", page=1))])
    s.table(["Line", "Year"], [["Rent", "=" + "+".join(x.values())]])
    said = " | ".join(b.save(tmp_path / "a.xlsx"))
    assert "no source for Rent" in said and "has an address and no day" in said and "was not found" in said


def test_a_small_arabic_book_says_the_other_source_in_arabic(tmp_path):
    wb = _loan(tmp_path, small=True, rtl=True)[1]
    text = D.find(wb["Loan"], "Investor deck").value
    assert wb.sheetnames == ["Loan"] and "2.85%" in text and "instead" not in text.lower() and D.find(wb["Loan"], "كل الفحوص")


@needs_office
def test_the_trace_reads_a_source_that_stands_beside_its_input(tmp_path):
    ws = _loan(tmp_path, small=True)[1]["Loan"]
    row = D.find(ws, "Interest", exact=True).row
    text, bad = D.office("excel_trace", tmp_path, path="Loan.xlsx", cell=f"Loan!B{row}")
    assert not bad and "page 7" in text and "a deposit of EGP 1,200" in text and "nilebank.example" in text, text


def test_a_front_table_that_is_filled_last_shows_its_figures(tmp_path):
    """The result stands over the case it hangs on, so its cells are filled when the working is there: they came out as ### and on the left."""
    b = K.Book(small=True)
    a = b.sheet("Answer", "Profit")
    t = a.table(["Site", "Rent", "Profit", "What to know"], [["Harbour", None, None, "Earns most"], ["Garden", None, None, ""]])
    m = b.sheet("Model", "Model").table(["Site", "Rent"], [["Harbour", -127008], ["Garden", -53136]])
    for r in range(2):
        a.ws.cell(t.first + r, 2).value = "=" + m.at("Rent", r)
        a.ws.cell(t.first + r, 3).value = 356400 if r else -356400
        a.ws.cell(t.first + r, 2).number_format = a.ws.cell(t.first + r, 3).number_format = "#,##0"
    assert b.save(tmp_path / "a.xlsx") == []
    ws = load_workbook(tmp_path / "a.xlsx")["Answer"]
    assert all(ws.column_dimensions[c].width >= 10 for c in "BC")
    assert all(ws.cell(r, c).alignment.horizontal == "right" for r in range(t.first - 1, t.last + 1) for c in (2, 3))
    assert all(ws.cell(r, 4).alignment.horizontal == "left" and ws.cell(r, 4).alignment.indent == 1 for r in range(t.first - 1, t.first + 1))   # air after a figure


# ----------------------------------------------------------------------------------------------- beside the person's own sheets
def _theirs(path, chart=False, sheets=("Sales", "Notes"), by=""):
    wb = Workbook()
    ws = wb.active
    ws.title = sheets[0]
    ws.append(["Site", "Month", "Sales"])
    for n, (site, sales) in enumerate((("Harbour", 100), ("Old Town", 80), ("Harbour", 120))):
        ws.append([site, dt.date(2026, n + 1, 1), sales])
    ws["C5"] = "=SUM(C2:C4)"
    ws["A1"].font, ws["A1"].fill, ws.column_dimensions["A"].width = Font(name="Arial", size=16, italic=True), PatternFill("solid", fgColor="FFFF00"), 31
    ws.sheet_view.showGridLines = True
    for name in sheets[1:]:
        wb.create_sheet(name)["B2"] = "kept by Nadia"
    if chart:
        c = BarChart()
        c.add_data(Reference(ws, min_col=3, min_row=1, max_row=4), titles_from_data=True)
        ws.add_chart(c, "F2")
    wb.properties.lastModifiedBy = by or None
    wb.save(path)
    return path


def _beside(tmp_path, out="Sales by site.xlsx", **kw):
    b = K.Book(file=tmp_path / "Sales 2026.xlsx", small=True, **kw)
    s = b.sheet("Answer", "Harbour sells most", "EGP")
    s.table(["Site", "Sales"], [[n, f'=SUMIFS(Sales!C2:C4,Sales!A2:A4,[Site])'] for n in ("Harbour", "Old Town")], total="Total")
    return b.save(tmp_path / out), tmp_path / out


@needs_office
def test_their_sheets_stay_as_they_are_behind_the_answer(tmp_path):
    before = _theirs(tmp_path / "Sales 2026.xlsx", chart=True, by="Nadia").read_bytes()
    said, made = _beside(tmp_path)
    old, new = load_workbook(tmp_path / "Sales 2026.xlsx"), load_workbook(made)
    assert said == [] and new.sheetnames == ["Answer", "Sales", "Notes"] and (tmp_path / "Sales 2026.xlsx").read_bytes() == before
    for name in old.sheetnames:
        a, z = old[name], new[name]
        assert {c.coordinate: (c.value, c.number_format, c.font.name, c.font.sz, c.fill.fgColor.rgb) for r in a.iter_rows() for c in r} == \
               {c.coordinate: (c.value, c.number_format, c.font.name, c.font.sz, c.fill.fgColor.rgb) for r in z.iter_rows() for c in r}
        assert {k: d.width for k, d in a.column_dimensions.items()} == {k: d.width for k, d in z.column_dimensions.items()}
        assert z.sheet_view.showGridLines == a.sheet_view.showGridLines and z.page_setup.orientation == a.page_setup.orientation and z.oddFooter.left.text == a.oddFooter.left.text
    assert len(new["Sales"]._charts) == 1
    assert new.active.title == "Answer" and [ws.title for ws in new if ws.sheet_view.tabSelected] == ["Answer"]          # two selected tabs would be edited together
    assert [D.worked(made)["Answer"].cell(r, 2).value for r in (5, 6, 7)] == [220, 80, 300]


def test_their_own_file_is_never_written_over(tmp_path):
    """Also when sheet.py had written it itself, a message ago."""
    _beside_first = K.Book()
    _beside_first.sheet("Sales", "Sales").table(["Site", "Sales"], [["Harbour", 1]])
    _beside_first.save(tmp_path / "Sales 2026.xlsx")
    before = (tmp_path / "Sales 2026.xlsx").read_bytes()
    for _ in range(2):                                                         # the script is run again
        b = K.Book(file=tmp_path / "Sales 2026.xlsx")
        b.sheet("Answer", "Answer").table(["Site", "Sales"], [["Harbour", "=Sales!B4"]])
        b.save(tmp_path / "Sales 2026.xlsx")
    assert (tmp_path / "Sales 2026.xlsx").read_bytes() == before
    assert sorted(p.name for p in tmp_path.glob("*.xlsx")) == ["Sales 2026 (2).xlsx", "Sales 2026.xlsx"]


def test_a_second_run_writes_into_the_same_file_whoever_saved_theirs(tmp_path):
    _theirs(tmp_path / "Sales 2026.xlsx", by="Nadia")
    _beside(tmp_path)
    _beside(tmp_path)
    assert sorted(p.name for p in tmp_path.glob("*.xlsx")) == ["Sales 2026.xlsx", "Sales by site.xlsx"]


def test_a_copy_in_a_folder_of_its_own_keeps_the_name(tmp_path):
    """Other files link to it by its name."""
    _theirs(tmp_path / "Sales 2026.xlsx")
    (tmp_path / "filled").mkdir()
    _beside(tmp_path, out="filled/Sales 2026.xlsx")
    assert load_workbook(tmp_path / "filled" / "Sales 2026.xlsx").sheetnames == ["Answer", "Sales", "Notes"]


def test_what_a_copy_of_their_sheets_lost_is_said(tmp_path):
    """openpyxl drops shapes, slicers and sparklines without a word."""
    import zipfile
    _theirs(tmp_path / "plain.xlsx", chart=True)
    with zipfile.ZipFile(tmp_path / "plain.xlsx") as a, zipfile.ZipFile(tmp_path / "Sales 2026.xlsx", "w") as z:
        for n in a.namelist():
            data = a.read(n)
            if n == "xl/drawings/drawing1.xml":
                data = data.replace(b"</wsDr>", b"<oneCellAnchor><from><col>1</col><colOff>0</colOff><row>9</row><rowOff>0</rowOff></from><ext cx=\"9\" cy=\"9\"/><sp macro=\"\" textlink=\"\"><nvSpPr><cNvPr id=\"9\" name=\"Box\"/><cNvSpPr/></nvSpPr><spPr/></sp><clientData/></oneCellAnchor></wsDr>")
            z.writestr(n, data)
    said, _ = _beside(tmp_path)
    assert len(said) == 1 and "shapes" in said[0] and "Sales 2026.xlsx" in said[0], said


def test_a_sheet_of_ours_does_not_take_the_name_of_theirs(tmp_path):
    _theirs(tmp_path / "Sales 2026.xlsx", sheets=("Sales", "Answer"))
    said, made = _beside(tmp_path)
    names = load_workbook(made).sheetnames
    assert names[1:] == ["Sales", "Answer"] and names[0] not in names[1:]


def test_a_workbook_with_macros_keeps_its_ending(tmp_path):
    """With macros in it Excel opens it under no other ending."""
    shutil.copy(_theirs(tmp_path / "Sales 2026.xlsx"), tmp_path / "Sales.xlsm")
    b = K.Book(file=tmp_path / "Sales.xlsm")
    b.sheet("Answer", "Answer").table(["Site", "Sales"], [["Harbour", "=Sales!C2"]])
    assert b.save(tmp_path / "Out.xlsx") == [] and not (tmp_path / "Out.xlsx").exists()
    assert load_workbook(tmp_path / "Out.xlsm", keep_vba=True).sheetnames[0] == "Answer"
