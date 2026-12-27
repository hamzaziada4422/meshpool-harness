"""Good work passes the checks, bad work does not. The rules of doc_md (Word) and validate_xlsx (Excel) sent good first
drafts back, which costs a model call each and makes the work look wrong (docs/plan/look/baseline/numbers.md on
design/integration, "Faults that cost calls today"). Every document of good_documents.py and every workbook of
good_workbooks.py is right as it stands; beside each narrowed rule stands a file with the real fault, which must fail."""
import re
import sys
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
from openpyxl.workbook.defined_name import DefinedName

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
    "Tom Reed joins us as finance director on 2 March.",
    "The office moves to Aldgate on 19/03/2027.", "The office moves to Aldgate on 2027-03-19.",
    "The office is moving to Aldgate in March 2027.", "The office will be permanently closed on 19 March.",
    "The newly fitted office at Aldgate opens on 19 March.", "On 19 March, everyone who worked in Farringdon moves to Aldgate.",
    "Harlow & Reed has decided to move to Aldgate on Friday 19 March.", "The board has approved the move to Aldgate on Friday 19 March.",
    "We have signed the lease at Aldgate and move on Friday 19 March.", "Harlow & Reed, founded in 1990, moves to Aldgate on 19 March.",
    "All staff have been asked to hand in their keys by Friday 6 March."])
def test_a_memo_that_opens_with_the_news_and_its_day_has_the_answer_first(made, first):
    assert "W2" not in rules(made(memo(first), "The office"), "write a memo to all staff")


@pytest.mark.parametrize("first", [
    "Founded in 1990, Harlow & Reed has grown through many phases.",
    "As you know, the firm has been in Farringdon since 1998.",
    "On 3 March 1998 the firm opened its first office in Farringdon.", "The firm opened its first office on 03/03/1998.",
    "On 3 March 1998 the board approved the first office.", "Harlow & Reed is a firm that opened on 3 March 1998.",
    "The old office was closed on Friday 6 March.", "The firm has been in Farringdon since 3 March.",
    "We held the summer party on 3 June.", "The firm quickly moved offices on 3 March.",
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
    ("W3", "move memo", MEMO, "Insert the key here and turn it to the left."),
    ("W3", "letter", LETTER, "Here is the report you asked for."),
    ("W19", "letter", LETTER, "The best time to reach me is before noon."),
    ("W19", "letter", LETTER, "The deposit is guaranteed by the scheme named in the lease."),
    ("W19", "letter", LETTER, "The door leading to the yard is locked, and the leading hand on site is Tom."),
    ("W19", "letter", LETTER, "Flat number one is empty."),
    ("W16", "letter", LETTER, "The list of repairs is in Appendix B of the lease."),
    ("W16", "contract", "draft a contract", "The rooms are shown in Appendix A of the lease."),
    ("W16", "contract", "draft a contract", "The rates are in Appendix B to the agreement dated 3 March 2025."),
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
    ("W3", "move memo", MEMO, "Insert company name here."), ("W3", "contract", "draft a contract", "Insert signature here."),
    ("W3", "contract", "draft a contract", "The price is insert price here."), ("W3", "letter", LETTER, "Write to insert email here."),
    ("W3", "letter", LETTER, "Call insert phone here."), ("W3", "letter", LETTER, "Insert your address here."),
    ("W16", "contract", "draft a contract", "The services are listed in Appendix A of this agreement."),
    ("W16", "contract", "draft a contract", "The fees are set out in Annex 1 to this Agreement."),
    ("W16", "contract", "draft a contract", "The fees are set out in Appendix B to the contract."),
    ("W16", "contract", "draft a contract", "The fees are set out in Appendix B of the photography services agreement."),
    ("W16", "letter", LETTER, "The repairs are listed in Appendix A of this contract."), ("W3", "letter", LETTER, "Here is the letter: I hope this finds you well. As an AI I wrote it."),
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
    ("W7", "| Item | Amount |\n|---|---|\n| Desks | £100 |\n| Chairs | £50 |\n| Less deposit | £15 |\n| Total | £135 |"),
    ("W7", "| Item | Cost |\n|---|---|\n| Rent | £900 |\n| Credit card payment | £150 |\n| Food | £300 |\n| Total | £1,350 |"),
    ("W7", "| Channel | Sales |\n|---|---|\n| Cash sales | £900 |\n| Credit sales | £450 |\n| Total | £1,350 |"),
    ("W7", "| Work | Cost |\n|---|---|\n| Urgent repairs | £900 |\n| Less urgent repairs | £450 |\n| Total | £1,350 |"),
    ("W7", "| Channel | Sales |\n|---|---|\n| Supermarkets | £900 |\n| Discount stores | £450 |\n| Total | £1,350 |"),
    ("W7", "| Saved by | Amount |\n|---|---|\n| Voucher | £20 |\n| Discount | £15 |\n| Total | £35 |"),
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
    ("W7", "| Item | Cost |\n|---|---|\n| Rent | £900 |\n| Credit card payment | £150 |\n| Food | £300 |\n| Total | £1,050 |"),
    ("W7", "| Channel | Sales |\n|---|---|\n| Supermarkets | £900 |\n| Discount stores | £450 |\n| Total | £450 |"),
    ("W7", "| Item | Amount |\n|---|---|\n| Desks | £100 |\n| Chairs | £50 |\n| Discount | £15 |\n| Total | £120 |"),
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


def test_a_list_gets_no_remark_at_all(tmp_path):
    """The note that asked for a source beside every typed figure is gone (0.0.55): for a list it was wrong, elsewhere an opinion."""
    from engines.forge.tools import check_workbook
    for name in ("guest list", "timesheet", "stock list"):
        wb = Workbook()
        BOOKS[name][1](wb)
        p = tmp_path / "list.xlsx"
        wb.save(p)
        text = check_workbook(str(p))[0]
        assert "Nothing to put right." in text and "Source" not in text, (name, text)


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


_GAP = "ABS(SUM(Budget!E2:E5)-Budget!E6)"


@needs_lo
@pytest.mark.parametrize("formula", [
    f'=IF({_GAP}>0.01,"CHECK","OK")', f'=IF(ROUND({_GAP},2)<0.01,"OK","CHECK")', f'=IF(0.01>{_GAP},"OK","CHECK")',
    '=IF(AND(SUM(Budget!E2:E5)-Budget!E6<0.01,SUM(Budget!E2:E5)-Budget!E6>-0.01),"OK","CHECK")', f"={_GAP}<=0.005"])
def test_a_cent_is_a_tolerance_however_the_check_is_written(tmp_path, formula):
    def check(wb):
        wb["Checks"]["B2"] = formula
    assert _broken(tmp_path, check) == set()

    def off(wb):
        check(wb)
        wb["Budget"]["E6"] = "=SUM(E2:E4)"
    assert _broken(tmp_path, off) == {"X12"}


@needs_lo
@pytest.mark.parametrize("formula", ['=IF(ABS(Summary!B2-Summary!B3)/Summary!B3<0.1,"OK","CHECK")', f'=IF({_GAP}<0.1*Budget!E6,"OK","CHECK")',
                                     f'=IF({_GAP}<5000,"OK","CHECK")'])
def test_a_share_or_a_loose_limit_in_a_budget_is_still_a_typed_number(tmp_path, formula):
    def check(wb):
        wb["Checks"]["B2"] = formula
    assert "X2" in _broken(tmp_path, check)


@needs_lo
@pytest.mark.parametrize("good,bad", [("All OK - no errors", "Errors found"), ("Check OK", "Check failed"), ("Pass, nothing to review", "Fail"),
                                      ("OK", "Not OK"), ("Checks pass", "Checks did not pass")])
def test_the_answer_of_a_check_is_the_one_its_formula_shows(tmp_path, good, bad):
    def status(wb):
        wb["Checks"]["B5"] = f'=IF(COUNTIF(B2:B3,"OK")=2,"{good}","{bad}")'

    def turned(wb):                                                   # the same answers the other way round
        wb["Checks"]["B5"] = f'=IF(COUNTIF(B2:B3,"OK")<2,"{bad}","{good}")'

    def failing(wb):
        wb["Checks"]["B5"] = f'=IF(COUNTIF(B2:B3,"OK")=1,"{good}","{bad}")'
    assert _broken(tmp_path, status) == _broken(tmp_path, turned) == set()
    assert _broken(tmp_path, failing) == {"X12"}


def test_a_check_cell_with_no_clear_answer_is_no_verdict():
    from engines.forge.plain_budget import verdict
    assert verdict("Review", '=IF(A1>100,"Review","OK")') is False
    assert verdict("n/a", '=IF(A1="","n/a",IF(B1,"OK","CHECK"))') is None
    assert verdict("CHECK 35", '=IF(A1,"OK","CHECK "&C4)') is False
    assert verdict("Yes", '=IF(A1,"Yes","No")') is None and verdict("Check the bill") is None


@needs_lo
@pytest.mark.parametrize("answer", ['=IF(COUNTIF(B2:B2,FALSE)=0,"OK - no errors","Errors found")', '=IF(\'Income statement\'!B2>100,"Review","OK")'])
def test_a_typed_master_flag_in_a_model_is_held_against_plain_checks_only(tmp_path, answer):
    wb = Workbook()
    _model(wb)
    wb["Checks"]["A3"], wb["Checks"]["B3"], wb["Checks"]["A4"], wb["Checks"]["B4"] = "Status", answer, "Master", "=TRUE"
    wb.defined_names["MasterCheck"] = DefinedName("MasterCheck", attr_text="Checks!$B$4")
    p = tmp_path / "model.xlsx"
    wb.save(p)
    assert not [x for x in book_fails(str(p)) if "Master flag" in x]


def _statements(wb, tabs, title=None):
    """A model with these tabs: inputs, and a statement worked out from them on every other one."""
    wb.remove(wb.active)
    if title:
        wb.create_sheet("Cover").append([title])
    i = wb.create_sheet("Inputs")
    for r in [["Driver", 2026, 2027, 2028, "Source"], ["Units sold (count)", 100, 110, 120, "Plan"], ["Price ($)", 10, 11, 12, "Plan"]]:
        i.append(r)
    for t in tabs:
        ws = wb.create_sheet(t)
        ws.append(["Line", 2026, 2027, 2028])
        ws.append(["Revenue ($)"] + [f"=Inputs!{c}2*Inputs!{c}3" for c in "BCD"])
    ws.append(["Revenue after returns ($)"] + [f"={c}2*0.93" for c in "BCD"])
    wb.create_sheet("Checks").append(["Check", "Result"])
    wb["Checks"].append(["Adds up", f"=ABS(SUM('{tabs[0]}'!B2:D2)-SUM('{tabs[-1]}'!B2:D2))<0.5"])


@needs_lo
@pytest.mark.parametrize("tabs,title", [
    (["IS", "BS", "CF", "Budget"], None), (["Revenue", "Opex", "Returns"], "FY27 operating budget and returns model"),
    (["قائمة الدخل", "الميزانية", "التدفقات النقدية"], None), (["Income", "Balance", "Budget"], None), (["Plan", "Budget"], None)])
def test_a_model_that_also_has_a_budget_keeps_its_strict_rules(tmp_path, tabs, title):
    for checks in (True, False):
        wb = Workbook()
        _statements(wb, tabs, title)
        if not checks:
            del wb["Checks"]
        p = tmp_path / "model.xlsx"
        wb.save(p)
        got = book_fails(str(p))
        if checks:
            assert any("No master check flag" in x for x in got) and any(x.startswith("X2") and "0.93" in x for x in got), got
            assert not any(x.startswith("X2") and "0.5" in x for x in got), got      # what a check allows for rounding is no typed figure
        else:
            assert any("No checks sheet" in x for x in got), got


def test_a_model_is_known_by_its_lines_whatever_its_tabs_are_called():
    from engines.forge.plain_budget import is_plain_budget
    for line, plain in (("EBITDA", False), ("Total assets ($m)", False), ("إجمالي الأصول", False), ("Total", True), ("Net income", True)):
        wb = Workbook()
        wb.active.title = "Budget"
        wb.active.append(["Line", "January"])
        wb.active.append([line, 5])
        assert is_plain_budget(wb) is plain, line


def test_a_model_without_sources_is_not_sent_back_for_them(tmp_path):
    """A typed input without a source is how the model is laid out, not a fault in it: an opinion, in the log only (0.0.55)."""
    from engines.forge.tools import check_workbook
    wb = Workbook()
    wb.active.title = "Revenue"
    for r in (["Line", "2026 ($)"], ["Units", 100], ["Price", 10], ["Revenue", "=B2*B3"]):
        wb.active.append(r)
    wb.active["B2"].font = wb.active["B3"].font = BLUE
    wb.create_sheet("Returns").append(["IRR", 0.21])
    p = tmp_path / "returns.xlsx"
    wb.save(p)
    text = check_workbook(str(p))[0]
    assert "Nothing to put right." in text and "Source" not in text, text


def test_a_model_with_a_budget_tab_is_still_a_model():
    from engines.forge.plain_budget import is_plain_budget
    for tabs, plain in ((["Budget", "Checks"], True), (["Assumptions", "Budget", "Summary"], True), (["الميزانية"], True),
                        (["Income", "Expenses", "Budget"], True), (["الدخل", "المصروفات", "الميزانية"], True),
                        (["Budget", "IS", "BS", "CF"], False), (["Budget", "Income", "Balance"], False), (["Budget", "Opex"], False),
                        (["الميزانية", "قائمة الدخل"], False), (["الميزانية العمومية"], False), (["Budget", "Returns"], False),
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


# ------------------------------------------------------------------ a reconciliation played to its end (26 Dec 2026)
def test_a_code_that_is_looked_up_is_a_label_not_an_assumption():
    """=SUMIF(B4:B17,1310,E4:E17) adds the lines of account 1310. A right rec said "Not verified: 1 problem" for it."""
    from engines.forge.plain_budget import literals
    for f in ("='Rec 1310'!C5-SUMIF(B4:B17,1310,E4:E17)", "=COUNTIF(A2:A90, 8000)", "=SUMIFS(E:E,B:B,1310,C:C,4520)", "=COUNTIFS(B:B,1310)",
              "=VLOOKUP(4520,A2:C40,3,FALSE)", "=INDEX(C2:C40,MATCH(8000,A2:A40,0))", "=XLOOKUP(1300,A2:A40,C2:C40)"):
        assert not [x for x in literals(f) if x], f
    for f, x in (("=SUMIF(B4:B17,1310,E4:E17)*1.21", 1.21), ("=SUMIF(B4:B17,B1+1310,E4:E17)", 1310), ("=SUMIFS(E:E,B:B,C1)+633.2", 633.2),
                 ("=B4*1310", 1310), ("=IF(B4>1310,1,0)", 1310), ("=SUM(B4:B9,1310)", 1310)):
        assert x in literals(f), f                                      # typed into the sum itself: still found


def test_house_style_is_not_a_check_that_did_not_pass(tmp_path, monkeypatch):
    """A rec in the person's own layout of last month was told "1 check on the file did not pass": its header was not frozen.
    What the footer gets has gone through findings.proven since 0.0.55, so the line names the fault and nothing beside it."""
    from engines.forge.findings import proven
    from meshpool_harness import checks as K
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    monkeypatch.delenv("MH_CHECK_RUN", raising=False)
    style = {"rule": "X10", "status": "fail", "message": "header panes are not frozen."}
    real = {"rule": "X5", "status": "fail", "message": "Rec!E20: #REF!"}
    said = {}
    for run, found in (("style", [style]), ("real", [real, style])):
        K.begin(run)
        rules, names = proven(found, {"X5": "fail" if real in found else "pass", "X10": "fail"})
        K.rules_ran("workbook_rules", "workbook rules", rules, "rec.xlsx", names=names)
        sm = K.summary(run)
        said[run] = (sm["failed"], K.footer("", sm)[1], str(sm["details"]))
        K.end(run)
    assert said["style"][0] == 0 and "header panes" not in str(said["style"]) and "did not pass" not in str(said), said
    assert said["real"][0] == 1 and "Rec!E20: #REF!" in said["real"][1] and "header panes" not in str(said["real"]), said


def test_the_axis_of_a_price_and_exit_table_is_typed_and_the_receipt_only_says_what_is_wrong(tmp_path):
    """A script writes the same formula into every cell of a sensitivity table, no $ on what does not move: its exit multiples were
    called typed-in numbers on an output sheet, and the person was told "Replace each with a formula" (buyout case, 26 Dec 2026)."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    from engines.forge.integrity import final_gate
    wb = Workbook()
    s, i = wb.active, wb.create_sheet("Inputs")
    s.title = "Summary"
    for r, (name, v) in enumerate([("EBITDA at exit", 305), ("Net debt at exit", 420), ("Price", 2350)], 1):
        i.cell(r, 1, name)
        i.cell(r, 2, v).font = Font(color="0000FF")
    s["A1"] = "Downside: money multiple"
    for c, x in enumerate((9, 10, 11, 12), 2):
        s.cell(1, c, x)
        for r in (2, 3, 4):
            s.cell(r, 1, f"=Inputs!B3*{1 if r == 2 else 0.9}" if r < 4 else "=Inputs!B3")
            s.cell(r, c, f"=({s.cell(1, c).coordinate}*Inputs!B1-Inputs!B2)/$A{r}")
    from engines.sheets.graph import assumed
    assert {("Summary", 1, c) for c in (2, 3, 4, 5)} <= assumed(wb)
    s["C3"] = 1.25
    wb.save(tmp_path / "m.xlsx")
    got = final_gate(tmp_path / "m.xlsx")
    assert got["status"] == "pass", got            # a typed figure on an output sheet proves nothing (0.0.55); it used to be told


def test_a_document_that_is_not_about_the_workbook_is_not_held_against_it(tmp_path):
    """A teaser and a list of buyers made in one turn: the income in the teaser "did not match" the cheque sizes in the list, and the
    good answer was sent back (26 Dec 2026). A document that takes most of its figures from the workbook is still checked."""
    from docx import Document

    from meshpool_harness import figures_match as FM
    wb = Workbook()
    for v in (15, 25, 80, 35):
        wb.active.append(["Buyer", v])
    wb.save(tmp_path / "Buyers.xlsx")
    d = Document()
    d.add_paragraph("Income was EGP 745 million, EGP 560 million and EGP 415 million; profit EGP 115 million, or 15.4%, and EGP 75 million, or 13.4%.")
    d.save(tmp_path / "Teaser.docx")
    assert FM.compare([tmp_path / "Buyers.xlsx"], [tmp_path / "Teaser.docx"]) == []
    for v in (745, 560, 415, 0.154, 0.134):
        wb.active.append(["Line", v])
    wb.save(tmp_path / "Model.xlsx")
    got = FM.compare([tmp_path / "Model.xlsx"], [tmp_path / "Teaser.docx"])
    assert got and [x for x in got[0]["off"] if "115" in x] == got[0]["off"], got


def test_a_sentence_that_ends_on_a_small_word_is_not_cut_off():
    """ "...goes out only when it comes in." was sent back as text that is cut off (26 Dec 2026)."""
    from engines.forge.validate_pptx import _cut_text

    def cut(text):
        return _cut_text({"slides": [{"n": 1, "shapes": [{"text": text, "role": "body", "name": "Text"}]}]})
    assert not cut("More than a third of income goes out only when it comes in. Profit rose to 15% in 2025.")
    assert not cut("This is what the reserve is for.")
    assert cut("The process runs from January to; bids close") and cut("The largest of the.") and cut("Costs rose because of fre…")


def test_a_small_grey_source_line_in_arabic_is_not_called_faint(tmp_path):
    """The same grey footer passed in English and "hardly stood out" in Arabic, whose thin letters are mostly soft edge (26 Dec 2026)."""
    import shutil
    import subprocess

    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt

    from engines.forge import render_qa as RQ
    if not shutil.which("soffice"):
        pytest.skip("LibreOffice is not here")
    got = {}
    for grey in ("6B777B", "B4BBBE"):
        prs = Presentation()
        s = prs.slides.add_slide(prs.slide_layouts[6])
        tf = s.shapes.add_textbox(Inches(1), Inches(3), Inches(7), Inches(0.5)).text_frame
        r = tf.paragraphs[0].add_run()
        r.text, r.font.size, r.font.color.rgb = "الأرقام من الشركة ولم تراجعها مرسى للاستشارات والإيجار", Pt(8), RGBColor.from_string(grey)
        f = tmp_path / f"{grey}.pptx"
        prs.save(f)
        subprocess.run(["soffice", "--headless", f"-env:UserInstallation=file://{tmp_path}/lo", "--convert-to", "pdf", "--outdir", str(tmp_path), str(f)],
                       check=True, capture_output=True, timeout=120)
        got[grey] = [x["check"] for x in RQ.analyse(str(f.with_suffix(".pdf")))]
    assert "render_low_contrast" not in got["6B777B"] and "render_low_contrast" in got["B4BBBE"], got


def test_a_number_typed_in_a_formula_is_not_told_to_the_person(tmp_path):
    """It was "one thing to look at" until 0.0.55: where a number is best kept is an opinion. Under a results update with every figure right stood "Not verified: ... found problems", for the 15% of a rating rule typed in an IF
    (26 Dec 2026). A formula that shows an error is still "Not verified"."""
    from meshpool_harness.agent.core import Agent
    line = {}
    for name, formula in (("rule", '=IF(B2>15%,"Buy","Hold")'), ("broken", "=B2/0")):
        wb = Workbook()
        ws = wb.active
        ws.title = "Rating"
        for row in (["", "2026"], ["Upside", 0.02], ["Rating", formula]):
            ws.append(row)
        wb.save(tmp_path / f"{name}.xlsx")
        line[name] = Agent._final_gate_line(type("A", (), {"_GATE_EXT": Agent._GATE_EXT})(), [str(tmp_path / f"{name}.xlsx")], "")
    assert not line["rule"], line
    assert "Not verified" in line["broken"] or line["broken"].startswith("Not verified"), line


def test_a_list_of_changes_with_the_old_and_new_formulas_as_text_is_no_calculation_sheet(tmp_path):
    """The corrected model carried a tab with each change, both formulas and its effect, and the reply was marked "Not verified: 9 typed-in
    numbers on a calc sheet" (26 Dec 2026)."""
    from engines.forge.integrity import final_gate
    from meshpool_harness.xl_cells import range_text
    wb = Workbook()
    ws = wb.active
    ws.title = "Model"
    for row in (["", "2026"], ["Units", 10], ["Price", 4], ["Sales", "=B2*B3"]):
        ws.append(row)
    for c in ("B2", "B3"):
        ws[c].font = Font(color="0000FF")
    s = wb.create_sheet("Changes from v1")
    s.append(["Sales now", "=Model!B4"])
    s.append(["Cell", "Was", "Is", "Effect"])
    for r, eff in enumerate((-12, 7, -3), 3):
        s.append([f"Model B{r}", None, None, eff])
        for col, f in (("B", f"=B{r}+1"), ("C", f"=B{r}*2")):
            s[f"{col}{r}"].value = f
            s[f"{col}{r}"].data_type = "s"
    p = tmp_path / "model v2.xlsx"
    wb.save(p)
    assert final_gate(str(p))["status"] == "pass", final_gate(str(p))
    back = load_workbook(p)["Changes from v1"]
    text = range_text(back, None, "A1:D5")
    assert "Formulas (1 cells" in text and "=B3+1" in text, text
