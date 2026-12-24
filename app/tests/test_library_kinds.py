"""L4: the picker's new kinds (text blocks side by side, roadmap parts, agenda as a vertical text list), each behind
its own switch, and each still measured against the native slide (libcheck). Layouts are synthetic, made here; the
built-in library is off so only they compete."""
import sys
import warnings
from pathlib import Path

import pytest
from pptx.enum.shapes import MSO_SHAPE

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore")

from engines.forge import library_pick as LP  # noqa: E402
from tests.test_phase2_library_pick import _library, _shape, _tb, SRC  # noqa: E402


def _blocks_layout(n=3, rims=False):
    def build(prs):
        sl = prs.slides.add_slide(prs.slide_layouts[5])
        sl.shapes.title.text = "Text boxes"
        w = 11.6 / n
        for i in range(n):
            x = 0.8 + i * w
            _shape(sl, MSO_SHAPE.RECTANGLE, x, 2.0, w - 0.2, 0.08, (0x1F, 0x4E, 0x79))
            _tb(sl, x, 2.2, w - 0.3, 0.6, "Sample heading", 16, True)
            _tb(sl, x, 2.9, w - 0.3, 3.8, "Lorem ipsum dolor sit amet, consectetur adipiscing elit sed do eiusmod "
                "tempor incididunt ut labore", 14)
            if rims:
                _shape(sl, MSO_SHAPE.OVAL, x, 6.6, w - 0.3, 0.3, (0xC0, 0xC0, 0xC0))
        _tb(sl, 0.5, 7.0, 3, 0.3, "Keywords: text boxes", 8)
    return build


def _list_layout(n=5):
    def build(prs):
        sl = prs.slides.add_slide(prs.slide_layouts[5])
        sl.shapes.title.text = "List"
        for i in range(n):
            y = 1.9 + i * 1.0
            _shape(sl, MSO_SHAPE.RECTANGLE, 0.8, y, 0.12, 0.8, (0x1F, 0x4E, 0x79))
            _tb(sl, 1.1, y, 3.4, 0.8, "Sample heading", 16, True)
            _tb(sl, 4.7, y, 7.8, 0.8, "Lorem ipsum dolor sit amet, consectetur adipiscing elit", 14)
        _tb(sl, 0.5, 7.0, 3, 0.3, "Keywords: list", 8)
    return build


def _pillars(n=3, title="Three pillars carry the plan", layout=None):
    heads = ["Grow the core", "Cut the cost base", "Build digital sales", "Develop people"]
    return {"archetype": "grid", "layout": layout or {2: "halves", 3: "thirds", 4: "quarters"}[n], "title": title,
            "parts": [{"type": "text", "lead": heads[i], "bullets": [f"Point one for {heads[i].lower()}",
                                                                      "A second point with a figure, 4%"]}
                      for i in range(n)], "source": SRC}


@pytest.fixture
def isolated(monkeypatch):
    monkeypatch.setenv("MESHPOOL_BUILTIN_KB", "off")
    monkeypatch.setenv("MH_PILLARS", "0")       # the native slide as before 0.0.41: these test the library mechanism
    for k in ("MH_LIBRARY_KIND_TEXT_LAYOUT", "MH_LIBRARY_KIND_TIMELINE_PART", "MH_LIBRARY_KIND_AGENDA_TOC"):
        monkeypatch.delenv(k, raising=False)


def test_text_blocks_read_as_their_own_kind():
    kind, units, side = LP.units_of(_pillars(3))
    assert kind == "text" and [u["head"] for u in units] == ["Grow the core", "Cut the cost base",
                                                              "Build digital sales"]
    assert "4%" in units[0]["body"] and side == {"takeaway": None, "bullets": []}
    swot = _pillars(4, title="SWOT of the target")
    assert LP.units_of(swot)[0] == "text"                  # four plain topics under a SWOT title are not its quadrants
    for p, h in zip(swot["parts"], ("Strengths", "Weaknesses", "Opportunities", "Threats")):
        p["heading"] = h
    assert LP.units_of(swot)[0] == "matrix"
    assert LP.units_of(_pillars(3, layout="main_side")) is None   # a main and a side column is not three blocks


def test_a_clean_text_layout_is_used_and_its_switch_turns_it_off(tmp_path, monkeypatch, isolated):
    _library(tmp_path, monkeypatch, zz_blocks=_blocks_layout(3))
    out = LP.prefer([_pillars(3)])
    assert out[0]["archetype"] == "library", LP.LAST
    monkeypatch.setenv("MH_LIBRARY_KIND_TEXT_LAYOUT", "0")
    assert LP.prefer([_pillars(3)])[0]["archetype"] == "grid"


def test_a_text_layout_with_template_leftovers_keeps_the_native_slide(tmp_path, monkeypatch, isolated):
    monkeypatch.setenv("MH_LIBRARY_VISIBLE_MARKS", "0")    # 0.0.34 recolours leftovers; with it off they still lose
    _library(tmp_path, monkeypatch, zz_blocks=_blocks_layout(3, rims=True))
    assert LP.prefer([_pillars(3)])[0]["archetype"] == "grid"
    assert any("gray" in w for _, it, why in LP.LAST if "zz_blocks" in it for w in why), LP.LAST


def test_every_line_of_a_text_block_must_show():
    texts = LP._order_texts(_pillars(2))
    assert "Grow the core" in texts and "A second point with a figure, 4%" in texts


def test_a_roadmap_part_reads_as_a_timeline_and_its_switch_turns_it_off(monkeypatch):
    s = {"archetype": "grid", "layout": "full", "title": "Entry roadmap",
         "parts": [{"type": "timeline", "milestones": [{"date": f"Month {m}", "label": f"Gate {k}"}
                                                       for k, m in enumerate((0, 9, 15, 24))]}]}
    kind, units, _ = LP.units_of(s)
    assert kind == "timeline" and units[0] == {"head": "Month 0", "value": "", "body": "Gate 0", "prov": None}
    undated = {**s, "parts": [{"type": "timeline", "milestones": [{"date": "Soon", "label": "x"},
                                                                  {"date": "Later", "label": "y"}]}]}
    assert LP.units_of(undated) is None
    monkeypatch.setenv("MH_LIBRARY_KIND_TIMELINE_PART", "0")
    assert LP.units_of(s) is None


def test_an_agenda_takes_a_vertical_text_list_only_with_its_switch(tmp_path, monkeypatch, isolated):
    from engines.forge import kb
    _library(tmp_path, monkeypatch, zz_list=_list_layout(5))
    agenda = {"archetype": "agenda", "title": "Agenda",
              "sections": [{"title": t, "detail": f"What we cover under {t.lower()}"}
                           for t in ("Situation", "Valuation", "Financing", "Risks", "Next steps")]}
    item = next(it for it in kb.search(limit=50) if "zz_list" in it["id"])
    monkeypatch.setattr(kb, "search", lambda category=None, **k: [{**item, "category": "text_layout",
                                                                  "subcategory": "col5"}]
                        if category == "text_layout" else [])
    assert LP.choose(agenda) is not None
    monkeypatch.setenv("MH_LIBRARY_KIND_AGENDA_TOC", "0")
    assert LP.choose(agenda) is None


def test_a_team_keeps_the_native_people_slide():
    s = {"archetype": "grid", "layout": "quarters", "title": "Four founders", "parts": [
        {"type": "text", "heading": r, "lead": f"**{nm}**", "bullets": ["Owns one decision"]}
        for r, nm in (("CEO", "Sara"), ("CTO", "Omar"), ("CFO", "Lina"), ("COO", "Karim"))]}
    assert LP.units_of(s) is None


def test_a_library_slide_that_breaks_a_density_cap_the_native_keeps_loses():
    from engines.forge import libcheck
    base = {"findings": [], "gray": 0, "ghost": 0, "empty": 0.2, "sizes": [], "hidden": 0, "gray_text": 0,
            "missing": 0, "scale": {"words": 18, "figures": 28, "floor": 10}}
    assert any("density" in w for w in libcheck.verdict({**base, "density": 1}, {**base, "density": 0}))
    assert not libcheck.verdict({**base, "density": 1}, {**base, "density": 1})

