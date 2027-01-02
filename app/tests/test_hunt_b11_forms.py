"""A customer's office, round 11: a filled PDF form was drawn with empty boxes in the preview, on its card and for the model
(pdfium_lock.py: PDFium draws fields only when the form was set up before the first page is loaded)."""
import threading

import numpy as np
import pytest
from pypdf import PdfWriter
from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, FloatObject, NameObject, NumberObject, TextStringObject

from meshpool_harness import pdfium_lock as PL

TEXT, TICK, SIGN = (20, 150, 220, 170), (20, 120, 32, 132), (20, 80, 170, 100)
N, T = NameObject, TextStringObject


def _pdf(path, tick="/Yes", pages=1, form=True, password=None):
    """A page with a text field, a tick box and a signed field, each with the picture a form program gives it."""
    w = PdfWriter()
    for _ in range(pages):
        w.add_blank_page(300, 200)
    if form:
        font = DictionaryObject({N("/Helv"): w._add_object(DictionaryObject({
            N("/Type"): N("/Font"), N("/Subtype"): N("/Type1"), N("/BaseFont"): N("/Helvetica")}))})

        def look(ops, box):
            s = DecodedStreamObject()
            s.set_data(ops.encode())
            s.update({N("/Type"): N("/XObject"), N("/Subtype"): N("/Form"), N("/Resources"): DictionaryObject({N("/Font"): font}),
                      N("/BBox"): ArrayObject(map(FloatObject, (0, 0, box[2] - box[0], box[3] - box[1])))})
            return w._add_object(s)

        def field(kind, name, box, shown, **more):
            return w._add_object(DictionaryObject({
                N("/Type"): N("/Annot"), N("/Subtype"): N("/Widget"), N("/FT"): N(kind), N("/T"): T(name), N("/F"): NumberObject(4),
                N("/Rect"): ArrayObject(map(FloatObject, box)), N("/AP"): DictionaryObject({N("/N"): shown}), **{N("/" + k): v for k, v in more.items()}}))
        words = "BT /Helv 12 Tf 0 g 2 5 Td ({}) Tj ET"
        box = "0 0 12 12 re S"
        fields = ArrayObject([
            field("/Tx", "surname", TEXT, look("/Tx BMC " + words.format("Whitfield") + " EMC", TEXT), V=T("Whitfield"), DA=T("/Helv 12 Tf 0 g")),
            field("/Btn", "yes", TICK, DictionaryObject({N("/Yes"): look(box + " 2 2 m 10 10 l S 2 10 m 10 2 l S", TICK), N("/Off"): look(box, TICK)}),
                  V=N(tick), AS=N(tick)),
            field("/Sig", "sign", SIGN, look(words.format("Signed by K"), SIGN))])
        w.pages[0][N("/Annots")] = ArrayObject(fields)
        w._root_object[N("/AcroForm")] = DictionaryObject({N("/Fields"): fields, N("/DA"): T("/Helv 12 Tf 0 g"), N("/DR"): DictionaryObject({N("/Font"): font})})
    if password:
        w.encrypt(password)
    w.write(str(path))
    return path


def _ink(img, box, scale):
    a = np.asarray(img.convert("L"))
    return int((a[int((200 - box[3]) * scale):int((200 - box[1]) * scale), int(box[0] * scale):int(box[2] * scale)] < 128).sum())


def test_what_is_filled_in_is_drawn(tmp_path):
    on = PL.render_pages(_pdf(tmp_path / "on.pdf"), [0], scale=2)[0]
    off = PL.render_pages(_pdf(tmp_path / "off.pdf", tick="/Off"), [0], scale=2)[0]
    assert _ink(on, TEXT, 2) > 100 and _ink(on, SIGN, 2) > 100
    assert _ink(on, TICK, 2) > _ink(off, TICK, 2) > 20                       # a cross, and an empty box that is there
    assert on.getpixel((300, 70)) == (255, 255, 255)                         # no colour of the reader's own over the field


def test_the_preview_of_the_page_shows_it(tmp_path, monkeypatch):
    import io

    from PIL import Image

    from meshpool_harness.ui import previews as PV
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(PV, "resolve", lambda root, rel: tmp_path / rel)
    _pdf(tmp_path / "filled.pdf")
    img = Image.open(io.BytesIO(PV.page_png(str(tmp_path), "filled.pdf", 0, 600)))
    assert _ink(img, TEXT, img.width / 300) > 100


def test_other_pdfs_are_drawn_and_refused_as_before(tmp_path):
    import pypdfium2 as P
    plain = PL.render_pages(_pdf(tmp_path / "plain.pdf", form=False), [0], scale=2)[0]
    assert plain.getcolors() == [(600 * 400, (255, 255, 255))]
    with pytest.raises(P.PdfiumError):
        PL.render_pages(_pdf(tmp_path / "locked.pdf", password="x"), [0])


def test_forms_are_drawn_and_closed_from_several_threads(tmp_path):
    files, failed = [_pdf(tmp_path / f"{i}.pdf", pages=20) for i in range(4)], []

    def draw(f):
        try:
            for _ in range(8):
                assert _ink(PL.render_pages(f, scale=1)[0], TEXT, 1) > 20
                PL.close_all()
        except BaseException as e:  # noqa: BLE001
            failed.append(repr(e))
    threads = [threading.Thread(target=draw, args=(f,)) for f in files * 2]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert failed == []
