"""A compact workbook is the easy one (31 Dec 2026: 9 to 12 tabs and 14 to 20 printed pages where a few would do). Tables stand under each other on a
sheet without spoiling each other's columns, the checks and the sources share one, and a title never stands alone at the foot of a page.

Doors: sheet.py of the skill excel-model, s.sources(), several tables on one sheet, and what save() prints."""
import datetime as dt
import importlib.util
import re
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


# ----------------------------------------------------------------------------------------- words with a link on the page
NAME, FILE_, QUOTE = "Price list of the main supplier for the northern warehouses", "Supplier price list autumn.xlsx", "Price for a pallet delivered to the northern warehouses, net of the autumn discount and of the levy on wood"


def _shown_whole(path, sheet=0):
    """Checks every cell with a link on a sheet: its words are on the page that LibreOffice prints, and they have the room that one line needs."""
    wb, words = load_workbook(path), " ".join(_pages(path)).replace("!", " ").split()
    ws, links = wb.worksheets[sheet], []
    for c in (c for row in ws.iter_rows() for c in row if c.hyperlink):
        links.append(c)
        room = sum(ws.column_dimensions[K.letter(k)].width for k in range(c.column, next((m.max_col for m in ws.merged_cells.ranges if c.coordinate in m), c.column) + 1))
        assert K._drawn(c) <= room or not c.alignment.wrap_text and all(x.value is None for x in ws[c.row] if x.column > c.column), (c.coordinate, c.value, room)
    for x in (x for row in ws.iter_rows() for c in row if isinstance(c.value, str) and not c.value.startswith("=") for x in re.split(r"[\s!]+", c.value)):
        assert x in words, x
    return ws, links


def _linked(tmp_path, small=True, name=NAME, quote=QUOTE, under=()):
    from openpyxl import Workbook
    w = Workbook()
    w.active.title, w.active["B4"] = "Costs", 410
    w.save(tmp_path / FILE_)
    b = K.Book(small=small)
    s = b.sheet("Inputs", "Inputs for 2027")
    x = s.inputs([("Pallet price", 410, "#,##0", b.source(name, file=tmp_path / FILE_, cell="Costs!B4", date="14 October 2026", quote=quote)), ("Pallets", 12, "#,##0", b.assumption("one a month"))])
    s.table(["Line", *under, "Year"], [["Pallets", *[1] * len(under), f"={x['Pallet price']}*{x['Pallets']}"]])
    return b


@needs_office
@pytest.mark.parametrize("small", [True, False], ids=["small", "large"])
@pytest.mark.parametrize("under", [(), ("Jan", "Feb", "Mar", "Apr", "May", "Jun"), ("January and what it was like",) * 4], ids=["alone", "over months", "over wide columns"])
def test_the_words_of_a_source_are_whole_on_the_page(under, small, tmp_path):
    """LibreOffice draws words with a link on one line: the source ended in the middle of its date, over an empty line, and save() said that all fits (31 Dec 2026)."""
    b = _linked(tmp_path, small, under=under)
    for n in ("a.xlsx", "b.xlsx"):                                             # saved twice it is the same
        assert b.save(tmp_path / n) == []
        ws, links = _shown_whole(tmp_path / n)
        said = D.find(ws, NAME)
        assert [c.row for c in links] == [said.row] and D.leads_to(links[0]).split("!")[0] == ("Supplier price list autumn.xlsx" if small else "Sources")
        assert (links[0] is said) == (not small and not under) and (QUOTE in said.value) == small
        if not small:
            _shown_whole(tmp_path / n, 1)


@needs_office
def test_a_short_source_keeps_its_link_and_its_place(tmp_path):
    b = _linked(tmp_path, name="Offer", quote="410", under=("Jan", "Feb"))
    assert b.save(tmp_path / "a.xlsx") == []
    ws, links = _shown_whole(tmp_path / "a.xlsx")
    assert [c.value for c in links] == ['Offer (Supplier price list autumn.xlsx), Costs!B4, 14 October 2026: "410"'] and ws.max_column == 4


@needs_office
def test_a_long_address_and_a_source_between_other_columns(tmp_path):
    b = K.Book(rtl=True)
    url = "https://exchange.example/archives/data/1234567/000123456726000012/annual-report-for-the-year-2026.htm"
    src = b.source("Annual report of the group for 2026", url=url, read=dt.date(2026, 12, 4), quote=LONG)
    b.sheet("Deals", "Deals").table(["Deal", "Source", "Value", "Why it counts"], [["North", src, 410, LONG], ["South", src, 90, LONG]])
    assert b.save(tmp_path / "a.xlsx") == []
    for k in (0, 1):
        ws = load_workbook(tmp_path / "a.xlsx").worksheets[k]
        for c in (c for row in ws.iter_rows() for c in row if c.hyperlink):
            assert K._drawn(c) <= ws.column_dimensions[c.column_letter].width or not c.alignment.wrap_text, (k, c.coordinate)
    assert [c.value for row in ws.iter_rows() for c in row if D.leads_to(c) == url] in (["فتح"], [url]) and D.find(ws, url)


@needs_office
def test_a_linked_source_on_a_sheet_by_hand_is_whole_too(tmp_path):
    b = _linked(tmp_path)
    ws = b.wb.create_sheet("Model")
    for r, row in enumerate((["Line", "Value", "Source", "Owner"], ["Pallets", 410, None, "Mona"], ["Boxes", 12, None, None]), 1):
        for c, v in enumerate(row, 1):
            ws.cell(r, c, v)
    src = b.source(NAME, file=tmp_path / FILE_, cell="Costs!B4", quote=QUOTE)
    b.cite(ws["C2"], src)
    b.cite(ws["C3"], b.source("Offer"))
    assert b.save(tmp_path / "a.xlsx") == []
    ws, links = _shown_whole(tmp_path / "a.xlsx", 1)
    assert [(c.coordinate, c.value) for c in links] == [("E2", "open")] and ws["C2"].value == str(src) and ws["C2"].font.u is None and ws["D2"].value == "Mona"


@needs_office
@pytest.mark.parametrize("small", [True, False], ids=["small", "large"])
def test_the_trace_and_the_audit_read_a_source_whose_link_stands_beside_it(small, tmp_path):
    from engines.sheets import audit
    _linked(tmp_path, small, under=("Jan", "Feb", "Mar", "Apr", "May", "Jun")).save(tmp_path / "Plan.xlsx")
    D.worked(tmp_path / "Plan.xlsx")
    text, bad = D.office("excel_trace", tmp_path, path="Plan.xlsx", cell="Inputs!H8")
    assert not bad and all(x in text for x in (NAME, FILE_, "Costs!B4", "14 October 2026")), text
    got = audit.report(str(tmp_path / "Plan.xlsx"))
    assert got["opened"] and not [f for f in got["findings"] if "I4" in str(f)], got["findings"]
