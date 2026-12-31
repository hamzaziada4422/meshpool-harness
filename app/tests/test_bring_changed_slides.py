"""What somebody changed in the deck between two calls of add_slides (review round 5): it is in the PDF too, down to one letter, and a slide
that is made again doesn't lose it without a word."""
from __future__ import annotations

import pytest
from pptx import Presentation
from pptx.util import Pt

from meshpool_harness import deck_add as DA
from meshpool_harness import pdfium_lock as PL
from meshpool_harness.agent import office_mcp_server as O

pytestmark = pytest.mark.skipif(not O._soffice(), reason="needs LibreOffice")
A = {"title": "FX is stable", "body": ["48 to 50"]}
B = {"title": "Gas is dear", "body": ["Up by a third"]}
CHART = {"title": "Need is covered", "chart": {"kind": "column", "categories": ["Need", "Bank"], "series": {"EGP m": [120, 150.5]}}}
FULL = ["The new roof of the Warehouse is planned for March and the board has agreed to it", "Lenders confirm the waiver before the end of the quarter in writing",
        "The rent of the second site stays as it was signed in the year before", "All other works wait until the test of the covenant has been passed",
        "The bank has the accounts of the group and of each of its companies", "Nothing else is asked of the owners before the summer of this year"]


@pytest.fixture
def proj(tmp_path, monkeypatch):
    from reportlab.pdfgen import canvas
    monkeypatch.setattr(O._CALL, "project", str(tmp_path), raising=False)
    monkeypatch.setattr(O._CALL, "asked", "FX 48 to 50. Need 120, bank 150.5", raising=False)
    monkeypatch.setattr(O, "_READY", {})
    c = canvas.Canvas(str(tmp_path / "deck.pdf"), pagesize=(960, 540))
    for i in range(1, 6):
        c.setFont("Helvetica-Bold", 28)
        c.drawString(50, 470, f"Page {'abcde'[i - 1]} says one more thing")
        c.setFont("Helvetica", 18)
        for k, line in enumerate(FULL if i == 2 else ["Warehouse roof is planned", f"Power fell in part {'abcde'[i - 1]}"]):
            c.drawString(50, 390 - 40 * k, line)
        c.setFont("Helvetica", 10)
        c.drawString(880, 20, str(i))
        c.showPage()
    c.save()
    return tmp_path


def _add(*new, name="deck.pptx", fails=False):
    O._PUT_IN.clear()
    said, failed = O.add_slides(name, "a slide", new=list(new))
    assert failed is fails, said
    return said


def _edit(proj, n, was, now):
    """As a person does it in another program: the words of one line, the file saved."""
    prs = Presentation(str(proj / "deck.pptx"))
    hits = [r for s in prs.slides[n - 1].shapes if s.has_text_frame for p in s.text_frame.paragraphs for r in p.runs if was in r.text]
    assert hits, was
    hits[0].text = hits[0].text.replace(was, now)
    prs.save(str(proj / "deck.pptx"))


def _box(proj, n, text):
    prs = Presentation(str(proj / "deck.pptx"))
    prs.slides[n - 1].shapes.add_textbox(Pt(60), Pt(420), Pt(400), Pt(30)).text_frame.text = text
    prs.save(str(proj / "deck.pptx"))


def _pdf(p) -> list:
    with PL.document(p) as doc:
        return [" ".join(doc[i].get_textpage().get_text_range().split()) for i in range(len(doc))]


def _words(proj, n) -> str:
    return " ".join(DA._texts(Presentation(str(proj / "deck.pptx")).slides[n - 1]))


# ---------------------------------------------------------------- the PDF says what the deck says
@pytest.mark.parametrize("n, was, now", [(1, "Warehouse roof", "Warehouse B roof"), (1, "is planned", "is not planned"), (2, "agreed to it", "agreed on it"),
                                         (2, "Lenders confirm", "Lenders can confirm"), (1, "roof", "roofs")])
@pytest.mark.parametrize("by_tool", [True, False])
def test_a_small_correction_is_in_the_pdf_after_the_next_call(proj, n, was, now, by_tool):
    """'is planned' was corrected to 'is not planned' in the deck, and the PDF 'is the same' with the old words."""
    _add({**A, "after": 4}, {**B, "after": 4}, name="deck.pdf")
    if by_tool:
        assert not O.edit_office_file("deck.pptx", [{"op": "replace_text", "find": was, "replace": now, "slide": n}])[1]
    else:
        _edit(proj, n, was, now)
    said = _add({"slide": 6, "after": 4})
    pages = _pdf(proj / "deck (updated).pdf")
    assert now in _words(proj, n) and now in pages[n - 1], pages[n - 1]
    assert f"look different: {n}" in said, said
    said = _add({"slide": 6, "after": 4})
    assert "drawn again" not in said or f"look different: {n}" not in said, "the PDF has it now"


def test_a_correction_before_the_first_new_slide_and_one_on_an_added_slide(proj):
    assert not O.convert_document("deck.pdf", "pptx")[1]
    _edit(proj, 1, "is planned", "is not planned")
    _add({**A, "after": 4}, {**CHART, "after": 5})
    assert "is not planned" in _pdf(proj / "deck (updated).pdf")[0]
    _edit(proj, 5, "48 to 50", "48 to 50 a")
    _add({**B, "after": 0})
    pages = _pdf(proj / "deck (updated).pdf")
    assert "48 to 50 a" in pages[5] and "is not planned" in pages[1]


def test_a_correction_taken_back_after_the_pdf_was_made_again(proj):
    _add({**A, "after": 4}, name="deck.pdf")
    _edit(proj, 1, "Warehouse roof", "Warehouse B roof")
    assert not O.convert_document("deck.pptx", "pdf")[1]
    assert "Warehouse B roof" in _pdf(proj / "deck (updated).pdf")[0]
    _edit(proj, 1, "Warehouse B roof", "Warehouse roof")
    _add({**B, "after": 5})
    assert "Warehouse roof" in _pdf(proj / "deck (updated).pdf")[0]


def test_pages_nobody_changed_stay_the_persons_own(proj):
    """Also after the file was saved by another program."""
    _add({**A, "after": 5}, name="deck.pdf")
    Presentation(str(proj / "deck.pptx")).save(str(proj / "deck.pptx"))
    assert "drawn again" not in _add({**B, "after": 6})
    assert DA.as_in_the_pdf(proj / "deck.pptx") == {1, 2, 3, 4, 5}


# ---------------------------------------------------------------- what somebody put on a slide made here
def test_a_sentence_of_the_person_is_not_lost_when_the_slide_is_made_again(proj):
    _add({**A, "after": 2}, name="deck.pdf")
    _box(proj, 3, "MY OWN SENTENCE")
    before = (proj / "deck.pptx").read_bytes()
    said = _add({**A, "title": "FX moved little", "slide": 3}, fails=True)
    assert '"MY OWN SENTENCE"' in said and '"drop": true' in said and "48 to 50" not in said and "FX is stable" not in said, said
    assert (proj / "deck.pptx").read_bytes() == before
    _add({"slide": 3, "after": 4})                       # moved, and the page number with it: it is still theirs
    assert "MY OWN SENTENCE" in _words(proj, 4)
    assert "MY OWN SENTENCE" in _add({**A, "title": "FX moved little", "slide": 4}, fails=True)
    _add({**A, "title": "FX moved little", "slide": 4, "body": ["48 to 50", "My own sentence"]})      # kept by the new content
    assert "My own sentence" in _words(proj, 4) and "My own sentence" in _pdf(proj / "deck (updated).pdf")[3]
    _box(proj, 4, "Another one")
    said = _add({**A, "slide": 4, "drop": True})
    assert 'Gone from slide 4, so name it to the user: "My own sentence"; "Another one"' in said, said


def test_a_changed_figure_and_a_picture_on_a_made_slide_are_not_lost(proj):
    from PIL import Image
    _add({**A, "after": 2}, {**CHART, "after": 2}, name="deck.pdf")
    _edit(proj, 3, "48 to 50", "48 to 51")
    assert '"48 to 51"' in _add({**A, "title": "FX moved little", "slide": 3}, fails=True)
    Image.new("RGB", (40, 40), "red").save(proj / "own.png")
    prs = Presentation(str(proj / "deck.pptx"))
    prs.slides[3].shapes.add_picture(str(proj / "own.png"), Pt(700), Pt(100))
    prs.save(str(proj / "deck.pptx"))
    said = _add({**CHART, "title": "The need is covered", "slide": 4}, fails=True)
    assert "1 picture or shape without words" in said and "150.5" not in said, said


def test_a_slide_nobody_changed_is_made_again_without_a_question(proj):
    """Right cases: other slides came before it, so its page number changed; it was saved by another program; it has a chart or a table."""
    table = {"title": "Two banks", "table": [["Bank", "EGP m"], ["A", "120"], ["B", "150.5"]]}
    _add({**A, "after": 5}, {**CHART, "after": 5}, {**table, "after": 5}, name="deck.pdf")
    _add({**B, "after": 0})
    assert not O.edit_office_file("deck.pptx", [{"op": "move_slide", "slide": 7, "to": 3}])[1]
    Presentation(str(proj / "deck.pptx")).save(str(proj / "deck.pptx"))
    at = {t: i for i, (t, _) in enumerate(DA.listing(proj / "deck.pptx"), 1)}
    for one in (A, CHART, table):
        said = _add({"title": one["title"] + " now", "body": ["Only one line"], "slide": at[one["title"]]})
        assert "Gone from" not in said, said


NOTE = "Say this out loud: the waiver is not signed yet"


def _notes(proj) -> list:
    return [s.notes_slide.notes_text_frame.text if s.has_notes_slide and s.notes_slide.notes_text_frame is not None else "" for s in Presentation(str(proj / "deck.pptx")).slides]


@pytest.mark.parametrize("box, more", [(False, {}), (True, {"body": ["48 to 50", "My own words"]}), (True, {"drop": True}), (False, {"notes": "From the new content"}),
                                       (False, {"after": 1})])
def test_speaker_notes_stay_when_the_slide_is_made_again(proj, box, more):
    """They were lost, and the answer said that the slide has the new content and the others are as they were."""
    _add({**A, "after": 2}, {**B, "after": 4}, name="deck.pdf")
    prs = Presentation(str(proj / "deck.pptx"))
    prs.slides[0].notes_slide.notes_text_frame.text = "Notes of page one"
    frame = prs.slides[2].notes_slide.notes_text_frame
    frame.text = NOTE + "\nSecond line"
    frame.paragraphs[0].runs[0].font.bold = True
    prs.save(str(proj / "deck.pptx"))
    if box:
        _box(proj, 3, "My own words")
        assert "My own words" in _add({"slide": 3, **A, "title": "FX moved little"}, fails=True)
        assert _notes(proj)[2].startswith(NOTE)
    at = 2 if "after" in more else 3
    for title in ("FX moved little", "FX hardly moved"):      # twice: the notes also stay the second time
        _add({"slide": at if title != "FX moved little" else 3, **A, "title": title, **more})
        got = _notes(proj)
        assert got.pop(at - 1) == NOTE + "\nSecond line", got
        assert got == ["Notes of page one", "", "", "", "", ""], got
        slide = Presentation(str(proj / "deck.pptx")).slides[at - 1]
        assert title in DA._texts(slide)
        assert slide.notes_slide.notes_text_frame.paragraphs[0].runs[0].font.bold
        assert [r.target_part for r in slide.notes_slide.part.rels.values() if r.reltype.endswith("/slide")] == [slide.part]


def test_a_slide_without_notes_is_made_again_without_a_question_about_them(proj):
    _add({**A, "after": 2}, name="deck.pdf")
    said = _add({"slide": 3, **A, "title": "FX moved little"})
    assert "speaker" not in said and "Rebuilt slide 3" in said and not any(_notes(proj))
