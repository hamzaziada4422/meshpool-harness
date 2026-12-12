"""Company skill (engines/forge/company_skill.py): a client's slide master turned into keyed indexes, stored with the
brand profile, asked by the deck builder and through /api/company/skill."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engines.forge import brand as B  # noqa: E402
from engines.forge import chartforms, chartextra  # noqa: E402
from engines.forge import company_skill as CS  # noqa: E402

MASTERS = ROOT.parent / "testkit" / "masters"
MASTER = MASTERS / "hrc_master.pptx"


@pytest.fixture()
def home(tmp_path, monkeypatch):
    from meshpool_harness import config as C
    monkeypatch.setattr(C, "home", lambda: tmp_path)
    return tmp_path


@pytest.fixture(scope="module")
def skill():
    prof = {"name": "Harbor Ridge Capital", "colors": {"accent1": "1F4E79", "accent2": "2E75B6", "accent3": "9DC3E6",
                                                       "accent4": "7F7F7F", "accent5": "A5402D", "dk1": "000000", "lt1": "FFFFFF"},
            "fonts": {"major": "Georgia", "minor": "Calibri"},
            "rules_text": (MASTERS / "HRC_rules.md").read_text("utf-8")}
    return CS.Skill(CS.build(str(MASTER), prof))


def test_layout_lookup_by_key_alias_and_direction(skill):
    assert skill.layout("cover") == "HRC_Cover"
    assert skill.layout("Executive Summary") == "HRC_Title_Text"
    assert skill.layout("chart with takeaway") == "HRC_Title_Chart_Takeaway"
    assert skill.layout("cover", rtl=True) == "HRC_AR_Cover"
    assert skill.layout("kpis") == "HRC_KPI_Strip"
    assert skill.layout("nonsense") is None


def test_hidden_layout_never_offered(skill):
    names = [n for v in skill.d["layouts"].values() for side in v.values() for n in side]
    assert "HRC_Hidden_Draft" not in names


def test_parts_say_where_each_lives(skill):
    src = skill.part("source")
    assert "HRC_Title_Chart_Takeaway" in src["layouts"]["ltr"] and "HRC_AR_Title_Text" in src["layouts"]["rtl"]
    assert skill.part("takeaway")["layouts"]["ltr"] == ["HRC_Title_Chart_Takeaway"]
    assert skill.slots("HRC_KPI_Strip")["kpi"] and len(skill.slots("HRC_KPI_Strip")["kpi"]) == 4


def test_every_chart_kind_the_engine_draws_is_indexed(skill):
    drawn = set(chartforms.CHART_KINDS) | set(chartextra.EXTRA_KINDS) | set(chartforms.INTERNAL_KINDS)
    assert drawn <= set(skill.d["charts"]["kinds"]), drawn - set(skill.d["charts"]["kinds"])
    assert skill.chart("football field")["use"].startswith("Valuation ranges")
    assert skill.chart_for(intent="EBITDA bridge") == "waterfall"


def test_colours_come_from_the_master_rules(skill):
    c = skill.d["colors"]
    assert c["chart_series"][:3] == ["accent1", "accent2", "accent3"] and c["negative"] == "accent5"
    assert "accent5" not in c["chart_series"]
    assert skill.series_colors(2) == ["1F4E79", "2E75B6"]


def test_icon_policy_is_a_lookup(skill):
    ok, _ = skill.icons_ok("process", 4)
    assert ok
    for t in ("chart", "table", "cover", "exec_summary", "quote"):
        assert skill.icons_ok(t, 4)[0] is False
    for t in ("matrix", "cycle", "kpi", "timeline", "agenda"):                     # 0.0.33: icons are required
        assert skill.icons_ok(t, 4)[0] is True
    assert skill.icons_ok("process", 2)[0] is True and skill.icons_ok("process", 9)[0] is False
    assert skill.icons_ok("process", 3, ["zzzz qqqq xxxx"])[0] is True            # the nearest object, never none
    assert skill.icon("churn") and skill.icon("churn")["name"]
    assert skill.icon("zzzz qqqq xxxx")["source"] == "builtin"
    assert skill.icon("") is None


def test_plan_for_a_slide(skill):
    p = skill.plan({"slide_type": "chart", "chart_kind": "waterfall", "n_series": 1,
                    "title": "Operating margin expands 380 bps as mix shifts to subscriptions"})
    assert p["layout"] == "HRC_Title_Chart_Takeaway" and p["chart"]["kind"] == "waterfall" and p["icons"]["allowed"] is False
    assert p["warnings"] == []
    q = skill.plan({"archetype": "process_flow", "n_items": 4, "meanings": ["people", "cost", "time", "growth"],
                    "title": "Costs"}, rtl=True)
    assert q["slide_type"] == "process" and q["layout"] == "HRC_AR_Title_Text" and q["library_kind"] == "process"
    assert any("topic label" in w for w in q["warnings"])
    assert q["icons"]["allowed"] and len(q["icons"]["items"]) == 4
    r = skill.plan({"slide_type": "chart", "chart_kind": "pie", "n_series": 3})
    assert any("series" in w for w in r["warnings"])


def test_library_index_points_at_real_slides(skill):
    from engines.forge import kb
    if not kb.available():
        pytest.skip("no library")
    ids = skill.library("process")
    assert ids and kb.item(ids[0])
    assert skill.library("cover") == []            # a cover is the master's, never the library's


def test_save_load_roundtrip_and_brief(skill, tmp_path):
    p = CS.save(skill.d, tmp_path)
    again = CS.load(tmp_path)
    assert again.d["counts"] == skill.d["counts"] and p.name == "skill.json"
    text = (tmp_path / "SKILL.md").read_text("utf-8")
    assert "Standards" in text and "full-sentence action title" in text and "HRC_Cover" in text or "layout HRC_Cover" in text
    (tmp_path / "skill.json").write_text(json.dumps({**skill.d, "version": 99}), "utf-8")
    assert CS.load(tmp_path) is None


def test_no_master_still_gives_indexes():
    s = CS.Skill(CS.build(None, {"name": "x", "colors": {"accent1": "112233"}}))
    assert s.layout("cover") is None and s.chart("column") and s.icons_ok("chart")[0] is False
    assert s.plan({"slide_type": "chart"})["warnings"] == []


def test_a_broken_master_is_reported_not_raised(tmp_path):
    bad = tmp_path / "bad.pptx"
    bad.write_bytes(b"not a zip")
    s = CS.build(str(bad), {"name": "x"})
    assert s["notes"] and "could not be read" in s["notes"][0]


def test_learn_builds_and_the_api_answers(home):
    from meshpool_harness.ui import company_api as API
    prof = B.learn([str(MASTER)], name="Harbor Ridge")
    assert prof["skill"] and Path(prof["skill"]).exists()
    prof = B.save(prof, activate=True)
    sk = CS.active()
    assert sk and sk.layout("table") == "HRC_Title_Table"
    st = API.state()
    assert st["profiles"][0]["skill_summary"]["counts"]["slide_types"] >= 15 and "skill" not in st["profiles"][0]
    u = SimpleNamespace(path="/api/company/skill", query=f"id={prof['id']}")
    code, body = API.handle("GET", u, b"")
    assert code == 200 and body["built"] and body["slide_types"]["chart"]["layout"] == "HRC_Title_Chart_Takeaway"
    post = lambda path, d: API.handle("POST", SimpleNamespace(path=path, query=""), json.dumps(d).encode())  # noqa: E731
    code, body = post("/api/company/skill/ask", {"id": prof["id"], "kind": "layout", "key": "cover", "rtl": True})
    assert body["answer"] == "HRC_AR_Cover"
    code, body = post("/api/company/skill/ask", {"id": prof["id"], "kind": "icon", "key": "churn"})
    assert body["answer"]["name"]
    code, body = post("/api/company/skill", {"id": prof["id"]})
    assert code == 200 and body["built"]
    with pytest.raises(ValueError):
        post("/api/company/skill/ask", {"id": prof["id"], "kind": "bogus"})


def test_a_potx_master_is_read():
    s = CS.build(str(MASTERS / "hrc_master.potx"), {"name": "x", "colors": {"accent1": "112233", "accent2": "445566"}})
    assert s["notes"] == [] and s["counts"]["layouts"] >= 20
    assert s["colors"]["chart_series"] == ["accent1"] and s["colors"]["negative"] == "accent2"
