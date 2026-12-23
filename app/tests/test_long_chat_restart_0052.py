"""A long, compacted chat whose app was killed at any moment opens again: every tool call has a result, nothing is left
open, nothing said is lost, opening it twice adds nothing, and the next message runs. The kill is a copy of the chat's
folder made while the turn is at that point."""
from __future__ import annotations

import json
import shutil
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "testkit"))

import long_session_cost as L  # noqa: E402
from meshpool_harness import session_store as SS  # noqa: E402
from meshpool_harness.ui import agent_api as A  # noqa: E402


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    monkeypatch.setenv("MESHPOOL_HOME", str(h))
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.setenv("MH_PROBE_CONTEXT", "0")
    from meshpool_harness.agent import core
    for m in (A, core):
        monkeypatch.setattr(m, "SESSIONS", h / "runs" / "sessions")
    A.SESSIONS.mkdir(parents=True)
    for name in ("LIVE", "_METAS", "_ROWS"):
        monkeypatch.setattr(A, name, {})
    yield h
    for s in list(A.LIVE.values()):
        s.close()


def _until(cond, sec=20):
    end = time.time() + sec
    while time.time() < end:
        if cond():
            return
        time.sleep(0.02)
    raise AssertionError("did not happen")


def _kill_at(home, state):
    """The folder of a chat of 300 turns as it is on disk when the app dies in this state; returns the new chat's id."""
    s = A.get(L.write_chat(home, home / "w", 300, f"r-{state}"))
    s._mcp_ready.wait(30)
    go, replies = threading.Event(), ["echo one", "sleep 3; echo two", None]
    if state == "approval":
        s.set_mode("ask")
        replies[0] = "rm -f part1.md"
    seen = [0]

    def post(base, key, body, stream):
        seen[0] += 1
        if state == "model" and seen[0] == 2:
            go.wait(20)
        if state == "reply" and seen[0] == 2:
            for w in ("The total ", "so far ", "is 42"):
                s.emit({"type": "text_delta", "text": w})
            go.wait(20)
        cmd = replies[min(seen[0] - 1, 2)]
        msg = L.run_call(body, cmd, f"t{time.time_ns()}") if cmd else {"content": "All done."}
        return {"choices": [{"message": msg, "finish_reason": "stop"}], "usage": {}}, False
    s.agent._post = post
    s.send("The last request, before the crash")
    at = {"model": lambda: seen[0] == 2, "reply": lambda: seen[0] == 2, "tool": lambda: any(
        e.get("type") == "tool_start" and "sleep 3" in str(e) for e in s.events[-3:]),
        "approval": lambda: bool(s.pendings)}[state]
    _until(at)
    s._persist()                                             # what the two-second timer does while a turn runs
    new = f"k-{state}"
    shutil.copytree(A.SESSIONS / s.id, A.SESSIONS / new)
    go.set()
    s.stop()
    _until(lambda: s.state == "idle")
    (A.SESSIONS / new / "live.json").unlink(missing_ok=True)  # that process is gone
    d = json.loads((A.SESSIONS / new / "session.json").read_text())
    (A.SESSIONS / new / "session.json").write_text(json.dumps(dict(d, id=new)))
    return new


def _paired(msgs):
    want = set()
    for m in msgs:
        if m["role"] == "tool":
            assert m["tool_call_id"] in want
            want.discard(m["tool_call_id"])
        else:
            assert not want, "a tool call without a result"
            want = {c["id"] for c in m.get("tool_calls") or []}
    assert not want


@pytest.mark.parametrize("state", ["model", "tool", "reply", "approval"])
def test_a_chat_killed_in_this_state_opens_and_goes_on(home, state):
    sid = _kill_at(home, state)
    before = len(A._transcript(sid)["events"])
    s = A.get(sid)
    _paired(s.agent.messages)
    evs = s.events
    assert evs[before]["i"] == before and len([e for e in evs if e.get("type") == "user"]) == 301
    assert any(e.get("type") == "interrupted" and e.get("resend") == "The last request, before the crash" for e in evs[-6:])
    for a, b in (("tool_start", "tool_end"), ("approval", "approval_done")):
        done = {str(e.get("id")) for e in evs if e.get("type") == b}
        assert not [e for e in evs if e.get("type") == a and str(e.get("id")) not in done], f"{a} left open"
    if state == "reply":
        assert "The total so far is 42" in next(e["text"] for e in reversed(evs) if e.get("type") == "assistant")
    n = len(evs)
    s.close()
    del A.LIVE[sid]
    s = A.get(sid)
    assert len(s.events) == n                                 # opening it again adds nothing
    s._mcp_ready.wait(30)
    s.agent._post = L.scripted(1)
    s.send("go on")
    _until(lambda: s.state == "idle" and s.events[-1].get("type") != "user")
    _paired(s.agent.messages)
    words = [str(m.get("content")) for m in s.agent.messages]
    assert any("The last request, before the crash" in w for w in words) and "The new total is 42" in words[-1]


def test_a_damaged_transcript_line_and_a_torn_journal_cost_only_that_line(home):
    sid = L.write_chat(home, home / "w", 300, "torn")
    d = A.SESSIONS / sid
    n = len(A._transcript(sid)["events"])
    SS.append_journal(d, len(SS.read(d)["messages"]), [{"role": "user", "content": "in the journal"}], {})
    for name in ("session.journal", "transcript.jsonl"):
        with open(d / name, "ab") as f:
            f.write(b'{"type": "user", "text": "cut he')
    s = A.get(sid)
    assert s.agent.messages[-1]["content"] == "in the journal" and len(s.events) >= n
    s.emit({"type": "user", "text": "after"})
    s.emit({"type": "turn_end"})
    s._persist(running=False)
    assert "after" in [e.get("text") for e in A._transcript(sid)["events"][-3:]]
