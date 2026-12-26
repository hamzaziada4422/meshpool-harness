"""0.0.55: a brief of one page asked for a memo and a presentation of two pages each. meshpool made three pages and twelve slides: the limit stood
in the attached file, and the app wrote "up to 8 slides" over it. What the message and its files ask for is read once and holds everywhere."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from engines.forge import brief as B  # noqa: E402
from engines.review import asks as K  # noqa: E402
from engines.review import job as J  # noqa: E402

CASE = """Case study: Northfield Water
Instructions: Please complete the following case study. It should include two clear recommendations.
Background: Northfield runs 12 desalination plants. Its 40-page annual report is public.
Tasks
Describe the business model and the competition.
Build a 3-year revenue projection.
Identify 3 key investment risks.
Final recommendation with your lending decision.
Deliverables
2-page investment memo (Word or PDF)
2-page presentation: a summary that tells the story with your recommendations (PPTX or PDF)
Supporting Excel model (if used)
Evaluation criteria
Clarity and depth of the analysis
"""


def one(text, kind):
    got = [a for a in K.read(text) if a.kind == kind]
    return (got[0].n, got[0].most, got[0].unit) if got else None


@pytest.mark.parametrize("text,kind,want", [
    ("2-page investment memo (Word or PDF)", "document", (2, False, "page")),
    ("2-page presentation: a storytelling summary", "deck", (2, False, "page")),
    ("a two-page deck", "deck", (2, False, "page")),
    ("The presentation may have a maximum of two slides", "deck", (2, True, "slide")),
    ("Presentation, no more than 5 slides", "deck", (5, True, "slide")),
    ("it says max 2 slides", "deck", (2, True, "slide")),
    ("Memo (max. 3 pages)", "document", (3, True, "page")),
    ("The report must not exceed ten pages", "document", (10, True, "page")),
    ("a memo of two pages and a deck of 5 slides", "document", (2, False, "page")),
    ("a memo of two pages and a deck of 5 slides", "deck", (5, False, "slide")),
    ("10-page report\n2-page presentation", "deck", (2, False, "page")),
    ("10-page report\n2-page presentation", "document", (10, False, "page")),
    ("a cover letter of at most 300 words", "document", (300, True, "word")),
    ("Slide deck: 10-12 slides", "deck", (12, True, "slide")),
    ("\u0639\u0631\u0636 \u0645\u0646 5 \u0634\u0631\u0627\u0626\u062d", "deck", (5, False, "slide")),
])
def test_a_length_belongs_to_the_file_it_is_said_of(text, kind, want):
    assert one(text, kind) == want


@pytest.mark.parametrize("text", [
    "Summarise the attached 80-page report", "Add 2 slides on pricing", "Change slide 2", "Delete the last 3 slides", "See page 4 of the report",
    "This 12-page contract is from our landlord", "our 40-page annual report is public", "Make a deck about the market",
])
def test_what_is_no_length_of_a_new_file(text):
    assert not [a for a in K.read(text) if a.n]


def test_a_file_counts_only_when_it_is_a_brief():
    assert K.is_brief(CASE)
    assert not K.is_brief("Quarterly report. We made a 2-page presentation in May. Revenue rose 4%.")
    assert not K.is_brief("Site,Rent\nA,100\n")


def write(p, text):
    if p.suffix == ".docx":
        from docx import Document
        d = Document()
        for line in text.splitlines():
            d.add_paragraph(line)
        d.save(p)
    else:
        p.write_text(text, encoding="utf-8")
    return p


def limit(kind, said, called=""):
    """What holds by the job sheet, which took over from asks.length (code reads it here: no model in these tests)."""
    return J.limit(J.read_request(said), kind, called)


def words(msg, *files):
    return msg + (f"\n\nAttached files (in meshpool's attachments for this chat): {', '.join(map(str, files))}" if files else "")


def test_the_limit_of_the_attached_file_holds(tmp_path):
    f = write(tmp_path / "Case study.docx", CASE)
    said = words("Complete the attached case study", f)
    a = limit("deck", said)
    assert (a.n, a.source) == (2, "Case study.docx")
    assert limit("document", said).n == 2
    assert limit("model", said) is None


def test_the_message_wins_over_the_file_and_the_latest_over_the_earlier(tmp_path):
    f = write(tmp_path / "Case study.docx", CASE)
    assert limit("deck", words("Complete the case study, but give me 5 slides", f)).n == 5
    both = "Latest message:\nit says max 2 slides\n\nEarlier messages:\n" + words("Make a 12-slide deck", f)
    assert limit("deck", both).n == 2


@pytest.mark.parametrize("ask", ["Summarise this case study for me", "Translate the attached brief", "Is this case study fair?", "What does the attached case ask for?"])
def test_a_brief_that_is_only_talked_about_binds_nobody(tmp_path, ask):
    f = write(tmp_path / "Case study.docx", CASE)
    assert limit("deck", words(ask, f)) is None and J.note(J.read_request(words(ask, f))) == ""


def test_the_app_does_not_write_its_own_count_over_the_brief(tmp_path):
    f = write(tmp_path / "Case study.docx", CASE)
    got = B.complete("Make the presentation for the attached case study", [str(f)], None)
    assert B.slide_count(got) == 2 and not B.ceiling(got) and "8 slides" not in got


def test_word_numbers_and_the_right_file_are_read_as_the_slide_count():
    assert B.slide_count("a two-page deck") == 2
    assert B.slide_count("Presentation: maximum of two slides") == 2 and B.ceiling("Presentation: maximum of two slides")
    assert B.slide_count("10-page report\n2-page presentation") == 2
    assert B.slide_count("Make a deck from this 80-page report, 6 slides") == 6


def test_the_agent_gets_what_the_brief_asks_for(tmp_path):
    f = write(tmp_path / "Case study.docx", CASE)
    n = J.note(J.read_request(words("Complete the attached case study", f)))
    assert n.startswith("\n\n\u200b")                              # hidden from the chat
    for x in ("investment memo (document), at most 2 pages", "presentation (deck), at most 2 pages", "Supporting Excel model", "Identify 3 key investment risks", "Case study.docx"):
        assert x in n
    assert "one version of each" in n and "Decisions to give" not in n      # "with your recommendations" names no choice: code leaves it to the reader
    assert J.note(J.read_request(words("Hello"))) == "" and J.note(J.read_request("")) == ""


def test_the_deck_tool_builds_the_count_of_the_brief(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as S
    f = write(tmp_path / "Case study.docx", CASE)
    seen = {}
    monkeypatch.setattr(S, "_engine", lambda kind, request, files, save_as=None: (seen.update(request=request) or "ok", False))
    monkeypatch.setattr(S._CALL, "asked", words("Complete the attached case study", f), raising=False)
    S.make_deck("Twelve-slide investment committee deck on Northfield Water: approve or pass, with reasons", slides=12, brief_ok=True)
    assert B.slide_count(seen["request"]) == 2
    S.make_deck("Backup deck with the appendix tables on Northfield Water", slides=6, brief_ok=True, save_as="Northfield backup.pptx")
    assert B.slide_count(seen["request"]) == 6                    # a separate backup is not the presentation that was asked for


def test_a_document_longer_than_the_brief_allows_is_sent_back(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as S
    f = write(tmp_path / "Case study.docx", CASE)
    monkeypatch.setattr(S, "_pages_of", lambda p: 3)
    monkeypatch.setattr(S._CALL, "asked", words("Complete the attached case study", f), raising=False)
    note = S._length_note(tmp_path / "Investment memo.docx", "Investment memo")
    assert "2 pages" in note and "3 pages" in note and "Case study.docx" in note
    assert S._length_note(tmp_path / "Cover letter.docx", "Cover letter") == ""
    monkeypatch.setattr(S, "_pages_of", lambda p: 2)
    assert S._length_note(tmp_path / "Investment memo.docx", "Investment memo") == ""


def test_the_last_check_names_a_file_that_is_too_long(tmp_path):
    from pptx import Presentation
    f = write(tmp_path / "Case study.docx", CASE)
    prs = Presentation()
    for _ in range(5):
        prs.slides.add_slide(prs.slide_layouts[5]).shapes.title.text = "Northfield"
    prs.save(tmp_path / "IC presentation.pptx")
    said = words("Complete the attached case study", f)
    sheet = {**J.read_request(said), "from": "model", "read": True}       # a length only code read is not held against a file
    assert J.too_long(J.read_request(said), tmp_path / "IC presentation.pptx") == ""
    got = J.too_long(sheet, tmp_path / "IC presentation.pptx")
    assert "5 slides" in got and "2 pages" in got and "Case study.docx" in got
    assert J.too_long(J.read_request("Make a deck on Northfield"), tmp_path / "IC presentation.pptx") == ""


def test_the_decisions_the_brief_wants_are_in_the_note_and_page_marks_are_not(tmp_path):
    f = write(tmp_path / "Case.docx", CASE.replace("two clear recommendations.", "two clear recommendations.\n1) Buy / Hold / Pass on the equity") + "[footer] Northfield Capital 1\n")
    n = J.note(J.read_request(words("Complete the attached case", f)))
    assert "Buy / Hold / Pass on the equity" in n and "[footer]" not in n and "gives no permission" in n and "worst case" in n


def test_a_later_message_keeps_the_brief_and_plans_again(tmp_path):
    f = write(tmp_path / "Case.docx", CASE)
    J.begin(tmp_path / "chat", [words("Complete the attached case", f)], tmp_path)
    n = J.begin(tmp_path / "chat", [words("Complete the attached case", f), "it says max 2 slides"], tmp_path)
    assert "at most 2 slides" in n and "2 pages (Case.docx)" in n and "takes the place of any earlier note" in n
    assert J.begin(tmp_path / "other", ["Make a deck", "thanks"], tmp_path) == ""


def test_a_brief_in_word_is_no_wish_for_word_only(tmp_path):
    from meshpool_harness.agent import tidy
    f = write(tmp_path / "Case study.docx", CASE)
    exts, names = tidy.asked([words("Complete the attached case study", f), {**J.read_request(words("Complete the attached case study", f)), "from": "model"}])
    assert {".pptx", ".docx", ".xlsx"} <= exts and not names


def test_the_same_file_under_a_second_name_goes(tmp_path):
    from meshpool_harness.agent import tidy
    before = tidy.snapshot(tmp_path)
    for n, body in (("IC deck.pptx", b"a"), ("IC deck_v2.pptx", b"a"), ("Memo.pdf", b"m1"), ("Memo_final.pdf", b"m1"), ("Memo_v2.pdf", b"m2"), ("Budget.pdf", b"a")):
        (tmp_path / n).write_bytes(body)
    gone = {p.name for p in tidy.strays(tmp_path, before, ["Make a deck and a memo as PDF"], reply="Here are the deck and the memo.")}
    assert {"IC deck_v2.pptx", "Memo_final.pdf"} == gone
    kept = {p.name for p in tidy.strays(tmp_path, before, ["Make a deck and a memo as PDF"], reply="The deck is IC deck_v2.pptx")}
    assert "IC deck_v2.pptx" not in kept and "IC deck.pptx" in kept


def test_the_end_of_the_turn_sends_a_long_deck_back(tmp_path, monkeypatch):
    from pptx import Presentation
    from meshpool_harness import office_finish as OF
    f = write(tmp_path / "Case.docx", CASE)
    prs = Presentation()
    for _ in range(12):
        prs.slides.add_slide(prs.slide_layouts[5]).shapes.title.text = "Northfield"
    prs.save(tmp_path / "IC presentation.pptx")
    r = OF.review(tmp_path, 0, render=False, request="Complete the attached case",
                  sheet={**J.read_request(words("Complete the attached case", f)), "from": "model", "read": True})
    deck = next(x for x in r["files"] if x["file"] == "IC presentation.pptx")
    assert any(x["rule"] == "asked:length" for x in deck["fails"])
