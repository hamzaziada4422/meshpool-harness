"""The length a person gives a file, told from what each room, photo or job gets in it. Round 14 of the hunt."""
import pytest

from engines.review import asks as K

QUIET = ["a word photo report of the 5 pictures, two on a page with what you see under each", "four photos on a page please", "a report with a page for each room",
         "write the offer with a page break before the prices", "make the contract as word and put a page number at the bottom", "the snag list as a word file, a page per room",
         "start each house on a page of its own", "a page of photos at the end", "one page for each job", "the snag list, one page per room", "a report with one page for each room",
         "the photos, two on one page", "4 on one page, with captions", "start each house on one page of its own", "add one page with the photos",
         "check every single page for typos", "it can be more than one page", "a report on the five rooms, one page each", "التقرير، صفحة واحدة لكل غرفة"]
WHOLE = ["a one page summary", "keep it on one page", "write a one-page memo", "a one page pdf of it", "one pager on the delay", "max one page", "the letter must fit on one page",
         "ملخص في صفحة واحدة", "a report of one page", "five letters to the clients, one page each", "a one page letter for each client", "make this one page", "cut it to 1 page",
         "no more than one page", "the plan as a pdf, one page", "Fit it on a single page.", "compare the 3 suppliers on one page", "one page per letter", "1-page brief",
         "one page max, for each of the partners to read", "make sure each section is short and keep it on one page", "a single-page summary of the 2026 results"]


@pytest.mark.parametrize("ask, whole", [*((x, False) for x in QUIET), *((x, True) for x in WHOLE)])
def test_one_page_is_the_length_of_the_file_or_of_a_part_of_it(tmp_path, monkeypatch, ask, whole):
    from engines.forge import common
    from meshpool_harness.agent import office_mcp_server as O
    from meshpool_harness.ui import previews
    monkeypatch.setattr(O._CALL, "asked", ask, raising=False)
    monkeypatch.setattr(common, "soffice_convert", lambda *a, **k: tmp_path / "x.pdf")
    monkeypatch.setattr(previews, "_pdf_pages", lambda p: 4)
    assert bool(O._one_page_note(tmp_path / "Snag list.docx")) is whole
    assert whole or not K.lengths(ask)                     # nor do the other checks take it for a length


@pytest.mark.parametrize("ask, want", [
    ("a one page pdf of it", [("pdf", 1)]), ("the plan as a pdf, one page", [("pdf", 1)]), ("a two page pdf of the report", [("document", 2)]),
    ("summarise the 12 page pdf", []), ("the attached 40-page pdf", []), ("2 pages per memo", [("document", 2)]), ("a deck with 3 slides per company", []),
    ("a report, two pages per site", []), ("5 memos, 2 pages each", [("document", 2)])])
def test_what_a_length_is_said_of(ask, want):
    assert [(a.kind, a.n) for a in K.lengths(ask)] == want
