"""Meshpool Auto ranks agents on measured numbers only (finished-product plan P4: no estimated Auto scores).

testkit/routing_evidence.py rebuilds every score, cost and time in defaults/routing.json from raw rows or cited report
lines; these tests fail if the shipped table drifts from that evidence, if an estimate is added back, or if an
unmeasured category stops falling back to the mode's default agent.
"""
import copy
import importlib.util
import json
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
SCRIPT = APP.parent / "testkit" / "routing_evidence.py"
pytestmark = pytest.mark.skipif(not SCRIPT.exists() or not (APP.parent / "docs" / "results").is_dir(),
                                reason="needs a source checkout with testkit/ and docs/results/")


def _ev():
    spec = importlib.util.spec_from_file_location("routing_evidence", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _table():
    return json.loads((APP / "defaults" / "routing.json").read_text(encoding="utf-8"))


def test_shipped_table_matches_the_evidence():
    m = _ev()
    assert m.problems(_table(), m.evidence(), 10) == []


def test_an_estimated_score_is_caught():
    m = _ev()
    t = copy.deepcopy(_table())
    t["categories"]["documents"]["scores"]["hermes"] = 78          # the v4 estimate
    t["categories"]["research"]["scores"] = {"meshpool-work": 80}  # a score on an unmeasured category
    bad = m.problems(t, m.evidence(), 10)
    assert any("documents/hermes" in b and "not measured" in b for b in bad)
    assert any(b.startswith("research: unmeasured") for b in bad)


def test_a_changed_measurement_or_a_thin_one_is_caught():
    m = _ev()
    t = copy.deepcopy(_table())
    t["categories"]["data"]["scores"]["meshpool-work"] = 95
    assert any("data/meshpool-work: scores 95" in b for b in m.problems(t, m.evidence(), 10))
    assert any("below the minimum" in b for b in m.problems(_table(), m.evidence(), 60))


def test_a_report_line_that_moved_fails_loudly(tmp_path, monkeypatch):
    m = _ev()
    with pytest.raises(ValueError, match="no longer contains"):
        m.from_report({"solved": ["1/10"], "file": "docs/BENCHMARKS.md", "quote": "a line that is not there"})


def test_unmeasured_categories_have_no_scores_and_say_why():
    t = _table()
    for cat in ("research", "gtm", "general"):
        c = t["categories"][cat]
        assert c.get("unmeasured") and not c.get("scores") and not c.get("cost_usd")


def test_unmeasured_category_routes_to_the_mode_default_and_says_so(monkeypatch):
    from meshpool_harness import config as C
    from meshpool_harness import harness_router as R
    from meshpool_harness import harnesses as HR
    t = _table()
    ids = ["meshpool-work", "meshpool-code", "hermes", "pi", "codex"]
    monkeypatch.setattr(HR, "load_all", lambda: [{"id": h, "name": h, "available": True} for h in ids])
    monkeypatch.setattr(R, "table", lambda: t)
    monkeypatch.setattr(C, "read", lambda *a, **k: {})
    monkeypatch.setattr(HR, "provider", lambda: "meshpool")
    monkeypatch.setattr(R, "office_engine", lambda *a, **k: "")
    r = R.route("research the market and find sources on competitors", "cowork")
    assert r["category"] == "research"
    assert r["harness"] == HR.default_for("cowork")
    assert r["reason"].startswith("No benchmark yet for a research task") and r["ranking"] == []
    # a measured category still ranks: data is a tie inside the band, so the cheaper agent wins
    d = R.route("analyze this csv and calculate the averages", "cowork")
    assert d["category"] == "data" and d["harness"] == "meshpool-work" and "lowest cost" in d["reason"]
