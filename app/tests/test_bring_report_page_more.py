"""The odd PDFs a page is put into: a form, a signed one, turned and cut pages, links by page number, page labels, 200 pages, Arabic,
and the ones nothing can be put into. For every one: the original keeps its bytes, and each other page has the same bytes and the
same picture as before."""
from __future__ import annotations

import hashlib

import pytest

from meshpool_harness import office_intent as OI
from meshpool_harness import pdf_page as PP
from meshpool_harness import pdfium_lock as PL
from meshpool_harness.agent import office_mcp_server as O
from meshpool_harness.agent import toolset as TS
from tests import bring_files as BF

PAGE = "## Prices\n\nThe Buyer pays EGP 900 for each pallet.\n\n| Goods | EGP |\n|---|---|\n| Pallet | 900 |\n"


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(O._CALL, "project", str(tmp_path), raising=False)
    monkeypatch.setattr(O._CALL, "asked", "", raising=False)
    monkeypatch.setattr(O, "_soffice", lambda: "")
    O._PUT_IN.clear()
    O._TOLD_SAME.clear()
    return tmp_path


def _sha(p) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _pictures(path, pages):
    with PL.document(path) as doc:
        return [PL.page_array(doc[i], scale=0.4).copy() for i in pages]


def _put(proj, name, after, md=PAGE):
    """(reader of the original, reader of the copy, what was said); every other page is checked here."""
    from pypdf import PdfReader
    src, was = proj / name, _sha(proj / name)
    said, failed = O.make_pdf(md, insert_into=name, after=after)
    assert not failed, said
    assert _sha(src) == was
    out = proj / f"{src.stem} (updated).pdf"
    old, new = PdfReader(str(src)), PdfReader(str(out))
    k, n = len(new.pages) - len(old.pages), len(old.pages)
    assert k >= 1
    kept = [i for i in range(n + k) if not after <= i < after + k]
    assert [PP._bytes(new.pages[i]) for i in kept] == [PP._bytes(p) for p in old.pages]
    few = sorted({0, max(after - 1, 0), min(after, n - 1), n - 1})
    for a, b in zip(_pictures(src, few), _pictures(out, [kept[i] for i in few])):
        assert a.shape == b.shape and (a == b).all()
    PL.release(out)
    return old, new, said


@pytest.mark.parametrize("after", [0, 1, 3])
def test_at_the_front_inside_and_at_the_end(proj, after):
    BF.contract(proj / "contract.pdf", 3)
    _, new, said = _put(proj, "contract.pdf", after)
    assert "EGP 900" in new.pages[after].extract_text() and f"page {after + 1} of contract (updated).pdf" in said


def test_the_type_and_the_margins_are_those_of_the_page_beside_it(proj):
    BF.contract(proj / "contract.pdf", 4)
    _put(proj, "contract.pdf", 2)
    with PL.document(proj / "contract (updated).pdf") as doc:
        beside, new = PP._lines(doc[1]), PP._lines(doc[2])
    assert abs(min(x.left for x in beside) - min(x.left for x in new)) < 2
    text = next(x for x in new if "Buyer pays" in x.text)
    usual = next(x for x in beside if len(x.text) > 60)
    assert abs(text.size - usual.size) < 0.3 and "Times" in text.font and "Times" in usual.font


def test_a_turned_page_and_a_cut_page_do_not_hand_that_down(proj):
    """The turn and the crop box stand on the parent of all pages; the new page was shown on its side, or cut."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import ArrayObject, FloatObject, NameObject, NumberObject
    BF.contract(proj / "c0.pdf", 3)
    w = PdfWriter(clone_from=PdfReader(str(proj / "c0.pdf")))
    tree = w._root_object["/Pages"].get_object()
    tree[NameObject("/Rotate")] = NumberObject(90)
    tree[NameObject("/CropBox")] = ArrayObject([FloatObject(x) for x in (20, 30, 575, 812)])
    for p in w.pages:
        p.pop("/Rotate", None)
        p.pop("/CropBox", None)
    w.write(str(proj / "turned.pdf"))
    _, new, _ = _put(proj, "turned.pdf", 1)
    p = new.pages[1]
    assert p.rotation == 0 and [round(float(x)) for x in p.cropbox] == [0, 0, 782, 555] == [round(float(x)) for x in p.mediabox]
    with PL.document(proj / "turned (updated).pdf") as doc:
        assert tuple(map(round, doc[0].get_size())) == tuple(map(round, doc[1].get_size()))


def test_links_that_name_a_page_by_number_and_the_labels_move_on(proj):
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject, TextStringObject
    BF.contract(proj / "c0.pdf", 5)
    w = PdfWriter(clone_from=PdfReader(str(proj / "c0.pdf")))

    def goes(page):
        return ArrayObject([NumberObject(page), NameObject("/Fit")])

    def action(kind, page, **more):
        return DictionaryObject({NameObject("/S"): NameObject(kind), NameObject("/D"): goes(page), **{NameObject("/" + k): v for k, v in more.items()}})
    w._root_object[NameObject("/OpenAction")] = action("/GoTo", 3)
    links = [DictionaryObject({NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject("/Link"),
                               NameObject("/Rect"): ArrayObject([NumberObject(x) for x in (60, 700, 160, 720)]), **x}) for x in (
        {NameObject("/Dest"): goes(0)}, {NameObject("/Dest"): goes(4)}, {NameObject("/A"): action("/GoToR", 4, F=TextStringObject("other.pdf"))})]
    w.pages[0][NameObject("/Annots")] = ArrayObject([w._add_object(x) for x in links])
    w._root_object[NameObject("/PageLabels")] = DictionaryObject({NameObject("/Nums"): ArrayObject([
        NumberObject(0), DictionaryObject({NameObject("/S"): NameObject("/r")}), NumberObject(1), DictionaryObject({NameObject("/S"): NameObject("/D")})])})
    w.write(str(proj / "linked.pdf"))
    old, new, _ = _put(proj, "linked.pdf", 2)
    a = [x.get_object() for x in new.pages[0]["/Annots"]]
    assert [a[0]["/Dest"][0], a[1]["/Dest"][0], a[2]["/A"]["/D"][0], new.trailer["/Root"]["/OpenAction"]["/D"][0]] == [0, 5, 4, 4]
    assert old.page_labels == ["i", "1", "2", "3", "4"] and new.page_labels == ["i", "1", "1-1", "2", "3", "4"]


def test_a_form_keeps_what_was_filled_in(proj):
    p = proj / "form.pdf"
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(p), pagesize=(612, 792))
    for n in range(2):
        c.drawString(60, 740, f"Application, page {n + 1}")
        c.acroForm.textfield(name=f"name{n}", value=f"Mona {n}", x=60, y=700, width=200, height=20)
        c.acroForm.checkbox(name=f"agree{n}", checked=bool(n), x=60, y=660)
        c.showPage()
    c.save()
    old, new, _ = _put(proj, "form.pdf", 1)
    assert {k: v.value for k, v in new.get_fields().items()} == {k: v.value for k, v in old.get_fields().items()}
    assert len(new.pages[0]["/Annots"]) == len(new.pages[2]["/Annots"]) == 2


def test_two_hundred_pages(proj):
    BF.contract(proj / "long.pdf", 200)
    _, new, said = _put(proj, "long.pdf", 120)
    assert len(new.pages) == 201 and "page 121" in said


def test_pages_that_are_pictures_and_pages_of_other_sizes(proj):
    from pypdf import PdfReader, PdfWriter
    BF.contract(proj / "a.pdf", 2)
    BF.contract(proj / "b.pdf", 2, (842, 595))
    w = PdfWriter()
    for n in ("a.pdf", "b.pdf"):
        w.append(PdfReader(str(proj / n)))
    w.write(str(proj / "mixed.pdf"))
    _, new, _ = _put(proj, "mixed.pdf", 3)
    assert [round(float(x)) for x in new.pages[3].mediabox[2:]] == [842, 595]          # the size of the page it goes behind
    BF.scan(proj / "scan.pdf")
    n = len(PdfReader(str(proj / "scan.pdf")).pages)
    _, new, _ = _put(proj, "scan.pdf", n)
    assert new.pages[n].mediabox[2:] == new.pages[0].mediabox[2:]


def test_an_arabic_page(proj):
    BF.contract(proj / "contract.pdf", 2)
    _, new, _ = _put(proj, "contract.pdf", 1, "## الأسعار\n\nيدفع المشتري 900 جنيه عن كل طبلية.\n")
    assert len(new.pages) == 3


def test_text_that_needs_two_pages_says_so_and_all_are_put_in(proj):
    BF.contract(proj / "contract.pdf", 2)
    _, new, said = _put(proj, "contract.pdf", 1, "## Terms\n\n" + "The Buyer checks the goods on arrival and tells the Supplier. " * 100)
    assert len(new.pages) == 4 and "pages are 2 to 3" in said and "fills 2 pages" in said


def test_the_same_page_put_right_takes_its_place_and_a_second_page_joins_it(proj, monkeypatch):
    from pypdf import PdfReader
    monkeypatch.setattr(O._CALL, "asked", "add a page on prices and one on returns", raising=False)
    BF.contract(proj / "contract.pdf", 2)
    was = _sha(proj / "contract.pdf")
    assert not O.make_pdf(PAGE, insert_into="contract.pdf", after=1)[1]
    assert not O.make_pdf(PAGE.replace("900", "950"), insert_into="contract.pdf", after=1)[1]
    assert sorted(p.name for p in proj.glob("*.pdf")) == ["contract (updated).pdf", "contract.pdf"]
    said, failed = O.make_pdf("## Returns\n\nWithin five days.", insert_into="contract (updated).pdf", after=2)
    assert not failed and "contract.pdf itself was not changed" in said
    texts = [p.extract_text() for p in PdfReader(str(proj / "contract (updated).pdf")).pages]
    assert len(texts) == 4 and "950" in texts[1] and "five days" in texts[2] and _sha(proj / "contract.pdf") == was


def test_a_name_that_is_the_original_never_writes_over_it(proj):
    BF.contract(proj / "contract.pdf", 2)
    was = _sha(proj / "contract.pdf")
    said, failed = O.make_pdf(PAGE, "contract.pdf", insert_into="contract.pdf", after=1)
    assert not failed and _sha(proj / "contract.pdf") == was and (proj / "contract (updated).pdf").is_file()


def _sealed(proj):
    from pypdf import PdfReader, PdfWriter
    from pypdf.constants import UserAccessPermissions as U
    BF.contract(proj / "c0.pdf", 2)
    w = PdfWriter(clone_from=PdfReader(str(proj / "c0.pdf")))
    w.encrypt("", "owner", permissions_flag=U.PRINT | U.EXTRACT)
    w.write(str(proj / "x.pdf"))


def _broken(proj):
    BF.contract(proj / "c0.pdf", 2)
    (proj / "x.pdf").write_bytes((proj / "c0.pdf").read_bytes()[:900])


@pytest.mark.parametrize("make, after, words", [
    (_sealed, 1, "protected it against changes"), (_broken, 1, "No page was put in"),
    (lambda d: BF.locked(d / "x.pdf"), 1, "password"), (lambda d: BF.contract(d / "x.pdf", 2), 7, "has 2 pages"),
    (lambda d: BF.contract(d / "x.pdf", 2), -1, "has 2 pages"), (lambda d: BF.contract(d / "x.pdf", 2), "last", "has 2 pages"),
    (lambda d: None, 1, "no file x.pdf")], ids=["sealed", "cut short", "locked", "too far", "below zero", "a word", "missing"])
def test_what_cannot_get_a_page_is_said_in_one_sentence_and_nothing_is_written(proj, make, after, words):
    make(proj)
    was = {p.name: _sha(p) for p in proj.glob("*.*")}
    said, failed = O.make_pdf(PAGE, insert_into="x.pdf", after=after)
    assert failed and words in said and "Traceback" not in said and "Error" not in said, said
    assert {p.name: _sha(p) for p in proj.glob("*.*")} == was


def test_a_copy_that_would_change_another_page_is_not_saved(proj, monkeypatch):
    BF.contract(proj / "contract.pdf", 3)
    real = PP._shift

    def spoil(w, after, k):
        real(w, after, k)
        w.pages[2].merge_page(w.pages[0])
    monkeypatch.setattr(PP, "_shift", spoil)
    said, failed = O.make_pdf(PAGE, insert_into="contract.pdf", after=1)
    assert failed and "would not have stayed as it is" in said
    assert [p.name for p in proj.iterdir() if p.suffix == ".pdf"] == ["contract.pdf"]


def test_when_it_is_not_clear_a_page_goes_in_and_that_is_said(proj):
    BF.contract(proj / "wide.pdf", 4, (842, 595))
    assert "It isn't clear whether wide.pdf is slides or a report, so a page was put in" in _put(proj, "wide.pdf", 1)[2]
    BF.contract(proj / "upright.pdf", 4)
    assert "isn't clear" not in _put(proj, "upright.pdf", 1)[2]


def test_slides_are_sent_to_the_tool_for_slides_once(proj, monkeypatch):
    BF.deck(proj / "deck.pdf", 5)
    monkeypatch.setattr(O, "_soffice", lambda: "/usr/bin/soffice")
    said, failed = O.make_pdf(PAGE, insert_into="deck.pdf", after=1)
    assert failed and "add_slides" in said
    assert not O.make_pdf(PAGE, insert_into="deck.pdf", after=1)[1]


def test_a_slide_for_a_report_or_an_unclear_file_is_sent_to_a_page(proj, monkeypatch):
    monkeypatch.setattr(O, "_soffice", lambda: "/usr/bin/soffice")
    for name, size, words in (("contract.pdf", (595, 842), "is a document, not slides"), ("wide.pdf", (842, 595), "isn't clear")):
        BF.contract(proj / name, 4, size)
        said, failed = O._into_pdf_deck(proj / name, None)
        assert failed and words in said and f'make_pdf with insert_into "{proj / name}"' in said


ASKS = ["add a page about pricing", "insert after page 2 a page on prices", "put in a new clause on late payment", "ad a paeg about prices", "add appendix B with the rates",
        "can you add one more page with the payment terms?", "a page on delivery times, please", "أضف صفحة عن الأسعار", "محتاج ملحق بالأسعار", "أضف بعد الصفحة الثالثة صفحة عن الأسعار",
        "ajoute une page sur les prix", "add a page 5 about prices", "is it possible to add a page on prices?", "there should be a page on prices", "add a one-page summary to the front",
        "give me an extra page at the end for signatures", "make me a page of notes at the end of the contract"]
NOT = ["give me a page by page summary", "give me a one page summary of this", "make me a new page of notes on this", "give me some sections I should worry about",
       "I want a page reference for each clause", "I need three pages deleted", "write me a one page memo about this", "can we have two clauses merged?","add page numbers", "add a page break before clause 3", "add a table to page 3", "don't add a page, just tell me what clause 4 means", "how do I add a page to a pdf?",
       "summarize page 2", "add a line after the first page", "add Paige to the list", "أضف أرقام الصفحات", "لا تضف صفحة", "كم صفحة في العقد؟", "make the page landscape"]


@pytest.mark.parametrize("ask", ASKS)
def test_a_new_page_is_heard(ask):
    assert OI.new_pages(ask) and OI.adds_page(ask, "contract.pdf") and not OI.adds_page(ask)
    assert "pdf" in TS.kinds(f"{ask}\n\nAttached files (in the project folder): contract.pdf")
    assert not OI.adds_page(f"{ask}\n\nAttached files (in the project folder): contract.docx", "old.pdf")      # a page for the Word file


@pytest.mark.parametrize("ask", NOT)
def test_what_is_not_a_new_page(ask):
    assert not OI.new_pages(ask)


def test_the_tool_is_there_for_a_pdf_sent_before(proj):
    class Chat:
        root, messages = str(proj), [{"role": "user", "content": "what does it say?\n\nAttached files (in the project folder): contract.pdf"},
                                     {"role": "assistant", "content": "It is a supply agreement."}]
    TS.start(Chat, "add a page about pricing after page 2")
    assert "make_pdf" in Chat._tools_for
    TS.start(Chat, "thanks, what is clause 4?")
    assert "make_pdf" not in Chat._tools_for


def _with_header(p, first):
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(p), pagesize=(595, 842))
    for n in range(4):
        for i, (text, size) in enumerate(first):
            c.setFont("Helvetica", size)
            c.drawString(60, 800 - i * 14, text)
        c.setFont("Helvetica", 10)
        for i in range(30):
            c.drawString(60, 800 - (len(first) + i) * 14 - (30 if first[0][1] < 10 else 0), f"Row {n}{i}: wheat for the mill in Tanta, 40 tonnes at the price of the day")
        c.drawCentredString(297, 30, f"Page {n + 1} of 4")
        c.showPage()
    c.save()


def test_the_line_on_every_page_is_on_the_new_one_and_the_head_of_a_table_is_not(proj):
    _with_header(proj / "a.pdf", [("Nile Foods, supply terms 2026", 8)])
    _, new, said = _put(proj, "a.pdf", 2)
    assert "supply terms 2026" in new.pages[2].extract_text() and "Page 2 of 4" not in new.pages[2].extract_text()
    assert "page numbers printed on the other pages did not change" in said
    _with_header(proj / "b.pdf", [("Delivery        Tonnes        Price", 10)])
    assert "Tonnes" not in _put(proj, "b.pdf", 2)[1].pages[2].extract_text()


def test_pages_that_lie_on_their_side_or_stand_on_their_head(proj):
    for turn in (90, 180, 270):
        BF.turned(proj / f"t{turn}.pdf", turn)
        _put(proj, f"t{turn}.pdf", 1)
        with PL.document(proj / f"t{turn} (updated).pdf") as doc:
            assert doc[0].get_size() == doc[1].get_size()
            text = next(x for x in PP._lines(doc[1]) if "Buyer pays" in x.text)         # upright, in the type of the others
            assert "Times" in text.font


def test_notes_pages_and_four_slides_on_a_sheet_take_a_page_and_that_is_said(proj, monkeypatch):
    from tests import test_pdf_kind as K
    monkeypatch.setattr(O, "_soffice", lambda: "/usr/bin/soffice")
    K._made_with(proj / "notes.pdf", "Microsoft PowerPoint", lambda b: BF.contract(b, 4))
    K._handout(proj / "sheets.pdf", 2, 2)
    for name, why in (("notes.pdf", "like notes pages"), ("sheets.pdf", "4 slides printed on each page")):
        said, failed = O._into_pdf_deck(proj / name, None)
        assert failed and why in said and "make_pdf with insert_into" in said
        said = _put(proj, name, 1)[2]
        assert "so a page was put in and nothing else was touched" in said and why in said
    assert O._into_pdf_deck(proj / "sheets.pdf", None)[1]            # said again: four slides on a sheet never become one slide


def test_the_sentences_are_there_in_both_languages():
    import json
    from pathlib import Path
    strings = Path(O.__file__).parents[1] / "ui" / "strings"
    en, ar = (json.loads((strings / f"{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar"))
    import re
    keys = set(re.findall(r'say\("(newpage\.\w+)"', Path(PP.__file__).read_text(encoding="utf-8")))
    assert len(keys) == 12
    for k in keys:
        assert set(re.findall(r"\{(\w+)\}", en[k])) == set(re.findall(r"\{(\w+)\}", ar[k])) and "—" not in en[k] + ar[k], k
    said = PP.words(PP.Put(Path("a (updated).pdf"), [3], signed=True), "a.pdf", "", True)
    assert [k for _, k, _ in said.bits if k] == ["newpage.one", "newpage.signed", "newpage.numbers"]
    one = said.bits[0]
    assert en["newpage.one"].format(**one[2]) == one[0]


def test_fonts_that_are_not_in_the_file_do_not_stop_it(proj):
    """PDFium draws a stand-in font a little otherwise each time a file is opened: "another page would not have stayed as it is"."""
    BF.far_fonts_deck(proj / "fonts.pdf")
    from pypdf import PdfReader
    O.make_pdf(PAGE, insert_into="fonts.pdf", after=1)                 # slides: told once about add_slides
    said, failed = O.make_pdf(PAGE, insert_into="fonts.pdf", after=1)
    assert not failed, said
    old, new = (PdfReader(str(proj / n)) for n in ("fonts.pdf", "fonts (updated).pdf"))
    kept = [p for i, p in enumerate(new.pages) if i != 1]
    assert [p.get_contents().get_data() for p in kept] == [p.get_contents().get_data() for p in old.pages]
    names = [[f.get_object()["/BaseFont"] for f in p["/Resources"]["/Font"].values()] for p in (*kept, *old.pages)]
    assert names[:4] == names[4:]
    assert not any(PP._far(a, b) for a, b in zip(PP._pictures(proj / "fonts.pdf", [0, 1, 2, 3]), PP._pictures(proj / "fonts (updated).pdf", [0, 2, 3, 4])))


def test_a_lost_line_is_more_than_an_edge(proj):
    import numpy as np
    BF.far_fonts_deck(proj / "fonts.pdf")
    from meshpool_harness import pdfium_lock as PL
    a = PP._pictures(proj / "fonts.pdf", [0])[0]
    PL.release(proj / "fonts.pdf")
    b = PP._pictures(proj / "fonts.pdf", [0])[0]
    assert not PP._far(a, b)
    ys, xs = np.nonzero(a.reshape(*a.shape[:2], -1).min(axis=2) < 160)
    for part in (slice(0, 40), slice(80, 240)):                       # without its title, without its chart
        c = a.copy()
        assert ((ys >= part.start) & (ys < part.stop)).any()
        c[part] = 255
        assert PP._far(a, c)
    assert PP._far(a, np.roll(a, 4, axis=0))


ABOUT = ["what changed", "costs cut last year", "revenue split by country", "prices changed since June", "KPIs updated to June", "jobs cut", "margin split",
         "staff moved to Cairo", "what is out", "sites closed and gone", "the products we removed"]


@pytest.mark.parametrize("about", ABOUT)
@pytest.mark.parametrize("word", ["on", "about", "with"])
def test_the_words_behind_add_a_slide_are_its_topic(about, word):
    """"Cut", "changed" and "split" behind "add a slide on" say what the slide is about, not what to do to it."""
    from meshpool_harness import office_intent as OI
    for verb in ("add", "insert", "please include"):
        assert OI.new_slides(f"{verb} a slide {word} {about}") and OI.new_pages(f"{verb} a page {word} {about}") and OI.new_pages(f"{verb} a section {word} {about}")


@pytest.mark.parametrize("text", [
    "I need three slides deleted", "I want two slides merged", "I need two slides on costs merged into one", "I want a slide on costs to be deleted",
    "The deck must have two slides at most", "there could be a slide missing", "there must be one slide too many", "the deck should have a clearer first slide",
    "open the deck with a different first slide", "the deck should have a better last slide", "the deck must have ten slides in total"])
def test_a_wish_for_the_slides_there_are_is_no_new_slide(text):
    from meshpool_harness import office_intent as OI
    assert not OI.new_slides(text)


@pytest.mark.parametrize("text", [
    "I need a slide on costs cut last year", "there should be a slide on revenue split by country", "open the deck with a slide on pricing",
    "the deck should have a closing slide", "start the deck with an agenda slide", "I need a new first slide", "I want a slide showing at most three prices"])
def test_a_slide_wished_for_is_a_new_one(text):
    from meshpool_harness import office_intent as OI
    assert OI.new_slides(text)


# ---------------------------------------------------------------- what stands at the edge of every page (review round 3)
def _with_edge(p, draw, n=5, size=(612, 792)):
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(p), pagesize=size)
    for i in range(n):
        c.saveState()
        draw(c, i)
        c.restoreState()
        c.setFont("Helvetica", 10)
        for k in range(12):
            c.drawString(54, size[1] - 80 - 14 * k, f"The group met covenant {i}{k} in the quarter and drew EGP 120m of the new line")
        c.setFont("Helvetica", 8)
        c.drawString(54, 30, "Delta Holding | Confidential")
        c.drawRightString(size[0] - 54, 30, f"{i + 1} of {n}")
        c.showPage()
    c.save()
    return p


def _band(c, i):
    c.setFillColorRGB(0.48, 0.12, 0.24)
    c.rect(0, 770, 612, 22, stroke=0, fill=1)
    c.setLineWidth(1.5)
    c.setStrokeColorRGB(0.48, 0.12, 0.24)
    c.line(54, 44, 558, 44)


def _logo(c, i):
    c.setFillColorRGB(0.1, 0.4, 0.5)
    c.circle(560, 765, 14, stroke=0, fill=1)


@pytest.mark.parametrize("draw, there, said_so", [
    (_band, True, False), (_logo, False, True), (lambda c, i: None, True, False),
    (lambda c, i: i % 2 and _band(c, i), True, False)], ids=["a band", "a logo", "nothing", "on some pages only"])
def test_a_band_on_every_page_is_on_the_new_one_and_a_logo_is_said_to_be_missing(proj, draw, there, said_so):
    _with_edge(proj / "a.pdf", draw)
    said = _put(proj, "a.pdf", 3)[2]
    assert ("logo or strip at the edge" in said) is said_so, said
    with PL.document(proj / "a (updated).pdf") as doc:
        old, new = (PL.page_array(doc[i], scale=0.5).copy().astype(int) for i in (2, 3))
    if draw is _band:
        assert abs(old[4, 100] - new[4, 100]).max() < 6 and new[4, 100].min() < 100, "the band at the top"
        assert abs(old[368:378, 100] - new[368:378, 100]).max() < 60 and new[368:378, 100].min() < 160, "the rule over the foot"
    else:
        assert new[4, 100].min() > 250


def test_a_band_on_a_turned_page_is_said_to_be_missing(proj):
    from pypdf import PdfReader, PdfWriter
    _with_edge(proj / "flat.pdf", _band, size=(612, 792))
    w = PdfWriter(clone_from=PdfReader(str(proj / "flat.pdf")))
    for p in w.pages:
        p.rotate(90)
    w.write(str(proj / "t.pdf"))
    assert "logo or strip at the edge" in _put(proj, "t.pdf", 2)[2]
