"""PR 6, A1: figures from a file that could not be read, or that the check did not know as a file, are not called "not in
your files" (found.md c10, c13), and a file in an old encoding reaches the model as its own words (c4). No network, no OCR:
the checking model is a script that calls a figure supported only when the text it was given holds it."""
import json
import re
import struct
import zipfile
from pathlib import Path

import pytest

from meshpool_harness import docread, ocr
from meshpool_harness.agent import core, honesty as H, preload

BOOK = ["Start of year £2,318.40", "Hall hire £412.75", "Match fees £1,964.10"]      # what stands on the photo


@pytest.fixture(autouse=True)
def _env(tmp_path_factory, monkeypatch):
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    monkeypatch.setattr(ocr, "available", lambda: False)                    # as on the Mac, on every machine
    monkeypatch.setattr(core, "SESSIONS", tmp_path_factory.mktemp("sessions"))
    monkeypatch.delenv("MESHPOOL_API_KEY", raising=False)
    H.new_turn()


# ---------- files -----------------------------------------------------------------------------------------------------
def photo(path, lines=BOOK):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (900, 400), "white")
    for i, x in enumerate(lines):
        ImageDraw.Draw(im).text((40, 40 + 60 * i), x, fill="black")
    im.save(str(path))
    return path


def scan(path, tmp):
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path), pagesize=(595, 842))
    c.drawImage(str(photo(tmp / "_page.png")), 40, 400, 500, 222)
    c.save()
    (tmp / "_page.png").unlink()
    return path


def locked(path):
    from pypdf import PdfWriter
    from reportlab.pdfgen import canvas
    plain = path.with_name("_plain.pdf")
    c = canvas.Canvas(str(plain))
    c.drawString(72, 700, BOOK[0].replace("£", "GBP "))
    c.save()
    w = PdfWriter(clone_from=str(plain))
    w.encrypt("secret", algorithm="RC4-128")
    w.write(str(path))
    plain.unlink()
    return path


def memo(path, lines):
    import docx
    d = docx.Document()
    for x in lines:
        d.add_paragraph(x)
    d.save(str(path))
    return path


def msg(path, text):
    """The smallest Outlook file: one stream with the words of the mail. Long enough to need no mini stream."""
    data = (text + " " * 2100).encode("utf-16-le")
    data += b" \0" * ((-len(data) % 512) // 2)
    n = len(data) // 512
    head = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(16) + struct.pack("<5H", 0x3E, 3, 0xFFFE, 9, 6) + bytes(6) \
        + struct.pack("<9I", 0, 1, 1, 0, 4096, 0xFFFFFFFE, 0, 0xFFFFFFFE, 0) + struct.pack("<109I", 0, *[0xFFFFFFFF] * 108)
    fat = [0xFFFFFFFD, 0xFFFFFFFE, *range(3, n + 2), 0xFFFFFFFE]

    def entry(name, kind, child, start, size):
        raw = (name + "\0").encode("utf-16-le")
        return raw.ljust(64, b"\0") + struct.pack("<HBB3I", len(raw), kind, 1, 0xFFFFFFFF, 0xFFFFFFFF, child) + bytes(36) \
            + struct.pack("<IQ", start, size)
    folder = entry("Root Entry", 5, 1, 0xFFFFFFFE, 0) + entry("__substg1.0_1000001F", 2, 0xFFFFFFFF, 2, len(data))
    path.write_bytes(head + struct.pack("<128I", *fat, *[0xFFFFFFFF] * (128 - len(fat))) + folder.ljust(512, b"\0") + data)
    return path


def xls(path, rows):
    """An old binary Excel sheet (BIFF2): words and numbers."""
    out = struct.pack("<4H", 9, 4, 2, 0x10)
    for r, row in enumerate(rows):
        for c, v in enumerate(row):
            if isinstance(v, str):
                out += struct.pack("<4H3xB", 4, 8 + len(v), r, c, len(v)) + v.encode("latin-1")
            else:
                out += struct.pack("<4H3xd", 3, 15, r, c, v)
    path.write_bytes(out + struct.pack("<2H", 10, 0))
    return path


def odf(path, body):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("content.xml", '<?xml version="1.0"?><office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
                   'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0">'
                   f"<office:body>{body}</office:body></office:document-content>")
    return path


# ---------- the check -------------------------------------------------------------------------------------------------
def honest(system, user):
    """A checking model that tells the truth about the text it is given."""
    figs, docs = user.split("\n\nSource documents:\n", 1)
    items = []
    for i, line in re.findall(r"(?m)^\[(\d+)\] (.*)$", figs):
        nums = re.findall(r"\d[\d,.]*\d", line)
        items.append({"id": int(i), "status": "sourced" if nums and all(n in docs for n in nums) else "unsupported", "source": ""})
    return json.dumps({"items": items})


def check(root, made, sent=(), lang="en", there=None):
    H.new_turn()
    return H.verify_turn(root, [str(p) for p in (made if isinstance(made, list) else [made])], [], "Here are the accounts.", chat=honest, lang=lang, sent=list(sent), there=there)["line"]


def accused(line):
    return "in your files" in line or "ملفاتك" in line


def _one(d, tmp):
    return [photo(d / "cash book page.jpg")]


def _two(d, tmp):
    return [photo(d / "cash book page.jpg"), photo(d / "bank slip.png", BOOK[1:])]


def _scan(d, tmp):
    return [scan(d / "cash book.pdf", tmp)]


def _mixed(d, tmp):
    (d / "fees.csv").write_text("Item,Amount\nMatch fees,1964.10\n", encoding="utf-8")
    return [d / "fees.csv", photo(d / "cash book page.jpg", BOOK[:2])]


def _locked(d, tmp):
    return [locked(d / "statement.pdf")]


def _damaged(d, tmp):
    (d / "accounts.docx").write_bytes(b"PK\x03\x04" + b"cut off in the middle" * 20)
    return [d / "accounts.docx"]


@pytest.mark.parametrize("files", [_one, _two, _scan, _mixed, _locked, _damaged])
@pytest.mark.parametrize("where", ["sent", "folder"])
def test_a_file_that_could_not_be_read_accuses_nobody(tmp_path, files, where):
    chat, box = tmp_path / "chat", tmp_path / "box"
    chat.mkdir(), box.mkdir()
    sent = files(box if where == "sent" else chat, tmp_path)
    line = check(chat, memo(chat / "Club accounts 2026.docx", BOOK), sent if where == "sent" else ())
    assert not accused(line), line


def test_nor_in_arabic(tmp_path):
    line = check(tmp_path, memo(tmp_path / "الحساب.docx", ["الرصيد 2,318.40"]), [photo(tmp_path / "صورة.jpg")], lang="ar")
    assert not accused(line), line


def test_a_scan_the_model_failed_to_read_accuses_nobody(tmp_path, monkeypatch):
    """With a model set up the reader words it differently: "(scanned, could not be read)"."""
    from meshpool_harness import scanread as SR

    def read_pdf(p, infos=None, **k):
        doc = SR.DocRead(str(p), infos)
        doc.pages = {0: SR.PageData(index=0, error="the model could not read the page (URLError)")}
        return doc
    monkeypatch.setattr(SR, "read_pdf", read_pdf)
    pdf = scan(tmp_path / "cash book.pdf", tmp_path)
    assert "could not be read" in docread.extract(pdf)
    line = check(tmp_path, memo(tmp_path / "Club accounts 2026.docx", BOOK), [pdf])
    assert not accused(line), line


def test_the_whole_turn_accuses_nobody_over_a_photo_nobody_could_read(tmp_path, monkeypatch):
    """Stan's case: the photo is sent with the message, the figures of the finished file are all on it."""
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    chat = tmp_path / "chat"
    chat.mkdir()
    pic = photo(tmp_path / "cash book page.jpg")
    made = memo(chat / "Club accounts 2026.docx", BOOK)
    a = core.Agent(str(chat), emit=lambda e: None, mode="auto", sessions_dir=str(tmp_path / "s"))
    a.messages = [{"role": "user", "content": "need accounts for the agm\n[The user attached an image: 'cash book page.jpg'. It is shown "
                                              f"to you with this message and saved at: {pic}]"}]
    a.ws.turn_files = {str(made)}
    monkeypatch.setattr(H, "_chat", lambda system, user, model="": honest(system, user))
    said = a._claims_gate({"msg0": 0, "t0": 0}, "The accounts are on one sheet.")
    assert not accused(said) and said.startswith("The accounts are on one sheet.\n\nI could not compare some figures in Club accounts 2026.docx "
                                                 "with your files, because the automatic comparison could not read all of cash book page.jpg")


def _pasted(d, tmp, size=(1600, 900), rows=200):
    """A Word file with the photo of the page in it, and a sentence above it."""
    import docx
    import random
    from PIL import Image
    im = Image.new("L", size)
    rnd = random.Random(1)
    im.putdata([rnd.randrange(256) if i // size[0] < rows else 255 for i in range(size[0] * size[1])])
    im.save(str(tmp / "_p.png"))
    f = docx.Document()
    f.add_paragraph("Here is the page from the cash book.")
    f.add_picture(str(tmp / "_p.png"))
    f.save(str(d / "from the treasurer.docx"))
    (tmp / "_p.png").unlink()
    return [d / "from the treasurer.docx"]


def test_photos_pasted_into_word_accuse_nobody(tmp_path):
    chat, box = tmp_path / "chat", tmp_path / "box"
    chat.mkdir(), box.mkdir()
    line = check(chat, memo(chat / "Club accounts.docx", BOOK), _pasted(box, tmp_path))
    assert not accused(line), line


def test_text_from_notepad_in_any_encoding_is_a_source(tmp_path):
    for enc in ("utf-16", "utf-16-le", "cp1252"):
        (tmp_path / "book.txt").write_bytes("\n".join(BOOK).encode(enc))
        assert check(tmp_path, memo(tmp_path / "a.docx", BOOK)) == ""
        assert "777.35" in check(tmp_path, memo(tmp_path / "a.docx", [*BOOK, "Raffle £777.35"]))


def test_an_attached_archive_is_only_listed_so_it_accuses_nobody(tmp_path):
    chat = tmp_path / "chat"
    chat.mkdir()
    with zipfile.ZipFile(tmp_path / "papers.zip", "w") as z:
        z.writestr("book.txt", "\n".join(BOOK))
    line = check(chat, memo(chat / "a.docx", BOOK), [tmp_path / "papers.zip"])
    assert not accused(line), line


def test_no_model_is_asked_when_there_is_nothing_to_show_it(tmp_path):
    pic = photo(tmp_path / "cash book page.jpg")
    H.new_turn()
    res = H.verify_turn(tmp_path, [str(memo(tmp_path / "a.docx", BOOK))], [], "Done.", chat=lambda s, u: 1 / 0, sent=[pic])["result"]
    assert res["status"] == "not_compared" and res["missed"] == ["cash book page.jpg"] and len(res["unsupported"]) == 3


def test_a_sentence_about_an_unread_file_is_no_text_of_it(tmp_path):
    (tmp_path / "book.txt").write_text(BOOK[0], encoding="utf-8")
    missed = []
    got = H.source_texts(tmp_path, [], [], [photo(tmp_path / "p.jpg"), locked(tmp_path / "statement.pdf")], missed)
    assert [n for n, _ in got] == ["book.txt"] and missed[:2] == ["p.jpg", "statement.pdf"]


# ---------- what stays: everything was read, and a figure is nowhere ------------------------------------------------------
@pytest.mark.parametrize("name", ["book.csv", "book.txt", "book.docx"])
def test_an_invented_figure_is_still_named_when_everything_was_read(tmp_path, name):
    if name.endswith(".docx"):
        memo(tmp_path / name, BOOK)
    else:
        (tmp_path / name).write_text("\n".join(x.replace(" £", ";") for x in BOOK), encoding="utf-8")
    line = check(tmp_path, memo(tmp_path / "Club accounts.docx", [*BOOK, "Raffle £777.35"]))
    assert "One figure in Club accounts.docx is not in your files" in line and "777.35" in line


def _logo_seen(d, tmp, monkeypatch):
    """A machine with OCR, and a logo it finds no words in."""
    monkeypatch.setattr(ocr, "available", lambda: True)
    monkeypatch.setattr(ocr, "read_image", lambda img, lang="auto": {"text": " ", "script": "latin", "confidence": 0.0})
    photo(d / "logo.png", [])


def _logo_in_word(d, tmp, monkeypatch):
    f = _pasted(d, tmp, size=(300, 120), rows=20)[0]
    assert "[Figures]" in docread.extract(f)


def _word_is_open(d, tmp, monkeypatch):
    (d / "~$ok.docx").write_bytes(b"\x05Stan" + bytes(160))


def _empty_note(d, tmp, monkeypatch):
    (d / "New Text Document.txt").write_bytes(b"")
    (d / "export.csv").write_bytes(b"\r\n\r\n")


def _says_it_itself(d, tmp, monkeypatch):
    (d / "minutes.txt").write_text("Could not read the meter. The old page could not be read.\nmeshpool cannot read minds.\n"
                                   "The file is password-protected.", encoding="utf-8")
    memo(d / "letter.docx", ["The second page (scanned, could not be read) was sent again.", "OCR did not run."])


@pytest.mark.parametrize("beside", [_logo_seen, _logo_in_word, _word_is_open, _empty_note, _says_it_itself])
def test_and_still_named_beside_a_file_that_hides_nothing(tmp_path, monkeypatch, beside):
    chat = tmp_path / "chat"
    chat.mkdir()
    beside(chat, tmp_path, monkeypatch)
    (chat / "book.txt").write_text("\n".join(BOOK), encoding="utf-8")
    line = check(chat, memo(chat / "Club accounts.docx", [*BOOK, "Raffle £777.35"]))
    assert "is not in your files" in line and "777.35" in line


def test_a_photo_that_was_read_is_a_source_like_any_other(tmp_path, monkeypatch):
    monkeypatch.setattr(ocr, "available", lambda: True)
    monkeypatch.setattr(ocr, "read_image", lambda img, lang="auto": {"text": "\n".join(BOOK), "script": "latin", "confidence": 0.97})
    pic = photo(tmp_path / "cash book page.jpg")
    assert check(tmp_path, memo(tmp_path / "a.docx", BOOK), [pic]) == ""
    line = check(tmp_path, memo(tmp_path / "a.docx", [*BOOK, "Raffle £777.35"]), [pic])
    assert "is not in your files" in line and "777.35" in line


# ---------- c13: a mail, a web page, an old workbook are files too --------------------------------------------------------
TERMS = "Limit requested 5,000,000 and 7,250,000 in the second year."
KINDS = {
    "terms.eml": lambda p: p.write_bytes(("From: a@example.com\nTo: b@example.com\nSubject: Facility\nMIME-Version: 1.0\n"
                                          "Content-Type: text/plain; charset=utf-8\n\n" + TERMS + "\n").encode()),
    "terms.msg": lambda p: msg(p, TERMS),
    "terms.html": lambda p: p.write_text(f"<html><body><p>{TERMS}</p></body></html>", encoding="utf-8"),
    "terms.htm": lambda p: p.write_text(f"<html><body><p>{TERMS}</p></body></html>", encoding="utf-8"),
    "terms.xls": lambda p: xls(p, [["Year", "Limit"], ["First", 5000000.0], ["Second", 7250000.0]]),
    "web page.xls": lambda p: p.write_text("<html><table><tr><td>First</td><td>5,000,000</td></tr><tr><td>Second</td><td>7,250,000</td></tr>"
                                           "</table></html>", encoding="utf-8"),
    "terms.ods": lambda p: odf(p, '<office:spreadsheet><table:table table:name="T"><table:table-row><table:table-cell><text:p>5,000,000</text:p>'
                                  "</table:table-cell><table:table-cell><text:p>7,250,000</text:p></table:table-cell></table:table-row>"
                                  "</table:table></office:spreadsheet>"),
    "terms.odt": lambda p: odf(p, f"<office:text><text:p>{TERMS}</text:p></office:text>"),
    "terms.rtf": lambda p: p.write_text(r"{\rtf1\ansi " + TERMS + "}", encoding="ascii"),
    "terms.tsv": lambda p: p.write_text("Year\tLimit\nFirst\t5,000,000\nSecond\t7,250,000\n", encoding="utf-8"),
}


@pytest.mark.parametrize("name", KINDS)
def test_figures_from_this_kind_of_file_are_in_their_files(tmp_path, name):
    KINDS[name](tmp_path / name)
    text = docread.extract(tmp_path / name)
    assert "7,250,000" in text or "7250000" in text                             # the app reads it: the file is a good one
    (tmp_path / "register.txt").write_text("Paid-up capital 1,200,000", encoding="utf-8")
    form = memo(tmp_path / "form.docx", ["Limit SAR 5,000,000", "Second year SAR 7,250,000", "Capital SAR 1,200,000"])
    assert check(tmp_path, form) == ""


@pytest.mark.parametrize("name", KINDS)
def test_and_an_invented_one_beside_it_is_named(tmp_path, name):
    """Beside a table or a document of theirs. A mail or a page alone in the folder starts no check, as on main."""
    KINDS[name](tmp_path / name)
    form = memo(tmp_path / "form.docx", ["Limit SAR 5,000,000", "Turnover SAR 43,210,000"])
    assert check(tmp_path, form) == ""
    (tmp_path / "register.txt").write_text("Paid-up capital 1,200,000", encoding="utf-8")
    line = check(tmp_path, form)
    assert "is not in your files" in line and "43,210,000" in line


def test_reems_mail_reaches_the_check(tmp_path):
    """The mail says "5 ملايين", the bank's form gets 5,000,000: the checking model has to see the mail to know."""
    from email.message import EmailMessage
    m = EmailMessage()
    m["Subject"] = "طلب تسهيلات"
    m.set_content("نرغب في تسهيل دوار بمبلغ 5 ملايين ريال لمدة سنة. الضمان: مستحقات عقد بقيمة 7 ملايين.")
    (tmp_path / "طلب تسهيلات السدرة.eml").write_bytes(bytes(m))
    form = memo(tmp_path / "نموذج.docx", ["المبلغ المطلوب 5,000,000 ريال", "الضمانات 7,000,000 ريال"])
    (tmp_path / "ملاحظات.txt").write_text("الاجتماع يوم الأحد", encoding="utf-8")
    asked = []

    def reader(system, user):
        asked.append(user)
        ok = "بمبلغ 5 ملايين ريال" in user and "بقيمة 7 ملايين" in user
        return json.dumps({"items": [{"id": i, "status": "sourced" if ok else "unsupported"} for i in (1, 2)]})
    H.new_turn()
    assert H.verify_turn(tmp_path, [str(form)], [], "تم.", chat=reader, lang="ar")["line"] == "" and len(asked) == 1


@pytest.mark.parametrize("name,named", [("offer.pdf", False), ("logo.png", True)])
def test_a_mail_whose_attachment_was_not_read(tmp_path, name, named):
    """The figures may stand in the attachment, of which docread gives the name only. A logo in a signature hides none."""
    from email.message import EmailMessage
    m = EmailMessage()
    m.set_content("See the attached offer. Deposit 1,200,000.")
    m.add_attachment(b"%PDF-1.4", maintype="application", subtype="octet-stream", filename=name)
    (tmp_path / "offer.eml").write_bytes(bytes(m))
    (tmp_path / "register.txt").write_text("Paid-up capital 1,200,000", encoding="utf-8")
    assert accused(check(tmp_path, memo(tmp_path / "a.docx", ["Deposit 1,200,000", "Price 43,210,000"]))) is named


def test_a_page_made_in_the_same_turn_is_no_source(tmp_path):
    (tmp_path / "book.txt").write_text("\n".join(BOOK), encoding="utf-8")
    (tmp_path / "preview.html").write_text("<p>Raffle £777.35</p>", encoding="utf-8")
    made = memo(tmp_path / "a.docx", [*BOOK, "Raffle £777.35"])
    H.new_turn()
    line = H.verify_turn(tmp_path, [str(made), "preview.html"], [], "Done.", chat=honest)["line"]
    assert "777.35" in line


@pytest.mark.parametrize("name", ["chart.png", "rent by month.jpg", "إيجار.png"])
def test_a_chart_the_turn_drew_is_no_file_that_could_not_be_read(tmp_path, name):
    """Without OCR any chart beside the memo softened the line about an invented figure, and named the turn's own picture as the reason."""
    (tmp_path / "rent.csv").write_text("item,amount\nTurnover,2318400\nRent,41275\n", encoding="utf-8")
    made = [photo(tmp_path / name, ["Turnover by month"])]
    assert accused(check(tmp_path, [memo(tmp_path / "Memo.docx", ["Turnover of £2,318,400", "Bonus of £77,777"]), *made]))
    H.new_turn()
    assert check(tmp_path, [memo(tmp_path / "Memo.docx", ["Turnover of £2,318,400", "Rent of £41,275"]), *made]) == ""
    H.new_turn()
    said = check(tmp_path, [memo(tmp_path / "Memo.docx", BOOK), *made], sent=[photo(tmp_path / "their page.png")])
    assert "their page.png" in said and name not in said and not accused(said), "their own photo is still named"


def test_a_picture_of_this_turn_that_was_read_still_shows_where_a_figure_is_from(tmp_path, monkeypatch):
    """Photos unpacked in the same turn, on a computer that reads them: a source, as before."""
    (tmp_path / "rent.csv").write_text("item,amount\nRent,41275\n", encoding="utf-8")
    page, read = photo(tmp_path / "invoice.png"), docread.extract
    monkeypatch.setattr(docread, "extract", lambda p, **kw: "\n".join(BOOK) if Path(p).suffix == ".png" else read(p, **kw))
    assert check(tmp_path, [memo(tmp_path / "Memo.docx", BOOK), page]) == ""


@pytest.mark.parametrize("name", ["letter.doc", "slides.ppt"])
def test_an_old_office_file_is_named_and_not_converted_at_the_end_of_a_turn(tmp_path, monkeypatch, name):
    """Only LibreOffice opens one, 0.4 s each and up to minutes: a folder of old letters must not hold the answer up."""
    asked, read = [], docread.extract
    monkeypatch.setattr(docread, "extract", lambda p, **kw: asked.append(Path(p).name) or read(p, **kw))
    for i in range(12):
        (tmp_path / f"{i} {name}").write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 4000)
    (tmp_path / "sales.csv").write_text("branch,sales\nLille,98310\n", encoding="utf-8")
    assert check(tmp_path, [memo(tmp_path / "Memo.docx", ["Sales of 98,310"])]) == ""
    H.new_turn()
    said = check(tmp_path, [memo(tmp_path / "Memo.docx", ["Sales of 77,777"])])
    assert said and not accused(said) and name in said
    assert not [x for x in asked if x.endswith(name)]


def test_the_pages_of_a_site_do_not_push_the_workbook_out(tmp_path):
    for i in range(40):
        (tmp_path / f"a{i:02}.html").write_text("<p>hello</p>", encoding="utf-8")
    (tmp_path / "book.txt").write_text(BOOK[0], encoding="utf-8")
    H.new_turn()
    got = [n for n, _ in H.source_texts(tmp_path, [], [], missed=[])]
    assert got[0] == "book.txt" and len(got) == 24


def _turn(tmp_path, content):
    """A whole turn whose message holds content; the finished file has a figure that is not in the folder's one file."""
    (tmp_path / "book.txt").write_text(BOOK[0], encoding="utf-8")
    made = memo(tmp_path / "a.docx", BOOK)
    H.new_turn()
    return H.verify_turn(tmp_path, [str(made)], [{"role": "user", "content": content}], "Done.", chat=honest)["line"]


PIC = {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}


@pytest.mark.parametrize("content", [
    [{"type": "text", "text": "accounts please"}, PIC], [{"type": "text", "text": "accounts please"}, PIC, PIC, {"type": "text", "text": "\u200bToday"}],
    "accounts please [screenshot removed to save space]",
    [{"type": "text", "text": "[Added by the user while you were working] and this"}, PIC]])
def test_a_picture_sent_from_the_terminal_accuses_nobody(tmp_path, content):
    assert not accused(_turn(tmp_path, content))


@pytest.mark.parametrize("content", [
    "accounts please", [{"type": "text", "text": "Image returned by view_output:"}, PIC], "Image returned by view_output: [screenshot removed to save space]",
    [{"type": "text", "text": "a sheet with a chart"}, {"type": "text", "text": "page 3 of report.pdf"}, PIC]])
def test_a_picture_the_person_did_not_send_changes_nothing(tmp_path, content):
    assert accused(_turn(tmp_path, content))


def test_a_pages_document_nobody_can_open_accuses_nobody(tmp_path):
    (tmp_path / "terms.pages").write_bytes(b"PK\x03\x04" + bytes(range(256)) * 8)
    (tmp_path / "register.txt").write_text("Paid-up capital 1,200,000", encoding="utf-8")
    assert not accused(check(tmp_path, memo(tmp_path / "form.docx", ["Limit SAR 5,000,000", "Capital SAR 1,200,000"])))


def test_twelve_files_and_two_versions_that_disagree_all_count(tmp_path):
    for i in range(10):
        (tmp_path / f"branch {i}.csv").write_text(f"Branch,Sales\nB{i},{31_250 + i * 1111}\n", encoding="utf-8")
    (tmp_path / "budget v1.txt").write_text("Budget 480,500", encoding="utf-8")
    (tmp_path / "budget v2.txt").write_text("Budget 495,700", encoding="utf-8")
    lines = [f"B{i} {31_250 + i * 1111:,}" for i in range(10)] + ["Old budget 480,500", "New budget 495,700"]
    assert check(tmp_path, memo(tmp_path / "out.docx", lines)) == ""


def test_the_folder_is_still_looked_at_within_its_limits(tmp_path):
    for i in range(H.MAX_CANDIDATES + 40):
        (tmp_path / f"m{i:03}.eml").write_text("Subject: x\n\nhello", encoding="utf-8")
    H.new_turn()
    assert len(H._candidates(tmp_path, H.MORE_EXT)) == H.MAX_CANDIDATES
    assert len(H.source_texts(tmp_path, [], [], missed=[])) == 24 and H.source_texts(tmp_path, [], []) == []


# ---------- a file that was read only in part ------------------------------------------------------------------------------
LAST = "Closing balance 777,350"
FILL = [f"Entry number {i}: goods for the shop, as agreed with the branch office." for i in range(1500)]


def _long_txt(d):
    (d / "ledger.txt").write_text("\n".join([*FILL, LAST]), encoding="utf-8")


def _long_word(d):
    memo(d / "ledger.docx", [*FILL, LAST])


def _long_csv(d):
    (d / "ledger.csv").write_text("Entry,Amount\n" + "".join(f"E{i},{i % 90}\n" for i in range(400)) + "Closing,777350\n", encoding="utf-8")


def _long_sheet(d):
    import openpyxl
    wb = openpyxl.Workbook()
    for i in range(260):
        wb.active.append([f"E{i}", i % 90])
    wb.active.append(["Closing", 777350])
    wb.save(d / "ledger.xlsx")


def _long_pdf(d):
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(d / "ledger.pdf"))
    for i in range(85):
        c.drawString(72, 700, f"Page about branch {i}, with a few words on it for the reader of the report.")
        c.showPage()
    c.drawString(72, 700, LAST)
    c.save()


def _many(d):
    for i in range(30):
        (d / f"branch {i:02}.txt").write_text(f"Branch {i}", encoding="utf-8")
    (d / "zz ledger.txt").write_text(LAST, encoding="utf-8")


def _much(d):
    for i in range(4):
        (d / f"part {i}.txt").write_text("\n".join(FILL[:500]), encoding="utf-8")
    (d / "zz ledger.txt").write_text(LAST, encoding="utf-8")


@pytest.mark.parametrize("files", [_long_txt, _long_word, _long_csv, _long_sheet, _long_pdf, _many, _much])
def test_a_figure_past_the_end_of_what_was_read_accuses_nobody(tmp_path, files):
    files(tmp_path)
    line = check(tmp_path, memo(tmp_path / "note.docx", [LAST]))
    assert not accused(line), line


def test_a_file_read_to_its_end_still_counts_whole(tmp_path):
    """Three files of 35,000, 20,000 and 10,000 characters: all of them reach the checking model."""
    text = "\n".join(FILL)
    for n, k in (("a", 35_000), ("b", 20_000), ("c", 10_000)):
        (tmp_path / f"{n}.txt").write_text(f"{text[:k]}\nTotal {n} 5{k}\n", encoding="utf-8")
    asked = []
    H.new_turn()
    line = H.verify_turn(tmp_path, [str(memo(tmp_path / "x.docx", [LAST]))], [], "Done.",
                         chat=lambda s, u: asked.append(u) or honest(s, u))["line"]
    assert "777,350" in line and all(f"Total {n} 5{k}" in asked[0] for n, k in (("a", 35_000), ("b", 20_000), ("c", 10_000)))


# ---------- c4: the workspace block shows a file in its own words, or not at all --------------------------------------------
AR = "الفرع,المبيعات,المرتجعات\nسموحة,1250,40\nالمعادي,980,15\nمصر الجديدة,1430,62\n"
FR = "Désignation;Quantité;Coût\nCâble électrique;12;4,50 €\nPièce détachée;3;18,20 €\n"


def build(root):
    seen = {}
    out = preload.build(root, "the branch sales table", seen=lambda p, t: seen.__setitem__(Path(p).name, t), code=False)
    return out, seen


@pytest.mark.parametrize("text,enc", [(AR, "cp1256"), (FR, "cp1252"), (FR.replace(" €", ""), "latin-1")])
def test_an_old_encoding_reaches_the_model_as_words(tmp_path, text, enc):
    (tmp_path / "till export.csv").write_bytes(text.encode(enc))
    out, seen = build(tmp_path)
    assert "\ufffd" not in out
    assert f'<file path="till export.csv">\n{text.rstrip()}\n</file>' in out
    assert seen["till export.csv"] == text


@pytest.mark.parametrize("text", ["Item,Amount\nHall hire,£412.75\n", "Amount (£),Café\n£3,“quoted” – 5\n", "Straße;Größe\nMünchen;5\n"])
def test_a_price_list_from_an_old_excel_too(tmp_path, text):
    (tmp_path / "prices.csv").write_bytes(text.encode("cp1252"))
    out, seen = build(tmp_path)
    assert f'<file path="prices.csv">\n{text.rstrip()}\n</file>' in out and seen == {"prices.csv": text}


@pytest.mark.parametrize("enc,text", [("cp1251", "Филиал,Продажи\nМосква,1250\n"), ("koi8-r", "Филиал,Продажи\nМосква,1250\n"),
                                      ("gbk", "分店,销售\n北京,1250\n"), ("cp1250", "Příjem,Částka\nŽižkov,1250\n"),
                                      ("cp1253", "Κατάστημα,Πωλήσεις\nΑθήνα,1250\n"), ("iso8859-6", AR)])
def test_a_file_that_would_come_out_as_nonsense_is_only_listed(tmp_path, enc, text):
    """These decode without an error, as other letters: "Ôèëèàë" for "Филиал"."""
    (tmp_path / "sales.csv").write_bytes(text.encode(enc))
    out, seen = build(tmp_path)
    assert "sales.csv (" in out and "<file " not in out and seen == {}


def test_a_damaged_utf8_file_is_only_listed(tmp_path):
    (tmp_path / "log.txt").write_bytes("Größe über alles\n".encode() * 5 + b"\xff\xfe cut\n")
    out, seen = build(tmp_path)
    assert "log.txt (" in out and "<file " not in out and seen == {}


@pytest.mark.parametrize("enc", ["utf-16", "utf-16-le"])
def test_unicode_text_from_excel_is_shown_right_or_only_listed(tmp_path, enc):
    (tmp_path / "till export.csv").write_bytes(AR.encode(enc))
    out, seen = build(tmp_path)
    assert "till export.csv (" in out and "\ufffd" not in out and "\0" not in out
    assert ("سموحة,1250,40" in out) == ("till export.csv" in seen)
    assert seen.get("till export.csv", AR).lstrip("\ufeff") == AR


def test_a_file_nobody_could_decode_is_listed_but_not_shown_and_not_booked_as_read(tmp_path):
    (tmp_path / "branches.csv").write_bytes("支店,売上\n東京,1250\n大阪、京都,980\n".encode("shift_jis"))
    (tmp_path / "notes.txt").write_text("Budget is in EGP.\n", encoding="utf-8")
    out, seen = build(tmp_path)
    assert "branches.csv (" in out and '<file path="branches.csv">' not in out and "\ufffd" not in out
    assert set(seen) == {"notes.txt"}


@pytest.mark.parametrize("text", [AR, FR, "a,b\r\n1,2\r\n", "\ufeffa,é\n1,2\n", "Plain English.\n\n  indented\n"])
def test_utf8_comes_out_as_before(tmp_path, text):
    (tmp_path / "f.csv").write_bytes(text.encode("utf-8"))
    out, seen = build(tmp_path)
    want = text.replace("\r\n", "\n")
    assert f'<file path="f.csv">\n{want.rstrip()}\n</file>' in out.replace("\r\n", "\n")
    assert seen["f.csv"].replace("\r\n", "\n") == want
