"""Second review of G8B: a heading about encodings does not decide one, a coding line is used only where it fits, "??" that was
always in a file is no lost letter, and text with field separators is text."""
from __future__ import annotations

import random
import time

import pytest

from meshpool_harness import docread
from meshpool_harness import text_guess as TG
from meshpool_harness.core import tools as T
from meshpool_harness.docread_more import is_binary
from meshpool_harness.ui import files_api as FA
from tests.test_text_encodings_g8 import ws  # noqa: F401 - the fixture

FRENCH = "Thé vert à Orléans, déjà 10 € “bio”\n"
HEADS = ["# -*- coding: ascii -*-", "# encoding: us-ascii", "# Encoding: ascii", "# encoding: ISO-8859-1", "# Encoding: latin1", "# coding: latin-1",
         "# Unicode and encoding: Hebrew examples", "# encoding: Hebrew", "# Text encoding: Arabic, Greek and more", "# video encoding: 850 kbps",
         "# Reading and decoding: big5", "# encoding: big5", "# geocoding: 1250 lignes", "# Decoding: Hex and Base64", "# Encoding: ISO-8859-2",
         "# Notes on encoding: cp1251", "# encoding: cp1251", "# encoding: cp850", "# encoding: iso-8859-5", "# encoding: mac-roman", "# encoding: utf-8"]


@pytest.mark.parametrize("head", HEADS)
@pytest.mark.parametrize("name", ["s.py", "s.rb", "prix.csv", "conf.ini", "r.md"])
def test_a_line_about_encodings_never_costs_a_letter(ws, name, head):  # noqa: F811
    p, text = ws.dir / name, f"{head}\n{FRENCH}Prix: Hélène\n"
    raw = text.encode("cp1252")
    p.write_bytes(raw)
    assert "Thé vert à Orléans, déjà 10 € “bio”" in ws.read_file(name)
    assert ws.edit(name, "Thé", "Zoé").startswith(f"edited {name}")
    assert p.read_bytes() == raw.replace("Thé".encode("cp1252"), "Zoé".encode("cp1252"))
    if "utf-8" not in head:                                   # a file that says UTF-8 is made UTF-8 by a whole write, and it says so
        p.write_bytes(raw)
        ws.read_file(name)
        ws.write_file(name, text + "Été; 5 €\n")
        assert p.read_bytes() == (text + "Été; 5 €\n").encode("cp1252")


@pytest.mark.parametrize("head,enc,words", [
    ("# -*- coding: cp1251 -*-", "cp1251", "Привет, Иван"), ("# -*- mode: python; coding: koi8-r -*-", "koi8-r", "Привет, Иван"),
    ("#!/usr/bin/env python\n# vim: set fileencoding=windows-1251 :", "cp1251", "Привет, Иван"), ("# coding=shift_jis", "shift_jis", "こんにちは"),
    ("# This Python file uses the following encoding: cp1250", "cp1250", "Příliš žluťoučký"), ("# encoding: cp850", "cp850", "Prénom à Orléans"),
    ("# encoding: gbk", "gbk", "你好，世界")])
@pytest.mark.parametrize("name", ["a.py", "a.rb", "a.ini"])
def test_a_real_coding_line_is_used_and_kept(ws, name, head, enc, words):  # noqa: F811
    p, text = ws.dir / name, f'{head}\nx = "\\n{words}"\n'
    p.write_bytes(text.encode(enc))
    assert words in ws.read_file(name) and words in docread.extract(p) and words in FA.read(str(ws.dir), name)["text"]
    ws.write_file(name, text + "y = 1\n")
    assert p.read_bytes() == (text + "y = 1\n").encode(enc)


@pytest.mark.parametrize("name", ["a.py", "a.rb", "a.ini"])
@pytest.mark.parametrize("new", ["koi8-r", "utf-8"])
def test_a_changed_coding_line_converts_every_kind_of_file(ws, name, new):  # noqa: F811
    p, text = ws.dir / name, '# coding: cp1251\nx = "Привет, Иван"\n'
    p.write_bytes(text.encode("cp1251"))
    ws.read_file(name)
    assert "is saved as" in ws.edit(name, "cp1251", new)
    assert p.read_bytes() == text.replace("cp1251", new).encode(new) and "Привет, Иван" in ws.read_file(name)


ARABIC = "مرحبا بك في الشركة من القاهرة، هل وصلت الفاتورة ??\nما في هذا من جديد\n" * 4


def test_question_marks_that_were_there_are_no_lost_letters(ws):  # noqa: F811
    p = ws.dir / "ar.txt"
    p.write_bytes(ARABIC.encode("cp1256"))
    ws.read_file("ar.txt")
    for new in (ARABIC + "سطر جديد\n", ARABIC + "سطر جديد ??\nالسعر ???\n", ARABIC.replace("مرحبا بك", "أهلا") + "هل وصلت ??\n"):
        said = ws.write_file("ar.txt", new)
        assert "letters were lost" not in said and p.read_bytes() == new.encode("cp1256"), said


@pytest.mark.parametrize("before,after,n", [
    ("Nom;Où\nPaul;là\n", "Nom;Où\nPaul;??\nMarie;là\n", 0),              # a row was typed in
    ("a = b ?? 'là'\n", "a = b ?? 'là'\nc = l?.x\n", 0),
    ("Où ??\n", "Où ??\nfin\n", 0),
    ("Prénom Hélène\nville Orléans\n", "Pr?nom H?l?ne\nville Orléans\n", 2),
    ("Prénom Hélène\nville Orléans\n", "Pr\ufffdnom Zoe, H\ufffdl\ufffdne\nfin\n", 2),      # the line was changed as well
    ("Hélène ?? Hélène\n", "Hélène ?? H?l?ne\n", 1),
    (ARABIC, ARABIC.replace("الشركة", "??????"), 1),                       # one word of a line
    (ARABIC, TG._LETTER.sub("?", ARABIC) + "x\n", 12),
    ("مرحبا بك في الشركة\n", "????? ?? ?? ?????? 2024\n", 4)])
def test_letters_that_are_lost_are_counted(before, after, n):
    assert TG.lost_letters(before, after)[0] == n


FIX = "".join(f"8=FIX.4.2\x0135=D\x0149=Müller\x0156=BRK\x0134={i}\x0110=12{i}\x01\n" for i in range(30)).encode("cp1252")
TEXTS = {"fix": (FIX, "Müller"), "units": ("Hélène\x1fOrléans\x1f12\x1f3\n".encode("cp1252") * 30, "Orléans"),
         "russian": ("Иван\x1fКазань\x1f7\n".encode("cp1251") * 30, "7"), "arabic": ("القاهرة\x1fالشركة\x1f7\n".encode("cp1256") * 30, "القاهرة"),
         "ctrl-z": ("Résumé\n\x1a".encode("cp1252"), "Résumé"), "scanner": (b"\x02ABC\x03\r\n" * 40, "ABC"), "digits": (b"1\x012\x013\x01\n" * 30, "1"),
         "hl7": ("\x0bMSH|^~\\&|A\rPID|1|Müller\r\x1c\r".encode("cp1252") * 3, "Müller")}


@pytest.mark.parametrize("kind", list(TEXTS))
@pytest.mark.parametrize("ext", [".log", ".txt", ".csv", ".dat", ""])
def test_text_with_separators_is_read(ws, kind, ext):  # noqa: F811
    raw, want = TEXTS[kind]
    (ws.dir / f"f{ext}").write_bytes(raw)
    assert want in ws.read_file(f"f{ext}")
    assert FA.read(str(ws.dir), f"f{ext}")["kind"] == "text"


@pytest.mark.parametrize("name", ["a.lz4x", "a", "a.dat"])
def test_packed_bytes_are_still_not_text(ws, name):  # noqa: F811
    for seed in range(200):
        r = random.Random(seed)
        assert is_binary(bytes(r.randrange(1, 256) for _ in range(304)), name), seed
    (ws.dir / name).write_bytes(bytes(range(1, 9)) * 40)
    with pytest.raises(T.ToolError, match="binary"):
        ws.read_file(name)


def test_a_long_hex_string_does_not_hold_up_the_check_for_lost_letters():
    t = time.perf_counter()
    assert TG.lost_letters("é thé\n" + "ab" * 60000, "é th?\n" + "ab" * 60000 + "c") == (1, "thé")
    assert time.perf_counter() - t < 5
