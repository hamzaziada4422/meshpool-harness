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
