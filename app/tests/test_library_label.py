"""L3: rule labels, the golden set and the vision step's budget and cache (testkit/library_label.py)."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _mod():
    spec = importlib.util.spec_from_file_location("library_label", ROOT / "testkit" / "library_label.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _f(**kw):
    base = {"readable": True, "presets": {}, "area_pct": 40.0, "aspect": 2.0, "text_sample": "", "units": 0,
            "orient": "", "slots": 0, "sizes": [], "pictures": 0, "numbered": False, "series": []}
    base.update(kw)
    return base


def test_a_row_of_chevrons_in_shapes_is_a_process():
    m = _mod()
    lab = m.rule_label("shape_basic", _f(units=4, orient="row", slots=4, presets={"chevron": 4}), 0.8, 0.5)
    assert lab["category"] == "process_flow" and lab["usable"] and lab["quality"] == 5 and lab["certain"]
    assert "process" in lab["desc"] and len(lab["desc"].split()) <= 12


def test_stacked_trapezoids_are_a_pyramid_or_funnel_and_charts_are_never_retagged():
    m = _mod()
    up = m.rule_label("other", _f(units=4, orient="col", slots=4, presets={"trapezoid": 4}, widening=True), 0, 1)
    down = m.rule_label("other", _f(units=4, orient="col", slots=4, presets={"trapezoid": 4}, narrowing=True), 0, 1)
    assert up["category"] == down["category"] == "pyramid_funnel"
    assert "pyramid" in up["desc"] and "funnel" in down["desc"]
    assert m.rule_label("chart", _f(units=4, orient="grid", slots=4), 0, 1)["category"] == "chart"


def test_pictures_or_no_text_make_an_item_unusable_and_unsure_items_keep_their_category():
    m = _mod()
    pic = m.rule_label("text_layout", _f(units=3, orient="row", slots=3, pictures=1), 1, 0)
    assert not pic["usable"] and pic["quality"] <= 2
    unread = m.rule_label("other", _f(readable=False), 1, 0)
    assert not unread["usable"] and unread["quality"] == 1
    unsure = m.rule_label("other", _f(units=3, orient="row", slots=3, presets={"ellipse": 3}), 1, 0)
    assert unsure["category"] == "other" and not unsure["certain"] and unsure["quality"] >= 3


def test_golden_keeps_the_best_per_structure_without_near_duplicates():
    m = _mod()
    rows = [{"id": "a", "category": "process_flow", "subcategory": "row4", "quality": 5, "usable": True,
             "score": 0.9, "hash": "h1:1:1"},
            {"id": "b", "category": "process_flow", "subcategory": "row4", "quality": 4, "usable": True,
             "score": 0.95, "hash": "h2:1:1"},
            {"id": "c", "category": "cycle", "subcategory": "row4", "quality": 5, "usable": True, "score": 0.5,
             "hash": "h1:2:2"},
            {"id": "d", "category": "cycle", "subcategory": "row3", "quality": 3, "usable": True, "score": 1.0,
             "hash": "h3:1:1"}]
    assert m.golden(rows) == [("a", 1)]                    # c repeats a's structure hash; d is below quality 4


def test_vision_stops_over_budget_and_a_rerun_makes_no_call(tmp_path, monkeypatch, capsys):
    m = _mod()
    (tmp_path / "library").mkdir()
    todo = [{"id": f"i{k}", "file": f"f{k}.pptx", "content": f"h{k}"} for k in range(20)]
    (tmp_path / "library" / "vision-spend.json").write_text(json.dumps({"usd": 4.995, "calls": 0}))
    monkeypatch.setenv("MH_VISION_API_KEY", "test-key")
    calls = []
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: calls.append(a))
    assert m.vision(tmp_path, todo, dry=False) == {} and calls == []
    assert "stopped before any call" in capsys.readouterr().out
    cache = {f"h{k}": {"category": "cycle", "desc": "a loop", "quality": 4, "usable": True} for k in range(20)}
    (tmp_path / "library" / "vision-cache.json").write_text(json.dumps(cache))
    got = m.vision(tmp_path, todo, dry=False)
    assert len(got) == 20 and calls == []
    assert "0 sheets to send" in capsys.readouterr().out


def test_layout_notes_for_a_library_stay_in_it_and_search_reads_them(tmp_path, monkeypatch):
    from engines.forge import kb, vault
    m = _mod()
    lib = tmp_path / "lib"
    (lib / "library").mkdir(parents=True)
    rec = m.layout_note({"id": "x1", "category": "process_flow", "desc": "4-part process steps side by side"},
                        _f(units=4, orient="row", slots=4))
    monkeypatch.setattr(kb, "item", lambda iid: {"category": "process_flow"})
    monkeypatch.setattr(kb, "similar", lambda iid, k=5: [])
    assert vault.build_private(root=lib, records=[rec]) == 1
    notes = list((lib / "vault" / "items").glob("*.md"))
    assert len(notes) == 1 and "process" in notes[0].read_text()
    monkeypatch.setattr(kb, "root", lambda: None)
    monkeypatch.setattr(kb, "builtin_root", lambda: lib)
    hits = vault.search("four step process", private=True)
    assert any(h["vault"] == "private" for h in hits)
