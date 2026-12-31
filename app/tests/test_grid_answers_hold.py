"""An answer of the document grid says only what its own words show (code review, 31 Dec 2026: "3 months" was taken with the words "6 months" quoted,
the deposit as the rent, and an empty answer for a file with an unread page became "Not found in the documents").

Doors: the office tool document_grid with an agent's answers, grid.judged(...) and grid.grid(...)."""
import pytest
from openpyxl import load_workbook

import build_desk as D
from engines.research import grid as G
from engines.research import library as R

OTHER = "This clause is about the upkeep of the stairs and the roof and says nothing else about the matter at hand. " * 3


def _sent(folder, name, question, answer, quote, page=None, **kw):
    """What the chat reads after an agent sent this one answer."""
    text, bad = D.office("document_grid", folder, model=None, files=[name], questions=[question], answers=[{"file": name, "question": question, "answer": answer, "quote": quote, "page": page}], **kw)
    assert not bad, text
    return text


def _torn(monkeypatch, page: int):
    """This page of a PDF can not be read."""
    from meshpool_harness import docread
    real = docread.extract

    def extract(path, *a, pages=None, **k):
        a_, _, b = str(pages or "1-999").partition("-")
        if int(a_) <= page <= int(b or a_):
            raise OSError("the page is damaged")
        return real(path, *a, pages=pages, **k)
    monkeypatch.setattr(docread, "extract", extract)


# ------------------------------------------------------------------------------------------ nothing there, or not all of it read
def test_an_empty_answer_for_a_file_with_an_unread_page_is_not_not_found(tmp_path, monkeypatch):
    D.pdf(tmp_path / "L.pdf", [OTHER, OTHER.replace("roof", "lift"), OTHER.replace("roof", "yard")])
    _torn(monkeypatch, 2)
    text = _sent(tmp_path, "L.pdf", "Notice period", "", "", save_as="o.xlsx")
    assert G.UNREAD in text and G.NOT_FOUND not in text and "page 2" in text and "not found in the documents" not in text, text
    assert load_workbook(tmp_path / "o.xlsx")["Grid"]["B2"].value == G.UNREAD


def test_an_unread_page_is_named_beside_an_answer_that_was_found(tmp_path, monkeypatch):
    D.pdf(tmp_path / "L.pdf", ["The monthly rent is EGP 12,000. " + OTHER, OTHER])
    _torn(monkeypatch, 2)
    text = _sent(tmp_path, "L.pdf", "Monthly rent", "EGP 12,000", "The monthly rent is EGP 12,000", 1)
    assert "EGP 12,000 (page 1)" in text and "page 2" in text, text


def test_an_empty_answer_for_a_file_read_to_its_end_is_not_found(tmp_path):
    D.pdf(tmp_path / "L.pdf", [OTHER])
    text = _sent(tmp_path, "L.pdf", "Notice period", "", "")
    assert G.NOT_FOUND in text and "not read" not in text, text


# ----------------------------------------------------------------------------------------------- the figure is in the words quoted
GIVEN = {"S1.p1": "The notice period is 6 months. The monthly rent is EGP 12,000. The deposit is EGP 24,000 and the lease ends on 31 December 2027. It has 3 floors. The fee is EGP 1,234,000."}


@pytest.mark.parametrize("answer, quote", [
    ("3 months", "The notice period is 6 months"), ("The notice period is 3 months", "The notice period is 6 months"), ("three months", "The notice period is 6 months"),
    ("EGP 24,000", "The monthly rent is EGP 12,000."), ("EGP 12,050", "The monthly rent is EGP 12,000."), ("USD 12,000", "The monthly rent is EGP 12,000."),
    ("31 December 2028", "the lease ends on 31 December 2027"), ("31 January 2027", "the lease ends on 31 December 2027"), ("30 December 2027", "the lease ends on 31 December 2027"),
    ("EGP 12,000", ""), ("6 months", ""), ("EGP 1.3 million", "The fee is EGP 1,234,000")])
def test_a_figure_its_words_do_not_show_is_refused(answer, quote):
    cell = G.judged(answer, ["S1.p1"], GIVEN, quote)
    assert cell.state == "failed" and answer not in cell.answer, cell


@pytest.mark.parametrize("text, answer, quote", [
    (None, "6 months", "The notice period is 6 months"), (None, "six months", "The notice period is 6 months"), (None, "EGP 12,000", "monthly rent is EGP 12,000"),
    (None, "31 December 2027", "ends on 31 December 2027"), (None, "2027-12-31", "ends on 31 December 2027"), (None, "31/12/2027", "ends on 31 December 2027"),
    (None, "EGP 1.23 million", "The fee is EGP 1,234,000"), (None, "EGP12,000", "monthly rent is EGP 12,000"),
    (None, "Rent EGP 12,000 and deposit EGP 24,000", "The monthly rent is EGP 12,000 ... The deposit is EGP 24,000"),
    (None, "1) rent EGP 12,000 2) deposit EGP 24,000", "The monthly rent is EGP 12,000. The deposit is EGP 24,000"),
    ("The tenant gives ninety days of notice", "90 days", "ninety days of notice"), ("A fee of one hundred and twenty-five pounds", "125 pounds", "one hundred and twenty-five pounds"),
    ("Notice is two (2) months", "2 months", "two (2) months"), ("The lease ends on 31.12.2027", "31 December 2027", "ends on 31.12.2027"), ("It ends 31/12/27", "31 December 2027", "It ends 31/12/27"),
    ("the first of January 2027", "1 January 2027", "the first of January 2027"), ("Net loss (75) this year", "-75", "Net loss (75)"),
    ("مدة الإخطار ثلاثة أشهر", "3 أشهر", "ثلاثة أشهر"), ("مدة الإخطار خمسة وعشرون يوما", "25 يوما", "خمسة وعشرون يوما"), ("بعد إخطار مدته شهرين", "2 months", "إخطار مدته شهرين"),
    ("الإيجار ١٢٬٥٠٠ جنيه", "EGP 12,500", "الإيجار ١٢٬٥٠٠ جنيه"), ("The rent grows by 7.5 per cent", "7.5%", "grows by 7.5 per cent"),
    ("الإيجار JOD 100 شهريا", "100 دينار", "JOD 100"), ("The rent is QAR 900", "900 ريال", "QAR 900"),
    ("Either party may end the lease in writing", "Either of the two parties, in writing", "Either party may end the lease in writing"),
    ("The lift is out of order", "It does not work", "")])
def test_a_right_answer_is_taken(text, answer, quote):
    cell = G.judged(answer, ["S1.p1"], {"S1.p1": text} if text else GIVEN, quote)
    assert cell.ok and cell.answer == answer, cell


def test_words_joined_from_two_places_each_stand_in_the_file():
    cell = G.judged("Rent EGP 12,000 and deposit EGP 99,000", ["S1.p1"], GIVEN, "The monthly rent is EGP 12,000 ... The deposit is EGP 99,000")
    assert cell.state == "failed", cell


def test_an_answer_against_its_own_words_does_not_reach_the_workbook(tmp_path):
    D.word(tmp_path / "L.docx", OTHER, "The notice period is 6 months given in writing by either party.", OTHER)
    text = _sent(tmp_path, "L.docx", "Notice period", "3 months", "The notice period is 6 months", 1, save_as="o.xlsx")
    assert "refused" in text and "3 is not in the words quoted" in text and load_workbook(tmp_path / "o.xlsx")["Grid"]["B2"].value == "Open", text


# ------------------------------------------------------------------------------------------------------------ the page that was named
TWICE = ["Summary of the lease that ended. The monthly rent is EGP 12,000. " + OTHER, OTHER, "The new lease of 2026. The monthly rent is EGP 12,000. " + OTHER]


@pytest.mark.parametrize("page, shown", [(3, 3), ("page 3", 3), (1, 1), (None, 1)])
def test_words_that_stand_twice_are_taken_from_the_page_named(page, shown, tmp_path):
    D.pdf(tmp_path / "L.pdf", TWICE)
    text = _sent(tmp_path, "L.pdf", "Monthly rent", "EGP 12,000", "The monthly rent is EGP 12,000", page)
    assert f"EGP 12,000 (page {shown})" in text and "Say these" not in text, text


def test_a_page_without_the_words_is_said(tmp_path):
    D.pdf(tmp_path / "L.pdf", TWICE)
    text = _sent(tmp_path, "L.pdf", "Monthly rent", "EGP 12,000", "The monthly rent is EGP 12,000", 2)
    assert "EGP 12,000 (page 1)" in text and "page 1, not on page 2" in text, text


# ------------------------------------------------------------------------------------------------- how a right figure can be written
MILLIONS = {"S1.p1": "Income statement\nIn millions of pounds\n| Sales | 200 | 180 |\n| Profit | 1 250 | 20 |\nTotal output was ٣٫٢٥ مليون طن and the prize was USD 640 million or EGP 5m, ٣ آلاف."}


@pytest.mark.parametrize("answer, quote", [("GBP 200 million", "In millions of pounds ... | Sales | 200 |"), ("1,250", "Profit | 1 250"), ("1 250", "Profit | 1 250"), ("3.25 million tonnes", "٣٫٢٥ مليون طن"),
                                           ("EGP 5 million", "EGP 5m"), ("3 thousand", "٣ آلاف"), ("USD 640 million", "USD 640 million")])
def test_a_right_figure_is_taken_however_it_is_written(answer, quote):
    cell = G.judged(answer, ["S1.p1"], MILLIONS, quote)
    assert cell.ok, cell


@pytest.mark.parametrize("answer, quote, said", [("640", "the prize was USD 640 million", "leaves out"), ("GBP 200 million", "| Sales | 200 |", "heading"), ("GBP 200 thousand", "In millions of pounds ... | Sales | 200 |", "heading"),
                                                 ("GBP 210 million", "In millions of pounds ... | Sales | 200 |", "210")])
def test_a_figure_with_a_wrong_or_missing_scale_is_refused_and_told_why(answer, quote, said):
    cell = G.judged(answer, ["S1.p1"], MILLIONS, quote)
    assert cell.state == "failed" and said in cell.note, cell


# -------------------------------------------------------------------------------------------------- a point that marks thousands, or not
@pytest.mark.parametrize("more, value", [("Die Kaution ist EUR 1.250.000.", 1250), ("Die Miete steigt um 2,5 %.", 1250), ("The deposit is EUR 24,000.", 1.25), ("The rent grows by 2.5% a year.", 1.25), ("", None)])
def test_one_point_and_three_digits_is_read_as_the_file_writes_its_figures(more, value, tmp_path):
    D.word(tmp_path / "A.docx", OTHER, f"Die Miete ist EUR 1.250 im Monat. {more}", OTHER)
    text = _sent(tmp_path, "A.docx", "Rent", "EUR 1.250", "Die Miete ist EUR 1.250", save_as="o.xlsx")
    wb = load_workbook(tmp_path / "o.xlsx")
    assert wb["Grid"]["B2"].value == (value or "EUR 1.250"), text
    assert ("Open points" in wb.sheetnames and "1250" in D.words_of(wb["Open points"]) and "1250" in text) == (value is None), text


@pytest.mark.parametrize("answer, value", [("EUR 1.250,50", 1250.5), ("12,5 %", 0.125), ("EUR 1.250.000", 1250000)])
def test_a_figure_of_a_file_with_decimal_commas_is_a_figure(answer, value, tmp_path):
    D.word(tmp_path / "A.docx", OTHER, f"Der Wert ist {answer} im Jahr, die Kaution EUR 2.400,00.", OTHER)
    _sent(tmp_path, "A.docx", "Wert", answer, f"Der Wert ist {answer}", save_as="o.xlsx")
    assert load_workbook(tmp_path / "o.xlsx")["Grid"]["B2"].value == value
