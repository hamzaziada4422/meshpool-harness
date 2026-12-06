"""Fixes from the outside audit of the deck engine: built-in library icons without a personal library, decks built in
two threads keeping their own look, the library knowledge base on a built-in-only install, a unique temp file per icon
PNG, icon search by tags, the icon search behind icon_name, and the spreadsheet tool's example file name."""
import re
import sqlite3
import sys
import threading
import time
import warnings
import zipfile
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.enum.dml import MSO_THEME_COLOR

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore")

from engines.forge import kb  # noqa: E402
from engines.forge import library as LIB  # noqa: E402
from engines.forge import render as R  # noqa: E402

PN = "{http://schemas.openxmlformats.org/presentationml/2006/main}"


@pytest.fixture(autouse=True)
def _built_in_only(monkeypatch):
    """The real default: no MESHPOOL_KB, the built-in library on, the data folder empty (conftest isolates it)."""
    monkeypatch.delenv("MESHPOOL_KB", raising=False)
    monkeypatch.delenv("MESHPOOL_BUILTIN_KB", raising=False)
    monkeypatch.delenv("MH_LIBRARY_ICONS", raising=False)
    monkeypatch.setenv("MH_LIBRARY_THUMBS", "0")
    monkeypatch.setitem(R.ICON_SET, "name", None)           # a test before this one may have left an icon set on


# ------------------------------------------------------------------ bug 1: built-in icons without a personal library
def test_built_in_icons_are_used_without_a_personal_library(tmp_path):
    assert not LIB.exists() and LIB.has_icons()
    assert R._library_icon("rocket")                       # the built-in library's own icon
    from pptx import Presentation as P
    prs = P()
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    shp = R.draw_icon(sl, "rocket", 1, 1, 0.6, MSO_THEME_COLOR.ACCENT_1, "launch")
    assert shp._element.find(f".//{PN}cNvPr").get("descr") == "icon:library:launch"


def test_no_library_at_all_gives_no_library_icon(monkeypatch):
    monkeypatch.setenv("MESHPOOL_BUILTIN_KB", "off")
    assert not LIB.has_icons() and R._library_icon("rocket") is None


# ------------------------------------------------------------------ bug 2: two decks in two threads
def _deck_look(path):
    """(theme fonts, accent1) of a deck."""
    z = zipfile.ZipFile(path)
    x = z.read("ppt/theme/theme1.xml").decode()
    major = re.search(r"<a:majorFont><a:latin typeface=\"([^\"]+)\"", x).group(1)
    minor = re.search(r"<a:minorFont><a:latin typeface=\"([^\"]+)\"", x).group(1)
    acc = re.search(r"<a:accent1><a:srgbClr val=\"([0-9A-Fa-f]{6})\"", x).group(1).upper()
    return major, minor, acc


def test_two_builds_in_two_threads_keep_their_own_look(tmp_path, monkeypatch):
    looks = {
        "alpha": dict(theme={"palette": "navy", "accent1": "#C0392B", "fonts": {"major": "Georgia", "minor": "Cambria"}},
                      brand={"firm": "Alpha Partners", "footer": "Alpha Partners | Confidential"}),
        "beta": dict(theme={"palette": "navy", "accent1": "#1E8449", "fonts": {"major": "Arial", "minor": "Calibri"}},
                     brand={"firm": "Beta Capital", "footer": "Beta Capital | Draft"}),
    }
    seen, errors = {}, []
    real = R._render

    def slow(slides, out, template, carry):
        who = slides[0]["title"].split()[0].lower()
        time.sleep(0.4)                                    # the other thread would change the globals in this time
        seen[who] = (R.FACE["head"], R.BRAND["firm"])
        return real(slides, out, template, carry)
    monkeypatch.setattr(R, "_render", slow)

    def build(name):
        try:
            s = [{"id": "s1", "node": "0", "archetype": "cover", "title": f"{name.title()} sample deck",
                  "subtitle": "A look check", "date": "2026"}]
            R.render(s, str(tmp_path / f"{name}.pptx"), fix_labels=False, **looks[name])
        except Exception as e:                             # noqa: BLE001
            errors.append(repr(e))
    ts = [threading.Thread(target=build, args=(n,)) for n in looks]
    for t in ts:
        t.start()
    for t in ts:
        t.join(120)
    assert not errors, errors
    assert seen == {"alpha": ("Georgia", "Alpha Partners"), "beta": ("Arial", "Beta Capital")}
    for n, spec in looks.items():
        major, minor, acc = _deck_look(tmp_path / f"{n}.pptx")
        assert (major, minor) == (spec["theme"]["fonts"]["major"], spec["theme"]["fonts"]["minor"])
        assert acc == spec["theme"]["accent1"].lstrip("#").upper()
        text = " ".join(sh.text_frame.text for sl in Presentation(str(tmp_path / f"{n}.pptx")).slides
                        for sh in sl.shapes if sh.has_text_frame)
        other = "Beta" if n == "alpha" else "Alpha"
        assert other not in text


def test_render_is_serialised_by_one_reentrant_lock():
    assert R._RENDER_LOCK.acquire(blocking=False)
    try:
        assert R._RENDER_LOCK.acquire(blocking=False)        # reentrant: a render inside a render does not deadlock
        R._RENDER_LOCK.release()
    finally:
        R._RENDER_LOCK.release()


# ------------------------------------------------------------------ bug 3: kb on a built-in-only install
def test_kb_writers_return_plain_results_with_only_the_built_in_library():
    assert kb.available() and kb.root() is None
    assert kb.similar("no-such-item") == []
    assert kb.build_golden() == []
    assert isinstance(kb.audit(), str) and "nothing to report" in kb.audit()
    assert kb.build_features() == 0 and kb.score_all() == 0 and kb.import_labels([{"id": "x"}]) == 0


def test_similar_reads_without_write_access(monkeypatch):
    calls = []
    real = kb.connect

    def spy(write=False):
        calls.append(write)
        return real(write)
    monkeypatch.setattr(kb, "connect", spy)
    kb.similar("no-such-item")
    assert calls and calls[-1] is False


def test_origin_names_are_never_free_text_in_sql():
    assert kb._lit(kb.USER) == "'yours'" and kb._lit(kb.BUILTIN) == "'built-in'"
    with pytest.raises(ValueError):
        kb._lit("x' OR '1'='1")
    con = kb.connect()
    try:
        assert con.execute(f"SELECT COUNT(*) FROM ({kb._items_sql(con)})").fetchone()[0] > 0
    finally:
        con.close()


# ------------------------------------------------------------------ bug 4: a temp file of its own per icon PNG
def test_set_png_uses_a_unique_temp_file_and_leaves_none_behind(tmp_path, monkeypatch):
    monkeypatch.setattr(R, "_icon_cache", lambda: tmp_path)
    R._set_png.cache_clear()
    names = []
    from engines.icons import raster
    real = raster.png_bytes

    def slow(*a, **k):
        names.append(sorted(p.name for p in tmp_path.glob("*.tmp")))
        time.sleep(0.2)
        return real(*a, **k)
    monkeypatch.setattr(raster, "png_bytes", slow)
    out, errs = [], []

    def go(hexc):
        try:
            out.append(R._set_png("rocket", hexc, "phosphor"))
        except Exception as e:                             # noqa: BLE001
            errs.append(repr(e))
    ts = [threading.Thread(target=go, args=(h,)) for h in ("112233", "112233")]
    R._set_png.cache_clear()
    for t in ts:
        t.start()
    for t in ts:
        t.join(60)
    assert not errs and out and all(Path(p).is_file() for p in out)
    assert not list(tmp_path.glob("*.tmp")) and not list(tmp_path.glob("*.tmp.png"))


# ------------------------------------------------------------------ bug 5: icon search by tags, exact names first
def _fake_rows(monkeypatch, rows):
    monkeypatch.setattr(LIB, "_icon_rows", lambda: rows)
    monkeypatch.setattr(kb, "roots", lambda: [("yours", Path("."))])


def test_icon_search_uses_tags_when_the_name_is_generic(monkeypatch):
    rows = [{"id": "1", "name": "Icon 12", "words": "", "tags": "handshake partnership deal", "file": "a.svg", "root": "."},
            {"id": "2", "name": "Bank", "words": "bank", "tags": "finance", "file": "b.svg", "root": "."}]
    _fake_rows(monkeypatch, rows)
    assert LIB.icon_search("partnership")["id"] == "1"
    assert LIB.icon_search("bank")["id"] == "2"


def test_icon_search_exact_name_beats_tags_and_overlap_ranks(monkeypatch):
    rows = [{"id": "t", "name": "Thing", "words": "", "tags": "rocket launch", "file": "t.svg", "root": "."},
            {"id": "r", "name": "Rocket", "words": "rocket", "tags": "space", "file": "r.svg", "root": "."},
            {"id": "a", "name": "A", "words": "", "tags": "market growth", "file": "a.svg", "root": "."},
            {"id": "b", "name": "B", "words": "", "tags": "market growth chart", "file": "b.svg", "root": "."}]
    _fake_rows(monkeypatch, rows)
    assert LIB.icon_search("rocket launch")["id"] == "r"                       # a name match comes first
    assert LIB.icon_search("market growth chart")["id"] == "b"                 # more words in common wins


def test_icon_search_ignores_tags_every_icon_shares(monkeypatch):
    rows = [{"id": str(i), "name": f"N{i}", "words": f"n{i}", "tags": "agenda thinkcell", "file": "x.svg", "root": "."}
            for i in range(6)]
    _fake_rows(monkeypatch, rows)
    assert LIB.icon_search("agenda") is None                                    # a folder name is not a meaning


def test_icon_search_unchanged_for_names_the_built_in_library_knows():
    for k in ("bank", "rocket"):
        assert LIB.icon_search(k) is not None


# ------------------------------------------------------------------ bug 6: icon_name asks the icon search
def test_icon_name_uses_the_icon_search_before_the_dot():
    R._searched_icon.cache_clear()
    assert R.icon_name("bank") == "landmark"                                    # was circle-dot
    assert R.icon_name("handshake") == "handshake"
    assert R.icon_name("zzzqqxx") == "circle-dot"                               # nothing found: the old fallback
    assert R._has_lucide(R.icon_name('bank'))                                     # bundled (icons are packed)


def test_existing_icon_picks_do_not_change():
    for k, v in (("money", "circle-dollar-sign"), ("growth", "trending-up"), ("risk", "triangle-alert"),
                 ("rocket", "rocket"), ("customers", "users"), ("rivals", "swords")):
        assert R.icon_name(k) == v, k


def _slide_with_icons(prs, keys):
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    for i, k in enumerate(keys):
        R.draw_icon(sl, k, 1 + i, 1, 0.6, MSO_THEME_COLOR.ACCENT_1, k)
    return sl


def test_a_slide_keeps_one_icon_family(monkeypatch):
    """The rule stays: a slide never mixes library icons with Lucide ones, so a slide where one icon has no library
    match is redrawn in Lucide throughout (the two look visibly different)."""
    from pptx import Presentation as P
    prs = P()
    sl = _slide_with_icons(prs, ["rocket", "bank", "zzzqqxx"])
    descr = [sh._element.find(f".//{PN}cNvPr").get("descr") for sh in sl.shapes]
    assert any(d.startswith("icon:library:") for d in descr) and any(d.startswith("icon:lucide:") for d in descr)
    assert R._one_icon_source(sl) >= 1
    descr = [sh._element.find(f".//{PN}cNvPr").get("descr") for sh in sl.shapes]
    assert not any(d.startswith("icon:library:") for d in descr)
    sl2 = _slide_with_icons(prs, ["rocket", "bank"])                            # all from the library: kept
    assert R._one_icon_source(sl2) == 0


# ------------------------------------------------------------------ bug 7: the spreadsheet tool's example
def test_make_spreadsheet_example_file_is_a_spreadsheet():
    src = (ROOT / "meshpool_harness" / "agent" / "office_mcp_server.py").read_text()
    row = src[src.index('"make_spreadsheet": ('):src.index('"analyze_data": (')]
    assert "model.xlsx" in row and "deck.pptx" not in row


# ---------------------------------------------------------------- Windows: files held open, files replaced at once
def test_replace_file_waits_out_windows_access_denied(tmp_path, monkeypatch):
    """Windows refuses os.replace while another build has the same file: the call is retried, and when the other copy
    is in place by then it is taken and the spare is removed."""
    import os
    from engines.forge import common
    real = os.replace
    calls = []

    def flaky(a, b):
        calls.append(1)
        if len(calls) < 3:
            raise PermissionError(13, "Access is denied")
        return real(a, b)
    monkeypatch.setattr(os, "replace", flaky)
    monkeypatch.setattr(common.time, "sleep", lambda s: None)
    tmp, out = tmp_path / "a.tmp", tmp_path / "a.png"
    tmp.write_bytes(b"x")
    common.replace_file(tmp, out)
    assert out.read_bytes() == b"x" and len(calls) == 3
    tmp2 = tmp_path / "b.tmp"
    tmp2.write_bytes(b"x")
    monkeypatch.setattr(os, "replace", lambda a, b: (_ for _ in ()).throw(PermissionError(13, "Access is denied")))
    common.replace_file(tmp2, out)                      # the finished copy is there: nothing to raise, spare removed
    assert not tmp2.exists()
    tmp3 = tmp_path / "c.tmp"
    tmp3.write_bytes(b"x")
    with pytest.raises(PermissionError):                # nothing there and never allowed: say so
        common.replace_file(tmp3, tmp_path / "never.png")


def test_the_library_database_is_closed_after_with_so_windows_can_delete_it(tmp_path):
    with LIB._db(tmp_path) as con:
        con.execute("INSERT INTO sources VALUES ('s','n','deck',0,0)")
    with pytest.raises(sqlite3.ProgrammingError):       # closed: no file handle left to block a delete on Windows
        con.execute("SELECT 1")
    with LIB._db(tmp_path) as con:
        assert con.execute("SELECT count(*) FROM sources").fetchone()[0] == 1   # and the write was committed
