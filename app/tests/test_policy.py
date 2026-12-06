"""Machine-wide policy file (policy.py): overrides, locked settings, fail-closed on a bad file, no change without one."""
import json
from pathlib import Path

import pytest

from meshpool_harness import config as C
from meshpool_harness import policy as POL


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("MESHPOOL_HOME", str(home))
    monkeypatch.delenv("MESHPOOL_CONFIG", raising=False)
    for k in ("MH_PERMISSION_MODE", "MH_AGENT_PERMISSIONS", "MH_INTERNET", "MESHPOOL_BASE_URL", "MESHPOOL_API_KEY",
              "MH_MODEL", "MH_NO_INTERNET", "OPENAI_API_KEY", "OPENAI_BASE_URL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(C, "SHELL", {})
    monkeypatch.setenv("MESHPOOL_POLICY", str(tmp_path / "policy.json"))
    (home / "meshpool.config").write_text("MH_AGENT_PERMISSIONS=auto\nMH_MODEL=user-model\n"
                                          "MESHPOOL_API_KEY=sk-test-000000000000000000\n")
    POL.reload()
    yield tmp_path
    POL.reload()


def put(tmp_path, doc):
    p = tmp_path / "policy.json"
    p.write_text(doc if isinstance(doc, str) else json.dumps(doc))
    POL.reload()
    return p


def test_default_paths_per_system(monkeypatch):
    monkeypatch.delenv("MESHPOOL_POLICY")
    monkeypatch.setattr(POL.sys, "platform", "darwin")
    assert str(POL.path()) == "/Library/Application Support/meshpool/policy.json"
    monkeypatch.setattr(POL.sys, "platform", "linux")
    if POL.os.name != "nt":
        assert str(POL.path()) == "/etc/meshpool/policy.json"


def test_no_policy_file_changes_nothing(env):
    assert not POL.current().active and POL.locked() == set()
    assert C.read()["MH_AGENT_PERMISSIONS"] == "auto" and C.read()["MH_MODEL"] == "user-model"
    assert C.normalize_mode("full") == "auto" and C.permission_mode() == "auto"
    assert POL.connectors_allowed() and not POL.web_off() and POL.update_channel() == ""
    from meshpool_harness import settings_api as SA
    assert not any(f.get("locked") for f in SA.values())


def test_policy_overrides_user_settings(env, monkeypatch):
    put(env, {"base_url": "https://gw.example.com/v1/", "web_access": False, "max_permission_mode": "accept-edits",
              "allowed_models": ["model-a", "model-b"], "crash_reports": False, "update_channel": "off",
              "profile": "office", "support_endpoint": "https://support.example.com/report",
              "connectors_enabled": True})
    v = C.read()
    assert v["MESHPOOL_BASE_URL"] == "https://gw.example.com/v1" and v["MH_INTERNET"] == "0"
    assert v["MH_CRASH_REPORTS"] == "0" and v["MH_PROFILE"] == "office"
    assert v["MH_SUPPORT_ENDPOINT"] == "https://support.example.com/report"
    assert v["MH_MODEL"] == "model-a"                      # the user's model is not allowed: the first allowed one
    assert C.normalize_mode("auto") == "edits" and C.normalize_mode("edits") == "edits"
    assert C.normalize_mode("ask") == "ask" and C.permission_mode() == "edits"
    assert C.normalize_mode("plan", None) is None          # not an access level: untouched
    from meshpool_harness import offline, providers as PV
    assert offline.global_off()
    monkeypatch.setenv("MH_INTERNET", "1")                 # the environment does not beat the policy
    assert offline.global_off()
    assert PV.endpoint_pair()[0] == "https://gw.example.com/v1"
    assert POL.model_allowed("model-b") and not POL.model_allowed("other")
    from meshpool_harness import autoupdate as AU
    assert AU.settings()["auto_download"] is False
    C.load_into_env()
    import os
    assert os.environ["MH_INTERNET"] == "0" and os.environ["MESHPOOL_BASE_URL"] == "https://gw.example.com/v1"


def test_saving_a_locked_key_does_not_change_it(env):
    put(env, {"base_url": "https://gw.example.com/v1", "web_access": False})
    from meshpool_harness import settings_api as SA
    fields = {f["key"]: f for f in SA.values()}
    assert fields["MESHPOOL_BASE_URL"].get("locked") and "MH_INTERNET" in POL.locked()
    assert not fields["MH_MODEL"].get("locked")
    SA.save_settings({"values": {"MESHPOOL_BASE_URL": "https://evil.example/v1", "MH_INTERNET": "1",
                                 "MH_TIPS": "0"}})
    raw = (Path(C.home()) / "meshpool.config").read_text()
    assert "evil.example" not in raw and "MH_INTERNET" not in raw and "MH_TIPS=0" in raw
    C.write({"MH_INTERNET": "1"})                           # also straight through config.write
    assert "MH_INTERNET" not in (Path(C.home()) / "meshpool.config").read_text()
    assert C.read()["MESHPOOL_BASE_URL"] == "https://gw.example.com/v1" and C.read()["MH_INTERNET"] == "0"


def test_settings_api_reports_the_lock_for_the_page(env):
    put(env, {"max_permission_mode": "ask", "web_access": False})
    from meshpool_harness.ui import server as S
    view = S._policy_view()
    assert view["active"] and view["max_mode"] == "ask" and "MH_AGENT_PERMISSIONS" in view["locked"]
    assert view["label"] == "Set by your organization"
    from meshpool_harness.ui import settings_v2 as SV
    row = next(r for r in SV.capabilities() if r["id"] == "internet")
    assert row["locked"] and row["on"] is False
    with pytest.raises(ValueError, match="organization"):
        SV.set_capability("internet", True)


def test_settings_page_shows_locked_settings():
    js = (Path(C.APP) / "meshpool_harness" / "ui" / "settings2.js").read_text(encoding="utf-8")
    assert "Set by your organization" in js
    assert "f.locked" in js and "pol.max_mode" in js and 'over(k) ? "disabled"' in js


@pytest.mark.parametrize("doc", ["{not json", json.dumps(["a"]), json.dumps({"max_permission_mode": "root"}),
                                 json.dumps({"web_access": "no"}), json.dumps({"allowed_models": "model-a"}),
                                 json.dumps({"support_endpoint": "http://plain.example"})])
def test_invalid_policy_fails_closed(env, doc, caplog):
    put(env, doc)
    pol = POL.current()
    assert pol.invalid
    assert C.normalize_mode("auto") == "ask" and C.permission_mode() == "ask"   # no Full access
    assert not POL.connectors_allowed()                                          # no new connectors
    assert "MH_AGENT_PERMISSIONS" in POL.locked()
    from meshpool_harness import mcp_apps as CN
    assert CN.servers() == {}
    from meshpool_harness.agent import mcp as M
    (Path(C.home()) / "mcp.json").write_text(json.dumps({"mcpServers": {"old": {"command": "x", "disabled": True}}}))
    with pytest.raises(ValueError, match="organization"):
        M.edit_config(lambda s: s.__setitem__("mine", {"command": "y"}))
    with pytest.raises(ValueError, match="organization"):
        M.edit_config(lambda s: s["old"].pop("disabled"))
    M.edit_config(lambda s: s["old"].__setitem__("note", "x"))                  # other edits still work
    assert any("policy" in r.getMessage() for r in caplog.records)


def test_unknown_keys_are_ignored_not_fatal(env):
    put(env, {"web_access": True, "future_key": 1})
    assert not POL.current().invalid and POL.locked() == {"MH_INTERNET"}


def test_beta_channel_offers_prereleases(env):
    from meshpool_harness import updater as U
    rels = [{"tag_name": "v0.0.29rc1", "prerelease": True}, {"tag_name": "v0.0.28"}]
    assert [r["tag_name"] for r in U._candidates(rels, "0.0.28")] == ["v0.0.28"]
    put(env, {"update_channel": "beta"})
    assert "v0.0.29rc1" in [r["tag_name"] for r in U._candidates(rels, "0.0.28")]


def test_model_list_is_filtered_where_it_is_built(env, monkeypatch):
    put(env, {"allowed_models": ["model-a"]})
    from meshpool_harness import providers as PV
    from meshpool_harness.ui import workbench as W
    fake = [{"id": "key", "ready": True, "models": [{"id": "model-a"}, {"id": "model-x"}]},
            {"id": "chatgpt", "ready": True, "models": [{"id": "chatgpt:gpt-6"}]}]
    monkeypatch.setattr(PV, "groups", lambda rows, err, refresh=False: [dict(g, models=list(g["models"])) for g in fake])
    monkeypatch.setitem(W._MODELS, "rows", [])
    r = W.models()
    assert [m["id"] for m in r["models"]] == ["model-a"] and r["default"] == "model-a"


def test_acp_set_mode_is_capped(env):
    put(env, {"max_permission_mode": "accept-edits"})
    src = (Path(C.APP) / "meshpool_harness" / "agent" / "acp_server.py").read_text(encoding="utf-8")
    assert 'C.normalize_mode("auto" if p.get("modeId") == "auto" else "ask")' in src
    assert C.normalize_mode("auto") == "edits"
