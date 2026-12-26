"""Audit 0.0.21 B9: when every tool call in a turn failed, the answer must not look like success.

The model is told once, in the same turn, when its reply says the work is done over failed steps; the chat records
steps_failed and the done check says "none of the steps worked" instead of "all good"; the page puts a warning on the
answer and opens the steps (test_audit021_ui.py)."""
import json
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent.core import Agent, claims_done  # noqa: E402


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.setenv("MH_AGENT_V3", "1")


def _script(agent, replies):
    seq, sent = list(replies), []

    def fake(base, key, body, stream):
        sent.append(body["messages"])
        return {"choices": [{"message": seq.pop(0), "finish_reason": "stop"}], "usage": {}}, False
    agent._post = fake
    return sent


def _call(name, args, cid):
    return {"role": "assistant", "content": "", "tool_calls": [
        {"id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


def test_claims_done_reads_a_success_claim_but_not_an_honest_failure():
    assert claims_done("I created hello.py and ran it.")
    assert claims_done("The file has been saved.")
    assert claims_done("Done.")
    assert not claims_done("I could not create hello.py: the write tool is not available.")
    assert not claims_done("Both steps failed, so nothing was created.")
    assert not claims_done("Which folder should I use?")


def test_a_success_claim_over_failed_steps_is_sent_back_once(tmp_path):
    a = Agent(str(tmp_path), mode="auto")
    sent = _script(a, [_call("write", {"path": "hello.py", "content": "print(1)"}, "c1"),
                       _call("bash", {"command": "python hello.py"}, "c2"),
                       {"role": "assistant", "content": "I created hello.py and ran it."},
                       {"role": "assistant", "content": "Neither step worked: those tools do not exist here."}])
    ev = []
    a.emit = ev.append
    out = a.send("make hello.py and run it")
    assert out == "Neither step worked: those tools do not exist here."
    assert sum(str(m.get("content")).startswith(core.FAILED_STEPS_NUDGE) for m in sent[-1]) == 1
    ends = [e for e in ev if e.get("type") == "tool_end"]
    assert len(ends) == 2 and not any(e["ok"] for e in ends)


def test_no_nudge_when_a_step_worked(tmp_path):
    a = Agent(str(tmp_path), mode="auto")
    (tmp_path / "a.txt").write_text("x", encoding="utf-8")
    sent = _script(a, [_call("write", {"path": "hello.py"}, "c1"),
                       _call("read_file", {"path": "a.txt"}, "c2"),
                       {"role": "assistant", "content": "I created hello.py."}])
    assert a.send("go") == "I created hello.py."
    assert not any(core.FAILED_STEPS_NUDGE in str(m.get("content")) for msgs in sent for m in msgs)


class _Sess:
    """Just enough of agent_api.Session for the end-of-turn steps check."""

    def __init__(self, events):
        self.events, self.lock = list(events), threading.Lock()


def _all_failed(events):
    from meshpool_harness.ui import agent_api as A
    return A.Session._turn_steps_all_failed(_Sess(events))


def test_the_chat_knows_when_every_step_of_the_turn_failed():
    turn = [{"type": "user", "text": "go"},
            {"type": "tool_start", "id": "1", "name": "write"}, {"type": "tool_end", "id": "1", "ok": False},
            {"type": "tool_start", "id": "2", "name": "bash"}, {"type": "tool_end", "id": "2", "ok": False},
            {"type": "assistant", "text": "I created hello.py and ran it."}]
    assert _all_failed(turn) == 2
    assert _all_failed(turn[:3] + [{"type": "tool_end", "id": "2", "ok": True}]) == 0
    assert _all_failed(turn[:3] + [{"type": "tool_end", "id": "2", "ok": False, "denied": True}]) == 0
    assert _all_failed([{"type": "user", "text": "hi"}, {"type": "assistant", "text": "Hello."}]) == 0
    old = [{"type": "user", "text": "a"}, {"type": "tool_end", "id": "0", "ok": True}]
    assert _all_failed(old + turn) == 2                      # only this turn counts


def test_turn_finish_flags_the_claim_instead_of_all_good(monkeypatch):
    from meshpool_harness.ui import agent_api as A
    s = _Sess([{"type": "user", "text": "go"}, {"type": "tool_end", "id": "1", "ok": False},
               {"type": "assistant", "text": "Done."}])
    out = []
    s.emit, s.incognito, s._ck_run = out.append, False, ""
    s._turn_steps_all_failed = lambda: A.Session._turn_steps_all_failed(s)
    s._last_step_error = lambda: A.Session._last_step_error(s)
    A.Session._turn_finish(s)
    kinds = [e["type"] for e in out]
    assert kinds == ["steps_failed"], out                    # U2 (0.0.23 audit): said once, no checks line as well
    assert out[0]["text"] == "None of the steps worked" and "failed" in out[0]["summary"]
    assert "steps_failed" in A._KEEP                          # kept in the saved chat, so a reopened chat shows it
