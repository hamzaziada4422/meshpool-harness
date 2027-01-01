"""Faults the standing hunt found in Word files, round 8: each test does what the person did."""
from __future__ import annotations

import io

import docx
import pytest
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from PIL import Image
from pptx import Presentation
from test_hunt_b6 import shared  # noqa: F401

from meshpool_harness.agent import office_mcp_server as S


def arabic(folder, *lines, sz="24", cs="28", rtl=True):
    """A contract somebody typed in Word: text of 12 points, its Arabic of 14."""
    d = docx.Document()
    for t in lines:
        p = d.add_paragraph()
        p._p.get_or_add_pPr().append(OxmlElement("w:bidi"))
        rpr = p.add_run(t)._r.get_or_add_rPr()
        for tag, v in (("w:sz", sz), ("w:szCs", cs), ("w:rtl", "1" if rtl else None)):
            if v:
                el = OxmlElement(tag)
                el.set(qn("w:val"), v)
                rpr.append(el)
    d.save(folder / "عقد.docx")
    return folder / "عقد.docx"


def sizes(paragraphs):
    """(text size, size of its Arabic) of each run with words, in half points."""
    def of(r, tag):
        el = r._r.rPr.find(qn(tag)) if r._r.rPr is not None else None
        return None if el is None else el.get(qn("w:val"))
    return [(of(r, "w:sz"), of(r, "w:szCs")) for p in paragraphs for r in p.runs if r.text.strip()]


def edit(f, *ops):
    said, bad = S.edit_office_file(str(f), list(ops))
    return said, bad, docx.Document(f)


CLAUSES = ("المادة الأولى: مدة العقد سنتان.", "المادة الثانية: السعر ٥٠٠ جنيه.")


@pytest.mark.parametrize("op", [
    {"op": "insert_after", "find": "المادة الأولى", "text": "المادة الأولى مكرر: غرامة."},
    {"op": "insert_after", "find": "المادة الأولى", "text": "المادة الأولى مكرر: غرامة.", "tracked": True},
    {"op": "insert_before", "find": "المادة الثانية", "text": "المادة الأولى مكرر: **غرامة**."},
    {"op": "append_paragraph", "text": "المادة الثالثة: غرامة."}])
@pytest.mark.parametrize("cs", ["28", None])
def test_a_new_clause_has_the_arabic_size_of_its_neighbours(shared, op, cs):  # noqa: F811
    _said, bad, d = edit(arabic(shared, *CLAUSES, cs=cs), op)
    got = set(sizes(d.paragraphs)) or {("24", cs)}
    new = {(r.find(qn("w:rPr")).find(qn("w:sz")).get(qn("w:val")), None if (x := r.find(qn("w:rPr")).find(qn("w:szCs"))) is None else x.get(qn("w:val")))
           for r in d.element.body.iter(qn("w:r"))}
    assert not bad and got == new == {("24", cs)}


def test_a_size_asked_for_is_the_size_of_the_arabic_too(shared):  # noqa: F811
    f = arabic(shared, *CLAUSES)
    _said, _bad, d = edit(f, {"op": "format_text", "find": CLAUSES[0], "size": 16})
    assert sizes(d.paragraphs) == [("32", "32"), ("24", "28")]
    _said, _bad, d = edit(arabic(shared, *CLAUSES, cs=None), {"op": "format_text", "find": CLAUSES[0], "size": 16})
    assert sizes(d.paragraphs) == [("32", "32"), ("24", None)]
    _said, _bad, d = edit(arabic(shared, "The term is two years.", cs=None, rtl=False), {"op": "format_text", "find": "two", "size": 16})
    assert ("32", None) in sizes(d.paragraphs)


def test_bold_and_a_font_asked_for_show_on_arabic_too(shared):  # noqa: F811
    """"formatted ... in 1 place": Word showed the words as before, its Arabic has a bold and a font of its own."""
    f = arabic(shared, *CLAUSES)
    _said, bad, d = edit(f, {"op": "format_text", "find": "سنتان", "bold": True, "italic": True, "font": "Arial"})
    r = next(r for r in d.paragraphs[0].runs if r.text == "سنتان")
    assert not bad and (r.bold, r.font.cs_bold, r.italic, r.font.cs_italic) == (True,) * 4 and r._r.rPr.rFonts.get(qn("w:cs")) == "Arial"
    _said, _bad, d = edit(f, {"op": "format_text", "find": "سنتان", "bold": False})
    r = next(r for r in d.paragraphs[0].runs if "سنتان" in r.text)
    assert not r.bold and not r.font.cs_bold
    # written by a program that leaves w:rtl out: found by the review
    _said, bad, d = edit(arabic(shared, *CLAUSES, cs=None, rtl=False), {"op": "format_text", "find": "سنتان", "bold": True, "size": 20, "font": "Arial"})
    r = next(r for r in d.paragraphs[0].runs if r.text == "سنتان")
    assert not bad and r.font.cs_bold and sizes([d.paragraphs[0]]).count(("40", "40")) == 1 and r._r.rPr.rFonts.get(qn("w:cs")) == "Arial"
    _said, _bad, d = edit(arabic(shared, "The term is two years.", cs=None, rtl=False), {"op": "format_text", "find": "two", "bold": True, "font": "Arial"})
    r = next(r for r in d.paragraphs[0].runs if r.text == "two")
    assert r.bold and r.font.cs_bold is None and r._r.rPr.rFonts.get(qn("w:cs")) is None


def test_small_print_put_into_an_arabic_contract_is_small(shared):  # noqa: F811
    _said, bad, d = edit(arabic(shared, *CLAUSES), {"op": "insert_after", "find": "المادة الثانية", "text": "| المنطقة | المبيعات |\n|---|---|\n| أوروبا | 5 |\n\n*الجدول الأول: المبيعات*"})
    assert not bad and sizes([p for p in d.paragraphs if "الجدول" in p.text]) == [("18", "18")]
    cells = sizes([p for c in d.tables[0]._cells for p in c.paragraphs])
    assert all(cs in (None, sz) for sz, cs in cells)


def test_a_new_arabic_document_still_has_a_size_for_its_arabic(shared):  # noqa: F811
    assert not S.make_document("# تقرير\n\nالمبيعات زادت.\n\n| المنطقة | المبيعات |\n|---|---|\n| أوروبا | 5 |\n\n*الجدول الأول: المبيعات*", "تقرير.docx")[1]
    d = docx.Document(next(shared.glob("*.docx")))
    assert ("18", "18") in sizes(d.paragraphs)
    assert d.styles["Heading 1"].element.rPr.find(qn("w:szCs")).get(qn("w:val")) == d.styles["Heading 1"].element.rPr.find(qn("w:sz")).get(qn("w:val"))


# ---------- the nearest text ----------

@pytest.mark.parametrize("find,near", [("المادة الاولى", CLAUSES[0]), ("الماده الأولى مدة العقد", CLAUSES[0]), ("فاتورة الكهرباء", ""), ("السعر ٥٠٠ جنية", CLAUSES[1])])
def test_arabic_typed_without_its_hamza_names_the_nearest_text(shared, find, near):  # noqa: F811
    f = arabic(shared, *CLAUSES)
    said, bad, d = edit(f, {"op": "replace_text", "find": find, "replace": "البند"})
    assert bad and (f"The nearest text in the file is {near!r}" in said if near else "nearest" not in said)
    assert [p.text for p in d.paragraphs] == list(CLAUSES)


# ---------- the language a made document says it is in ----------

def language(f):
    el = docx.Document(f).styles.element.find(f"{qn('w:docDefaults')}/{qn('w:rPrDefault')}/{qn('w:rPr')}/{qn('w:lang')}")
    return [el.get(qn(f"w:{k}")) for k in ("val", "eastAsia", "bidi")]


@pytest.mark.parametrize("text,tags", [
    ("Dear Ms Hale,\n\nThank you for your letter. We have looked at the invoice and will send the credit note this week.", ["en-US", "en-US", "ar-SA"]),
    ("Sehr geehrte Frau Hale,\n\nvielen Dank für Ihr Schreiben. Wir senden die Gutschrift diese Woche.", [None, "en-US", "ar-SA"]),
    ("Wir haben die Rechnung geprüft und senden die Gutschrift diese Woche, damit die Zahlung noch im März erfolgen kann.\n\n" * 4 +
     'Im Vertrag steht "the terms of use and this licence".', [None, "en-US", "ar-SA"]),
    ("Madame,\n\nNous avons vérifié la facture, qui a été envoyée trop tard, et nous enverrons l'avoir cette semaine.", [None, "en-US", "ar-SA"]),
    ("Según el contrato, el pago vence mañana y la información está al día.", [None, "en-US", "ar-SA"]), ("Umowa jest ważna dwa lata.", [None, "en-US", "ar-SA"]),
    ("Уважаемая госпожа, спасибо за письмо.", [None, "en-US", "ar-SA"]), ("Αγαπητή κυρία, ευχαριστούμε για το γράμμα.", ["el-GR", "en-US", "ar-SA"]),
    ("زادت مبيعات EBITDA بنسبة ٢٢٪ في مارس.", ["en-US", "en-US", "ar-SA"]), ("שלום רב, תודה על המכתב.", ["en-US", "en-US", "he-IL"]),
    ("三月三日付のお手紙ありがとうございます。", ["en-US", "ja-JP", "ar-SA"]), ("感谢您三月三日的来信。", ["en-US", None, "ar-SA"]),
    ("زادت المبيعات في مارس.\n\nThe sales of the company went up and we will pay the rest this year.", ["en-US", "en-US", "ar-SA"])])
def test_a_document_says_the_language_it_is_in_or_none(shared, text, tags):  # noqa: F811
    """A German letter was marked English (US): a red line under every word of it in Word."""
    said, bad = S.make_document(text, "note.docx")
    assert not bad, said
    assert language(next(shared.glob("*.docx"))) == tags


@pytest.mark.parametrize("text", [
    "# Invoice 2027-014\n\n**Bill to:** Müller GmbH, Zürich\n\n| Item | Quantity | Unit price |\n|---|---|---|\n| Consulting hours | 12 | $150 |\n\nPayment due: 30 days",
    "# Renée Müller, résumé\n\nSenior accountant, São Paulo\n\n- Led monthly closing at Harbor Foods\n- Managed seven junior accountants",
    "# Board meeting agenda\n\n1. Opening remarks\n2. Approval of minutes\n3. Hiring plan", "# Lunch menu\n\n- Tomato soup\n- Sautéed mushrooms, crème brûlée\n- Chocolate cake",
    "Meeting moved. New room: 4B. Bring printed budgets.", "We sold 40 units last quarter and expect 55 next quarter. Margins held at 31%.", "EBITDA 2027",
    "The café in Malmö is open, and the smörgåsbord is good."])
def test_english_with_few_small_words_stays_english(shared, text):  # noqa: F811
    """Found by the review: an invoice, a CV, an agenda and a menu lost the mark."""
    assert not S.make_document(text, "note.docx")[1]
    assert language(next(shared.glob("*.docx")))[0] == "en-US"


def test_a_research_report_says_it_too(tmp_path):
    from engines.research import library as L
    assert language(L._to_docx("# Der Markt\n\nWir haben die Zahlen geprüft.", tmp_path / "a.docx"))[0] is None
    assert language(L._to_docx("# The market\n\nThe sales of this year are up and it is good.", tmp_path / "b.docx"))[0] == "en-US"


def test_the_persons_own_file_keeps_its_language(shared):  # noqa: F811
    f = arabic(shared, "Der Vertrag läuft zwei Jahre.", cs=None, rtl=False)
    was = language(f)
    edit(f, {"op": "append_paragraph", "text": "Die Kündigung ist schriftlich."})
    assert language(f) == was == ["en-US", "en-US", "ar-SA"]


# ---------- a photo held upright ----------

def photo(f, mark=None, size=(80, 60), kind="JPEG"):
    """A photo with red at the top as it was taken, stored the way the camera's turn mark says."""
    im = Image.new("RGB", size, "blue")
    im.paste("red", (0, 0, size[0], 12))
    back = {3: Image.Transpose.ROTATE_180, 6: Image.Transpose.ROTATE_90, 8: Image.Transpose.ROTATE_270}.get(mark)
    im = im.transpose(back) if back is not None else im
    ex = Image.Exif()
    if mark:
        ex[274] = mark
    im.save(f, kind, exif=ex, dpi=(200, 200))
    return f.read_bytes()


def upright(blob, shown):
    """The picture in the file is as it was taken, has no mark left, and its box has its shape."""
    im = Image.open(io.BytesIO(blob))
    r, _g, b = im.convert("RGB").getpixel((im.width // 2, 4))
    return im.size == (60, 80) and r > 200 and b < 60 and im.getexif().get(274, 1) == 1 and abs(shown[0] / shown[1] - 60 / 80) < 0.02


def pictures(f):
    d = docx.Document(f)
    return [(d.part.related_parts[s._inline.graphic.graphicData.pic.blipFill.blip.embed].blob, (s.width, s.height)) for s in d.inline_shapes]


@pytest.mark.parametrize("mark", [3, 6, 8])
@pytest.mark.parametrize("name,kind", [("Site photo.jpg", "JPEG"), ("Site photo.png", "PNG"), ("Site photo.webp", "WEBP"), ("Site photo.tiff", "TIFF")])
def test_an_upright_photo_stands_upright(shared, mark, name, kind):  # noqa: F811
    was = photo(shared / name, mark, (60, 80), kind)
    said, bad = S.make_document(f"# Site\n\n![Gate]({name.replace(' ', '%20')})", "site.docx")
    assert not bad, said
    f = next(shared.glob("*.docx"))
    edit(f, {"op": "add_picture", "path": name})
    d = Presentation()
    s = d.slides.add_slide(d.slide_layouts[6])
    photo(shared / "flat.jpg")
    s.shapes.add_picture(str(shared / "flat.jpg"), 0, 0)
    d.save(shared / "Board.pptx")
    said, bad = S.edit_office_file(str(shared / "Board.pptx"), [{"op": "add_picture", "slide": 1, "image": name}, {"op": "swap_picture", "slide": 1, "shape": "Picture 1", "image": name}])
    assert not bad and "Not done" not in said, said
    got = pictures(f) + [(p.image.blob, (p.width, p.height)) for p in Presentation(shared / "Board.pptx").slides[0].shapes]
    assert [upright(*x) for x in got] == [True] * 4
    assert (shared / name).read_bytes() == was


@pytest.mark.parametrize("mark", [None, 1])
def test_a_photo_without_a_turn_mark_keeps_its_bytes(shared, mark):  # noqa: F811
    was = photo(shared / "a.jpg", mark)
    assert not S.make_document("![Gate](a.jpg)", "site.docx")[1]
    assert [b for b, _s in pictures(next(shared.glob("*.docx")))] == [was]


def test_a_photo_with_a_broken_mark_is_still_added(shared):  # noqa: F811
    photo(shared / "a.jpg", 6)
    (shared / "a.jpg").write_bytes((shared / "a.jpg").read_bytes().replace(b"MM\x00*", b"XX\x00*"))
    said, bad = S.make_document("![Gate](a.jpg)", "site.docx")
    assert not bad and len(pictures(next(shared.glob("*.docx")))) == 1, said


@pytest.mark.parametrize("cut", [60, 3000])
def test_a_photo_whose_end_is_missing_goes_in_as_it_is(shared, cut):  # noqa: F811
    """Found by the review: a copy broken off near its end can't be turned, and was left out of the Word file and the deck."""
    ex = Image.Exif()
    ex[274] = 6
    Image.effect_noise((400, 300), 90).convert("RGB").save(shared / "a.jpg", exif=ex)
    was = (shared / "a.jpg").read_bytes()[:-cut]
    (shared / "a.jpg").write_bytes(was)
    said, bad = S.make_document("![Gate](a.jpg)", "site.docx")
    assert not bad and "left out" not in said, said
    Presentation().save(shared / "Board.pptx")
    said, bad = S.edit_office_file(str(shared / "Board.pptx"), [{"op": "add_slide", "title": "Site"}, {"op": "add_picture", "slide": 1, "image": "a.jpg"}])
    assert not bad and "not run" not in said, said
    got = pictures(next(shared.glob("*.docx"))) + [(p.image.blob, (p.width, p.height)) for p in Presentation(shared / "Board.pptx").slides[0].shapes if p.shape_type == 13]
    assert [b for b, _s in got] == [was] * 2 and all(abs(w / h - 400 / 300) < 0.02 for _b, (w, h) in got)


def test_an_upright_photo_in_a_pdf(shared):  # noqa: F811
    import pypdfium2
    photo(shared / "a.jpg", 6, (60, 80))
    said, bad = S.make_pdf("![Gate](a.jpg)", "site.pdf")
    assert not bad, said
    page = pypdfium2.PdfDocument(next(shared.glob("*.pdf")).read_bytes())[0]
    left, bottom, right, top = next(o for o in page.get_objects() if o.type == 3).get_bounds()
    assert top - bottom > right - left
