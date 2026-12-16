"""The sketch step (engines/forge/sketch.py): a slide is sketched (zones), its needs listed (structure, part count, an
icon noun per part) and every library searched for layouts that hold it, before the slide is drawn."""
from __future__ import annotations

from engines.forge import sketch as SK

PROCESS = {"archetype": "grid", "title": "A four-step playbook protects the revenue at risk",
           "parts": [{"type": "process", "steps": [
               {"title": "Target", "text": "Find the customers at risk"},
               {"title": "Offer", "text": "Bundle or second brand"},
               {"title": "Win back", "text": "Call customers who leave"},
               {"title": "Measure", "text": "Track churn every week"}]},
               {"type": "callout", "text": "Retention costs less than price matching", "bullets": ["$57M a year"]}]}


def test_sketch_lists_zones_needs_and_icons():
    p = SK.plan(PROCESS)
    assert p is not None
    assert [z["name"] for z in p["zones"]] == ["exhibit", "notes"]
    assert p["needs"]["kind"] == "process" and p["needs"]["count"] == 4
    assert len(p["needs"]["icons"]) == 4 and all(i["icon"] for i in p["needs"]["icons"])
    assert len({i["icon"] for i in p["needs"]["icons"]}) == 4            # never the same icon twice on a slide


def test_search_finds_layouts_that_hold_the_exhibit():
    p = SK.plan(PROCESS)
    assert p["found"], "the libraries hold four-step processes"
    assert all(c["kind"] in SK.LABEL_KINDS["process"] for c in p["found"])
    assert p["pick"] is None or p["pick"] in {c["item"] for c in p["found"] if c["fits"]}


def test_no_sketch_for_a_cover():
    assert SK.plan({"archetype": "cover", "title": "Deck"}) is None


def test_chart_is_drawn_by_the_engine():
    p = SK.plan({"archetype": "chart", "title": "Sales grew", "chart": {"type": "bar"}})
    assert p["needs"]["kind"] == "chart" and p["found"] == []


def test_heavy_layouts_score_below_plain_ones(monkeypatch):
    monkeypatch.setattr(SK, "plainness", lambda iid: 0.2 if iid.endswith("1") else 0.95)
    lab = {"kind": "process", "usable": True, "count": 4, "count_range": [3, 6],
           "shapes": [{"id": 10 + i, "role": r, "unit": i} for i in range(4) for r in ("label", "body")]}
    monkeypatch.setattr(SK, "_labels", lambda: {"a1": lab, "a2": lab})
    from engines.forge import kb
    monkeypatch.setattr(kb, "item", lambda i: {"id": i, "origin": "built-in"})
    from engines.forge import library_pick as LP
    monkeypatch.setattr(LP, "fit", lambda *a, **k: {"slots": {}})
    got = SK.search("process", [{"head": "a", "body": ""}] * 4, {}, (0, 0, 10, 5), True)
    assert [c["item"] for c in got] == ["a2"]                          # a filled background is never offered


def test_name_icons_one_call_fills_missing_nouns():
    slides = [{"archetype": "cover", "title": "x"}, PROCESS | {"parts": [dict(PROCESS["parts"][0], steps=[
        dict(s) for s in PROCESS["parts"][0]["steps"]]), PROCESS["parts"][1]]}]
    calls = []

    def ask(sy, us):
        calls.append(us)
        return {"icons": {"s2.0.0": "target", "s2.0.1": "gift", "s2.0.2": "phone", "s2.0.3": "gauge"}}
    assert SK.name_icons(slides, ask) == 4
    assert len(calls) == 1
    assert [s["icon"] for s in slides[1]["parts"][0]["steps"]] == ["target", "gift", "phone", "gauge"]
    assert SK.name_icons(slides, ask) == 0 and len(calls) == 1          # nothing missing: no call


def test_name_icons_never_breaks_a_deck():
    slides = [PROCESS | {"parts": [dict(PROCESS["parts"][0], steps=[dict(s) for s in PROCESS["parts"][0]["steps"]])]}]

    def boom(sy, us):
        raise RuntimeError("down")
    assert SK.name_icons(slides, boom) == 0


def test_ornament_and_wordless_layouts_are_not_offered():
    def lab(**k):
        base = {"kind": "process", "usable": True, "count": 4, "count_range": [4, 4],
                "shapes": [{"id": 10 + i, "role": r, "unit": i} for i in range(4) for r in ("label", "body")]}
        base.update(k)
        return base
    assert SK._score(lab(), "process", 4, True) is not None
    dots = lab(shapes=lab()["shapes"] + [{"id": 50 + j, "role": "decor"} for j in range(12)])
    assert SK._score(dots, "process", 4, True) is None                # a band of dots
    assert SK._score(lab(shapes=[{"id": 1, "role": "decor", "unit": i} for i in range(4)]), "process", 4, True) is None
    assert SK._score(lab(count=5, count_range=[3, 6]), "process", 4, True) is None   # exact count only


def test_guard_puts_the_library_back_when_native_is_no_fuller(monkeypatch):
    from engines.forge import library_pick as LP
    monkeypatch.setattr(LP, "CHOSEN", {4: "a", 7: "b", 9: "c"})

    def f(n, rule, msg):
        return {"slide": n, "rule": rule, "message": msg}
    lib = {"failures": [f(4, "P20", "Slide 4: 29% of the body is one empty block"),
                        f(7, "P20", "Slide 7: 49% of the body is one empty block"),
                        f(9, "P9", "Slide 9: 4 unconnected lines")]}
    assert LP.regressed(lib) == [4, 7, 9]
    native = {"failures": [f(4, "P20", "Slide 4: 54% of the body is one empty block"),
                           f(7, "P20", "Slide 7: 20% of the body is one empty block")]}
    assert LP.restore(native) == [4]                      # 7 is fuller natively, 9 had a real layout finding
    assert LP.hard_failed(lib, [4, 9]) == [9]
    monkeypatch.setenv("MH_LIBRARY_RESTORE", "0")
    assert LP.restore(native) == []


def test_a_layout_with_a_list_inside_each_part_is_not_offered():
    from engines.forge import sketch as SK
    shapes = [{"id": 2, "role": "title", "unit": None}]
    for u in range(2):
        shapes += [{"id": 10 + 10 * u + k, "role": "label", "unit": u} for k in range(4)]
        shapes += [{"id": 50 + u, "role": "body", "unit": u}]
    lab = {"kind": "comparison", "usable": True, "count": 2, "shapes": shapes}
    assert SK._score(lab, "text", 2, False) is None
    lab["shapes"] = [s for s in shapes if s["role"] != "label" or s["id"] % 10 == 0]
    assert SK._score(lab, "text", 2, False) is not None
