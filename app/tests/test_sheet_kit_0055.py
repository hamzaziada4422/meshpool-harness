"""The table parts for a workbook the agent writes itself (0.0.55). A played case with the small model gave a buyer list with
bare headers, text cut off by the next column, ranks against the names, reserves as lines with a dash, and inputs of 5.75% shown
as 5.8%: the plain script has to come out well without the model thinking of design."""
import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import pytest
from openpyxl import load_workbook

from engines.forge.common import find_soffice

FILE = Path(__file__).resolve().parents[1] / "defaults" / "skills" / "excel-model" / "sheet.py"
spec = importlib.util.spec_from_file_location("sheet", FILE)
K = importlib.util.module_from_spec(spec)
spec.loader.exec_module(K)

WHY = "A chain of 210 dental centres that already opened in Tunisia in 2024 and has a team for buying abroad."
HEAD = ["Rank", "Buyer", "Based in", "Cheque from", "Cheque to", "Why call first", "Risk", "Last contact"]
ROWS = [[1, "Safsaf Health", "Riyadh", 15, 80, WHY, "Will want control from the first day, and says so.", "Oct 26"],
        [2, "Mistral Santé", "Lyon", 15, 50, "Fits.", "", "Jun 26"]]


def _made(tmp_path, build):
    b = K.Book()
    build(b)
    b.save(tmp_path / "a.xlsx")
    return b, load_workbook(tmp_path / "a.xlsx")


def test_every_text_of_a_wide_table_is_seen_in_full(tmp_path):
    b, wb = _made(tmp_path, lambda b: b.sheet("Call first", "Call Safsaf first", "USD million").table(HEAD, ROWS))
    ws = wb["Call first"]
    assert not b.faults
    head = next(r for r in range(1, 9) if ws.cell(r, 1).value == "Rank")
    for c in range(1, len(HEAD) + 1):
        cell, wide = ws.cell(head + 1, c), ws.column_dimensions[K.letter(c)].width
        assert ws.cell(head, c).fill.fgColor.rgb[-6:] != "000000" and ws.cell(head, c).font.bold
        if isinstance(cell.value, str):
            lines = 1 if len(cell.value) <= wide else K._rows(cell.value, wide - 1)
            assert cell.alignment.wrap_text and ws.row_dimensions[head + 1].height >= 15 * lines, cell.value
    assert sum(ws.column_dimensions[K.letter(c)].width for c in range(1, len(HEAD) + 1)) <= K.PAGE + 1      # not shrunk on paper
    assert ws.cell(head + 1, 2).alignment.indent == 1                                                       # air after the rank
    assert ws.page_setup.fitToWidth == 1 and ws.page_setup.orientation == "landscape" and ws.sheet_properties.pageSetUpPr.fitToPage
    assert ws.print_title_rows and ws.freeze_panes


@pytest.mark.parametrize("value,fmt,shown", [(0.0575, "0.0%", "0.00%"), (0.0225, "0%", "0.00%"), (0.03, "0.0%", "0.0%"), (6.25, "0.0x", '0.00"x"'),
                                             (49.6, "#,##0", "#,##0.0"), (1200, "#,##0", "#,##0"), (0.125, "0.0%", "0.0%"), (2350, "0.0", "0.0")])
def test_an_input_is_shown_with_every_place_it_was_typed_with(tmp_path, value, fmt, shown):
    _, wb = _made(tmp_path, lambda b: b.sheet("Inputs", "Inputs").inputs([("Margin", value, fmt, "Term sheet")]))
    cell = next(c for r in wb["Inputs"].iter_rows() for c in r if c.value == value)
    assert cell.number_format == shown and cell.font.color.rgb[-6:] == "0000FF"


def test_a_figure_worked_out_among_the_inputs_is_not_blue(tmp_path):
    _, wb = _made(tmp_path, lambda b: b.sheet("Inputs", "Inputs").inputs([("Loan", 560, "#,##0"), ("Fee", "=B5*2%", "0.0")]))
    assert next(c for r in wb["Inputs"].iter_rows() for c in r if c.value == "=B5*2%").font.color.rgb[-6:] == "222222"


def test_names_in_a_formula_become_cells_and_a_total_leaves_out_shares(tmp_path):
    def build(b):
        t = b.sheet("Budget's plan", "Sales grow", "EGP million").table(
            ["Line", "2026", "2027", "Growth"], [["Home", 410, 422, "=[2027]/[2026]-1"], ["Export", 95, 128, "=[2027]/[2026]-1"]], formats={"Growth": "0.0%"}, total="Total")
        assert t.at("2027", "Total") == "'Budget''s plan'!$C$7" and t.at("2026") == "'Budget''s plan'!$B$5:$B$6"
        with pytest.raises(KeyError, match="there are"):
            t.at("2028")
    _, wb = _made(tmp_path, build)
    ws = wb["Budget's plan"]
    assert ws["D5"].value == "=C5/B5-1" and ws["D5"].number_format == "0.0%" and ws["B7"].value == "=SUM(B5:B6)" and ws["D7"].value is None


def test_a_share_without_a_format_is_said(tmp_path):
    b, _ = _made(tmp_path, lambda b: b.sheet("A", "Shares").table(["Name", "Share"], [["x", 0.31], ["y", 0.69]]))
    assert len(b.faults) == 1 and 'formats={"Share": "0.0%"}' in b.faults[0]


def test_the_checks_say_ok_or_check(tmp_path):
    ref = []
    _, wb = _made(tmp_path, lambda b: ref.append(b.sheet("Checks", "Checks").checks([("Sources and uses", "=5", "=5"), ("Balance", "=1/0")])))
    ws = wb["Checks"]
    assert ref == ["'Checks'!$E$4"] and "COUNTIF(E5:E6" in ws["E4"].value
    assert '"ok"' in ws["E5"].value and "ISNUMBER(D5)" in ws["E5"].value and ws["D6"].value == "=B6-C6"
    assert len(ws.conditional_formatting) == 1


def test_an_arabic_book_reads_from_the_right(tmp_path):
    b = K.Book(rtl=True)
    b.sheet("المشترون", "نتصل أولا بصفصاف").table(["المشتري", "الشيك"], [["صفصاف", 15]])
    b.save(tmp_path / "a.xlsx")
    ws = load_workbook(tmp_path / "a.xlsx").active
    assert ws.sheet_view.rightToLeft and ws["A1"].alignment.horizontal == "right" and ws["A4"].alignment.readingOrder == 2


def test_the_example_at_the_top_runs_as_written_and_is_short(tmp_path):
    lines = FILE.read_text(encoding="utf-8").split('"""')[1].splitlines()
    assert len(lines) < 30
    code = "\n".join(x[4:] for x in lines if x.startswith("    "))
    done = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, capture_output=True, text=True, env={"TMPDIR": str(FILE.parent), "PYTHONDONTWRITEBYTECODE": "1"})
    assert done.returncode == 0 and "one page wide" in done.stdout, done.stderr + done.stdout
    wb = load_workbook(tmp_path / "Budget 2027.xlsx")
    assert wb.sheetnames == ["Inputs", "Budget"] and "All checks" in [c.value for c in wb["Budget"]["A"]] and re.match(r"=B5\*\(1\+'Inputs'!\$B\$5\)", wb["Budget"]["C5"].value)


def test_a_workbook_written_by_hand_is_set_up_to_be_read_and_printed(tmp_path):
    """The small model wrote its budget and its LBO with plain openpyxl: 19 printed pages with sources on another page than their
    figures, headers on the left of figures on the right (27 Dec 2026)."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = "Inputs"
    ws.append(["Inputs. Blue figures are typed from the source files and everything else in the workbook is a formula."])
    ws.append([])
    ws.append(["Item", "Unit", "Value", "Actual minus budget (cost up is plus)", "Source"])
    for i in range(40):
        ws.append([f"Fresh milk: budget tonnes sold in month {i}", "t", 2400 + i, f"=C{i + 4}*2", "Budget 2026, sheet Volumes and prices, column for October"])
    for c in ws[3]:
        c.font = Font(bold=True)
    kept = {c.coordinate: (c.value, c.number_format, c.font.color and c.font.color.rgb) for r in ws.iter_rows() for c in r}
    K.finish(wb)
    wb.save(tmp_path / "x.xlsx")
    ws = load_workbook(tmp_path / "x.xlsx").active
    assert all((ws[k].value, ws[k].number_format, ws[k].font.color and ws[k].font.color.rgb) == v for k, v in kept.items())
    assert ws.sheet_properties.pageSetUpPr.fitToPage and ws.page_setup.fitToWidth == 1 and ws.page_setup.orientation == "landscape"
    assert ws["C3"].alignment.horizontal == ws["D3"].alignment.horizontal == "right" and ws["E4"].alignment.indent == 1
    assert ws.column_dimensions["A"].width >= len(ws["A20"].value) and ws.column_dimensions["E"].width >= len(ws["E4"].value)
    assert ws.column_dimensions["D"].width < 20 and ws["D3"].alignment.wrap_text


def test_a_sheet_added_by_hand_to_a_book_is_set_up_too(tmp_path):
    b = K.Book()
    b.sheet("Inputs", "Inputs").table(["Line", "2026"], [["Sales", 10]])
    ws = b.wb.create_sheet("Model")
    ws.append(["EUR million", 2026, 2027])
    ws.append(["EBITDA after capitalised development and leases", 10, "=B2*2"])
    b.save(tmp_path / "x.xlsx")
    assert ws.page_setup.fitToWidth == 1 and ws.column_dimensions["A"].width > 45 and not ws.sheet_view.showGridLines


def test_a_new_sheet_in_their_file_is_set_up_and_their_sheets_stay(tmp_path):
    """Journals added to last month's reconciliation printed over eleven pages, the credit side on pages of its own."""
    from openpyxl import Workbook
    wb = Workbook()
    theirs = wb.active
    theirs.append(["Order", "Why"])
    theirs.append(["884486", "Second posting of this order on 17 November, same amount"])
    before = (theirs.column_dimensions["B"].width, theirs.page_setup.orientation, theirs.page_setup.fitToWidth, theirs.sheet_properties.pageSetUpPr)
    ws = wb.create_sheet("Journals")
    ws.append(["Journal", "Account", "Name", "Debit", "Credit", "Text"])
    for i in range(60):
        ws.append([f"J{i:02}", "1310", "Receivable from payment provider", 0, 24.9, "Refund of an order at the provider, not booked"])
    K.finish(ws)
    assert ws.sheet_properties.pageSetUpPr.fitToPage and ws.page_setup.fitToWidth == 1 and ws.print_title_rows
    assert before == (theirs.column_dimensions["B"].width, theirs.page_setup.orientation, theirs.page_setup.fitToWidth, theirs.sheet_properties.pageSetUpPr)


def test_a_table_written_by_hand_gets_a_header_and_its_amounts_are_read():
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    for row in (["October, EGP million"], [], ["Account", "Name", "Movement", "Actual", "Status"],
                [4001, "Sales", -94869520, '=SUMIF(TB!E:E,"Fresh milk",TB!D:D)', '=IF(C4<0,"ok","check")'],
                [5010, "Raw milk", 124962240, '=SUMIF(TB!E:E,"Raw milk",TB!D:D)', '=IF(C5>0,"ok","check")'],
                [6010, "Wages", 18950000, '=SUMIF(TB!E:E,"Labour",TB!D:D)', '=IF(C6>0,"ok","check")']):
        ws.append(row)
    K.finish(wb)
    assert all(c.font.b and c.border.bottom.style for c in ws[3]) and not ws["B4"].font.b
    assert [ws[f"{c}3"].alignment.horizontal for c in "CD"] == ["right", "right"] and ws["D4"].alignment.horizontal is None
    assert ws["E4"].alignment.horizontal == "left"
    assert ws["C4"].number_format == "#,##0" and ws["A4"].number_format == "General"


def test_words_of_an_arabic_sheet_written_by_hand_stand_on_the_right():
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.sheet_view.rightToLeft = True
    for r in [["البند", "القيمة", "المصدر"], ["المبيعات", 288.9, "تقرير الإنتاج"]]:
        ws.append(r)
    K.finish(wb)
    assert ws["C2"].alignment.horizontal == "right" and ws.sheet_view.rightToLeft


def test_a_value_and_its_unit_stand_apart_and_a_percent_is_said_once():
    """"0.4200 x" and "28.2% %" stood edge to edge in a played merger model, and its headers on the left (27 Dec 2026)."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    for r in [["Item", "Value", "Unit"], [], ["Terms"], ["Exchange ratio", 0.42, "x"], ["Premium", 0.282, "%"], ["Cash", 1.8, "A$"]]:
        ws.append(r)
    ws["B5"].number_format = "0.0%"
    for c in ws[1]:
        c.font = Font(bold=True)
    K.finish(wb)
    assert ws["C4"].value == "x" and ws["C4"].alignment.indent == ws["C1"].alignment.indent == 1
    assert ws["C5"].value is None and ws["B1"].alignment.horizontal == "right"


def test_a_formula_that_gives_a_word_stands_apart_and_spare_width_goes_when_the_page_is_too_wide():
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.append(["Check"] + [f"FY28 accretion in case {i}" for i in range(9)] + ["Status"])
    ws.append(["Uses equal sources"] + [0.0412] * 9 + ['=IF(ABS(B2)<0.01,"ok","check")'])
    for c in ws[1]:
        c.font = Font(bold=True)
        ws.column_dimensions[c.column_letter].width = 30
    K.finish(wb)
    assert ws["K2"].alignment.indent == ws["K1"].alignment.indent == 1 and ws["K1"].alignment.horizontal == "left"
    assert sum(ws.column_dimensions[c.column_letter].width for c in ws[1]) < K.PAGE + 20


def test_the_library_is_not_the_author_and_a_persons_name_stays(tmp_path):
    from openpyxl import Workbook, load_workbook
    for name, shown in (("openpyxl", None), ("Mona Adel", "Mona Adel")):
        wb = Workbook()
        wb.active["A1"], wb.properties.creator = "Cash", name
        K.finish(wb)
        wb.save(tmp_path / "b.xlsx")
        assert load_workbook(tmp_path / "b.xlsx").properties.creator == shown


def test_a_formula_over_several_cells_can_stand_on_a_sheet_by_hand(tmp_path):
    """The guide tells to write ArrayFormula for a list that spills; save() stopped with an error at the first one (31 Dec 2026)."""
    from openpyxl.worksheet.formula import ArrayFormula
    b = K.Book()
    b.sheet("Inputs", "Inputs").inputs([("Rent", 1200, "#,##0", "Lease"), ("Wages", 900, "#,##0", "Payroll")])
    b.wb.create_sheet("Model")["A1"] = ArrayFormula("A1:A2", "=Inputs!B4:B5*2")
    assert not b.save(tmp_path / "a.xlsx")


def test_a_large_sheet_by_hand_does_not_cost_more_for_each_cell(tmp_path):
    """100,000 formulas were still not saved after three minutes: every cell looked through all the others for the last row (31 Dec 2026)."""
    import time

    def cost(rows):
        b = K.Book()
        ws = b.wb.create_sheet("Model")
        for r in range(1, rows + 1):
            for c in range(1, 21):
                ws.cell(r, c).value = f"={K.letter(c)}{r + 1}*2"
        t = time.process_time()
        b.save(tmp_path / "a.xlsx")
        return (time.process_time() - t) / rows
    a, b = min(cost(50) for _ in range(3)), cost(1000)
    assert b < 3 * a, f"{1e6 * a:.0f} microseconds a row of the small sheet, {1e6 * b:.0f} of the large one"


# ----------------------------------------------------------------------------------- the heading on every printed page
def _under_each_other(*blocks, bold=True, rows=40):
    """Tables under each other on a sheet by hand: (title, heading). Gives the workbook and the row of each heading."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb, r, at = Workbook(), 1, []
    ws = wb.active
    for title, head in blocks:
        if title:
            ws.cell(r, 1, title)
            r += 1
        at.append(r)
        for c, h in enumerate(head, 1):
            ws.cell(r, c, h).font = Font(bold=bold)
        for k in range(rows):
            r += 1
            for c in range(1, len(head) + 1):
                ws.cell(r, c, f"{head[0]} {title or len(at)} {k}" if c == 1 else 1000 + k * c)
        r += 2
    K.finish(wb)
    return wb, at


@pytest.mark.parametrize("bold", [True, False], ids=["bold", "plain"])
@pytest.mark.parametrize("blocks, which", [
    ([("Sales", ["Line", "Q1"]), ("Budget", ["Line", "2026 actual", "Whole year", "Budget"]), ("Staff", ["Job", "People", "Pay", "Cost"])], 2),
    ([("Sales", ["Line", 2026, 2027]), ("Costs", ["Line", 2026, 2027]), ("Tax", ["Line", 2026, 2027])], 0),
    ([("Terms", ["Term", "Value"]), ("Sales", ["Line", 2026, 2027]), ("Costs", ["Line", 2026, 2027])], 1),
    ([("", ["Line", "Q1", "Q2", "Q3"]), ("", ["Job", "People", "Pay"])], 1),
    ([("", ["Line", "Q1", "Q2", "Q3"])], 0)], ids=["three tables", "the same years", "years from the second on", "no titles", "one table"])
def test_the_heading_of_a_table_is_not_printed_over_another_one(blocks, which, bold):
    """The row with the most filled cells was repeated on every page, so staff figures were headed "2026 actual, Whole year, Budget" (31 Dec 2026)."""
    wb, at = _under_each_other(*blocks, bold=bold, rows=70)
    assert wb.active.print_title_rows == f"${at[which]}:${at[which]}"


def test_a_table_with_parts_keeps_its_one_heading():
    """Empty rows, a title and a unit over each part, sums in bold and words among the figures start no new table."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.append(["Plan of the shops"])
    ws.append(["Line", "Owner", 2026, 2027])
    for part in ("Sales", "Costs", "Tax"):
        ws.append([])
        ws.append([part, "EGP million"])
        for c in ws[ws.max_row]:
            c.font = Font(bold=True)
        for k in range(30):
            ws.append([f"{part} {k}", "Mona", 2000, 1950 + k])
        ws.append([f"{part} in all", None, f"=SUM(C{ws.max_row - 29}:C{ws.max_row})", 5])
        for c in ws[ws.max_row]:
            c.font = Font(bold=True)
    K.finish(wb)
    assert ws.print_title_rows == "$2:$2"


@pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
def test_every_printed_page_has_the_heading_of_its_own_figures_or_none(tmp_path):
    wb, _ = _under_each_other(("Sales", ["Line", "Q1"]), ("Budget", ["Line", "2026 actual", "Whole year", "Budget"]), ("Staff", ["Job", "People", "Pay", "Cost"]), rows=70)
    wb.save(tmp_path / "a.xlsx")
    subprocess.run([find_soffice(), "--headless", f"-env:UserInstallation=file://{tmp_path}/lo", "--convert-to", "pdf", "--outdir", str(tmp_path), str(tmp_path / "a.xlsx")], check=True, capture_output=True, timeout=180)
    pages = subprocess.run(["pdftotext", "-layout", str(tmp_path / "a.pdf"), "-"], check=True, capture_output=True, text=True).stdout.split("\f")[:-1]
    heads = {"Line Sales": "Line Q1", "Line Budget": "Line 2026 actual Whole year Budget", "Job Staff": "Job People Pay Cost"}
    assert len(pages) > 4 and "Job People Pay Cost" in " ".join(pages[-1].split())
    for page in pages:
        above = ""
        for line in (" ".join(x.split()) for x in page.splitlines()):
            above = line if line in heads.values() else above
            for row, head in heads.items():
                assert not line.startswith(row) or above in ("", head), (above, line)
