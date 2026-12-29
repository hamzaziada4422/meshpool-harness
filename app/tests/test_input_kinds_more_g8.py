"""G8, beyond the kinds one by one: a Numbers or Keynote file keeps its order and its numbers, a template opens like
the document it is, the app shows the words of a file it has no picture for, a project says why a file has none, and
an answer that a file cannot be read is never stored as if the file said it."""
from __future__ import annotations

import io
import json
import re
import struct
import zipfile
from decimal import Decimal
from pathlib import Path

import pytest

from meshpool_harness import docread, docread_more as MORE, iwork_read as IW
from meshpool_harness import project_store as PS
from meshpool_harness.agent import office_mcp_server as OS_
from meshpool_harness.ui import files_api as FA
from meshpool_harness.ui import previews as P
from meshpool_harness.ui import workbench as W


@pytest.fixture
def proj(tmp_path, monkeypatch):
    root = tmp_path / "proj"
    root.mkdir()
    monkeypatch.setenv("MESHPOOL_PROJECT", str(root))
    monkeypatch.setattr(W, "known_roots", lambda: [root])
    return root


# ---------- a 2013 iWork document, written the way the apps write it --------------------------------------------------
def f(n: int, v) -> bytes:
    """One protobuf field: a number, or bytes (a text, a nested message)."""
    if isinstance(v, int):
        return IW._pack(n << 3) + IW._pack(v)
    v = v.encode("utf-8") if isinstance(v, str) else v
    return IW._pack(n << 3 | 2) + IW._pack(len(v)) + v


def ref(n: int) -> bytes:
    return f(1, n)


def snap(raw: bytes) -> bytes:
    """Snappy: literals, and one copy that overlaps itself for a run of equal bytes."""
    out, i = IW._pack(len(raw)), 0
    while i < len(raw):
        run = 1
        while i + run < len(raw) and raw[i + run] == raw[i] and run < 60:
            run += 1
        n = 1 if run > 8 else min(50, len(raw) - i)
        out += bytes([(n - 1) << 2]) + raw[i:i + n]
        i += n
        if run > 8:
            out += bytes([(run - 2) << 2 | 2]) + struct.pack("<H", 1)
            i += run - 1
    return out


def iwa(*objects) -> bytes:
    """objects: (number, type, bytes, numbers it points at)."""
    raw = b""
    for n, kind, body, *links in objects:
        info = f(1, kind) + f(3, len(body)) + (f(5, b"".join(map(IW._pack, links[0]))) if links else b"")
        head = f(1, n) + f(2, info)
        raw += IW._pack(len(head)) + head + body
    s = snap(raw)
    return b"\0" + len(s).to_bytes(3, "little") + s


def cell(kind: int, *, dec=None, dbl=None, secs=None, sid=None) -> bytes:
    flags, rest = 0, b""
    if dec is not None:
        sign, digits, exp = Decimal(dec).as_tuple()
        m = int("".join(map(str, digits)))
        e = exp + 0x1820
        flags |= 1
        rest += m.to_bytes(14, "little") + bytes([(e & 127) << 1, e >> 7 | (0x80 if sign else 0)])
    for bit, v in ((2, dbl), (4, secs)):
        if v is not None:
            flags |= bit
            rest += struct.pack("<d", v)
    if sid is not None:
        flags |= 8
        rest += struct.pack("<I", sid)
    return bytes([5, kind]) + b"\0" * 6 + struct.pack("<I", flags) + rest


def row(i: int, cells: list) -> bytes:
    buf, off = b"", []
    for c in cells:
        off.append(-1 if c is None else len(buf) // 4)
        buf += b"" if c is None else c + b"\0" * (-len(c) % 4)
    return f(5, f(1, i) + f(2, len(cells)) + f(5, 5) + f(6, buf) + f(7, struct.pack(f"<{len(off)}h", *off)) + f(8, 1))


def table(name: str, base: int, rows: list[list], strings: list[str], first=0) -> list:
    """The objects of one table: its info (base), model, texts and one tile."""
    store = f(3, f(1, f(1, first) + f(2, ref(base + 3))) + f(2, 256)) + f(4, ref(base + 2))
    return [(base, 6000, f(2, ref(base + 1))), (base + 1, 6001, f(4, store) + f(6, 9) + f(7, 9) + f(8, name)),
            (base + 2, 6005, b"".join(f(3, f(1, k) + f(2, 1) + f(3, s)) for k, s in enumerate(strings, 1))),
            (base + 3, 6002, b"".join(row(i, r) for i, r in enumerate(rows)))]


def pack(parts: dict) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n, d in parts.items():
            z.writestr(n, d)
    return b.getvalue()


ORDERS = [[cell(3, sid=1), cell(3, sid=2), cell(3, sid=3), cell(3, sid=4)],
          [cell(3, sid=5), cell(2, dec="1234567.89"), cell(5, secs=788918400.0), cell(6, dbl=1.0)],
          [None, cell(10, dec="-0.5"), cell(8), cell(7, dbl=5400.0)]]
STRINGS = ["City", "Total", "When", "Paid", "القاهرة"]


def numbers() -> bytes:
    return pack({"Index/Document.iwa": iwa((1, 1, f(1, ref(10)) + f(1, ref(11))), (10, 2, f(1, "Sales") + f(2, ref(20))),
                                           (11, 2, f(1, "Costs") + f(2, ref(50)))),
                 "Index/CalculationEngine.iwa": iwa(*table("Orders", 20, ORDERS, STRINGS)[:2],
                                                    *table("Rent", 50, [[cell(2, dec="300")]], [], first=1)),
                 "Index/Tables/Tile.iwa": iwa(*table("Orders", 20, ORDERS, STRINGS)[2:])})


def test_a_numbers_file_keeps_its_sheets_tables_and_exact_values(proj):
    (proj / "budget.numbers").write_bytes(numbers())
    out = OS_.read_document(str(proj / "budget.numbers"))[0]
    assert "| القاهرة | 1234567.89 | 2026-01-01 | TRUE |" in out, out
    assert "|  | -0.5 | #ERROR | 1:30:00 |" in out, out
    assert out.index("## Sheet: Sales") < out.index("### Table: Orders") < out.index("## Sheet: Costs") < out.index("| 300 |")


def test_a_keynote_file_keeps_the_order_of_its_slides_and_their_notes(proj):
    def slide(n: int, title: str, body: str, note: str) -> bytes:
        return iwa((n, 5, f(5, ref(n + 1)) + f(27, ref(n + 4))), (n + 2, 2001, f(3, body)), (n + 1, 12, b"", [n + 3]),
                   (n + 3, 2001, f(3, title)), (n + 4, 15, f(1, ref(n + 5))), (n + 5, 2001, f(1, 4) + f(3, note)))
    doc = iwa((1, 1, f(2, ref(2))), (2, 2, f(3, f(2, ref(4)) + f(2, ref(3)))), (3, 4, f(2, ref(100))),
              (4, 4, f(2, ref(200)) + f(4, 1)))
    (proj / "talk.key").write_bytes(pack({"Index/Document.iwa": doc, "Index/Slide-9.iwa": slide(100, "Second", "b2", "say 2"),
                                          "Index/Slide.iwa": slide(200, "First", "b1", "say 1"),
                                          "Index/TemplateSlide.iwa": iwa((900, 2001, f(3, "Double-click to edit")))}))
    out = OS_.read_document(str(proj / "talk.key"))[0]
    assert re.search(r"Slide 1 \[skipped in the slide show\]\nFirst\nb1\n\[notes\] say 1\n\n## Slide 2\nSecond\nb2\n\[notes\] say 2", out), out
    assert "Double-click" not in out


def test_a_numbers_09_table_puts_each_value_in_its_column(proj):
    sf = 'xmlns:sf="http://developer.apple.com/namespaces/sf" xmlns:sfa="http://developer.apple.com/namespaces/sfa"'
    x = (f'<ls:document xmlns:ls="http://developer.apple.com/namespaces/ls" {sf}><ls:workspace ls:workspace-name="Cash">'
         '<sf:tabular-model sf:name="Log"><sf:grid sf:numcols="3" sf:numrows="2"><sf:grid-row sf:nc="2"/><sf:grid-row sf:nc="3"/></sf:grid>'
         '<sf:datasource><sf:t sf:ct="0"><sf:ct sfa:s="Day"/></sf:t><sf:t sf:ct="2"><sf:ct sfa:s="Balance"/></sf:t>'
         '<sf:d sf:ct="254" sf:cell-date="276048000"/><sf:pm><sf:menu-choices><sf:t sfa:ID="a"><sf:ct sfa:s="Food"/></sf:t>'
         '<sf:t sfa:ID="b"><sf:ct sfa:s="Home"/></sf:t></sf:menu-choices><sf:proxied-cell-ref sfa:IDREF="b"/></sf:pm>'
         '<sf:f><sf:fo sf:fs="=A1"/><sf:r><sf:rn sf:v="-872.39999999999998"/></sf:r></sf:f></sf:datasource></sf:tabular-model>'
         '</ls:workspace></ls:document>')
    (proj / "old.numbers").write_bytes(pack({"index.xml": x}))
    out = OS_.read_document(str(proj / "old.numbers"))[0]
    assert "## Sheet: Cash" in out and "| Day |  | Balance |" in out and "| 2009-10-01 | Home | -872.4 |" in out, out


@pytest.mark.parametrize("parts,why", [({"Index/Document.iwa": b"\0\x01junk"}, "damaged"), ({".iwpv2": b"x"}, "password"),
                                       ({"Data/a.jpg": b"x"}, "no text")])
def test_an_iwork_file_that_cannot_be_read_says_why_and_what_to_export(proj, parts, why):
    (proj / "x.numbers").write_bytes(pack(parts))
    out = docread.extract(proj / "x.numbers")
    assert isinstance(out, docread.Unread) and why in out and "export it as Excel" in out


# ---------- other kinds ------------------------------------------------------------------------------------------------
def test_a_template_and_a_slide_show_open_like_the_document_they_are(proj):
    import docx
    from pptx import Presentation
    d = docx.Document()
    d.add_paragraph("Letter 4711")
    d.save(proj / "a.docx")
    pr = Presentation()
    pr.slides.add_slide(pr.slide_layouts[5]).shapes.title.text = "Slide 4711"
    pr.save(proj / "a.pptx")
    for src, dst, old, new in (("a.docx", "a.dotx", b"document.main", b"template.main"), ("a.pptx", "a.ppsx", b"presentation.main", b"slideshow.main"),
                               ("a.pptx", "b.potx", b"presentation.main", b"template.main")):
        with zipfile.ZipFile(proj / src) as z:
            parts = {n: z.read(n) for n in z.namelist()}
        assert old in parts["[Content_Types].xml"]
        parts["[Content_Types].xml"] = parts["[Content_Types].xml"].replace(old, new)
        (proj / dst).write_bytes(pack(parts))
        assert "4711" in OS_.read_document(str(proj / dst))[0], dst


def test_arabic_text_from_an_older_program_is_read_and_a_western_one_stays(proj):
    ar = "1\r\n00:00:01,000 --> 00:00:03,000\r\nأهلا وسهلا بكم في القاهرة\r\n"
    assert docread.decode_text(ar.encode("cp1256")) == ar
    for text, enc in (("Größe für Mädchen, schön geöffnet\n", "cp1252"), ("élève, garçon, très bientôt €5\n", "cp1252")):
        assert docread.decode_text(text.encode(enc)) == text


def test_a_calendar_line_folded_inside_a_letter_is_whole(proj):
    raw = "BEGIN:VCALENDAR\r\nSUMMARY:اجتماع\r\nEND:VCALENDAR\r\n".encode()
    cut = raw.index("م".encode()) + 1                                        # the fold falls between a letter's two bytes
    (proj / "a.ics").write_bytes(raw[:cut] + b"\r\n " + raw[cut:])
    assert "SUMMARY:اجتماع" in OS_.read_document(str(proj / "a.ics"))[0]


def test_a_file_that_may_not_be_read_is_an_error_not_an_empty_answer(proj, monkeypatch):
    import builtins
    (proj / "notes.txt").write_text("secret", encoding="utf-8")
    real = builtins.open

    def no(file, *a, **k):
        if str(file).endswith("notes.txt"):
            raise PermissionError(13, "Permission denied", str(file))
        return real(file, *a, **k)
    monkeypatch.setattr(builtins, "open", no)
    with pytest.raises(PermissionError):
        docread.extract(proj / "notes.txt")


def test_a_log_with_a_stray_nul_is_still_text(proj):
    (proj / "app.log").write_bytes(b"started\nok\0\0\0\nstopped\n" * 50)
    assert "stopped" in OS_.read_document(str(proj / "app.log"))[0]


def test_a_database_with_a_picture_and_a_hostile_name_is_listed(proj):
    import sqlite3
    c = sqlite3.connect(proj / "a b#1?.db")
    c.execute('create table "odd ""name"" ;" (city text, pic blob)')
    c.execute('insert into "odd ""name"" ;" values(?, ?)', ("Cairo", b"\0\xff" * 50))
    c.execute("create view v as select 1")
    c.commit()
    c.close()
    out = docread.extract(proj / "a b#1?.db")
    assert "| Cairo | [100 bytes] |" in out and "not shown: v" in out and "\0" not in out


def test_an_archive_with_links_that_stay_inside_is_not_called_unsafe():
    assert not MORE._outside("a/b/link", "../c.txt") and not MORE._outside("a/../b.txt") and not MORE._outside("..notes/x")
    assert MORE._outside("a/link", "../../c.txt") and MORE._outside("a/../../b") and MORE._outside("..\\x") and MORE._outside("C:x")


def test_a_large_honest_workbook_is_not_called_a_bomb(proj):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/worksheets/sheet1.xml", "".join(f'<row r="{i}"><c r="A{i}"><v>{i * 7919 % 100003}</v></c></row>' for i in range(1_100_000)))
    (proj / "big.xlsx").write_bytes(b.getvalue())
    assert MORE.bomb(proj / "big.xlsx") is None


# ---------- what the app shows and keeps -------------------------------------------------------------------------------
def test_the_preview_shows_the_words_or_says_what_to_export(proj):
    (proj / "budget.numbers").write_bytes(numbers())
    (proj / "plan.dwg").write_bytes(b"AC1032" + b"\0\xf0\x01" * 900)
    (proj / "a.zip").write_bytes(pack({"notes/readme.txt": "hi"}))
    m = P.meta(str(proj), "budget.numbers")
    assert m["kind"] == "md" and m["read"] and "1234567.89" in m["text"]
    assert m["text"].startswith("## Sheet: Sales")                  # the pane already shows the file's name
    assert "notes/readme.txt" in P.meta(str(proj), "a.zip")["text"]
    m = P.meta(str(proj), "plan.dwg")
    assert m["kind"] == "none" and "export it as PDF or DXF" in m["note"]
    assert "export it as PDF or DXF" in FA.read(str(proj), "plan.dwg")["note"]
    (proj / "art.psd").write_bytes(b"8BPS\0\1" + b"\0" * 40)
    assert "export it as PNG or PDF" in P.meta(str(proj), "art.psd")["note"]


def test_a_negative_number_in_a_previewed_table_keeps_its_sign_in_front_in_arabic():
    css = (Path(P.__file__).parent / "app.css").read_text(encoding="utf-8")
    rule = re.search(r":is\(\.mdh,\.md\) :is\(th,td\):not\(\[dir\]\)\{([^}]*)\}", css).group(1)      # the pane's words are drawn like a reply
    assert "unicode-bidi:plaintext" in rule                       # without it -0.5 is drawn as 0.5- in a right-to-left page


def test_the_project_page_shows_the_whole_sentence_about_a_file_it_cannot_read():
    ui = Path(P.__file__).parent                                  # on one line, the half that says what to export was cut off
    assert '<small class="kwhy">${esc(k.why)}' in (ui / "projects.js").read_text(encoding="utf-8")
    assert re.search(r"\.kwhy\{[^}]*white-space:normal", (ui / "app.css").read_text(encoding="utf-8"))


def test_the_preview_does_not_unpack_a_bomb(proj, monkeypatch):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", b"A" * 120_000_000)
    (proj / "bomb.docx").write_bytes(b.getvalue())
    monkeypatch.setattr(P, "_office_state", lambda p: pytest.fail("it was sent to LibreOffice"))
    with pytest.raises(ValueError, match="unpacks to 120 MB"):
        P.meta(str(proj), "bomb.docx")


def test_a_file_in_utf_16_is_shown_read_only_with_its_words(proj):
    (proj / "a.txt").write_bytes("مرحبا 4711".encode("utf-16"))
    r = FA.read(str(proj), "a.txt")
    assert r["kind"] == "text" and r["readonly"] and "مرحبا 4711" in r["text"]


def test_a_project_keeps_no_sentence_as_a_files_words_and_says_why(proj, monkeypatch, tmp_path):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    pid = PS.create("P")["id"]
    r = PS.knowledge_add(pid, "plan.dwg", b"AC1032" + b"\0\xf0\x01" * 900)
    assert not r["readable"]
    k = PS.knowledge_list(pid)[0]
    assert not k["readable"] and "export it as PDF or DXF" in k["why"]
    PS.knowledge_add(pid, "budget.numbers", numbers())
    index = PS._index(PS._exists(pid))
    kept = index["plan.dwg"]
    assert (kept["chars"], kept["chunks"], kept["head"]) == (0, [], ""), kept          # not the whole record: it also holds the time it was added
    assert "1234567.89" in index["budget.numbers"]["chunks"][0]


def test_bytes_an_older_version_kept_as_text_are_dropped(proj, monkeypatch):
    p = proj / "shop.rar"
    p.write_bytes(b"Rar!\x1a\x07\x01\x00" + b"\0\xf1" * 400)
    (proj / ".meshpool" / "reads" / "_same").mkdir(parents=True)
    key = OS_._memo_key("read_document", p)
    monkeypatch.setattr(docread, "READER_VERSION", 19)
    OS_._memo_put(key, ("Rar! noise", False))
    OS_._MEMO.clear()
    monkeypatch.undo()
    monkeypatch.setenv("MESHPOOL_PROJECT", str(proj))
    assert "noise" not in OS_.read_document(str(p))[0]
