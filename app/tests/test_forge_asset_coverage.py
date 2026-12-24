"""Asset coverage: more of the bundled slide assets are reachable, and only the ones that draw cleanly.

- A stacked area chart can take a library chart preset (and never gets the bar-only overlap or label colouring).
  Pie, doughnut, scatter, bubble and radar are not preset targets, and a test says so.
- The library planner knows four more text structures (timeline, matrix, venn, agenda) with the sizes they take;
  a four-part SWOT picks a library matrix, a dated process becomes a timeline, an agenda in progress stays native.
- Hidden layouts a person reviewed and found clean are offered; the gate test still holds every other offered layout
  to the strict render check.
- One icon family per deck: named by the user, carried by the theme, or chosen from an asked-for style; otherwise
  Lucide (None)."""
import json
import sys
import warnings
from pathlib import Path

import pytest
from pptx import Presentation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore")

from engines.forge import engine as E  # noqa: E402
from engines.forge import kb  # noqa: E402
from engines.forge import layouts as LY  # noqa: E402
from engines.forge import library as LIB  # noqa: E402
from engines.forge import library_pick as LP  # noqa: E402
from engines.forge import render as R  # noqa: E402

DATA = ROOT / "engines" / "forge" / "data"
SRC = {"text": "Company accounts 2021-2025"}
YRS = ["2022", "2023", "2024", "2025", "2026", "2027"]


# ---- charts ------------------------------------------------------------------------------------------------------

def test_stacked_area_is_a_preset_target_and_pie_family_is_not():
    assert LIB.KIND_SPEC["stacked_area"] == ("area", "stacked", None)
    for k in ("pie", "doughnut", "scatter", "bubble", "radar"):
        assert k not in LIB.KIND_SPEC


def _area_slide(n):
    base = [("EMEA", [32.0, 33.5, 34.2, 36.3, 37.1, 35.2]), ("Americas", [18.0, 19.2, 21.9, 24.7, 26.8, 29.1]),
            ("Asia", [6.0, 7.1, 8.4, 9.2, 11.0, 12.8])][:n]
    return {"archetype": "column_trend", "id": "s", "node": "1", "title": "Revenue grew in every region since 2022",
            "chart": {"kind": "stacked_area", "categories": YRS, "unit": "$m", "prov": ["F1"],
                      "series": [{"name": a, "values": v} for a, v in base]},
            "takeaway": {"text": "Americas grew fastest", "prov": ["F1"]},
            "bullets": [{"text": "Price rose", "prov": ["F1"]}, {"text": "Volume rose", "prov": ["F1"]}],
            "source": "Source: company accounts", "title_prov": ["F1"]}


@pytest.mark.parametrize("n", [2, 3])
def test_stacked_area_draws_with_a_library_preset_and_no_bar_side_effects(n, tmp_path):
    out = tmp_path / "a.pptx"
    r = R.render([_area_slide(n)], str(out))
    assert not r["errors"], r["errors"]
    sl = Presentation(str(out)).slides[0]
    charts = [sh for sh in sl.shapes if getattr(sh, "has_chart", False) and sh.has_chart]
    assert len(charts) == 1
    xml = charts[0].chart._chartSpace.xml
    assert "<c:areaChart>" in xml and '<c:grouping val="stacked"/>' in xml
    assert "<c:overlap" not in xml and "<c:gapWidth" not in xml          # bar settings never leak onto an area
    assert xml.count("<c:ser>") == n


def test_style_chart_only_stacks_bars_with_overlap():
    src = (ROOT / "engines" / "forge" / "library.py").read_text()
    assert src.count('kind.startswith("stacked") and "area" not in kind') == 2


# ---- the library planner ------------------------------------------------------------------------------------------

def test_new_kinds_are_known_with_sizes_and_gantt_table_stay_out():
    for k in ("timeline", "matrix", "venn", "agenda"):
        assert k in LP.KINDS and k in LP.SIZES
    assert "gantt" not in LP.KINDS and "table" not in LP.KINDS
    assert LP.SIZES["matrix"] == (4, 4)
    assert {"sets", "overlap", "sections"} <= set(LP.CONTENT_KEYS)


def _norm(s):
    return R.normalize(s)


def test_units_of_reads_venn_agenda_timeline_and_matrix():
    venn = _norm({"archetype": "venn", "title": "Three buyer groups overlap on price", "source": SRC,
                  "sets": [{"title": "Strategic buyers", "text": "Pay for synergies"},
                           {"title": "Sponsors", "text": "Pay up to 11.2x EBITDA"},
                           {"title": "Management", "text": "Know the business"}],
                  "overlap": {"title": "Fundable bids", "text": "Price above $2.4B"}})
    kind, units, side = LP.units_of(venn)                   # three circles and their words; what they share beside them
    assert kind == "venn" and len(units) == 3 and side["takeaway"]["text"] == "Fundable bids: Price above $2.4B"
    sections = [{"title": t, "detail": d} for t, d in
                [("Situation", "Where the business stands"), ("Valuation", "What it is worth"), ("Risks", "What could stop it")]]
    kind, units, _ = LP.units_of(_norm({"archetype": "agenda", "title": "Agenda", "sections": sections}))
    assert kind == "agenda" and len(units) == 3
    assert LP.units_of(_norm({"archetype": "agenda", "title": "Agenda", "sections": sections, "current": 1})) is None

    def proc(heads):
        return _norm({"archetype": "grid", "layout": "full", "title": "Leverage fell every year after the buyout", "source": SRC,
                      "parts": [{"type": "process", "steps": [{"title": h, "text": "What happened"} for h in heads]}]})
    assert LP.units_of(proc(["2024", "2025", "2026"]))[0] == "timeline"
    assert LP.units_of(proc(["Plan", "Build", "Run"]))[0] == "process"


def test_four_part_swot_is_a_matrix_and_other_four_part_grids_are_not():
    q = [("Strengths", ["EBITDA margin of 21%", "Cash conversion above 85%"]),
         ("Weaknesses", ["Two customers are 38% of sales", "One plant in the south"]),
         ("Opportunities", ["Price rises of 3% accepted", "Add-on deals in two markets"]),
         ("Threats", ["Input costs up 14%", "Rival cut prices 8%"])]

    def grid(title, names=("Strengths", "Weaknesses", "Opportunities", "Threats")):
        return _norm({"archetype": "grid", "layout": "full", "title": title, "source": SRC,
                      "parts": [{"type": "text", "lead": a, "bullets": b} for a, (_n, b) in zip(names, q)]})
    kind, units, _ = LP.units_of(grid("SWOT of the target: strong margins, thin scale"))
    assert kind == "matrix" and [u["head"] for u in units] == [a for a, _ in q]
    assert LP.units_of(grid("The target is strong on margin and thin on scale"))[0] == "matrix"    # its parts say so
    assert LP.units_of(grid("Four reasons the target is attractive", ("Margin", "Customers", "Price", "Costs"))) is None


def test_sizes_are_enforced_before_any_layout_is_searched():
    two = _norm({"archetype": "agenda", "title": "Agenda", "sections": [{"title": "One", "detail": "a"}, {"title": "Two", "detail": "b"}]})
    nine = _norm({"archetype": "agenda", "title": "Agenda", "sections": [{"title": f"Item {i}", "detail": "x"} for i in range(9)]})
    assert LP.choose(two) is None and LP.choose(nine) is None


@pytest.mark.skipif(not kb.available(), reason="the bundled slide library is not present")
def test_swot_fits_a_library_matrix_in_four_cells():
    s = _norm({"archetype": "grid", "layout": "full", "title": "SWOT of the target: strong margins, thin scale", "source": SRC,
               "parts": [{"type": "text", "lead": a, "bullets": [b, c]} for a, b, c in
                         [("Strengths", "EBITDA margin of 21%", "Cash conversion above 85%"),
                          ("Weaknesses", "Two customers are 38% of sales", "One plant in the south"),
                          ("Opportunities", "Price rises of 3% accepted", "Add-on deals in two markets"),
                          ("Threats", "Input costs up 14%", "Rival cut prices 8%")]]})
    pick = LP.choose(s)
    assert pick is not None and pick["archetype"] == "library" and pick["fallback"]["title"] == s["title"]
    assert len(pick["slots"]) >= 4 and kb.item(pick["item"])["category"] == "matrix_framework"


# ---- hidden layouts a person reviewed ------------------------------------------------------------------------------

def test_reviewed_layouts_are_offered_and_listed_apart_from_the_gate_set():
    offered = json.loads((DATA / "layouts_offered.json").read_text())
    reviewed = set(LY.reviewed_ids())
    assert reviewed == {"612e4c", "333d0b", "5d47e7"} == set(offered["reviewed"])
    assert reviewed <= set(LY.offered_ids())
    assert not reviewed & set(offered["ids"])                       # the gate's own list stays the gate's
    assert len(LY.offered_ids()) == len(offered["ids"]) + 3
    assert all(any(x["id"] == i for x in LY.offered()) for i in reviewed)


def test_gate_script_keeps_the_reviewed_list():
    src = (ROOT.parent / "testkit" / "forge_layout_gate.py").read_text()
    assert "reviewed" in src


# ---- one icon family per deck --------------------------------------------------------------------------------------

def test_icon_set_named_by_the_user_wins():
    assert E.icon_set_for("a deck with phosphor icons", None, None) == "phosphor"
    assert E.icon_set_for("a deck", {"icon_set": "material"}, {"icon_set": "carbon"}) == "material"


def test_icon_set_carried_by_the_theme_is_kept():
    assert E.icon_set_for("a deck on the buyout", None, {"icon_set": "carbon"}) == "carbon"
    assert E.icon_set_for("a deck on the buyout", None, {"icon_set": "nonsense"}) is None


def test_asked_for_style_picks_one_set_of_that_style_and_unsure_stays_lucide():
    from engines.icons import SETS
    got = E.icon_set_for("a deck on the buyout and its financing risk, with filled icons", None, None)
    assert got in SETS and SETS[got]["kind"] == "filled"
    got = E.icon_set_for("a deck", {"icon_style": "duotone"}, None)
    assert got in SETS and SETS[got]["kind"] == "duotone"
    assert E.icon_set_for("a deck on the buyout and its financing risk", None, None) is None
    assert E.icon_set_for("a deck on the buyout", None, None) is None


def test_icon_choice_never_blocks_a_deck(monkeypatch):
    import engines.icons as IC
    monkeypatch.setattr(IC, "best_set", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    assert E.icon_set_for("a deck with solid icons", None, None) is None
