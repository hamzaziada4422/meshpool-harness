"""The small points of the review of 1 Jan 2027."""
import pytest
from openpyxl import Workbook

import build_desk as D
import report_pages as P
from engines.sheets import graph as G, new_report as N, sourced as S, words as W


@pytest.mark.parametrize("text, unit", [
    ("in Tausend EUR", ("EUR", 1e3)), ("in Mio. EUR", ("EUR", 1e6)), ("EUR Mio.", ("EUR", 1e6)), ("in Mrd. EUR", ("EUR", 1e9)), ("in TEUR", ("EUR", 1e3)), ("T€", ("EUR", 1e3)), ("in thousands of US dollars", ("USD", 1e3)),
    ("EUR", ("EUR", 1.0)), ("in millions of euros", ("EUR", 1e6)), ("Amateur", None), ("Sales in EUR", ("EUR", 1.0))])
def test_the_scale_of_a_title_is_read(text, unit):
    assert W.money_unit(text) == unit


def test_tax_at_source_is_a_line_and_no_column_of_sources():
    wb = Workbook()
    ws = wb.active
    for row in (["Input", "EGP", "Source"], ["Rent", 100, "Lease, page 2"], ["Tax at source", 20, "Tax law, article 59"], ["Wages", 300, "Payroll, May"], ["Total", "=SUM(B2:B4)"]):
        ws.append(row)
    b = G.Book(wb)
    assert [S.source_of(b, f"Sheet!B{r}").said for r in (2, 3, 4)] == ["Lease, page 2", "Tax law, article 59", "Payroll, May"]


def test_a_short_document_has_its_row_in_the_grid(tmp_path):
    D.word(tmp_path / "A.docx", "Rent: EGP 12,000.")
    text, bad = D.office("document_grid", tmp_path, model=None, files=["A.docx"], questions=["Rent"], answers=[{"file": "A.docx", "question": "Rent", "answer": "EGP 12,000", "quote": "Rent: EGP 12,000"}], save_as="o.xlsx")
    assert not bad and "too little text" not in text and "12,000" in text, text


def test_a_damaged_workbook_is_called_damaged(tmp_path):
    (tmp_path / "Book.xlsx").write_bytes(b"not a workbook")
    text, _ = D.office("document_tables", tmp_path, files=["Book.xlsx"])
    assert "could not be read" in text and "on sheets already" not in text, text


def test_a_line_that_is_printed_twice_is_asked_about(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws["A1"], ws["A2"] = "Results", "EGP thousand"
    for row in (["Line", 2024, 2025], ["Net sales", 11300], ["Other income", 50]):
        ws.append(row)
    wb.save(tmp_path / "m.xlsx")
    pl = [("Net sales", 11500, 11300), ("Cost of sales", -7200, -6900), ("Other income", 60, 50), ("Operating profit", 4360, 4450), ("Other income", 20, 10), ("Profit before tax", 4380, 4460)]
    got = N.compare(str(tmp_path / "m.xlsx"), P.report("AR.pdf", (2025, 2024), pl, None))
    said = " ".join(got["notes"])
    assert said.count("Other income (") >= 2 and "Which are the same?" in said and not any(x["line"] == "Other income" for x in got["fill"]), said


# ------------------------------------------------------------------------------------------------ the second look, 1 Jan 2027
@pytest.mark.parametrize("quote, question, answer, right", [
    ("صافي الدين ٧٫٤ مليون جنيه", "صافي الدين", "٧٫٤ مليون جنيه", True), ("صافي الدين ٧٫٤ مليون جنيه", "صافي الدين", "٧٫٤ جنيه", False), ("صافي الدين ٧٫٤ مليون جنيه", "صافي الدين", "٤ مليون جنيه", False),
    ("صافي الدين 7.4 مليون جنيه", "صافي الدين", "7,400,000 جنيه", True), ("Deposit EGP 125 thousand", "Deposit in EGP thousand", "125", True), ("Deposit EGP 125 thousand", "Deposit", "125", False),
    ("Deposit EGP 125 thousand", "Deposit in EGP million", "125", False), ("Rent EGP 12,000 for 36 months", "Term", "36 months", True), ("Sales of 3 crore", "Sales", "3 crore", True), ("Net debt EUR 7.4m", "Net debt", "EUR 7.4m", True)])
def test_an_answer_keeps_the_scale_in_arabic_and_in_that_of_the_question(quote, question, answer, right):
    from engines.research import grid as GR
    said = GR._against(answer, quote, question)
    assert (said is None) == right, said


@pytest.mark.parametrize("title, unit", [
    ("Umsatz nach Land, in Tausend EUR", ("EUR", 1e3)), ("Umsatz nach Land, in Mio. EUR", ("EUR", 1e6)), ("Umsatz nach Land, in Mrd. EUR", ("EUR", 1e9)), ("Revenue by country, in thousands of EUR", ("EUR", 1e3)),
    ("Revenue by country, EUR thousand", ("EUR", 1e3)), ("Revenue by country (EUR m)", ("EUR", 1e6)), ("Revenue by country, in EUR", ("EUR", 1.0)), ("Revenue by country (EGP '000)", ("EGP", 1e3)), ("Umsatz (in Tausend EUR)", ("EUR", 1e3))])
def test_a_table_has_the_scale_of_its_title(title, unit):
    from pathlib import Path

    from engines.research import tables as T
    t = T._told(T.Table(Path("a.pdf"), "", [["Country", "2025"], ["Egypt", "12"], ["Oman", "9"]], 1), [title])
    assert W.money_unit(t.unit) == unit, t.unit


def test_a_page_whose_reading_failed_is_not_counted_as_read():
    from meshpool_harness import scanread as SR
    good, bad = SR.PageData(index=0, kind="pl"), SR.PageData(index=1, kind="pl")
    bad.error = "The model call failed"
    assert SR._how_it_went([bad], 0) == ["1 scanned page could not be read."]
    assert SR._how_it_went([good, bad], 2) == ["1 scanned page could not be read.", "meshpool read 1 scanned page and checked the numbers; 2 numbers are unsure and shown with both readings."]


@pytest.mark.parametrize("quote, question, answer, right", [
    ("The price of the boxes is EGP 500 per thousand units", "Price", "EGP 500 per thousand units", True), ("The price is USD 12 per million tokens", "Price", "USD 12 per million tokens", True),
    ("USD 4.50 per thousand impressions", "Price", "USD 4.50", True), ("USD 9 per million BTU", "Price of gas", "USD 9 per million BTU", True), ("EGP 90 per 1,000 views", "Price", "EGP 90 per 1,000 views", True),
    ("EGP 500 for each thousand units", "Price", "EGP 500 for each thousand units", True), ("The premium is EGP 4 per EGP thousand insured", "Premium", "EGP 4", True), ("EGP 20 a day for the thousand islands tour", "Price", "EGP 20 a day", True)])
def test_a_price_per_thousand_is_taken(quote, question, answer, right):
    """A right price per thousand was refused, and the refusal asked for one a thousand times too large."""
    from engines.research import grid as GR
    assert GR._against(answer, quote, question) is None and right and not GR._in_which_scale(answer, quote, question)


@pytest.mark.parametrize("quote, question, answer", [
    ("All amounts in EGP thousand ... Rent 1,250", "Rent", "EGP 1,250"), ("In millions of pounds ... Revenue £ 12", "Revenue", "£12"), ("Dollars in thousands ... Rent $1,250", "Rent", "$1,250"), ("EGP '000 ... Rent 1,250", "Rent", "EGP 1,250"),
    ("بالآلاف ... الإيجار 1,250 جنيه", "الإيجار", "1,250 جنيه"), ("In Tausend EUR ... Miete 1,250", "Miete", "EUR 1,250"), ("In EUR million. Basic earnings a share EUR 1.25", "Earnings a share", "EUR 1.25")])
def test_an_amount_under_a_heading_with_a_scale_is_taken_and_asked_about(quote, question, answer):
    """It may stand in that scale or be a figure a share: the words don't tell, so it is no fault."""
    from engines.research import grid as GR
    assert GR._against(answer, quote, question) is None and "Is this one in them too?" in GR._in_which_scale(answer, quote, question)


@pytest.mark.parametrize("quote, question, answer", [
    ("In EUR million, except per share amounts. Basic earnings per share EUR 1.25", "EPS", "EUR 1.25"), ("In EUR thousand ... EUR 18 per sqm", "Rent", "EUR 18 per sqm"), ("Revenue was $48.2 million in 2025 (2024: $45.1 million)", "Revenue", "$48.2 million (2024: $45.1 million)"),
    ("Revenue was EUR 48.2 million in 2025", "Revenue", "EUR 48.2 million in 2025"), ("Revenue was EUR 48.2 million, 7% up", "Revenue", "EUR 48.2 million, 7% up"), ("EGP 125 thousand, due on 31 March 2027", "Deposit", "EGP 125 thousand, due on 31 March 2027"),
    ("SOFR + 2.5%, USD 30 million", "Loan", "SOFR + 2.5%, USD 30 million"), ("in Mio. EUR ... Umsatz 48,2 Mio. EUR", "Umsatz", "48,2 Mio. EUR"), ("Die Kaution beträgt 125 TEUR.", "Kaution", "125 TEUR"), ("en millions d'euros ... 48,2 millions d'euros", "CA", "48,2 millions d'euros"),
    ("بالألف جنيه ... التأمين 125", "التأمين بالألف جنيه", "125"), ("$m ... Revenue 48.2", "Revenue ($m)", "$48.2"), ("Option A EUR 10. Option B EUR 30", "Option B", "EUR 30"), ("Invoice total EUR 7,500. K. Meyer", "Total", "EUR 7,500"),
    ("Deposit (USD '000) 125", "Deposit", "USD 125,000"), ("Revenue 12 M EUR", "Revenue", "12 million EUR"), ("بلغت الإيرادات 125 مليون جنيه في 2025", "الإيرادات", "125 مليون جنيه في 2025")])
def test_right_answers_beside_a_scale_raise_nothing(quote, question, answer):
    """A fresh pair of eyes, 1 Jan 2027: 62 of 164 right answers were refused by the repair before this one."""
    from engines.research import grid as GR
    assert GR._against(answer, quote, question) is None and not GR._in_which_scale(answer, quote, question)


@pytest.mark.parametrize("quote, question, answer", [("Umsatz 48,2 Mio. EUR", "Umsatz", "48,2 EUR"), ("Deposit EGP 125 thousand", "Deposit", "EGP 125"), ("Revenue EUR 48.2 million", "Revenue", "EUR 45.1 million"), ("EUR 12 thousand", "Fee", "EUR 12 million")])
def test_wrong_answers_beside_a_scale_are_still_refused(quote, question, answer):
    from engines.research import grid as GR
    assert GR._against(answer, quote, question)


@pytest.mark.parametrize("formula, value, fmt", [
    ("=MAX(EDATE([Start],12),[End])", "2028-01-31", "yyyy"), ("=IF([End]>EDATE([Start],12),EDATE([Start],12),[End])", "2028-01-01", "yyyy"), ("=MIN(EOMONTH([Start],3),[End])", "2027-04-30", "yyyy"), ("=MAX([Start],[End])", "2028-01-31", "yyyy"),
    ("=NETWORKDAYS([Start],[End])-[Holidays]", 270, "0"), ("=DAYS([End],[Start])", 395, "0"), ("=[End]-[Start]", 395, "0"), ("=YEAR([End])", 2028, "0")])
def test_formulas_with_dates_give_dates_and_days(formula, value, fmt, tmp_path):
    from openpyxl import load_workbook
    said = {"Start": "1 January 2027", "End": "31 January 2028", "Holidays": "12"}
    D.word(tmp_path / "A.docx", " ".join(f"The {k} is {v}." for k, v in said.items()) + " Clause 2 is about the stairs and of nothing else at all.")
    text, bad = D.office("document_grid", tmp_path, model=None, files=["A.docx"], questions=[*said, f"Result: {formula}"], answers=[{"file": "A.docx", "question": k, "answer": v, "quote": f"The {k} is {v}"} for k, v in said.items()], save_as="o.xlsx")
    assert not bad and "Not worked out" not in text, text
    c = load_workbook(tmp_path / "o.xlsx", data_only=True)["Grid"]["E2"]
    assert (str(c.value)[:10] if isinstance(value, str) else c.value) == value and (fmt != "yyyy") == ("yyyy" not in c.number_format), (c.value, c.number_format)


def test_days_until_a_date_are_days(tmp_path):
    import datetime as dt
    end = dt.date.today() + dt.timedelta(days=455)
    D.word(tmp_path / "A.docx", f"The lease ends on {end.day} {end:%B %Y}. Clause 2 is about the upkeep of the stairs and of nothing else at all.")
    when = f"{end.day} {end:%B %Y}"
    text, bad = D.office("document_grid", tmp_path, model=None, files=["A.docx"], questions=["End", "Days left: =[End]-TODAY()", "Notice by: =EDATE([End],-3)"], answers=[{"file": "A.docx", "question": "End", "answer": when, "quote": f"ends on {when}"}], save_as="o.xlsx")
    assert not bad and "455" in text and "1901" not in text, text


def test_a_workbook_with_a_password_is_not_called_damaged(tmp_path, monkeypatch):
    from meshpool_harness import docread
    (tmp_path / "Book.xlsx").write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + "EncryptedPackage".encode("utf-16-le"))
    text, _ = D.office("document_tables", tmp_path, files=["Book.xlsx"])
    assert "password" in text and "damaged" not in text, text
