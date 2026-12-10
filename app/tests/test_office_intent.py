"""office_intent.styled_deliverable: which Work requests get the office engines under MH_OFFICE_DIRECT=1 (a new deck,
report or memo, financial model or dashboard) and which are done by hand with openpyxl, python-docx or python-pptx
(edits and derivations of a file the user has, small builds). Plain rules, no model call."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness.office_intent import styled_deliverable  # noqa: E402

ENGINES = [
    "Make a 10-slide pitch deck for investors about our Q3 results",
    "Create a presentation from notes.docx",
    "Turn the findings in notes.docx into a deck",
    "Write a memo to the leadership team about the reorg",
    "Build a three-statement financial model for ACME",
    "Build a DCF model for Nvidia",
    "Make a sales dashboard workbook from sales.csv",
    "Prepare a board report on Q3 performance using q3.xlsx",
    "I need a presentation for Monday's all-hands",
    "Update q3.xlsx with October numbers and then make a deck from it",
]

BY_HAND = [
    "Sort score.xlsx descending by midterm1 into sorted_score.xlsx",
    "Filter orders.xlsx to rows where region is East and save as east.xlsx",
    "Add a column Total to grades.xlsx that sums the scores",
    "Fill the empty cells in column C of data.xlsx with 0",
    "Convert report.docx to PDF",
    "Extract the tables from annual_report.pdf into an xlsx",
    "Rename Sheet1 in data.xlsx to Sales",
    "Recompute the averages in score.xlsx",
    "Add a bar chart of revenue to slide 3 of deck.pptx",
    "Add 2 slides to deck.pptx summarizing the pricing",
    "Make the report in q3.docx shorter",
    "Update the dashboard in kpi.xlsx with October numbers",
    "Make a small spreadsheet with three rows of test data",
    "Write a docx with the meeting notes below",
    "Report the total revenue in sales.xlsx",
    "What is the average midterm score?",
]


@pytest.mark.parametrize("text", ENGINES)
def test_new_styled_deliverables_get_the_engines(text):
    assert styled_deliverable(text)


@pytest.mark.parametrize("text", BY_HAND)
def test_edits_derivations_and_small_builds_do_not(text):
    assert not styled_deliverable(text)


def test_hidden_notes_after_the_separator_do_not_count():
    assert not styled_deliverable("Sort score.xlsx by name\n\n​[meshpool] Make a deck if asked.")


@pytest.mark.parametrize("text,want", [
    ("Make deck.pptx, 4 to 6 slides presenting quarterly.csv to leadership. Include a real PowerPoint chart.", True),
    ("Using assumptions.csv for our small cafe, make budget.xlsx: a 12-month budget with an Assumptions sheet", False),
    ("Make report.pdf, a one or two page sales report from sales.csv", False),
    ("Create a pitch deck and save it as pitch.pptx", True),
    ("Make a 12-slide board deck from retail_financials.xlsx. Save it as board_review.pptx.", True),
    ("Add a chart of revenue to slide 3 of deck.pptx", False),
    ("Make a 10-slide pitch deck for investors", True),
    ("Turn notes.docx into a presentation", True),
    ("Build a DCF model for Apple", True),
    ("Sort score.xlsx by midterm1 into sorted_score.xlsx", False),
])
def test_engines_only_for_an_open_ended_deliverable(text, want):
    """A named workbook or PDF is a concrete file the agent builds itself, as Codex does (Office-7 xlsx_budget: the
    engines cost 18-26 calls where a hand build passed in 5-10). A new deck always goes to the slides engine, file
    name or not: built by hand in the desktop app it shipped with text over its boxes and no final check."""
    from meshpool_harness.office_intent import engines_wanted
    assert engines_wanted(text) is want


# Stress run, Dec 2026: requests written as a brief, with no making verb, or in Arabic matched nothing, so the agent
# answered in the chat (the Ferrari board paper: two web searches and a reply, no file).
BRIEFS = [
    "Deck on Autodesk for our investment committee: should we own the stock?",
    "Should Ferrari acquire Pirelli? A board paper for Ferrari's CEO, at most 15 pages. Page one answers: acquire, "
    "partner or walk away.",
    "One slide that shows TAM, SAM and SOM for EV charging in Europe.",
    "Turn sales.xlsx into a 6-slide board update on how the year went.",
    "Presentation for Monday on hiring plans",
    "A two-page brief on our pricing strategy",
    "Pitch deck for a student budgeting app",
    "اعمل عرض تقديمي من ٦ شرائح عن مستقبل الطاقة الشمسية في مصر",
    "عرض تقديمي عن تاريخ القهوة",
    "حضر لي تقرير عن مبيعات الربع الثالث",
]

NOT_BRIEFS = [
    "Add 2 slides to deck.pptx summarizing the pricing",
    "Insert a slide on pricing into deck.pptx",
    "Slide 4 of the deck has a typo",
    "Slides 3 and 4 of deck.pptx need a fix",
    "Memo: the server is down again",
    "The deck for Monday is fine",
    "Check the slides for typos",
    "Budget for Q3 is 2m, right?",
    "عرض سعر للعميل",
]


@pytest.mark.parametrize("text", BRIEFS)
def test_a_deliverable_asked_for_as_a_brief_or_in_arabic_gets_the_engines(text):
    from meshpool_harness.office_intent import engines_wanted
    assert styled_deliverable(text) and engines_wanted(text)


@pytest.mark.parametrize("text", NOT_BRIEFS)
def test_edits_and_remarks_that_open_with_a_deliverable_do_not(text):
    assert not styled_deliverable(text)


def test_a_valuation_in_a_workbook_brings_the_engines():
    from meshpool_harness import office_intent as I
    # stress run "dcf": no build verb, so the chat was told to write the model by hand (317 calls, the $5 limit)
    for t in ("Value Apple with a DCF in Excel.", "Value Tesla in a spreadsheet", "DCF for Microsoft in Excel please"):
        assert I.styled_deliverable(t) and I.engines_wanted(t), t
    for t in ("What is Nvidia worth?", "What value is in cell B4 of the model?", "Update the DCF in model.xlsx"):
        assert not I.engines_wanted(t), t
