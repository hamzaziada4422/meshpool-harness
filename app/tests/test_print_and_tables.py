"""Workbooks print one page wide in landscape; numbers in Word tables align right."""
import os

from docx import Document
from openpyxl import load_workbook

from engines.sheets import builder as B
from meshpool_harness.agent import office_mcp_server as O


def test_workbooks_print_one_page_wide(tmp_path):
    wb = B.new_workbook()
    ws = wb["Calc"]
    ws["A1"], ws["B6"] = "Model", 1
    ws.freeze_panes = "B4"
    wb.save(tmp_path / "m.xlsx")
    w = load_workbook(tmp_path / "m.xlsx")["Calc"]
    assert w.page_setup.orientation == "landscape"
    assert w.sheet_properties.pageSetUpPr.fitToPage and w.page_setup.fitToWidth == 1 and w.page_setup.fitToHeight == 0
    assert w.print_title_rows == "$1:$3"                  # the rows above the frozen pane repeat on every page


def test_word_tables_align_numbers_right(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    md = ("| Company | EV ($m) | EV/EBITDA | Note |\n|---|---|---|---|\n| Acme | 1,234 | 12.5x | leader |\n"
          "| Beta | (45) | NM | loss-making |\n")
    O.make_document(markdown=md, filename="t.docx", _clarity=False)
    path = next(os.path.join(r, f) for r, _, fs in os.walk(tmp_path) for f in fs if f == "t.docx")
    rows = Document(path).tables[0].rows
    align = [str(c.paragraphs[0].alignment) for c in rows[1].cells]
    assert align[0] == "None" and align[3] == "None"      # text stays left
    assert "RIGHT" in align[1] and "RIGHT" in align[2]


def test_headings_of_a_script_get_the_typeface_of_the_workbook(tmp_path):
    """Font(bold=True) names no typeface and no size: the headings came out in another one than the figures (26 Dec 2026)."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from meshpool_harness import xl_charts as X
    wb = Workbook()
    ws = wb.active
    ws["A1"], ws["A2"], ws["A3"], ws["A4"] = "Summary", "Price", 2350, "Note"
    ws["A1"].font, ws["A2"].font, ws["A4"].font = Font(bold=True, size=14), Font(bold=True, color="FFFFFF"), Font(name="Georgia", size=9)
    p = tmp_path / "m.xlsx"
    wb.save(p)
    assert X.print_one_page_wide(p) == 2 and X.print_one_page_wide(p) == 0
    ws = load_workbook(p).active
    got = [(ws[a].font.name, ws[a].font.sz, bool(ws[a].font.b)) for a in ("A1", "A2", "A3", "A4")]
    assert got == [("Calibri", 14, True), ("Calibri", 11, True), ("Calibri", 11, False), ("Georgia", 9, False)]
    assert ws["A2"].font.color.rgb == "00FFFFFF"


def test_a_look_at_a_new_workbook_shows_it_as_the_turn_will_leave_it(tmp_path):
    """The model saw a five-column table cut over two pages, though the finished file prints one page wide (26 Dec 2026)."""
    from openpyxl import Workbook

    from meshpool_harness import view as V
    wb = Workbook()
    ws = wb.active
    for r in range(1, 9):
        ws.append([f"Line {r}", *range(r, r + 9)])
    for c in "ABCDEFGHIJ":
        ws.column_dimensions[c].width = 16
    p = tmp_path / "Wide.xlsx"
    wb.save(p)
    was = p.read_bytes()
    assert len(V.render(str(p), out_dir=tmp_path / "theirs")["shots"]) > 1          # nobody said the turn made it: as it stands
    got = V.render(str(p), out_dir=tmp_path / "out", made=["Sheet"])
    assert len(got["shots"]) == 1 and p.read_bytes() == was, got
    assert "Line 8" in V.texts[got["shots"][0][1]]


def test_the_page_set_up_libreoffice_writes_is_nobodys_choice_and_a_chosen_one_stays(tmp_path):
    """A copy of a model saved by LibreOffice (full size, no fit) was shown cut over ten pages, its new sheet not at all (26 Dec 2026)."""
    from openpyxl import Workbook

    from meshpool_harness import view as V
    from meshpool_harness import xl_charts as X
    wb = Workbook()
    for i, scale in enumerate((100, 100, 70)):
        ws = wb.active if not i else wb.create_sheet()
        for r in range(1, 9):
            ws.append([f"Line {r}", *range(r, r + 12)])
        ws.page_setup.orientation, ws.page_setup.paperSize, ws.page_setup.scale = "portrait", 9, scale
        ws.page_setup.fitToWidth, ws.sheet_properties.pageSetUpPr.fitToPage = 1, False
        if i == 1:
            from openpyxl.worksheet.pagebreak import Break
            ws.col_breaks.append(Break(id=4))
    p = tmp_path / "model.xlsx"
    wb.save(p)
    assert len([n for n, _ in V.render(str(p), out_dir=tmp_path / "out")["shots"]]) >= 3
    assert X.print_one_page_wide(p) == 1 and X.print_one_page_wide(p) == 0
    a, b, c = load_workbook(p).worksheets
    assert a.sheet_properties.pageSetUpPr.fitToPage and a.page_setup.paperSize == 9 and a.page_setup.orientation == "landscape"
    assert not b.sheet_properties.pageSetUpPr.fitToPage and not c.sheet_properties.pageSetUpPr.fitToPage and c.page_setup.scale == 70


def test_a_short_table_stands_whole_on_one_page_and_a_long_one_may_break(tmp_path, monkeypatch):
    """One row of eight was left at the foot of the page before the others (covenant case, 26 Dec 2026)."""
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    for rows, held in ((8, 7), (40, 1)):
        O.make_document("Tests\n\n| Date | Ratio |\n|---|---|\n" + "\n".join(f"| Q{i} | {i}.5x |" for i in range(1, rows)), f"t{rows}.docx")
        t = Document(tmp_path / f"t{rows}.docx").tables[0]
        assert [bool(r.cells[0].paragraphs[0].paragraph_format.keep_with_next) for r in t.rows].count(True) == held
        assert not t.rows[-1].cells[0].paragraphs[0].paragraph_format.keep_with_next


def test_a_french_figure_is_a_figure_and_stays_with_its_unit(tmp_path, monkeypatch):
    """A results note for clients: "1 260,0" stood at the left of its column, and "5,6 %" was broken over two lines (26 Dec 2026)."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    from meshpool_harness import mdblocks as M
    from meshpool_harness.agent import office_mcp_server as O
    assert M.held("Objectif : 5,6 % de 1 258,3 M€, « net »") == "Objectif\u00a0: 5,6\u00a0% de 1\u00a0258,3\u00a0M€, «\u00a0net\u00a0»"
    for same in ("In 2025 360 people came, 3 of 4 left: why? 12 May 2026", "https://a.eu/x?y=1 is the page", "a ratio of 3:1"):
        assert M.held(same) == same
    monkeypatch.chdir(tmp_path)
    O.make_document("Estimations\n\n| 2026, M€ | Avant | Consensus |\n|---|---|---|\n| Ventes | 1 256,4 | 1 260,0 |\n| Marge | 15,7 % | +0,8 pt |\n| BPA | 3,24 | |\n", "n.docx")
    d = Document(next(tmp_path.rglob("n.docx")))
    assert all(d.tables[0].cell(r, 2).paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.RIGHT for r in (1, 2))
    got = O.edit_office_file(str(next(tmp_path.rglob("n.docx"))), [{"op": "replace_text", "find": "15,7 %", "replace": "15,5 %"}], in_place=True)
    d = Document(next(tmp_path.rglob("n.docx")))
    assert "15,5" in d.tables[0].cell(2, 1).text, got
