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
    ("Make deck.pptx, 4 to 6 slides presenting quarterly.csv to leadership. Include a real PowerPoint chart.", False),
    ("Using assumptions.csv for our small cafe, make budget.xlsx: a 12-month budget with an Assumptions sheet", False),
    ("Make report.pdf, a one or two page sales report from sales.csv", False),
    ("Create a pitch deck and save it as pitch.pptx", False),
    ("Make a 10-slide pitch deck for investors", True),
    ("Turn notes.docx into a presentation", True),
    ("Build a DCF model for Apple", True),
    ("Sort score.xlsx by midterm1 into sorted_score.xlsx", False),
])
def test_engines_only_for_an_open_ended_deliverable(text, want):
    """A named output file is a concrete file the agent builds itself, as Codex does (Office-7 pptx_chart and
    xlsx_budget: the engines cost 33-84 and 18-26 calls where a hand build passed in 5-12)."""
    from meshpool_harness.office_intent import engines_wanted
    assert engines_wanted(text) is want


# ---------------------------------------------------------------- routing: new decks and new models to the engines
@pytest.mark.parametrize("text,route", [
    ("Make a 10-slide pitch deck for investors", "make_deck"),
    ("Turn notes.docx into a presentation", "make_deck"),
    ("Make a slide that shows the TAM, SAM and SOM", "make_deck"),
    ("Build a DCF model for Apple", "make_spreadsheet"),
    ("Build model.xlsx: a three-statement model for a SaaS company", "make_spreadsheet"),
    ("Make an LBO for the target in deal.xlsx", "make_spreadsheet"),
    ("Using assumptions.csv for our small cafe, make budget.xlsx: a 12-month budget", ""),   # a budget, by hand
    ("Sort score.xlsx by midterm1 into sorted_score.xlsx", ""),
    ("Add a chart of revenue to slide 3 of deck.pptx", ""),
    ("Write a memo about the offsite", ""),
])
def test_new_decks_and_new_models_are_routed_to_the_engines(text, route):
    from meshpool_harness.office_intent import engine_route
    assert engine_route(text) == route


def test_a_named_financial_model_still_goes_to_the_engine():
    """A new model is built by the sheets engine (inputs, formulas and links in their colours, its checks) even when
    the user names the file; a named budget or deck stays the hand build Office-7 measured as cheaper."""
    from meshpool_harness.office_intent import engines_wanted
    assert engines_wanted("Build model.xlsx: a 3-statement model with a DCF for Acme")
    assert not engines_wanted("make budget.xlsx: a 12-month budget with an Assumptions sheet")


def test_the_routing_rule_is_in_the_note_every_harness_gets_and_in_the_tool_descriptions():
    from meshpool_harness import capabilities as CAP
    from meshpool_harness.agent import office_mcp_server as OM
    from meshpool_harness.office_intent import ROUTE_RULE
    deck = CAP.note(["presentation"], {"type": "acp"}, asked="Make a 10-slide pitch deck for investors")
    assert ROUTE_RULE in deck and "For this request that is make_deck." in deck
    model = CAP.note(["spreadsheet"], {"type": "pi"}, asked="Build a DCF model for Apple")
    assert "For this request that is make_spreadsheet." in model
    assert ROUTE_RULE not in CAP.note(["document"], {"type": "acp"}, asked="Write a memo")
    assert "never python-pptx" in OM.TOOLS["make_deck"][1]
    assert "never openpyxl" in OM.TOOLS["make_spreadsheet"][1]
