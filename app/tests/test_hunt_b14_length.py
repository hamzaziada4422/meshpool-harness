"""One page in a request: of the whole file or of a part of it, which the words alone don't tell. Round 14 of the hunt."""
import pytest

from engines.review import asks as K

PART = ["a word photo report of the 5 pictures, two on a page with what you see under each", "four photos on a page please", "a report with a page for each room",
        "the snag list as a word file, a page per room", "start each house on a page of its own", "one page for each job", "the photos, two on one page",
        "add one page with the photos", "it can be more than one page", "التقرير، صفحة واحدة لكل غرفة"]
QUIET = ["write the offer with a page break before the prices", "make the contract as word and put a page number at the bottom", "a report with page numbers", "a report of 21-page length",
         "a list of the pages", "a 3 page report with two photos on a page"]
WHOLE = ["a one page summary", "keep it on one page", "write a one-page memo", "a one page pdf of it", "one pager on the delay", "max one page", "the letter must fit on one page",
         "ملخص في صفحة واحدة", "a report of one page", "five letters to the clients, one page each", "a one page letter for each client", "make this one page", "cut it to 1 page",
         "no more than one page", "the plan as a pdf, one page", "Fit it on a single page.", "compare the 3 suppliers on one page", "one page per letter", "1-page brief",
         "one page max, for each of the partners to read", "make sure each section is short and keep it on one page", "a single-page summary of the 2026 results",
         "keep it to a page", "no more than a page please", "a page max", "It can't be longer than one page", "it must not be more than one page", "don't make it longer than one page",
         "fit every item on one page", "put all three on one page", "write a summary, one page, each point with a figure", "write me a page on the delay"]


@pytest.mark.parametrize("ask, told", [*((x, False) for x in QUIET), *((x, True) for x in PART + WHOLE)])
def test_a_page_is_told_and_what_it_was_said_of_is_left_open(tmp_path, monkeypatch, ask, told):
    from engines.forge import common
    from meshpool_harness.agent import office_mcp_server as O
    from meshpool_harness.ui import previews
    monkeypatch.setattr(O._CALL, "asked", ask, raising=False)
    monkeypatch.setattr(common, "soffice_convert", lambda *a, **k: tmp_path / "x.pdf")
    monkeypatch.setattr(previews, "_pdf_pages", lambda p: 4)
    said = O._one_page_note(tmp_path / "Snag list.docx")
    assert bool(said) is told and (not told or "If the whole file is to fit on it: cut the text to about 25%" in said and "leave the length as it is" in said and "asked for" not in said)


@pytest.mark.parametrize("ask, want", [
    ("a one page pdf of it", [("pdf", 1)]), ("the plan as a pdf, one page", [("pdf", 1)]), ("a two page pdf of the report", [("document", 2)]),
    ("summarise the 12 page pdf", []), ("the attached 40-page pdf", []), ("2 pages per memo", [("document", 2)]), ("5 memos, 2 pages each", [("document", 2)]),
    *((x, [("deck", 10)]) for x in ("Make a deck: 10 slides, each with a title and three bullets", "A presentation of 10 slides, each with one chart", "10 slides, every one with a source line",
                                    "a deck with 10 slides (each with speaker notes)", "make a deck of 10 slides per the attached brief", "10 slides for each of the partners to read")),
    ("write a report, 3 pages, each section with a heading", [("document", 3)])])
def test_what_a_length_is_said_of(ask, want):
    assert [(a.kind, a.n) for a in K.lengths(ask)] == want


def test_a_deck_that_is_longer_than_asked_is_still_told(tmp_path):
    from pptx import Presentation
    p = Presentation()
    for _ in range(14):
        p.slides.add_slide(p.slide_layouts[6])
    p.save(tmp_path / "Market.pptx")
    said = K.too_long(tmp_path / "Market.pptx", "Make a deck: 10 slides, each with a title and three bullets")
    assert said and said["message"].startswith("Market.pptx has 14 slides and the request asks for 10 slides")
