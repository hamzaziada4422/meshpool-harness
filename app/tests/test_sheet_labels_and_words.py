"""What stands beside a figure and over a column (31 Dec 2026, workbooks opened cold): a source without its file and date, a row label or a heading out
of a document that became a live formula, English words in an Arabic workbook, typed figures of a table in black.

Door: sheet.py of the skill excel-model."""
import datetime as dt
import importlib.util
from pathlib import Path

import pytest
from openpyxl import load_workbook

import build_desk as D
from engines.forge.common import find_soffice

FILE = Path(__file__).resolve().parents[1] / "defaults" / "skills" / "excel-model" / "sheet.py"
spec = importlib.util.spec_from_file_location("sheet", FILE)
K = importlib.util.module_from_spec(spec)
spec.loader.exec_module(K)
needs_office = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")


def _beside(b, tmp_path, *sources):
    """The words beside each input."""
    b.sheet("Inputs", "Inputs").inputs([(f"Item {n}", 5, "0", s) for n, s in enumerate(sources)])
    b.save(tmp_path / "a.xlsx")
    ws = load_workbook(tmp_path / "a.xlsx")["Inputs"]
    return [D.find(ws, f"Item {n}", exact=True).offset(0, 2).value for n in range(len(sources))]


# ------------------------------------------------------------------------------------------- file, place and date beside the input
def test_the_source_beside_an_input_shows_its_file_its_place_and_its_date(tmp_path):
    b = K.Book()
    got = _beside(b, tmp_path, b.source("Lease of Maadi", file="scan 12.pdf", page=7, date=dt.date(2026, 12, 4)), b.source("Costs", file="Costs.xlsx", cell="Costs!B4", date="March 2026"),
                  b.source("Closing price", url="https://exchange.example/a", read=dt.date(2026, 12, 29)), b.source("Offer", date=dt.datetime(2026, 1, 5)))
    assert got == ["Lease of Maadi (scan 12.pdf), page 7, 4 Dec 2026", "Costs.xlsx, Costs!B4, March 2026", "Closing price, read on 29 Dec 2026", "Offer, 5 Jan 2026"]


def test_what_the_name_says_already_is_not_said_again(tmp_path):
    b = K.Book()
    got = _beside(b, tmp_path, b.source("Lease.pdf", file="folder/Lease.pdf", page=2), b.source("Offer of 4 Dec 2026", date=dt.date(2026, 12, 4)), b.source("Bank letter"), "Payroll, page 3")
    assert got == ["Lease.pdf, page 2", "Offer of 4 Dec 2026", "Bank letter", "Payroll, page 3"]


def test_an_arabic_book_shows_the_date_in_arabic(tmp_path):
    b = K.Book(rtl=True)
    b.sheet("المدخلات", "المدخلات").inputs([("الإيجار", 5, "0", b.source("العقد", page=7, date=dt.date(2026, 12, 4))), ("السعر", 5, "0", b.source("البورصة", url="https://e.example", read=dt.date(2026, 12, 29)))])
    b.save(tmp_path / "a.xlsx")
    ws = load_workbook(tmp_path / "a.xlsx")["المدخلات"]
    assert ws["C4" if ws["C4"].value.startswith("العقد") else "C5"].value == "العقد, صفحة 7, 4 ديسمبر 2026" and "تاريخ الاطلاع 29 ديسمبر 2026" in D.words_of(ws)


# --------------------------------------------------------------------------------------------- labels out of a document
LIVE = ['=HYPERLINK("http://example.invalid","Net sales")', "=Net sales", "= 100% owned", "=cmd|' /C calc'!A0", "=1+1"]


@pytest.mark.parametrize("label", LIVE)
def test_a_label_out_of_a_document_is_never_a_formula(label, tmp_path):
    b = K.Book()
    b.periods([2026, label])
    x = b.sheet("Inputs", "Inputs").inputs([(label, 5, "0", "Lease")], title=label)
    s = b.sheet("Plan", "Plan")
    s.table(["Line", label], [[label, 5], ["Twice", "=" + x[label] + "*2"]], total=label)
    s = b.sheet("Years", "Years")
    s.lines([(label, [1, 2]), ("Twice", f"=[{label}]*2" if "!" not in label and "[" not in label else "=1*2")])
    s.roll(label, 5, [("Paid", [1, 1])])
    b.sheet("Checks", "Checks").checks([(label, "=" + x[label], 5)])
    b.save(tmp_path / "a.xlsx")
    wb = load_workbook(tmp_path / "a.xlsx")
    assert not [c.coordinate for c in D.cells(wb) if c.data_type == "f" and label[1:] in str(c.value)]
    same = [c for c in D.cells(wb) if c.value == label]
    assert len(same) >= 8 and all(c.data_type == "s" and c.quotePrefix for c in same), [(c.parent.title, c.coordinate) for c in same]


def test_a_label_that_the_script_means_as_a_formula_stays_one(tmp_path):
    b = K.Book()
    x = b.sheet("Inputs", "Inputs").inputs([("Year", 2027, "0", "Plan"), ("Start", dt.date(2027, 1, 3), "d mmm yyyy", "Plan")])
    mean = ["=" + x["Year"], f'="Sales "&{x["Year"]}', "=" + x["Start"] + "+7", "=EOMONTH(" + x["Start"] + ",0)", "=TODAY()", '=HYPERLINK("#Inputs!A1","Inputs")', "=TEXT(" + x["Year"] + ',"0")']
    b.sheet("Plan", "Plan").table(["Line", "=" + x["Year"], "=" + x["Year"] + "+1"], [[m, 1, "=[=" + x["Year"] + "]*2"] for m in mean])
    b.save(tmp_path / "a.xlsx")
    live = [c.value for c in D.cells(load_workbook(tmp_path / "a.xlsx")) if c.data_type == "f"]
    assert all(m in live for m in mean) and "=" + x["Year"] + "+1" in live, live


def test_words_that_look_like_a_formula_can_be_said_to_be_words(tmp_path):
    b = K.Book()
    b.sheet("Plan", "Plan").table(["Line", "Said"], [[b.words("=SUM(A1:A3)"), b.words("=A1+1")]])
    b.save(tmp_path / "a.xlsx")
    assert not [c for c in D.cells(load_workbook(tmp_path / "a.xlsx")) if c.data_type == "f"]


# ------------------------------------------------------------------------------------------------- the words of an Arabic book
def _arabic(more=()):
    b = K.Book(rtl=True)
    x = b.sheet("المدخلات", "المدخلات").inputs([("الإيجار", 1200, "#,##0", "العقد")])
    t = b.sheet("الخطة", "الخطة").table(["البند", "2027"], [["الإيجار", "=" + x["الإيجار"] + "*12"], ["الأجور", 900]])
    ok = b.sheet("المراجعة", "المراجعة").checks([("الإيجار يطابق العقد", "=" + t.at("2027", "الإيجار"), 14400), *more])
    return b, ok, t


@needs_office
def test_an_arabic_book_has_no_english_word_of_ours(tmp_path):
    import re
    b, ok, _ = _arabic([("الأجور تطابق الكشف", 900, 850.5)])
    b.sheet("الغلاف", "الغلاف").table(["البند", "النتيجة"], [["المراجعة", "=" + ok], ["حال", f'=IF({ok}="ok","كل شيء سليم","انظر المراجعة")']])      # as a script of before asks for it
    b.save(tmp_path / "a.xlsx")
    wb = D.worked(tmp_path / "a.xlsx")
    assert not re.findall(r"[A-Za-z]{2,}", "\n".join(str(c.value) for c in D.cells(wb) if isinstance(c.value, str) and c.data_type != "f")), [c.value for c in D.cells(wb)]
    assert D.find(wb["الغلاف"], "انظر المراجعة")


@needs_office
def test_a_front_page_that_asks_an_arabic_check_for_ok_still_gets_it(tmp_path):
    b, ok, _ = _arabic()
    b.sheet("الغلاف", "الغلاف").table(["البند", "النتيجة"], [["حال", f'=IF({ok}="ok","كل شيء سليم","انظر المراجعة")'], ["عدد", f'=COUNTIF({ok},"ok")']])
    b.save(tmp_path / "a.xlsx")
    ws = D.worked(tmp_path / "a.xlsx")["الغلاف"]
    assert D.find(ws, "كل شيء سليم") and D.find(ws, "عدد", exact=True).offset(0, 1).value == 1


def test_the_columns_of_ours_are_found_by_either_name(tmp_path):
    b, _, _ = _arabic()
    checks = b.sheets[-1].tables[0]
    assert checks.at("Result", 0) == checks.at(checks.header[-1], 0) and checks.header[-1] != "Result"


# ------------------------------------------------------------------------------------------------- typed figures are blue
def test_typed_figures_of_a_table_are_blue_and_worked_out_ones_are_not(tmp_path):
    b = K.Book()
    b.sheet("Plan", "Plan").table(["Line", "2026", "2027", "Said"], [["Home", 410, "=[2026]*2", "as it was"], [3, 95.5, "=[2026]*2", None]], total="Total", mark=["Home"])
    b.save(tmp_path / "a.xlsx")
    ws = load_workbook(tmp_path / "a.xlsx")["Plan"]
    color = lambda at: ws[at].font.color.rgb[-6:]
    assert color("B4") == color("B5") == "0000FF" and "0000FF" not in {color(x) for x in ("A4", "C4", "D4", "A5", "C5", "B6", "C6")}


def test_page_numbers_and_the_figures_of_the_cases_are_no_inputs(tmp_path):
    b = K.Book()
    x = b.sheet("Inputs", "Inputs").inputs([("Rent", 1200, "#,##0", b.source("Lease", page=7, other=(1300, "Letter", "the lease is signed")))])
    b.save(tmp_path / "a.xlsx")
    ws = load_workbook(tmp_path / "a.xlsx")["Sources"]
    assert not [c.coordinate for row in ws.iter_rows() for c in row if c.value is not None and c.font.color and c.font.color.rgb and str(c.font.color.rgb)[-6:] == "0000FF"], x
