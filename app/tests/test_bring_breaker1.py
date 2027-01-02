"""Cases the scenario table did not have (review round 1): two awkward conditions at once, and right files that must raise nothing."""
from __future__ import annotations

import shutil

import pytest

from meshpool_harness import docread
from meshpool_harness.agent import office_mcp_server as O
from meshpool_harness.agent import toolset as TS
from tests import bring_files as BF

LABEL = "\n\nAttached files (in this chat's folder): "
NEW = {"after": 2, "title": "Two plans cover most customers", "body": ["Basic is for one branch", "Pro adds stock and reports"]}
ROWS = [["Item", "2025"], ["Rent", 11], ["Old", 999], ["Power", 20]]


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    root = tmp_path / "work"
    root.mkdir()
    monkeypatch.setattr(O._CALL, "project", str(root), raising=False)
    monkeypatch.setattr(O._CALL, "asked", "", raising=False)
    O._PUT_IN.clear()
    O._TOLD_SAME.clear()
    return root


def _totals(p, sheets, values, look=None) -> list[str]:
    def hide(wb):
        wb["S"].row_dimensions[3].hidden = True
        if look:
            look(wb)
    BF._save(p, sheets, hide)
    BF.calculated(p, values)
    return [x for x in str(docread.extract(p)).splitlines() if x.startswith("[Note: the total")]


# ---------------------------------------------------------------- totals and hidden rows
@pytest.mark.parametrize("last, value", [("=SUM(B2:B4)-SUM(B3:B3)", 31), ("=SUM(B2:B4)-SUM(B3)", 31)])
def test_a_total_that_takes_the_hidden_row_out_with_a_sum_is_right(proj, last, value):
    assert _totals(proj / "t.xlsx", {"S": [*ROWS, ["Total", last]]}, {(1, "B5"): value}) == []


def test_a_check_row_that_is_zero_is_not_a_total_with_999_in_it(proj):
    said = _totals(proj / "t.xlsx", {"S": [*ROWS, ["Total", "=SUM(B2:B4)"], ["Check", "=B5-SUM(B2:B4)"]]}, {(1, "B5"): 1030, (1, "B6"): 0})
    assert len(said) == 1 and "B5" in said[0] and "B6" not in said[0], said


def test_a_total_over_a_named_range_with_a_hidden_row_is_named(proj):
    from openpyxl.workbook.defined_name import DefinedName
    said = _totals(proj / "t.xlsx", {"S": [*ROWS, ["Total", "=SUM(Costs)"]]}, {(1, "B5"): 1030},
                   lambda wb: wb.defined_names.__setitem__("Costs", DefinedName("Costs", attr_text="S!$B$2:$B$4")))
    assert any("B5" in x and "999" in x for x in said), said


# ---------------------------------------------------------------- CSV
def test_a_closed_quote_over_700_lines_is_one_cell(proj):
    """A ticket or a mail thread exported to CSV. The quote is closed, and the starting version read it right."""
    (proj / "tickets.csv").write_text('id,note,state\n1,"' + "\n".join(f"line {i}" for i in range(700)) + '",open\n2,short,closed\n')
    text = str(docread.extract(proj / "tickets.csv"))
    assert "3 rows x 3 columns" in text and "never closed" not in text, text[:300]


# ---------------------------------------------------------------- "add a slide" and a deck whose ending is wrong
def test_a_pdf_deck_named_pptx_takes_a_new_slide_or_says_what_it_is(proj):
    BF.look_pdf(proj / "light.pdf", "light")
    shutil.move(proj / "light.pdf", proj / "deck.pptx")
    for new in (None, [NEW]):
        said, _ = O.add_slides("deck.pptx", "a slide about pricing", new=new)
        assert "PackageNotFoundError" not in said and str(proj / "deck.pptx") not in said.replace(f"Saved: {proj / 'deck.pptx'}", ""), said


def test_a_powerpoint_file_named_pdf_is_called_what_it_is(proj):
    BF.look_deck(proj / "deck.pptx", "light")
    shutil.move(proj / "deck.pptx", proj / "deck.pdf")
    said, _ = O.add_slides("deck.pdf", "a slide about pricing", new=[NEW])
    assert "PowerPoint" in said or "Added 1 slide" in said, said


def test_a_slide_the_person_changed_by_hand_is_changed_in_the_next_pdf_too(proj):
    """The old pages of the PDF are the person's own, but not one whose slide they edited between two requests."""
    from pptx import Presentation

    from meshpool_harness import pdfium_lock as PL
    BF.look_pdf(proj / "d.pdf", "light")
    O.add_slides("d.pdf", "x", new=[NEW])
    prs = Presentation(proj / "d.pptx")
    title = next(s for s in prs.slides[3].shapes if s.has_text_frame and "Costs grew" in s.text_frame.text)
    runs = title.text_frame.paragraphs[0].runs
    runs[0].text = "Costs fell in 2025"
    for r in runs[1:]:
        r.text = ""
    prs.save(proj / "d.pptx")
    said, failed = O.add_slides("d.pptx", "x", new=[dict(NEW, after=5, title="A second new one")])
    assert not failed, said
    with PL.document(proj / "d (updated).pdf") as doc:
        tp = doc[3].get_textpage()
        text = tp.get_text_bounded()
        tp.close()
    assert "Costs fell in 2025" in text and "Costs grew" not in text


# ---------------------------------------------------------------- "add a page" and two versions of one file
@pytest.mark.parametrize("order", [("v1", "v2"), ("v2", "v1")])
def test_the_copy_with_the_new_page_says_which_version_it_came_from(proj, order):
    for i, v in enumerate(("v1", "v2")):
        BF.contract(proj / f"Contract {v}.pdf", 3 + i)
    for v in order:
        O._CALL.asked = f"add a page about prices to Contract {v}.pdf"
        said, failed = O.make_pdf("## Prices\n\nThe Buyer pays EGP 900.\n", insert_into=f"Contract {v}.pdf", after=2)
        assert not failed, said
        made = said.splitlines()[0].rsplit("/", 1)[-1]
        assert v in made and {"v1": "v2", "v2": "v1"}[v] not in made, f"made from Contract {v}.pdf: {made}"


# ---------------------------------------------------------------- the words
@pytest.mark.parametrize("file", ["deck.pdf", "deck.pptx"])
@pytest.mark.parametrize("ask", ["Is it possible to add a slide on pricing?", "There should be a slide on pricing", "Add a slide 4 about pricing",
                                 "slide on pricing please", "زود شريحة ٧ عن الأسعار"])
def test_more_ways_to_ask_for_a_new_slide(ask, file):
    assert "deck add" in TS.kinds(ask + LABEL + file)


@pytest.mark.parametrize("ask", ["I need three slides deleted", "I want two slides merged into one", "Can we have two slides swapped?",
                                 "Include the slides in the email"])
def test_these_ask_for_no_new_slide(ask):
    from meshpool_harness import office_intent as OI
    assert not OI.new_slides(ask) and "deck edit" in TS.kinds(ask + LABEL + "deck.pdf")
