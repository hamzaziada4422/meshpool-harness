"""Files that are not what a person thinks they attached, and old or odd ones that can be read after all: a sign-in page saved as a PDF,
a download that did not finish, a link to a Google file, Office's own helper file, .doc and .ppt, a Word file whose text is a page put into it."""
import shutil
import zipfile

import pytest

from meshpool_harness import docread, office_runtime
from meshpool_harness import docread_more as M
from tests import bring_files as BF

needs_office = pytest.mark.skipif(not office_runtime.find_soffice(), reason="needs LibreOffice")
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


@pytest.fixture(autouse=True)
def _no_cache(monkeypatch):
    monkeypatch.setenv("MH_DOC_CACHE", "0")


def both(p):
    """What the person hears, and what the model reads."""
    return " ".join(map(str, M.for_person(p))), str(docread.extract(p))


# ---------------------------------------------------------------- not the file, but something in its place
SIGN_IN = "<!DOCTYPE html><html><head><title>Sign in to your account</title></head><body><form>Sign in to SharePoint</form></body></html>"


@pytest.mark.parametrize("name, body, wanted", [
    ("Deck.pptx.crdownload", "PK\x03\x04 half of it", "did not finish"),
    ("Report.pdf.part", "%PDF-1.7 half", "did not finish"),
    ("model.gsheet", '{"url":"https://docs.google.com/open?id=1abc","doc_id":"1abc"}', "download it as Excel"),
    ("notes.gdoc", '{"doc_id":"1abc"}', "download it as Word"),
    ("pack.gslides", '{"doc_id":"1abc"}', "download it as PowerPoint"),
    ("~$budget 2026.xlsx", "\x04Mona" + " " * 160, "Attach the document itself"),
])
def test_a_file_in_the_place_of_another_is_said_with_what_to_do(tmp_path, name, body, wanted):
    p = tmp_path / name
    p.write_bytes(body.encode("latin-1"))
    person, model = both(p)
    assert wanted in person and wanted in model and name in person
    assert "damaged" not in person and "web page" not in person


@pytest.mark.parametrize("name, body", [
    ("How to sign in.pdf", "<html><head><title>How to sign in</title></head><body>" + "<p>First open the portal and wait for the code.</p>" * 90 + "</body></html>"),
    ("export.xls", "<html><head><title>Log in times</title></head><body><table>" + "<tr><td>Mona</td><td>08:10</td></tr>" * 9 + "</table></body></html>"),
    ("notes.html", SIGN_IN),
    ("~notes.txt", "a note of mine"),
    ("audit.xls", "<html><head><title>Sign-in log</title></head><body><table><tr><th>User</th><th>Time</th></tr><tr><td>Mona</td><td>09:12</td></tr>"
                  "<tr><td>Ali</td><td>09:20</td></tr></table></body></html>"),
    ("Weekly.xls", "<html><head><title>Login activity report</title></head><body><table><tr><td>User</td><td>Sign in</td></tr><tr><td>Mona</td><td>12</td>"
                   "</tr></table></body></html>"),
    ("one.xls", "<html><title>Authentication costs</title><table><tr><td>Month</td><td>EGP</td></tr><tr><td>May</td><td>1,200</td></tr></table></html>"),
    ("ended.xls", "<html><body><form>Session ended. Log in again <input type='password'></form><table><tr><td>May</td><td>1,200</td></tr>"
                  "<tr><td>June</td><td>980</td></tr></table></body></html>"),
    ("Login policy.doc", "<html><head><title>Login</title></head><body><h1>Login</h1><p>The key costs EGP 400 a month, and each branch pays for its own "
                         "keys from March on.</p></body></html>"),
    ("wiki.doc", "<html><head><title>Fees</title></head><body><form><input type='password'></form>" + "<p>The fee of each branch is set once a year.</p>" * 20
                 + "</body></html>"),
])
def test_a_real_page_or_note_is_not_taken_for_one(tmp_path, name, body):
    p = tmp_path / name
    p.write_text(body)
    person, model = both(p)
    for word in ("not the file itself", "All the words in it were read", "helper file", "did not finish"):
        assert word not in person and word not in model


def _page(title, body):
    return f"<html><head><title>{title}</title></head><body>{body}</body></html>"


@pytest.mark.parametrize("name, body, says", [
    ("Q3 pack.pdf", SIGN_IN, "Sign in to SharePoint"),
    ("Budget.xlsx", '<html><body><form action="/x"><input name="u"><input type="password"></form></body></html>', ""),
    ("Deck.pptx", "<html><head><title>Example Corp - Log in</title></head><body>Please wait</body></html>", "Please wait"),
    ("Board.pptx", "<html><body><table><tr><td>User</td><td><input name=u></td></tr><tr><td>Password</td><td><input type=password></td></tr></table></body></html>", "User"),
    ("Costs.xlsx", "<html><head><title>Sign in - Example</title><script>var a = '" + "x " * 900 + "'</script></head><body>You are being sent on</body></html>", "You are being sent on"),
    ("Q3 table.pdf", _page("Sign in to your account", "<form><table><tr><td>Home</td><td>Help</td></tr><tr><td>English</td><td>Arabic</td></tr><tr><td>User</td><td><input name=u></td></tr>"
                           "<tr><td>Password</td><td><input type=password></td></tr></table></form>"), "Password"),
    ("Q4 pack.xlsx", _page("Session expired", "<p>Your session has expired. Please log in again to download this file.</p>"), "Your session has expired"),
    ("Q5 pack.xlsx", _page("Access denied", "<h1>403 Forbidden</h1><p>You do not have permission to download this file.</p>"), "403 Forbidden"),
    ("sso.xlsx", _page("Working...", "<form method=post action='https://login.example.com/saml'><input type=hidden name=SAMLRequest value=x><noscript><p>Script is disabled. "
                       "Click Submit to continue.</p><input type=submit value=Submit></noscript></form>"), "Click Submit to continue"),
    ("expired.pdf", "<?xml version='1.0'?><Error><Code>AccessDenied</Code><Message>Request has expired</Message></Error>", "Request has expired"),
    ("json.pptx", '{"error":"link expired","code":410}', "link expired"),
    ("memo.docx", _page("Memo", "<p>The rent of the Tanta shop is EGP 48,000 a month from 1 May 2027.</p>"), "EGP 48,000 a month"),
    ("arabic.docx", _page("تسجيل الدخول", "<p>انتهت الجلسة</p>"), "انتهت الجلسة"),
    ("portal.xls", _page("Payroll portal", '<form action="/login"><input type=text name=u><input type=password name=p><button>Go</button></form><p>Session ended</p>'), "Session ended"),
])
def test_a_short_page_in_the_place_of_a_file_is_said_and_what_it_says_is_passed_on(tmp_path, name, body, says):
    """No words are looked for: refusals and expired links got the advice to rename them to .html, and a page about a guest network was not read
    because of its title. One sentence is true of them all, also of a memo that is all there: it was called a refused download."""
    p = tmp_path / name
    p.write_text(body, encoding="utf-8")
    person, model = both(p)
    what = "a short web page" if "<html" in body.lower() else "a short answer from a website"
    assert person == (f"{name} is really {what}, not a {p.suffix} file. All the words in it were read. If you expected more, download it again and "
                      "attach the new copy.")
    assert says in model and person in model and "Nothing in this file was read" not in M.for_model(docread.extract(p))
    assert "var a" not in model


@pytest.mark.parametrize("name, body, holds", [
    ("wifi.doc", _page("Sign in to the guest network", "<p>Ask at the desk for the code.</p>"), "Ask at the desk"),
    ("erp.xls", _page("Trial balance", "<form>Log in as <input type=password name=x></form><table><tr><td>4001 Rent</td><td>1200.00</td></tr></table>"), "1200.00"),
    ("Login.xls", _page("Login", "<table><tr><td>Attempts</td><td>1,204</td></tr></table>"), "1,204"),
    ("one total.xls", _page("Sales", "<form method=post><input type=hidden name=v value=1><table><tr><th>May</th><td>1,200</td></tr></table></form>"), "1,200"),
    ("report.xlsx", _page("Report", "<table><tr><td>Cash</td><td>100</td></tr></table>"), "100"),
    ("staff.xlsx", _page("Staff", "<table><tr><td>Name</td><td>Branch</td></tr><tr><td>Mona</td><td>Cairo</td></tr><tr><td>Ali</td><td>Giza</td></tr></table>"), "Giza"),
    ("How to log in.doc", _page("How to log in", "<p>Use your badge.</p>"), "Use your badge"),
    ("names.xlsx", _page("Staff", "<table><tr><th>Name</th><th>Status</th></tr><tr><td>Mona</td><td>Paid</td></tr></table>"), "| Mona | Paid |"),
    ("shops.xls", _page("", "<form id=aspnetForm><input type=hidden name=v value=1><table><tr><th>Site</th></tr><tr><td>Giza</td></tr></table></form>"), "| Giza |"),
    ("items.xlsx", "Item,Amount\nRent,500\n", "500"),
    ("budget.xls", "Item\tAmount\nRent\t500\n", "500"),
])
def test_a_right_export_or_note_is_read_and_not_called_a_page_in_its_place(tmp_path, name, body, holds):
    p = tmp_path / name
    p.write_text(body)
    person, model = both(p)
    assert holds in model and "All the words in it were read" not in person + model


def test_a_finished_file_that_kept_the_name_of_a_download_is_read(tmp_path):
    import openpyxl
    from reportlab.pdfgen import canvas
    wb = openpyxl.Workbook()
    wb.active.append(["Cash", 41250])
    wb.save(tmp_path / "book.xlsx")
    whole = (tmp_path / "book.xlsx").read_bytes()
    c = canvas.Canvas(str(tmp_path / "a.pdf"))
    c.drawString(72, 700, "The fee is EGP 41250")
    c.save()
    pdf = (tmp_path / "a.pdf").read_bytes()
    for name, blob, there in (("book.xlsx.download", whole, True), ("Unconfirmed 123.crdownload", whole, True), ("memo.pdf.part", pdf, True), ("x.pdf.crdownload", pdf, True),
                              ("cut.xlsx.download", whole[:-60], False), ("cut.pdf.part", pdf[:-40], False), ("half.csv.part", b"a,b\n1,2\n", False)):
        p = tmp_path / name
        p.write_bytes(blob)
        person, model = both(p)
        assert ("41250" in model) is there and ("did not finish" in person + model) is not there, (name, person, model[:200])
    assert "Excel workbook" in both(tmp_path / "book.xlsx.download")[0]


def test_the_new_sentences_are_in_both_languages():
    import json
    from pathlib import Path
    there = Path(docread.__file__).parent / "ui" / "strings"
    en, ar = (json.loads((there / f"{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar"))
    for k in ("unfinished", "google_link", "helper", "web_page"):
        assert "{name}" in en["read." + k] and "{name}" in ar["read." + k] and "\u2014" not in en["read." + k]


# ---------------------------------------------------------------- tags in the first cell are no web page
def test_a_table_about_tags_is_a_table(tmp_path):
    p = tmp_path / "html first.csv"
    p.write_text("<html>,page\n<b>,bold\n")
    person, model = both(p)
    assert not person and "2 rows x 2 columns" in model and "<b> | bold" in model
    q = tmp_path / "export.csv"
    q.write_text("<html><body><table><tr><td>Item</td><td>Amount</td></tr><tr><td>Rent</td><td>500</td></tr></table></body></html>")
    assert "web page" in both(q)[0]


# ---------------------------------------------------------------- an .xls that is text
def test_a_text_xls_says_how_it_writes_figures(tmp_path):
    p = tmp_path / "SAP export.xls"
    p.write_text("G/L\tDate\tText\tAmount\n400100\t03.04.2026\tRent\t125.000,00\n400100\t05.04.2026\tRefund\t12.500,00-\n", encoding="utf-16")
    model = both(p)[1]
    assert "decimals with a comma" in model and '"12.500,00-" is -12500' in model
    q = tmp_path / "plain.xls"
    q.write_text("Item\tFrom\tAmount\nRent\t2024-\t1,250.00\nPower\t2025-\t980.50\n")
    assert "decimals with a comma" not in both(q)[1]


# ---------------------------------------------------------------- old Word and PowerPoint files
@needs_office
def test_an_old_word_or_powerpoint_file_is_read(tmp_path):
    from meshpool_harness import pdf_deck
    import docx
    from pptx import Presentation
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[1])
    s.shapes.title.text, s.placeholders[1].text = "Output rose 6% in the year", "The second kiln started in May"
    prs.save(tmp_path / "new.pptx")
    d = docx.Document()
    d.add_paragraph("The Buyer pays within 45 days.")
    d.save(tmp_path / "new.docx")
    for new, old in (("new.pptx", "plant review.ppt"), ("new.docx", "agreement.doc")):
        p = tmp_path / old
        shutil.copyfile(pdf_deck._office(tmp_path / new, p.suffix[1:]), p)
        person, model = both(p)
        assert not person and model.startswith(f"# {old}\n") and "soffice" not in model and "Nothing in this file was read" not in model
        assert ("Output rose 6% in the year" if new.endswith("pptx") else "The Buyer pays within 45 days.") in model


def test_an_old_file_without_libreoffice_gets_one_sentence_and_no_command(tmp_path, monkeypatch):
    monkeypatch.setattr(office_runtime, "find_soffice", lambda *a, **k: None)
    p = tmp_path / "a.ppt"
    p.write_bytes(BF.ole("PowerPoint Document", data=b"\x0f\x00\xe8\x03" + b"slides" * 9))
    person, model = both(p)
    assert "save it as .pptx" in person and "PowerPoint" in person and "soffice" not in person + model and "LibreOffice" not in person


# ---------------------------------------------------------------- a Word file whose text is another file put into it
# the types that the Open XML SDK gives such parts (AlternativeFormatImportPartType)
TYPES = {"docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml", "htm": "text/html", "mht": "message/rfc822",
         "rtf": "application/rtf", "txt": "text/plain", "dat": "application/xhtml+xml"}


def _with_chunk(p, name, blob, external=False, default=False):
    import docx
    base = p.with_name("base.docx")
    docx.Document().save(base)
    with zipfile.ZipFile(base) as a, zipfile.ZipFile(p, "w") as b:
        for n in a.namelist():
            d = a.read(n)
            if n == "word/document.xml":
                d = d.replace(b"<w:body>", f'<w:body><w:altChunk xmlns:r="{R}" r:id="rId99"/>'.encode())
            if n == "word/_rels/document.xml.rels":
                mode = ' TargetMode="External"' if external else ""
                d = d.replace(b"</Relationships>", f'<Relationship Id="rId99" Type="{R}/aFChunk" Target="{name}"{mode}/></Relationships>'.encode())
            if n == "[Content_Types].xml" and not external:
                ext = name.rsplit(".", 1)[-1]
                kind = TYPES[ext]
                d = d.replace(b"</Types>", (f'<Default Extension="{ext}" ContentType="{kind}"/></Types>' if default else
                                            f'<Override PartName="/word/{name}" ContentType="{kind}"/></Types>').encode())
            b.writestr(n, d)
        if not external:
            b.writestr("word/" + name, blob)
    return p


def _inner_docx(tmp_path):
    import docx
    d = docx.Document()
    d.add_paragraph("The fee is EGP 40,000 a month.")
    d.save(tmp_path / "inner.docx")
    return (tmp_path / "inner.docx").read_bytes()


PAGE = "<html><body><h1>Supply agreement</h1><p>The fee is EGP 40,000 a month.</p></body></html>"
MHT = ("MIME-Version: 1.0\r\nContent-Type: multipart/related; boundary=\"B\"\r\n\r\n--B\r\nContent-Type: text/html; charset=\"utf-8\"\r\n\r\n"
       + PAGE + "\r\n--B--\r\n")


def test_the_type_of_the_inner_word_file_may_stand_for_its_ending(tmp_path):
    p = _with_chunk(tmp_path / "a.docx", "afchunk.docx", _inner_docx(tmp_path), default=True)
    person, model = both(p)
    assert not person and "EGP 40,000" in model and "damaged" not in model


@pytest.mark.parametrize("name, blob", [
    ("afchunk.htm", PAGE.encode()), ("afchunk.dat", PAGE.encode()), ("afchunk.mht", MHT.encode()),
    ("afchunk.rtf", rb"{\rtf1\ansi The fee is EGP 40,000 a month.}"), ("afchunk.txt", b"The fee is EGP 40,000 a month."), ("afchunk.docx", None)])
def test_the_text_of_a_document_put_into_a_word_file_is_read(tmp_path, name, blob):
    p = _with_chunk(tmp_path / "contract.docx", name, blob or _inner_docx(tmp_path))
    person, model = both(p)
    assert not person and "The fee is EGP 40,000 a month." in model and "no text in it" not in model


def test_a_put_in_part_that_cannot_be_read_is_named_and_never_called_empty(tmp_path):
    p = _with_chunk(tmp_path / "a.docx", "afchunk.docx", b"PK\x03\x04 broken")
    q = _with_chunk(tmp_path / "b.docx", "terms.htm", b"", external=True)
    for f, name in ((p, "afchunk.docx"), (q, "terms.htm")):
        person, model = both(f)
        assert not person and "no text in it" not in model and name in model and "A part of this document" in model


def test_an_empty_word_file_is_still_called_empty(tmp_path):
    import docx
    docx.Document().save(tmp_path / "blank.docx")
    person, model = both(tmp_path / "blank.docx")
    assert "no text in it" in person and "no text in it" in model


@pytest.mark.parametrize("body, end", [
    ("Item\tPlace\tAmount\n4001\tRent\t1,200.00\n4002\tPower, gas\t300.50\n", ""), ("Item|Amount\nRent|1,200\nPower|300\n", ""),
    ("Item,Amount\nRent,1200\nPower,300\n", ".csv"), ("Item;Amount\nRent;1200\nPower;300\n", ".csv")])
def test_only_text_that_is_cut_at_commas_is_to_be_renamed_csv(tmp_path, body, end):
    """Tabbed text named .csv breaks inside its figures: "1,200.00" becomes two cells."""
    (tmp_path / "export.xls").write_text(body)
    person, _ = both(tmp_path / "export.xls")
    assert "is really plain text" in person and ("rename it to end in .csv" in person if end else "rename" not in person), person
