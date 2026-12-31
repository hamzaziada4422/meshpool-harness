"""A new slide in a PDF deck: whose deck it goes into, files whose ending says something else, and the names of what is saved."""
from __future__ import annotations

import shutil

import pytest

from meshpool_harness import deck_add as DA
from meshpool_harness import office_runtime
from meshpool_harness.agent import office_mcp_server as O
from tests import bring_files as BF

needs_office = pytest.mark.skipif(not office_runtime.find_soffice(), reason="needs LibreOffice")
A = {"after": 2, "title": "Two plans cover most customers", "body": ["Basic is for one branch", "Pro adds stock and reports"]}
B = {"after": 4, "title": "Hiring slows in the second half", "body": ["12 people join by June", "4 more by December"]}


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(O._CALL, "project", str(tmp_path), raising=False)
    monkeypatch.setattr(O._CALL, "asked", "add a slide", raising=False)
    monkeypatch.setattr(O._CALL, "chat", "one", raising=False)
    monkeypatch.setattr(O, "_engine", lambda *a, **k: pytest.fail("the slides engine was asked"))
    O._TOLD_SAME.clear()
    BF.deck(tmp_path / "Board.pdf")
    return tmp_path


def _titles(p):
    return " | ".join(t for t, _ in DA.listing(p))


@needs_office
def test_another_chat_starts_from_the_pdf_and_the_same_chat_goes_on(proj, monkeypatch):
    """The second chat got the first one's slide in its deck, and nobody there had asked for it."""
    assert not O.add_slides("Board.pdf", "x", new=[A])[1]
    first = (proj / "Board.pptx").read_bytes()
    monkeypatch.setattr(O._CALL, "chat", "two", raising=False)
    said, failed = O.add_slides("Board.pdf", "x", new=[B])
    assert not failed and (proj / "Board.pptx").read_bytes() == first, said
    other = next(p for p in proj.glob("Board*.pptx") if p.name != "Board.pptx")
    assert B["title"] in _titles(other) and A["title"] not in _titles(other)
    monkeypatch.setattr(O._CALL, "chat", "one", raising=False)
    said, failed = O.add_slides("Board.pdf", "x", new=[B])
    assert not failed and A["title"] in _titles(proj / "Board.pptx") and B["title"] in _titles(proj / "Board.pptx"), said
    assert len(list(proj.glob("*.pptx"))) == 2


@needs_office
def test_a_deck_the_person_names_is_used_whichever_chat_made_it(proj, monkeypatch):
    O.add_slides("Board.pdf", "x", new=[A])
    monkeypatch.setattr(O._CALL, "chat", "two", raising=False)
    said, failed = O.add_slides("Board.pptx", "x", new=[B])
    assert not failed and A["title"] in _titles(proj / "Board.pptx") and B["title"] in _titles(proj / "Board.pptx"), said


@needs_office
def test_a_slide_after_a_conversion_goes_into_the_converted_deck(proj):
    """The converted deck was not known as made from the PDF: the slides engine built a page in a look of its own for it."""
    assert not O.convert_document("Board.pdf", "pptx")[1]
    assert DA.origin(proj / "Board.pptx")[0] == DA.sha_of(proj / "Board.pdf")
    assert O.convert_document("Board.pdf", "pptx")[1] is False and len(list(proj.glob("*.pptx"))) == 1, "the same conversion replaces its own file"
    for name, new in (("Board.pptx", A), ("Board.pdf", B)):
        said, failed = O.add_slides(name, "x", new=[new])
        assert not failed and new["title"] in _titles(proj / "Board.pptx"), said
    assert A["title"] in _titles(proj / "Board.pptx") and len(list(proj.glob("*.pptx"))) == 1


@needs_office
def test_a_pdf_named_pptx_gets_the_slide_and_stays_as_it_is(proj):
    shutil.move(proj / "Board.pdf", proj / "deck.pptx")
    was = (proj / "deck.pptx").read_bytes()
    said, failed = O.add_slides("deck.pptx", "x")
    assert not failed and "Nothing is added yet" in said and "PackageNotFound" not in said
    said, failed = O.add_slides("deck.pptx", "x", new=[A])
    assert not failed and "Added 1 slide" in said and (proj / "deck.pptx").read_bytes() == was, said
    made = [p for p in proj.glob("*.pptx") if p.name != "deck.pptx"]
    assert len(made) == 1 and A["title"] in _titles(made[0])


@pytest.mark.parametrize("tool", ["add_slides", "revise_slides"])
def test_a_powerpoint_file_named_pdf_is_called_what_it_is(proj, tool):
    BF.look_deck(proj / "x.pptx", "light")
    shutil.move(proj / "x.pptx", proj / "deck.pdf")
    said = str((O.add_slides("deck.pdf", "x", new=[A]) if tool == "add_slides" else O.revise_slides("deck.pdf", "x", [1]))[0])
    assert "deck.pdf is really a PowerPoint file" in said and "deck.pptx" in said and "is a PDF" not in said


def test_only_the_home_folder_is_written_with_a_tilde(proj):
    from pathlib import Path
    for name in ("~$budget 2026.xlsx", "~budget.xlsx", "~nobody/x.xlsx"):
        assert O._resolve(name) == proj / name
    assert O._resolve("~/x.xlsx") == Path.home() / "x.xlsx" and O._resolve("~") == Path.home()
    assert "File not found" in str(O.convert_document("~$budget 2026.xlsx", "pdf"))


@pytest.mark.parametrize("name, copy", [("Lease (1).pdf", "Lease (1) (updated).pdf"), ("Lease v2.pdf", "Lease v2 (updated).pdf"),
                                        ("Lease (updated).pdf", None), ("Lease.pdf", "Lease (updated).pdf")])
def test_the_copy_with_a_page_keeps_the_version_in_its_name(proj, monkeypatch, name, copy):
    monkeypatch.setattr(O._CALL, "asked", "add a page on parking to the lease", raising=False)
    BF.contract(proj / name)
    said, failed = O.make_pdf("# Parking\n\nTwo places are included.", insert_into=name)
    if "call" in str(said) and failed:
        said, failed = O.make_pdf("# Parking\n\nTwo places are included.", insert_into=name)
    assert not failed, said
    new = [p.name for p in proj.glob("Lease*.pdf") if p.name != name]
    assert (new == [copy]) if copy else (len(new) == 1 and "(updated) (updated)" not in new[0]), new


# ---------------------------------------------------------------- the look, on decks as a bank and a plant make them
def _made(p, slides, W, H, frame):
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt

    from meshpool_harness import pdf_deck
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(W), Inches(H)

    def write(s, x, y, text, pt, ink, font="Liberation Sans", w=6.0):
        f = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(0.4)).text_frame
        f.word_wrap = True
        for i, line in enumerate(text if isinstance(text, list) else [text]):
            r = (f.paragraphs[0] if not i else f.add_paragraph()).add_run()
            r.text, r.font.size, r.font.name, r.font.color.rgb = line, Pt(pt), font, RGBColor.from_string(ink)

    def bar(s, x, y, w, h, c):
        b = s.shapes.add_shape(1, Inches(x), Inches(y), Inches(w), Inches(h))
        b.fill.solid()
        b.fill.fore_color.rgb = RGBColor.from_string(c)
        b.line.fill.background()
    for n, slide in enumerate(slides, 1):
        frame(prs.slides.add_slide(prs.slide_layouts[6]), n, slide, write, bar)
    prs.save(p.with_suffix(".src.pptx"))
    shutil.move(str(pdf_deck._office(p.with_suffix(".src.pptx"), "pdf")), str(p))
    p.with_suffix(".src.pptx").unlink()


def _bank(p):
    """A line under each title, bullets of 15 pt, tables of 11 pt and a page of small print."""
    def one(s, n, slide, write, bar):
        title, under, bullets, small = slide
        write(s, 0.5, 0.3, title, 24, "0B2545", w=12)
        write(s, 0.5, 1.05, under, 13, "5B6670")
        write(s, 0.5, 7.03, "Strictly private and confidential", 9, "5B6670")
        write(s, 8.3, 1.8, bullets, 15, "222222", w=4.5) if bullets else None
        for i in range(4 if small == "table" else 0):
            for j, c in enumerate(("Alpha Foods", "Strategic buyer", "2,800 to 2,950")):
                write(s, 0.5 + 2.4 * j, 1.8 + 0.4 * i, c, 11, "222222", w=2.3)
        write(s, 0.5, 1.7, small, 11, "5B6670", w=12.3) if small not in ("", "table") else None
    _made(p, [("Falcon trades at a discount", "EV/EBITDA, next year", ["\u2022  Discount of 25% to the peer median", "\u2022  Growth of 20% against 11%", "\u2022  Free float is only 18%"], "table"),
              ("Two buyers can pay for synergies", "Assessment of bidders", ["\u2022  Alpha has the most to gain"], "table"),
              ("Revenue has doubled since 2022", "EGP m", [], "table"),
              ("Important notice", "Disclaimer", [], "This document was prepared by the adviser for the board only and must not be passed on. " * 9)], 13.333, 7.5, one)


def _plant(p):
    """A band with a white title, page numbers top right in a font of their own, 18 pt serif text, small notes at the foot."""
    def one(s, n, slide, write, bar):
        title, lines, note = slide
        bar(s, 0, 0, 10, 1, "2E6B3A")
        write(s, 0.4, 0.22, title, 22, "FFFFFF", "Liberation Serif", 8)
        write(s, 9.1, 0.3, str(n), 12, "FFFFFF", w=0.6)
        write(s, 0.6, 1.8, lines, 18, "222222", "Liberation Serif", 8) if lines else bar(s, 1, 2, 5, 3, "E07A2F")
        write(s, 0.4, 6.2, note, 11, "5B6670", w=9) if note else None
    _made(p, [("Plant review", ["Monthly operations meeting"], ""), ("Output rose while downtime fell", [], "Data from the plant system, December not final"),
              ("Energy cost is the open issue", [], "Data from the plant system, December not final"),
              ("Actions for January", ["1. Replace the burner of kiln two", "2. Renegotiate the gas contract"], "")], 10, 7.5, one)


@needs_office
def test_new_text_has_the_size_of_the_decks_text_and_starts_where_it_starts(proj):
    from pptx import Presentation
    _bank(proj / "bank.pdf")
    said, failed = O.add_slides("bank.pdf", "x", new=[{**A, "after": 3}])
    assert not failed and 'like "EV/EBITDA, next year"' in said, said
    said, failed = O.add_slides("bank.pdf", "x", new=[{**A, "slide": 4, "after": None, "subtitle": "EGP a month"}])
    assert not failed and "short line under the title" not in said, said
    things = [t for t in DA._things(list(Presentation(str(proj / "bank.pptx")).slides)[3]) if t.kind == "text"]
    text, under = next(t for t in things if A["body"][0] in t.text), next(t for t in things if t.text == "EGP a month")
    assert text.pt == 15 and under.pt == 13 and under.ink == "5B6670" and under.box[3] < text.box[1]
    assert 1.6 * 72 < text.box[1] < 2 * 72, "the others start at 1.8 inches, not right under the title"


@needs_office
def test_a_note_at_the_foot_is_not_the_decks_text(proj):
    from pptx import Presentation
    _plant(proj / "plant.pdf")
    said, failed = O.add_slides("plant.pdf", "x", new=[{**A, "after": 3, "subtitle": "Gas"}])
    assert not failed and "short line under" not in said, said
    new = next(t for t in DA._things(list(Presentation(str(proj / "plant.pptx")).slides)[3]) if A["body"][0] in t.text)
    assert new.pt == 18 and "Serif" in new.font or "Times" in new.font
    assert new.text.startswith("Gas"), "a line under the title in a deck without one is part of the text"


@needs_office
def test_a_page_number_is_a_digit_and_not_an_empty_box(proj):
    """PDFium says "LiberationSans" for a font that holds only 1, 2, 3 and 4: the 5 written with it was an empty box."""
    import numpy as np

    from meshpool_harness import pdfium_lock as PL
    _plant(proj / "plant.pdf")
    O.add_slides("plant.pdf", "x", new=[{**A, "after": 3}])

    def number(pdf, i):
        with PL.document(pdf) as d:
            im = PL.page_array(d[i], scale=4).astype(int)
        return (np.abs(im[80:180, 2620:2720] - im[4, 4]).max(2) > 120)
    five = number(proj / "plant (updated).pdf", 4)
    from meshpool_harness import pdf_deck
    with PL.document(pdf_deck._office(proj / "plant.pptx", "pdf")) as d:
        real = np.abs(PL.page_array(d[4], scale=4).astype(int)[80:180, 2620:2720] - PL.page_array(d[4], scale=4).astype(int)[4, 4]).max(2) > 120
    assert five.sum() > 50 and (five ^ real).sum() < 0.35 * real.sum()


# ---------------------------------------------------------------- what the check at the end of the turn says of the person's own pages
@needs_office
def test_their_own_pages_are_not_told_as_faults_and_a_changed_one_is_looked_at(proj):
    """The person was told that words were printed over others on a page of their own, and that nobody could look at the deck."""
    from engines.forge.validate_pptx import validate
    from pptx import Presentation
    from pptx.util import Pt

    from meshpool_harness import office_finish as OF

    def crossed(s, n, slide, write, bar):
        write(s, 0.5, 0.3, slide, 24, "0B2545")
        write(s, 1, 2, "Revenue of the year 2026", 14, "222222")
        write(s, 1.1, 2.05, "Costs of the year 2026", 14, "222222")
        write(s, 0.5, 7, str(n), 9, "222222")
    _made(proj / "own.pdf", ["Revenue grew", "Costs fell", "Cash is up"], 13.333, 7.5, crossed)
    assert not O.add_slides("own.pdf", "x", new=[{**A, "after": 1}])[1]
    deck = proj / "own.pptx"
    assert DA.as_in_the_pdf(deck) == {1, 3, 4}

    def faults():
        return {f.get("slide") for f in validate(str(deck), render=True, any_maker=True)["failures"] if f.get("status") == "fail" and f["rule"] == "P1"}
    assert faults() == set()
    assert OF.answer_note(OF.review(proj, 0, True, request="add a slide")) == ""
    prs = Presentation(str(deck))
    box = prs.slides[2].shapes.add_textbox(Pt(80), Pt(150), Pt(300), Pt(30))
    box.text_frame.text = "Put here by the model"
    prs.save(str(deck))
    assert DA.as_in_the_pdf(deck) == {1, 4} and faults() == {3}
    assert not O.add_slides("own.pptx", "x", new=[{**B, "after": 4}])[1]
    assert DA.as_in_the_pdf(deck) == {1, 4} and 3 in faults(), "another new slide does not make the changed page the person's again"


@pytest.mark.parametrize("message, wanted, never", [
    ("Slide 3: a line runs through or under a label: '420' sits on a line.", "hard to read", "could not look"),
    ("Slide 3: text hardly stands out from what is behind it", "hard to read", "could not look"),
    ("Slide 3: text renders off the slide: 'x'", "runs past its box", "could not look"),
    ("Not checked: LibreOffice could not draw the slides", "could not look", "hard to read")])
def test_could_not_look_is_said_only_when_nobody_looked(message, wanted, never):
    from meshpool_harness.filereply import problems
    said = problems({"files": [{"file": "d.pptx", "fails": [{"rule": "P1", "message": message}]}]})
    assert wanted in said and never not in said
