"""Every table of a set of files on clean sheets, each with its file, page, unit and periods (31 Dec 2026: "pull every table out of these reports"
gave a script of the model's own, without pages or units).

Door: the office tool document_tables(files, save_as). The workbook has a sheet Contents, with a line for each table (file, page, title, unit,
periods, a link to its sheet), and a sheet for each table. No model is needed for text files."""
import re

import pytest
from openpyxl import load_workbook

import build_desk as D
from engines.forge.common import find_soffice

RENTS = [["Shop", "2025", "2024"], ["Maadi", "1,250", "1,100"], ["Zamalek", "3,400.5", "3,150"], ["Fees", "(75)", "(60)"], ["Total", "4,575.5", "4,190"]]


def _tables(folder, *names):
    """(what the tool said, the workbook, its sheets of tables), None for the workbook when none was made."""
    text, bad = D.office("document_tables", folder, model=None, files=list(names), save_as="Tables.xlsx")
    assert not bad, text
    p = folder / "Tables.xlsx"
    wb = load_workbook(p) if p.exists() else None
    skip = {"Contents", "Not on a sheet", "Notes", "Sources"}
    return text, wb, [ws for ws in wb.worksheets if ws.title not in skip] if wb else []


def _numbers(ws) -> list:
    return [c.value for row in ws.iter_rows() for c in row if isinstance(c.value, (int, float)) and not isinstance(c.value, bool)]


def _row(ws, label) -> list:
    at = D.find(ws, label, exact=True)
    assert at is not None, D.words_of(ws)
    return [c.value for c in ws[at.row] if c.column > at.column and isinstance(c.value, (int, float))]


# ------------------------------------------------------------------------------------------------ tables that are there
@pytest.mark.parametrize("kind", ["pdf", "word"])
def test_a_table_comes_with_its_figures_page_unit_and_periods(kind, tmp_path):
    title = "Rent of the shops (EGP thousand)"
    if kind == "pdf":
        D.pdf(tmp_path / "Report.pdf", ["A first page with words only. " * 8, [title, RENTS]])
    else:
        D.word(tmp_path / "Report.docx", "A first page with words only. " * 8, title, RENTS)
    name = "Report.pdf" if kind == "pdf" else "Report.docx"
    text, wb, sheets = _tables(tmp_path, name)
    assert len(sheets) == 1, (text, wb.sheetnames)
    ws = sheets[0]
    assert _row(ws, "Maadi") == [1250, 1100] and _row(ws, "Zamalek") == [3400.5, 3150] and _row(ws, "Total") == [4575.5, 4190]
    assert _row(ws, "Fees") == [-75, -60]                                          # brackets are a minus
    line = next(r for r in wb["Contents"].iter_rows() if any(name in str(c.value) for c in r))
    said = " | ".join(str(c.value) for c in line if c.value is not None)
    assert "Rent of the shops" in said and re.search(r"EGP", said) and "thousand" in said and "2025" in said and "2024" in said, said
    if kind == "pdf":
        assert re.search(r"(?<![\d,.])2(?![\d,.])", said), said
    assert any(ws.title in D.leads_to(c) for c in line), [D.leads_to(c) for c in line]


def test_a_table_that_goes_on_over_the_page_is_one(tmp_path):
    head, rows = ["Unit", "Tenant", "Rent"], [[f"U{n}", f"Tenant {n}", f"{1000 + n:,}"] for n in range(1, 61)]
    D.pdf(tmp_path / "roll.pdf", [["Rent roll (EGP)", [head, *rows[:40]]], [[head, *rows[40:]]]])
    _, wb, sheets = _tables(tmp_path, "roll.pdf")
    assert len(sheets) == 1, wb.sheetnames
    assert [v for v in _numbers(sheets[0]) if 1000 < v < 1100] == list(range(1001, 1061))
    assert len([c for c in D.cells(wb) if c.value == "Tenant" and c.parent is sheets[0]]) == 1      # the heading once


def test_a_sum_that_does_not_add_up_is_asked_about(tmp_path):
    rows = [*RENTS[:-1], ["Total", "4,675.5", "4,190"]]
    D.pdf(tmp_path / "Report.pdf", [["Rent of the shops (EGP thousand)", rows]])
    text, wb, _ = _tables(tmp_path, "Report.pdf")
    said = text + "\n" + "\n".join(D.words_of(ws) for ws in wb.worksheets)
    assert re.search(r"4,?675\.5", said) and re.search(r"4,?575\.5", said) and "?" in text, text


def test_arabic_tables_have_their_figures(tmp_path):
    rows = [[c.translate(D.DIGITS).replace(",", "٬") if re.search(r"\d", c) else c for c in r] for r in
            [["البند", "2025", "2024"], ["الإيرادات", "12,500", "11,300"], ["التكاليف", "(7,200)", "(6,900)"], ["الربح", "5,300", "4,400"]]]
    D.word(tmp_path / "تقرير.docx", "قائمة الدخل (بالألف جنيه)", rows)
    _, wb, sheets = _tables(tmp_path, "تقرير.docx")
    assert _row(sheets[0], "الإيرادات") == [12500, 11300] and _row(sheets[0], "التكاليف") == [-7200, -6900]
    assert "2025" in D.words_of(wb["Contents"]) or "٢٠٢٥" in D.words_of(wb["Contents"])


@pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
def test_an_arabic_table_of_a_pdf_has_its_figures(tmp_path):
    import subprocess
    rows = [["البند", "٢٠٢٥", "٢٠٢٤"], ["الإيرادات", "١٢٬٥٠٠", "١١٬٣٠٠"], ["التكاليف", "٧٬٢٠٠", "٦٬٩٠٠"], ["الربح", "٥٬٣٠٠", "٤٬٤٠٠"]]
    d = D.word(tmp_path / "تقرير.docx", "قائمة الدخل (بالألف جنيه)", rows)
    subprocess.run([find_soffice(), f"-env:UserInstallation={(tmp_path / 'lo').as_uri()}", "--headless", "--convert-to", "pdf", "--outdir", str(tmp_path), d], check=True, capture_output=True, timeout=120)
    _, _, sheets = _tables(tmp_path, "تقرير.pdf")
    assert {12500, 11300, 7200, 6900, 5300, 4400} <= set(_numbers(sheets[0])), _numbers(sheets[0])


def test_what_can_not_be_read_as_a_number_stays_as_printed(tmp_path):
    rows = [["Shop", "2025", "2024"], ["Maadi", "1,250", "n/a"], ["Zamalek", "3,400", "12-15"], ["Giza", "900", "880"]]
    D.word(tmp_path / "a.docx", "Rent of the shops (EGP)", rows)
    _, _, sheets = _tables(tmp_path, "a.docx")
    assert _row(sheets[0], "Maadi") == [1250] and "n/a" in D.words_of(sheets[0]) and "12-15" in D.words_of(sheets[0])


def test_figures_that_reached_no_sheet_are_named(tmp_path):
    """A figure inside the table's area that belongs to no column: counted and named, not dropped."""
    p = tmp_path / "a.pdf"
    D.pdf(p, [["Rent of the shops (EGP)", RENTS]])
    import fitz
    d = fitz.open(p)
    d[0].insert_text((272, d[0].search_for("Maadi")[0].y1 + 7), "8,888", fontsize=5)
    d.saveIncr()
    text, wb, sheets = _tables(tmp_path, "a.pdf")
    on = [v for ws in sheets for v in _numbers(ws)]
    assert 8888 in on or "8,888" in text + "\n".join(D.words_of(ws) for ws in wb.worksheets), text


def test_the_tables_of_several_files_keep_apart(tmp_path):
    D.word(tmp_path / "a.docx", "Rent (EGP)", RENTS)
    D.word(tmp_path / "b.docx", "Rent (EGP)", [*RENTS[:1], ["Giza", "77", "66"], ["Total", "77", "66"]])
    _, wb, sheets = _tables(tmp_path, "a.docx", "b.docx")
    assert len(sheets) == 2 and "a.docx" in D.words_of(wb["Contents"]) and "b.docx" in D.words_of(wb["Contents"])


# ---------------------------------------------------------------------------------------- right files: nothing is raised
def test_two_tables_with_other_headings_stay_two(tmp_path):
    D.pdf(tmp_path / "a.pdf", [["Rent of the shops (EGP)", RENTS], ["Staff by city", [["City", "Women", "Men"], ["Cairo", "14", "11"], ["Luxor", "6", "9"]]]])
    _, wb, sheets = _tables(tmp_path, "a.pdf")
    assert len(sheets) == 2, wb.sheetnames


def test_page_numbers_dates_and_a_contents_list_make_no_table(tmp_path):
    prose = "On 14 March 2025 the board met in Cairo and 7 of its 9 members agreed to open 3 shops by 30 June 2026. " * 5
    toc = ["Contents", "1. Letter to the owners .......... 3", "2. The market in 2025 .......... 11", "3. Statements .......... 24", "Page 2 of 40"]
    D.pdf(tmp_path / "a.pdf", [[prose, "Page 1 of 40"], toc])
    text, wb, sheets = _tables(tmp_path, "a.pdf")
    assert sheets == [] and "no table" in text.lower(), (text, wb and wb.sheetnames)


@pytest.mark.parametrize("rows", [RENTS, RENTS[:-1]], ids=["a total that adds up", "no total"])
def test_a_right_table_gets_no_question(rows, tmp_path):
    D.word(tmp_path / "a.docx", "Rent of the shops (EGP thousand)", rows)
    text, wb, sheets = _tables(tmp_path, "a.docx")
    assert len(sheets) == 1 and "?" not in text + D.words_of(sheets[0]), text


def test_a_file_outside_the_project_is_refused(tmp_path):
    home, out = tmp_path / "chat", tmp_path / "private"
    home.mkdir()
    out.mkdir()
    D.word(out / "a.docx", "Rent (EGP)", RENTS)
    text, bad = D.office("document_tables", home, model=None, files=[str(out / "a.docx")], save_as="T.xlsx")
    assert bad and "outside" in text and not (home / "T.xlsx").exists()


# ------------------------------------------------------------------------------------------------ pages as they are printed
def _found(path):
    from engines.research import tables as T
    return T.extract([path])


def test_headings_printed_close_together_stand_over_their_own_columns():
    """Page 2 of a results release of Oriental Weavers (public): nine columns, their headings a word apart, and two more tables under it."""
    from pathlib import Path
    got = [t for t in _found(Path(__file__).parent / "fixtures" / "egx" / "orwe_4q2025_release_p3_p5.pdf").tables if t.page == 2]
    assert [t.title for t in got] == ["Income Statement Summary", "Balance Sheet Summary", "Cash Flow Summary"]
    assert got[0].rows[0] == ["EGP m", "4Q 24", "3Q 25", "4Q 25", "QoQ", "YoY", "FY 24", "FY 25", "YoY"]
    assert got[0].rows[1] == ["Revenue", "7,087", "6,897", "7,161", "4%", "1.5%", "24,289", "26,623", "9.6%"]
    assert {t.unit for t in got} == {"EGP m"} and _found(got[0].file).asked == []


def test_two_tables_side_by_side_are_two(tmp_path):
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(tmp_path / "a.pdf"))
    for x, y0, rows in ((50, 700, [("Measure", "Value"), ("Price", "237.82"), ("Target", "307.69"), ("Model", "100.65"), ("Low", "90.10")]),
                        (330, 692, [("Input", "Needs"), ("Growth", "45.6%"), ("Margin", "58.8%"), ("WACC", "5.7%")])):
        for k, (a, b) in enumerate(rows):
            c.drawString(x, y0 - 22 * k, a)
            c.drawRightString(x + 160, y0 - 22 * k, b)
    c.save()
    assert [[r[0] for r in t.rows] for t in _found(tmp_path / "a.pdf").tables] == [["Measure", "Price", "Target", "Model", "Low"], ["Input", "Growth", "Margin", "WACC"]]


@pytest.mark.parametrize("angle", [90, 180, 270])
def test_a_table_printed_on_its_side_is_read(angle, tmp_path):
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(tmp_path / "a.pdf"), pagesize=(600, 800))
    c.translate(300, 400)
    c.rotate(angle)
    for k, row in enumerate(RENTS):
        c.drawString(-200, 100 - 16 * k, row[0])
        c.drawRightString(0, 100 - 16 * k, row[1])
        c.drawRightString(90, 100 - 16 * k, row[2])
    c.save()
    assert [t.rows for t in _found(tmp_path / "a.pdf").tables] == [RENTS]


def test_running_text_in_two_columns_is_no_table(tmp_path):
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(tmp_path / "a.pdf"))
    for k in range(20):
        c.drawString(50, 780 - 14 * k, f"In {2005 + k} the group sold {k + 11} shops and kept the rest,")
        c.drawString(320, 780 - 14 * k, f"while its {k + 30} partners asked for a new plan in")
    c.save()
    assert _found(tmp_path / "a.pdf").tables == []


@pytest.mark.parametrize("rows", [[["Maadi", "1,250", "31.0"], ["Giza", "900", "32.5"], ["Tanta", "850", "31.0"], ["Total", "3,000", "31.5"]],
                                  [["Maadi", "1,250", "30.0"], ["Giza", "900", "34.0"], ["Total", "2,150", "32.0"]]], ids=["three shops", "two shops"])
def test_an_average_in_the_total_line_is_not_asked_about(rows, tmp_path):
    D.word(tmp_path / "a.docx", "Shops (EGP)", [["Shop", "Rent", "Price for a metre"], *rows])
    assert _found(tmp_path / "a.docx").asked == []


def test_a_scanned_page_is_read_by_the_reader_of_scans_and_what_is_unclear_is_said(tmp_path, monkeypatch):
    """The reading itself is a stand-in: no reader of scans is installed here."""
    from PIL import Image

    from meshpool_harness import scanread as SR
    from report_pages import page
    Image.new("RGB", (1240, 1754), "white").save(tmp_path / "scan.pdf")
    assert "scan.pdf, page 1: a scan" in _found(tmp_path / "scan.pdf").left[0]            # not read: said, not dropped
    p = page(0, "pl", [("Net sales", 11500, 11300), ("Cost", -7200, -6900)], (2025, 2024), "(EGP thousand)", "Income statement")
    p.rows[1].cells[0].status = "unsure"
    monkeypatch.setattr(SR, "read_pdf", lambda path, **k: SR.DocRead(str(path), k["infos"] if "infos" in k else [], pages={0: p}))
    got = _found(tmp_path / "scan.pdf")
    t = got.tables[0]
    assert t.rows == [["", "2025", "2024"], ["Net sales", "11,500", "11,300"], ["Cost", "(7,200)", "(6,900)"]] and t.unit == "EGP thousand" and t.page == 1
    assert t.unsure == ["Cost: (7,200)"] and got.left == []


def test_a_picture_in_a_page_of_text_is_named(tmp_path):
    from PIL import Image
    from reportlab.pdfgen import canvas
    Image.new("RGB", (900, 500), "grey").save(tmp_path / "p.png")
    c = canvas.Canvas(str(tmp_path / "a.pdf"))
    c.drawString(50, 780, "The table below is a picture of the rents of all the shops in Cairo and Giza this year.")
    c.drawImage(str(tmp_path / "p.png"), 50, 300, 450, 250)
    c.save()
    got = _found(tmp_path / "a.pdf")
    assert got.tables == [] and "pictures on page 1" in got.left[0], got


# ------------------------------------------------------------------------------------- note numbers in brackets are no figures
INCOME = [["Sales", "(4)", "8,200", "7,900"], ["Cost of sales", "(5)", "(5,100)", "(4,800)"], ["Other income", "(8)", "120", "90"], ["Profit", "", "3,220", "3,190"]]


def _sheet_of(tmp_path, head, rows):
    from engines.research import tables as TB
    t = TB.Table(tmp_path / "Report.pdf", "Statement", [head, *[list(r) for r in rows]], 1, page=1, last=1)
    found = TB.Found([t], [], TB._asks(t))
    TB.to_excel(found, str(tmp_path / "t.xlsx"))
    ws = load_workbook(tmp_path / "t.xlsx").worksheets[1]
    return found.asked, {ws.cell(r, 1).value: [ws.cell(r, c).value for c in range(2, len(head) + 1)] for r in range(6, ws.max_row + 1)}


@pytest.mark.parametrize("head", ["Note", "", "\u0625\u064a\u0636\u0627\u062d"])
def test_note_numbers_in_brackets_stay_as_printed(head, tmp_path):
    asked, rows = _sheet_of(tmp_path, ["", head, "2025", "2024"], INCOME)
    assert rows["Sales"] == ["(4)", 8200, 7900] and rows["Cost of sales"] == ["(5)", -5100, -4800] and not asked, (rows, asked)


@pytest.mark.parametrize("head, rows", [
    (["Region", "Change", "2025", "2024"], [["North", "(3)", "97", "100"], ["South", "(5)", "95", "100"], ["Total", "(8)", "192", "200"]]),        # it has its total
    (["Region", "", "Sales"], [["North", "(4)", "100"], ["South", "", "200"], ["West", "(5)", "300"], ["Total", "(9)", "600"]]),                   # losses with a gap
    (["Region", "", "Sales"], [["North", "(4)", "100"], ["South", "", "200"], ["West", "(5)", "350"]]),                                            # two alone prove nothing
    (["USD m", "2023", "2024"], [["Gulf", "(4)", "12"], ["Nile", "(5)", "9"], ["Delta", "(8)", "30"], ["Result", "", "51"]]),                      # a year stands over it
    (["Region", "Change", "Sales"], [["North", "(6)", "100"], ["South", "(2)", "200"], ["West", "(5)", "350"]]),
    (["Region", "Change", "Sales"], [["North", "(2)", "100"], ["South", "4", "200"], ["West", "(5)", "350"], ["Total", "", "650"]]),
])
def test_a_real_negative_stays_a_figure_and_raises_nothing(head, rows, tmp_path):
    asked, got = _sheet_of(tmp_path, head, rows)
    assert got[rows[0][0]][0] == -int(rows[0][1].strip("()")) and not asked, (got, asked)


def test_what_may_be_notes_or_losses_is_asked_and_left_as_printed(tmp_path):
    asked, got = _sheet_of(tmp_path, ["", "", "2025"], [["Land", "(4)", "500"], ["Stock", "(5)", "910"], ["Cash", "(6)", "20"]])
    assert got["Land"] == ["(4)", 500] and len(asked) == 1 and "(4) to (6)" in asked[0], (got, asked)
    asked, got = _sheet_of(tmp_path, ["", "", "2025", "2024"], [[r[0], n, *r[2:]] for r, n in zip(INCOME, ("(12)", "(3)", "(7)", ""))])
    assert got["Sales"] == ["(12)", 8200, 7900] and len(asked) == 1 and "(12) to (7)" in asked[0], (got, asked)
