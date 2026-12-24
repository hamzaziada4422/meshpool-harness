"""Good work passes the checks, bad work does not. The rules of doc_md (Word) and validate_xlsx (Excel) sent good first
drafts back, which costs a model call each and makes the work look wrong (docs/plan/look/baseline/numbers.md on
design/integration, "Faults that cost calls today"). Every document of good_documents.py and every workbook of
good_workbooks.py is right as it stands; beside each narrowed rule stands a file with the real fault, which must fail."""
import re
import sys
from pathlib import Path

import pytest
from openpyxl import Workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from engines.review import doc_kinds as K  # noqa: E402
from engines.review import doc_md as D  # noqa: E402
from good_documents import DOCS  # noqa: E402
from good_workbooks import BLUE, BOOKS  # noqa: E402
from meshpool_harness import office_runtime  # noqa: E402
from meshpool_harness.agent import office_mcp_server as O  # noqa: E402

needs_lo = pytest.mark.skipif(not office_runtime.find_soffice(), reason="LibreOffice needed for recalculation")


@pytest.fixture
def made(tmp_path, monkeypatch):
    """Markdown in, the .docx make_document writes out."""
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    p = tmp_path / "d.docx"
    monkeypatch.setattr(O, "_dest", lambda *a, **k: str(p))

    def make(md, title=None):
        msg, err = O.make_document(md, "d.docx", title=title, _clarity=False)
        assert not err, msg
        return str(p)
    return make


def fails(path, request):
    return [f"{f['rule']}: {f['message']}" for f in D.grade(path, request=request)["fails"]]


def rules(path, request):
    return {f["rule"] for f in D.grade(path, request=request)["fails"]}


# ------------------------------------------------------------------ a letter and a CV are documents
LETTERS = ["Write a letter to our landlord to say we are leaving 18 Farringdon Lane when the lease ends on 31 March 2027",
           "write a cover letter for the office manager job at Marlowe", "Draft a resignation letter, my last day is 30 April",
           "I need a reference letter for Dana Webb", "please write me a CV from these notes", "make my resume, one page",
           "Create a curriculum vitae for a nurse", "Write my résumé from the notes below",
           "Turn these notes into a formal letter to the council",
           "اكتب خطاب إلى المالك لإنهاء عقد الإيجار", "اكتب لي خطاب تغطية لوظيفة محاسب", "اعمل سيرة ذاتية لمهندس مدني",
           "write two letters, one to each supplier", "draft letters to the three suppliers",
           "محتاج خطاب استقالة", "اكتب رسالة رسمية إلى البلدية", "جهز لي السيرة الذاتية من الملاحظات دي"]
NOT_LETTERS = ["What should a cover letter say?", "Translate this letter into English", "Fix the typos in cv.docx",
               "Make the letter in notice.docx shorter", "Write a function that counts each letter in a word",
               "Write a CV parser in Python", "Sort names.xlsx by the first letter of the surname",
               "Make the first letter of every heading a capital", "Explain what this letter from the bank means",
               "write a 5 letter word that starts with a", "Make a letter frequency chart in Python", "make my CV shorter",
               "I need help understanding the letter from my landlord",
               "ترجم هذا الخطاب إلى الإنجليزية", "اشرح لي الخطاب ده", "اكتب رسالة واتساب قصيرة لصديقي"]


@pytest.mark.parametrize("text", LETTERS)
def test_a_letter_and_a_cv_get_the_document_tool(text):
    from meshpool_harness.office_intent import engines_wanted, styled_deliverable
    assert styled_deliverable(text) and engines_wanted(text)


@pytest.mark.parametrize("text", NOT_LETTERS)
def test_a_question_an_edit_or_code_about_a_letter_does_not(text):
    from meshpool_harness.office_intent import engines_wanted
    assert not engines_wanted(text)


# ------------------------------------------------------------------ whole documents
@pytest.mark.parametrize("name", list(DOCS))
def test_a_good_document_passes(made, name):
    from engines.forge.ooxml_check import check
    ask, title, md = DOCS[name]
    path = made(md, title)
    assert not check(path).get("problems")
    assert fails(path, ask) == []


@pytest.mark.parametrize("name,kind", [("letter", "letter"), ("cv", "cv"), ("Arabic letter", "letter"), ("Arabic CV", "cv"),
                                       ("Arabic memo", "memo"), ("Arabic report", "report"), ("Arabic invoice", "invoice"),
                                       ("Arabic form", "form")])
def test_the_kind_is_read_in_english_and_arabic(name, kind):
    assert K.classify(DOCS[name][0], "word", DOCS[name][2]) == kind


def test_a_time_in_minutes_is_not_the_minutes_of_a_meeting():
    assert K.classify("", "word", "The new office is four minutes from the station.") != "minutes"
    assert K.classify("", "word", "It takes about ten minutes.") != "minutes"
    assert K.classify("", "word", "Minutes of the board meeting, 3 March 2026") == "minutes"
    assert K.classify("write up the minutes of the meeting", "word") == "minutes"


# ------------------------------------------------------------------ W2: the answer comes first
HEAD = "**To:** All staff\n**From:** Dana Webb\n**Date:** 12 January 2026\n**Subject:** The office\n\n"
MORE = ("The caretaker opens the doors at eight. Lunch is in the kitchen on the second floor. There is room for 44 people "
        "and for bicycles in the yard. The windows on the street side stay shut because of the noise. Plants are watered on "
        "Mondays by the cleaner. The printer stands beside the lift and takes any size of paper. A plan of the floor hangs "
        "at reception, and the names on it are in the order of the desks. Post is handed out twice a day. Visitors sign "
        "the book at the door and wear a badge while they are in the building.\n\n## Next steps\n\nRead the plan.\n")


def memo(first):
    return HEAD + first + "\n\n" + MORE


@pytest.mark.parametrize("first", [
    "Harlow & Reed moves to Aldgate on Friday 19 March.", "The office moves to Aldgate on 19 March 2027.",
    "The office will move to Aldgate on 19 March.", "The canteen closes on 1 May and opens again on 1 June.",
    "All staff must change their password by Friday 6 March.", "The March pay will be paid two days early, on 26 March.",
    "Tom Reed joins us as finance director on 2 March."])
def test_a_memo_that_opens_with_the_news_and_its_day_has_the_answer_first(made, first):
    assert "W2" not in rules(made(memo(first), "The office"), "write a memo to all staff")


@pytest.mark.parametrize("first", [
    "Founded in 1990, Harlow & Reed has grown through many phases.",
    "As you know, the firm has been in Farringdon since 1998.",
    "On 3 March 1998 the firm opened its first office in Farringdon.",
    "Offices matter. Many firms have looked at theirs since January.",
    "Over the past few years many offices have changed in many ways."])
def test_a_memo_that_opens_with_history_still_fails(made, first):
    assert "W2" in rules(made(memo(first), "The office"), "write a memo to all staff")


# ------------------------------------------------------------------ W4 and the title said once
TITLE = "Memorandum: Office Move from Farringdon to Aldgate"
BODY = "\n\nWe are moving on Friday 19 March 2026.\n\n"


@pytest.mark.parametrize("title,md", [
    (TITLE, "# Memorandum\n\n# Purpose" + BODY), (TITLE, "## Memorandum\n\n## Purpose" + BODY),
    (None, "# " + TITLE + "\n\n# Purpose" + BODY), (None, "# MEMORANDUM\n\n# Office move to Aldgate" + BODY),
    ("مذكرة: انتقال المكتب", "# مذكرة\n\n# الغرض\n\nننتقل يوم الجمعة ١٩ مارس.\n")])
def test_the_title_of_the_document_is_not_an_empty_section(made, title, md):
    assert "W4" not in rules(made(md, title), "write a memo about the move")


@pytest.mark.parametrize("md", ["# Move" + BODY + "# Costs\n\n# Next steps\n\nPack.\n", "# Move" + BODY + "## Costs\n",
                                "# Move\n\n# Costs\n\n# Next steps\n\nPack.\n"])
def test_a_section_with_nothing_in_it_still_fails(made, md):
    assert "W4" in rules(made(md), "write a memo about the move")


def headings(path):
    from docx import Document
    return [p.text for p in Document(path).paragraphs if p.style.name.startswith(("Heading", "Title"))]


@pytest.mark.parametrize("title,first", [(TITLE, "# Memorandum"), (TITLE, "## MEMORANDUM"), ("Memo: new desks", "# Memo"),
                                         ("Harbourline cost review: interim report", "# Interim report"),
                                         ("مذكرة: انتقال المكتب إلى ألدغيت", "# مذكرة")])
def test_the_kind_of_document_is_not_said_again_under_the_title(made, title, first):
    assert headings(made(first + BODY + "## Next steps\n\nPack.\n", title)) == [title, "Next steps"]


def test_a_section_that_shares_a_word_with_the_title_stays(made):
    assert headings(made("# Costs" + BODY, "Office move: costs and dates")) == ["Office move: costs and dates", "Costs"]


# ------------------------------------------------------------------ the other rules, one good line or table each
REPORT, LETTER, MEMO = "write a report on our third quarter sales", "write a letter to our landlord", "write a memo to all staff"


def base(name):
    return DOCS[name][2], DOCS[name][1]


def with_text(made, name, add):
    md, title = base(name)
    return made(md + "\n\n" + add + "\n", title)


@pytest.mark.parametrize("rule,name,ask,add", [
    ("W3", "move memo", MEMO, "Label each crate with your name."),
    ("W3", "move memo", MEMO, "At the door, insert your badge here and wait for the green light."),
    ("W3", "letter", LETTER, "Here is the report you asked for."),
    ("W19", "letter", LETTER, "The best time to reach me is before noon."),
    ("W19", "letter", LETTER, "The deposit is guaranteed by the scheme named in the lease."),
    ("W19", "letter", LETTER, "The door leading to the yard is locked, and the leading hand on site is Tom."),
    ("W19", "letter", LETTER, "Flat number one is empty."),
    ("W16", "letter", LETTER, "The list of repairs is in Appendix B of the lease."),
    ("W6", "quarter report", REPORT, "Freight costs in 2025 were £2.1m (invoices). Packaging costs in 2025 were £1.4m (invoices)."),
    ("W6", "quarter report", REPORT, "The budget for 2026 goes up from £60,000 to £65,000 (source: board paper). The new budget for "
                                     "2026 is £65,000 (source: board paper)."),
    ("W12", "contract", "draft a contract", "## 6. The Client\n\nNotice is given in writing thirty days before the end.\n\n"
                                            "## 7. The Photographer\n\nNotice is given in writing thirty days before the end."),
])
def test_a_good_sentence_is_not_a_fault(made, rule, name, ask, add):
    assert [x for x in fails(with_text(made, name, add), ask) if x.startswith(rule + ":")] == []


@pytest.mark.parametrize("rule,name,ask,add", [
    ("W3", "move memo", MEMO, "Ask [Name] about it."), ("W3", "move memo", MEMO, "The van costs TBD."),
    ("W3", "move memo", MEMO, "Insert company name here."), ("W3", "letter", LETTER, "Here is the letter: I hope this finds you well. As an AI I wrote it."),
    ("W19", "quarter report", REPORT, "We are the best supplier in the country."),
    ("W19", "quarter report", REPORT, "Our cloud product is market-leading and success is guaranteed."),
    ("W16", "quarter report", REPORT, "The details are in Appendix B."),
    ("W6", "quarter report", REPORT, "Revenue in 2025 was £4.2m (ledger, source: finance). Revenue in 2025 was £5.1m (ledger, source: finance)."),
    ("W12", "quarter report", REPORT, "Cloud sales will keep growing for the rest of this year.\n\nCloud sales will keep growing for the rest of this year."),
])
def test_a_bad_sentence_still_fails(made, rule, name, ask, add):
    assert rule in rules(with_text(made, name, add), ask)


SRC = "\n\nSource: sales.xlsx.\n"


@pytest.mark.parametrize("rule,table", [
    ("W8", "| Measure | Q3 2026 |\n|---|---|\n| Sales | £4.2m |\n| Margin | 31% |\n| Staff | 40 |"),
    ("W9", "| | Monday | Tuesday |\n|---|---|---|\n| Dana | 9 to 5 | 10 to 6 |\n| Sam | 8 to 4 | off |"),
    ("W9", "| Task | Owner | Note |\n|---|---|---|\n| Desks | Dana | |\n| Line | Sam | ordered |\n| Bank | Priya | |"),
    ("W7", "| Item | Hours | Rate | Amount |\n|---|---|---|---|\n| Hedge | 6 | £28.00 | £168.00 |\n| Lawn | 4 | £28.00 | £112.00 |\n| Total | 10 | £28.00 | £280.00 |"),
    ("W7", "| Item | Units | Average price | Sales |\n|---|---|---|---|\n| A | 10 | £3.00 | £30 |\n| B | 10 | £5.00 | £50 |\n| Total | 20 | £4.00 | £80 |"),
    ("W7", "| Item | Amount |\n|---|---|\n| Hedge | £168.00 |\n| Lawn | £112.00 |\n| Subtotal | £280.00 |\n| VAT at 20% | £56.00 |\n| Total | £336.00 |"),
    ("W7", "| Item | Amount |\n|---|---|\n| Desks | £100 |\n| Chairs | £50 |\n| Subtotal | £150 |\n| Van | £80 |\n| Crates | £20 |\n| Subtotal | £100 |\n| Total | £250 |"),
    ("W7", "| Item | Amount |\n|---|---|\n| Desks | £100 |\n| Chairs | £50 |\n| Discount | £15 |\n| Total | £135 |"),
    ("W7", "| Product | Sales | Growth |\n|---|---|---|\n| A | 10 | 9% |\n| B | 10 | 8% |\n| C | 10 | 19% |\n| Total | 30 | 9% |"),
])
def test_a_good_table_is_not_a_fault(made, rule, table):
    assert [x for x in fails(with_text(made, "quarter report", table + SRC), REPORT) if x.startswith(rule + ":")] == []


@pytest.mark.parametrize("rule,table", [
    ("W8", "| Product | Sales |\n|---|---|\n| Cloud | £4.2m |\n| Support | 31% |\n| Hardware | £1.0m |"),
    ("W9", "| Product | | Sales |\n|---|---|---|\n| Cloud | 4 | 5 |\n| Support | 3 | 6 |"),
    ("W9", "| Product | Sales 2025 | Sales 2026 |\n|---|---|---|\n| Cloud | 4 | |\n| Support | | 6 |"),
    ("W7", "| Item | Amount |\n|---|---|\n| Hedge | £168.00 |\n| Lawn | £112.00 |\n| Total | £336.00 |"),
    ("W7", "| Item | Amount |\n|---|---|\n| Hedge | £168.00 |\n| Lawn | £112.00 |\n| Subtotal | £280.00 |\n| VAT at 20% | £56.00 |\n| Total | £396.00 |"),
    ("W7", "| Item | Amount |\n|---|---|\n| Hedge | £168.00 |\n| Lawn | £112.00 |\n| Subtotal | £300.00 |\n| VAT at 20% | £60.00 |\n| Total | £360.00 |"),
    ("W7", "| Item | Price |\n|---|---|\n| Design | £8,000 |\n| Build | £13,000 |\n| Total | £24,000 |"),
    ("W7", "| Item | Share |\n|---|---|\n| A | 50% |\n| B | 30% |\n| Total | 100% |"),
])
def test_a_bad_table_still_fails(made, rule, table):
    assert rule in rules(with_text(made, "quarter report", table + SRC), REPORT)


@pytest.mark.parametrize("day", ["12 January 2026", "12th January 2026", "January 12th, 2026", "12/01/2026", "2026/01/12"])
def test_a_date_written_any_usual_way_is_a_date(made, day):
    md, title = base("move memo")
    assert "W15" not in rules(made(md.replace("12 January 2026", day), title), MEMO)


def test_a_memo_with_no_date_still_fails(made):
    md, title = base("move memo")
    assert "W15" in rules(made(md.replace("**Date:** 12 January 2026\n", ""), title), MEMO)


def test_a_memo_of_nothing_but_its_header_lines_is_read(made):
    assert D.grade(made("# Memo\n\n**Subject:** The van costs £400\n"), request=MEMO)["kind"] == "memo"


def test_market_figures_with_no_source_still_fail(made):
    md = HEAD + ("We recommend entering the Gulf market.\n\nThe market is worth $9bn and grows 14% a year.\n\nMargins reach 31% "
                 "and two rivals hold 60% of sales.\n\n") + MORE
    assert "W5" in rules(made(md, "Market entry"), "write a memo on the Gulf market")
    assert "W5" in rules(made(md.replace("We recommend", "We propose"), "Proposal: Gulf entry"), "write a proposal for Gulf entry")


def test_a_report_with_no_next_steps_still_fails(made):
    md, title = base("quarter report")
    md = md.split("## Next steps")[0].replace("We recommend moving two people from the hardware team to cloud before the end of the year.", "")
    md += ("\nThe hardware team sells mostly to schools, which buy in the summer. The support team answers most calls within an "
           "hour, and customers renew when it does. Prices did not change during the quarter.\n")
    assert "W13" in rules(made(md, title), REPORT)


def test_a_letter_with_no_greeting_and_no_ending_still_fails(made):
    md, _ = base("letter")
    md = md.replace("Dear Mr Ansell,\n", "").replace("Yours sincerely,\n", "").replace("Thank you for ten", "We had ten")
    assert "W14" in rules(made(md), LETTER)


# ------------------------------------------------------------------ workbooks
def book_fails(path):
    from engines.forge.validate_xlsx import validate
    return [f"{f['rule']}: {f['message'][:160]}" for f in validate(path)["failures"]
            if f["status"] == "fail" and f["severity"] == "error"]


@needs_lo
@pytest.mark.parametrize("name", list(BOOKS))
def test_a_good_workbook_passes(tmp_path, name):
    wb = Workbook()
    BOOKS[name][1](wb)
    p = tmp_path / "book.xlsx"
    wb.save(p)
    assert book_fails(str(p)) == []


def test_a_list_is_not_told_that_the_end_check_wants_sources(tmp_path):
    """check_workbook's note says the end check needs a Source for every typed figure. For a list it does not: the end
    check reads a list for breakage only (office_finish.full_check)."""
    from engines.forge.tools import _source_note
    for name in ("guest list", "timesheet", "stock list"):
        wb = Workbook()
        BOOKS[name][1](wb)
        p = tmp_path / "list.xlsx"
        wb.save(p)
        assert _source_note(str(p)) == "", name


def _broken(tmp_path, change, name="office move"):
    wb = Workbook()
    BOOKS[name][1](wb)
    change(wb)
    p = tmp_path / "bad.xlsx"
    wb.save(p)
    return {x.split(":")[0] for x in book_fails(str(p))}


@needs_lo
def test_a_budget_with_a_real_fault_still_fails(tmp_path):
    def rate_in_formula(wb):
        wb["Budget"]["E7"] = "=E6*0.15"

    def error(wb):
        wb["Budget"]["E3"] = "=B3/0"

    def failing_check(wb):
        wb["Summary"]["B2"] = "=Budget!E6"
        wb["Checks"]["B3"] = '=IF(ABS(Summary!B2-Budget!E8)<0.01,"OK","ERROR")'

    def failing_in_words(wb):                                         # the word of the budget's own IF, no master flag
        wb["Summary"]["B2"] = "=Budget!E6"

    def threshold(wb):
        wb["Checks"]["B4"] = '=IF(Summary!B2/Summary!B3<0.35,"OK","CHECK")'

    assert "X12" in _broken(tmp_path, failing_in_words)
    assert "X2" in _broken(tmp_path, threshold)                       # a cent is a tolerance, 0.35 is a limit somebody set
    assert "X2" in _broken(tmp_path, rate_in_formula)
    assert "X5" in _broken(tmp_path, error)
    assert "X12" in _broken(tmp_path, failing_check)                  # with or without a master flag


@needs_lo
def test_a_master_that_counts_the_checks_still_fails_when_one_does(tmp_path):
    def wrong(wb):
        wb["Summary"]["B2"] = "=Budget!E6"

    def master_lies(wb):
        wrong(wb)
        wb["Checks"]["B6"] = '=IF(B4<=B5,"ALL CHECKS PASS","CHECK FAILED")'
    assert "X12" in _broken(tmp_path, wrong, "office move, checks counted")
    assert "X12" in _broken(tmp_path, master_lies, "office move, checks counted")


def test_a_model_with_a_budget_tab_is_still_a_model():
    from engines.forge.validate_xlsx import is_plain_budget
    for tabs, plain in ((["Budget", "Checks"], True), (["Assumptions", "Budget", "Summary"], True), (["الميزانية"], True),
                        (["Budget", "Income statement"], False), (["Budget", "DCF"], False), (["Inputs", "Calc"], False),
                        (["Budget", "Cash flow", "Checks"], False)):
        wb = Workbook()
        wb.remove(wb.active)
        for t in tabs:
            wb.create_sheet(t)
        assert is_plain_budget(wb) is plain, tabs


def _model(wb, checks=True):
    """A small financial model: inputs, statements worked out from them, a checks tab with no master flag."""
    i = wb.active
    i.title = "Inputs"
    for r in [["Driver", 2026, 2027, 2028, "Source"], ["Units sold (count)", 100, 110, 120, "Plan"], ["Price ($)", 10, 11, 12, "Plan"]]:
        i.append(r)
    for row in i.iter_rows(min_row=2, min_col=2, max_col=4):
        for c in row:
            c.font = BLUE
    p = wb.create_sheet("Income statement")
    p.append(["Line", 2026, 2027, 2028])
    p.append(["Revenue ($)"] + [f"=Inputs!{c}2*Inputs!{c}3" for c in "BCD"])
    p.append(["Costs ($)"] + [f"={c}2*0.35" for c in "BCD"])
    if checks:
        k = wb.create_sheet("Checks")
        k.append(["Check", "Result"])
        k.append(["Revenue is the sum of the years", "=ABS(SUM('Income statement'!B2:D2)-SUM('Income statement'!B2:D2))<5000"])


@needs_lo
@pytest.mark.parametrize("checks", [True, False])
def test_a_financial_model_keeps_its_strict_rules(tmp_path, checks):
    wb = Workbook()
    _model(wb, checks)
    p = tmp_path / "model.xlsx"
    wb.save(p)
    got = book_fails(str(p))
    assert {"X2", "X12"} <= {x.split(":")[0] for x in got}, got
    assert any("0.35" in x for x in got)
    if checks:
        assert any("5000" in x or "5,000" in x for x in got), got     # a loose tolerance is a fault in a model
        assert any(re.search("master", x, re.I) for x in got), got
