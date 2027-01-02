"""A new slide in a deck that came as a PDF: made by code from the content of one call, in the look of the page it is copied from.
Every other page stays as it was, and the PDF with the new page in it is the person's own PDF, not a new drawing of it."""
from __future__ import annotations

import collections
import json
import re
import shutil
import zipfile

import pytest
from pptx import Presentation

from meshpool_harness import deck_add as DA
from meshpool_harness import pdf_deck as PD
from meshpool_harness import pdfium_lock as PL
from meshpool_harness.agent import mcp_stdio
from meshpool_harness.agent import office_mcp_server as O
from tests import bring_files as BF

NEW = {"after": 2, "title": "Two plans cover most customers", "body": ["Basic is for one branch", "Pro adds stock and reports"],
       "chart": {"kind": "column", "categories": ["Basic", "Pro"], "series": {"EGP a month": [900, 2400]}}, "source": "Price list, December 2026"}
ARABIC = {"after": 2, "title": "خطتان تكفيان معظم العملاء في 2027", "body": ["الأساسية لفرع واحد", "المتقدمة تضيف المخزون والتقارير"],
          "chart": {"kind": "column", "categories": ["الأساسية", "المتقدمة"], "series": {"جنيه في الشهر": [900, 2400]}}, "source": "قائمة الأسعار، ديسمبر 2026"}
TABLE = {"after": 2, "title": "Pro costs less for each branch", "table": [["Plan", "Branches", "EGP a month"], ["Basic", 1, 900], ["Pro", 5, 2400]]}


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    root = tmp_path / "work"
    root.mkdir()
    monkeypatch.setattr(O._CALL, "project", str(root), raising=False)
    monkeypatch.setattr(O._CALL, "asked", None, raising=False)
    monkeypatch.setattr(O, "_engine", lambda *a, **k: pytest.fail("the slides engine was asked"))
    return root


@pytest.fixture(scope="module")
def looks(tmp_path_factory):
    folder = tmp_path_factory.mktemp("looks")
    return {look: BF.look_pdf(folder / f"{look}.pdf", look) for look in BF.LOOKS}


def pages(pdf, scale=0.5) -> list:
    with PL.document(pdf) as doc:
        return [PL.page_image(doc[i], scale=scale).convert("RGB").tobytes() for i in range(len(doc))]


def texts(pdf) -> list:
    out = []
    with PL.document(pdf) as doc:
        for i in range(len(doc)):
            tp = doc[i].get_textpage()
            out.append(tp.get_text_bounded())
            tp.close()
    return out


def files(root) -> list:
    return sorted(p.name for p in root.iterdir())


def words(slide) -> str:
    return " ".join(t.text for t in DA._things(slide))


# ---------------------------------------------------------------- the look
@pytest.mark.parametrize("look", list(BF.LOOKS))
def test_the_new_slide_has_the_look_of_the_page_before_it(proj, looks, look):
    (proj / "deck.pdf").write_bytes(looks[look].read_bytes())
    new = ARABIC if look == "arabic" else NEW
    said, failed = O.add_slides("deck.pdf", "a slide about pricing", new=[new])
    assert not failed and "as slide 3" in said and "is not good yet" not in said, said
    prs = Presentation(proj / "deck.pptx")
    assert len(prs.slides) == 7
    made, old = DA._things(prs.slides[2]), DA._look(prs)
    assert any(s.has_chart for s in prs.slides[2].shapes)
    title = next(t for t in made if new["title"] in t.text)
    like = old.titles.get(1) or old.title
    assert (title.font, title.ink) == (like.font, like.ink) and abs(title.pt - like.pt) < 1.5
    names = collections.Counter(zipfile.ZipFile(proj / "deck.pptx").namelist())
    assert max(names.values()) == 1, "a part is in the file twice: PowerPoint calls it damaged"


@pytest.mark.parametrize("look", list(BF.LOOKS))
def test_every_other_page_of_the_pdf_is_the_persons_own(proj, looks, look):
    (proj / "deck.pdf").write_bytes(looks[look].read_bytes())
    O.add_slides("deck.pdf", "a slide about pricing", new=[NEW])
    was, now = pages(proj / "deck.pdf"), pages(proj / "deck (updated).pdf")
    assert len(now) == len(was) + 1 and now[:2] == was[:2]
    a, b = texts(proj / "deck.pdf"), texts(proj / "deck (updated).pdf")
    for i in range(2, len(was)):                   # after the new page only its number may differ
        assert re.sub(r"\d+", "#", " ".join(a[i].split())) == re.sub(r"\d+", "#", " ".join(b[i + 1].split()))
    assert (proj / "deck.pdf").read_bytes() == looks[look].read_bytes()


def test_page_numbers_after_the_new_page_go_up_by_one(proj):
    BF.deck(proj / "deck.pdf")
    said, _ = O.add_slides("deck.pdf", "x", new=[NEW])
    assert "only the page numbers" in said
    for n, t in enumerate(texts(proj / "deck (updated).pdf"), 1):
        assert t.split()[-1] == str(n) or str(n) in t.split(), (n, t[-40:])


def test_a_deck_without_page_numbers_gets_none(proj):
    BF.dark_deck(proj / "deck.pdf")
    said, _ = O.add_slides("deck.pdf", "x", new=[NEW])
    assert "page number" not in said and "as they were" in said
    assert pages(proj / "deck (updated).pdf")[3:] == pages(proj / "deck.pdf")[2:]


# ---------------------------------------------------------------- again, and later
def test_the_same_slide_twice_is_one_slide(proj):
    BF.deck(proj / "deck.pdf")
    O.add_slides("deck.pdf", "x", new=[NEW])
    first = (proj / "deck.pptx").read_bytes()
    said, failed = O.add_slides("deck.pdf", "x", new=[NEW])
    assert not failed and "already there as slide 3" in said and (proj / "deck.pptx").read_bytes() == first
    assert files(proj) == ["deck (updated).pdf", "deck.pdf", "deck.pptx"]


def test_new_content_with_the_number_of_the_slide_takes_its_place(proj):
    BF.deck(proj / "deck.pdf")
    O.add_slides("deck.pdf", "x", new=[NEW])
    said, failed = O.add_slides("deck.pptx", "x", new=[{**NEW, "slide": 3, "after": None, "body": ["Only one line now"]}])
    prs = Presentation(proj / "deck.pptx")
    assert not failed and len(prs.slides) == 7 and "Only one line now" in words(prs.slides[2]) and "stock" not in words(prs.slides[2]), said
    assert files(proj) == ["deck (updated).pdf", "deck.pdf", "deck.pptx"]


@pytest.mark.parametrize("name", ["deck.pdf", "deck.pptx"])
def test_a_second_slide_in_a_later_message_goes_into_the_same_deck(proj, name):
    """Known by what is written in the file, so also after a restart."""
    BF.deck(proj / "deck.pdf")
    O.add_slides("deck.pdf", "x", new=[NEW])
    said, failed = O.add_slides(name, "x", new=[TABLE])
    assert not failed and len(Presentation(proj / "deck.pptx").slides) == 8, said
    assert len(texts(proj / "deck (updated).pdf")) == 8 and files(proj) == ["deck (updated).pdf", "deck.pdf", "deck.pptx"]


def _above_the_number(pdf, which) -> list:
    with PL.document(pdf) as doc:
        drawn = [PL.page_image(doc[i], scale=1).convert("RGB") for i in which]
    return [(x.size, x.crop((0, 0, x.width, x.height - 40)).tobytes()) for x in drawn]


def _bad_pages(monkeypatch, *which) -> None:
    """These pages come out badly. The covers here did so by themselves until the import kept what is see-through."""
    real = PD._look
    monkeypatch.setattr(O, "_READY", {})
    monkeypatch.setattr(PD, "_look", lambda *a, **k: (lambda f: ({**f[0], **{n: "look" for n in which}}, *f[1:]))(real(*a, **k)))


@pytest.mark.parametrize("look", ["light", "arabic"])
def test_a_page_that_became_a_picture_keeps_its_words_in_the_pdf(proj, looks, look, monkeypatch):
    """Page 1 is a picture in the deck, so its slide has no words: with the second slide the PDF lost them too."""
    _bad_pages(monkeypatch, 1)
    shutil.copyfile(looks[look], proj / "deck.pdf")
    for new in (NEW, {**TABLE, "after": 1}):
        said, failed = O.add_slides("deck.pdf", "x", new=[new])
        assert not failed, said
    made = proj / "deck (updated).pdf"
    assert not words(Presentation(proj / "deck.pptx").slides[0]).strip()
    assert texts(made)[0] == texts(looks[look])[0] and texts(made)[7] == texts(looks[look])[5]
    prs = Presentation(proj / "deck.pptx")               # the person puts something else on that slide: then the page is the slide's
    for sh in list(prs.slides[0].shapes):
        sh._element.getparent().remove(sh._element)
    prs.save(proj / "deck.pptx")
    said, failed = O.add_slides("deck.pptx", "x", new=[{**NEW, "title": "A third slide"}])
    assert not failed and not texts(made)[0].strip() and len(texts(made)) == 9, said


@pytest.mark.parametrize("where", ["sent in the chat", "nowhere"])
def test_old_pages_stay_the_persons_own_when_their_pdf_is_not_in_the_folder(proj, looks, monkeypatch, tmp_path, where):
    """A file sent in the chat is not in the folder: the second slide drew every old page again from the converted deck."""
    from meshpool_harness import config as C
    mine = C.runs_dir() / "_uploads" / "chat-7" / "deck.pdf"
    mine.parent.mkdir(parents=True)
    shutil.copyfile(looks["dark"], mine)
    monkeypatch.setattr(O._CALL, "chat", "7", raising=False)
    said, failed = O.add_slides(str(mine), "x", new=[{**NEW, "after": 3}])
    assert not failed, said
    if where == "nowhere":
        mine.unlink()
    said, failed = O.add_slides("deck.pptx", "x", new=[{**TABLE, "after": 1}])
    made, own = proj / "deck (updated).pdf", looks["dark"]
    assert not failed and len(texts(made)) == 8, said
    assert _above_the_number(made, [0, 2, 3, 5, 6, 7]) == _above_the_number(own, range(6))
    said, failed = O.add_slides("deck.pptx", "x", new=[{**TABLE, "slide": 2, "after": None, "body": ["Only one line now"]}])
    assert not failed and "Only one line now" in texts(made)[1] and len(texts(made)) == 8, said
    assert _above_the_number(made, [0, 2, 3, 5, 6, 7]) == _above_the_number(own, range(6))
    with PL.document(made) as doc:
        foot = [doc[i].get_textpage().get_text_bounded(0, 0, doc[i].get_width(), 40) for i in range(1, 7)]
    assert [re.findall(r"\d+", t)[-1] for t in foot] == list("234567")


def test_a_pdf_the_person_made_under_our_name_is_kept(proj):
    BF.deck(proj / "deck.pdf")
    (proj / "deck (updated).pdf").write_bytes(b"%PDF-1.4 theirs")
    said, failed = O.add_slides("deck.pdf", "x", new=[NEW])
    assert not failed and (proj / "deck (updated).pdf").read_bytes() == b"%PDF-1.4 theirs"
    assert len([f for f in files(proj) if f.endswith(".pdf")]) == 3, said


def test_a_deck_of_the_person_with_the_same_name_is_kept(proj):
    BF.deck(proj / "deck.pdf")
    BF.office_deck(proj / "deck.pptx")
    theirs = (proj / "deck.pptx").read_bytes()
    said, failed = O.add_slides("deck.pdf", "x", new=[NEW])
    assert not failed and (proj / "deck.pptx").read_bytes() == theirs, said


# ---------------------------------------------------------------- what the model may send
@pytest.mark.parametrize("new", [
    json.dumps([NEW]), NEW, {**NEW, "after": "2"}, {**NEW, "body": "Basic is for one branch\nPro adds stock and reports"},
    {**NEW, "chart": {"type": "bar", "labels": ["Basic", "Pro"], "values": ["900", "2,400"]}},
    {**NEW, "chart": {"kind": "pie", "categories": ["أساسية", "متقدمة"], "series": [{"name": "حصة", "values": ["٤٠", "٦٠"]}]}},
    {**NEW, "chart": None, "table": [{"Plan": "Basic", "EGP": 900}, {"Plan": "Pro", "EGP": 2400}]},
    {**NEW, "table": TABLE["table"]}, {"title": "Only a title and a line", "body": "One line"}])
def test_content_in_other_shapes_still_makes_a_slide(proj, new):
    BF.deck(proj / "deck.pdf", 3)
    said, failed = O.add_slides("deck.pdf", "x", new=new)
    assert not failed and said.startswith("Added 1 slide to deck.pptx"), said


@pytest.mark.parametrize("new, word", [
    ([{"after": 2}], "title"), ("a slide about pricing", "title"), ([{"title": "Prices"}], "body"),
    ([{**NEW, "after": 40}], "40"),
    ([{**NEW, "chart": {"categories": ["a", "b"], "series": {"x": [1]}}}], "x"),
    ([{**NEW, "chart": {"categories": ["a"], "series": {"x": ["many"]}}}], "many")])
def test_content_that_can_not_be_used_says_what_to_change_and_leaves_no_file(proj, new, word):
    BF.deck(proj / "deck.pdf", 3)
    said, failed = O.add_slides("deck.pdf", "x", new=new)
    assert failed and said.startswith("Nothing was added") and word in said, said
    assert files(proj) == ["deck.pdf"]


def test_far_too_much_on_one_slide_is_told(proj):
    BF.deck(proj / "deck.pdf", 3)
    long = [f"Line {i} " + "about the plans we sell in every branch and what they cost " * 3 for i in range(30)]
    said, failed = O.add_slides("deck.pdf", "x", new=[{"title": "All of it", "body": long}])
    assert failed or "is not good yet" in said, said


def test_figures_nobody_gave_are_named_and_known_ones_are_not(proj):
    BF.deck(proj / "deck.pdf")
    said, _ = O.add_slides("deck.pdf", "x", new=[NEW])
    assert "2,400" in said and "Not in the user's message" in said
    O._CALL.asked = "add a slide on pricing: Basic 900 and Pro 2400 EGP a month"
    said, _ = O.add_slides("deck.pdf", "x", new=[{**NEW, "title": "Prices for 2027"}])
    assert "Not in the user's message" not in said, said


# ---------------------------------------------------------------- when it can't be done
def test_a_report_in_pdf_gets_no_slide(proj):
    BF.contract(proj / "report.pdf")
    said, failed = O.add_slides("report.pdf", "x", new=[NEW])
    assert failed and "not slides" in said and files(proj) == ["report.pdf"], said


def test_a_damaged_pdf_is_told_in_one_sentence(proj):
    (proj / "deck.pdf").write_bytes(b"%PDF-1.4\nnothing in it")
    for new in (None, [NEW]):
        said, failed = O.add_slides("deck.pdf", "x", new=new)
        assert failed and "Nothing was added" in said and "Traceback" not in said, said
    assert files(proj) == ["deck.pdf"]


def test_stop_leaves_no_file(proj, monkeypatch):
    BF.deck(proj / "deck.pdf", 3)
    monkeypatch.setattr(mcp_stdio, "stop_check", lambda: lambda: True)
    said, failed = O.add_slides("deck.pdf", "x", new=[NEW])
    assert failed and "topped" in said and files(proj) == ["deck.pdf"], said


def test_without_libreoffice_it_says_so_and_leaves_no_file(proj, monkeypatch):
    BF.deck(proj / "deck.pdf", 3)
    monkeypatch.setattr(O, "_soffice", lambda: None)
    for new in ([NEW], None):                            # also before the model has written a slide for nothing
        said, failed = O.add_slides("deck.pdf", "x", new=new)
        assert failed and "LibreOffice" in said and "Reinstall meshpool" in said and "MH_" not in said and files(proj) == ["deck.pdf"], said


def test_when_the_drawing_fails_the_deck_is_still_there_and_the_missing_pdf_is_said(proj, monkeypatch):
    BF.deck(proj / "deck.pdf", 3)

    def broken(*a, **k):
        raise PD.DeckError("LibreOffice did not answer.")
    monkeypatch.setattr(DA, "draw", broken)
    said, failed = O.add_slides("deck.pdf", "x", new=[NEW])
    assert not failed and files(proj) == ["deck.pdf", "deck.pptx"] and "PDF could not be made" in said, said


def test_a_powerpoint_file_goes_to_the_engine_as_before(proj, monkeypatch):
    BF.office_deck(proj / "deck.pptx")
    asked = []
    monkeypatch.setattr(O, "_engine", lambda kind, request, files=None, *a: (asked.append((kind, request, files)), ("made", False))[1])
    assert O.add_slides("deck.pptx", "a slide about pricing", 2, ["prices.xlsx"]) == ("made", False)
    assert asked == [("slides", "[add to deck: deck.pptx] a slide about pricing (2 slides)", ["deck.pptx", "prices.xlsx"])]


# ---------------------------------------------------------------- what the next message is told
def test_the_note_of_a_deck_from_a_pdf_names_the_way_to_a_new_slide(proj):
    from meshpool_harness import deck_state as DS
    BF.deck(proj / "deck.pdf", 3)
    O.add_slides("deck.pdf", "x", new=[NEW])
    said = DS.note(str(proj / "deck.pptx"), proj, "one more slide", "made")
    assert "made from a PDF" in said and "`new`" in said and f"3. {NEW['title']}" in said and "$TMPDIR" not in said, said
    BF.office_deck(proj / "own.pptx")
    assert DS.note(str(proj / "own.pptx"), proj, "one more slide", "sent").endswith(DS.THEIRS)


def test_a_path_that_is_not_right_finds_the_sent_file_or_names_it(proj, monkeypatch, tmp_path):
    sent = tmp_path / "home" / "runs" / "_uploads" / "chat-7"
    sent.mkdir(parents=True)
    BF.deck(sent / "Results deck.pdf", 3)
    other = sent.with_name("chat-8")
    other.mkdir()
    BF.deck(other / "Board.pdf", 3)                    # of another chat: neither used nor named
    monkeypatch.setattr(O._CALL, "chat", "7", raising=False)
    said, failed = O.add_slides("uploads/results deck.pdf", "x", new=[NEW])
    assert not failed and files(proj) == ["Results deck (updated).pdf", "Results deck.pptx"], said
    said, failed = O.add_slides("the deck.pdf", "x", new=[NEW])
    assert failed and str(sent / "Results deck.pdf") in said and "cannot change it" not in said and "Board" not in said, said
    said, failed = O.add_slides("Board.pdf", "x", new=[NEW])
    assert failed and str(other) not in said, said
    monkeypatch.setattr(O._CALL, "chat", "9", raising=False)
    said, failed = O.add_slides("the deck.pdf", "x", new=[NEW])
    assert failed and "There is no file the deck.pdf" in said, said


@pytest.mark.parametrize("look", list(BF.LOOKS))
def test_the_pages_are_listed_with_their_own_words(proj, looks, look):
    (proj / "deck.pdf").write_bytes(looks[look].read_bytes())
    said, failed = O.add_slides("deck.pdf", "a slide about pricing")
    assert not failed and "2,400" in said and files(proj) == ["deck.pdf"], said
    want = ["نمت الإيرادات", "القاهرة تحقق ثلث المبيعات", "الجيزة 64 71"] if look == "arabic" else \
        ["2. Revenue grew 18% to EGP 412m: ", "4. Cairo brings a third of sales: ", "Giza 64 71"]
    assert not [w for w in want if w not in said], said


def test_the_example_sent_back_is_not_put_on_a_slide(proj):
    BF.deck(proj / "deck.pdf", 3)
    said, failed = O.add_slides("deck.pdf", "x", new=DA.SHAPE.removeprefix("new="))
    assert failed and "only the example" in said and files(proj) == ["deck.pdf"], said


# ---------------------------------------------------------------- the checks at the end of a turn
@pytest.mark.parametrize("look", list(BF.LOOKS))
def test_the_checks_at_the_end_of_a_turn_have_nothing_to_say(proj, looks, look):
    """They sent the model to move the person's own shapes: LibreOffice puts shadows 3 pt past the edge and uses a number twice."""
    from engines.forge.visual_check import layout_findings
    from meshpool_harness.agent import core
    (proj / "deck.pdf").write_bytes(looks[look].read_bytes())
    O.add_slides("deck.pdf", "x", new=[ARABIC if look == "arabic" else NEW])
    assert core._off_slide_miss(proj, 0) == ""
    said = [x for x in layout_findings(str(proj / "deck.pptx")) if "does not fit" in x]
    assert not said, said
    prs = Presentation(proj / "deck.pptx")
    for part in [*prs.slides, *prs.slide_masters, *(x for m in prs.slide_masters for x in m.slide_layouts)]:
        ids = [e.get("id") for e in part._element.iter("{http://schemas.openxmlformats.org/presentationml/2006/main}cNvPr")]
        assert len(ids) == len(set(ids)) and "0" not in ids


@pytest.mark.parametrize("make", [lambda p: BF.look_pdf(p, "arabic"), BF.busy_deck, BF.hard_deck, BF.curves_deck, BF.dark_deck])
def test_tidying_changes_nothing_that_is_seen(proj, make):
    from PIL import ImageChops
    make(proj / "deck.pdf")
    PD.make(proj / "deck.pdf", proj / "a.pptx")
    (proj / "b.pptx").write_bytes((proj / "a.pptx").read_bytes())
    DA.tidy(proj / "b.pptx")
    drawn = [DA.draw(proj / f, proj / f[0]) for f in ("a.pptx", "b.pptx") if (proj / f[0]).mkdir() is None]
    for i in range(len(texts(drawn[0]))):
        with PL.document(drawn[0]) as one, PL.document(drawn[1]) as two:
            a, b = (PL.page_image(d[i], scale=1).convert("L") for d in (one, two))
        off = ImageChops.difference(a, b).point(lambda v: 255 if v > 40 else 0)
        assert off.histogram()[255] < a.width * a.height * 0.002, i + 1


def test_pages_that_are_pictures_are_named_by_their_new_number(proj, looks, monkeypatch):
    _bad_pages(monkeypatch, 1, 6)
    (proj / "deck.pdf").write_bytes(looks["light"].read_bytes())
    said, _ = O.add_slides("deck.pdf", "x", new=[NEW])
    assert "can't be edited: 1, 7." in said, said


def test_a_figure_worked_out_from_known_ones_is_not_strange(proj, looks):
    (proj / "deck.pdf").write_bytes(looks["light"].read_bytes())
    said, _ = O.add_slides("deck.pdf", "x", new=[{**NEW, "title": "Pro costs EGP 1,500 a month more than Basic"}])
    assert "Not in the user's message" not in said, said
    said, _ = O.add_slides("deck.pdf", "x", new=[{**NEW, "title": "Group costs EGP 7,350 a month"}])
    assert "Not in the user's message or the deck: 7,350." in said, said


def test_numbers_in_a_table_are_shown_as_the_deck_shows_them():
    it = DA.read([{"title": "Prices", "table": [["Plan", "Price", "Year"], ["Pro", 2400, 2027], ["Group", 12500.5, "2028"]]}])[0]
    assert it.table[1:] == [["Pro", "2,400", "2027"], ["Group", "12,500.5", "2028"]]


def test_the_reviews_know_which_slides_are_new(proj):
    """A label on a gridline of the person's own last slide was sent back to be mended."""
    from types import SimpleNamespace

    from meshpool_harness.agent import look, review_loop
    BF.deck(proj / "deck.pdf")
    for new, want in (([NEW], [3]), ([{**NEW, "after": 1, "title": "Prices for branches"}, TABLE, {**NEW, "after": 3, "title": "Prices for groups"}], [2, 4, 6])):
        said, failed = O.add_slides("deck.pdf", "x", new=new)
        assert not failed, said
        agent = SimpleNamespace(messages=[{"role": "user", "content": "add a slide"}, {"role": "tool", "content": said}], _abs=lambda f: proj / f)
        got = sorted(review_loop.ReviewLoopMixin._touched_slides(agent))
        assert got == look.added_pages(agent, {}, proj / "deck.pptx") == want, said
        assert review_loop.other_slides_only("- Slide 7: text has other drawing running through it", set(got))
