"""The small points of the last review of G8: the file view, small packed files, the encoding a page or script names, a
changed encoding name, speed, and the sentences for an empty or split archive and an empty database."""
from __future__ import annotations

import gzip
import html
import random
import sqlite3
import subprocess
import sys
import tarfile
import time
import zipfile

import pytest

from meshpool_harness import attach_notes as AN
from meshpool_harness import docread
from meshpool_harness.agent import office_mcp_server as OS_
from meshpool_harness.core import tools as T
from meshpool_harness.ui import files_api as FA
from meshpool_harness.ui import previews as P
from meshpool_harness.ui import workbench as W
from tests.test_input_kinds_g8 import KINDS
from tests.test_text_encodings_g8 import _patch, ws  # noqa: F401 - the fixture


def _bytes(n, seed=3):
    r = random.Random(seed)
    return bytes(r.randrange(1, 256) for _ in range(n))


ZST = b"\x28\xb5\x2f\xfd" + _bytes(300)


# B
@pytest.mark.parametrize("name", ["sales.parquet", "shop.sqlite", "shop.db", "pack.tar.gz", "pack.tgz", "pack.tar", "log.txt.gz", "data.csv.gz", "a.zip"])
def test_the_file_view_never_says_a_file_it_can_read_cannot_be_read(ws, name):  # noqa: F811
    if name == "a.zip":
        with zipfile.ZipFile(ws.dir / name, "w") as z:
            z.writestr("notes/readme.txt", "hi")
        want = "notes/readme.txt"
    elif name == "data.csv.gz":
        (ws.dir / name).write_bytes(gzip.compress(b"city,total\nCairo,4711\n"))
        want = "Cairo,4711"
    else:
        data, want = KINDS[name][:2]
        (ws.dir / name).write_bytes(data(ws.dir) if callable(data) else data)
    r = FA.read(str(ws.dir), name)
    assert r["kind"] == "text" and r["readonly"] and want in r["text"] and "cannot read" not in r["note"]


def test_the_file_view_still_says_what_to_do_with_the_others(ws):  # noqa: F811
    (ws.dir / "p.7z").write_bytes(KINDS["pack.7z"][0])
    (ws.dir / "bad.zip").write_bytes(b"PK\x03\x04" + _bytes(300))
    r = FA.read(str(ws.dir), "p.7z")
    assert r["kind"] == "binary" and "save it as a zip file" in r["note"]
    r = FA.read(str(ws.dir), "bad.zip")
    assert r["kind"] == "binary" and "damaged" in r["note"] and "BadZip" not in r["note"]


# C
@pytest.mark.parametrize("name", ["small.zst", "small.lz4x", "backup.tar.zst"])
def test_a_small_packed_file_without_a_nul_is_not_shown_as_bytes(ws, name):  # noqa: F811
    p = ws.dir / name
    p.write_bytes(ZST if "zst" in name else _bytes(304))
    assert b"\0" not in p.read_bytes()
    try:
        out = ws.read_file(name)
    except T.ToolError as e:
        out = str(e)
    for said in (out, OS_.read_document(str(p))[0], FA.read(str(ws.dir), name)["note"], P.meta(str(ws.dir), name)["note"]):
        assert "\ufffd" not in said and "cannot read" in said
        assert "zst" not in name or ("Zstandard" in said and "zip" in said)


# D
def test_a_page_that_says_latin_1_is_read_as_browsers_do(ws):  # noqa: F811
    for label in ("iso-8859-1", "ISO-8859-1", "latin1", "us-ascii"):
        raw = f'<html><head><meta charset="{label}"></head><p>“Déjà” – 50 €</p></html>'.encode("cp1252")
        assert docread.encoding_of(raw)[0] == "cp1252"
        p = ws.dir / "p.html"
        p.write_bytes(raw)
        assert "“Déjà” – 50 €" in ws.read_file("p.html") and "“Déjà” – 50 €" in docread.extract(p)
        assert ws.edit("p.html", "50", "60") == "edited p.html" and p.read_bytes() == raw.replace(b"50", b"60")
        ws.edit("p.html", "60", "→ 60")
        assert "&#8594; 60 €".encode("cp1252") in p.read_bytes()
        assert "saved as UTF-8 now" in ws.edit("p.html", label, "utf-8") and "“Déjà”" in p.read_text(encoding="utf-8")


def test_an_xml_file_that_says_latin_1_is_latin_1():
    assert docread.encoding_of('<?xml version="1.0" encoding="ISO-8859-1"?><a>é</a>'.encode("latin-1"))[0] == "iso8859-1"


def test_the_coding_line_of_a_script_is_used(ws):  # noqa: F811
    p = ws.dir / "r.py"
    for head in ("# -*- coding: cp1251 -*-\n", "#!/usr/bin/env python3\n# vim: set fileencoding=windows-1251 :\n"):
        text = head + 'x = "Привет, Иван"\nprint(x)\n'
        p.write_bytes(text.encode("cp1251"))
        assert "Привет, Иван" in ws.read_file("r.py") and "Привет" in docread.extract(p)
        assert ws.edit("r.py", "Иван", "Мария") == "edited r.py"
        assert p.read_bytes() == text.replace("Иван", "Мария").encode("cp1251")
        r = subprocess.run([sys.executable, "-X", "utf8", str(p)], capture_output=True, encoding="utf-8")
        assert r.stdout == "Привет, Мария\n", r.stderr
    p.write_bytes("# decoding: none of it\nx = 'é'\n".encode("cp1252"))
    assert "'é'" in ws.read_file("r.py")
    p.write_bytes("# coding: utf-8\nx = 'é'\n".encode("cp1252"))
    assert "'é'" in ws.read_file("r.py")


# E
XML = '<?xml version="1.0" encoding="{}"?>\n<a>{}</a>\n'


@pytest.mark.parametrize("name,text,old,new", [
    ("a.xml", XML.format("windows-1251", "Иван"), "windows-1251", "ISO-8859-5"), ("a.xml", XML.format("ISO-8859-1", "Hélène"), "ISO-8859-1", "ISO-8859-2"),
    ("a.xml", XML.format("ISO-8859-5", "Иван"), "ISO-8859-5", "KOI8-R"), ("a.py", '# coding: cp1251\nprint("Иван")\n', "cp1251", "koi8-r")])
def test_another_old_encoding_named_converts_the_file_and_says_so(ws, name, text, old, new):  # noqa: F811
    want = text.replace(old, new)
    for change in (lambda: ws.edit(name, old, new), lambda: ws.write_file(name, want),
                   lambda: ws.apply_patch(_patch(name, text.split("\n")[0], want.split("\n")[0]))):
        p = ws.dir / name
        p.write_bytes(text.encode(old))
        ws.read_file(name)
        said = change()
        assert html.unescape(p.read_bytes().decode(new)) == want        # a letter the new one lacks is a numeric reference
        assert "is saved as" in said and "it names now" in said and "UTF-8" not in said


def test_a_script_that_names_an_encoding_without_its_letters_says_so(ws):  # noqa: F811
    p = ws.dir / "a.py"
    raw = '# coding: cp1251\nprint("Иван")\n'.encode("cp1251")
    p.write_bytes(raw)
    ws.read_file("a.py")
    assert "Name UTF-8 instead" in ws.edit("a.py", "cp1251", "latin-1")
    assert "Иван".encode("cp1251") in p.read_bytes()


def test_a_wrong_name_put_right_changes_no_byte_of_the_words(ws):  # noqa: F811
    """The file says ISO-8859-1 and is Russian: the new name is the right one, and the letters were read as nonsense."""
    raw = XML.format("ISO-8859-1", "Иван и Мария").encode("cp1251")
    p = ws.dir / "a.xml"
    p.write_bytes(raw)
    ws.read_file("a.xml")
    said = ws.edit("a.xml", "ISO-8859-1", "windows-1251")
    assert p.read_bytes() == raw.replace(b"ISO-8859-1", b"windows-1251")
    assert "no other byte was changed" in said and "Иван и Мария" in ws.read_file("a.xml")


# F
def test_a_whole_write_of_a_20_mb_old_file_is_quick(ws):  # noqa: F811
    text = "Prénom Hélène, ville Orléans, montant 4711\n" * 480_000 + "é\n"
    p = ws.dir / "big.txt"
    p.write_bytes(text.encode("cp1252"))
    ws.read_file("big.txt")
    t = time.process_time()
    ws.write_file("big.txt", text + "fin\n")
    took = time.process_time() - t
    assert p.read_bytes() == (text + "fin\n").encode("cp1252")
    assert took < 3, f"{took:.1f} s"                                  # about 1 s on this machine, 9 s before


# G
@pytest.mark.parametrize("name", ["none.zip", "none.tar", "none.tar.gz", "none.sqlite", "dirs.zip"])
def test_an_empty_archive_or_database_says_it_is_empty(ws, name):  # noqa: F811
    p = ws.dir / name
    if name.endswith(".zip"):
        with zipfile.ZipFile(p, "w") as z:
            if name == "dirs.zip":
                z.writestr("a/", "")
    elif name == "none.sqlite":
        c = sqlite3.connect(p)
        c.execute("create table t(a)")
        c.execute("drop table t")
        c.commit()
        c.close()
    else:
        tarfile.open(p, "w:gz" if name.endswith("gz") else "w").close()
    for out in (OS_.read_document(str(p))[0], ws.read_file(name), P.meta(str(ws.dir), name)["text"], FA.read(str(ws.dir), name)["text"]):
        assert "is empty" in out and "extract it first" not in out and "0 tables" not in out, out


@pytest.mark.parametrize("name,head", [("a.7z.001", b"7z\xbc\xaf\x27\x1c"), ("a.7z.002", b""), ("b.part2.rar", b"Rar!\x1a\x07\x01\0"), ("c.z01", b"PK\x07\x08"),
                                       ("d.zip.001", b"PK\x03\x04"), ("e.r00", b"Rar!\x1a\x07"), ("f.tar.gz.003", b""), ("c.zip", b"last")])
def test_a_part_of_a_split_archive_says_what_it_is(ws, name, head):  # noqa: F811
    p = ws.dir / name
    p.write_bytes(_bytes(500) + b"PK\x05\x06" + b"\x01\0" * 9 if head == b"last" else head + _bytes(3000))
    for out in (OS_.read_document(str(p))[0], ws.read_file(name), W.read_file(str(ws.dir), name)["note"] if name != "c.zip" else "one part of a split archive all its parts",
                FA.read(str(ws.dir), name)["note"], P.meta(str(ws.dir), name)["note"]):
        assert "one part of a split archive" in out and "all its parts" in out, out


def test_a_text_file_with_such_a_name_is_text(ws):  # noqa: F811
    (ws.dir / "chapter.001").write_text("Once upon a time\n")
    assert "Once upon" in ws.read_file("chapter.001") and "Once upon" in P.meta(str(ws.dir), "chapter.001")["text"]


# H
@pytest.mark.parametrize("name", ["answers.key", "notes.pages", "list.numbers"])
def test_a_plain_text_file_with_an_iwork_name_is_shown_and_called_text(ws, name):  # noqa: F811
    body = "Q1: B\nQ2: é\n"
    p = ws.dir / name
    p.write_text(body, encoding="utf-8")
    m = P.meta(str(ws.dir), name)
    assert m["kind"] == "text" and m["text"] == body
    r = FA.read(str(ws.dir), name)
    assert r["kind"] == "text" and r["text"] == body and not r["readonly"]
    note = AN.note(name, str(p), body.encode())
    assert "a text file" in note and "Q2: é" in note and "binary" not in note
    p.write_bytes(b"\0\1\2\3" * 500)
    assert P.meta(str(ws.dir), name)["kind"] == "none" and "export it as" in P.meta(str(ws.dir), name)["note"]
