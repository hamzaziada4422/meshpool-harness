"""Table presets from the slide library (engines/forge/library.py table_presets, style_table): read from the built-in
library's native tables, applied to a table Forge drew with the deck's own text, colours as theme slots only, and
MH_LIBRARY_TABLES=0 leaving the table exactly as drawn before."""
import json
import re
import sys
import warnings
from pathlib import Path

import pytest
from lxml import etree
from pptx import Presentation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore")

from engines.forge import library as LIB  # noqa: E402
from engines.forge import render as R  # noqa: E402

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
FIX = ROOT / "tests" / "fixtures" / "deck_library_briefs"
SLOTS = set(LIB.SLOT_ROLES)


@pytest.fixture
def builtin(monkeypatch):
    """Only the built-in library: no user library, no MESHPOOL_KB, tables on."""
    monkeypatch.delenv("MESHPOOL_KB", raising=False)
    monkeypatch.delenv("MESHPOOL_BUILTIN_KB", raising=False)
    monkeypatch.setenv("MH_LIBRARY_TABLES", "1")
    if not LIB.kb.builtin_root():
        pytest.skip("the built-in slide library is not installed")


def _table_slide():
    """A plain table slide from the frozen briefs (no highlight row, no heat): every cell is the preset's to style."""
    for d in sorted(FIX.iterdir()):
        f = d / "slides.json"
        if not f.is_file():
            continue
        s = json.loads(f.read_text())
        for x in (s if isinstance(s, list) else s["slides"]):
            t = x.get("table") or {}
            if x.get("archetype") == "table_focus" and not t.get("highlight_rows") and not t.get("heat"):
                return x
    pytest.skip("no plain table_focus slide in the briefs")


def _render(tmp_path, name, slides):
    out = tmp_path / name
    R.render(json.loads(json.dumps(slides)), str(out), carry=False, density="balanced")
    return out


def _tbl(path):
    for sh in Presentation(str(path)).slides[0].shapes:
        if getattr(sh, "has_table", False):
            return sh
    raise AssertionError("no table drawn")


def _cells(tbl):
    """(text, alignment) of every cell, and the column widths: what styling must never change."""
    rows = []
    for tr in tbl.findall(f"{A}tr"):
        row = []
        for tc in tr.findall(f"{A}tc"):
            txt = "\n".join("".join(t.text or "" for t in p.iter(f"{A}t")) for p in tc.iter(f"{A}p"))
            al = [(p.find(f"{A}pPr").get("algn") if p.find(f"{A}pPr") is not None else None) for p in tc.iter(f"{A}p")]
            row.append((txt, tuple(al)))
        rows.append(row)
    return rows, [g.get("w") for g in tbl.find(f"{A}tblGrid")]


def _preset(**kw):
    pr = {"n_rows": 7, "n_cols": 3,
          "header": {"fill": "accent1", "text": "tx1", "bold": True, "rule": ["accent1", 19050]},
          "bands": {"on": False, "fill": None, "first": False},
          "first_col": {"bold": False, "fill": None},
          "borders": {"kind": "all", "role": "accent4", "w": 12700},
          "margins": [72000, 72000, 0, 0]}
    pr.update(kw)
    return pr


def test_preset_read_from_the_builtin_library(builtin):
    got = LIB.table_presets()
    assert got, "the built-in library's tables gave no preset"
    for pr in got:
        assert set(pr) >= {"n_rows", "n_cols", "header", "bands", "first_col", "borders", "margins"}
        assert pr["n_rows"] >= 2 and pr["n_cols"] >= 2
        assert pr["borders"]["kind"] in ("none", "horizontal", "all")
        assert isinstance(pr["header"]["bold"], bool) and isinstance(pr["bands"]["on"], bool)
        assert len(pr["margins"]) == 4 and all(isinstance(v, int) and v >= 0 for v in pr["margins"])
    # best first: the closest rows and columns, then a stable order
    first = LIB.table_preset(9, 6)
    assert first is LIB.table_presets(9, 6)[0] or first == LIB.table_presets(9, 6)[0]
    d = [abs(p["n_rows"] - 9) + abs(p["n_cols"] - 6) for p in LIB.table_presets(9, 6)]
    assert d == sorted(d)
    assert LIB.table_presets(9, 6) == LIB.table_presets(9, 6)


def test_style_table_changes_header_fill_and_borders_but_no_text(builtin, tmp_path, monkeypatch):
    slide = _table_slide()
    monkeypatch.setenv("MH_LIBRARY_TABLES", "0")
    before = _tbl(_render(tmp_path, "off.pptx", [slide]))
    old = etree.fromstring(etree.tostring(before.table._tbl))
    n_rows, n_cols = len(old.findall(f"{A}tr")), len(old.find(f"{A}tblGrid"))
    monkeypatch.setenv("MH_LIBRARY_TABLES", "1")
    monkeypatch.setattr(LIB, "table_presets", lambda *a, **k: [_preset(n_rows=n_rows, n_cols=n_cols)])
    assert LIB.style_table(before, n_rows, n_cols) is True
    new = before.table._tbl
    assert _cells(new) == _cells(old)                       # text, numbers, alignment and widths as drawn
    head = new.findall(f"{A}tr")[0].findall(f"{A}tc")
    for tc in head:
        f = tc.find(f"{A}tcPr/{A}solidFill/{A}schemeClr")
        assert f is not None and f.get("val") == "accent1"   # the preset's header fill
        for rp in tc.iter(f"{A}rPr"):                         # white reads on the default accent1; tx1 does not
            assert rp.find(f"{A}solidFill/{A}schemeClr").get("val") == "bg1"
    body = new.findall(f"{A}tr")[1].findall(f"{A}tc")
    for tc in body:
        for side in ("lnL", "lnR", "lnB"):
            c = tc.find(f"{A}tcPr/{A}{side}/{A}solidFill/{A}schemeClr")
            assert c is not None and c.get("val") == "accent4", side
    assert etree.tostring(new) != etree.tostring(old)
    assert not list(new.iter(f"{A}effectLst"))              # no shadows


def test_text_is_never_grey(builtin, tmp_path, monkeypatch):
    slide = _table_slide()
    monkeypatch.setenv("MH_LIBRARY_TABLES", "0")
    gf = _tbl(_render(tmp_path, "off.pptx", [slide]))
    n_rows, n_cols = len(gf.table._tbl.findall(f"{A}tr")), len(gf.table._tbl.find(f"{A}tblGrid"))
    monkeypatch.setenv("MH_LIBRARY_TABLES", "1")
    grey = _preset(header={"fill": None, "text": "accent6", "bold": True, "rule": None})
    monkeypatch.setattr(LIB, "table_presets", lambda *a, **k: [grey])
    assert LIB.style_table(gf, n_rows, n_cols) is True
    vals = {c.get("val") for rp in gf.table._tbl.iter(f"{A}rPr") for c in rp.iter(f"{A}schemeClr")}
    assert not vals & {"accent5", "accent6"}                 # the grey slots never colour text


def test_off_gives_byte_identical_table(builtin, tmp_path, monkeypatch):
    slide = _table_slide()
    monkeypatch.setenv("MH_LIBRARY_TABLES", "0")
    called = []
    real = LIB.style_table
    monkeypatch.setattr(LIB, "style_table", lambda *a, **k: called.append(1) or real(*a, **k))
    off = etree.tostring(_tbl(_render(tmp_path, "off.pptx", [slide])).table._tbl)
    assert not called                                        # off: the styler is not even asked

    def boom(*a, **k):
        raise RuntimeError("a styler failure must leave the table as drawn")
    monkeypatch.setenv("MH_LIBRARY_TABLES", "1")
    monkeypatch.setattr(LIB, "style_table", boom)
    failed = etree.tostring(_tbl(_render(tmp_path, "boom.pptx", [slide])).table._tbl)
    assert failed == off

    monkeypatch.setattr(LIB, "style_table", real)
    on = etree.tostring(_tbl(_render(tmp_path, "on.pptx", [slide])).table._tbl)
    monkeypatch.setenv("MH_LIBRARY_TABLES", "0")
    again = etree.tostring(_tbl(_render(tmp_path, "off2.pptx", [slide])).table._tbl)
    assert again == off and on != off


def test_colours_are_theme_slots_only(builtin, tmp_path):
    for pr in LIB.table_presets():
        roles = [pr["header"]["fill"], pr["header"]["text"], pr["bands"]["fill"], pr["first_col"]["fill"],
                 pr["borders"]["role"], (pr["header"]["rule"] or [None])[0]]
        assert all(r_ is None or r_ in SLOTS for r_ in roles), pr
    # an RGB colour in a library table becomes a slot by its role, never the RGB
    xml = (f'<a:tbl xmlns:a="{A[1:-1]}"><a:tblGrid><a:gridCol w="1"/><a:gridCol w="1"/></a:tblGrid>' + "".join(
        f'<a:tr h="1">' + "".join(
            f'<a:tc><a:txBody><a:bodyPr/><a:p><a:r><a:rPr b="{1 if r == 0 else 0}"><a:solidFill>'
            f'<a:srgbClr val="{"FFFFFF" if r == 0 else "111111"}"/></a:solidFill></a:rPr><a:t>x{r}{c}</a:t></a:r></a:p>'
            f'</a:txBody><a:tcPr><a:lnB w="12700"><a:solidFill><a:srgbClr val="1E5BD8"/></a:solidFill></a:lnB>'
            f'<a:solidFill><a:srgbClr val="{"0A2540" if r == 0 else "FFFFFF"}"/></a:solidFill></a:tcPr></a:tc>'
            for c in range(2)) + "</a:tr>" for r in range(4)) + "</a:tbl>")
    pr = LIB.preset_from_table(etree.fromstring(xml))
    assert pr and pr["header"]["fill"] in SLOTS and pr["borders"]["role"] in SLOTS
    assert not re.search(r"[0-9A-F]{6}", json.dumps(pr))
    out = _render(tmp_path, "on.pptx", [_table_slide()])
    tx = etree.tostring(_tbl(out).table._tbl).decode()
    assert "srgbClr" not in tx and "sysClr" not in tx and "prstClr" not in tx
    assert set(re.findall(r'schemeClr val="(\w+)"', tx)) <= SLOTS
