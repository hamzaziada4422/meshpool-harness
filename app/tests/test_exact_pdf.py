"""Words changed where they stand in a PDF: the figure asked for changes, every other word, page and font stays, and the
old figure is not left behind in the file. Invented company."""
from __future__ import annotations

import pypdf
import pytest

from meshpool_harness.agent import office_mcp_server as O


@pytest.fixture()
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    return tmp_path


def pdf(proj, *pages, font="Helvetica", ttf=None, name="Letter.pdf"):
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas
    if ttf:
        pdfmetrics.registerFont(TTFont("Own", ttf))
        font = "Own"
    c = canvas.Canvas(str(proj / name))
    for lines in pages:
        c.setFont(font, 12)
        for i, ln in enumerate(lines):
            c.drawString(72, 720 - 22 * i, ln)
        c.rect(60, 500, 300, 40)
        c.showPage()
    c.save()
    return proj / name


def text(p, page=0):
    return [x.strip() for x in pypdf.PdfReader(str(p)).pages[page].extract_text().split("\n") if x.strip()]


def edit(p, *ops):
    return O.edit_office_file(p.name, [dict(o) for o in ops])


TERMS = ["Harbour Lane Storage Ltd", "The facility is EUR 12,500,000 at 5.25% per year.", "Fee 1,500 and total 11,500"]


def test_a_figure_changes_and_the_rest_of_the_pages_stays(proj):
    p = pdf(proj, TERMS, ["Covenants", "Net debt / EBITDA below 3.50x"])
    was = pypdf.PdfReader(str(p))
    second, rect = was.pages[1].get_contents().get_data(), was.pages[0].get_contents().get_data().count(b" re")
    msg, err = edit(p, {"op": "replace_text", "find": "5.25%", "replace": "5.75%"}, {"op": "replace_text", "find": "1,500", "replace": "2,000"})
    assert not err and "Not done" not in msg, msg
    assert text(p) == [TERMS[0], TERMS[1].replace("5.25%", "5.75%"), "Fee 2,000 and total 11,500"]
    now = pypdf.PdfReader(str(p))
    assert now.pages[1].get_contents().get_data() == second and now.pages[0].get_contents().get_data().count(b" re") == rect
    assert now.pages[0]["/Resources"]["/Font"].keys() == was.pages[0]["/Resources"]["/Font"].keys()
    every = b"".join(o.get_object().get_data() for o in (pypdf.generic.IndirectObject(i, 0, now) for i in range(1, now.trailer["/Size"]))
                     if isinstance(o.get_object(), pypdf.generic.StreamObject)).replace(b"\\056", b".")

    def there(figure):
        return figure in every or figure.hex().encode() in every
    assert there(b"5.75") and not there(b"5.25")                          # the old rate is not kept in the file


def test_a_figure_in_a_font_of_its_own_and_in_french(proj):
    ttf = next((x for x in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf")
                if __import__("os").path.exists(x)), None)
    if not ttf:
        pytest.skip("no TrueType font here")
    p = pdf(proj, ["Entrepôts du Quai SAS", "Croissance des loyers 3,0 % à compter de 2027", "Marge 2,5 %"], ttf=ttf)
    msg, err = edit(p, {"op": "replace_text", "find": "loyers 3,0 %", "replace": "loyers 2,5 %"})
    assert not err and text(p) == ["Entrepôts du Quai SAS", "Croissance des loyers 2,5 % à compter de 2027", "Marge 2,5 %"], (msg, text(p))
    was = p.read_bytes()
    msg, err = edit(p, {"op": "replace_text", "find": "Marge", "replace": "\u0645\u0631\u0633\u0649"})
    assert err and "no letters" in msg and p.read_bytes() == was


def test_words_that_are_not_there_and_words_inside_others_leave_the_file_byte_for_byte(proj):
    p = pdf(proj, TERMS)
    was = p.read_bytes()
    for find, said in (("5.35% per year", "5.25% per year"), ("500", "inside longer")):
        msg, err = edit(p, {"op": "replace_text", "find": find, "replace": "7"})
        assert err and said in msg and p.read_bytes() == was, msg
    msg, err = edit(p, {"op": "replace_text", "find": "Fee", "replace": "Fees", "page": 4})
    assert err and "no page" in msg and p.read_bytes() == was


def test_a_signed_pdf_is_left_as_it_is(proj):
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject, TextStringObject
    p = pdf(proj, TERMS)
    w = pypdf.PdfWriter(clone_from=str(p))
    sig = w._add_object(DictionaryObject({NameObject("/FT"): NameObject("/Sig"), NameObject("/T"): TextStringObject("Signature"),
                                          NameObject("/V"): DictionaryObject({NameObject("/Type"): NameObject("/Sig")})}))
    w._root_object[NameObject("/AcroForm")] = DictionaryObject({NameObject("/Fields"): ArrayObject([sig])})
    w.write(str(p))
    was = p.read_bytes()
    msg, err = edit(p, {"op": "replace_text", "find": "5.25%", "replace": "5.75%"})
    assert err and "signed" in msg and p.read_bytes() == was
