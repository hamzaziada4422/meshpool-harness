"""A page taken from the drawn deck brings only what it uses itself, and with a hidden slide nothing of it stays in the PDF, in no object of the file:
LibreOffice gives all pages one common list of pictures, and through it every page led to the pictures of every slide."""
from __future__ import annotations

import io
from types import SimpleNamespace

import numpy as np
import pytest
from pptx import Presentation
from pptx.util import Pt

from meshpool_harness import deck_add as DA
from meshpool_harness import pdf_used as U
from meshpool_harness import pdfium_lock as PL
from meshpool_harness.agent import office_mcp_server as O

office = pytest.mark.skipif(not O._soffice(), reason="needs LibreOffice")
TITLES = ["Orchard yields rose again", "Cold store runs at night", "Salaries of the board", "Diesel is the largest cost", "Pickers stay for the season"]


def _photo(i, size=(300, 200)) -> bytes:
    """A picture that is known again by its width."""
    from PIL import Image
    noise = np.random.default_rng(i).integers(0, 255, (size[1] // 10, size[0] // 10, 3), dtype="uint8")
    out = io.BytesIO()
    Image.fromarray(noise).resize((size[0] + i, size[1]), Image.BICUBIC).save(out, "JPEG", quality=90)
    return out.getvalue()


def _reportlab(at, size=(300, 200)):
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(at), pagesize=(960, 540))
    for i, title in enumerate(TITLES, 1):
        c.setFont("Helvetica-Bold", 26)
        c.drawString(48, 466, title)
        c.setFont("Helvetica", 17)
        c.drawString(48, 390, f"The north field gave crates in part {'abcde'[i - 1]}")
        c.drawImage(ImageReader(io.BytesIO(_photo(i, size))), 560, 150, 300, 200)
        c.showPage()
    c.save()


def _libreoffice(at):
    import shutil
    import time
    prs = Presentation()
    prs.slide_width, prs.slide_height = Pt(960), Pt(540)
    for i, title in enumerate(TITLES, 1):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        for y, text, size in ((40, title, 26), (130, f"The north field gave crates in part {'abcde'[i - 1]}", 17)):
            f = s.shapes.add_textbox(Pt(48), Pt(y), Pt(480), Pt(40)).text_frame
            f.text = text
            f.paragraphs[0].runs[0].font.size = Pt(size)
        s.shapes.add_picture(io.BytesIO(_photo(i)), Pt(560), Pt(150), Pt(300), Pt(200))
    (at.parent / "made").mkdir()
    prs.save(str(at.parent / "made" / "a.pptx"))
    shutil.copyfile(DA.draw(at.parent / "made" / "a.pptx", at.parent / "made", time.monotonic() + 80, O._soffice()), at)
    shutil.rmtree(at.parent / "made")


def _browser(at):
    import base64
    api = pytest.importorskip("playwright.sync_api")
    html = "<style>@page{size:960px 540px;margin:0}body{margin:0}section{height:540px;position:relative;break-after:page}section *{position:absolute;margin:0}</style>"
    for i, title in enumerate(TITLES, 1):
        src = base64.b64encode(_photo(i)).decode()
        html += (f"<section><h1 style='left:48px;top:30px'>{title}</h1><p style='left:48px;top:130px'>The north field gave crates in part {'abcde'[i - 1]}</p>"
                 f"<img style='left:560px;top:150px;opacity:.8' src='data:image/jpeg;base64,{src}'></section>")
    with api.sync_playwright() as p:
        b = p.chromium.launch()
        tab = b.new_page()
        tab.set_content(html)
        tab.pdf(path=str(at), prefer_css_page_size=True, print_background=True)
        b.close()


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setattr(O._CALL, "project", str(tmp_path), raising=False)
    monkeypatch.setattr(O._CALL, "asked", "Crates 48 to 50", raising=False)
    monkeypatch.setattr(O, "_READY", {})
    return tmp_path


def _add(new, name="deck.pptx") -> str:
    O._PUT_IN.clear()
    said, failed = O.add_slides(name, "a slide", new=[{"body": ["48 to 50"], **new}])
    assert not failed, said
    return said


def _objects(pdf) -> tuple:
    """(what can be reached from the file's start, all that is stored in it)"""
    from pypdf import PdfReader
    from pypdf.generic import IndirectObject
    r, seen, todo = PdfReader(str(pdf)), {}, []
    todo.append(r.trailer)
    while todo:
        x = todo.pop()
        if isinstance(x, IndirectObject):
            if x.idnum in seen:
                continue
            seen[x.idnum] = x = x.get_object()
        todo += [x.raw_get(k) for k in x] if isinstance(x, dict) else list(x) if isinstance(x, list) else []
    return list(seen.values()), [r.get_object(n) for n in {n for gen in r.xref.values() for n in gen} | set(r.xref_objStm)]


def _pictures(pdf, least=300) -> list:
    """The pictures in the file by their number, twice when they are in it twice; the same by both ways of looking."""
    a, b = (sorted(x["/Width"] - least for x in some if isinstance(x, dict) and x.get("/Subtype") == "/Image" and x["/ColorSpace"] != "/DeviceGray" and x["/Width"] >= least)
            for some in _objects(pdf))
    assert a == b
    return b


def _look(pdf) -> list:
    with PL.document(pdf) as doc:
        return [PL.page_array(doc[i], scale=1).copy() for i in range(len(doc))]


# ---------------------------------------------------------------- a page taken from the deck
@office
def test_the_pdf_does_not_grow_by_the_photos_of_the_deck(proj):
    """386 KB became 1487 KB with four slides of a few words."""
    _reportlab(proj / "deck.pdf", (900, 600))
    photo = len(_photo(1, (900, 600)))
    sizes = [(proj / "deck.pdf").stat().st_size]
    for k, title in enumerate(("Crates are dearer", "Need is covered", "Trucks are booked")):
        _add({"title": title, "after": 5 + k}, "deck.pptx" if k else "deck.pdf")
        sizes.append((proj / "deck (updated).pdf").stat().st_size)
        assert _pictures(proj / "deck (updated).pdf", 900) == [1, 2, 3, 4, 5]
    assert sizes[-1] - sizes[0] < photo, sizes


def test_a_link_on_a_new_page_does_not_bring_the_page_it_leads_to(tmp_path):
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject
    from reportlab.pdfgen import canvas
    for name, pages in (("own", ("One", "Two", "Three")), ("drawn", ("One", "New", "Two", "Three"))):
        c = canvas.Canvas(str(tmp_path / f"{name}.pdf"), pagesize=(400, 300), pageCompression=0)
        for page in pages:
            c.drawString(50, 200, f"{page} words")
            c.showPage()
        c.save()
    w = PdfWriter(clone_from=PdfReader(str(tmp_path / "drawn.pdf")))
    to = ArrayObject([w.pages[2].indirect_reference, NameObject("/Fit")])
    notes = [DictionaryObject({NameObject("/Subtype"): NameObject("/Link"), **how}) for how in
             ({NameObject("/Dest"): to}, {NameObject("/A"): DictionaryObject({NameObject("/S"): NameObject("/GoTo"), NameObject("/D"): to})})]
    w.pages[1][NameObject("/Annots")] = ArrayObject([w._add_object(n) for n in notes])
    w.write(str(tmp_path / "drawn.pdf"))
    got, out = SimpleNamespace(plan=None, numbers={}, places=[2], redrawn=[]), tmp_path / "out.pdf"
    assert DA.write_pdf(tmp_path / "own.pdf", tmp_path / "drawn.pdf", got, out, [("old", 0), ("new", 0), ("old", 1), ("old", 2)])
    r = PdfReader(str(out))
    assert [n.get_object()["/Dest"][0].idnum for n in r.pages[1]["/Annots"]] == [r.pages[2].indirect_reference.idnum] * 2
    assert sum(isinstance(x, dict) and x.get("/Type") == "/Page" for x in _objects(out)[1]) == 4
    assert DA.only_seen(out, [3]) and out.read_bytes().count(b"Two words") == 0


# ---------------------------------------------------------------- a slide that is hidden
def _clear_words(prs, n):
    """Half transparent words: LibreOffice draws them as a form, a thing of its own beside the page."""
    from lxml import etree
    from pptx.dml.color import RGBColor
    run = prs.slides[n - 1].shapes.add_textbox(Pt(60), Pt(300), Pt(400), Pt(40)).text_frame.paragraphs[0].add_run()
    run.text, run.font.size, run.font.color.rgb = "Zoltan earns 912345", Pt(20), RGBColor(200, 0, 0)
    colour = run._r.find(".//{*}srgbClr")
    etree.SubElement(colour, colour.tag.replace("srgbClr", "alpha")).set("val", "50000")


@office
@pytest.mark.parametrize("make", [_reportlab, _libreoffice, _browser])
def test_no_picture_and_no_clear_words_of_a_hidden_slide_stay_in_the_file(proj, monkeypatch, make):
    """Six slides, one hidden: its picture was in the file, and page.images gave it out on another page."""
    make(proj / "deck.pdf")
    _add({"title": "Crates are dearer", "after": 2}, "deck.pdf")
    prs = Presentation(str(proj / "deck.pptx"))
    _clear_words(prs, 4)
    prs.slides[3]._element.set("show", "0")
    prs.save(str(proj / "deck.pptx"))
    real, seen = DA.only_seen, {}

    def watched(pdf, hidden):
        seen["before"] = _look(pdf)
        seen["clear"] = [x.get_data() for x in _objects(pdf)[1] if isinstance(x, dict) and x.get("/Subtype") == "/Form"]
        seen["said"] = real(pdf, hidden)
        return seen["said"]
    monkeypatch.setattr(DA, "only_seen", watched)
    said, pdf = _add({"title": "Need is covered", "after": 6}), proj / "deck (updated).pdf"
    assert "These slides are hidden in the deck, so they are not in the PDF: 4." in said and seen["said"] == "clean", said
    assert _pictures(pdf) == [1, 2, 4, 5]
    forms = [x.get_data() for x in _objects(pdf)[1] if isinstance(x, dict) and x.get("/Subtype") == "/Form"]
    assert len(forms) < len(seen["clear"]), "the words were a form, and it is gone"
    now = _look(pdf)
    assert len(now) == 6 and all((a == b).all() for a, b in zip(seen["before"][:3] + seen["before"][4:], now))
    _add({"title": "Trucks are booked", "after": 7})      # and the next time
    assert _pictures(pdf) == [1, 2, 4, 5]


def _trap(at, first: bytes, more=None):
    """Two pages without a list of their own: the one above them has pictures called in every way there is. The second page is the hidden one."""
    from pypdf import PdfWriter
    from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, FloatObject, NameObject, NumberObject, TextStringObject
    w = PdfWriter()

    def d(**k):
        return DictionaryObject({NameObject(f"/{a}"): NameObject(b) if isinstance(b, str) else NumberObject(b) if isinstance(b, int) else b for a, b in k.items()})

    def stream(data: bytes, **k):
        x = DecodedStreamObject()
        x.set_data(data)
        x.update(d(**k))
        return w._add_object(x)

    def box(*n):
        return ArrayObject([FloatObject(x) for x in n])

    def draw(n) -> bytes:
        return b"q 90 0 0 90 10 10 cm /I%d Do Q" % n

    def form(data, **k):
        return stream(data, Type="/XObject", Subtype="/Form", BBox=box(0, 0, 200, 200), **k)
    common = w._add_object(DictionaryObject())
    pictures = {f"I{k}": stream(bytes([k * 20, 99, k]) * 16, Type="/XObject", Subtype="/Image", Width=4, Height=4, ColorSpace="/DeviceRGB", BitsPerComponent=8, Mark=k) for k in range(1, 12)}
    pictures |= {"Outer": form(b"/Inner Do", Resources=common), "Inner": form(draw(2)), "Two words": form(draw(3)), "Odd": form(draw(9), Filter="/Nobody")}
    mask = d(S="/Luminosity", G=form(draw(4), Resources=common, Group=d(S="/Transparency", CS="/DeviceRGB")))
    tile = stream(draw(5), PatternType=1, PaintType=1, TilingType=1, BBox=box(0, 0, 100, 100), XStep=100, YStep=100, Resources=common)
    letter = d(Type="/Font", Subtype="/Type3", FontBBox=box(0, 0, 100, 100), FontMatrix=box(.01, 0, 0, .01, 0, 0), CharProcs=d(a=stream(b"100 0 d0 " + draw(6))), FirstChar=97, LastChar=97,
               Encoding=d(Type="/Encoding", Differences=ArrayObject([NumberObject(97), NameObject("/a")])), Widths=box(100))
    common.get_object().update(d(XObject=d(**pictures), ExtGState=d(Masked=d(SMask=mask)), Pattern=d(Tile=tile), Font=d(Drawn=letter)))
    for content in (first, draw(11) + draw(9)):
        page = w.add_blank_page(200, 200)
        page.pop("/Resources", None)
        page[NameObject("/Contents")] = stream(content)
    look = d(N=d(On=form(draw(7), Resources=common), Off=form(b"")))
    w.pages[0][NameObject("/Annots")] = ArrayObject([w._add_object(d(Type="/Annot", Subtype="/Stamp", Rect=box(120, 120, 180, 180), F=4, AP=look, AS="/On"))])
    w._root_object["/Pages"][NameObject("/Resources")] = common
    w._root_object[NameObject("/AcroForm")] = d(Fields=ArrayObject(), DR=common, DA=TextStringObject("/Helv 10 Tf"))
    w.write(str(at))


@pytest.mark.parametrize("content, stay, clean", [
    (b"q 90 0 0 90 0 0 cm /I1%x\nDo Q /Outer Do", [1, 2, 7], True), (b"/Masked gs 1 0 0 rg 0 0 200 200 re f", [4, 7], True), (b"/Pattern cs /Tile scn 0 0 200 200 re f", [5, 7], True),
    (b"BT /Drawn 99 Tf 20 20 Td (a) Tj ET", [6, 7], True), (b"/Two#20words Do", [3, 7], True), (b"/I1 Do /Odd Do", list(range(1, 12)), False)],
    ids=["forms in forms", "a soft mask", "a pattern", "drawn letters", "a name with a space", "not to be followed"])
def test_whatever_way_a_page_calls_a_picture_it_keeps_that_one_and_no_other(tmp_path, content, stay, clean):
    _trap(tmp_path / "a.pdf", content)
    before = _look(tmp_path / "a.pdf")
    assert DA.only_seen(tmp_path / "a.pdf", [2]) == ("clean" if clean else "unsure")
    for some in _objects(tmp_path / "a.pdf"):
        assert sorted(x["/Mark"] for x in some if isinstance(x, dict) and "/Mark" in x) == stay
    assert (_look(tmp_path / "a.pdf")[0] == before[0]).all() and (before[0] < 250).any()


@office
def test_when_a_page_cannot_be_followed_the_answer_does_not_say_that_nothing_is_left(proj, monkeypatch):
    _reportlab(proj / "deck.pdf")
    _add({"title": "Crates are dearer", "after": 2}, "deck.pdf")
    prs = Presentation(str(proj / "deck.pptx"))
    prs.slides[3]._element.set("show", "0")
    prs.save(str(proj / "deck.pptx"))

    def odd(data):
        raise ValueError("odd content")
    monkeypatch.setattr(U, "_calls", odd)
    said = _add({"title": "Need is covered", "after": 6})
    assert "so they have no page in the PDF: 4. Pictures or words from them may still be inside the file" in said and "they are not in the PDF" not in said, said
    assert len(_look(proj / "deck (updated).pdf")) == 6
