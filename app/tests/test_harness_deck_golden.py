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
