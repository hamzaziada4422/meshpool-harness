"""Found in use, 1 January 2027, tenth round. Stand-ins, no network, no model."""
import pytest


# ---- "one word file each" is no length of one word, "one slide deck" no deck of one slide -----------------------------------
@pytest.mark.parametrize("text, want", [
    ("a statement for each customer who still owes, one word file each, in a folder Statements Jan", []),
    ("put it all in one Word document", []),
    ("two word documents please: the letter and the statement", []),
    ("one word cover letter per client", []),
    ("the memo: one word version and one pdf", []),
    ("3 word reports, 2 pages each", ["2 pages"]),
    ("make one slide deck out of these", []),
    ("two slide decks: one for the bank, one for staff", []),
    ("2 slide decks", []),
    ("one slide deck of 10 slides", ["10 slides"]),
    # a length, as before
    ("write a 300 word summary", ["300 words"]),
    ("a 300-word letter", ["300 words"]),
    ("a 500 word document", ["500 words"]),
    ("two 500 word essays", ["500 words"]),
    ("write 300 word summaries of each report", ["300 words"]),
    ("a 10-slide deck", ["10 slides"]),
    ("a 12 slide presentation", ["12 slides"]),
    ("a 5 slide deck and one word memo", ["5 slides"]),
    ("a one slide deck", ["1 slide"]),
    ("1-slide deck", ["1 slide"]),
    ("two-slide decks for each client", ["2 slides"]),
    ("three 10 slide decks", ["10 slides"]),
    ("one slide for the board", ["1 slide"]),
    ("one slide summary", ["1 slide"]),
    ("one page letter to the council", ["1 page"]),
    ("a one page word letter", ["1 page"]),
])
def test_a_number_in_front_of_a_word_file_or_slide_deck_counts_the_files(text, want):
    from engines.review import asks
    assert [a.words() for a in asks.read(text)] == want


def test_the_engine_makes_no_deck_of_two_slides_of_two_slide_decks():
    from engines.forge import brief
    assert [brief.slide_count(x) for x in ("2 slide decks for the bank", "one slide deck out of these", "a 5 slide deck", "three 10 slide decks")] == [None, None, 5, 10]


# ---- a ledger's net is not held against what came in at the bank -----------------------------------------------------------------
LEDGER = [["Invoice", "Customer", "Net", "VAT", "Gross", "Paid"], ["00417", "School", 3600, 720, 4320, 4320], ["00418", "Barns", 8450, 1690, 10140, 10140],
          ["00419", "Hollis", 5040, 1008, 6048, None], ["00420", "Council", 1600, 320, 1920, 1920]]


@pytest.fixture()
def held(tmp_path):
    """(a workbook's rows, a source's rows) -> what is called wrong."""
    import csv

    from openpyxl import Workbook
    from meshpool_harness import figures_match as F

    def go(book, source):
        wb = Workbook()
        for r in book:
            wb.active.append(r)
        wb.save(tmp_path / "book.xlsx")
        with open(tmp_path / "source.csv", "w", newline="") as f:
            csv.writer(f).writerows(source)
        return [x.replace(" in book.xlsx (Sheet)", "").replace(" in source.csv", "") for r in F.reconcile([tmp_path / "book.xlsx"], [tmp_path / "source.csv"]) for x in r["off"]]
    return go


def _with(row, **new):
    return [r[:1] + [new.get(h, v) for h, v in zip(LEDGER[0][1:], r[1:])] if i == row else r for i, r in enumerate(LEDGER)]


def _only(*heads):
    at = [0, *(LEDGER[0].index(h) for h in heads)]
    return [[r[i] for i in at] for r in LEDGER]


BANK = [["*Date", "*Amount", "Reference"], ["01/12/2026", "4320.00", "00417"], ["03/12/2026", "10140.00", "00418"], ["09/12/2026", "6048.00", "00419"],
        ["21/12/2026", "960.00", "00420"], ["22/12/2026", "-8.50", ""]]


@pytest.mark.parametrize("book, source", [
    (LEDGER, BANK),                                                                       # 00420 was paid in two parts
    (LEDGER, _only("Gross")), (_only("Gross"), _only("Net")), (LEDGER, LEDGER), (_only("Gross"), LEDGER),
    ([["Invoice", "Amount", "VAT", "Total"], *(r[:1] + r[2:5] for r in LEDGER[1:])], BANK),         # "Amount" is the net here
    ([LEDGER[0], *(r[:1] + [r[1], r[2] / 2, r[3] / 2, r[4] / 2, None] for r in LEDGER[1:] for _ in "12")], LEDGER),          # two lines for each invoice
    (LEDGER + [["00417", "School", -600, -120, -720, None]], LEDGER),                       # with a credit note, in either file
    (LEDGER, LEDGER + [["00417", "School", -600, -120, -720, None]]),
    (_only("Paid"), [["Invoice", "Paid"], ["00417", 2000], ["00418", 10140], ["00420", 900]]),       # paid since
    ([["Invoice", "Amount"], ["00417", 1864.2], ["00418", 2911.68]], [["Reference", "Amount"], ["00417", "-1864.20"], ["00418", "-2911.68"]]),
])
def test_a_right_ledger_is_not_called_wrong(held, book, source):
    assert held(book, source) == []


@pytest.mark.parametrize("book, source, off", [
    (LEDGER + [LEDGER[2]], LEDGER, ["00418 is counted 2 times but appears 1 time"]),
    (LEDGER + [LEDGER[2]], BANK, ["00418 is counted 2 times but appears 1 time"]),
    (_with(1, Net=3060), LEDGER, ["00417 is 3,060.00 but 3,600.00"]),
    (_with(1, Gross=4230, Paid=None), _only("Gross"), ["00417 is 4,230.00 but 4,320.00"]),
    ([["Invoice", "Billed"], ["00417", 10140], ["00418", 4320], ["00419", 6048]], _only("Gross"), ["00417 is 10,140.00 but 4,320.00", "00418 is 4,320.00 but 10,140.00"]),
])
def test_an_invoice_counted_twice_or_with_anothers_amount_is_still_told(held, book, source, off):
    assert held(book, source) == off


# ---- a PDF made a moment before the workbook was changed ------------------------------------------------------------------------
ROWS = {"Plan": [["Item", "Jan"], ["Rent", 1200], ["Wages", 5300]]}


@pytest.fixture()
def made(tmp_path):
    """(the lines of the PDF, the file saved after it, seconds later) -> whether the PDF is called out of date."""
    import os

    from openpyxl import Workbook
    from reportlab.pdfgen import canvas
    from meshpool_harness import figures_match as F

    def go(lines, after, gap=1.2, fmt="#,##0"):
        pdf, src = tmp_path / "x.pdf", tmp_path / ("x.xlsx" if isinstance(after, dict) else "x.docx")
        c = canvas.Canvas(str(pdf))
        for i, x in enumerate(lines):
            c.drawString(60, 780 - 18 * i, x)
        c.save()
        if isinstance(after, dict):
            wb = Workbook()
            wb.remove(wb.active)
            for name, rows in after.items():
                ws = wb.create_sheet(name)
                for r in rows:
                    ws.append(r)
                for cell in (cell for r in ws.iter_rows() for cell in r if isinstance(cell.value, (int, float))):
                    cell.number_format = fmt
            wb.save(src)
        else:
            import docx
            d = docx.Document()
            d.add_paragraph(after)
            d.save(src)
        os.utime(pdf, (1e9, 1e9))
        os.utime(src, (1e9 + gap, 1e9 + gap))
        return [x for r in F.stale_pdfs([pdf, src]) for x in r["off"]]
    return go


SAID = ["Item Jan", "Rent 1,300", "Wages 5,300"]


@pytest.mark.parametrize("gap", [0.1, 1.9, 2.5, 60])
def test_an_old_figure_in_a_pdf_is_told_however_soon_the_workbook_was_changed(made, gap):
    assert made(SAID, ROWS, gap) == ["x.xlsx was saved after x.pdf was made. If its figures changed, make the PDF again."]


def test_an_old_figure_in_the_pdf_of_a_letter_is_told_as_soon(made):
    assert made(["Rent is 1,300 a month."], "Rent is 1,200 a month.") == ["x.docx was saved after x.pdf was made. If its figures changed, make the PDF again."]


@pytest.mark.parametrize("lines, after, gap, fmt", [
    (["Item Jan", "Rent 1,200", "Wages 5,300"], ROWS, 1.2, "#,##0"),                         # only saved again
    (SAID, ROWS, 0, "#,##0"), (SAID, ROWS, -5, "#,##0"),                                     # the same second on a coarse clock, and made after it
    (["Item Jan", "Rent ###", "Wages 5,300"], ROWS, 1.2, "#,##0"),                           # too narrow to print
    (["Item Jan", "Rent 1.2K", "Wages 5.3K"], ROWS, 1.2, '[>=1000]0.0,"K";0'),
    (["Item Jan", "Rent 1,200", "Wages 5,300"], {"Base": [["Item", "Jan"], ["Rent", 1100], ["Wages", 5100]], **ROWS}, 1.2, "#,##0"),     # one sheet of two was printed
    (["Item Jan", "Rent 1,200", "Wages 5,300"], {"Plan": [*ROWS["Plan"], ["Total", "=SUM(B2:B3)"]]}, 1.2, "#,##0"),      # not worked out yet
    ([], ROWS, 1.2, "#,##0"),                                                                # a picture of a page
    (["Rent: 1,200 a month"], "The rent comes to 1,200 each month.", 1.2, ""),               # both written by one script, in other words
])
def test_two_files_of_one_script_with_the_same_figures_raise_nothing(made, lines, after, gap, fmt):
    assert made(lines, after, gap, fmt) == []
