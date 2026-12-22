"""The built-in slide library (engines/forge/data/slide-library) and the user's own on top of it.

meshpool ships a slide library (think-cell material, included with their permission). It is always there, read-only:
nothing writes inside it, so a signed Mac app keeps its seal. The user's own library (the data folder's
slide-library) adds to it, imports and removals touch only the user's, and the lists say where an item comes from.
MESHPOOL_KB, when set, is still the one library. The user's own files here are synthetic and made in the test."""
import sys
import warnings
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
warnings.filterwarnings("ignore")

from engines.forge import kb  # noqa: E402
from engines.forge import library as LIB  # noqa: E402
from engines.forge import library_pick as LP  # noqa: E402
from test_forge_library import SRC, _process, _source  # noqa: E402  (synthetic files made in the test)

BUILTIN = kb.BUILTIN_DIR


@pytest.fixture(autouse=True)
def _default_library(monkeypatch):
    """The real default: no MESHPOOL_KB, the built-in library on, the data folder empty (conftest isolates it)."""
    monkeypatch.delenv("MESHPOOL_KB", raising=False)
    monkeypatch.delenv("MESHPOOL_BUILTIN_KB", raising=False)
    monkeypatch.setenv("MH_LIBRARY_THUMBS", "0")
    monkeypatch.setenv("MH_PILLARS", "0")       # the native slide as before 0.0.41: these test the library mechanism


def _snapshot(folder: Path) -> dict:
    return {str(p): (p.stat().st_size, p.stat().st_mtime_ns) for p in folder.rglob("*") if p.is_file()}


def test_every_install_has_the_built_in_library():
    assert BUILTIN.is_dir() and kb.builtin_root() == BUILTIN and kb.available()
    c = LIB.counts()
    assert not c["exists"] and c["on"]                        # nothing of the user's yet
    b = c["builtin"]
    assert b["slides"] == 637 and b["templates"] == 62 and b["icons"] == 299 and b["charts"] == 69
    hits = kb.search(category="process_flow", limit=5)
    assert hits and {h["origin"] for h in hits} == {"built-in"}
    f = kb.item_file(hits[0]["id"])
    assert f and BUILTIN in f.parents and f.suffix == ".pptx"
    assert kb.priors("process_steps")["library"]["items"] > 0
    assert LIB.icon_svg("bank") and LIB.chart_preset("stacked_column", 2)
    assert LIB.agent_note().startswith("meshpool's built-in slide library is in use: 637 slide layouts")


def test_the_built_in_library_is_never_written(tmp_path):
    """Reading, importing the user's files, styling, removing and the index all leave every built-in file as it was."""
    before = _snapshot(BUILTIN)
    kb.search(limit=50)
    kb.priors("cycle")
    LIB.icon_svg("bank")
    LIB.chart_presets("line", 1)
    LIB.counts(), LIB.sources(), LIB.agent_note(), LIB.readme_text()
    LIB.import_path(_source(tmp_path / "src"))                # the user's own, in the data folder
    LIB.remove("zz-funnel.pptx")
    LIB.remove("00-thinkcell-charts.json")                    # built-in: refused
    LIB.remove()
    with pytest.raises(ValueError):
        LIB.write_readme(BUILTIN)
    assert _snapshot(BUILTIN) == before
    assert not (BUILTIN / "thumbs").exists()


def test_built_in_thumbnails_and_caches_are_in_the_data_folder(tmp_path):
    from meshpool_harness import config as C
    hit = kb.search(category="cycle", limit=1)[0]
    assert kb.thumbnail(hit["id"]) is None                    # the folder in the app holds none
    cache = kb.cache_dir()
    assert C.home() in cache.parents and kb.BUILTIN_DIR not in cache.parents
    (cache / "thumbs").mkdir(parents=True)
    (cache / "thumbs" / f"{hit['id']}.webp").write_bytes(b"RIFF")
    assert kb.thumbnail(hit["id"]) == cache / "thumbs" / f"{hit['id']}.webp"


def test_the_users_library_adds_to_the_built_in_one(tmp_path):
    res = LIB.import_path(_source(tmp_path / "src"))
    assert res["added"]["slides"] == 4
    c = LIB.counts()
    assert c["exists"] and c["slides"] == 4 and c["builtin"]["slides"] == 637      # kept apart in the counts
    mine = [x for x in kb.search(limit=1000) if x["origin"] == "yours"]
    built = [x for x in kb.search(limit=1000) if x["origin"] == "built-in"]
    assert len(mine) == 4 and len(built) == 796
    f = kb.item_file(mine[0]["id"])
    assert f and BUILTIN not in f.parents and kb.default_root() in f.parents       # in the data folder
    assert kb.item(mine[0]["id"])["origin"] == "yours" and kb.item(built[0]["id"])["origin"] == "built-in"
    assert LIB.agent_note().startswith("meshpool's built-in slide library and the user's own are in use: 641 ")
    assert LIB.icon_svg("rocket") and LIB.icon_svg("bank")                          # icons of both
    where = {(s["name"], s["origin"]) for s in LIB.sources()}
    assert ("zz-funnel.pptx", "yours") in where and ("00-thinkcell-charts.json", "built-in") in where
    # adding the same think-cell slide again does not double it
    one = kb.item_file(built[0]["id"])
    dup = tmp_path / "dup"
    dup.mkdir()
    (dup / "again.pptx").write_bytes(one.read_bytes())
    again = LIB.import_path(dup)
    assert again["added"]["slides"] == 0 and again["added"]["duplicates"] >= 1


def test_adding_keeps_writing_to_the_users_folder(tmp_path):
    from meshpool_harness import config as C
    LIB.import_path(_source(tmp_path / "src"))
    assert (C.home() / "slide-library" / "library" / "labels.sqlite").is_file()
    assert LIB.root() == C.home() / "slide-library"


def test_remove_refuses_built_in_items_and_removes_only_the_users(tmp_path):
    why = LIB.remove()["why"]                                 # no library of the user's own yet
    assert "not added a library of your own" in why and "built-in" in why and "cannot be removed" in why
    r = LIB.remove("01-thinkcell-template-Agendas-Schedules-Timetables-Agendas-Schedules-Timetables.potx")
    assert r["removed"] is False and "built-in slide library" in r["why"] and "cannot be removed" in r["why"]
    hit = kb.search(limit=1)[0]
    assert LIB.remove(hit["id"])["removed"] is False
    LIB.import_path(_source(tmp_path / "src"))
    assert LIB.remove(hit["id"])["removed"] is False          # still refused with a library of the user's own
    assert "Nothing named nope" in LIB.remove("nope")["why"]
    got = LIB.remove("zz-funnel.pptx")                        # one of the user's files
    assert got["removed"] and got["slides"] == 1
    assert LIB.counts()["slides"] == 3 and LIB.counts()["builtin"]["slides"] == 637
    assert LIB.remove()["removed"] and not LIB.exists()      # the whole of the user's own
    assert kb.available() and LIB.counts()["builtin"]["slides"] == 637


def test_the_commands_show_the_source_and_refuse_built_in_removal(tmp_path, capsys):
    LIB.import_path(_source(tmp_path / "src"))
    assert LIB.main(["list"]) == 0
    out = capsys.readouterr().out
    assert "built-in  template  01-thinkcell-template-" in out and "yours     deck      zz-funnel.pptx" in out
    assert "Built-in ones cannot be removed" in out
    assert LIB.main(["remove", "00-thinkcell-charts.json"]) == 1
    assert "cannot be removed" in capsys.readouterr().out
    assert LIB.main(["status"]) == 0
    out = capsys.readouterr().out
    assert "Built-in slide library" in out and "637 slides" in out and "Your own slide library" in out
    assert LIB.main(["remove"]) == 0 and not LIB.exists()
    assert LIB.main(["status"]) == 0
    assert "not added slide templates of your own yet" in capsys.readouterr().out


def test_the_settings_page_shows_both_and_will_not_remove_the_built_in_one(tmp_path):
    from meshpool_harness import slide_library as SLB
    v = SLB.api_view()
    assert v["library"]["builtin"]["slides"] == 637 and not v["library"]["exists"]
    assert any(s["origin"] == "built-in" for s in v["sources"])
    with pytest.raises(ValueError, match="cannot be removed"):
        SLB.api_action({"action": "remove"})
    with pytest.raises(ValueError, match="cannot be removed"):
        SLB.api_action({"action": "remove", "name": "00-thinkcell-charts.json"})
    SLB.api_action({"action": "add", "path": str(_source(tmp_path / "src"))})
    SLB.wait(120)
    v = SLB.api_view()
    assert v["library"]["slides"] == 4 and v["library"]["builtin"]["slides"] == 637
    v = SLB.api_action({"action": "remove"})
    assert not v["library"]["exists"] and v["library"]["builtin"]["slides"] == 637 and kb.available()


def test_meshpool_kb_is_still_the_one_library(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_KB", str(tmp_path / "elsewhere"))
    assert kb.builtin_root() is None and not kb.available() and kb.search() == []
    assert LIB.counts()["builtin"] is None
    LIB.import_path(_source(tmp_path / "src"))
    assert {x["origin"] for x in kb.search(limit=1000)} == {"yours"} and len(kb.search(limit=1000)) == 4
    assert LIB.counts()["slides"] == 4 and LIB.agent_note().startswith("The user's slide library is in use: 4 ")


def test_the_built_in_library_can_be_turned_off_or_replaced(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_BUILTIN_KB", "off")
    assert kb.builtin_root() is None and not kb.available() and LIB.agent_note() == ""
    monkeypatch.setenv("MESHPOOL_BUILTIN_KB", str(tmp_path / "empty"))
    assert kb.builtin_root() is None and not kb.available()


def test_a_missing_built_in_folder_means_no_library_not_an_error(tmp_path, monkeypatch):
    monkeypatch.setattr(kb, "BUILTIN_DIR", tmp_path / "gone")
    assert kb.builtin_root() is None and not kb.available() and kb.search() == [] and LIB.icon_svg("bank") is None
    assert LIB.remove()["why"] == "There is no slide library."


def _space_set_aside(monkeypatch):
    """The native steps page fills its page now, so no built-in layout has less empty space. These tests are about the
    pick itself: the space checks are left out of them, every other check stays (test_density and the spacing tests
    hold the space)."""
    from engines.forge import libcheck
    monkeypatch.setattr(libcheck, "_spacing", lambda path: 0)
    monkeypatch.setattr(libcheck, "hollow", lambda path: 0)
    monkeypatch.setattr(libcheck, "_empty_share", lambda *a: 0.0)


def test_the_library_step_draws_from_the_built_in_library_and_keeps_its_checks(monkeypatch):
    """A five-step process drawn as chevrons (MH_TILES=1) has a fitting built-in layout that passes every check: it is
    drawn from it. The funnel's best built-in layouts fail the checks the native funnel passes, so the native slide
    stays. (Since the default native steps are plain columns, see the next test.)"""
    _space_set_aside(monkeypatch)
    monkeypatch.setenv("MH_TILES", "1")
    assert LP.on()
    steps = lambda n: _process(n, title="Launch runs in five steps from pilot to scale")      # noqa: E731
    funnel = {"archetype": "funnel", "title": "The serviceable market is a third of the total", "source": SRC,
              "stages": [{"label": "Leads", "value": "$120B", "text": "All mid-size firms"},
                         {"label": "Qualified", "value": "$40B", "text": "Firms in our regions"},
                         {"label": "Won", "value": "$6B", "text": "Firms we can reach by 2028"}]}
    LP.LAST.clear()
    out = LP.prefer([steps(4), steps(5), funnel])
    assert out[1]["archetype"] == "library" and out[2]["archetype"] == "funnel", LP.LAST
    assert any(why for _, _, why in LP.LAST)                   # what lost, and why, is recorded


def test_plain_native_steps_stay_when_the_library_breaks_a_cap_they_keep(monkeypatch):
    """Default native process steps (plain columns, no chevrons) keep the density caps; a built-in layout that breaks
    one loses to them, and why is recorded."""
    monkeypatch.delenv("MH_TILES", raising=False)
    steps = _process(5, title="Launch runs in five steps from pilot to scale")
    LP.LAST.clear()
    out = LP.prefer([steps])
    assert out[0]["archetype"] != "library"
    assert LP.LAST and all(why for _, _, why in LP.LAST)     # each layout tried lost, and why is recorded (which
    #                                                         check decides depends on the layouts tried; 0.0.33)


def test_the_check_still_decides_nothing_in_the_data_folder_is_needed(tmp_path):
    """Without any file of the user's, the pick works from the app folder alone (the data folder stays empty)."""
    from meshpool_harness import config as C
    LP.prefer([_process(5)])
    assert not (C.home() / "slide-library").exists()


def test_a_library_preset_never_narrows_a_sparse_charts_gap(monkeypatch):
    """With the built-in library on, a one-series column chart took the library's dense-chart gap (80) instead of the
    engine's sparse-chart gap (220): fat bars and empty space, and the slide failed the P20 empty-space check. A preset
    may widen a sparse chart's gap, never narrow it; a dense chart still takes the preset's gap."""
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches
    from engines.forge import library as L

    def chart(gap):
        prs = Presentation()
        sl = prs.slides.add_slide(prs.slide_layouts[6])
        cd = CategoryChartData()
        cd.categories = ["2023", "2024", "2025"]
        cd.add_series("Revenue", (1, 2, 3))
        gf = sl.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, 0, 0, Inches(6), Inches(4), cd)
        gf.chart.plots[0].gap_width = gap
        return sl, gf

    for preset, engine, want in ((80, 220, 220), (260, 220, 260), (80, 100, 80)):
        monkeypatch.setattr(L, "chart_presets", lambda kind, n, p=preset: [{"gap": p, "colors": []}])
        sl, gf = chart(engine)
        assert L.style_chart(sl, gf, "column", 1)
        assert gf.chart.plots[0].gap_width == want, (preset, engine)


def test_labels_piled_on_one_another_never_reach_a_deck(tmp_path):
    """A ring whose labels curve along it is drawn without the curve, so its five labels lay across each other in the
    middle: no check saw it, and only a type size kept the page out."""
    from pptx import Presentation
    from pptx.enum.text import MSO_ANCHOR
    from pptx.util import Inches

    from engines.forge import libcheck
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    for k, turn in enumerate((0, 72, 144)):
        b = sl.shapes.add_textbox(Inches(4), Inches(2.4), Inches(3.6), Inches(3.6))
        b.text_frame.text, b.rotation, b.text_frame.vertical_anchor = f"Label number {k + 1}", turn, MSO_ANCHOR.MIDDLE
    prs.save(tmp_path / "ring.pptx")
    lib = libcheck.measure(str(tmp_path / "ring.pptx"))
    assert lib["piled"] == 2 and "labels lie on top of each other" in libcheck.verdict(lib, dict(lib, piled=0))
    assert {"ing_01_thinkcell_template_useful_elements_diagrams_c_s005_d8e1f0",
            "ing_01_thinkcell_template_diagrams_pyramids_core_ele_s011"} <= LP.DENY


def test_a_deck_drawn_earlier_does_not_leave_its_template_to_the_next_pick(monkeypatch, tmp_path):
    """The library step measures a layout on the deck's own template. That template was kept process-wide after its
    deck: a later deck (or another chat's, on another thread) was measured on it, and once it was gone every layout
    'could not be drawn' and the native slide stayed."""
    import shutil
    import threading

    from engines.forge import render as R
    _space_set_aside(monkeypatch)
    monkeypatch.setenv("MH_TILES", "1")
    tpl = tmp_path / "own.pptx"
    shutil.copy(R.default_template(), tpl)
    R._render([_process(3)], str(tmp_path / "earlier.pptx"), str(tpl), carry=False)
    tpl.unlink()
    assert LP.TRIAL.get("template") is None
    steps = _process(5, title="Launch runs in five steps from pilot to scale")
    assert LP.prefer([steps])[0]["archetype"] == "library", LP.LAST
    seen = []
    LP.TRIAL["depth"] = 1                              # this thread is inside a trial drawing: another thread is not
    try:
        t = threading.Thread(target=lambda: seen.append(LP.on()))
        t.start()
        t.join()
    finally:
        LP.TRIAL["depth"] = 0
    assert seen == [True]
