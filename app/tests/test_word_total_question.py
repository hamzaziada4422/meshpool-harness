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


@pytest.mark.parametrize("name", ["Net", "Net amount", "Net total", "Sum", "Subtotal", "Amount before tax", "Zwischensumme", "Total HT", "Netto"])
def test_the_sum_before_the_tax_is_not_added_a_second_time(name, tmp_path):
    """Chairs 340, table 420, net 760, tax 144.40: the lines come to 904.40, and the question said 1,664.4 (1 Jan 2027)."""
    rows = [("Item", "EUR"), ("Chairs", "340.00"), ("Table", "420.00"), (name, "760.00"), ("VAT 19%", "144.40")]
    (q,) = about(checked(tmp_path, *rows, ("Total", "940.40")))
    assert "add up to 904.4, a difference of 36" in q["message"], q["message"]
    assert about(checked(tmp_path, *rows, ("Total", "904.40"))) == []


def test_the_same_in_a_workbook(tmp_path):
    from openpyxl import Workbook
    wb = Workbook()
    for r in [("Item", "EUR"), ("Chairs", 340), ("Table", 420), ("Net", 760), ("VAT 19%", 144.4), ("Total", 940.4)]:
        wb.active.append(r)
    wb.save(tmp_path / "b.xlsx")
    said = [x["message"] for x in office_finish.check_file(tmp_path, "b.xlsx", request="a workbook")["tell"]]
    assert any("904.4" in x for x in said) and not any("1,664" in x for x in said), said


def test_small_lines_that_happen_to_add_up_stay_lines(tmp_path):
    (q,) = about(checked(tmp_path, ("Item", "Pieces"), ("Chairs", "1"), ("Tables", "2"), ("Lamps", "3"), ("Desks", "9"), ("Total", "40")))
    assert "add up to 15" in q["message"], q["message"]


@pytest.mark.parametrize("kind", ["Word", "workbook"])
def test_a_real_line_that_equals_the_lines_before_it_is_counted(kind, tmp_path):
    """Food 500 under rent 400 and power 100 is no subtotal: the question said 580 instead of 1,080 (1 Jan 2027)."""
    rows = [("Item", "EUR"), ("Rent", 400), ("Power", 100), ("Food", 500), ("Travel", 80), ("Total", 1180)]
    if kind == "Word":
        said = [x["message"] for x in about(checked(tmp_path, *[tuple(map(str, r)) for r in rows]))]
    else:
        from openpyxl import Workbook
        wb = Workbook()
        for r in rows:
            wb.active.append(r)
        wb.save(tmp_path / "b.xlsx")
        said = [x["message"] for x in office_finish.check_file(tmp_path, "b.xlsx", request="a workbook")["tell"] if "add up to" in x["message"]]
    assert len(said) == 1 and "add up to 1,080, a difference of 100" in said[0], said


def test_a_table_without_a_heading_is_read_from_its_first_line(tmp_path):
    assert about(checked(tmp_path, *INVOICE[1:], ("Total", "3,980"))) == []
    (q,) = about(checked(tmp_path, *INVOICE[1:], ("Total", "4,080")))
    assert q["message"].startswith("Total: it says 4,080, and the lines above it add up to 3,980")


def test_points_between_thousands(tmp_path):
    rows = [("Posten", "EUR"), ("Miete", "12.400"), ("Strom", "980"), ("Personal", "84.000")]
    assert about(checked(tmp_path, *rows, ("Total", "97.380"))) == []
    assert "add up to 97,380" in about(checked(tmp_path, *rows, ("Total", "99.380")))[0]["message"]
    assert about(checked(tmp_path, ("Load", "Tonnes"), ("A", "1.5"), ("B", "2.250"), ("C", "3.125"), ("Total", "6.875"))) == []
    assert about(checked(tmp_path, ("Load", "Tonnes"), ("A", "2"), ("B", "1.459"), ("C", "3"), ("Total", "6.459"))) == []


def test_odd_tables_do_not_stop_the_check_and_nothing_is_said_twice(tmp_path):
    for rows in ([("Item", "A", "B"), ("x", "9" * 400, "1"), ("y", "2", "3"), ("z", "2", "3"), ("Total", "9", "70")], [("", ""), ("", ""), ("Total", "")]):
        assert not checked(tmp_path, *rows)["error"]
    d = Document()
    for _ in range(3):
        t = d.add_table(rows=0, cols=2)
        for r in [*INVOICE, ("Total due", "4,080")]:
            for cell, x in zip(t.add_row().cells, r):
                cell.text = x
    d.save(tmp_path / "three.docx")
    got = office_finish.check_file(tmp_path, "three.docx", render=False, request=ASKS[0], new=True, light=True)
    assert len(about(got)) == 1 and not got["error"] and not got["unchecked"], got


def test_a_report_says_it_as_a_fault_as_before(tmp_path):
    got = checked(tmp_path, *INVOICE, ("Total", "4,080"), request="write a report on the costs")
    assert any("does not add up" in x["message"] for x in got["fails"]) and about(got) == []


@pytest.mark.parametrize("lang, words", [("en", ["it says 4,080", "add up to 3,980"]), ("fr", ["4 080", "3 980"]), ("ar", ["4,080", "3,980"])])
def test_the_person_reads_the_line_and_both_figures(lang, words, tmp_path):
    got = checked(tmp_path, *INVOICE, ("Total due", "4,080"))
    (q,), _ = filereply.questions([("Invoice.docx", about(got))], lang)
    text = " ".join([*q["lines"], *q["points"]]).replace("\u202f", " ").replace("\u00a0", " ")
    assert "Total due (Amount)" in text and all(w in text for w in words), text
