"""After a change each figure of a file is what its cell says, or it is not, or nobody can know: the line under the reply comes from that list alone. No unit is
added by code, no word of the person is cut, and a cell under another heading is another figure. Invented companies; no network."""
import sys
from pathlib import Path

import openpyxl
import pytest
from docx import Document

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_figure_book_places_0055 import YEARS, close, grid, plan, updated  # noqa: E402
from test_figure_book_wired_0055 import CHAT, desk  # noqa: E402,F401

from engines.sheets import book as B  # noqa: E402
from engines.sheets import said as S  # noqa: E402


def sheet(p, *rows, name="Plan", fmt=None):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = name
    for r in rows:
        ws.append(r)
    for c, f in (fmt or {}).items():
        ws[c].number_format = f
    wb.save(p)
    return p


def word(p, *lines, table=None):
    d = Document()
    for x in lines:
        d.add_paragraph(x)
    if table:
        t = d.add_table(len(table), len(table[0]))
        for r, row in enumerate(table):
            for c, x in enumerate(row):
                t.cell(r, c).text = x
    d.save(p)
    return p


def lines(p):
    return [x.text for x in Document(str(p)).paragraphs if x.text]


def pdf(p, pages):
    from reportlab.pdfgen import canvas
    p.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(p))
    for t in pages:
        if t:
            c.drawString(72, 700, t)
        else:
            c.rect(72, 500, 200, 100, fill=1)
        c.showPage()
    c.save()
    return p


# ---- A. the line comes from what was read back -------------------------------------------------------------------------------------------
def test_a_figure_on_the_last_page_of_a_long_pdf(desk):  # noqa: F811
    root = desk.proj
    plan(root / "Plan.xlsx")
    pdf(root / "Report.pdf", [f"Page {i} speaks of the site." for i in range(1, 97)] + ["DSCR is 1.31x in FY2026."])
    close(root, wrote=["Plan.xlsx", "Report.pdf"])
    plan(root / "Plan.xlsx", (1.11, 1.42, 1.55))
    said = close(root)
    assert "Report.pdf" in said.partition("Out of date:")[2] and "1.31x" in said and "Report.pdf" not in updated(said), said


def test_a_pdf_that_stays_old_is_named_at_every_change_in_a_folder_too(desk):  # noqa: F811
    root = desk.proj
    plan(root / "Plan.xlsx")
    pdf(root / "out" / "final" / "Report.pdf", ["DSCR is 1.31x in FY2026."])
    close(root, wrote=["Plan.xlsx", "out/final/Report.pdf"])
    for v in (1.11, 1.22, 1.33):
        plan(root / "Plan.xlsx", (v, 1.42, 1.55))
        said = close(root)
        assert "Report.pdf (DSCR, FY2026 still says 1.31x; a PDF has to be made again)" in said, said


def test_a_page_that_is_a_picture_is_named(desk):  # noqa: F811
    root = desk.proj
    plan(root / "Plan.xlsx")
    pdf(root / "Report.pdf", ["DSCR was good.", ""])
    close(root, wrote=["Plan.xlsx", "Report.pdf"])
    plan(root / "Plan.xlsx", (1.11, 1.42, 1.55))
    said = close(root)
    assert "Report.pdf (not read: page 2)" in said.partition("Could not be checked in full:")[2], said


@pytest.mark.parametrize("name", ["Page.html", "Notes.md", "Notes.txt"])
def test_a_long_text_file_is_read_to_its_end(desk, name):  # noqa: F811
    root = desk.proj
    plan(root / "Plan.xlsx")
    pad = "".join(f"<p>The team saw site {i} and wrote about it.</p>\n" for i in range(9000)) if name.endswith("html") else "The team saw a site and wrote about it.\n" * 11000
    (root / name).write_text(pad + ("<p>DSCR is 1.31x in FY2026.</p>" if name.endswith("html") else "DSCR is 1.31x in FY2026.\n"), encoding="utf-8")
    close(root, wrote=["Plan.xlsx", name])
    plan(root / "Plan.xlsx", (1.11, 1.42, 1.55))
    assert f"{name} (DSCR, FY2026 still says 1.31x)" in close(root)


def test_a_figure_that_two_cells_hold_and_one_that_no_cell_holds(desk):  # noqa: F811
    root = desk.proj
    plan(root / "Plan.xlsx", (1.31, 1.42, 1.42))
    desk("make_document", markdown="# Cover\n\nCover is {{DSCR | FY2026}}.\n\nThe weakest peer has 1.42x, and prices grew 4.7%.", filename="Memo.docx")
    close(root)
    plan(root / "Plan.xlsx", (1.11, 1.42, 1.42))
    said = close(root)
    assert "Updated to match: Memo.docx." in said and "not compared: Memo.docx (4.7%)" in said, said
    plan(root / "Plan.xlsx", (1.11, 1.22, 1.42))
    said = close(root)
    assert "Memo.docx" not in updated(said) and "1.42x can be more than one cell" in said, said


def test_checked_that_the_figures_match_is_not_said_of_a_file_that_is_old(desk, monkeypatch):  # noqa: F811
    from meshpool_harness import checks as CK
    root, rows = desk.proj, []
    monkeypatch.setattr(CK, "failed", lambda kind, label, count=None, subject="": rows.append((kind, subject)))
    plan(root / "Plan.xlsx")
    pdf(root / "Report.pdf", ["DSCR is 1.31x in FY2026."])
    close(root, wrote=["Plan.xlsx", "Report.pdf"])
    assert not rows
    plan(root / "Plan.xlsx", (1.11, 1.42, 1.55))
    close(root)
    assert rows == [("figures_match", "Report.pdf")]


def test_the_comparison_reads_headers_and_names_what_it_did_not_read(tmp_path):
    from meshpool_harness import figures_match as FM
    x = sheet(tmp_path / "Plan.xlsx", ["$", "FY2026"], ["Revenue", 12450.5])
    d = Document()
    d.add_paragraph("Revenue is $12,450.50.")
    d.sections[0].header.paragraphs[0].text = "Revenue $99,999.99"
    d.save(tmp_path / "Memo.docx")
    pdf(tmp_path / "Report.pdf", ["Revenue is $12,450.50 here.", ""])
    memo_, report = FM.compare([x], [tmp_path / "Memo.docx", tmp_path / "Report.pdf"])
    assert "99,999.99" in memo_["off"][0] and not report["off"] and "page 2" in report["left"][0]


# ---- B. a cell gives its number ----------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("corner, name, v, text, want, new", [
    ("$bn", "Branches", 120, "We run {{Branches | FY2026}} branches.", "We run 120 branches.", "We run 134 branches."),
    ("Mio. EUR", "Kunden (Anzahl)", 3400, "Die Bank z\u00e4hlt {{Kunden | FY2026}} Kunden und 8,5 % mehr als im Vorjahr.", "Die Bank z\u00e4hlt 3.400 Kunden und 8,5 % mehr als im Vorjahr.",
     "Die Bank z\u00e4hlt 3.414 Kunden und 8,5 % mehr als im Vorjahr."),
    ("\u20ack", "Mitarbeiter", 310, "Die Firma hat {{Mitarbeiter | FY2026}} Mitarbeiter und 2,5 % mehr als im Vorjahr.", "Die Firma hat 310 Mitarbeiter und 2,5 % mehr als im Vorjahr.",
     "Die Firma hat 324 Mitarbeiter und 2,5 % mehr als im Vorjahr."),
    ("$m", "Revenue", 412.6, "Revenue is ${{Revenue | FY2026}}m.", "Revenue is $412.6m.", "Revenue is $426.6m."),
    ("$m", "Rooms", 85, "The hotel has {{Rooms | FY2026}} rooms.", "The hotel has 85 rooms.", "The hotel has 99 rooms."),
])
def test_the_unit_of_a_heading_is_never_written_by_code(desk, corner, name, v, text, want, new):  # noqa: F811
    root = desk.proj
    sheet(root / "Plan.xlsx", [corner, "FY2026"], [name, v], ["Costs", 7.5])
    word(root / "Memo.docx", text)
    close(root, wrote=["Plan.xlsx", "Memo.docx"])
    assert lines(root / "Memo.docx") == [want]
    sheet(root / "Plan.xlsx", [corner, "FY2026"], [name, v + 14], ["Costs", 7.5])
    said = close(root)
    assert lines(root / "Memo.docx") == [new] and "Memo.docx" in updated(said), said


def test_two_blocks_and_two_scales_side_by_side(desk):  # noqa: F811
    root = desk.proj

    def book(a, b):
        sheet(root / "Plan.xlsx", ["Group, $m", "FY2026"], ["Revenue", a], [], ["Site, $k", "FY2026"], ["Rent", b], ["Staff", 41])
    book(412.6, 850)
    word(root / "Memo.docx", "Rent is ${{Rent | FY2026}}k for {{Staff | FY2026}} people, revenue ${{Revenue | FY2026}}m.")
    close(root, wrote=["Plan.xlsx", "Memo.docx"])
    assert lines(root / "Memo.docx") == ["Rent is $850k for 41 people, revenue $412.6m."]
    book(420.1, 910)
    said = close(root)
    assert lines(root / "Memo.docx") == ["Rent is $910k for 41 people, revenue $420.1m."] and "Memo.docx" in updated(said), said


def test_a_scale_that_changed_in_the_workbook_is_not_known(desk):  # noqa: F811
    root = desk.proj
    sheet(root / "Plan.xlsx", ["$m", "FY2026"], ["Revenue", 412.6])
    word(root / "Memo.docx", "Revenue is ${{Revenue | FY2026}}m.")
    close(root, wrote=["Plan.xlsx", "Memo.docx"])
    sheet(root / "Plan.xlsx", ["$k", "FY2026"], ["Revenue", 412600])
    said = close(root)
    assert lines(root / "Memo.docx") == ["Revenue is $412.6m."] and "Memo.docx" not in updated(said) and "Memo.docx" in said, said


# ---- C. nothing is cut from the person's text ----------------------------------------------------------------------------------------------
def test_a_reference_without_a_cell_leaves_the_sentence_as_it_is(desk):  # noqa: F811
    root = desk.proj
    plan(root / "Plan.xlsx")
    text = ["1. {{Plan!Z99}}", "Cover is {{DSCR | FY2026}} (excl. {{Plan!Z98}} of fees). The rate is fixed."]
    word(root / "Memo.docx", *text)
    said = close(root, "The margin (excl. {{Plan!Z97}} of fees) is thin. The rate is fixed.", wrote=["Plan.xlsx", "Memo.docx"])
    assert lines(root / "Memo.docx") == [text[0], text[1].replace("{{DSCR | FY2026}}", "1.31x")]
    assert said.startswith("The margin (excl. [Plan!Z97] of fees) is thin. The rate is fixed.")
    assert "Memo.docx: \u201c1. [Plan!Z99]\u201d has no figure behind it" in said and "(excl. [Plan!Z98] of fees)" in said and "It is not finished" in said, said


# ---- D. a cell under another heading is another figure ---------------------------------------------------------------------------------------
@pytest.fixture()
def memo(desk):  # noqa: F811
    root = desk.proj
    plan(root / "Plan.xlsx")
    word(root / "Memo.docx", "Cover is {{Plan!B2}} in FY2026 and {{Plan!C2}} in FY2027.")
    close(root, wrote=["Plan.xlsx", "Memo.docx"])
    assert lines(root / "Memo.docx") == ["Cover is 1.31x in FY2026 and 1.42x in FY2027."]
    return root


def change(root, do):
    wb = openpyxl.load_workbook(root / "Plan.xlsx")
    do(wb)
    wb.save(root / "Plan.xlsx")
    return close(root)


def test_a_plan_rolled_forward_a_year(memo):
    def roll(wb):
        for c, y, v in zip("BCD", (2027, 2028, 2029), (1.45, 1.55, 1.66)):
            wb["Plan"][c + "1"], wb["Plan"][c + "2"] = f"FY{y}", v
    said = change(memo, roll)
    assert lines(memo / "Memo.docx") == ["Cover is 1.31x in FY2026 and 1.45x in FY2027."]
    assert "Memo.docx" not in updated(said) and "DSCR, FY2026 may still say 1.31x, Plan!B2 is DSCR, FY2027 now" in said, said


def test_a_row_that_means_something_else_now(memo):
    def other(wb):
        wb["Plan"]["A2"], wb["Plan"]["B2"], wb["Plan"]["C2"] = "Interest cover", 3.31, 3.42
    said = change(memo, other)
    assert lines(memo / "Memo.docx") == ["Cover is 1.31x in FY2026 and 1.42x in FY2027."] and "Memo.docx" not in updated(said) and "Plan!B2 is Interest cover" in said, said


def test_to_be_agreed_in_a_cell_is_the_same_workbook(memo):
    def later(wb):
        wb["Plan"]["B2"], wb["Plan"]["C2"] = "to be agreed", 1.5
    said = change(memo, later)
    assert "another workbook" not in said and "Plan!B2 says \u201cto be agreed\u201d, which is no number" in said and "Memo.docx" not in updated(said), said
    assert lines(memo / "Memo.docx") == ["Cover is 1.31x in FY2026 and 1.50x in FY2027."]


@pytest.mark.parametrize("what", ["sheet", "file", "row put in"])
def test_a_new_name_or_a_new_row_is_followed(memo, what):
    def new(wb):
        ws = wb["Plan"]
        ws["B2"] = 1.11
        if what == "sheet":
            ws.title = "Plan v2"
        if what == "row put in":
            ws.insert_rows(2)
            ws["A2"], ws["B2"] = "Tax rate", .25
    if what == "file":
        (memo / "Plan.xlsx").rename(memo / "Model v2.xlsx")
        plan(memo / "Model v2.xlsx", (1.11, 1.42, 1.55))
        said = close(memo)
    else:
        said = change(memo, new)
    assert lines(memo / "Memo.docx") == ["Cover is 1.11x in FY2026 and 1.42x in FY2027."] and "Memo.docx" in updated(said) and "another workbook" not in said, said


# ---- E. put in by hand ---------------------------------------------------------------------------------------------------------------------
def test_a_change_taken_back_and_a_word_typed_is_filled_again(memo):
    old = (memo / "Memo.docx").read_bytes()
    plan(memo / "Plan.xlsx", (1.11, 1.42, 1.55))
    close(memo)
    (memo / "Memo.docx").write_bytes(old)                  # Undo, and then a word of the person
    d = Document(str(memo / "Memo.docx"))
    d.add_paragraph("Seen by the committee.")
    d.save(str(memo / "Memo.docx"))
    said = close(memo)
    assert lines(memo / "Memo.docx")[0] == "Cover is 1.11x in FY2026 and 1.42x in FY2027.", said
    d = Document(str(memo / "Memo.docx"))
    p = d.paragraphs[0]
    p.runs[0].text, _ = p.text.replace("1.11x", "1.25x"), [setattr(r, "text", "") for r in p.runs[1:]]
    d.save(str(memo / "Memo.docx"))
    plan(memo / "Plan.xlsx", (1.12, 1.42, 1.55))
    said = close(memo)
    assert "1.25x" in lines(memo / "Memo.docx")[0] and "Memo.docx says 1.25x for DSCR, FY2026, the workbook 1.12x" in said, said


# ---- F. a figure with its scale is a number --------------------------------------------------------------------------------------------------
def test_a_cell_that_is_one_figure_with_its_scale_names_no_column(desk):  # noqa: F811
    assert S.value("23,6 Mio. \u20ac") == 23.6e6 and S.value("23.6 \u0645\u0644\u064a\u0648\u0646 \u062c\u0646\u064a\u0647") == 23.6e6
    assert S.value("23,6 Mio. \u20ac Umsatz") is None
    root = desk.proj
    sheet(root / "Plan.xlsx", ["Mio. \u20ac", *YEARS], ["Umsatz", 23.6, 24.1, 25.2], ["EBITDA", 4.1, 4.4, 4.9])
    word(root / "Memo.docx", "Der Plan in Zahlen, 2,5 % mehr als im Vorjahr:", table=[["", *YEARS], ["Umsatz", *(f"{{{{Umsatz | {y}}}}} Mio. \u20ac" for y in YEARS)], ["EBITDA", *(f"{{{{EBITDA | {y}}}}} Mio. \u20ac" for y in YEARS)]])
    close(root, wrote=["Plan.xlsx", "Memo.docx"])
    sheet(root / "Plan.xlsx", ["Mio. \u20ac", *YEARS], ["Umsatz", 23.6, 24.7, 25.2], ["EBITDA", 4.1, 4.4, 5.3])
    said = close(root)
    got = grid(Document(str(root / "Memo.docx")).tables[0])
    assert got[1][1:] == ["23,6 Mio. \u20ac", "24,7 Mio. \u20ac", "25,2 Mio. \u20ac"] and got[2][3] == "5,3 Mio. \u20ac" and "Memo.docx" in updated(said), (got, said)
    assert {u["name"] for u in B.load(CHAT)["used"] if u["text"].startswith("4,4")} == {"EBITDA, FY2027"} or got[2][2] == "4,4 Mio. \u20ac"
