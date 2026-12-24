"""The MD's build brief for a banking workbook (engines/review/maker_md.py), offline. Who reads the finished file is in
test_one_review.py."""
import json

import pytest

from engines.review import maker_md as M
from meshpool_harness.core.client import MockClient


def reply(d):
    return {"role": "assistant", "content": json.dumps(d)}


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_OFFICE_GATE_RENDER", "0")


def test_no_model_means_no_brief():
    assert M.plan(None, "", "a DCF of Acme")["status"] == "not_run"


def test_with_brief_leaves_the_request_alone_when_there_is_none():
    assert M.with_brief("x", {"status": "not_run"}) == "x"


def test_the_router_loads_the_right_skills_and_the_md_sees_them(tmp_path, monkeypatch):
    from engines.review import doc_kinds as K
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    dcf = K.skills_for("build a DCF valuation of Acme", "model")
    assert {"finance-dcf-valuation", "excel-model", "anthropic-xlsx"} <= set(dcf) and "dcf-community-quick" not in dcf
    assert "anthropic-docx" in K.skills_for("a memo to the board", "memo")
    assert "finance-trading-comps" in K.skills_for("comps for the peer set", "comps")
    client = MockClient([reply({"brief": "1. do it", "assumptions": [], "ask_user": []})])
    res = M.plan(client, "m", "build a DCF valuation of Acme", "excel")
    assert "finance-dcf-valuation" in res["skills"] and "use_skill" in M.with_brief("x", res)
    assert "Meshpool overrides" in client.requests[0]["messages"][1]["content"]       # the MD read the reconciled skill text


def test_bundled_skills_keep_their_licences_and_defer_to_the_engines():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "defaults" / "skills"
    for n in ("docx", "xlsx", "pptx", "pdf"):
        d = root / f"anthropic-{n}"
        assert (d / "LICENSE.txt").exists() and (d / "NOTICE.md").exists()
        assert "Meshpool overrides" in (d / "SKILL.md").read_text(encoding="utf-8")
    assert not (root / "anthropic-xlsx" / "scripts" / "recalc.py").exists()          # it started its own LibreOffice
    assert "start" not in (root / "anthropic-pptx" / "scripts" / "office" / "soffice.py").read_text().lower().split("def run_soffice")[1][:200]
    dcf = (root / "dcf-community-quick" / "SKILL.md").read_text(encoding="utf-8")
    assert "disable-model-invocation: true" in dcf and (root / "dcf-community-quick" / "LICENSE").exists()
    assert "dense reading documents" in (root / "anthropic-pptx" / "SKILL.md").read_text(encoding="utf-8")


def test_the_brief_goes_to_the_engine_process_not_into_the_jobs_own_request(monkeypatch):
    """Reuse and rebuild limits compare the job's request: the MD's brief must not change it (test_office_jobs_land)."""
    from engines.sheets import scanned as SN
    from meshpool_harness.agent import office_jobs as OJ
    monkeypatch.setenv("MH_OFFICE_FINISH_GATE", "1")
    monkeypatch.setattr(SN, "_review_client", lambda: object())
    monkeypatch.setattr(M, "plan", lambda *a, **k: {"status": "ok", "brief": "1. Tabs", "ask_user": [], "skills": []})
    ask = "a DCF of Acme"
    j = {"engine": "sheets", "request": ask, "cmd": ["py", "-m", "x", "run", ask, "--engine", "sheets"], "root": None}
    OJ._with_md_brief(j)
    assert j["request"] == ask and "MD BUILD BRIEF" in j["cmd"][4]
    j2 = {"engine": "sheets", "request": "an office budget", "cmd": ["py", "run", "an office budget"], "root": None}
    OJ._with_md_brief(j2)
    assert j2["cmd"][2] == "an office budget"                                    # the banker is for banking work only
