"""0.0.52: a page of the slide library may replace a slide only when it holds every word of it. A four-step plan came out
as a row of four arrows: its dates, figures, points and takeaway were gone and nothing said so."""
import copy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from engines.forge import library_pick as LP  # noqa: E402
from test_composition_variety_0043 import PROCESS, STEPS  # noqa: E402


def _prefer(monkeypatch, page):
    monkeypatch.setenv("MH_LIBRARY_CHECK", "0")            # the drawing contest is another test's: here only the words
    monkeypatch.setattr(LP, "on", lambda: True)
    monkeypatch.setattr(LP, "_off_sketch", lambda s, iid: False)
    monkeypatch.setattr(LP, "choose", lambda s, used: copy.deepcopy(page) if page["item"] not in used else None)
    return LP.prefer([copy.deepcopy(PROCESS)])[0]


def _page(units, **more):
    return {"archetype": "library", "item": "row_of_arrows", "title": PROCESS["title"], "units": units, **more}


def test_a_page_with_only_the_step_names_is_not_used(monkeypatch):
    got = _prefer(monkeypatch, _page([{"head": s["title"]} for s in STEPS]))
    assert got["archetype"] == "grid" and got["parts"][0]["steps"][0]["when"] == "Q1 2027"
    assert any("leaves out words" in " ".join(m[2]) for m in LP.LAST)


def test_a_page_that_loses_one_figure_is_not_used(monkeypatch):
    units = [{"head": s["title"], "value": s["figure"]["value"], "body": f"{s['when']} {s['figure']['label']} "
              + " ".join(s["bullets"])} for s in STEPS]
    whole = _page(units, takeaway=PROCESS["takeaway"])
    assert LP.drops(PROCESS, whole) == []
    assert _prefer(monkeypatch, whole)["archetype"] == "library"
    units[2]["body"] = units[2]["body"].replace("Q3 ", "")
    assert _prefer(monkeypatch, _page(units, takeaway=PROCESS["takeaway"]))["archetype"] == "grid"


def test_how_a_slide_is_drawn_is_not_counted_as_words():
    s = {"archetype": "process", "title": "Two steps", "layout": "full", "source": {"text": "Accounts 2025"},
         "notes": "say this aloud 99", "steps": [{"title": "Plan", "icon": "search"}, {"title": "Do", "icon": "tag"}]}
    assert LP.drops(s, {"title": "Two steps", "units": [{"head": "Plan"}, {"head": "Do"}]}) == []
