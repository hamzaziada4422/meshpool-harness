"""The test decks of the swarm run (docs/plan/swarm/brief.md, 8.3): the 20 open briefs in fixtures/swarm_briefs are
complete, valid, consistent and render; testkit/forge_kb_eval.py renders any folder of briefs, on the template a brief
names; the briefs kept for the judges are in the repository only as a locked file that does not show their names."""
import copy
import json
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "testkit"), str(ROOT / "testkit" / "masters")]
import brief_check as BC  # noqa: E402

FIX = Path(__file__).parent / "fixtures"
SWARM = FIX / "swarm_briefs"
DIRS = sorted(d for d in SWARM.iterdir() if d.is_dir())
OLD = sorted(d for s in ("forge_kb_briefs", "deck_library_briefs") for d in (FIX / s).iterdir() if d.is_dir())
TEMPLATES = {"northwind", "obsidian", "corvo", "halden", "bergmann", "petrel"}
name = lambda d: d.name   # noqa: E731


def _meta(d):
    return json.loads((d / "meta.json").read_text(encoding="utf-8"))


# --- the set -------------------------------------------------------------------------------------------------------
def test_twenty_open_briefs_cover_every_kind():
    sp = json.loads((SWARM / "split.json").read_text())
    assert sorted(sp["dev"] + sp["test"]) == [d.name for d in DIRS] and len(DIRS) == 20
    kinds = [_meta(d)["kind"] for d in DIRS]
    asked = {"not_business": 8, "finance": 6, "arabic": 5, "client_template": 4, "single_slide": 5}      # of all 28
    assert set(kinds) == set(asked) and all(3 <= kinds.count(k) <= n for k, n in asked.items())
    assert {"dcf_summary", "ic_paper", "credit_memo"} <= {d.name.split("_", 1)[1] for d in DIRS}


@pytest.mark.parametrize("d", DIRS, ids=name)
def test_brief_says_what_it_is(d):
    m, b = _meta(d), (d / "brief.md").read_text(encoding="utf-8")
    assert b.count("\nF1:") == 1 and "\nAudience: " in b and "\nDecision: " in b
    assert len(m["storyline"]) == m["slides_wanted"]
    if m["kind"] == "client_template":
        assert m["template"] in TEMPLATES
    if m["kind"] == "single_slide":
        assert m["slides_wanted"] == 1


# --- every brief is valid, consistent and renders -------------------------------------------------------------------
@pytest.mark.parametrize("d", DIRS, ids=name)
def test_slides_follow_the_schema_and_every_number_agrees(d):
    assert BC.problems(d) == []


@pytest.mark.parametrize("d", DIRS, ids=name)
def test_brief_renders(d, tmp_path):
    from engines.forge import brand as B
    from engines.forge.common import is_rtl
    from engines.forge.render import render
    m, slides = _meta(d), json.loads((d / "slides.json").read_text(encoding="utf-8"))
    if m["slides_wanted"] > 1:
        assert slides[0]["archetype"] == "cover" and slides[-1]["archetype"] in ("closing", "next_steps")
    if m.get("language") == "ar":
        assert all(is_rtl(s["title"]) for s in slides)
    kw = {}
    if m.get("template"):
        import make_client_templates as MT
        kw = B.render_kwargs(B.learn([str(MT.make(m["template"], tmp_path))], folder=str(tmp_path / "look")))
    r = render(slides, str(tmp_path / "deck.pptx"), carry=False, density="balanced", fix_labels=False, **kw)
    assert r["errors"] == []


@pytest.mark.parametrize("d", OLD, ids=name)
def test_the_schema_describes_the_slides_the_engine_draws(d):
    """The schema is the measure for the new briefs, so it has to accept the 32 decks the engine has drawn for weeks."""
    from jsonschema import Draft202012Validator
    v = Draft202012Validator(json.loads(BC.SCHEMA.read_text()))
    bad = {f"{'/'.join(str(p) for p in e.absolute_path if not isinstance(p, int)) or 'slide'}: {e.message[-90:]}"
           for s in json.loads((d / "slides.json").read_text()) for e in v.iter_errors(s)}
    assert sorted(bad) == []


# --- the checker finds planted faults -------------------------------------------------------------------------------
GOOD = [{"id": "s1", "node": "n1", "archetype": "waterfall_bridge", "title": "Profit rose 12.9% to $14.0M",
         "title_prov": ["F1"], "chart": {"kind": "waterfall", "categories": ["2025", "Prices", "Volume", "2026"],
                                         "series": [{"name": "Profit", "values": [12.4, 2.5, -0.9, 14.0], "prov": ["F1", "F2"]}],
                                         "unit": "$M", "decimals": 1},
         "bullets": [{"text": "The rise is $1.6M", "prov": ["F1"]}], "source": {"text": "Accounts, 2026", "prov": ["F1"]}}]


def _brief(tmp_path, slides=GOOD, csv="cause,usd_m\nPrices,2.5\nVolume,-0.9\n", derived=None, facts=None):
    tmp_path.mkdir(exist_ok=True)
    (tmp_path / "brief.md").write_text("# Brief\n\nAudience: owners.\n\n## Facts\n\n" + (facts or
                                       "F1: Profit went from $12.4M in 2025 to $14.0M in 2026.\nF2: Prices +2.5, volume -0.9.\n"))
    (tmp_path / "meta.json").write_text(json.dumps({"slides_wanted": 1, "has_data": True, "derived": derived or {
        "12.9%": "(14.0 / 12.4 - 1) * 100", "1.6": "14.0 - 12.4"}}))
    (tmp_path / "slides.json").write_text(json.dumps(slides))
    (tmp_path / "data.csv").write_text(csv)
    return BC.problems(tmp_path)


def test_a_matrix_axis_keeps_the_names_of_its_ends():
    """An Arabic risk map read "High" and "Low": the names given for the ends were dropped before drawing."""
    from engines.forge.shape import settle
    ends = {"label": "Ease", "low": "Hard", "high": "Easy"}
    assert settle({"x_axis": ends, "y_axis": "Impact"}) == {"x_axis": ends, "y_axis": "Impact"}
    assert settle({"x_axis": {"title": "Ease"}, "y_axis": ["Impact"]}) == {"x_axis": "Ease", "y_axis": "Impact"}


def test_a_consistent_brief_has_no_problems(tmp_path):
    assert _brief(tmp_path) == []


def test_each_planted_fault_is_found(tmp_path):
    def edited(path, value):
        s = copy.deepcopy(GOOD)
        o = s[0]
        for k in path[:-1]:
            o = o[k]
        o[path[-1]] = value
        return s
    wrong_chart = edited(("chart", "series", 0, "values", 1), 2.6)
    cases = {
        "number": (dict(slides=edited(("bullets", 0, "text"), "The rise is $1.7M")), "1.7 is not in F1"),
        "chart value": (dict(slides=wrong_chart), "2.6 is not in F1, F2"),
        "bridge": (dict(slides=wrong_chart), "adds up to 14.1, not 14"),
        "wrong fact cited": (dict(slides=edited(("chart", "series", 0, "prov"), ["F2"])), "12.4 is not in F2"),
        "no such fact": (dict(slides=edited(("title_prov",), ["F9"])), "cites F9"),
        "percent of a plain number": (dict(slides=edited(("bullets", 0, "text"), "Volume fell 0.9%")), "0.9% is not in"),
        "csv only": (dict(csv="cause,usd_m\nPrices,2.5\nWaste,0.7\n"), "0.7 is on no slide"),
        "bad sum": (dict(derived={"12.9%": "(14.0 / 12.0 - 1) * 100", "1.6": "14.0 - 12.4"}), "derived 12.9%"),
        "schema": (dict(slides=edited(("colour",), "red")), "'colour' was unexpected"),
        "count": (dict(slides=GOOD + [dict(GOOD[0], id="s2")]), "2 slides, the brief asks for 1"),
    }
    for k, (kw, words) in cases.items():
        got = _brief(tmp_path / k.replace(" ", "_"), **kw)
        assert any(words in p for p in got), (k, got)


def test_arabic_digits_shares_and_totals_are_read():
    assert BC.numbers("بنسبة ٩٫٩٪ في 2026 و15 متجرا، Q3") == [("9.9", True), ("2026", False), ("15", False)]
    pct = {"kind": "pct_stacked_column", "unit": "%", "series": [{"values": [60, 50]}, {"values": [40, 45]}]}
    assert BC.sums({"chart": pct}) == ["the shares add up to 95%"]
    rows = [["A", "$1,200", "40%"], ["B", "$1,700", "60%"], ["Total", "$3,000", "100%"]]
    assert BC.sums({"table": {"columns": ["", "Cost", "Share"], "rows": rows}}) == ["column 'Cost' adds up to 2900, not 3000"]


# --- the render kit takes any folder of briefs ----------------------------------------------------------------------
def _eval(monkeypatch, tmp_path, *args):
    import forge_kb_eval as E
    seen = []
    monkeypatch.setattr(E, "run_one", lambda d, *a, **k: seen.append(d.name) or {
        "id": d.name, "passed": 0, "failed": [], "failures_by_rule": {}, "p20_empty_share_max": None, "overflow_failures": 0,
        "placeholders": [], "ooxml_clean": True})
    monkeypatch.setattr(sys, "argv", ["forge_kb_eval.py", str(tmp_path), *args])
    try:
        E.main()
    except SystemExit as e:
        pytest.fail(f"forge_kb_eval.py {' '.join(args)} stopped with {e.code}")
    return seen


def test_the_kit_still_renders_the_first_set_by_default(monkeypatch, tmp_path):
    assert len(_eval(monkeypatch, tmp_path)) == 8


@pytest.mark.parametrize("folder,n", [("forge_kb_briefs", 12), ("deck_library_briefs", 20), ("swarm_briefs", 20)])
def test_the_kit_renders_each_fixture_folder(monkeypatch, tmp_path, folder, n):
    seen = _eval(monkeypatch, tmp_path, "--fixtures", folder, "--split", "all")
    assert sorted(seen) == sorted(d.name for d in (FIX / folder).iterdir() if d.is_dir()) and len(seen) == n


def test_the_kit_renders_a_folder_outside_the_repository(monkeypatch, tmp_path):
    for n in ("21_one", "22_two"):                              # the judges' briefs: a plain folder with no split.json
        (tmp_path / "kept" / n).mkdir(parents=True)
    assert _eval(monkeypatch, tmp_path, "--fixtures", str(tmp_path / "kept"), "--split", "all") == ["21_one", "22_two"]


def test_the_kit_draws_a_client_brief_on_the_template_it_names(monkeypatch, tmp_path):
    import forge_kb_eval as E
    from engines.forge import render as R
    d = tmp_path / "14_client"
    d.mkdir()
    (d / "brief.md").write_text("Format: 1 slide.\nF1: none\n")
    (d / "meta.json").write_text(json.dumps({"template": "northwind"}))
    (d / "slides.json").write_text(json.dumps([{"id": "s1", "node": "n1", "archetype": "cover", "title": "Six depots"}]))
    got = {}

    class Drawn(Exception):
        pass

    def fake(slides, out, *a, **k):
        got.update(k)
        raise Drawn
    monkeypatch.setattr(R, "render", fake)
    with pytest.raises(Drawn):
        E.run_one(d, tmp_path / "out", None, False)
    assert got.get("template") and Path(got["template"]).exists() and got["brand"]["client_frame"]


# --- the judges' briefs ---------------------------------------------------------------------------------------------
def test_the_kept_briefs_are_locked_and_unnamed():
    """A zip shows the names of its files without the password, so the briefs go in one inner file."""
    z = ROOT / "docs" / "plan" / "swarm" / "secret.zip"
    assert z.exists(), "docs/plan/swarm/secret.zip is missing"
    with zipfile.ZipFile(z) as f:
        inside = f.infolist()
    assert len(inside) == 1 and inside[0].flag_bits & 1, "one file, with a password"
    assert not any(c.isdigit() for c in inside[0].filename) and inside[0].filename.endswith(".zip")
