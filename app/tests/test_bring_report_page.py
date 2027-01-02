"""'Add a page' to a contract or a report in PDF: the page is made in the report's size and put in, and every other page is
exactly what it was. make_pdf(insert_into, after) writes a new file; the one the person brought is never written over."""
from __future__ import annotations

import hashlib
import re

import pytest

from tests import bring_files as BF
from meshpool_harness.agent import office_mcp_server as O
from meshpool_harness.agent import toolset as TS

PAGE = "# Prices\n\nThe Buyer pays EGP 900 for each pallet.\n\n| Goods | EGP |\n|---|---|\n| Pallet | 900 |\n"


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(O._CALL, "project", str(tmp_path), raising=False)
    monkeypatch.setattr(O, "_soffice", lambda: "")                # none of this needs LibreOffice
    return tmp_path


def _sha(p) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _insert(proj, name: str, after: int):
    was = _sha(proj / name)
    said, failed = O.make_pdf(PAGE, "with prices.pdf", insert_into=name, after=after)
    assert not failed, said
    assert _sha(proj / name) == was
    from pypdf import PdfReader
    new = [p for p in proj.glob("*.pdf") if p.name != name]
    assert len(new) == 1
    return PdfReader(str(proj / name)), PdfReader(str(new[0])), said


@pytest.mark.parametrize("size", [(595, 842), (612, 792), (842, 595)], ids=["A4", "Letter", "landscape"])
def test_a_page_is_put_in_and_the_others_stay_as_they_were(proj, size):
    BF.contract(proj / "contract.pdf", 4, size)
    old, new, _ = _insert(proj, "contract.pdf", 2)
    assert len(new.pages) == 5 and "EGP 900" in new.pages[2].extract_text()
    kept = [p for i, p in enumerate(new.pages) if i != 2]
    assert [p.get_contents().get_data() for p in kept] == [p.get_contents().get_data() for p in old.pages]
    assert [round(float(x)) for x in new.pages[2].mediabox[2:]] == list(size)


def test_fields_links_and_bookmarks_still_work(proj):
    from pypdf import PdfReader, PdfWriter
    from pypdf.annotations import Link
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(proj / "f0.pdf"), pagesize=(595, 842))
    for n in range(3):
        c.drawString(60, 780, f"Form page {n + 1}")
        if n == 2:
            c.acroForm.textfield(name="buyer", value="Nile Foods", x=60, y=700, width=200, height=20)
        c.showPage()
    c.save()
    w = PdfWriter(clone_from=PdfReader(str(proj / "f0.pdf")))
    w.add_outline_item(title="The buyer", page_number=2)
    w.add_annotation(0, Link(rect=(60, 770, 160, 790), target_page_index=2))
    w.write(str(proj / "form.pdf"))
    (proj / "f0.pdf").unlink()
    _, new, _ = _insert(proj, "form.pdf", 1)
    assert new.get_fields()["buyer"].value == "Nile Foods"
    assert new.get_destination_page_number(new.outline[0]) == 3 and "Form page 3" in new.pages[3].extract_text()
    dest = new.pages[0]["/Annots"][0].get_object()
    goes = (dest.get("/Dest") or dest["/A"]["/D"])[0]
    assert goes.get_object() == new.pages[3].get_object()


def test_a_signed_file_is_said_to_lose_its_signature(proj):
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject, TextStringObject
    w = PdfWriter(clone_from=PdfReader(BF.io.BytesIO(BF._contract_bytes(2))))
    sig = w._add_object(DictionaryObject({NameObject("/Type"): NameObject("/Sig"), NameObject("/Filter"): NameObject("/Adobe.PPKLite"),
                                          NameObject("/ByteRange"): ArrayObject([NumberObject(0)] * 4)}))
    field = w._add_object(DictionaryObject({NameObject("/FT"): NameObject("/Sig"), NameObject("/T"): TextStringObject("Signature1"), NameObject("/V"): sig}))
    w._root_object[NameObject("/AcroForm")] = DictionaryObject({NameObject("/Fields"): ArrayObject([field]), NameObject("/SigFlags"): NumberObject(3)})
    w.write(str(proj / "signed.pdf"))
    _, _, said = _insert(proj, "signed.pdf", 1)
    assert re.search(r"(?i)signature", said) and "original" in said, said


def test_a_file_that_is_not_signed_hears_nothing_about_it(proj):
    BF.contract(proj / "contract.pdf", 2)
    assert "signature" not in _insert(proj, "contract.pdf", 1)[2].lower()


@pytest.mark.parametrize("ask", ["add a page about pricing", "insert a page on prices after page 2", "أضف صفحة عن الأسعار"])
def test_the_tool_for_a_page_is_offered(ask):
    assert "pdf" in TS.kinds(f"{ask}\n\nAttached files (in the project folder): contract.pdf")


def test_a_question_about_a_page_offers_nothing_new():
    assert "pdf" not in TS.kinds("what does the page on prices say?\n\nAttached files (in the project folder): contract.pdf")
