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


# ---------------------------------------------------------------- what somebody tied to a slide made here
P = 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
P188 = 'xmlns:p188="http://schemas.microsoft.com/office/powerpoint/2018/8/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
MS = "http://schemas.microsoft.com/office/2018/10/relationships/"
OOX = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
F = {**A, "title": "FX moved little"}


def _part(at, name, kind, rel, xml):
    from pptx.opc.package import Part
    from pptx.opc.packuri import PackURI
    at.relate_to(Part(PackURI(name), kind, at.package, ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' + xml).encode()), rel)


def _old_comment(prs, s):
    kind = "application/vnd.openxmlformats-officedocument.presentationml."
    _part(prs.part, "/ppt/commentAuthors.xml", kind + "commentAuthors+xml", OOX + "commentAuthors",
          f'<p:cmAuthorLst {P}><p:cmAuthor id="0" name="Reviewer" initials="R" lastIdx="1" clrIdx="0"/></p:cmAuthorLst>')
    _part(s.part, "/ppt/comments/comment1.xml", kind + "comments+xml", OOX + "comments", f'<p:cmLst {P}><p:cm authorId="0" dt="2026-12-30T10:00:00.000" idx="1">'
          '<p:pos x="10" y="10"/><p:text>Check this first</p:text></p:cm></p:cmLst>')


def _new_comment(prs, s, more=""):
    """As [MS-PPTX] 2.6 describes it: authors.xml and modernComment_*.xml, an answer inside the comment."""
    who = "{11111111-2222-4333-8444-555555555555}"
    _part(prs.part, "/ppt/authors.xml", "application/vnd.ms-powerpoint.authors+xml", MS + "authors",
          f'<p188:authorLst {P188}><p188:author id="{who}" name="Reviewer" initials="R" userId="reviewer" providerId="None"/></p188:authorLst>')
    said = '<p188:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US"/><a:t>Check this first</a:t></a:r></a:p></p188:txBody>'
    one = (f'<p188:cm id="{{%s}}" authorId="{who}" created="2026-12-30T10:00:00.000"><p188:pos x="10" y="10"/><p188:replyLst><p188:reply id="{{%s}}" authorId="{who}" '
           f'created="2026-12-30T11:00:00.000">{said}</p188:reply></p188:replyLst>{said}</p188:cm>')
    ids = [("A1111111-2222-4333-8444-555555555555", "B1111111-2222-4333-8444-555555555555"), ("C1111111-2222-4333-8444-555555555555", "D1111111-2222-4333-8444-555555555555")]
    _part(s.part, "/ppt/comments/modernComment_101_0.xml", "application/vnd.ms-powerpoint.comments+xml", MS + "comments",
          f'<p188:cmLst {P188}>{"".join(one % i for i in ids[:2 if more else 1])}</p188:cmLst>')


def _xml(s, xml):
    from lxml import etree
    s._element.append(etree.fromstring(xml))


def _word_link(prs, s):
    next(r for x in s.shapes if x.has_text_frame for p in x.text_frame.paragraphs for r in p.runs if "48 to 50" in r.text).hyperlink.address = "https://example.com/rates"


def _shape_link(prs, s):
    next(x for x in s.shapes if x.name == "Title").click_action.hyperlink.address = "https://example.com/rates"


def _slide_link(prs, s):
    next(x for x in s.shapes if x.name == "Title").click_action.target_slide = prs.slides[0]


def _transition(prs, s):
    """As PowerPoint writes one with a length: inside a choice, with a plain one for older programs."""
    _xml(s, f'<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" {P}><mc:Choice xmlns:p14="http://schemas.microsoft.com/office/powerpoint/'
            '2010/main" Requires="p14"><p:transition spd="slow" p14:dur="2000"><p:fade/></p:transition></mc:Choice><mc:Fallback><p:transition spd="slow"><p:fade/></p:transition>'
            '</mc:Fallback></mc:AlternateContent>')


ROOT = f'<p:timing {P}><p:tnLst><p:par><p:cTn id="1" dur="indefinite" restart="never" nodeType="tmRoot">%s</p:cTn></p:par></p:tnLst></p:timing>'


def _animation(prs, s):
    _xml(s, ROOT % f'<p:childTnLst><p:set><p:cBhvr><p:cTn id="2" dur="1" fill="hold"/><p:tgtEl><p:spTgt spid="{s.shapes[-1].shape_id}"/></p:tgtEl><p:attrNameLst>'
                   '<p:attrName>style.visibility</p:attrName></p:attrNameLst></p:cBhvr><p:to><p:strVal val="visible"/></p:to></p:set></p:childTnLst>')


def _unknown(prs, s):
    _part(s.part, "/ppt/other/other1.xml", "application/xml", "http://example.com/relationships/poll", "<poll/>")


TIED = {"old comment": (_old_comment, "1 comment"), "new comment": (_new_comment, "1 comment"), "two comments": (lambda p, s: _new_comment(p, s, "two"), "2 comments"),
        "link on words": (_word_link, "a link to https://example.com/rates"), "link on a shape": (_shape_link, "a link to https://example.com/rates"),
        "link to a slide": (_slide_link, "a link to another slide"), "transition": (_transition, "a transition"), "animation": (_animation, "an animation"),
        "unknown": (_unknown, "something tied to it by another program (poll)")}


def _tie(proj, n, *what):
    prs = Presentation(str(proj / "deck.pptx"))
    for w in what:
        w(prs, prs.slides[n - 1])
    prs.save(str(proj / "deck.pptx"))


def _tied(proj, n) -> list:
    return list(DA._brought(Presentation(str(proj / "deck.pptx")).slides[n - 1]))


@pytest.mark.parametrize("kind", TIED)
def test_what_is_tied_to_a_slide_is_named_before_it_goes(proj, kind):
    """A comment, a link or a transition on a slide that was made again was gone, and the answer said 'has the new content'."""
    put, name = TIED[kind]
    _add({**A, "after": 2}, name="deck.pdf")
    _tie(proj, 3, put)
    before = (proj / "deck.pptx").read_bytes()
    said = _add({**F, "slide": 3}, fails=True)
    assert f"not in what you sent: {name}. " in said and '"drop": true' in said, said
    assert (proj / "deck.pptx").read_bytes() == before
    _add({**B, "after": 0})                              # another slide comes in front, and this one has another page number
    said = _add({"slide": 4, "after": 5})                # moved only
    assert _tied(proj, 5) == [name] and "Gone from" not in said, said
    assert f"not in what you sent: {name}. " in _add({**F, "slide": 5, "body": ["Something else"]}, fails=True), "the words are as add_slides made them"
    said = _add({**F, "slide": 5, "drop": True})
    assert f"Gone from slide 5, so name it to the user: {name}." in said and not _tied(proj, 5), said
    assert "Gone from" not in _add({**A, "slide": 5}), "nothing is left to ask about"


def test_a_comment_with_notes_and_words_of_the_person(proj):
    _add({**A, "after": 2}, name="deck.pdf")
    _tie(proj, 3, _old_comment, lambda p, s: setattr(s.notes_slide.notes_text_frame, "text", NOTE))
    assert "not in what you sent: 1 comment. " in _add({**F, "slide": 3}, fails=True)
    assert _notes(proj)[2] == NOTE and _tied(proj, 3) == ["1 comment"]
    _box(proj, 3, "My own words")
    said = _add({**F, "slide": 3}, fails=True)
    assert '"My own words"' in said and "1 comment" in said, said
    said = _add({**F, "slide": 3, "body": ["48 to 50", "My own words"], "drop": True})
    assert "name it to the user: 1 comment." in said and _notes(proj)[2] == NOTE, said


def _hide(proj, *which, show="0"):
    prs = Presentation(str(proj / "deck.pptx"))
    for n in which:
        prs.slides[n - 1]._element.set("show", show)
    prs.save(str(proj / "deck.pptx"))


def _all_text(pdf) -> str:
    """Everything a PDF says, also in an object that no page uses: a hidden slide must not be found in the file."""
    from pypdf import PdfReader
    from pypdf.generic import StreamObject
    r, out = PdfReader(str(pdf)), []
    for n in {n for gen in r.xref.values() for n in gen} | set(r.xref_objStm):
        x = r.get_object(n)
        out.append(repr(x) + (x.get_data().decode("latin-1") if isinstance(x, StreamObject) and "/Length1" not in x and x.get("/Subtype") != "/Image" else ""))
    return "".join(out)


def _right_pages(proj, said, hidden):
    """The PDF has a page for each slide that is shown, in their order, and says so; the deck still has the hidden ones."""
    slides, pages = list(Presentation(str(proj / "deck.pptx")).slides), _pdf(proj / "deck (updated).pdf")
    assert [i for i, s in enumerate(slides, 1) if s._element.get("show") == "0"] == hidden
    shown = [s for i, s in enumerate(slides, 1) if i not in hidden]
    assert len(pages) == len(shown), said
    for s, page in zip(shown, pages):
        assert all(w in page for w in DA._texts(s)), (DA._texts(s), page)
    assert (f"hidden in the deck, so they are not in the PDF: {_numbers(hidden)}." in said) if hidden else "hidden in the deck" not in said, said
    assert "is not right" not in said and "not all as they were" not in said and "not good yet" not in said, said


def _numbers(which) -> str:
    from meshpool_harness import pdf_deck as PD
    return PD._pages(which)


@pytest.mark.parametrize("hidden, then", [([1], [1]), ([3], [3]), ([7], [8]), ([2, 5], [2, 5]), ([1, 7], [1, 8])])
def test_a_hidden_slide_is_not_in_the_pdf_and_the_others_keep_their_pages(proj, hidden, then):
    """LibreOffice left it out of what was compared: the new slide was looked at on the wrong page and every page was drawn again. Slides 4 and 6 were added."""
    _add({**A, "after": 3}, {**B, "after": 4}, name="deck.pdf")
    _hide(proj, *hidden)
    said = _add({"title": "Cash is enough", "body": ["Until the summer"], "after": 6})      # 7 of 8
    _right_pages(proj, said, then)
    assert "drawn again" not in said and "On the other slides only the page numbers changed." in said, said
    said = _add({**F, "slide": 4})                                         # made again beside hidden ones, against the PDF without them
    _right_pages(proj, said, then)
    assert "drawn again" not in said and "The other slides are as they were." in said, said
    n = next(n for n in (3, 5, 1) if n not in then)
    was = next(r.text for x in Presentation(str(proj / "deck.pptx")).slides[n - 1].shapes if x.has_text_frame for p in x.text_frame.paragraphs for r in p.runs if len(r.text) > 8)
    _edit(proj, n, was, was + "s")
    said = _add({**A, "slide": 4})
    _right_pages(proj, said, then)
    assert f"look different: {n}" in said and f"look different: {n}," not in said, said


def test_a_slide_shown_again_is_in_the_pdf_again(proj):
    _add({**A, "after": 3}, name="deck.pdf")
    _hide(proj, 2, 4)
    _right_pages(proj, _add({**B, "after": 6}), [2, 4])
    _hide(proj, 2, 4, show="1")
    said = _add({**F, "slide": 4})
    _right_pages(proj, said, [])
    assert "look different: 2." in said, said


def test_with_every_slide_hidden_no_pdf_is_made_and_the_answer_says_so(proj):
    """It said "ask for it once more", which never helped, and the old PDF went on showing the slides."""
    _add({**A, "after": 2}, name="deck.pdf")
    was = (proj / "deck (updated).pdf").read_bytes()
    _hide(proj, *range(1, 7))
    for new in ({**F, "slide": 3}, {"slide": 3, "after": 2}):      # made again, then asked for the PDF
        said = _add(new)
        assert "All its slides are hidden, so no PDF is made of it. deck (updated).pdf is the old one and still shows the slides." in said, said
        assert "once more" not in said and "For the PDF alone" not in said and (proj / "deck (updated).pdf").read_bytes() == was
    _hide(proj, 1, 2, 3, show="1")
    _right_pages(proj, _add({**A, "slide": 3}), [4, 5, 6])
    assert sorted(p.name for p in proj.glob("*.pdf")) == ["deck (updated).pdf", "deck.pdf"]


def test_a_hidden_slide_stays_hidden_when_it_is_made_again(proj):
    _add({**A, "after": 2}, name="deck.pdf")
    _hide(proj, 3)
    for title in ("FX moved little", "FX hardly moved"):
        said = _add({**A, "title": title, "slide": 3})
        _right_pages(proj, said, [3])
        assert "Gone from" not in said and "drawn again" not in said and "The slide is finished" in said, said
        said = _all_text(proj / "deck (updated).pdf")
        assert title not in said and "48 to 50" not in said


def test_the_pdf_made_by_convert_document_is_matched_too(proj):
    _add({**A, "after": 2}, name="deck.pdf")
    _hide(proj, 4)
    assert not O.convert_document("deck.pptx", "pdf")[1]
    assert len(_pdf(proj / "deck (updated).pdf")) == 5
    said = _add({**F, "slide": 3})
    _right_pages(proj, said, [4])
    assert "drawn again" not in said, said


def test_nothing_of_a_hidden_page_stays_in_the_file(tmp_path):
    """Its words, its bookmark, its named place and its field; what belongs to the other pages stays."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import NameObject, TextStringObject
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(tmp_path / "a.pdf"), pagesize=(960, 540), pageCompression=0)
    for i, name in enumerate(("Opening", "Secret", "Closing"), 1):
        c.drawString(50, 300, f"{name} words")
        c.bookmarkPage(f"{name}Place")
        c.addOutlineEntry(f"{name} mark", f"{name}Place", 0)
        c.bookmarkPage(f"{name}Under")
        c.addOutlineEntry(f"{name} more", f"{name}Under", 1)
        c.acroForm.textfield(name=f"{name}Field", value=f"{name} value", x=50, y=100)
        c.linkRect("", "SecretPlace" if i == 1 else "ClosingPlace", (50, 50, 90, 90))
        c.showPage()
    c.save()
    w = PdfWriter(clone_from=PdfReader(str(tmp_path / "a.pdf")))
    for i, name in enumerate(("Opening", "Secret", "Closing")):      # a place with a name, and a bookmark that leads there by it
        w.add_named_destination(f"{name}Named", i)
        w.add_outline_item(title=f"{name} by name", page_number=i).get_object()[NameObject("/Dest")] = TextStringObject(f"{name}Named")
    w.write(str(tmp_path / "a.pdf"))
    assert _all_text(tmp_path / "a.pdf").count("Secret") > 7
    assert DA.only_seen(tmp_path / "a.pdf", [2])
    said = _all_text(tmp_path / "a.pdf")
    assert "Secret" not in said and all(f"{a}{b}" in said for a in ("Opening", "Closing") for b in (" words", " mark", " more", " value", " by name", "Named")), said
    r = PdfReader(str(tmp_path / "a.pdf"))
    assert len(r.pages) == 2 and [r.get_destination_page_number(x) for x in r.outline if not isinstance(x, list)] == [0, 1, 0, 1]
    assert not DA.only_seen(tmp_path / "a.pdf", [1, 2]) and not (tmp_path / "a.pdf").exists()


def _form(tmp_path, change, hidden=(2,)):
    """What is left in the file, and its form and articles: three pages with a field each, some under others, and an article over page 2 and one over 3."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject, TextStringObject
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(tmp_path / "a.pdf"), pagesize=(960, 540), pageCompression=0)
    for name in ("Opening", "Secret", "Closing"):
        c.drawString(50, 300, f"{name} words")
        c.acroForm.textfield(name=f"{name}Field", value=f"{name} value", x=50, y=100)
        c.showPage()
    c.save()
    w = PdfWriter(clone_from=PdfReader(str(tmp_path / "a.pdf")))

    def d(**k):
        return w._add_object(DictionaryObject({NameObject(f"/{a}"): TextStringObject(b) if isinstance(b, str) else b for a, b in k.items()}))

    def over(name, *fields):
        """A field above these."""
        one = d(T=name, V=f"{name} above", Kids=ArrayObject(fields))
        for f in fields:
            f.get_object()[NameObject("/Parent")] = one
        return one

    def article(name, *pages):
        beads = [d(P=w.pages[n - 1].indirect_reference, R=ArrayObject(map(NumberObject, (0, 0, 9, 9)))) for n in pages]
        one = d(I=DictionaryObject({NameObject("/Title"): TextStringObject(f"{name} article")}), F=beads[0])
        for k, (b, n) in enumerate(zip(beads, pages)):
            b.get_object().update({NameObject("/T"): one, NameObject("/N"): beads[(k + 1) % len(beads)], NameObject("/V"): beads[k - 1]})
            w.pages[n - 1][NameObject("/B")] = ArrayObject([*(w.pages[n - 1].get("/B") or []), b])
        return one
    form = w._root_object["/AcroForm"].get_object()
    f = list(form["/Fields"].get_object())
    threads = [article("Secret", 2), article("Secret both", 1, 2), article("Closing", 3, 1)]
    form[NameObject("/Fields")] = ArrayObject(change(w, f, over, d, threads) or f)
    form[NameObject("/CO")] = ArrayObject(f)
    form[NameObject("/XFA")] = TextStringObject("Secret once more")
    w._root_object[NameObject("/Threads")] = ArrayObject(threads)
    w.write(str(tmp_path / "a.pdf"))
    assert _all_text(tmp_path / "a.pdf").count("Secret") > 6
    assert DA.only_seen(tmp_path / "a.pdf", list(hidden))
    r, said = PdfReader(str(tmp_path / "a.pdf")), _all_text(tmp_path / "a.pdf")
    assert "Secret" not in said and "Opening value" in said and "Closing value" in said, said      # what a field on a page shows
    return {k: v.get("/V") for k, v in (r.get_fields() or {}).items()}, [t.get_object()["/I"]["/Title"] for t in r.trailer["/Root"].get("/Threads") or []], [
        len(p.get("/B") or []) for p in r.pages]


def test_a_field_of_a_hidden_page_goes_from_under_other_fields_and_its_articles_go(tmp_path):
    """Only the fields at the top of the form were looked at, so one under another kept its name and its value in the file."""
    both, left = {"OpeningField": "Opening value", "ClosingField": "Closing value"}, (["Closing article"], [1, 1])
    assert _form(tmp_path, lambda w, f, over, d, t: None) == (both, *left)
    assert _form(tmp_path, lambda w, f, over, d, t: [f[0], over("Secret group", over("Secret inner", f[1])), f[2]]) == (both, *left)
    fields, *more = _form(tmp_path, lambda w, f, over, d, t: [over("plan", f[0], over("Secret inner", f[1])), f[2]])
    assert fields == {"plan": None, "plan.OpeningField": "Opening value", "ClosingField": "Closing value"} and tuple(more) == left
    assert _form(tmp_path, lambda w, f, over, d, t: [*f, d(T="SecretData", V="no page shows it")]) == (both, *left)


def test_a_form_or_articles_that_cannot_be_followed_go_whole(tmp_path):
    def round_about(w, f, over, d, t):
        one = over("Secret group", f[0], f[1])
        one.get_object()["/Kids"].append(one)
        return [one, f[2]]

    def no_page(w, f, over, d, t):
        t[0].get_object()["/F"].get_object().pop("/P")
    both = {"OpeningField": "Opening value", "ClosingField": "Closing value"}
    assert _form(tmp_path, round_about) == ({}, ["Closing article"], [1, 1])
    assert _form(tmp_path, no_page) == (both, [], [0, 0])


def test_a_new_slide_takes_nothing_from_the_slide_beside_it(proj):
    """It is a copy of an ordinary slide: the comment, the transition and the hidden state of that one came along."""
    assert not O.convert_document("deck.pdf", "pptx")[1]
    for n in range(1, 6):
        _tie(proj, n, _transition, lambda p, s: s._element.set("show", "0"), *([_old_comment] if n == 2 else []))
    _add({**A, "after": 2})
    slide = Presentation(str(proj / "deck.pptx")).slides[2]
    assert not DA._brought(slide) and slide._element.get("show") is None
    assert _tied(proj, 2) == ["1 comment", "a transition"]


def _made_before(prs):
    """The mark as the first versions of add_slides wrote it: without what is tied to the slide."""
    for s in prs.slides:
        mark, own, printed = DA._name(s)
        if mark.startswith(DA.MARK):
            s._element.cSld.set("name", f"{mark}|{'.'.join(own.split('.')[:2])}|{printed}")


@pytest.mark.parametrize("before", [False, True])
def test_an_untouched_slide_is_made_again_without_a_question(proj, before):
    """Also with a link in the deck's frame, after another program saved an empty transition and an empty timing, and in a deck made before."""
    assert not O.convert_document("deck.pdf", "pptx")[1]
    prs = Presentation(str(proj / "deck.pptx"))
    for s in prs.slides:                                 # a line at the foot of every page that leads to the website
        s.shapes.add_textbox(Pt(50), Pt(505), Pt(120), Pt(16)).text_frame.text = "example.com"
        s.shapes[-1].text_frame.paragraphs[0].runs[0].font.size = Pt(10)
        s.shapes[-1].text_frame.paragraphs[0].runs[0].hyperlink.address = "https://example.com"
    prs.save(str(proj / "deck.pptx"))
    _add({**A, "after": 2})
    assert _tied(proj, 3) == ["a link to https://example.com"]
    prs = Presentation(str(proj / "deck.pptx"))
    if before:
        _made_before(prs)
    _xml(prs.slides[2], f'<p:transition {P} spd="slow"/>')
    _xml(prs.slides[2], ROOT % "")
    prs.save(str(proj / "deck.pptx"))
    _add({**B, "after": 0})
    said = _add({**F, "slide": 4, "body": ["Something else"]})
    assert "Gone from" not in said and _tied(proj, 4) == ["a link to https://example.com"], said
    _tie(proj, 4, _old_comment)
    assert "not in what you sent: 1 comment. " in _add({**A, "slide": 4}, fails=True)


def test_a_comment_in_a_deck_made_before_is_not_taken_for_ours(proj):
    _add({**A, "after": 2}, name="deck.pdf")
    _tie(proj, 3, lambda p, s: _made_before(p), _old_comment)
    _add({**B, "after": 0})                              # the marks are written again
    assert "not in what you sent: 1 comment. " in _add({**F, "slide": 4}, fails=True)


def _shows_and_sections(proj, make=False):
    """What the deck's custom show, its sections and the outline that is kept folded lead to, as numbers of slides (0: nowhere). make: write them first."""
    from lxml import etree
    from pptx.opc.package import Part
    from pptx.opc.packuri import PackURI
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from pptx.oxml.ns import qn
    p14, view = "http://schemas.microsoft.com/office/powerpoint/2010/main", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/viewProps"
    rel = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    prs = Presentation(str(proj / "deck.pptx"))
    root, ids = prs.part._element, list(prs.slides._sldIdLst)
    if make:
        for key in [k for k, r in prs.part.rels.items() if r.reltype == view]:
            prs.part.rels.pop(key)
        root.find(qn("p:notesSz")).addnext(etree.fromstring(f'<p:custShowLst {P} {rel}><p:custShow name="Short" id="0"><p:sldLst>' + "".join(
            f'<p:sld r:id="{ids[k].rId}"/>' for k in (0, 2, 2)) + "</p:sldLst></p:custShow></p:custShowLst>"))
        both = "".join(f'<p14:section name="{n}" id="{{6B1F7F5D-0000-4000-8000-00000000000{n}}}"><p14:sldIdLst>' + "".join(f'<p14:sldId id="{x.get("id")}"/>' for x in some)
                       + "</p14:sldIdLst></p14:section>" for n, some in ((1, ids[:2]), (2, ids[2:])))
        root.append(etree.fromstring(f'<p:extLst {P} {rel}><p:ext uri="{{521415D9-36F7-43E2-AB2F-B90AF26B5E84}}"><p14:sectionLst xmlns:p14="{p14}">{both}</p14:sectionLst></p:ext></p:extLst>'))
        part = Part(PackURI("/ppt/viewProps.xml"), "application/vnd.openxmlformats-officedocument.presentationml.viewProps+xml", prs.part.package, b"")
        rid = part.relate_to(prs.slides[2].part, RT.SLIDE)
        part._blob = f'<p:viewPr {P} {rel}><p:outlineViewPr><p:cViewPr/><p:sldLst><p:sld r:id="{rid}" collapse="1"/></p:sldLst></p:outlineViewPr></p:viewPr>'.encode()
        prs.part.relate_to(part, view)
        prs.save(str(proj / "deck.pptx"))
    number, by_id = {x.rId: i for i, x in enumerate(ids, 1)}, {x.get("id"): i for i, x in enumerate(ids, 1)}
    parts = [s.part for s in prs.slides]
    folded = [parts.index(r.target_part) + 1 if r.target_part in parts else 0 for v in prs.part.rels.values() if v.reltype == view for r in v.target_part.rels.values()]
    return ([number.get(x.get(qn("r:id")), 0) for x in root.iter(qn("p:sld"))],
            [[by_id.get(x.get("id"), 0) for x in sec.iter(f"{{{p14}}}sldId")] for sec in root.iter(f"{{{p14}}}section")], folded)


def test_a_custom_show_and_the_sections_lead_to_the_slide_made_again(proj):
    """The show led nowhere, so LibreOffice could not open the deck, and then to the next new slide. The section kept the old slide."""
    import zipfile
    _add({**A, "after": 2}, name="deck.pdf")
    assert _shows_and_sections(proj, make=True) == ([1, 3, 3], [[1, 2], [3, 4, 5, 6]], [3])
    said = _add({**F, "slide": 3})
    assert _shows_and_sections(proj) == ([1, 3, 3], [[1, 2], [3, 4, 5, 6]], [3])
    assert "is the same as a PDF" in said and len(_pdf(proj / "deck (updated).pdf")) == 6, said
    with zipfile.ZipFile(proj / "deck.pptx") as z:
        assert sum(n.startswith("ppt/slides/slide") for n in z.namelist()) == 6
    _add({**B, "after": 1})                              # got the number of the old slide
    assert _shows_and_sections(proj) == ([1, 4, 4], [[1, 2, 3], [4, 5, 6, 7]], [4])
    _add({**A, "slide": 4, "after": 1})                  # made again and moved: into the section of the slide before it
    assert _shows_and_sections(proj) == ([1, 2, 2], [[1, 2, 3, 4], [5, 6, 7]], [2])
    _add({"slide": 2, "after": 7})                       # only moved
    assert _shows_and_sections(proj) == ([1, 7, 7], [[1, 2, 3], [4, 5, 6, 7]], [7])


def test_a_link_to_a_slide_leads_to_the_one_made_again(proj):
    """It led to the old slide, which stayed in the file outside the deck."""
    import zipfile
    _add({**A, "after": 2}, name="deck.pdf")
    prs = Presentation(str(proj / "deck.pptx"))
    prs.slides[0].shapes[0].click_action.target_slide = prs.slides[2]
    prs.save(str(proj / "deck.pptx"))
    _add({**F, "slide": 3})
    prs = Presentation(str(proj / "deck.pptx"))
    assert prs.slides[0].shapes[0].click_action.target_slide.slide_id == prs.slides[2].slide_id
    with zipfile.ZipFile(proj / "deck.pptx") as z:
        assert sum(n.startswith("ppt/slides/slide") for n in z.namelist()) == 6


# ---------------------------------------------------------------- the PDF can't be written
def _alone(said) -> dict:
    """The call for the PDF alone, as the answer gives it."""
    import json
    import re
    return json.loads(re.search(r"new=\[(\{.*?\})\]", said)[1])


def _files(proj) -> dict:
    return {p.name: p.read_bytes() for p in proj.iterdir() if p.is_file()}


@pytest.mark.parametrize("name", ["deck (updated).pdf", "deck.pptx"])
def test_a_file_that_is_open_elsewhere_is_seen_before_anything_is_saved(proj, monkeypatch, name):
    """The deck was saved with the slide, and the answer said that it was not."""
    import builtins
    _add({**A, "after": 2}, name="deck.pdf")
    was, real = _files(proj), builtins.open

    def held(p, mode="r", *a, **k):
        if str(p) == str(proj / name) and "+" in mode:
            raise PermissionError(1, "in use", str(p))
        return real(p, mode, *a, **k)
    monkeypatch.setattr(builtins, "open", held)
    said = _add({**F, "slide": 3}, fails=True)
    assert f"Nothing was saved, because {name} could not be written. It may be open in another program" in said
    assert _files(proj) == was
    monkeypatch.setattr(builtins, "open", real)
    _right_pages(proj, _add({**F, "slide": 3}), [])


def test_a_disk_without_room_for_the_pdf_leaves_the_deck_as_it_was(proj, monkeypatch):
    import shutil
    _add({**A, "after": 2}, name="deck.pdf")
    was, real = _files(proj), shutil.copyfile

    def full(a, b, **k):
        if str(b).startswith(str(proj)) and str(b).endswith(".pdf"):
            real(a, b, **k)
            raise OSError(28, "No space left on device", str(b))
        return real(a, b, **k)
    monkeypatch.setattr(shutil, "copyfile", full)
    assert "Nothing was saved, because there was no room for deck (updated).pdf." in _add({**B, "after": 6}, fails=True)
    assert _files(proj) == was


@pytest.mark.parametrize("new, alone", [({**B, "after": 1}, {"slide": 2, "after": 1}), ({**F, "slide": 3}, {"slide": 3, "after": 2}), ({"slide": 3, "after": 5}, {"slide": 5, "after": 4})],
                         ids=["new", "made again", "moved"])
@pytest.mark.parametrize("same", [True, False], ids=["the same again", "the PDF alone"])
def test_when_the_pdf_fails_all_the_same_the_answer_is_true_and_asking_again_makes_it(proj, monkeypatch, new, alone, same):
    import os
    _add({**A, "after": 2}, name="deck.pdf")
    _hide(proj, 5)
    was, real = _files(proj), os.replace

    def held(a, b, **k):
        if str(b).endswith(".pdf"):
            raise PermissionError(13, "in use", str(b))
        return real(a, b, **k)
    monkeypatch.setattr(os, "replace", held)
    said = _add(new)
    assert "deck.pptx is saved and can be edited in PowerPoint, but deck (updated).pdf could not be written, so it still shows the slides as they were." in said, said
    assert "Saved: " in said and "(updated)" not in said.split("Tell the user")[0] and "is the same as a PDF" not in said and "not saved" not in said
    now = _files(proj)
    assert now["deck.pptx"] != was["deck.pptx"] and {**now, "deck.pptx": 0} == {**was, "deck.pptx": 0}
    assert _alone(said) == alone
    monkeypatch.setattr(os, "replace", real)
    if same and "title" not in new:                      # its number is another slide's now
        return
    slides = list(Presentation(str(proj / "deck.pptx")).slides)
    words, hidden = [DA._texts(s) for s in slides], [i for i, s in enumerate(slides, 1) if s._element.get("show") == "0"]
    said = _add(new if same else alone)
    _right_pages(proj, said, hidden)
    assert [DA._texts(s) for s in Presentation(str(proj / "deck.pptx")).slides] == words
    assert sorted(_files(proj)) == sorted(was), said     # under the same name
    if not same:
        assert "so the deck was not changed" in said and "is the same as a PDF" in said and "Slide 3" not in said, said
    assert "Nothing to add" in _add(alone)               # and then there is nothing left to do
    _add({**B, "title": "One more", "after": 0})
    assert sorted(_files(proj)) == sorted(was)


def test_the_pdf_made_while_the_deck_is_open_keeps_its_name(proj, monkeypatch):
    """The open deck can't be marked with it: asked again, a second and a third PDF came beside the first."""
    import os
    _add({**A, "after": 2}, name="deck.pdf")
    was, real = sorted(_files(proj)), os.replace

    def held(a, b, **k):
        if str(b).endswith(".pdf"):
            raise PermissionError(13, "in use", str(b))
        return real(a, b, **k)
    monkeypatch.setattr(os, "replace", held)
    alone = _alone(_add({**B, "after": 6}))
    monkeypatch.setattr(os, "replace", real)
    lock = proj / ".~lock.deck.pptx#"
    lock.write_text(",mona,pc,31.12.2026 20:00,file:///x;")
    for _ in range(2):
        assert "deck (updated).pdf is the same as a PDF" in _add(alone)
        assert sorted(_files(proj)) == sorted([*was, lock.name])
    lock.unlink()
    _right_pages(proj, _add({**B, "title": "One more", "after": 7}), [])
    assert sorted(_files(proj)) == was
