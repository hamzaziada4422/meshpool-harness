"""Release gate (Dec 2026, "make a PowerPoint about the water cycle" under OpenCode: the model was refused as "model not
found" and every build call timed out, so no file came out): under every outside harness the office server's calls
return before the harness's ~60 s tool timeout, and the thread's model is found under the harness's own id."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness.harnesses import acp as ACP  # noqa: E402


def _env(spec):
    return {e["name"]: e["value"] for e in spec["env"]}


def test_outside_harnesses_get_a_tool_wait_under_their_timeout(tmp_path, monkeypatch):
    monkeypatch.delenv("MH_HARNESS_TOOL_WAIT_S", raising=False)
    env = _env(ACP.office_server([str(tmp_path)]))
    assert 0 < float(env["OFFICE_WAIT_S"]) <= 45
    monkeypatch.setenv("MH_HARNESS_TOOL_WAIT_S", "20")
    assert _env(ACP.office_server([str(tmp_path)]))["OFFICE_WAIT_S"] == "20"


def test_meshpool_work_keeps_its_long_wait(tmp_path):
    assert ACP.office_extra(str(tmp_path))["meshpool-office"]["env"]["OFFICE_WAIT_S"] == "280"


@pytest.mark.parametrize("ids, want", [
    (["meshpool/deepseek-v4.1-flash", "meshpool/other"], "meshpool/deepseek-v4.1-flash"),       # OpenCode
    (["deepseek-v4.1-flash[medium]", "deepseek-v4.1-flash[high]"], "deepseek-v4.1-flash[medium]"),   # Codex
    (["deepseek-v4.1-flash"], "deepseek-v4.1-flash"),                                           # Hermes, Pi
    ([], "deepseek-v4.1-flash")])
def test_the_threads_model_is_set_under_each_harnesss_own_id(ids, want):
    sent = []
    a = ACP.ACPAgent.__new__(ACP.ACPAgent)
    a.model, a.effort, a.acp_session, a.model_now = "deepseek-v4.1-flash", "", "s1", "something-else"
    a.available_models = [{"id": i} for i in ids]
    a.manifest = {"name": "H"}
    a._request = lambda method, params, timeout=0: sent.append(params["modelId"])
    a._apply_model()
    assert sent == [want]


def test_an_outside_harness_server_never_inherits_one_chats_check_run(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_CHECK_RUN", "chatA:1")
    assert "MH_CHECK_RUN" not in ACP.passthrough_env()
    assert "MH_CHECK_RUN" not in _env(ACP.office_server([str(tmp_path)]))


def test_a_tool_server_follows_its_own_chats_newest_turn(tmp_path, monkeypatch):
    from meshpool_harness import checks as CK
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    monkeypatch.delenv("MH_CHECK_RUN", raising=False)
    CK.begin("chatA:100")
    CK.begin("chatB:101")                                       # another chat began a turn later
    monkeypatch.setenv("MH_CHAT_ID", "chatA")
    CK._RUN.set("")                                             # the server process has no context of the app's
    monkeypatch.setenv("MH_CHECK_RUN", "chatB:101")             # even with the other chat's run baked in
    assert CK.current() == "chatA:100"
    CK.begin("chatA:102")
    assert CK.current() == "chatA:102"
    CK.end("chatA:102"), CK.end("chatB:101"), CK.end("chatA:100")


def test_the_router_picks_meshpool_unless_outside_harnesses_are_switched_on(monkeypatch):
    from meshpool_harness.hrouter import harness_select as HS
    monkeypatch.setattr(HS, "pick", lambda *a, **k: {"harness": "opencode", "reason": "scored best"})
    monkeypatch.setattr(HS, "load_scorecard", lambda: {})
    monkeypatch.setattr(HS, "log_decision", lambda *a, **k: None)
    monkeypatch.delenv("MH_OUTSIDE_HARNESSES", raising=False)
    assert HS.base_id(HS.select("make a deck about the water cycle", model="m")["harness"]) == HS.DEFAULT
    monkeypatch.setenv("MH_OUTSIDE_HARNESSES", "1")
    assert HS.select("make a deck about the water cycle", model="m")["harness"] == "opencode"
