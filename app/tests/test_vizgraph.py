"""The visualization graph and selector (engines/forge/vizgraph.py): the graph builds from code and data, the data-shape
gates agree with chartforms.kind_problems, the selector keeps a deck varied (rhythm rules) and respects a strict
company template, every choice has two ranked alternatives, and what happens to a slide teaches the graph."""
from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "app"))

from engines.forge import chartforms as CF  # noqa: E402
from engines.forge import vizgraph as VG  # noqa: E402

MASTER = ROOT / "testkit" / "masters" / "hrc_master.potx"


@pytest.fixture(autouse=True)
def _db(tmp_path, monkeypatch):
    monkeypatch.setenv("FORGE_VIZGRAPH_DB", str(tmp_path / "vizgraph.sqlite"))


def _facts(n=12):
    return [{"id": f"F{i}", "text": f"Revenue 20{15 + i % 8} was ${100 + i * 7}M, up {5 + i}% on target"} for i in range(1, n + 1)]


def _plan(titles, arch="column_trend", sections=3):
    out = [{"node": "1", "title": "Cover", "archetype": "cover"}, {"node": "2", "title": "Summary", "archetype": "executive_summary"}]
    for i, t in enumerate(titles):
        out.append({"node": f"3.{i}", "title": t, "archetype": arch, "evidence": [f"F{(i % 12) + 1}"],
                    "section_no": str(1 + i * sections // max(1, len(titles)))})
    out.append({"node": "9", "title": "Next", "archetype": "closing"})
    return out


GROWTH = ["Revenue grew 12% a year"] * 9


# ------------------------------------------------------------------------------------------------ the graph
def test_graph_builds_and_every_edge_is_tagged():
    g = VG.build_graph()
    types = {n["type"] for n in g["nodes"].values()}
    assert {"intent", "form", "kind", "annotation", "layout", "shape", "constraint"} <= types
    assert {e["type"] for e in g["edges"]} >= {"fits", "needs", "realised_by", "pairs_with", "conflicts", "allowed_by", "instance_of"}
    for e in g["edges"]:
        assert e["tag"] in ("read", "inferred")
        assert 0 < e["conf"] <= 1
        assert e["s"] in g["nodes"] and e["t"] in g["nodes"]
    kinds = {n["label"] for n in g["nodes"].values() if n["type"] == "kind"}
    assert set(CF.CHART_KINDS) <= kinds and {"range", "stats"} <= kinds


def test_shipped_prior_is_current():
    assert json.loads(VG.DATA.read_text()) == json.loads(json.dumps(VG.build_graph(), sort_keys=True))
    out = subprocess.run([sys.executable, str(ROOT / "testkit" / "forge_vizgraph_build.py"), "--check"], capture_output=True, text=True)
    assert out.returncode == 0, out.stdout


def test_layout_nodes_come_from_the_offered_layouts():
    from engines.forge import layouts as LY
    g = VG.graph()
    ids = {n[7:] for n in g["nodes"] if n.startswith("layout:") and not n.startswith("layout:layout")}
    assert ids and ids <= set(LY.offered_ids())
    assert any(e["type"] == "instance_of" and e["tag"] == "read" for e in g["edges"])


# ------------------------------------------------------------------------------------------------ gates
@pytest.mark.parametrize("kind", CF.CHART_KINDS)
def test_gate_agrees_with_kind_problems(kind):
    for kw in (dict(n_cat=4, n_series=1), dict(n_cat=8, n_series=2), dict(n_cat=2, n_series=1, signed=True)):
        shape = dict(kw, xy=True)
        probe = VG._probe_chart(kind, ncat=kw["n_cat"], nser=kw["n_series"], signed=bool(kw.get("signed")),
                                points=4 if kind in ("scatter", "bubble") else 0)
        if kind == "tornado":
            probe = VG._probe_chart(kind, ncat=kw["n_cat"], nser=2)
        if kind == "marimekko":
            probe = VG._probe_chart(kind, ncat=kw["n_cat"], nser=max(2, kw["n_series"]))
        if CF.kind_problems(probe):
            assert VG.gate_problems(kind, shape), f"{kind} {kw}: code rejects it, the gate lets it through"


def test_hard_gates():
    assert VG.gate_problems("pie", {"n_cat": 9, "n_series": 1})                  # too many slices
    assert VG.gate_problems("pct_stacked_column", {"n_cat": 4, "n_series": 1})   # needs two series
    assert VG.gate_problems("stacked_column", {"n_cat": 4, "n_series": 2, "signed": True})
    assert VG.gate_problems("scatter", {"n_cat": 5, "n_series": 1, "xy": False})
    assert not VG.gate_problems("column", {"n_cat": 5, "n_series": 1})
    assert not VG.gate_problems("waterfall", {"n_cat": 5, "n_series": 1, "signed": True})
    assert not VG.gate_problems("column", {})                                    # unknown shape blocks nothing


def test_candidates_never_include_a_gated_kind():
    cons = VG.constraints_for(None, False, "")
    for cs in (VG.candidates("part_whole", {"n_cat": 9, "n_series": 1}, cons),):
        assert all(c["kind"] not in ("pie", "doughnut") for c in cs)
    cs = VG.candidates("part_whole", {"n_cat": 4, "n_series": 1, "signed": True}, cons)
    assert all(not (c["kind"] or "").startswith(("pct_stacked", "stacked", "pie", "doughnut")) for c in cs)


# ------------------------------------------------------------------------------------------------ intent
@pytest.mark.parametrize("title,intent", [
    ("Marlow grew revenue 9.7% a year", "growth"),
    ("Two adjustments reduce reported EBITDA, bridge to adjusted", "bridge"),
    ("Three methods put value between $215M and $255M, a football field", "valuation_range"),
    ("The seller's price sits above every peer multiple", "multiples"),
    ("Five risks ranked by likelihood and impact", "risk"),
    ("A 100-day roadmap in three phases", "plan"),
    ("Weigh options against the criteria", "options")])
def test_intent_from_the_message(title, intent):
    assert VG.intent_of({"title": title, "archetype": "grid"})[0] == intent


def test_storyline_intent_wins_when_valid():
    assert VG.intent_of({"title": "Revenue grew", "intent": "ranking"}) == ("ranking", "storyline")
    assert VG.intent_of({"title": "Revenue grew", "intent": "nonsense"})[0] == "growth"


# ------------------------------------------------------------------------------------------------ the selector
def _assign(plan, **kw):
    VG.assign(plan, _facts(), kw.pop("cons", None) or VG.constraints_for(None, False, ""), "", stats={}, **kw)
    return plan


def test_selector_rhythm_on_a_deck_that_all_says_growth():
    plan = _assign(_plan(GROWTH + ["Net revenue rose 8% a year"] * 2))
    body = [p for p in plan if p["archetype"] not in VG.FIXED_PATTERN]
    pats = [p["_viz"]["pattern"] for p in plan]
    assert all(a != b for a, b in zip(pats, pats[1:])), pats                          # neighbours never share a composition
    cap = max(2, int(VG.SHARE_CAP * len(plan) + 0.5))
    assert max(Counter(p["_viz"]["pattern"] for p in body).values()) <= cap
    dense = [p["_viz"].get("pattern") for p in plan]
    runs = 0
    for p in plan:
        runs = runs + 1 if p["_viz"]["pattern"] and VG.idx().forms.get(p["_viz"]["form"] or "", {}).get("dens") == "dense" else 0
        assert runs <= 2
    assert len({p["_viz"]["kind"] for p in body if p["_viz"]["kind"]}) >= 2, "one chart kind on every page"
    assert dense


def test_hero_page_opens_a_section():
    plan = _assign(_plan(["Revenue grew 12% a year", "Margins rose 3 points", "Costs fell", "Share gained", "Cash conversion rose",
                          "Growth outpaced peers"], sections=3))
    starts = [p for i, p in enumerate(plan) if i > 2 and p.get("section_no") != plan[i - 1].get("section_no")
              and p["archetype"] not in VG.FIXED_PATTERN]
    assert starts
    heroes = [p["_viz"]["form"] for p in starts if p["_viz"]["form"] and VG.idx().forms[p["_viz"]["form"]]["hero"]]
    assert heroes, "no section opens with a hero page"


def test_every_flexible_slide_has_two_ranked_alternatives():
    plan = _assign(_plan(["Revenue grew 12% a year", "Customers rank by size: the largest carry 52%", "EBITDA bridge from 58 to 70",
                          "Net revenue rose", "The roadmap is phased"]))
    for p in plan:
        v = p["_viz"]
        if v["form"] is None:
            continue
        assert len(v["alternatives"]) == 2, (p["title"], v["alternatives"])
        for a in v["alternatives"]:
            assert a["pattern"] != v["pattern"] or a["kind"] != v["kind"]
            assert a["form"] != v["form"] or a["kind"] != v["kind"]
        assert v["why"] and v["intent"] in VG.INTENTS and 0 < v["confidence"] <= 1


def test_protected_and_fixed_slides_are_kept():
    plan = _plan(["Value sits in a range"], arch="football_field")
    plan.insert(3, {"node": "4", "title": "Gantt", "archetype": "gantt", "evidence": ["F1"]})
    _assign(plan)
    assert plan[0]["archetype"] == "cover" and plan[1]["archetype"] == "executive_summary"
    assert plan[2]["archetype"] == "football_field" and plan[3]["archetype"] == "gantt"
    assert plan[2]["_viz"]["form"] is None


def test_annotations_follow_the_data_and_never_conflict():
    plan = _assign(_plan(["Revenue grew 12% a year to 2025"]))
    v = plan[2]["_viz"]
    assert v["kind"] in ("column", "line", "combo", "area", "stacked_column")
    for a, b in VG.ANN_CONFLICTS:
        assert not ({a, b} <= set(v["annotations"]))
    assert len(v["annotations"]) <= 2


def test_brief_exclusions_are_hard():
    cons = VG.constraints_for(None, False, "Please: no pie charts and no football field, without a waterfall.")
    assert {"pie", "doughnut"} <= cons["no_kinds"] and "waterfall" in cons["no_kinds"] and "football" in cons["no_forms"]
    plan = _assign(_plan(["Value sits between $215M and $255M, a football field", "The bridge from 58 to 70, a waterfall"]),
                   cons=cons)
    for p in plan[2:4]:
        assert p["_viz"]["form"] != "football" and p["_viz"]["kind"] not in ("waterfall", "range")


@pytest.mark.skipif(not MASTER.is_file(), reason="no test master")
def test_strict_template_restricts_the_graph():
    cons = VG.constraints_for(str(MASTER), True, "")
    assert cons["strict"] and cons["annotations"] is False
    assert cons["kinds"] <= set(VG.STRICT_KINDS) and "waterfall" not in cons["kinds"]
    plan = _assign(_plan(["Revenue grew 12% a year", "Customers rank by size", "EBITDA bridge from 58 to 70", "Value sits in a range",
                          "A phased roadmap", "Weigh the options against criteria"] * 2), cons=cons)
    roles_ok = cons["forms"]
    for p in plan:
        v = p["_viz"]
        if v["form"] is None:
            continue
        assert v["form"] in roles_ok, v
        assert v["kind"] is None or v["kind"] in cons["kinds"]
        assert v["annotations"] == []
        assert p["archetype"] in ("bar_takeaway", "column_trend", "line_trend", "stacked_composition", "table_focus", "challenge_matrix",
                                  "argument_only", "comparison", "waterfall_bridge")


# ------------------------------------------------------------------------------------------------ evidence
def test_record_teaches_the_graph():
    key = "fits|growth|kind:column"
    assert VG.multiplier(key) == 1.0
    bad = {"slide": "3.1", "intent": "growth", "form": "chart_panel", "kind": "column", "drawn_kind": "column", "annotations": ["cagr"],
           "outcome": {"renderer_failures": ["P1", "P8"], "repair_rounds": 2, "review_severity": "high"}}
    assert VG.record("deck-a", [bad, dict(bad, slide="3.2")]) == 2
    assert VG.multiplier(key) < 0.8
    assert VG.multiplier("pairs_with|kind:column|annotation:cagr") < 1.0
    good = dict(bad, outcome={"user": "keep"})
    VG.record("deck-b", [good] * 6)
    assert VG.multiplier("fits|growth|kind:line") == 1.0                       # another kind is untouched
    con = sqlite3.connect(VG.db_path())
    assert con.execute("SELECT COUNT(*) FROM slide_use").fetchone()[0] == 8
    con.close()


def test_learning_changes_the_choice():
    plan = _assign(_plan(["Revenue grew 12% a year"]))
    first = plan[2]["_viz"]["kind"]
    VG.record("d", [{"slide": i, "intent": "growth", "form": plan[2]["_viz"]["form"], "kind": first, "annotations": [],
                     "outcome": {"renderer_failures": ["P8", "P1", "P23"], "repair_rounds": 2, "review_severity": "high"}}
                    for i in range(12)])
    p2 = _plan(["Revenue grew 12% a year"])
    VG.assign(p2, _facts(), VG.constraints_for(None, False, ""), "")          # reads what the user's decks taught it
    assert p2[2]["_viz"]["kind"] != first or p2[2]["_viz"]["form"] != plan[2]["_viz"]["form"]


def test_user_undo_is_the_strongest_signal():
    g, b = VG.outcome_weights({"user": "undo"})
    g2, b2 = VG.outcome_weights({"review_severity": "medium"})
    assert b > b2 and g <= g2
    assert VG.outcome_weights({"user": "keep"})[0] > VG.outcome_weights({})[0]


def test_learn_from_build_reads_failures_and_the_drawn_kind():
    slides = [{"node": "3.1", "archetype": "column_trend", "title": "t", "_viz": {"intent": "growth", "form": "chart_panel", "kind": "column",
                                                                              "annotations": ["cagr"]}}]
    res = {"failures": [{"slide": 1, "rule": "P8", "fix_scope": "renderer"}, {"slide": 1, "rule": "P13", "fix_scope": "content"}]}
    assert VG.learn_from_build("d", slides, res, [], [], {1: ["[review] overlap -> fix"]}, {"1": ["bar"]}) == 1
    con = sqlite3.connect(VG.db_path())
    row = con.execute("SELECT drawn_kind, bad FROM slide_use").fetchone()
    con.close()
    assert row[0] == "bar" and row[1] > 1.0


# ------------------------------------------------------------------------------------------------ writer and checks
def test_apply_cagr_only_on_a_year_by_year_chart():
    v = {"annotations": ["cagr"]}
    s = {"chart": {"kind": "column", "categories": ["2022", "2023", "2024"], "series": [{"name": "Rev", "values": [10, 12, 15]}]}}
    assert VG.apply_to_slide(s, v) == ["cagr"] and s["chart"]["cagr"] is True and v["drawn_kind"] == "column"
    s2 = {"chart": {"kind": "column", "categories": ["North", "South", "East"], "series": [{"name": "Rev", "values": [10, 12, 15]}]}}
    assert VG.apply_to_slide(s2, {"annotations": ["cagr"]}) == [] and "cagr" not in s2["chart"]


def test_spec_text_tells_the_writer_not_to_change_it():
    plan = _assign(_plan(["Revenue grew 12% a year"]))
    t = VG.spec_text(plan[2])
    assert "do not change" in t and plan[2]["_viz"]["label"] in t
    assert VG.spec_text(plan[0]) == ""


def test_check_deck_flags_same_composition_neighbours():
    s = [{"archetype": "column_trend", "_viz": {"pattern": "chart:2/3+panel"}}, {"archetype": "bar_takeaway", "_viz": {"pattern": "chart:2/3+panel"}}]
    assert VG.check_deck(s)
    assert VG.pattern_of({"archetype": "column_trend"}) == VG.pattern_of({"archetype": "waterfall_bridge"})


def test_menu_lists_the_intents():
    m = VG.menu({})
    assert "intent" in m and "growth" in m and "bridge" in m


# ------------------------------------------------------------------------------------------------ the debugging tools
def test_explain_and_report():
    out = subprocess.run([sys.executable, "-m", "engines.forge.vizgraph", "explain", "Revenue grew 17% a year"], cwd=ROOT / "app",
                         capture_output=True, text=True)
    assert out.returncode == 0 and "intent: growth" in out.stdout and "kind:column" in out.stdout and "weakest hop" in out.stdout
    rep = subprocess.run([sys.executable, "-m", "engines.forge.vizgraph", "report"], cwd=ROOT / "app", capture_output=True, text=True)
    assert rep.returncode == 0 and "God nodes" in rep.stdout and "Communities" in rep.stdout and "read" in rep.stdout


# ------------------------------------------------------------------------------------------------ polish: clean forms first
def test_pie_only_for_two_to_four_shares_and_a_bar_ranks_first():
    assert VG.gate_problems("pie", {"n_cat": 5, "n_series": 1, "n_parts": 5})
    assert VG.gate_problems("doughnut", {"n_cat": 4, "n_series": 1})            # no clear shares: a bar reads better
    assert not VG.gate_problems("doughnut", {"n_cat": 3, "n_series": 1, "n_parts": 3})
    cs = VG.candidates("part_whole", {"n_cat": 4, "n_series": 1, "n_parts": 4, "parts": True, "n_facts": 3}, VG.constraints_for(None, False, ""))
    assert cs[0]["kind"] in ("bar", "pct_stacked_bar", "stacked_bar"), [(c["kind"], c["score"]) for c in cs[:4]]


def test_matrix_forms_need_short_item_text():
    cons = VG.constraints_for(None, False, "")
    long = {"n_facts": 3, "short_items": False}
    assert all(c["form"] not in ("matrix2x2", "risk_matrix") for c in VG.candidates("options", long, cons))
    assert all(c["form"] != "risk_matrix" for c in VG.candidates("risk", long, cons))
    assert VG.shape_of("", [{"text": "word " * 40}])["short_items"] is False
    assert VG.shape_of("", [{"text": "Fee rate fell to 36bp"}])["short_items"] is True


def test_reference_line_on_a_bar_chart_is_not_asked_for():
    ann = VG._pick_annotations("bar", "ranking", {"n_cat": 5}, VG.constraints_for(None, False, ""), "the peer median target is 33bp")
    assert "value_line" not in [a for a, _ in ann]
    ann = VG._pick_annotations("column", "deviation", {"n_cat": 5, "periods": 5}, VG.constraints_for(None, False, ""), "the target is 12", k=3)
    assert "value_line" in [a for a, _ in ann]


def test_unproven_forms_and_kinds_are_trusted_less():
    g = VG.build_graph()
    for e in g["edges"]:
        if e["type"] in ("fits", "realised_by", "pairs_with") and e["tag"] == "inferred":
            for end in (e["s"], e["t"]):
                k, _, n = end.partition(":")
                if (k == "form" and n not in VG.PROVEN_FORMS) or (k == "kind" and n not in VG.PROVEN_KINDS):
                    assert e["conf"] <= VG.UNPROVEN_CONF
    cons = VG.constraints_for(None, False, "")
    cs = {(c["form"], c["kind"]): c for c in VG.candidates("growth", {"n_cat": 5, "periods": 5}, cons)}
    assert cs[("chart_panel", "column")]["conf"] > cs[("chart_full", "column")]["conf"]
    assert cs[("chart_panel", "column")]["score"] > cs[("chart_full", "column")]["score"]


def test_clean_runs_can_earn_trust_for_a_new_form():
    key = "realised_by|kind:column|form:chart_full"
    VG.record("d", [{"slide": i, "intent": "growth", "form": "chart_full", "kind": "column", "outcome": {"user": "keep"}} for i in range(8)])
    assert VG.multiplier(key) > 1.2


def test_unify_figures_never_repeats_a_percent_sign():
    import engines.forge.build as B
    slides = [{"node": "1", "title": "Contract logistics is 52% of revenue", "archetype": "grid"}]
    B._CONSISTENCY_CACHE[B._consistency_key(slides)] = {"conflicts": [{"values": ["52"], "use": "52%", "slides": [1]}]}
    for _ in range(3):                                      # the build redraws up to three times
        B.unify_figures(slides, None, [])
    assert slides[0]["title"] == "Contract logistics is 52% of revenue"


# ------------------------------------------------------------------------------------------------ "other ways to show this"
def test_alternatives_key_is_plain_words_with_a_visual_id():
    plan = _assign(_plan(["Revenue grew 12% a year"]))
    alts = VG.alternatives_for_ui(plan[2]["_viz"])
    assert 1 <= len(alts) <= 2
    for a in alts:
        assert set(a) == {"label", "visual"} and a["label"][0].isupper() and "_" not in a["label"] and "/" not in a["label"]
        assert a["visual"].split("/")[0] in VG.FORMS
    assert VG.plain_label("chart_panel", "column", ["cagr"]) == "Column chart with a growth-rate arrow"


def test_revise_slides_honours_a_requested_alternative(tmp_path, monkeypatch):
    """"On slide 1, show this as <label> instead." rewrites the slide in that form: the prompt carries the form, and a
    changed archetype is accepted (the layout family stays only when no other form is named)."""
    import engines.forge.build as B
    start = tmp_path / "start"
    start.mkdir()
    alt = {"label": "Bar chart with the key item highlighted", "visual": "chart_panel/bar"}
    slide = {"node": "1.1", "section": "Growth", "title": "Revenue grew 12% a year", "archetype": "column_trend",
             "chart": {"kind": "column", "categories": ["2023", "2024", "2025"], "series": [{"name": "Revenue", "values": [100, 112, 125]}]},
             "takeaway": {"text": "Steady growth"}, "alternatives": [alt],
             "_viz": {"alternatives": [dict(alt, form="chart_panel", kind="bar", annotations=["highlight"])]}}
    (start / "slides.json").write_text(json.dumps([slide]))
    (start / "facts.json").write_text(json.dumps([{"id": "F1", "text": "Revenue was $100M in 2023, $112M in 2024 and $125M in 2025"}]))
    (start / "storyline.json").write_text(json.dumps({"slides": [{"node": "1.1", "title": slide["title"], "archetype": "column_trend"}]}))
    monkeypatch.setenv("FORGE_START_FROM", str(start))
    seen = []

    class Stub:
        def chat(self, *, model, messages, **kw):
            sys_, user = messages[0]["content"], messages[1]["content"]
            if "Revise this one consulting slide" in sys_:
                seen.append((sys_, user))
                out = dict(slide, archetype="bar_takeaway", chart=dict(slide["chart"], kind="bar"))
                out.pop("alternatives"), out.pop("_viz")
            else:
                out = {"edits": []}
            return {"choices": [{"message": {"content": json.dumps(out)}}]}
    old = (B.MODEL, B.STORY_MODEL)
    B.MODEL = B.STORY_MODEL = "main"
    try:
        B.build("Revenue grew.", str(tmp_path / "out"), 1, client=Stub(), task_id="t",
                revise={1: "On slide 1, show this as Bar chart with the key item highlighted instead."})
    finally:
        B.MODEL, B.STORY_MODEL = old
    assert seen and "The user picked this way" in seen[0][1] and "bar_takeaway" in seen[0][1]
    assert len(seen) == 1                                   # accepted at once: no "keep the archetype" retry
    out = json.loads((tmp_path / "out" / "slides.json").read_text())
    assert out[0]["archetype"] == "bar_takeaway" and out[0]["chart"]["kind"] == "bar"
