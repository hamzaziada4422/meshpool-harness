"""A total in a table of a new letter, invoice or list in Word that isn't the sum of its lines is asked about, as in a workbook (1 Jan 2027).
"Make me an invoice" with 1,500, 2,300 and 180 and "Total due 4,080" got no word once only a subtotal counted twice was called a fault."""
import pytest
from docx import Document

from meshpool_harness import filereply, office_finish

ASKS = ["Make me an invoice", "a quote for the customer in Word", "put these costs in a Word table"]


def checked(tmp_path, *rows, request=ASKS[0], name="Invoice.docx"):
    d = Document()
    d.add_paragraph("Dear Ms Hart,")
    t = d.add_table(rows=0, cols=len(rows[0]))
    for r in rows:
        for cell, x in zip(t.add_row().cells, r):
            cell.text = x
    d.save(tmp_path / name)
    return office_finish.check_file(tmp_path, name, render=False, request=request, new=True, light=not office_finish.full_check(request, name))


def about(got):
    return [x for x in got["tell"] if x["rule"] == "totals:sum_typed"]


INVOICE = [("Item", "Amount"), ("Design", "1,500"), ("Print", "2,300"), ("Delivery", "180")]


@pytest.mark.parametrize("request_", ASKS)
def test_a_wrong_total_in_an_invoice_is_asked_about_and_is_no_fault(request_, tmp_path):
    got = checked(tmp_path, *INVOICE, ("Total due", "4,080"), request=request_)
    (q,) = about(got)
    assert q["level"] == "question" and q["message"] == "Total due (Amount): it says 4,080, and the lines above it add up to 3,980, a difference of 100."
    assert not [x for x in got["fails"] if x["rule"] == "asked:total"]


@pytest.mark.parametrize("rows", [
    [("Item", "EUR"), ("Paper", "12.40"), ("Ink", "80.10"), ("Post", "9.95"), ("Total", "112.45")],
    [("Item", "2025", "2026"), ("Rent", "1,200", "1,260"), ("Power", "340", "355"), ("Staff", "8,400", "8,820"), ("Total", "9,940", "10,535")],
    [("Item", "Qty", "Price", "Amount"), ("Paper", "3", "4.00", "12.00"), ("Ink", "2", "40.00", "80.00"), ("Total", "", "", "97.00")],
    [("البند", "2026"), ("الإيجار", "1,260"), ("الكهرباء", "355"), ("الرواتب", "8,820"), ("الإجمالي", "11,435")]], ids=["cents", "second year", "quantity and price", "Arabic"])
def test_other_wrong_totals_are_asked_about(rows, tmp_path):
    assert len(about(checked(tmp_path, *rows))) == 1


@pytest.mark.parametrize("rows", [
    [*INVOICE, ("Total due", "3,980")],
    [*INVOICE[:3], ("Discount", "180"), ("Total due", "3,620")],
    [*INVOICE[:3], ("Subtotal", "3,800"), ("VAT 19%", "722"), ("Total due", "4,522")],
    [*INVOICE[:3], ("Deposit paid", "-300"), ("Total due", "3,500")],
    [("Item", "Qty", "Price", "Amount"), ("Paper", "3", "4.00", "12.00"), ("Ink", "2", "40.00", "80.00"), ("Total", "", "", "92.00")],
    [("Item", "Price"), ("A", "100"), ("B", "80"), ("C", "60"), ("Total", "80")],
    [("Month", "Visitors"), ("January", "1,200"), ("February", "1,350"), ("March", "1,410"), ("Total", "1,410")],
    [("Team", "Share"), ("A", "40%"), ("B", "60%"), ("Total", "100%")],
    [("Item", "EUR m"), ("Rent", "1.4"), ("Power", "2.4"), ("Staff", "3.1"), ("Total", "7.0")]],
    ids=["sum", "discount", "subtotal and tax", "deposit", "quantity and price", "average", "people counted once", "percent", "rounded"])
def test_a_right_total_gets_no_word(rows, tmp_path):
    got = checked(tmp_path, *rows)
    assert about(got) == [] and not [x for x in got["fails"] if x["rule"] == "asked:total"]


def test_a_subtotal_counted_twice_stays_a_fault_and_is_said_once(tmp_path):
    got = checked(tmp_path, *INVOICE[:3], ("Subtotal", "3,800"), ("Delivery", "180"), ("Total due", "7,780"))
    assert len([x for x in got["fails"] if x["rule"] == "asked:total"]) == 1 and about(got) == []


def test_a_report_says_it_as_a_fault_as_before(tmp_path):
    got = checked(tmp_path, *INVOICE, ("Total", "4,080"), request="write a report on the costs")
    assert any("does not add up" in x["message"] for x in got["fails"]) and about(got) == []


@pytest.mark.parametrize("lang, words", [("en", ["it says 4,080", "add up to 3,980"]), ("fr", ["4 080", "3 980"]), ("ar", ["4,080", "3,980"])])
def test_the_person_reads_the_line_and_both_figures(lang, words, tmp_path):
    got = checked(tmp_path, *INVOICE, ("Total due", "4,080"))
    (q,), _ = filereply.questions([("Invoice.docx", about(got))], lang)
    text = " ".join([*q["lines"], *q["points"]]).replace("\u202f", " ").replace("\u00a0", " ")
    assert "Total due (Amount)" in text and all(w in text for w in words), text
