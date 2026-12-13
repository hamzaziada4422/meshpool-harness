"""Hand labels win over detection in the slide asset registry: the loader, brand ids, and labelled analysis."""
import json

import pytest

from engines.forge.assets import registry as RG

CYCLE = "ing_shapes_diagrams_s103"
PROCESS = "ing_01_thinkcell_template_processes_flow_charts_phas_s003"
TEXT = "ing_01_thinkcell_template_team_introductions_contact_s001"


def _unit(i, label_id, deco_id, body_id, deco2_id):
    return [{"id": label_id, "role": "label", "unit": i}, {"id": deco_id, "role": "decor", "unit": i},
            {"id": body_id, "role": "body", "unit": i}, {"id": deco2_id, "role": "decor", "unit": i}]


LABELS = [
    {"id": CYCLE, "kind": "cycle", "count": 3, "count_range": [3, 5], "layout": "radial", "numbered": True,
     "icons": False, "usable": True, "why_not": "",
     "units": [[126, 125, 128, 127], [122, 121, 124, 123], [118, 117, 120, 119]],
     "shapes": [{"id": 2, "role": "title"}, {"id": 7, "role": "footer"}, {"id": 108, "role": "decor"},
                {"id": 111, "role": "brand"}, {"id": 114, "role": "decor"}]
     + _unit(0, 126, 125, 128, 127) + _unit(1, 122, 121, 124, 123) + _unit(2, 118, 117, 120, 119)},
    {"id": PROCESS, "kind": "process", "count": 4, "count_range": [2, 6], "layout": "horizontal", "numbered": False,
     "icons": False, "usable": False, "why_not": "marked unusable for the test", "units": [], "shapes": []},
    {"id": TEXT, "kind": "text", "count": 4, "count_range": [2, 4], "layout": "horizontal", "numbered": False,
     "icons": False, "usable": True, "why_not": "", "units": [[18, 20], [17, 21], [16, 22], [15, 23]],
     "shapes": [{"id": 5, "role": "title"}]
     + [x for i, (p, b) in enumerate([(18, 20), (17, 21), (16, 22), (15, 23)])
        for x in ({"id": p, "role": "picture", "unit": i}, {"id": b, "role": "body", "unit": i})]},
]


@pytest.fixture
def labels_file(tmp_path, monkeypatch):
    p = tmp_path / "library_labels.jsonl"
    p.write_text("\n".join([json.dumps(x) for x in LABELS] + ["not json", json.dumps({"id": 5}),
                                                               json.dumps({"id": "x", "count": -1})]) + "\n")
    monkeypatch.setenv("MH_ASSET_LABELS", str(p))
    monkeypatch.setattr(RG.kb, "cache_dir", lambda: tmp_path / "cache")
    monkeypatch.setattr(RG, "BUNDLED_LABELS", tmp_path / "no_bundled_labels.jsonl")
    return p


def test_labels_load_with_bad_lines_skipped_and_counted(labels_file):
    st = RG.label_stats()
    assert st["items"] == 3 and st["bad_lines"] == 3
    assert RG.labelled(CYCLE) and RG.labelled(TEXT) and not RG.labelled("no_such_item")
    assert len(RG.label_sha()) == 64


def test_the_env_file_wins_over_the_cache_file(labels_file, tmp_path):
    cache = tmp_path / "cache" / "labels"
    cache.mkdir(parents=True)
    other = dict(LABELS[0], count=9, count_range=[9, 9])
    (cache / "library_labels.jsonl").write_text(json.dumps(other) + "\n" + json.dumps(dict(other, id="only_cache")))
    assert RG.label_of(CYCLE)["count"] == 3                # the env file is read first and wins the item
    assert RG.labelled("only_cache")                       # the cache file still adds its own items
    sha = RG.label_sha()
    (cache / "library_labels.jsonl").write_text(json.dumps(dict(other, id="changed")) + "\n")
    assert RG.label_sha() != sha                           # a new labels file changes the build key


def test_brand_ids_come_from_the_labels_only(labels_file):
    assert RG.brand_ids(CYCLE) == {111}
    assert RG.brand_ids(TEXT) == set() and RG.brand_ids("no_such_item") == set()


def _meta(item):
    rows = {r["id"]: r for r in RG._library_rows()}
    if item not in rows:
        pytest.skip(f"{item} is not in the installed library")
    return rows[item]


@pytest.mark.skipif(not RG.on(), reason="no slide library installed")
def test_labels_override_detected_count_roles_and_units(labels_file):
    a = RG.analyse(TEXT, _meta(TEXT))
    assert a["labelled"] and a["job"] == "text" and a["count"] == 4    # detection read eight members here
    assert (a["ops"]["recount_min"], a["ops"]["recount_max"], a["ops"]["recount_kind"]) == (2, 4, "row")
    assert len(a["units"]) == 4 and all(len(u) == 2 for u in a["units"])
    roles = sorted(x["role"] for x in a["anchors"])
    assert roles == ["body"] * 4 + ["picture"] * 4
    assert sorted(x["ord"] for x in a["anchors"] if x["role"] == "body") == [0, 1, 2, 3]


@pytest.mark.skipif(not RG.on(), reason="no slide library installed")
def test_brand_shapes_are_left_out_and_structure_is_not_a_slot(labels_file):
    a = RG.analyse(CYCLE, _meta(CYCLE))
    ex = RG._elements(CYCLE)
    assert 111 not in ex["ids"]                              # the brand mark is dropped before any slot is numbered
    assert a["count"] == 3 and a["ops"]["recount_kind"] == "ring" and a["ops"]["recount_max"] == 5
    by_role = {x["anchor_id"]: x["role"] for x in a["anchors"]}
    assert by_role[str(ex["ids"][126])] == "label" and by_role[str(ex["ids"][128])] == "body"
    assert str(ex["ids"][125]) not in by_role                # decor holds no slot


@pytest.mark.skipif(not RG.on(), reason="no slide library installed")
def test_an_unusable_item_is_not_filed(labels_file, tmp_path, monkeypatch):
    monkeypatch.setattr(RG, "root", lambda: tmp_path / "registry")
    con = RG.connect(write=True)
    try:
        for i, item in enumerate((PROCESS, TEXT)):
            RG._file_item(con, f"cid{i}", item, _meta(item), None, None)
        filed = {r[0] for r in con.execute("SELECT item FROM assets")}
        sigs = [r[0] for r in con.execute("SELECT signature FROM assets WHERE item = ? AND level != 'unit'", (TEXT,))]
    finally:
        con.close()
    assert PROCESS not in filed and TEXT in filed
    assert any(s.startswith("text|4|") for s in sigs)
