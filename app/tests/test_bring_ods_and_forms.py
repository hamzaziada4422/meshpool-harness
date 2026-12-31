"""Two kinds of file that were read wrong: an OpenDocument workbook, whose columns shifted, and a filled PDF form, called a scan."""
from __future__ import annotations

import re
import zipfile

import pytest

from meshpool_harness import docread
from tests import bring_files as BF
from tests.test_previews import needs_office

NS = "".join(f' xmlns:{k}="urn:oasis:names:tc:opendocument:xmlns:{k}:1.0"' for k in ("office", "table", "text", "style"))


@pytest.fixture(autouse=True)
def _fresh(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_DOC_CACHE", "0")


def ods(p, sheets: str, styles: str = ""):
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("mimetype", "application/vnd.oasis.opendocument.spreadsheet")
        z.writestr("content.xml", f"<office:document-content{NS}><office:automatic-styles>{styles}</office:automatic-styles><office:body>"
                                  f"<office:spreadsheet>{sheets}</office:spreadsheet></office:body></office:document-content>")
    return p


def num(v, shown=None, more=""):
    return f'<table:table-cell office:value-type="float" office:value="{v}"{more}><text:p>{shown or v}</text:p></table:table-cell>'


def word(t, more=""):
    return f'<table:table-cell office:value-type="string"{more}><text:p>{t}</text:p></table:table-cell>'


def row(*cells, more=""):
    return f"<table:table-row{more}>{''.join(cells)}</table:table-row>"


def table(name, *rows, more="", cols=""):
    return f'<table:table table:name="{name}"{more}>{cols}{"".join(rows)}</table:table>'


END = row('<table:table-cell table:number-columns-repeated="16384"/>', more=' table:number-rows-repeated="1048000"')


def test_a_run_of_equal_cells_keeps_every_column_under_its_heading(tmp_path):
    ods(tmp_path / "a.ods", table("Costs", row(word("Branch"), word("Q1"), word("Q2"), word("Q3"), word("Q4")),
                                  row(word("Cairo"), num(999), num(0, more=' table:number-columns-repeated="3"')),
                                  row(word("Giza"), '<table:table-cell table:number-columns-repeated="2"/>', num("12.5"), num(7)), END))
    got = docread.extract(tmp_path / "a.ods")
    assert "## Sheet: Costs (3 rows x 5 columns)" in got
    assert "| Cairo | 999 | 0 | 0 | 0 |" in got and "| Giza |  |  | 12.5 | 7 |" in got


def test_hidden_rows_columns_and_sheets_are_marked_and_the_total_over_them(tmp_path):
    total = num(1030, more=' table:formula="of:=SUM([.B2:.B4])"')
    ods(tmp_path / "a.ods", table("Costs", row(word("Branch"), word("Cost"), word("Old")), row(word("Cairo"), num(20), num(5)),
                                  row(word("Error"), num(999), num(6), more=' table:visibility="collapse"'), row(word("Giza"), num(11), num(7)),
                                  row(word("Total"), total, num(18)), END,
                                  cols='<table:table-column table:number-columns-repeated="2"/><table:table-column table:visibility="collapse"/>')
        + table("Old", row(word("x"), num(1)), more=' table:style-name="ta2"'),
        '<style:style style:name="ta2" style:family="table"><style:table-properties table:display="false"/></style:style>')
    got = docread.extract(tmp_path / "a.ods")
    assert "Sheets: Costs, Old (hidden)" in got and "## Sheet: Old (1 rows x 2 columns) [hidden sheet: not shown in Excel]" in got
    assert re.search(r"\| Error \| 999 \| 6 \| \[hidden row\]", got) and "hidden row 3" in got and "column C" in got
    assert "the total in B5 includes hidden row 3, which adds 999" in got


def test_repeated_rows_dates_percent_and_comments(tmp_path):
    ods(tmp_path / "a.ods", table("S", row(word("When"), word("Share")),
                                  row('<table:table-cell office:value-type="date" office:date-value="2026-03-04"><text:p>04/03/26</text:p></table:table-cell>',
                                      '<table:table-cell office:value-type="percentage" office:value="0.125"><office:annotation><text:p>ask Sara</text:p></office:annotation><text:p>12.5%</text:p></table:table-cell>',
                                      more=' table:number-rows-repeated="2"'),
                                  row("<table:table-cell/>", more=' table:number-rows-repeated="2"'), row(word("a<text:s text:c=\"2\"/>b"))))
    got = docread.extract(tmp_path / "a.ods")
    assert got.count("| 2026-03-04 | 12.5% |") == 2 and "(6 rows x 2 columns)" in got and "a  b" in got and "ask Sara" not in got


@pytest.mark.parametrize("body", ["", "<office:body/>"])
def test_a_broken_one_ends_in_one_plain_sentence(tmp_path, body):
    with zipfile.ZipFile(tmp_path / "a.ods", "w") as z:
        z.writestr("mimetype", "application/vnd.oasis.opendocument.spreadsheet")
        z.writestr("content.xml", body)
    got = docread.extract(tmp_path / "a.ods")
    assert "Error" not in got and str(tmp_path) not in got and "a.ods" in got and "\n#" not in got


@needs_office
@pytest.mark.parametrize("make", [BF.plain_book, BF.management_accounts, BF.helper_column])
def test_a_workbook_saved_as_ods_reads_as_the_excel_file_does(tmp_path, make):
    from engines.forge.common import soffice_convert
    make(tmp_path / "book.xlsx")
    made = soffice_convert(str(tmp_path / "book.xlsx"), "ods", str(tmp_path / "out"))
    def cells(text):
        out = []
        for line in text.splitlines():
            if line.startswith("| "):
                out.append([c.strip() for c in line.split("|")[1:-1]] + (["hidden"] if "[hidden row]" in line else []))
        return out
    a, b = docread.extract(tmp_path / "book.xlsx"), docread.extract(made)
    assert len(cells(a)) == len(cells(b)) and [len(x) for x in cells(a)] == [len(x) for x in cells(b)]
    assert [x[0] for x in cells(a)] == [x[0] for x in cells(b)] and a.count("[hidden row]") == b.count("[hidden row]")


# ---------------------------------------------------------------- a PDF form
def form(p, text="", **fields):
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(p), pagesize=(595, 842))
    if text:
        c.drawString(60, 780, text)
    for i, (k, v) in enumerate(fields.items()):
        if isinstance(v, bool):
            c.acroForm.checkbox(name=k, checked=v, x=60, y=700 - 40 * i)
        else:
            c.acroForm.textfield(name=k, value=v, x=60, y=700 - 40 * i, width=300, fieldFlags="password" if k == "pin" else "")
    c.showPage()
    c.drawString(60, 780, "Page two of the form, which has no field and only this line of text on it, nothing more.")
    c.save()


def test_what_is_filled_in_is_read_and_the_page_is_no_scan(tmp_path):
    form(tmp_path / "f.pdf", tenant="Nile Foods S.A.E.", rent="12,500", empty="", agreed=True, other=False)
    got = docread.extract(tmp_path / "f.pdf")
    one, two = got.split("## Page 2")
    assert "tenant: Nile Foods S.A.E." in one and "rent: 12,500" in one and "agreed: ticked" in one
    assert "empty" not in one and "other" not in one and "scanned" not in got and "Filled in" not in two


def test_the_page_keeps_its_own_words_and_a_password_is_never_read(tmp_path):
    form(tmp_path / "f.pdf", "Application for a lease of a shop in the Nile Mall, to be filled in by the tenant", tenant="x", pin="4711")
    from pypdf import PdfReader, PdfWriter
    w = PdfWriter(clone_from=PdfReader(tmp_path / "f.pdf"))
    w.update_page_form_field_values(w.pages[0], {"tenant": "شركة النيل"}, auto_regenerate=False)       # reportlab's own fonts have no Arabic
    w.write(tmp_path / "f.pdf")
    got = docread.extract(tmp_path / "f.pdf")
    assert "Application for a lease" in got and "tenant: شركة النيل" in got and "4711" not in got


def test_a_pdf_without_a_form_and_an_empty_form_say_nothing_new(tmp_path):
    BF.contract(tmp_path / "c.pdf", 2)
    form(tmp_path / "e.pdf", "Application for a lease of a shop in the Nile Mall, to be filled in by the tenant", tenant="")
    assert "Filled in" not in docread.extract(tmp_path / "c.pdf") + docread.extract(tmp_path / "e.pdf")


def test_damaged_bytes_in_an_ods_are_said_to_the_person_and_the_model(tmp_path):
    from meshpool_harness import docread_more as MORE
    p = tmp_path / "Costs.ods"
    with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
        for part in ("content.xml", "META-INF/manifest.xml"):
            z.writestr(part, f"<office:document-content{NS}><office:body><office:spreadsheet>"
                       + table("S", *[row(word(f"Line {n}"), num(n * 37)) for n in range(60)])
                       + "</office:spreadsheet></office:body></office:document-content>")
    good = p.read_bytes()
    second = good.index(b"PK\x03\x04", 10)
    p.write_bytes(good[:200] + bytes([good[200] ^ 255, good[201] ^ 255]) + good[202:])
    said, read = MORE.for_person(p), docread.extract(p)
    assert len(said) == 1 and said[0].startswith("Could not read Costs.ods: it is damaged") and read == said[0], (said, read[:200])
    k = second + 200                                                       # its list of parts says only whether it has a password
    p.write_bytes(good[:k] + bytes([good[k] ^ 255, good[k + 1] ^ 255]) + good[k + 2:])
    assert MORE.for_person(p) == [] and "| Line 59 | 2183 |" in docread.extract(p)
