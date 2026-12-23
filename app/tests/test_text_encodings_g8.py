"""Review of G8: a UTF-8 file with a damaged byte stays UTF-8, a file whose encoding is only guessed never loses a byte
to an edit, and an empty file is called empty at every door."""
from __future__ import annotations

import pytest

from meshpool_harness import attach_notes as AN
from meshpool_harness import docread
from meshpool_harness import project_store as PS
from meshpool_harness.agent import office_mcp_server as OS_
from meshpool_harness.core import tools as T
from meshpool_harness.ui import files_api as FA
from meshpool_harness.ui import previews as P
from meshpool_harness.ui import workbench as W

AR = "المدينة: القاهرة\n"
MIXED = {"arabic": (AR.encode() * 20 + b"caf\xe9\n", "القاهرة", "الجيزة"),
         "one letter": ("Ville: Orléans\n".encode() + b"caf\xe9\n", "Orléans", "Besançon"),
         "cut log": (AR.encode() * 50 + "ة".encode()[:1] + b"\nnext\n", "next", "تم")}
OLD = {"cp1251": "Имя: Иван\nГород: Москва\nx=1\n", "koi8_r": "имя: иван\nгород: москва\nx=1\n",
       "cp1255": "שם: דוד\nעיר: חיפה\nx=1\n", "cp1250": "Jméno: Dvořák\nMěsto: Plzeň\nx=1\n",
       "shift_jis": "名前: 田中\n都市: 東京\nx=1\n"}


@pytest.fixture
def ws(tmp_path, monkeypatch):
    d = tmp_path / "p"
    d.mkdir()
    monkeypatch.setenv("MESHPOOL_PROJECT", str(d))
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    monkeypatch.setattr(W, "known_roots", lambda: [d])
    w = T.Workspace(str(d), str(tmp_path / "run"))
    w.dir = d
    return w


def _patch(name, old, new, move=""):
    return f"*** Begin Patch\n*** Update File: {name}\n{move}@@\n-{old}\n+{new}\n*** End Patch"


@pytest.mark.parametrize("case", MIXED)
def test_one_damaged_byte_does_not_change_the_encoding_of_the_file(ws, case):
    raw, old, new = MIXED[case]
    want = raw.decode("utf-8", "replace")
    for name in ("a.txt", "a.md", "a.log", "a.srt", "a.json"):
        (ws.dir / name).write_bytes(raw)
        assert docread.extract(ws.dir / name) == want
    (ws.dir / "a.csv").write_bytes(raw)
    assert old in docread.extract(ws.dir / "a.csv")
    assert W.read_file(str(ws.dir), "a.log")["text"] == P.meta(str(ws.dir), "a.log")["text"] == want
    assert old in AN.note("a.log", "a.log", raw)
    assert old in ws.read_file("a.log")
    line = next(ln for ln in want.splitlines() if old in ln)
    after = raw.replace(old.encode(), new.encode())
    ws.edit("a.log", old, new, replace_all=True)
    assert (ws.dir / "a.log").read_bytes() == after
    ws.write_file("a.log", "Réunion à Besançon\n", append=True)
    assert (ws.dir / "a.log").read_bytes() == after + "Réunion à Besançon\n".encode()
    ws.apply_patch(_patch("a.txt", line, line.replace(old, new)))
    assert (ws.dir / "a.txt").read_bytes() == raw.replace(old.encode(), new.encode(), 1)


def test_a_page_that_declares_another_encoding_than_it_has(ws):
    raw = b'<meta charset="windows-1256"><p>' + AR.encode() * 20 + b"\xe9</p>"
    assert docread.encoding_of(raw)[0] == "utf-8"
    assert docread.encoding_of('<meta charset="shift_jis"><p>これは日本語のテキスト</p>'.encode("shift_jis"))[0] == "shift_jis"


@pytest.mark.parametrize("enc", OLD)
def test_an_edit_keeps_every_byte_of_a_file_in_an_unknown_encoding(ws, enc):
    raw, new = OLD[enc].encode(enc), "новая строка ≥ سطر"
    p = ws.dir / "a.txt"
    p.write_bytes(raw)
    ws.read_file("a.txt")
    ws.edit("a.txt", "x=1", "x=1\n# " + new)
    assert p.read_bytes() == raw[:-1] + b"\n# " + new.encode() + b"\n"
    ws.edit("a.txt", "x=1", "x=2")                        # and the next edit is not refused as stale
    assert p.read_bytes() == raw.replace(b"x=1", b"x=2")[:-1] + b"\n# " + new.encode() + b"\n"
    p.write_bytes(raw)
    ws.write_file("a.txt", new + "\n", append=True)
    assert p.read_bytes() == raw + new.encode() + b"\n"
    p.write_bytes(raw)
    ws.apply_patch(_patch("a.txt", "x=1", "x=2 " + new))
    assert p.read_bytes() == raw.replace(b"x=1", b"x=2 " + new.encode())
    ws.edit("a.txt", "x=2", "x=3")
    p.write_bytes(raw)
    ws.apply_patch(_patch("a.txt", "x=1", "x=2 " + new, move="*** Move to: b.txt\n"))
    assert not p.exists() and (ws.dir / "b.txt").read_bytes() == raw.replace(b"x=1", b"x=2 " + new.encode())


def test_a_whole_text_written_over_such_a_file(ws):
    raw, p = OLD["cp1251"].encode("cp1251"), ws.dir / "a.txt"
    p.write_bytes(raw)
    text = T.read_src(p)[0]                               # another agent sends the file back with one line more
    T.write_src(p, text + "новая\n", *T.read_src(p)[1:])
    assert p.read_bytes() == raw + "новая\n".encode()
    p.write_bytes(raw)
    ws.read_file("a.txt")
    ws.write_file("a.txt", "Город: «Казань» — да\n")          # a new text is one encoding from start to end
    assert p.read_text(encoding="utf-8") == "Город: «Казань» — да\n"


def test_russian_capitals_are_not_taken_for_arabic():
    assert docread.encoding_of("ПРИКАЗ О ЦЕНАХ НА РЫНКЕ".encode("cp1251"))[0] == "cp1252"
    assert docread.encoding_of("Größe: „Spaß“ – “CAFÉ” ÀÉ» naïve".encode("cp1252"))[0] == "cp1252"
    assert docread.encoding_of("أحمد، محمد؛ «فاتورة»".encode("cp1256"))[0] == "cp1256"


@pytest.mark.parametrize("ext", "json xml srt txt csv ics vcf svg dwg rar 7z sqlite db parquet tar tar.gz gz zip pages key numbers "
                                "psd pdf docx xlsx pptx".split())
def test_an_empty_file_is_called_empty_at_every_door(ws, ext):
    p = ws.dir / f"e.{ext}"
    p.write_bytes(b"")
    text = OS_.read_document(str(p))[0]
    assert "is empty (0 bytes)" in text and "download or copy it again" in text and len(text) < 300
    assert "is empty (0 bytes)" in ws.read_file(p.name)
    assert "empty (0 bytes)" in AN.note(p.name, str(p), b"")
    words, why = PS._words_of(p)
    assert words == "" and "is empty (0 bytes)" in why
    if ext not in ("json", "xml", "srt", "txt", "csv", "ics", "vcf", "svg"):       # those open empty, to be written in
        assert "is empty (0 bytes)" in W.read_file(str(ws.dir), p.name)["note"]
        assert "is empty (0 bytes)" in P.meta(str(ws.dir), p.name)["note"]
        got = FA.read(str(ws.dir), p.name)
        assert got["kind"] == "preview" or "is empty (0 bytes)" in got["note"]


def test_a_file_of_blanks_or_nul_bytes_is_not_an_empty_answer(ws):
    for name, raw in (("a.txt", b"\n \n"), ("a.json", b"\0" * 4096)):
        (ws.dir / name).write_bytes(raw)
        assert "has no text in it" in docread.extract(ws.dir / name)


def test_the_words_after_a_large_picture_in_a_drawing_are_found():
    from meshpool_harness import docread_more as MORE
    raw = b"<svg xmlns='http://www.w3.org/2000/svg'><image href='data:image/png;base64," + b"A" * 12_000_000 + b"'/><text>Revenue 4711</text></svg>"
    assert "- Revenue 4711" in MORE.svg_text(raw)
