"""Third review of G8: an old file can always be made UTF-8 (by following what the tool says), a file whose format is
UTF-8 is never saved broken, and a whole text that keeps the old encoding says so."""
from __future__ import annotations

import json
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

from meshpool_harness.core import tools as T
from tests.test_text_encodings_g8 import OLD, _patch, ws  # noqa: F401 - the fixture

XML = '<?xml version="1.0" encoding="ISO-8859-1"?>\n<a>Hélène</a>\n'
XML_AR = '<?xml version="1.0" encoding="windows-1256"?>\n<a>محمد</a>\n'
XML_RU = '<?xml version="1.0" encoding="windows-1251"?>\n<a>Иван</a>\n'
XML_1252 = '<?xml version="1.0" encoding="windows-1252"?>\n<a>£5 ± 2</a>\n'
PY = '# -*- coding: cp1252 -*-\nprint("Größe")\n'


def _put(ws, name, text, enc):  # noqa: F811
    p = ws.dir / name
    p.write_bytes(text.encode(enc))
    ws.read_file(name)
    return p


def _runs(p):
    r = subprocess.run([sys.executable, "-X", "utf8", str(p)], capture_output=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    return r.stdout


@pytest.mark.parametrize("name,text,enc,named,utf8", [
    ("g.xml", XML, "latin-1", "ISO-8859-1", "UTF-8"), ("g.xml", XML_AR, "cp1256", "windows-1256", "UTF-8"),
    ("g.xml", XML_RU, "cp1251", "windows-1251", "UTF-8"), ("g.xml", XML_1252, "cp1252", "windows-1252", "UTF-8"),
    ("g.xml", XML, "latin-1", ' encoding="ISO-8859-1"', ""),
    ("h.py", PY, "cp1252", "cp1252", "utf-8"), ("h.py", PY, "cp1252", "# -*- coding: cp1252 -*-\n", "")])
def test_changing_the_encoding_a_file_names_converts_it(ws, name, text, enc, named, utf8):  # noqa: F811
    want = text.replace(named, utf8)
    changes = [lambda: ws.edit(name, named, utf8), lambda: ws.write_file(name, want)]
    if utf8:                                                       # without one the patch would leave an empty line
        changes.append(lambda: ws.apply_patch(_patch(name, text.split("\n")[0], want.split("\n")[0])))
    for change in changes:
        p = _put(ws, name, text, enc)
        said = change()
        assert p.read_text(encoding="utf-8") == want and "saved as UTF-8 now" in said and "still in" not in said
        assert "saved as" not in ws.write_file(name, want)         # and the next one is an ordinary write
        assert _runs(p) == "Größe\n" if name == "h.py" else ET.parse(p) is not None


def test_a_file_that_says_utf8_and_is_not_is_repaired_by_its_own_text(ws):  # noqa: F811
    text = XML.replace("ISO-8859-1", "UTF-8")
    for body, enc in ((text, "latin-1"), (text.replace("Hélène", "محمد"), "cp1256")):
        p = _put(ws, "g.xml", body, enc)
        assert "saved as UTF-8 now" in ws.write_file("g.xml", body)
        ET.parse(p)


@pytest.mark.parametrize("name,old,new", [
    ("g.xml", XML, '<?xml version="1.0"?>\n<a>Hélène</a>\n'), ("g.xml", XML, "<a>\n  <n>Hélène</n>\n</a>\n"),
    ("a.svg", XML, "<svg>Hélène</svg>\n"), ("b.py", 'x = "é"\nprint(x)\n', 'x = "é"\nprint(x)\n'),
    ("b.py", 'x = "é"\nprint(x)\n', 'x = "é"\nprint(x, 1)\n'), ("c.json", '{"n": "Hélène"}\n', '{"n": "Hélène", "v": 2}\n'),
    ("c.json", '{"n": "Hélène"}\n', '{"n": "Hélène"}\n'), ("d.yaml", "name: Zoë\n", "name: Zoë\nv: 1\n")])
def test_a_format_that_is_utf8_is_saved_as_utf8(ws, name, old, new):  # noqa: F811
    p = _put(ws, name, old, "cp1252")
    assert "was in" in ws.write_file(name, new)
    assert p.read_text(encoding="utf-8") == new
    if name.endswith((".xml", ".svg")):
        ET.parse(p)
    elif name == "b.py":
        assert _runs(p).startswith("é")
    elif name == "c.json":
        json.loads(p.read_bytes())


@pytest.mark.parametrize("name,old,new,enc", [
    ("n.txt", "Prénom Hélène\n", "Prénom Zoë\n", "cp1252"), ("n.csv", "Prénom;Ville\r\nHélène;Orléans\r\n", "Prénom,Ville\nHélène,Orléans\n", "cp1252"),
    ("n.js", 'a = "Größe";\n', 'a = "Größe"; b = 2;\n', "cp1252"), ("n.txt", "المدينة: القاهرة\n", "المدينة: الجيزة\n", "cp1256"),
    ("n.txt", "Prénom\n", "plain\n", "utf-16")])
def test_a_whole_text_that_keeps_the_old_encoding_says_so_and_how_to_convert(ws, name, old, new, enc):  # noqa: F811
    p = _put(ws, name, old, enc)
    said = ws.write_file(name, new)
    with pytest.raises(UnicodeDecodeError):
        p.read_bytes().decode("utf-8")
    assert "is still in " in said and "write the same text again with write_file" in said
    ws.turn_files.clear()
    assert "saved as UTF-8 now" in ws.write_file(name, new.rstrip("\n"))        # as it says; a last line end is no difference
    assert p.read_bytes().decode("utf-8").replace("\r\n", "\n") == new.rstrip("\n")
    assert str(p) in ws.turn_files                                 # the user sees the file as changed


def test_the_same_text_never_makes_a_file_contradict_itself(ws):  # noqa: F811
    p = _put(ws, "g.xml", XML, "latin-1")
    said = ws.write_file("g.xml", XML)
    assert p.read_bytes() == XML.encode("latin-1") and "still in ISO-8859-1" in said and "change the encoding it names" in said


@pytest.mark.parametrize("enc", OLD)
def test_letters_that_may_be_nonsense_are_never_converted(ws, enc):  # noqa: F811
    raw = OLD[enc].encode(enc)
    for name in ("a.txt", "a.json", "a.py"):
        p = ws.dir / name
        p.write_bytes(raw)
        text = T.read_src(p)[0]
        for new in (text, text.replace("x=1", "x=2")):
            p.write_bytes(raw)
            ws.read_file(name)
            said = ws.write_file(name, new)
            assert p.read_bytes() == raw.replace(b"x=1", b"x=2" if "x=2" in new else b"x=1")
            assert "may be wrong" in said and "write it to a new name" in said
    page = '<meta charset="utf-8">\n'.encode() + raw               # not even when the page says it is UTF-8
    p = ws.dir / "p.html"
    p.write_bytes(page)
    ws.read_file("p.html")
    ws.write_file("p.html", T.read_src(p)[0])
    assert p.read_bytes() == page


def test_a_new_name_and_new_words_are_utf8(ws):  # noqa: F811
    _put(ws, "a.json", '{"n": "Иван"}', "cp1251")
    ws.write_file("b.json", '{"n": "Иван"}')
    assert json.loads((ws.dir / "b.json").read_bytes()) == {"n": "Иван"}
    ws.write_file("a.json", '{"n": "é"}')                          # nothing of the old text is in it
    assert json.loads((ws.dir / "a.json").read_bytes()) == {"n": "é"}
