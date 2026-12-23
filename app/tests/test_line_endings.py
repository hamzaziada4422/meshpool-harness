"""Edits keep each file's own line endings, BOM and bytes, on every platform (Python's text mode would turn every \\n
into CRLF on Windows and drop a CRLF file's endings on Mac and Linux)."""
from meshpool_harness.core import tools as T
from meshpool_harness.core.tools import Workspace


def _ws(tmp_path, name, data: bytes, read=True):
    (tmp_path / name).write_bytes(data)
    ws = Workspace(str(tmp_path), str(tmp_path / "out"))
    if read:
        ws.read_file(name)
    return ws


def test_crlf_file_stays_crlf_after_edit(tmp_path):
    ws = _ws(tmp_path, "a.py", b"a = 1\r\nb = 2\r\nc = 3\r\n")
    ws.edit("a.py", "b = 2", "b = 20\nb2 = 21")
    assert (tmp_path / "a.py").read_bytes() == b"a = 1\r\nb = 20\r\nb2 = 21\r\nc = 3\r\n"


def test_crlf_multi_line_old_matches_exactly(tmp_path):
    ws = _ws(tmp_path, "a.txt", b"one\r\ntwo\r\nthree\r\n")
    r = ws.edit("a.txt", "one\ntwo", "ONE\nTWO")
    assert "normalising" not in r                      # an exact match, not the fuzzy fallback
    assert (tmp_path / "a.txt").read_bytes() == b"ONE\r\nTWO\r\nthree\r\n"


def test_lf_file_stays_lf_even_on_windows(tmp_path, monkeypatch):
    ws = _ws(tmp_path, "a.py", b"a = 1\nb = 2\n")
    ws.edit("a.py", "a = 1", "a = 10")
    assert (tmp_path / "a.py").read_bytes() == b"a = 10\nb = 2\n"


def test_bom_kept(tmp_path):
    ws = _ws(tmp_path, "a.cs", b"\xef\xbb\xbfclass A {}\r\n")
    ws.edit("a.cs", "class A {}", "class B {}")
    assert (tmp_path / "a.cs").read_bytes() == b"\xef\xbb\xbfclass B {}\r\n"


def test_non_utf8_bytes_survive_an_edit(tmp_path):
    ws = _ws(tmp_path, "a.txt", b"caf\xe9\nx = 1\n")             # Latin-1, not UTF-8
    ws.edit("a.txt", "x = 1", "x = 2")
    assert (tmp_path / "a.txt").read_bytes() == b"caf\xe9\nx = 2\n"
    assert "café" in ws.read_file("a.txt")                   # the model sees the letter, and can edit the line it is on
    ws.edit("a.txt", "café", "thé")
    assert (tmp_path / "a.txt").read_bytes() == b"th\xe9\nx = 2\n"


def test_a_file_in_another_encoding_is_read_edited_and_kept_in_it(tmp_path):
    ar = "فاتورة رقم ١\r\nالإجمالي 4711\r\n"
    for name, enc, mark in (("a.txt", "utf-16-le", b"\xff\xfe"), ("b.srt", "cp1256", b"")):
        text = ar if enc != "cp1256" else ar.replace("١", "1")
        ws = _ws(tmp_path, name, mark + text.encode(enc))
        assert "الإجمالي 4711" in ws.read_file(name)
        ws.edit(name, "الإجمالي 4711", "الإجمالي 5000")
        assert (tmp_path / name).read_bytes() == mark + text.replace("4711", "5000").encode(enc)
        ws.apply_patch(f"*** Begin Patch\n*** Update File: {name}\n@@\n-الإجمالي 5000\n+الإجمالي 6000\n*** End Patch")
        assert (tmp_path / name).read_bytes() == mark + text.replace("4711", "6000").encode(enc)
        ws.write_file(name, "سطر\n", append=True)
        assert (tmp_path / name).read_bytes().endswith("سطر\r\n".encode(enc)) and (tmp_path / name).read_bytes().count(b"\xff\xfe") == len(mark) // 2


def test_a_letter_the_files_encoding_cannot_write_is_never_lost(tmp_path):
    ws = _ws(tmp_path, "a.xml", '<?xml version="1.0" encoding="windows-1252"?><a>caf\u00e9 x</a>'.encode("cp1252"))
    ws.edit("a.xml", "café x", "café فاتورة")
    from lxml import etree
    assert etree.fromstring((tmp_path / "a.xml").read_bytes()).text == "café فاتورة"
    ws = _ws(tmp_path, "b.txt", b"caf\xe9 x\n")
    ws.edit("b.txt", "café x", "café فاتورة")
    assert (tmp_path / "b.txt").read_bytes() == b"caf\xe9 " + "فاتورة\n".encode()      # Windows-1252 is a guess: its bytes stay
    ws = _ws(tmp_path, "c.txt", b"caf\xe9 x\r\n")
    ws.write_file("c.txt", "فاتورة\n", append=True)
    assert (tmp_path / "c.txt").read_bytes() == b"caf\xe9 x\r\n" + "فاتورة\r\n".encode()
    ws = _ws(tmp_path, "d.txt", "فاتورة المبيعات رقم 1 للعميل محمد في القاهرة\n".encode("cp1256"))         # clearly Arabic: one encoding for the whole file
    ws.write_file("d.txt", "المجموع ≥ ٥\n", append=True)
    assert (tmp_path / "d.txt").read_text(encoding="utf-8") == "فاتورة المبيعات رقم 1 للعميل محمد في القاهرة\nالمجموع ≥ ٥\n"
    ws = _ws(tmp_path, "e.txt", "فاتورة رقم 1\n".encode("cp1256"))         # a few letters could be Russian: the bytes stay
    assert "two encodings" in ws.write_file("e.txt", "المجموع ≥ ٥\n", append=True)
    assert (tmp_path / "e.txt").read_bytes() == "فاتورة رقم 1\n".encode("cp1256") + "المجموع ≥ ٥\n".encode()


def test_write_file_keeps_existing_crlf_and_new_files_are_lf(tmp_path):
    ws = _ws(tmp_path, "a.txt", b"x\r\ny\r\n")
    ws.write_file("a.txt", "p\nq\n")
    assert (tmp_path / "a.txt").read_bytes() == b"p\r\nq\r\n"
    ws.write_file("new.txt", "p\nq\n")
    assert (tmp_path / "new.txt").read_bytes() == b"p\nq\n"
    ws.write_file("a.txt", "r\n", append=True)
    assert (tmp_path / "a.txt").read_bytes() == b"p\r\nq\r\nr\r\n"


def test_write_src_never_translates(tmp_path):
    p = tmp_path / "f"
    T.write_src(p, "a\nb\n")
    assert p.read_bytes() == b"a\nb\n"
    T.write_src(p, "a\nb\n", "\r\n", True)
    assert p.read_bytes() == b"\xef\xbb\xbfa\r\nb\r\n"
    assert T.read_src(p) == ("a\nb\n", "\r\n", True)


def test_apply_patch_then_edit_is_not_stale_on_crlf(tmp_path):
    ws = _ws(tmp_path, "a.txt", b"one\r\ntwo\r\n")
    ws.apply_patch("*** Begin Patch\n*** Update File: a.txt\n@@\n-one\n+ONE\n*** End Patch")
    ws.edit("a.txt", "two", "TWO")
    assert (tmp_path / "a.txt").read_bytes() == b"ONE\r\nTWO\r\n"
