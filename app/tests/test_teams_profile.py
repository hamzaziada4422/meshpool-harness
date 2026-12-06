"""The teams product profile (MH_PROFILE=teams, product.py): the agents installed on first use are never offered or
started, ECC skills and sub-agents are off, the page gets the profile through /api/settings, and the developer profile
is unchanged. Also the local time-to-first-file event (firstrun_api.py)."""
from __future__ import annotations

import json

import pytest

from meshpool_harness import harnesses as HR
from meshpool_harness import product
from meshpool_harness.ui import firstrun_api as FR

BLOCKED = ("codex", "opencode", "openhands", "claude-agent")


@pytest.fixture()
def teams(monkeypatch):
    monkeypatch.setenv("MH_PROFILE", "teams")
    yield


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for k in ("MH_PROFILE", "MH_TEAMS_FAST_MODEL", "MH_TEAMS_BEST_MODEL"):
        monkeypatch.delenv(k, raising=False)
    FR._FIRST_DONE.clear()
    yield


def test_profile_names(monkeypatch):
    assert product.name() == "developer" and product.settings() == {}
    for v in ("c171", "lean", "deepseek", "../teams", ""):        # harness or model profiles: the developer profile
        monkeypatch.setenv("MH_PROFILE", v)
        assert product.name() == "developer"
    monkeypatch.setenv("MH_PROFILE", "Teams")
    assert product.name() == "teams" and product.is_teams()


def test_teams_profile_is_not_a_model_profile(teams):
    """MH_PROFILE also names model profiles (profiles/*.yaml): teams is not one, so model calls keep their profile."""
    from meshpool_harness import profiles as P
    assert "teams" not in P.load_all() and not any("teams" in k for k in P.load_all())
    assert P.for_model("deepseek-v4.1-flash", "teams") == P.for_model("deepseek-v4.1-flash")


def test_view_for_the_page(teams, monkeypatch):
    v = product.view()
    assert v["name"] == "teams" and v["hide_code_mode"] and v["hide_agent_picker"] and v["plain_permission_labels"]
    assert v["models"] == {"fast": "deepseek-v4.1-flash", "best": ""}           # empty: the default model
    monkeypatch.setenv("MH_TEAMS_FAST_MODEL", "openai/gpt-5.1-mini")
    monkeypatch.setenv("MH_TEAMS_BEST_MODEL", "openai/gpt-5.1")
    assert product.view()["models"] == {"fast": "openai/gpt-5.1-mini", "best": "openai/gpt-5.1"}


def test_developer_view_changes_nothing():
    assert product.view() == {"name": "developer", "hide_code_mode": False, "hide_agent_picker": False,
                              "plain_permission_labels": False}


def test_teams_settings_are_in_the_settings_table():
    from meshpool_harness import config as C
    keys = {k for k, *_ in C.FIELDS}
    assert {"MH_TEAMS_FAST_MODEL", "MH_TEAMS_BEST_MODEL"} <= keys


def test_settings_payload_carries_the_profile(teams):
    from meshpool_harness.ui import server
    assert server.get_settings()["profile"]["name"] == "teams"


def test_policy_profile_maps_to_MH_PROFILE():
    from meshpool_harness import policy as POL
    assert POL.SETTING["profile"] == "MH_PROFILE"
    assert POL.validate({"profile": "teams"})[0] == {"profile": "teams"}


# ---------- server-side harness gating ----------
def test_teams_never_offers_the_first_use_agents(teams, monkeypatch):
    monkeypatch.setattr(HR.shutil, "which", lambda c, *a, **k: "/usr/bin/" + c)   # npx, uvx and claude all "installed"
    ids = {h["id"] for h in HR.load_all()}
    assert not ids & set(BLOCKED), ids
    assert {"meshpool-auto", "meshpool-code", "meshpool-work"} <= ids
    for hid in BLOCKED:
        assert HR.unsupported(hid) and HR.auto_skip(hid)
        with pytest.raises(ValueError):
            HR.get(hid)                                # never started, so never installed


def test_teams_refuses_the_sign_ins_that_install_an_agent(teams):
    with pytest.raises(ValueError):
        HR.login("codex")
    with pytest.raises(ValueError):
        HR.login("claude")


def test_auto_never_routes_to_a_blocked_agent(teams, monkeypatch):
    monkeypatch.setattr(HR.shutil, "which", lambda c, *a, **k: "/usr/bin/" + c)
    from meshpool_harness import harness_router as HRT
    for kind in ("code", "cowork", "any"):
        assert not set(HRT._ready(kind)) & set(BLOCKED)
    assert not {h["id"] for h in HR.load_all() if not HR.auto_skip(h["id"])} & set(BLOCKED)


def test_developer_profile_still_offers_them(monkeypatch):
    monkeypatch.setattr(HR.shutil, "which", lambda c, *a, **k: "/usr/bin/" + c)
    ids = {h["id"] for h in HR.load_all()}
    assert {"codex", "opencode", "openhands"} <= ids
    assert HR.get("codex")["id"] == "codex"


# ---------- ECC skills and sub-agents ----------
def test_ecc_skills_and_agents_are_off_in_teams(teams):
    from meshpool_harness import plugins as PL
    from meshpool_harness import skills as SK
    assert not [s for s in SK.enabled() if s["id"].startswith("ecc-")]
    assert any(s["id"].startswith("ecc-") for s in SK.load_all())             # still on disk, just off
    assert not {g["id"] for g in PL.catalog()} & {"ecc", "ecc-agents"}
    for pid in ("ecc", "ecc-agents"):
        with pytest.raises(ValueError):
            PL.enable_builtin(pid, True)


def test_ecc_sub_agents_added_before_are_ignored_in_teams(tmp_path, monkeypatch):
    from meshpool_harness.agent import subagents as SA
    if not SA.shipped():
        pytest.skip("no shipped sub-agents in this checkout")
    SA.add_shipped()
    n_dev = len(SA.definitions(tmp_path))
    monkeypatch.setenv("MH_PROFILE", "teams")
    assert len(SA.definitions(tmp_path)) == n_dev - len(SA.shipped())


def test_ecc_skills_stay_on_in_the_developer_profile():
    from meshpool_harness import skills as SK
    assert any(s["id"].startswith("ecc-") for s in SK.enabled())


# ---------- time from the first launch to the first delivered file ----------
def test_first_file_event_records_seconds_once():
    t0 = FR.mark_launch(now=1000.0)
    assert t0 == 1000.0 and FR.mark_launch(now=5000.0) == 1000.0            # a later launch keeps the first time
    ev = FR.note_first_file(now=1042.5)
    assert ev == {"event": "first_file", "seconds": 42.5, "t": 1042.5}
    assert FR.note_first_file(now=2000.0) is None
    FR._FIRST_DONE.clear()                                                    # a new process: the file remembers
    assert FR.note_first_file(now=3000.0) is None
    lines = FR.events_file().read_text(encoding="utf-8").splitlines()
    assert [json.loads(x) for x in lines] == [ev]
    assert FR.events_file().parent.name == "usage"


def test_no_event_for_a_data_folder_used_before_this_version():
    d = FR._usage_dir()
    d.mkdir(parents=True, exist_ok=True)
    (d / "calls-2026-11.jsonl").write_text("{}\n")
    FR.mark_launch(now=10.0)
    assert FR.note_first_file(now=20.0) is None
    assert not FR.events_file().exists()


def test_no_launch_time_means_no_event():
    assert FR.note_first_file(now=20.0) is None
    assert not FR.events_file().exists()


def test_the_events_file_is_not_read_as_the_usage_ledger():
    FR.mark_launch(now=1.0)
    FR.note_first_file(now=2.0)
    from meshpool_harness.core import usage as U
    assert all(not str(p).endswith("events.jsonl") for p in sorted(U._usage_dir().glob("calls-*.jsonl")))


def test_privacy_settings_link_where_data_goes_privacy_and_terms():
    from pathlib import Path
    s2 = (Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui" / "settings2.js").read_text(encoding="utf-8")
    data = s2[s2.index('} else if (sec === "data") {'):]
    data = data[:data.index("} else if (sec ===", 10)]
    for url in ("https://github.com/hamzaziada4422/meshpool-harness/blob/main/docs/DATA.md",
                "https://meshpool.ai/privacy", "https://meshpool.ai/terms"):
        assert f'href="{url}"' in data
