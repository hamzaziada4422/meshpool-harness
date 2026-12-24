"""X9 and X10: a conversion gives the real reason for a file with a password, and says what it leaves out."""
import zipfile

import docx
import openpyxl
import pptx
import pytest

from meshpool_harness import convert_notes as CN
from meshpool_harness.agent import office_mcp_server as O


def _patch(p, name, old, new, extra=()):
    with zipfile.ZipFile(p) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    if name:
        assert old in parts[name]
        parts[name] = parts[name].replace(old, new, 1)
    parts.update(extra)
    with zipfile.ZipFile(p, "w") as z:
        for n, b in parts.items():
            z.writestr(n, b)


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(O._CALL, "project", str(tmp_path), raising=False)
    return tmp_path


def test_a_file_with_a_password_is_not_given_to_libreoffice(proj, monkeypatch):
    from pypdf import PdfWriter
    monkeypatch.setattr(O, "_soffice", lambda: pytest.fail("LibreOffice was asked"))
    (proj / "locked.xlsx").write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 600 + "EncryptedPackage".encode("utf-16-le"))
    w = PdfWriter()
    w.add_blank_page(100, 100)
    w.encrypt("secret")
    w.write(str(proj / "locked.pdf"))
    with zipfile.ZipFile(proj / "locked.odt", "w") as z:
        z.writestr("META-INF/manifest.xml", "<manifest:encryption-data/>")
    for name, to in (("locked.xlsx", "pdf"), ("locked.pdf", "docx"), ("locked.odt", "pdf")):
        text, failed = O.convert_document(name, to)
        assert failed and "password-protected" in text and "once more" not in text, text


def test_a_pdf_that_opens_without_a_password_is_not_called_locked(proj):
    from pypdf import PdfWriter
    w = PdfWriter()
    w.add_blank_page(100, 100)
    w.encrypt("", "owner")
    w.write(str(proj / "o.pdf"))
    assert CN.locked(proj / "o.pdf") == ""


def test_what_a_document_loses(proj):
    d = docx.Document()
    q = d.add_paragraph("The fee is ")
    d.add_comment(q.runs, "CHECK", author="Sara")
    d.save(proj / "t.docx")
    assert CN.left_out(proj / "t.docx", "pdf") == "1 comment is not in it."
    _patch(proj / "t.docx", "word/document.xml", b"</w:p>", b'<w:ins w:id="9" w:author="S"><w:r><w:t>700</w:t></w:r></w:ins>'
           b'<w:del w:id="8" w:author="S"><w:r><w:delText>500</w:delText></w:r></w:del>'
           b'<m:oMath xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"/></w:p>', {"word/vbaProject.bin": b"x"})
    text = CN.left_out(proj / "t.docx", "pdf")
    assert "2 tracked changes" in text and "deleted words still in it" in text and "1 equation may be missing" in text and "macros" in text
    assert CN.left_out(proj / "t.docx", "odt") == ""
    assert CN.left_out(proj / "t.docx", "rtf") == "The macros are not in it."


def test_what_a_deck_and_a_workbook_lose(proj):
    pr = pptx.Presentation()
    for _ in range(3):
        s = pr.slides.add_slide(pr.slide_layouts[5])
    s._element.set("show", "0")
    pr.save(proj / "h.pptx")
    assert CN.left_out(proj / "h.pptx", "pdf") == "1 hidden slide is not in it."
    s.notes_slide.notes_text_frame.text = "say hello"
    pr.save(proj / "h.pptx")
    assert "speaker notes" in CN.left_out(proj / "h.pptx", "pdf") and "first page only" in CN.left_out(proj / "h.pptx", "png")
    wb = openpyxl.Workbook()
    for _ in range(2):
        wb.create_sheet().sheet_state = "hidden"
    wb.save(proj / "b.xlsx")
    assert CN.left_out(proj / "b.xlsx", "pdf") == "2 hidden sheets are not in it." and CN.left_out(proj / "b.xlsx", "ods") == ""


def test_the_sentence_comes_with_the_saved_file(proj, monkeypatch):
    from pathlib import Path

    from meshpool_harness import lo_session

    def fake(exe, src, to, outdir, timeout, infilter=""):
        out = Path(outdir) / (Path(src).stem + "." + to)
        out.write_bytes(b"%PDF-1.4")
        return out
    monkeypatch.setattr(lo_session, "convert", fake)
    monkeypatch.setattr(O, "_soffice", lambda: "soffice")
    wb = openpyxl.Workbook()
    wb.save(proj / "m.xlsm")
    _patch(proj / "m.xlsm", "", b"", b"", {"xl/vbaProject.bin": b"x"})
    text, failed = O.convert_document("m.xlsm", "xlsx")
    assert not failed and text.endswith("m.xlsx\nTell the user: The macros are not in it.")
    wb.save(proj / "n.xlsx")
    assert O.convert_document("n.xlsx", "pdf")[0].endswith("n.pdf")
