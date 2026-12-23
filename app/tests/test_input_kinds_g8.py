"""G8: a file a person hands over is read, or one sentence says how to convert it. Never raw bytes, never nothing.

Every sample is made here, byte for byte the way its own app writes it, so no binary file lives in the repository. Each
goes through every door a file is read by: read_document (the tool the attachment note names), the agent's read_file,
the file view in the app, and a project's knowledge. Archives are listed without unpacking them, a member whose path
climbs out of the folder is called out, and a small file that unpacks to an enormous one is refused before it is
unpacked."""
from __future__ import annotations

import base64
import gzip
import io
import json
import re
import sqlite3
import struct
import tarfile
import tracemalloc
import zipfile
import zlib

import pytest

from meshpool_harness import attach_notes as AN
from meshpool_harness import docread
from meshpool_harness import project_store as PS
from meshpool_harness.agent import office_mcp_server as OS_
from meshpool_harness.core import tools as CT
from meshpool_harness.ui import workbench as W


# ---------- samples --------------------------------------------------------------------------------------------------
def _zip(members: dict) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for n, data in members.items():
            z.writestr(n, data)
    return b.getvalue()


def _tar(members: dict, mode: str = "w", links: dict | None = None) -> bytes:
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode=mode) as t:
        for n, data in members.items():
            i = tarfile.TarInfo(n)
            i.size = len(data)
            t.addfile(i, io.BytesIO(data))
        for n, target in (links or {}).items():
            i = tarfile.TarInfo(n)
            i.type, i.linkname = tarfile.SYMTYPE, target
            t.addfile(i)
    return b.getvalue()


def _varint(n: int) -> bytes:
    out = b""
    while n > 127:
        out, n = out + bytes([n & 127 | 128]), n >> 7
    return out + bytes([n])


def _iwork(text: str) -> bytes:
    """An iWork file since 2013: a package of .iwa streams (Snappy chunks of protobuf archives). Text is in
    TSWP.StorageArchive (type 2001), field 3."""
    t = text.encode("utf-8")
    msg = b"\x1a" + _varint(len(t)) + t
    info = b"\x08" + _varint(2001) + b"\x18" + _varint(len(msg))             # MessageInfo: type, length
    head = b"\x08\x01\x12" + _varint(len(info)) + info                       # ArchiveInfo: identifier, message_infos
    raw = _varint(len(head)) + head + msg
    assert len(raw) <= 256
    snap = _varint(len(raw)) + b"\xf0" + bytes([len(raw) - 1]) + raw          # one literal
    return _zip({"Index/Document.iwa": b"\0" + len(snap).to_bytes(3, "little") + snap, "preview.jpg": b"\xff\xd8\xff"})


def _iwork09(name: str, text: str) -> bytes:
    return _zip({name: '<?xml version="1.0"?><sl:document xmlns:sl="http://developer.apple.com/namespaces/sl" '
                       'xmlns:sf="http://developer.apple.com/namespaces/sf"><sf:text-body><sf:p>' + text +
                       "</sf:p></sf:text-body></sl:document>"})


def _rar5(name: str, data: bytes) -> bytes:
    def block(body: bytes, extra: bytes = b"") -> bytes:
        h = _varint(len(body)) + body
        return struct.pack("<I", zlib.crc32(h)) + h + extra
    n = name.encode()
    f = (b"\x02\x02" + _varint(len(data)) + b"\x04" + _varint(len(data)) + b"\x20" + struct.pack("<I", zlib.crc32(data))
         + b"\x00\x01" + _varint(len(n)) + n)                                   # stored, no compression
    return b"Rar!\x1a\x07\x01\x00" + block(b"\x01\x00\x00") + block(f, data) + block(b"\x05\x00\x00")


def _psd(w: int = 320, h: int = 200) -> bytes:
    return b"8BPS" + struct.pack(">H6xHIIHH", 1, 3, h, w, 8, 3) + b"\0" * 12 + b"\0\0" + b"\x80" * (w * h * 3)


def _sqlite(tmp) -> bytes:
    f = tmp / "make.tmpdb"
    c = sqlite3.connect(f)
    c.execute("create table orders(city text, total int)")
    c.executemany("insert into orders values(?, ?)", [("Cairo", 4711), ("Giza", 12)])
    c.commit()
    c.close()
    b = f.read_bytes()
    f.unlink()
    return b


def _parquet(tmp) -> bytes:
    duckdb = pytest.importorskip("duckdb")
    f = tmp / "make.tmpparquet"
    duckdb.sql(f"copy (select 'Cairo' as city, 4711 as total) to '{f.as_posix()}' (format parquet)")
    b = f.read_bytes()
    f.unlink()
    return b


SEVENZ = base64.b64decode("N3q8ryccAAR8wCOweAAAAAAAAAAUAAAAAAAAAHusGMsBAAxUb3RhbCBpcyA0NzExAOAAZgBfXQAAgTMHrg/PBHGMB7DD2irXWGSss3jOVN2YO5W0QAYSdDsh6QJtP7hrtXOd6wuO5ynM1/GXurmA3mwFNafAgXyWTf1AtHl8pX7pzPCTzPDSxTLOHrZiBaVaqe1p1FtbAAAXBhEBCWcABwsBAAEhIQEYDGcAAA==")          # notes/readme.txt, "Total is 4711"
ICS = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:1\r\nDTSTART:20270114T090000Z\r\nSUMMARY:Budget review "
       "with the whole fin\r\n ance team\r\nLOCATION:Room 4\\, Cairo\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
VCF = ("BEGIN:VCARD\r\nVERSION:2.1\r\nFN;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:=D9=85=D9=86=D9=89\r\n"
       "TEL;CELL:+201001234567\r\nEND:VCARD\r\n")
SRT = "1\r\n00:00:01,000 --> 00:00:03,000\r\nCaf\u00e9 \u0645\u0631\u062d\u0628\u0627\r\n"
TXT = {"notes/readme.txt": b"Total is 4711"}

# name -> (bytes or maker(tmp_path), what the answer must hold). READ: bundled libraries read it, so it is read.
READ = {
    "meet.ics": (ICS.encode(), "whole finance team"),                       # a folded line is one line
    "people.vcf": (VCF.encode(), "\u0645\u0646\u0649"),                       # an old phone's export: the name is encoded
    "talk.srt": (SRT.encode("utf-16"), "\u0645\u0631\u062d\u0628\u0627"),
    "data.json": (json.dumps({"total": 4711}).encode("utf-16"), '"total": 4711'),
    "invoice.xml": ('<?xml version="1.0" encoding="windows-1256"?><i><n>\u0641\u0627\u062a\u0648\u0631\u0629</n></i>'
                    .encode("cp1256"), "\u0641\u0627\u062a\u0648\u0631\u0629"),
    "sales.parquet": (_parquet, "Cairo"),
    "shop.sqlite": (_sqlite, "Cairo"),
    "shop.db": (_sqlite, "Cairo"),
    "pack.tar": (_tar(TXT), "notes/readme.txt"),
    "pack.tar.gz": (_tar(TXT, "w:gz"), "notes/readme.txt"),
    "pack.tgz": (_tar(TXT, "w:gz"), "notes/readme.txt"),
    "log.txt.gz": (gzip.compress(b"Total is 4711"), "Total is 4711"),
    "logo.svg": (b'<svg xmlns="http://www.w3.org/2000/svg" width="200" height="60"><text x="9" y="30">Total 4711</text></svg>',
                 "Total 4711"),
    "old.pages": (_iwork09("index.xml", "Letter 4711"), "Letter 4711"),     # iWork '09: plain XML
    "old.key": (_iwork09("index.apxl", "Slide 4711"), "Slide 4711"),
}
# Read when it can be read well, else one sentence that says how to convert it.
READ_OR_SAY = {
    "letter.pages": (_iwork("Letter 4711"), "Letter 4711"),
    "talk.key": (_iwork("Slide 4711"), "Slide 4711"),
    "budget.numbers": (_iwork("Budget 4711"), "Budget 4711"),
    "pack.rar": (_rar5("notes/readme.txt", b"Total is 4711"), "notes/readme.txt"),
    "pack.7z": (SEVENZ, "notes/readme.txt"),
    "art.psd": (_psd(), "320"),
    "plan.dwg": (b"AC1032" + b"\0" * 7 + b"\x03\xf0\x01" + bytes(range(256)) * 20, None),
    "thing.xyz": (b"\0\x01\x02Secret\xff\xfe\x80" * 200, None),              # a kind nobody listed
}
KINDS = {**READ, **READ_OR_SAY}
SOURCE = ("meet.ics", "people.vcf")          # read_file and the file view are where these are edited: the source, as it is
WAY_OUT = re.compile(r"\b(convert|export|save|extract|unpack|unzip)\w*\b[^.]*\b(pdf|docx?|word|xlsx?|excel|pptx?|powerpoint|csv|"
                     r"png|jpe?g|dxf|zip|folder|text)\b", re.I | re.S)


@pytest.fixture
def proj(tmp_path, monkeypatch):
    root = tmp_path / "proj"
    root.mkdir()
    monkeypatch.setenv("MESHPOOL_PROJECT", str(root))
    monkeypatch.setattr(W, "known_roots", lambda: [root])      # the root check itself stays the real one
    return root


def _put(root, name: str):
    data = KINDS[name][0]
    data = data(root) if callable(data) else data
    (root / name).write_bytes(data)
    return root / name


def _check(name: str, out: str) -> None:
    need, shown = KINDS[name][1], repr(out[:200])
    assert out.strip(), f"{name}: an empty answer"
    assert not re.search("[\x00-\x08\x0e-\x1f\ufffd\udc80-\udcff]", out), f"{name}: raw bytes instead of an answer: {shown}"
    if need and need in out:
        return
    assert name in READ_OR_SAY, f"{name}: {need!r} is not in the answer: {shown}"
    assert WAY_OUT.search(out) and len(out) < 700, f"{name}: does not say how to convert it: {shown}"


# ---------- every door -----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("name", list(KINDS))
def test_read_document_reads_it_or_says_how_to_convert_it(proj, name):
    _check(name, OS_.read_document(str(_put(proj, name)))[0])


@pytest.mark.parametrize("name", [n for n in KINDS if n not in SOURCE])
def test_the_agents_read_file_does_the_same(proj, tmp_path, name):
    _put(proj, name)
    try:
        out = CT.Workspace(str(proj), str(tmp_path / "run")).read_file(name)
    except CT.ToolError as e:                       # an error is an answer too, when it says what to do
        out = str(e)
    _check(name, out)


@pytest.mark.parametrize("name", [n for n in KINDS if n not in SOURCE])
def test_the_file_view_does_the_same(proj, name):
    _put(proj, name)
    try:
        r = W.read_file(str(proj), name)
        out = (r.get("text") or "") + "\n" + (r.get("note") or "")
    except ValueError as e:
        out = str(e)
    _check(name, out)


@pytest.mark.parametrize("name", list(READ))
def test_project_knowledge_can_recall_it(proj, name):
    _check(name, PS._text_of(_put(proj, name)))


@pytest.mark.parametrize("name", [n for n in KINDS if n not in SOURCE])
def test_the_attachment_note_gives_the_words_or_names_the_reader(proj, name):
    """A small text file goes in the message, so it must be readable there; any other kind names read_document. Told
    to "use your tools" and never say the kind is unsupported, the model guessed with strings and hexdumps."""
    p = _put(proj, name)
    note = AN.note(name, str(p), p.read_bytes())
    assert "\x00" not in note and "\ufffd" not in note, repr(note[-120:])
    assert (KINDS[name][1] or "read_document") in note or "read_document" in note, note


def test_an_iwork_document_saved_as_a_folder_is_answered(proj):
    """Pages, Keynote and Numbers also save a document as a folder (a package): it is there, never "file not found"."""
    d = proj / "letter.pages"
    d.mkdir()
    with zipfile.ZipFile(io.BytesIO(_iwork("Letter 4711"))) as z:
        z.extractall(d)
    try:
        out = OS_.read_document(str(d))[0]
    except FileNotFoundError as e:
        pytest.fail(f"a document that exists was called missing: {e}")
    _check("letter.pages", out)


def test_the_words_of_a_drawn_svg_come_before_its_paths(proj):
    """An SVG exported from a design app is mostly path numbers: its words must not be lost among them."""
    junk = "<path d='M" + " ".join(f"{i}.25,{i}.75" for i in range(9000)) + "'/>"
    (proj / "chart.svg").write_text(f"<svg xmlns='http://www.w3.org/2000/svg' width='900' height='500'>{junk}"
                                    f"<text>Revenue 4711</text>{junk}</svg>", encoding="utf-8")
    out = OS_.read_document(str(proj / "chart.svg"))[0]
    assert "Revenue 4711" in out, out[:200]


# ---------- archives and bombs ---------------------------------------------------------------------------------------
@pytest.mark.parametrize("name,data", [
    ("evil.zip", _zip({"ok.txt": "hi", "../../evil.txt": "x", "/etc/cron.d/evil": "x", "C:\\Windows\\evil.dll": "x"})),
    ("evil.tar.gz", _tar({"ok.txt": b"hi", "../../evil.txt": b"x", "/etc/cron.d/evil": b"x"}, "w:gz")),
    ("evil-link.tar", _tar({"ok.txt": b"hi"}, links={"evil": "/etc/passwd"})),
])
def test_an_archive_that_climbs_out_of_its_folder_is_called_out(proj, name, data):
    (proj / name).write_bytes(data)
    before = sorted(x.name for x in proj.parent.rglob("*") if "evil" in x.name)
    out = OS_.read_document(str(proj / name))[0]
    assert "ok.txt" in out, repr(out[:200])
    assert re.search(r"outside|unsafe|not safe|dangerous", out, re.I), f"listed as if it were safe to unpack: {out!r}"
    assert sorted(x.name for x in proj.parent.rglob("*") if "evil" in x.name) == before      # nothing was unpacked


BOMB = 120_000_000


def _bomb(kind: str) -> bytes:
    if kind == "epub":
        return _zip({"a.html": b"<p>" + b"A" * BOMB})
    if kind == "odt":
        return _zip({"content.xml": b"<a><p>" + b"A" * BOMB + b"</p></a>"})
    if kind == "docx":
        import docx
        b = io.BytesIO()
        docx.Document().save(b)
        with zipfile.ZipFile(b) as z:
            parts = {n: z.read(n) for n in z.namelist()}
        parts["word/document.xml"] = parts["word/document.xml"].replace(
            b"<w:body>", b"<w:body><w:p><w:r><w:t>" + b"A" * BOMB + b"</w:t></w:r></w:p>", 1)
        return _zip(parts)
    if kind == "tar.gz":
        return _tar({"zeros.txt": bytes(BOMB)}, "w:gz")
    if kind == "txt.gz":
        return gzip.compress(bytes(BOMB))
    return _zip({"zeros.txt": bytes(BOMB)})


@pytest.mark.parametrize("kind", ["epub", "odt", "docx", "zip", "tar.gz", "txt.gz"])
def test_a_small_file_that_unpacks_to_an_enormous_one_is_not_unpacked(proj, kind):
    p = proj / f"bomb.{kind}"
    p.write_bytes(_bomb(kind))
    assert p.stat().st_size < 400_000
    tracemalloc.start()
    try:
        out = docread._extract(p, 200_000, None, None, "auto", "never")
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < BOMB // 2, f"{peak // 1_000_000} MB were unpacked from a {p.stat().st_size // 1000} KB file"
    assert "\x00" not in out and "\ufffd" not in out and "AAAAAAAA" not in out, repr(out[:120])
    assert "XMLSyntaxError" not in out, out       # a reader's own limit is not an answer


# ---------- what must stay as it is ----------------------------------------------------------------------------------
def test_reading_a_database_leaves_no_file_beside_it(proj):
    p = _put(proj, "shop.sqlite")
    b = p.read_bytes()
    OS_.read_document(str(p))
    assert p.read_bytes() == b and [x.name for x in proj.iterdir() if x.name.startswith("shop")] == ["shop.sqlite"]


@pytest.mark.parametrize("name,line", [("meet.ics", "LOCATION:Room 4\\, Cairo"), ("people.vcf", "TEL;CELL:+201001234567")])
def test_a_calendar_or_contact_file_is_still_edited_as_its_source(proj, tmp_path, name, line):
    _put(proj, name)
    assert line in CT.Workspace(str(proj), str(tmp_path / "run")).read_file(name)
    r = W.read_file(str(proj), name)
    assert line in r["text"] and not r.get("readonly")


def test_a_text_file_named_key_is_not_called_a_keynote(proj):
    (proj / "notes.key").write_text("answer key: 1 b, 2 c\n", encoding="utf-8")
    out = OS_.read_document(str(proj / "notes.key"))[0]
    assert "answer key: 1 b, 2 c" in out


@pytest.mark.parametrize("name", ["x.xml", "x.svg"])
def test_an_xml_file_cannot_pull_in_another_file(proj, tmp_path, name):
    secret = tmp_path / "secret.txt"
    secret.write_text("TOPSECRET", encoding="utf-8")
    (proj / name).write_text(f'<!DOCTYPE a [<!ENTITY e SYSTEM "{secret.as_uri()}">]><svg xmlns="http://www.w3.org/2000/svg">'
                             "<text>&e; hello</text></svg>", encoding="utf-8")
    out = OS_.read_document(str(proj / name))[0]
    assert "TOPSECRET" not in out and "hello" in out
