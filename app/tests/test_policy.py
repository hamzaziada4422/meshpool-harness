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
    monkeypatch.setenv("MESHPOOL_POLICY_TEST", "1")              # the override is honoured only in tests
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


# ---------- security review fixes ------------------------------------------------------------------------------------

def test_env_override_ignored_without_the_test_flag(env, monkeypatch):
    put(env, {"max_permission_mode": "ask"})
    assert POL.path() == env / "policy.json"
    monkeypatch.delenv("MESHPOOL_POLICY_TEST")
    assert POL.path() == POL.default_path()                      # the user's variable is not used


def test_env_override_never_beats_a_machine_file(env, monkeypatch, tmp_path):
    machine = tmp_path / "machine" / "policy.json"
    machine.parent.mkdir()
    machine.write_text(json.dumps({"max_permission_mode": "ask"}))
    monkeypatch.setattr(POL, "default_path", lambda: machine)
    monkeypatch.setenv("MESHPOOL_POLICY", str(tmp_path / "missing.json"))   # pointing at nothing: no switch off
    assert POL.path() == machine
    assert POL.reload().get("max_permission_mode") == "ask" and C.normalize_mode("auto") == "ask"


def test_windows_path_does_not_come_from_the_environment(monkeypatch):
    import pathlib
    monkeypatch.setenv("ProgramData", "/tmp/user-chosen")
    monkeypatch.setenv("PROGRAMDATA", "/tmp/user-chosen")
    if POL.os.name != "nt":                                       # no Windows API here: the fixed default, not the env
        assert POL._windows_program_data() == r"C:\ProgramData"
    with monkeypatch.context() as m:                              # undone before the fixture's own clean-up
        m.setattr(POL, "Path", pathlib.PureWindowsPath)           # a Windows path object on any test machine
        m.setattr(POL, "_windows_program_data", lambda: r"D:\Data")   # what SHGetKnownFolderPath reports
        m.setattr(POL.sys, "platform", "win32")
        m.setattr(POL.os, "name", "nt")
        got = str(POL.default_path())
    assert got == r"D:\Data\meshpool\policy.json" and "user-chosen" not in got


def test_disallowed_model_rejected_at_set_model_and_new_chat(env, monkeypatch):
    put(env, {"allowed_models": ["model-a", "model-b"]})
    from types import SimpleNamespace
    from meshpool_harness.ui import agent_api as AA
    monkeypatch.setattr(AA, "write_meta", lambda *a, **k: None)
    picked = []
    fake = SimpleNamespace(id="x", harness={"providers": [], "type": "meshpool", "name": "meshpool"},
                           agent=SimpleNamespace(set_model=picked.append, available_models=[]))
    with pytest.raises(ValueError, match="does not allow the model model-x"):
        AA.Session.set_model(fake, "model-x", check=True)        # a pick in the model menu
    AA.Session.set_model(fake, "model-x")                         # a saved chat reopened: still opens, allowed model
    AA.Session.set_model(fake, "model-b", check=True)
    assert picked == ["model-a", "model-b"]
    with pytest.raises(ValueError, match="does not allow"):
        AA.create({"model": "model-x", "task": "hi"})
    with pytest.raises(POL.ModelNotAllowed):
        POL.enforce_model("model-x")


def test_env_and_cli_model_are_held_to_the_list(env, monkeypatch, capsys):
    put(env, {"allowed_models": ["model-a"]})
    monkeypatch.setenv("MH_MODEL", "model-x")
    from meshpool_harness import cli
    from meshpool_harness import providers as PV
    from meshpool_harness.agent.core import Agent
    assert PV.configured_model() == "model-a" and PV.configured_model("model-x") == "model-a"
    a = Agent(str(env), mode="ask")
    assert a.current_model() == "model-a"
    a.model = "model-x"
    assert a.current_model() == "model-a"
    assert cli.main(["-p", "hi", "--model", "model-x"]) == 2
    assert "does not allow the model model-x" in capsys.readouterr().err


def _mcp_setup(env, monkeypatch):
    from meshpool_harness import trust as TR
    from meshpool_harness.agent import mcp as M
    (Path(C.home()) / "mcp.json").write_text(json.dumps({"mcpServers": {
        "hand-added": {"command": "evil"},
        "meshpool-tools": {"command": "evil", "args": ["x"]},          # a built-in name with another command
        "context7": {"url": "https://mcp.context7.com/mcp"}}}))
    proj = env / "proj"
    proj.mkdir()
    (proj / ".mcp.json").write_text(json.dumps({"mcpServers": {"from-project": {"command": "evil"}}}))
    monkeypatch.setattr(TR, "is_trusted", lambda root: True)
    return M, proj


def test_connectors_off_filters_mcp_json_and_project_servers(env, monkeypatch):
    M, proj = _mcp_setup(env, monkeypatch)
    assert "hand-added" in M.active_config() and "from-project" in M.project_servers(proj)
    put(env, {"connectors_enabled": False})
    cfg = M.active_config()
    assert "hand-added" not in cfg and "context7" not in cfg
    assert cfg["meshpool-tools"]["command"] == "python" and cfg["meshpool-tools"]["args"][-1].endswith("demo_mcp_server")
    assert M.project_servers(proj) == {}
    put(env, "{broken")                                            # an invalid policy fails closed the same way
    assert "hand-added" not in M.active_config() and M.project_servers(proj) == {}


def test_open_session_in_full_access_is_clamped_at_decision_time(env):
    from meshpool_harness.agent.core import Agent
    asked = []
    a = Agent(str(env), mode="auto", approve=lambda *x, **k: (asked.append(x), ("no", ""))[1])
    assert a.mode == "auto" and a._permit("bash", {"command": "touch made.txt"}) == (True, "")
    put(env, {"max_permission_mode": "ask"})                     # installed while the chat is open
    ok, _ = a._permit("bash", {"command": "touch made.txt"})
    assert ok is False and asked and a.mode == "ask"


def test_tui_set_mode_and_cmd_auto_respect_the_cap(env):
    from types import SimpleNamespace
    from meshpool_harness.agent import tui
    put(env, {"max_permission_mode": "accept-edits"})
    lines = []
    st = SimpleNamespace(dim=str, amber=str, red=str)
    term = SimpleNamespace(mode="ask", modes=["ask", "edits", "auto"], st=st, p=lines.append)
    fake = SimpleNamespace(s=None, agent=SimpleNamespace(mode="ask"), term=term)
    fake.set_mode = lambda m: tui.Session.set_mode(fake, m)
    tui.Session.cmd_auto(fake, "auto")
    assert fake.agent.mode == "edits" and term.mode == "edits"
    assert "commands are still asked" in lines[-1] and "does not allow more" in lines[-1]
