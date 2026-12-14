"""A reply always ends: the hard time limit (late warning, then tools off and an answer with what exists), the late
guard on new builds, the never-empty final reply, and one shared cap on finish-check send-backs. The owner, 0.0.32:
"make me an X company DCF and investment memorandum ... just keeps going forever and fails". No network, no model."""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402
from meshpool_harness.office_intent import valuation_target  # noqa: E402


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    core._REFUSED.clear()
    yield
    core._REFUSED.clear()


class _Clock:
    now = 0.0

    def __init__(self, *a, **k):
        pass

    def elapsed(self):
        return _Clock.now

    def stop(self):
        pass


def _call(i, cmd="echo hi"):
    return {"role": "assistant", "content": "", "tool_calls": [
        {"id": f"c{i}", "type": "function", "function": {"name": "bash", "arguments": json.dumps({"command": cmd})}}]}


def _script(a, replies, on_call=None, default=None):
    seq, a.bodies = list(replies), []

    def fake(base, key, body, stream):
        a.bodies.append(json.loads(json.dumps(body)))
        if on_call:
            on_call(len(a.bodies))
        msg = seq.pop(0) if seq else (default or {"role": "assistant", "content": "end"})
        return {"choices": [{"message": msg, "finish_reason": "stop"}], "usage": {}}, False
    a._post = fake


def _users(a):
    return [m["content"] for m in a.messages if m["role"] == "user" and isinstance(m["content"], str)]


def test_a_reply_that_never_stops_ends_at_the_hard_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "_AwakeClock", _Clock)
    monkeypatch.setenv("MH_TURN_MAX_S", "100")
    _Clock.now = 0.0

    def tick(n):
        _Clock.now = 30.0 * n                        # each model call is 30 s of a 100 s budget
    a = Agent(str(tmp_path), mode="auto")
    _script(a, [], on_call=tick, default=_call(9, "echo again"))    # the model would call tools forever
    final = a.send("Make me an Autodesk DCF and an investment memorandum")
    assert final.strip()                             # never an empty reply
    assert len(a.bodies) <= 8                        # it ended, soon after the limit
    users = _users(a)
    assert any("hard limit" in u and "Do not start new builds" in u for u in users)   # the late warning came first
    assert any("its hard limit. Tools are off" in u for u in users)
    assert a.bodies[-1]["tool_choice"] == "none" or not a.bodies[-1].get("tools")


def test_late_in_the_reply_no_new_build_or_research_starts(tmp_path):
    a = Agent(str(tmp_path), mode="auto")
    assert "Not run" in a._late_guard("dcf_from_scanned", {"turn_late": True})
    assert "Not run" in a._late_guard("research_pack", {"turn_late": True})
    assert a._late_guard("make_document", {"turn_late": True}) == ""      # the missing memo can still be written
    assert a._late_guard("dcf_from_scanned", {}) == ""


def test_the_final_reply_past_the_limit_is_never_empty_and_names_the_files(tmp_path):
    a = Agent(str(tmp_path), mode="auto")
    g = {"t0": time.time() - 5}
    a.ws.turn_files = set()
    (tmp_path / "Autodesk DCF.xlsx").write_bytes(b"PK\x05\x06" + b"\0" * 18)
    out = a._turn_out_final(g, "")
    assert "time limit" in out and "Autodesk DCF.xlsx" in out
    assert a._turn_out_final(g, "The model is in Autodesk DCF.xlsx.") == "The model is in Autodesk DCF.xlsx."


def test_no_limit_for_a_goal_and_off_with_zero(tmp_path, monkeypatch):
    a = Agent(str(tmp_path), mode="auto")
    monkeypatch.delenv("MH_TURN_MAX_S", raising=False)
    assert a._turn_limit() == 0.0                    # 0.0.33: no wall clock by default
    monkeypatch.setenv("MH_TURN_MAX_S", "0")
    assert a._turn_limit() == 0.0
    monkeypatch.setenv("MH_TURN_MAX_S", "60")
    a.goal_active = True
    assert a._turn_limit() == 0.0


def test_finish_checks_share_one_send_back_cap(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_SENDBACKS", "1")
    a = Agent(str(tmp_path), mode="auto")
    claim = {"role": "assistant", "content": "Made report.xlsx with the full model."}     # no such file: sent back
    _script(a, [claim, claim, claim, claim])
    final = a.send("Summarise the sales figures")
    assert final.strip()
    assert len(a.bodies) == 2                        # sent back once, then delivered as it stands


@pytest.mark.parametrize("text,name", [
    ("make me an Autodesk company DCF and investment memorandum", "Autodesk"),
    ("Build a DCF and an investment memorandum for Oriental Weavers", "Oriental Weavers"),
    ("Make me a CI Capital DCF and memo", "CI Capital"),
    ("I need a full DCF and IC memo on Elsewedy Electric", "Elsewedy Electric"),
    ("a DCF of Edita Food Industries (EFID.CA) in Excel", "Edita Food Industries"),
    ("Build a DCF in Excel", ""),
    ("Can you do a DCF?", ""),
])
def test_the_company_is_found_in_a_dcf_and_memo_request(text, name):
    assert valuation_target(text)[0] == name


def test_a_filtered_reply_mid_task_is_retried_and_the_turn_goes_on(tmp_path):
    a = Agent(str(tmp_path), mode="auto")
    seq = [_call(1), {"role": "assistant", "content": "The engine refuses my margin figure and"}]
    a.bodies = []

    def fake(base, key, body, stream):
        a.bodies.append(json.loads(json.dumps(body)))
        if seq:
            m = seq.pop(0)
            return {"choices": [{"message": m, "finish_reason": "content_filter" if not m.get("tool_calls") else "stop"}],
                    "usage": {}}, False
        return {"choices": [{"message": {"role": "assistant", "content": "Wrote the memo too."}, "finish_reason": "stop"}],
                "usage": {}}, False
    a._post = fake
    final = a.send("Summarise the sales figures")
    assert final == "Wrote the memo too."
    assert any("content filter" in u for u in _users(a))


def test_a_reply_filtered_again_and_again_ends_on_what_exists(tmp_path):
    a = Agent(str(tmp_path), mode="auto")
    a.bodies = []

    def fake(base, key, body, stream):
        a.bodies.append(1)
        if len(a.bodies) == 1:
            return {"choices": [{"message": _call(1), "finish_reason": "stop"}], "usage": {}}, False
        return {"choices": [{"message": {"role": "assistant", "content": "partial"}, "finish_reason": "content_filter"}],
                "usage": {}}, False
    a._post = fake
    final = a.send("Summarise the sales figures")
    assert "stopped this reply part-way" in final
    assert len(a.bodies) == 4                        # the call, then the filtered reply three times
