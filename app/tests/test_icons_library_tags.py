"""Library icon tags (computed, deterministic), the one-style-per-deck rule, and the testkit scripts."""
import re
import shutil
import sqlite3
import sys
import warnings
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "testkit"))
sys.path.insert(0, str(ROOT / "tests"))
warnings.filterwarnings("ignore")

from engines.forge import icon_style as S  # noqa: E402
from engines.forge import icon_tags as T  # noqa: E402
from engines.forge import library as L  # noqa: E402

PN = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
LABELS = ROOT / "engines" / "forge" / "data" / "slide-library" / "library" / "labels.sqlite"


def test_tags_are_deterministic_and_carry_meanings():
    a = T.tags_for("Bullseye", "bullseye", "thinkcell dashboard statistic")
    assert a == T.tags_for("Bullseye", "bullseye", "thinkcell dashboard statistic")
    assert {"target", "goal", "aim"} <= set(a) and "bullseye" not in a
    assert "legal" in T.tags_for("Gavel", "gavel", "")
    assert T.tags_for("zzzqqxx", "", "") == []


@pytest.mark.parametrize("meaning,icon", [("target", "Bullseye"), ("goal", "Bullseye"), ("delivery", "Truck"),
                                           ("legal", "Gavel"), ("deadline", "Stopwatch")])
def test_library_search_finds_icons_by_meaning(meaning, icon):
    row = L.icon_search(meaning)
    assert row and row["name"] == icon


def test_script_writes_tags_to_a_copy(tmp_path):
    import library_icon_tags as K
    db = tmp_path / "labels.sqlite"
    shutil.copy(LABELS, db)
    tags = K.compute(db)
    assert len(tags) == 299 and all(t for _, t in tags)
    assert K.write(db, tags) == 299
    con = sqlite3.connect(db)
    try:
        got = dict(con.execute("SELECT id, tags FROM icons"))
    finally:
        con.close()
    assert got == dict(tags)
    assert K.compute(db) == tags                                      # running it again changes nothing
    r = K.raster_report(LABELS, LABELS.parent.parent)
    assert r["png"] + r["emf"] == 164 and 0 <= r["png_simple"] <= r["png"]


def test_hitrate_script_runs():
    import icon_hitrate as H
    assert len(H.MEANINGS) == 300
    r = H.run()
    assert r["library"] >= 100 and r["either"] >= r["set"] >= 200


def test_measure_tells_solid_from_line():
    solid = '<svg viewBox="0 0 96 96"><path d="M0 0C10 10 20 20 30 30Z"/></svg>'
    line = '<svg viewBox="0 0 24 24" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M1 1L5 5"/></svg>'
    m1, m2 = S.measure([solid]), S.measure([line])
    assert m1["solid"] == 1 and m2["solid"] == 0 and abs(m2["line"] - 2 / 24) < 1e-3 and m2["round"] == 1
    assert S.distance(m1, m1) == 0 < S.distance(m1, m2)


def test_closest_set_is_a_real_set_and_cached(tmp_path, monkeypatch):
    from engines.icons import SETS
    monkeypatch.setattr(S, "_cache_file", lambda: tmp_path / "style.json")
    S._MEM.clear()
    svgs = S.library_svgs()
    assert svgs
    first = S.closest_set(svgs)
    assert first in SETS and (tmp_path / "style.json").is_file()
    S._MEM.clear()
    monkeypatch.setattr(S, "rank", lambda *_: pytest.fail("measured again"))
    assert S.closest_set(svgs) == first                                # read from the cache
    assert S.closest_set([]) == "lucide"


def _sources(prs):
    out = set()
    for sl in prs.slides:
        for sh in sl.shapes:
            d = sh._element.find(f".//{PN}cNvPr").get("descr") or ""
            if d.startswith("icon:"):
                out.add(d.split(":")[1])
    return out


def test_a_deck_keeps_one_icon_family(monkeypatch):
    from pptx import Presentation
    from pptx.enum.dml import MSO_THEME_COLOR
    from engines.forge import render as R
    monkeypatch.setenv("MH_ICON_STYLE", "line")           # line icons: the built-in library's glyphs are used
    monkeypatch.setitem(R.ICON_SET, "name", None)                       # no set named: library first
    prs = Presentation()
    for keys in (["rocket", "bank"], ["rocket", "zzzqqxx"]):            # a library-only slide, then a mixed one
        sl = prs.slides.add_slide(prs.slide_layouts[6])
        for i, k in enumerate(keys):
            R.draw_icon(sl, k, 1 + i, 1, 0.6, MSO_THEME_COLOR.ACCENT_1, k)
    assert len(_sources(prs)) > 1
    assert R._one_icon_family(prs) >= 1
    assert _sources(prs) == {S.closest_set()}
    assert R._one_icon_family(prs) == 0                                 # nothing left to change


def test_a_deck_of_all_library_icons_is_left_alone(monkeypatch):
    from pptx import Presentation
    from pptx.enum.dml import MSO_THEME_COLOR
    from engines.forge import render as R
    monkeypatch.setenv("MH_ICON_STYLE", "line")           # line icons: the built-in library's glyphs are used
    monkeypatch.setitem(R.ICON_SET, "name", None)                       # no set named: library first
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    for i, k in enumerate(["rocket", "bank"]):
        R.draw_icon(sl, k, 1 + i, 1, 0.6, MSO_THEME_COLOR.ACCENT_1, k)
    assert R._one_icon_family(prs) == 0 and _sources(prs) == {"library"}


def test_rendered_deck_icons_come_from_one_family(tmp_path):
    from test_icons_deck import _slides
    from engines.forge.render import render
    out = tmp_path / "d.pptx"
    render(_slides() * 2, str(out), fix_labels=False)
    z = zipfile.ZipFile(out)
    xml = "".join(z.read(n).decode() for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n))
    assert len(set(re.findall(r'descr="icon:([^:"]+):', xml))) == 1
