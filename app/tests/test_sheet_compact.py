"""A compact workbook is the easy one (31 Dec 2026: 9 to 12 tabs and 14 to 20 printed pages where a few would do). Tables stand under each other on a
sheet without spoiling each other's columns, the checks and the sources share one, and a title never stands alone at the foot of a page.

Doors: sheet.py of the skill excel-model, s.sources(), several tables on one sheet, and what save() prints."""
import datetime as dt
import importlib.util
import subprocess
from pathlib import Path

import pytest
from openpyxl import load_workbook

import build_desk as D
from engines.forge.common import find_soffice

FILE = Path(__file__).resolve().parents[1] / "defaults" / "skills" / "excel-model" / "sheet.py"
spec = importlib.util.spec_from_file_location("sheet", FILE)
K = importlib.util.module_from_spec(spec)
spec.loader.exec_module(K)
needs_office = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
YEARS = [2026, 2027, 2028, 2029, 2030]
LONG = "The lease of the two shops in Maadi, signed in March, runs to 2031 and the rent rises with the index each year."


def _pages(path) -> list:
    """The words of each printed page."""
    D.worked(path)
    subprocess.run([find_soffice(), "--headless", f"-env:UserInstallation=file://{path.parent}/lo", "--convert-to", "pdf", "--outdir", str(path.parent), str(path)], check=True, capture_output=True, timeout=180)
    text = subprocess.run(["pdftotext", "-layout", str(path.with_suffix(".pdf")), "-"], check=True, capture_output=True, text=True).stdout
    return text.split("\f")[:-1]


# ------------------------------------------------------------------------------------------------ checks and sources on one sheet
def test_the_sources_stand_where_the_script_asks_for_them(tmp_path):
    b = K.Book()
    b.periods(YEARS)
    x = b.sheet("Inputs", "Inputs").inputs([("Rent", 1200, "#,##0", b.source("Lease of Maadi", file=tmp_path / "lease.pdf", page=7, quote=LONG, date=dt.date(2026, 12, 4)))])
    b.sheet("Loan", "Loan").roll("Loan", "=" + x["Rent"], [("Paid", [-100] * 5)])
    s = b.sheet("Checks", "Checks and sources")
    s.sources()
    (tmp_path / "lease.pdf").write_bytes(b"%PDF-1.4")
    b.save(tmp_path / "a.xlsx")
    wb = load_workbook(tmp_path / "a.xlsx")
    assert wb.sheetnames == ["Inputs", "Loan", "Checks"]
    ws = wb["Checks"]
    check, quote = D.find(ws, "All checks", exact=True), D.find(ws, LONG, exact=True)
    assert check is not None and quote.row > check.row and D.find(ws, "page 7", exact=True).row == quote.row and D.find(ws, "lease.pdf", exact=True).hyperlink.target == "lease.pdf"
    assert max(c.column for row in ws.iter_rows() for c in row if c.value is not None) == 5                                      # the check of the balance too, and first
    to = next(D.leads_to(c) for c in wb["Inputs"][4] if D.leads_to(c))
    assert to == f"Checks!A{quote.row}"


@needs_office
def test_the_trace_finds_a_source_on_the_sheet_of_the_checks(tmp_path):
    b = K.Book()
    (tmp_path / "lease.pdf").write_bytes(b"%PDF-1.4")
    x = b.sheet("Inputs", "Inputs").inputs([("Rent", 1200, "#,##0", b.source("Lease of Maadi", file=tmp_path / "lease.pdf", page=7, quote="a monthly rent of EGP 1,200"))])
    t = b.sheet("Plan", "Plan").table(["Line", "2027"], [["Rent", "=" + x["Rent"] + "*12"]])
    s = b.sheet("Checks", "Checks and sources")
    s.checks([("Rent ties to the lease", "=" + t.at("2027", "Rent"), 14400)])
    s.sources()
    assert b.save(tmp_path / "Plan.xlsx") == []
    text, bad = D.office("excel_trace", tmp_path, path="Plan.xlsx", cell="Plan!B4")
    assert not bad and "lease.pdf" in text and "a monthly rent of EGP 1,200" in text, text


# -------------------------------------------------------------------------------------------- tables under each other
def _mixed(tmp_path):
    b = K.Book()
    b.periods(YEARS)
    s = b.sheet("Model", "The model")
    s.lines([("Units", [10, 11, 12, 13, 14]), ("Price", [5, 5, 6, 6, 7]), ("Sales", "=[Units]*[Price]")], title="Sales")
    t = s.table(["What", "Why"], [["Rent", LONG], ["Wages", "As last year."]], title="What stands behind it")
    said = b.save(tmp_path / "a.xlsx")
    return said, load_workbook(tmp_path / "a.xlsx")["Model"], t


def test_a_column_of_words_under_the_years_does_not_widen_a_year(tmp_path):
    said, ws, t = _mixed(tmp_path)
    wide = [ws.column_dimensions[c].width for c in "BCDEF"]
    assert said == [] and max(wide) - min(wide) < 3 and max(wide) < 16, wide
    row = D.find(ws, LONG, exact=True)
    assert any(m.min_row == row.row and m.min_col == 2 and m.max_col == 6 for m in ws.merged_cells.ranges)
    assert ws.row_dimensions[row.row].height >= 15 * K._rows(LONG, sum(wide) - 1) and t.at("Why", "Rent") == f"'Model'!$B${row.row}"


@pytest.mark.parametrize("head, rows", [(["Shop", "Rent", "Wages"], [["Maadi", 1, 2]]), (["Shop", "Owner", "Rent"], [["Maadi", LONG, 2]])], ids=["figures", "words that are not last"])
def test_other_tables_are_not_joined(head, rows, tmp_path):
    b = K.Book()
    s = b.sheet("Shops", "Shops")
    s.table(["Line", "2026", "2027", "2028", "2029"], [["Home", 1, 2, 3, 4]])
    s.table(head, rows, title="More")
    b.save(tmp_path / "a.xlsx")
    ws = load_workbook(tmp_path / "a.xlsx")["Shops"]
    assert not [m for m in ws.merged_cells.ranges if m.min_row > 4]


def test_a_sheet_with_many_periods_and_a_table_is_no_fault(tmp_path):
    b = K.Book()
    b.periods([f"Week {n}" for n in range(1, 53)])
    s = b.sheet("Cash", "Cash by week")
    s.lines([("Paid", [-1] * 52)])
    s.table(["What", "Why"], [["Rent", LONG]], title="Behind it")
    assert b.save(tmp_path / "a.xlsx") == []


def test_a_sheet_that_is_too_wide_names_its_widest_columns(tmp_path):
    b = K.Book()
    b.sheet("Wide", "Wide").table([f"Column {n} {'x' * 14}" for n in range(16)], [["y" * 20] * 16])
    said = b.save(tmp_path / "a.xlsx")
    assert len(said) == 1 and "characters wide" in said[0] and "Column 0" in said[0], said


# ----------------------------------------------------------------------------------------------------- printed pages
def _blocks(tmp_path, sizes, wide=5):
    b = K.Book()
    s = b.sheet("Model", "The model")
    for n, size in enumerate(sizes):
        s.table([f"Head {n}", *(f"C{k} of {n}" for k in range(wide))], [[f"row {n}.{r}", *range(wide)] for r in range(size)], title=f"Title {n}")
    b.save(tmp_path / "a.xlsx")
    return tmp_path / "a.xlsx"


@needs_office
@pytest.mark.parametrize("sizes, wide", [((34, 12, 30, 9), 5), ((20, 5, 14, 8, 21), 11), ((30, 60, 10), 5)], ids=["standing", "lying", "a table longer than a page"])
def test_a_title_stands_with_its_table(sizes, wide, tmp_path):
    pages = _pages(_blocks(tmp_path, sizes, wide))
    for n, size in enumerate(sizes):
        page = next(p for p in pages if f"Title {n}" in p)
        assert f"Head {n}" in page and all(f"row {n}.{r} " in page for r in range(min(3, size))), (n, page)
        if size < 25:
            assert f"row {n}.{size - 1} " in page, (n, "is cut although it fits on a page")
    assert not [p for p in pages if len(p.split()) < 12], "an empty page"
    assert all("C0 of" in p and f"C{wide - 1} of" in p or "row" in p for p in pages)          # one page wide: no column on a page of its own
    assert len(pages) <= sum(sizes) // 20 + 2


def test_a_sheet_that_fits_a_page_has_no_break(tmp_path):
    ws = load_workbook(_blocks(tmp_path, (12, 9)))["Model"]
    assert not ws.row_breaks.brk and ws.sheet_properties.pageSetUpPr.fitToPage and ws.page_setup.fitToHeight == 1


def test_saving_twice_changes_nothing(tmp_path):
    b = K.Book()
    b.periods(YEARS)
    s = b.sheet("Model", "The model")
    for n in range(6):
        s.lines([(f"Units {n}.{k}", [1, 2, 3, 4, 5]) for k in range(9)], title=f"Title {n}")
    s.table(["What", "Why"], [["Rent", LONG]], title="Behind it")
    b.save(tmp_path / "a.xlsx")
    b.save(tmp_path / "b.xlsx")
    one, two = (load_workbook(tmp_path / n)["Model"] for n in ("a.xlsx", "b.xlsx"))
    assert [x.id for x in one.row_breaks.brk] == [x.id for x in two.row_breaks.brk] != [] and str(one.merged_cells) == str(two.merged_cells)


# ------------------------------------------------------------------------------------------------------ what save() says
def test_saving_says_how_many_pages_and_which_small_sheets_could_be_one(tmp_path, capsys):
    b = K.Book()
    for n in ("Answer", "Costs", "Rates", "Tax"):
        b.sheet(n, n).table(["Line", "2027"], [["Home", 1], ["Export", 2]])
    assert b.save(tmp_path / "a.xlsx") == []
    said = capsys.readouterr().out
    assert "4 sheets, about 4 printed pages" in said and "Costs, Rates, Tax" in said and "one sheet" in said, said
    b = K.Book()
    b.sheet("Answer", "Answer").table(["Line", "2027"], [["Home", 1]])
    b.sheet("Inputs", "Inputs").table(["Line", "2027"], [["Home", 1]])
    b.save(tmp_path / "b.xlsx")
    assert "one sheet" not in capsys.readouterr().out


# ------------------------------------------------------------------------------------------------------ what the guide says
def test_the_guide_names_the_easy_ways_and_each_is_there():
    guide = (FILE.parent / "SKILL.md").read_text(encoding="utf-8")
    for said, there in (("s.sources()", K.Sheet.sources), ("s.grid(...)", K.Sheet.grid), ('bad="breach"', K.Sheet.table), ("b.words(...)", K.Book.words), ("b.periods([...], units=True)", K.Book.periods)):
        assert said in guide and callable(there), said
    assert "on one page" in guide or "prints on one page" in guide
    head = "\n".join(FILE.read_text(encoding="utf-8").splitlines()[:30])
    assert all(x in head for x in ("s.sources()", "s.grid(", "bad=", "b.words(", "save() prints")) and len(head) < 7500      # a chat reads the first 30 lines
