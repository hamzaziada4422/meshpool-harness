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


@pytest.mark.parametrize("formula, value, fmt", [
    ("=MAX(EDATE([Start],12),[End])", "2028-01-31", "yyyy"), ("=IF([End]>EDATE([Start],12),EDATE([Start],12),[End])", "2028-01-01", "yyyy"), ("=MIN(EOMONTH([Start],3),[End])", "2027-04-30", "yyyy"), ("=MAX([Start],[End])", "2028-01-31", "yyyy"),
    ("=NETWORKDAYS([Start],[End])-[Holidays]", 270, "0"), ("=DAYS([End],[Start])", 395, "0"), ("=[End]-[Start]", 395, "0"), ("=YEAR([End])", 2028, "0"), ("=SUM([End],-[Start])", 395, "0")])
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


@pytest.mark.parametrize("formula, unit", [
    ("=[End]-TODAY()", "days"), ("=ROUND([End]-TODAY(),0)", "days"), ("=MAX(0,[End]-TODAY())", "days"), ("=[End]-[Start]-[Notice]", "days"), ("=SUM([End],-[Start])", "days"),
    ("=ROUND(([End]-TODAY())/7,0)", ""), ("=([End]-[Start])/7", ""), ("=([End]-TODAY())/30", ""), ('=DATEDIF([Start],[End],"m")', ""), ("=([End]-[Start])/365", ""), ("=YEARFRAC([Start],[End])", ""),
    ("=([End]-[Start])*[Daily rate]", ""), ("=([End]-[Start])*2", ""), ("=[End]-[Start]+1", ""), ("=[Notice]/30", "")])
def test_only_the_days_between_two_dates_are_called_days(formula, unit, tmp_path):
    """Review of 2 Jan 2027: "Weeks left" gave "65 days"."""
    from openpyxl import load_workbook
    said = {"Start": "1 January 2027", "End": "31 January 2128", "Notice": "60 days", "Daily rate": "EGP 500"}
    D.word(tmp_path / "A.docx", " ".join(f"The {k} is {v}." for k, v in said.items()) + " Clause 2 is about the stairs and of nothing else at all.")
    text, bad = D.office("document_grid", tmp_path, model=None, files=["A.docx"], questions=[*said, f"Result: {formula}"], answers=[{"file": "A.docx", "question": k, "answer": v, "quote": f"The {k} is {v}"} for k, v in said.items()], save_as="o.xlsx")
    assert not bad and "ot worked out" not in text, text
    c = load_workbook(tmp_path / "o.xlsx")["Grid"]["F1"]
    row = next(x for x in text.splitlines() if x.startswith("| A.docx")).rstrip(" |").rpartition("|")[2]
    assert ("days" in f"{c.value} {row}") == (unit == "days") and "yyyy" not in load_workbook(tmp_path / "o.xlsx")["Grid"]["F2"].number_format, (c.value, row)


@pytest.mark.parametrize("formula, unit", [("[Price]*([Notice]/30)+[Rate]", "apart"), ("[Notice]/30+[Price]", "apart"), ("[Start]+[Term]/12", "apart"), ("[End]-[Weeks]*7", "apart"), ("[Notice]/7+[Notice]", ""),
                                           ("[Start]+[Notice]*2", "date"), ("[Start]+([End]-[Start])/2", "date"), ("MAX([Start]+[Notice]*2,[End])", "date"), ("[Notice]*2", "")])
def test_a_time_that_was_divided_still_goes_with_no_money_and_a_date_stays_one(formula, unit):
    """A fresh pair of eyes, 2 Jan 2027: USD and EGP were added up, and dates came out as 46,508."""
    from engines.research import grid as R
    units = {n: R._unit_of(u, "", "")._replace(name=n) for n, u in {"notice": "days", "term": "months", "weeks": "weeks", "rate": "EGP", "price": "USD"}.items()} | {n: R._Unit(kind="date", name=n) for n in ("start", "end")}
    if unit == "apart":
        with pytest.raises(R._Apart):
            R._result_unit(formula, units)
    else:
        got = R._result_unit(formula, units)
        assert got.kind == "date" if unit == "date" else not got.label, got


@pytest.mark.parametrize("formula", ["=[Deadline]-TODAY()", "=[Deadline]-[End]", "=MAX([Deadline],[End])"])
def test_days_less_a_date_are_not_worked_out(formula, tmp_path):
    """Review of 2 Jan 2027: "60 days" in a column of dates gave 24 February 1773."""
    said = {"Deadline": "60 days", "End": "31 January 2028"}
    D.word(tmp_path / "A.docx", " ".join(f"The {k} is {v}." for k, v in said.items()) + " Clause 2 is about the stairs and of nothing else at all.")
    D.word(tmp_path / "B.docx", "The Deadline is 1 March 2028. The End is 31 January 2028. Clause 2 is about the stairs and of nothing else at all.")
    answers = [{"file": "A.docx", "question": k, "answer": v, "quote": f"The {k} is {v}"} for k, v in said.items()] + [{"file": "B.docx", "question": k, "answer": v, "quote": f"The {k} is {v}"} for k, v in {**said, "Deadline": "1 March 2028"}.items()]
    text, bad = D.office("document_grid", tmp_path, model=None, files=["A.docx", "B.docx"], questions=[*said, f"Result: {formula}"], answers=answers, save_as="o.xlsx")
    row = {n: next(x for x in text.splitlines() if x.startswith(f"| {n}")) for n in ("A.docx", "B.docx")}
    assert not bad and "ot worked out" in row["A.docx"] and "ot worked out" not in row["B.docx"] and not any(f" {y}" in text for y in range(1700, 1999)), text


def test_a_workbook_with_a_password_is_not_called_damaged(tmp_path, monkeypatch):
    from meshpool_harness import docread
    (tmp_path / "Book.xlsx").write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + "EncryptedPackage".encode("utf-16-le"))
    text, _ = D.office("document_tables", tmp_path, files=["Book.xlsx"])
    assert "password" in text and "damaged" not in text, text
