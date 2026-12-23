"""Second review of G8: a whole text written over an old file is one encoding from start to end, a file taken for Arabic
keeps its bytes until it surely is, two encodings in one file are always said, and program output with control characters
is text at every door."""
from __future__ import annotations

import subprocess
import sys

import pytest

from meshpool_harness import docread
from meshpool_harness import docread_more as MORE
from meshpool_harness import text_guess as TG
from meshpool_harness.agent import office_mcp_server as OS_
from meshpool_harness.core import tools as T
from meshpool_harness.ui import files_api as FA
from meshpool_harness.ui import previews as P
from meshpool_harness.ui import workbench as W
from tests.test_text_encodings_g8 import OLD, _patch, ws  # noqa: F401 - the fixture

WHOLE = {
    "w.csv": ("Prénom;Ville\r\nHélène;Orléans\r\n", "Prénom;Ville\nHélène;Orléans\nمحمد;القاهرة\n"),
    "r.md": ("# Résumé\nÀ faire: café\n", "# Résumé\nÀ faire: café\n✓ terminé → suite\n"),
    "g.txt": ("Größe: „Spaß“\nStraße\n", "Größe: „Spaß“\nStraße 🙂\n"),
    "one.py": ("# -*- coding: cp1252 -*-\n# é\n", "# é\nx = '→'\n"),
}


@pytest.mark.parametrize("name", WHOLE)
def test_a_whole_text_over_a_western_file_is_utf8_from_start_to_end(ws, name):  # noqa: F811
    old, new = WHOLE[name]
    p = ws.dir / name
    p.write_bytes(old.encode("cp1252"))
    ws.read_file(name)
    said = ws.write_file(name, new)
    assert p.read_bytes().decode("utf-8").replace("\r\n", "\n") == new
    assert "was in Windows-1252 and is saved as UTF-8 now" in said and "two encodings" not in said
    if name == "w.csv":
        ws.edit(name, "Orléans", "Besançon")
        assert "Besançon" in docread.extract(p)


@pytest.mark.parametrize("extra", ["", 'print("→")\n'])
def test_a_script_converted_to_utf8_runs(ws, extra):  # noqa: F811
    p = ws.dir / "h.py"
    for head in ("# -*- coding: utf-8 -*-\n", ""):                  # Python reads a script without the line as UTF-8
        p.write_bytes('# -*- coding: cp1252 -*-\nprint("Größe")\n'.encode("cp1252"))
        ws.read_file("h.py")
        ws.write_file("h.py", f'{head}print("Größe")\n{extra}')
        r = subprocess.run([sys.executable, "-X", "utf8", str(p)], capture_output=True, encoding="utf-8")
        assert r.returncode == 0 and r.stdout.startswith("Größe\n"), r.stderr
    p.write_bytes('# -*- coding: cp1252 -*-\nx = "Größe"\n'.encode("cp1252"))
    ws.read_file("h.py")
    ws.write_file("h.py", '# -*- coding: cp1252 -*-\nx = "Größer"\n')          # it still names its encoding, and keeps it
    assert p.read_bytes() == '# -*- coding: cp1252 -*-\nx = "Größer"\n'.encode("cp1252")
    assert "saved as UTF-8 now" in ws.edit("h.py", "coding: cp1252", "coding: utf-8")       # and the file with its line
    assert p.read_text(encoding="utf-8") == '# -*- coding: utf-8 -*-\nx = "Größer"\n'


FEW = {"cp1251": "# между", "koi8_r": "# Договор", "iso8859_5": "# весь свой", "iso8859_6": "السلام المعدات افتح"}


@pytest.mark.parametrize("enc", FEW)
def test_a_few_letters_taken_for_arabic_are_never_rewritten(ws, enc):  # noqa: F811
    raw = (FEW[enc] + "\nx=1\n").encode(enc)
    p = ws.dir / "a.txt"
    for change in (lambda: ws.edit("a.txt", "x=1", "x=2  # ж→"), lambda: ws.apply_patch(_patch("a.txt", "x=1", "x=2  # ж→"))):
        p.write_bytes(raw)
        ws.read_file("a.txt")
        said = change()
        assert p.read_bytes() == raw.replace(b"x=1", "x=2  # ж→".encode())
        assert "holds two encodings now" in said
    p.write_bytes(raw)
    ws.read_file("a.txt")
    assert "holds two encodings now" in ws.write_file("a.txt", "ж→\n", append=True)
    assert p.read_bytes() == raw + "ж→\n".encode()
    p.write_bytes(raw)                                            # moved to another name by a patch
    ws.apply_patch(_patch("a.txt", "x=1", "x=2 السلام عليكم في القاهرة →", move="*** Move to: b.txt\n"))
    assert raw.split(b"\n")[0] in (ws.dir / "b.txt").read_bytes()


def test_a_real_arabic_file_still_becomes_utf8_whole(ws):  # noqa: F811
    text = "عقد توريد المعدات بين الطرفين في القاهرة\nx=1\n"
    p = ws.dir / "a.txt"
    p.write_bytes(text.encode("cp1256"))
    ws.read_file("a.txt")
    said = ws.edit("a.txt", "x=1", "x=2 →")
    assert p.read_text(encoding="utf-8") == text.replace("x=1", "x=2 →")
    assert "saved as UTF-8 now" in said
    p.write_bytes("المدينة: القاهرة\n".encode("cp1256"))              # a short one, written whole
    ws.read_file("a.txt")
    ws.write_file("a.txt", "المدينة: القاهرة\n→\n")
    assert p.read_text(encoding="utf-8") == "المدينة: القاهرة\n→\n"


@pytest.mark.parametrize("enc", OLD)
def test_a_whole_text_that_keeps_lines_of_an_unknown_encoding_says_what_it_did(ws, enc):  # noqa: F811
    raw, p = OLD[enc].encode(enc), ws.dir / "a.txt"
    p.write_bytes(raw)
    ws.read_file("a.txt")
    said = ws.write_file("a.txt", T.read_src(p)[0] + "→\n")
    assert p.read_bytes() == raw + "→\n".encode() and "holds two encodings now" in said


def test_a_whole_text_repairs_a_file_an_edit_left_with_two_encodings(ws):  # noqa: F811
    p = ws.dir / "n.txt"
    for enc, line in (("cp1252", "Où déjà"), ("cp1256", "المدينة")):
        p.write_bytes(f"{line}\nx\n".encode(enc))
        ws.read_file("n.txt")
        assert "two encodings" in ws.apply_patch(_patch("n.txt", "x", "✓ fini ﷼"))
        ws.read_file("n.txt")
        ws.write_file("n.txt", f"{line}\n✓ fini ﷼\n")
        assert p.read_text(encoding="utf-8") == f"{line}\n✓ fini ﷼\n"


def test_a_page_that_always_said_utf8_is_not_reported_at_every_edit(ws):  # noqa: F811
    p = ws.dir / "p.html"
    p.write_bytes('<meta charset="utf-8"><p>Größe</p>\n'.encode("cp1252"))
    ws.read_file("p.html")
    assert ws.edit("p.html", "Größe", "Größer") == "edited p.html"


def test_an_edit_says_nothing_and_a_whole_text_says_the_encoding_is_kept(ws):  # noqa: F811
    p = ws.dir / "a.txt"
    p.write_bytes("Ville: Orléans\nx=1\n".encode("cp1252"))
    ws.read_file("a.txt")
    assert ws.edit("a.txt", "x=1", "x=2 é") == "edited a.txt"
    assert "still in Windows-1252" in ws.write_file("a.txt", "Ville: Besançon\n")
    assert p.read_bytes() == "Ville: Besançon\n".encode("cp1252")


def test_which_text_reads_as_a_western_language():
    good = ["Où est passé l’élève ? Il a créé une œuvre, ça coûte 50 €. «Déjà»", "Größe: „Spaß“ – Öl, 5 m²", "¿Qué año? ¡Señor!",
            "Informação: não há ações, irmãs, põe", "Smørrebrød på øen, én idé", "Räksmörgås på en ö i ån",
            "Það er gott veður á Íslandi, þú", "Perché è così? La città, però, lunedì", "Õhtu, võti, jõulud, süda", "“Quote” – it’s…"]
    assert [t for t in good if not TG.plausible("cp1252", t)] == []
    bad = {"cp1250": ["Jméno: Dvořák", "Zażółć gęślą jaźń", "idő: erős fű, árvíz"], "cp1254": ["İstanbul, sığır, ağaç"],
           "cp1251": ["Имя: Иван", "и в не"], "shift_jis": ["名前: 田中", "カタカナ"], "gbk": ["姓名: 王伟"], "mac_roman": ["Prénom né"],
           "cp850": ["Prénom Hélène déjà", "Größe"], "cp1253": ["Όνομα Αθήνα"], "cp1255": ["שם דוד"]}
    assert [(e, t) for e, ts in bad.items() for t in ts if TG.plausible("cp1252", t.encode(e).decode("cp1252", "replace"))] == []


@pytest.mark.parametrize("name,raw", [("orders.fix", b"8=FIX.4.2\x019=65\x0135=A\x01\n" * 9), ("build.out", b"progress 10%\x08\x08\x08 20%\n" * 9),
                                      ("spin.out", b"|\x08/\x08-\x08\\\x08" * 40), ("sep.dat", "né\x1fvu\x1e".encode() * 40),
                                      ("old.fix", "8=FIX.4.2\x0158=Réglé\x01\n".encode("cp1252") * 9)])
def test_program_output_with_control_characters_is_text_at_every_door(ws, name, raw):  # noqa: F811
    (ws.dir / name).write_bytes(raw)
    assert "binary" not in OS_.read_document(str(ws.dir / name))[0]
    assert P.meta(str(ws.dir), name)["kind"] == "text"
    assert W.read_file(str(ws.dir), name)["binary"] is False
    assert FA.read(str(ws.dir), name)["kind"] == "text"
    assert "binary" not in ws.read_file(name)


def test_bytes_that_are_not_text_are_still_binary():
    import random
    rnd = random.Random(1)
    assert MORE.is_binary(bytes(rnd.randrange(1, 256) for _ in range(4000)), "a.bin")
    assert MORE.is_binary(bytes(rnd.randrange(1, 32) for _ in range(400)), "a.bin")
    assert MORE.is_binary(b"abc\0\1\2" * 30, "a.bin")
    assert not MORE.is_binary(("ab" + "ة" * 4000).encode()[:8191] + b"", "a.zzz")
    assert not MORE.is_binary(b"\x01" + ("ة" * 4000).encode()[:8190], "a.txt")      # cut in the middle of a letter
