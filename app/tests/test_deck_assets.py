"""Deck library registry and adaptation (engines/forge/assets): signatures, ids, re-counting, parts and the switch."""
import os

import pytest

from engines.forge.assets import adapt as AD
from engines.forge.assets import ids as I
from engines.forge.assets import registry as RG
from engines.forge.assets import signature as SG

E = 914400


def _row(n, w=1.6, gap=0.4, y=1.0):
    rects, units = {}, []
    for i in range(n):
        x = 0.5 + i * (w + gap)
        rects[10 * i] = (int(x * E), int(y * E), int(w * E), int(0.8 * E))             # the card
        rects[10 * i + 1] = (int(x * E), int((y + 1) * E), int(w * E), int(0.5 * E))   # its words
        units.append([10 * i, 10 * i + 1])
    return rects, units


def test_signature_keeps_the_legacy_key_as_its_prefix():
    s = SG.make("process", 5, "medium", "plain", "nodata", "full", ["number"], "wide")
    assert s == "process|5|medium|plain|nodata|full|number|wide"
    assert SG.prefix(s) == "process|5|medium|plain|nodata|full"
    assert SG.parse(s)["count"] == 5
    assert SG.make("cycle", 4, "light", "plain", "nodata", "part", [], "square").split("|")[6] == "-"


def test_content_ids_are_stable_and_order_free():
    assert I.content_id(b"abc") == I.content_id(b"abc") != I.content_id(b"abd")
    assert I.canon_id({"a": 1, "b": [2, 3]}) == I.canon_id({"b": [2, 3], "a": 1})


def test_a_row_of_three_is_recounted_to_seven_inside_its_span():
    rects, units = _row(3)
    pl = AD.plan(rects, units, "row", 7)
    assert pl and len(pl["units"]) == 7
    xs = sorted(v[1] for v in pl["place"].values())
    span0 = min(r[0] for r in rects.values()), max(r[0] + r[2] for r in rects.values())
    assert all(span0[0] - 1 <= v[1] and v[1] + v[3] <= span0[1] + 1 for v in pl["place"].values())
    assert len(set(xs)) >= 7
    clones = [k for k in pl["place"] if k >= AD.CLONE_BASE]
    assert clones and all(k % AD.CLONE_BASE in rects for k in clones)


def test_a_row_of_five_is_cut_to_two_keeping_first_and_last():
    rects, units = _row(5)
    pl = AD.plan(rects, units, "row", 2)
    assert pl and len(pl["units"]) == 2
    kept = {v[0] for v in pl["place"].values()}
    assert 0 in kept and 40 in kept and 20 not in kept


def test_a_part_keeps_only_its_shapes():
    rects, units = _row(4)
    pl = AD.plan(rects, units, "", None, None, keep=[0, 1, 10, 11])
    assert pl and {v[0] for v in pl["place"].values()} == {0, 1, 10, 11}


def test_a_wide_layout_is_respaced_for_a_square_box():
    rects, units = _row(4)
    pl = AD.plan(rects, units, "row", None, box_aspect=1.0)
    assert pl is not None


def test_capacity_grows_with_the_box_and_shrinks_with_the_type():
    small = RG.capacity(2.0, 0.5, 14)[0]
    assert RG.capacity(4.0, 1.0, 14)[0] > small > RG.capacity(2.0, 0.5, 24)[0] >= 0


def test_a_label_strip_is_not_a_part():
    els = [{"k": i, "r": (int((0.5 + i) * E), int(5 * E), int(0.4 * E), int(0.2 * E)), "text": True} for i in range(6)]
    els += [{"k": 99, "r": (int(0.5 * E), int(1 * E), int(6 * E), int(3.8 * E)), "text": False}]
    by_k = {i: {"w": int(0.4 * E), "h": int(0.2 * E), "lines": 1} for i in range(6)}
    bb = (int(0.5 * E), int(1 * E), int(6 * E), int(4.2 * E))
    assert not RG._sane_part(els[:6], els, bb, by_k)


def test_a_wheel_of_labels_is_one_series():
    import math
    slots = []
    for i in range(6):
        a = 2 * math.pi * i / 6
        slots.append({"k": i, "x": int((5 + 2 * math.sin(a)) * E), "y": int((3 - 2 * math.cos(a)) * E),
                      "w": int(0.8 * E), "h": int(0.3 * E), "size": 12, "lines": 1, "text": f"Segment {i}"})
    fam = RG._ring_family(slots)
    assert fam and len(fam[0]["members"]) == 6 and fam[0]["members"][0]["k"] == 0


def test_the_registry_switch_turns_the_picker_path_off(monkeypatch):
    from engines.forge import library_pick as LP
    monkeypatch.setenv("MH_ASSET_REGISTRY", "0")
    assert not LP._registry_on()
    assert not RG.on()


@pytest.mark.skipif(not RG.on(), reason="no slide library installed")
def test_lookup_is_fast_and_answers_in_order(tmp_path, monkeypatch):
    if not RG.db_path().exists():
        pytest.skip("registry not built")
    got = RG.lookup("process|4|medium|plain|nodata|full|-|wide", limit=10)
    assert all(a["step"] <= b["step"] for a, b in zip(got, got[1:]))
    b = RG.bench(200)
    assert b["p95_ms"] < 50
