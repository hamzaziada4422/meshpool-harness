"""One file of every kind the app shows a sentence about: what it reads in it, that only a part is shown, or why it cannot
be read. Used by test_arabic_files.py; the makers are those of the G8 and G8B tests."""
from __future__ import annotations

import gzip
import io
import sqlite3
import tarfile
import zipfile
from pathlib import Path

from meshpool_harness import docread_more as MORE
from tests.test_input_kinds_g8 import KINDS, _iwork
from tests.test_input_kinds_more_g8 import f, iwa, numbers, pack, ref

JUNK = bytes((i * 73 + 11) % 255 + 1 for i in range(3000))
OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 600


def _parquet(p: Path, n: int) -> None:
    import duckdb
    duckdb.sql(f"copy (select 'City ' || i as city, i - 3 as total, (i % 7) / 8.0 - 0.5 as \"التغيير\", 'ab'::blob as pic "
               f"from range(1, {n + 1}) t(i)) to '{p.as_posix()}' (format parquet)")


def _db(p: Path, n: int, more: int = 0, wal: bool = False) -> None:
    c = sqlite3.connect(p)
    c.execute("create table orders (city text, total integer, pic blob)")
    c.executemany("insert into orders values (?, ?, ?)", [(f"City {i}", i - 3, b"\0\xff" * 50) for i in range(1, n + 1)])
    c.execute("create view best as select * from orders")
    for i in range(more):
        c.execute(f"create table extra{i} (a text)")
    c.commit()
    c.close()
    if wal:
        p.with_name(p.name + "-wal").write_bytes(b"x")


def _zip(p: Path, members: dict, links: dict | None = None, how: int = zipfile.ZIP_DEFLATED) -> None:
    with zipfile.ZipFile(p, "w", how) as z:
        for n, d in members.items():
            z.writestr(n, d)
        for n, target in (links or {}).items():
            i = zipfile.ZipInfo(n)
            i.external_attr = 0o120777 << 16
            z.writestr(i, target)


def _keynote() -> bytes:
    def slide(n: int, title: str, body: str, note: str) -> bytes:
        return iwa((n, 5, f(5, ref(n + 1))), (n + 1, 7, b"", [n + 3]), (n + 2, 2001, f(3, body)),
                   (n + 3, 2001, f(3, title)), (n + 4, 15, f(1, ref(n + 5))), (n + 5, 2001, f(1, 4) + f(3, note)))
    return pack({"Index/Document.iwa": iwa((1, 1, f(2, ref(2))), (2, 2, f(3, f(2, ref(30)) + f(2, ref(31)))),
                                           (30, 4, f(2, ref(100)) + f(4, 1)), (31, 4, f(2, ref(200)))),
                 "Index/Slide-1.iwa": slide(100, "First", "b1", "say 1"), "Index/Slide-2.iwa": slide(200, "Second", "b2", "say 2")})


def make(d: Path) -> list[str]:
    """Writes them into d; the names."""
    def put(name: str, data: bytes) -> None:
        (d / name).write_bytes(data)
    for name, (data, *_) in KINDS.items():
        put(name, data(d) if callable(data) else data)
    for ext in MORE.SAY:
        put("sample" + ext, b"\x07\x00\x01\x02" + JUNK)
    for ext in (".exe", ".ttf"):
        put("tool" + ext, b"MZ\0\1" + JUNK)
    _parquet(d / "long.parquet", 1000)
    _parquet(d / "one.parquet", 1)
    _db(d / "long.sqlite", 1000, wal=True)
    _db(d / "short.db", 2)
    _db(d / "many.sqlite", 1, more=45)
    c = sqlite3.connect(d / "none.sqlite")
    c.execute("create table t(a)")
    c.execute("drop table t")
    c.commit()
    c.close()
    put("locked.sqlite", b"\0\1" + JUNK)
    put("budget2.numbers", numbers())
    put("slides.key", _keynote())
    put("long.pages", _iwork("Letter 4711"))
    put("damaged.numbers", pack({"Index/Document.iwa": b"\0\x01junk"}))
    put("secret.pages", pack({".iwpv2": b"x"}))
    put("notext.key", pack({"Data/a.jpg": b"x"}))
    _zip(d / "one.zip", {"notes/readme.txt": "h"})
    _zip(d / "two.zip", {"a.txt": "hi", "تقرير.txt": "hello"})
    _zip(d / "many.zip", {f"f{i}.txt": "x" * i for i in range(420)})
    _zip(d / "none.zip", {})
    _zip(d / "unsafe.zip", {"ok.txt": "hi", "../up.txt": "hello"}, {"link": "../../etc/passwd"})
    _zip(d / "huge.zip", {"zeros.bin": b"\0" * 210_000_000})
    _zip(d / "pass.zip", {"a.txt": "hi"})
    raw = bytearray((d / "pass.zip").read_bytes())
    raw[6] |= 1
    raw[raw.rfind(b"PK\x01\x02") + 8] |= 1
    put("pass.zip", bytes(raw))
    put("bad.zip", b"PK\x03\x04" + JUNK)
    put("a.7z.001", b"7z\xbc\xaf\x27\x1c" + JUNK)
    tarfile.open(d / "none.tar", "w").close()
    b = io.BytesIO()
    _zip(d / "in.docx", {"a": "b"})
    put("report.docx.gz", gzip.compress((d / "in.docx").read_bytes()))
    (d / "in.docx").unlink()
    put("long.log.gz", gzip.compress(b"a line of the log\n" * 9000))
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="200" height="60"><text x="9" y="30">Total 4711</text></svg>'
    put("logo.svgz", gzip.compress(svg))
    put("logo2.svg.gz", gzip.compress(svg.replace(b"Total 4711", b"")))
    put("empty.sqlite", b"")
    put("empty.docx", b"")
    put("empty.pages", b"")
    put("blank.rtf", b"")
    _zip(d / "bomb.docx", {"word/document.xml": b"A" * 120_000_000})
    put("secret.docx", OLE + "EncryptedPackage".encode("utf-16-le"))
    put("secret.xlsx", OLE + "EncryptedPackage".encode("utf-16-le"))
    put("renamed.pptx", OLE)
    _zip(d / "half.docx", {"word/document.xml": "<w:document"})
    put("bad.docx", b"PK\x03\x04" + JUNK)
    put("bad.xlsx", b"PK\x03\x04" + JUNK)
    put("bad.pdf", b"%PDF-1.4\n" + JUNK)
    put("old.doc", OLE)
    put("old.ppt", OLE)
    put("letter.txt", "Déjà vu, 50 €".encode("cp1252"))
    put("letter16.txt", "مرحبا 4711".encode("utf-16"))
    put("big.txt", b"a line\n" * 300_001)
    b.close()
    return sorted(x.name for x in d.iterdir() if not x.name.endswith("-wal"))
