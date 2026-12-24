"""Regression tests for the 7 Dec 2026 QA report on v0.0.28 (MP-00, MP-00A, MP-00B, MP-03).

MP-00: a model switch while a request was in flight let the old model's late context error set the new model's
window, so the retry and the next fresh chat cut the user's message (a rollback rule in the middle went missing).
MP-00A: in Full Access, a write the model asked for ran after the user added "inspect only" through Add to task.
MP-00B: a rate-limit wait for model A kept sending to A after the user picked model B.
No network, no model: the provider call is scripted.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent import started as STARTED
from meshpool_harness.agent.core import Agent  # noqa: E402
from meshpool_harness.core import context as CTX  # noqa: E402

ROLLBACK = "ROLLBACK CHECK: before the release, confirm the rollback script restores the previous build."


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.setenv("MH_AGENT_V3", "1")
    monkeypatch.setenv("MH_PROBE_CONTEXT", "0")          # no /models lookups: windows come from the table or default
    monkeypatch.delenv("MESHPOOL_CONTEXT_WINDOW", raising=False)
    monkeypatch.delenv("MH_CONTEXT_WINDOW", raising=False)
    monkeypatch.setattr(Agent, "_sleep", lambda self, s: None)
    CTX.forget()
    yield
    CTX.forget()


def _checklist() -> str:
    """A ~28K-character release checklist with the rollback rule in the middle (the tester's fixture shape)."""
    lines = [f"Step {i}: verify item {i} of the release checklist and note the result in the log." for i in range(170)]
    lines.insert(85, ROLLBACK)
    return "\n".join(lines)


def _reply(text):
    return {"choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
            "usage": {}}, False


def _user_text(body) -> str:
    return "\n".join(m["content"] if isinstance(m.get("content"), str) else json.dumps(m.get("content"))
                     for m in body["messages"] if m.get("role") == "user")


# ---- MP-00 ----------------------------------------------------------------------------------------------------------

def test_old_models_context_error_after_a_switch_does_not_cut_the_new_models_request(tmp_path):
    a = Agent(str(tmp_path), mode="auto")
    a.model = "small-model-a"
    sent = []

    def post(base, key, body, stream):
        sent.append((body["model"], _user_text(body)))
        if len(sent) == 1:
            a.model = "large-model-b"                # the user picks B while A's request is in flight
            raise RuntimeError("HTTP 400: This model's maximum context length is 8192 tokens. "
                               "However, your messages resulted in 9500 tokens.")
        return _reply("checked")
    a._post = post
    assert a.send(_checklist()) == "checked"
    assert [m for m, _ in sent] == ["small-model-a", "large-model-b"]
    assert ROLLBACK in sent[1][1]                    # B's retry carries the whole checklist
    assert len(sent[1][1]) >= len(_checklist())
    assert CTX.learned("large-model-b") == 0          # nothing about B was learned from A's error
    assert CTX.learned("small-model-a") == 8192       # what the server said stays true of A


def test_a_fresh_chat_on_the_new_model_keeps_the_whole_message(tmp_path):
    test_old_models_context_error_after_a_switch_does_not_cut_the_new_models_request(tmp_path)
    (tmp_path / "fresh").mkdir()
    b = Agent(str(tmp_path / "fresh"), mode="auto")
    b.model = "large-model-b"
    got = []

    def post(base, key, body, stream):
        got.append(body)
        return _reply("ok")
    b._post = post
    assert b.send(_checklist()) == "ok"
    assert ROLLBACK in _user_text(got[0])
    k = "max_completion_tokens" if "max_completion_tokens" in got[0] else "max_tokens"
    assert got[0].get(k, 8192) > 2048                 # the output limit did not fall with a wrong window


def test_context_error_without_a_switch_still_learns_and_says_user_text_was_cut(tmp_path):
    a = Agent(str(tmp_path), mode="auto")
    a.model = "small-model-a"
    ev = []
    a.emit = ev.append
    n = []

    def post(base, key, body, stream):
        n.append(_user_text(body))
        if len(n) == 1:
            raise RuntimeError("HTTP 400: This model's maximum context length is 4096 tokens.")
        return _reply("done")
    a._post = post
    assert a.send(_checklist()) == "done"
    assert CTX.learned("small-model-a") == 4096
    assert len(n[1]) < len(_checklist())               # a real small window: the message had to be shortened ...
    said = " ".join(e.get("text", "") for e in ev if e.get("type") == "status")
    assert "Your message is longer than small-model-a can take" in said   # ... and the user is told their text was cut


def test_user_text_cut_ignores_meshpool_notes():
    before = [{"role": "user", "content": "x" * 50}, {"role": "user", "content": "[meshpool] note"}]
    assert CTX.user_text_cut(before, [dict(m) for m in before]) == 0
    after = [{"role": "user", "content": "x" * 10}, {"role": "user", "content": "[meshpool] n"}]
    assert CTX.user_text_cut(before, after) == 40


# ---- MP-00B ---------------------------------------------------------------------------------------------------------

def test_rate_limit_wait_hands_off_to_the_newly_picked_model(tmp_path):
    a = Agent(str(tmp_path), mode="auto")
    a.model = "model-a"
    ev = []
    a.emit = ev.append
    sent = []

    def post(base, key, body, stream):
        sent.append(body["model"])
        if body["model"] == "model-a":
            if len(sent) == 2:
                a.model = "model-b"                   # picked during A's rate-limit wait
            raise RuntimeError("HTTP 429: rate limit reached for model-a. Retry after 1 second.")
        return _reply("from b")
    a._post = post
    assert a.send("hello") == "from b"
    assert sent == ["model-a", "model-a", "model-b"]  # no more calls to A once B was picked
    said = " ".join(e.get("text", "") for e in ev if e.get("type") == "status")
    assert "Switched from model-a to model-b" in said


def test_rate_limit_error_names_the_model_that_was_called(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_RATE_LIMIT_BUDGET", "1")
    a = Agent(str(tmp_path), mode="auto")
    a.model = "model-a"

    def post(base, key, body, stream):
        raise RuntimeError(f"HTTP 429: rate limit reached for {body['model']}")
    a._post = post
    with pytest.raises(RuntimeError, match="model-a"):
        a._chat({"in": 0, "cached": 0, "out": 0, "calls": 0})


# ---- MP-00A ---------------------------------------------------------------------------------------------------------

def _call(name, args, cid="c1"):
    return {"role": "assistant", "content": "", "tool_calls": [
        {"id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


def test_full_access_holds_a_write_when_a_correction_arrives_before_it_starts(tmp_path):
    a = Agent(str(tmp_path), mode="auto")              # Full Access
    replies = [_call("write_file", {"path": "output.csv", "content": "a,b\n"}),
               {"role": "assistant", "content": "Inspected only; output.csv was not created."}]
    bodies = []

    def post(base, key, body, stream):
        bodies.append(body)
        msg = replies.pop(0)
        if len(bodies) == 1:                           # the correction arrives while the write proposal is generated
            a.steer("Do not create or modify output.csv. Inspect only.")
        return {"choices": [{"message": msg, "finish_reason": "stop"}], "usage": {}}, False
    a._post = post
    assert a.send("Create output.csv from the data.") == "Inspected only; output.csv was not created."
    assert not (tmp_path / "output.csv").exists()
    tool = [m for m in a.messages if m.get("role") == "tool"]
    assert tool and tool[0]["content"] == core.HELD_FOR_STEER
    second = bodies[1]["messages"]
    i_tool = next(i for i, m in enumerate(second) if m.get("role") == "tool")
    assert any("Inspect only" in str(m.get("content")) for m in second[i_tool:])   # the model saw the correction


def test_read_only_calls_still_run_when_a_correction_arrives(tmp_path):
    (tmp_path / "data.csv").write_text("a,b\n1,2\n")
    a = Agent(str(tmp_path), mode="auto")
    replies = [_call("read_file", {"path": "data.csv"}), {"role": "assistant", "content": "ok"}]

    def post(base, key, body, stream):
        msg = replies.pop(0)
        if msg.get("tool_calls"):
            a.steer("Inspect only.")
        return {"choices": [{"message": msg, "finish_reason": "stop"}], "usage": {}}, False
    a._post = post
    assert a.send("look at data.csv") == "ok"
    tool = [m for m in a.messages if m.get("role") == "tool"]
    assert tool and tool[0]["content"] != core.HELD_FOR_STEER and "1,2" in tool[0]["content"]


def test_a_write_without_a_correction_runs_as_before(tmp_path):
    a = Agent(str(tmp_path), mode="auto")
    replies = [_call("write_file", {"path": "output.csv", "content": "a,b\n"}), {"role": "assistant", "content": "done"}]
    a._post = lambda base, key, body, stream: (
        {"choices": [{"message": replies.pop(0), "finish_reason": "stop"}], "usage": {}}, False)
    assert a.send("Create output.csv.") == "done"
    assert (tmp_path / "output.csv").read_text() == "a,b\n"


# ---- MP-03 ----------------------------------------------------------------------------------------------------------

def test_compaction_keeps_a_long_correction_word_for_word():
    from meshpool_harness.agent import compaction as CP
    correction = ("[Added by the user while you were working] " + "Context for the change. " * 66
                  + "Use revision R2 of the spec, not R1.")
    assert len(correction) > 1600
    msgs = [{"role": "system", "content": "sys"}, {"role": "user", "content": "Update the parser to the spec."}]
    for i in range(6):
        msgs.append({"role": "assistant", "content": "", "tool_calls": [
            {"id": f"r{i}", "type": "function", "function": {"name": "read_file", "arguments": '{"path": "a.py"}'}}]})
        msgs.append({"role": "tool", "tool_call_id": f"r{i}", "content": "x = 1\n" * 1400})   # ~8.2 KB results
        if i == 2:
            msgs.append({"role": "user", "content": correction})
    msgs += [{"role": "assistant", "content": f"step {i}"} for i in range(4)]
    seen = []

    class Client:
        def chat(self, **kw):
            seen.append(kw["messages"][1]["content"])
            return {"choices": [{"message": {"content": "Done: read a.py."}}]}
    r = CP.compact_history(msgs, client=Client(), model="m", win=8192)
    assert r and r["removed"] > 0
    note = next(m["content"] for m in msgs if m.get("role") == "user" and m["content"].startswith(CP.MARK))
    assert "Use revision R2 of the spec, not R1." in note          # in the note itself, word for word
    assert "Use revision R2 of the spec, not R1." in seen[0]       # and in what the summarizer read
    # a second compaction keeps it too
    msgs += [{"role": "assistant", "content": f"later {i}"} for i in range(8)]
    msgs.insert(3, {"role": "assistant", "content": "pad"})
    CP.compact_history(msgs, client=Client(), model="m", win=8192, keep_recent=4)
    note2 = next(m["content"] for m in msgs if m.get("role") == "user" and m["content"].startswith(CP.MARK))
    assert "Use revision R2 of the spec, not R1." in note2


# ---- MP-01 / MP-02 --------------------------------------------------------------------------------------------------

class _Crash(BaseException):
    """The process dying: nothing after it runs (not even the turn's own cleanup save)."""


def test_a_crash_after_a_write_keeps_its_receipt_so_resume_does_not_repeat_it(tmp_path):
    a = Agent(str(tmp_path), mode="auto")
    a._saved_at = 1e18                               # the timed save at the top of a step never fires in this test
    replies = [_call("write_file", {"path": "ledger.txt", "content": "MARK\n", "append": True})]

    def post(base, key, body, stream):
        if not replies:
            raise _Crash()                           # killed during the next provider wait
        return {"choices": [{"message": replies.pop(0), "finish_reason": "stop"}], "usage": {}}, False
    a._post = post
    with pytest.raises(_Crash):
        a.send("Append MARK to ledger.txt once.")
    assert (tmp_path / "ledger.txt").read_text() == "MARK\n"
    b = Agent.resume(str(tmp_path), a.id, mode="auto")
    tool = [m for m in b.messages if m.get("role") == "tool"]
    assert tool and tool[-1]["content"].startswith("wrote ledger.txt")      # the receipt survived the crash
    assert "Not run" not in tool[-1]["content"]


def test_a_crash_during_a_write_is_resumed_as_uncertain_not_as_not_run(tmp_path):
    a = Agent(str(tmp_path), mode="auto")
    a._saved_at = 1e18
    replies = [_call("write_file", {"path": "ledger.txt", "content": "MARK\n", "append": True})]
    a._post = lambda base, key, body, stream: (
        {"choices": [{"message": replies.pop(0), "finish_reason": "stop"}], "usage": {}}, False)

    def dies(self, c, g, cut=False):
        STARTED.begin(self, c["id"], "write_file", {})   # it had started ...
        (tmp_path / "ledger.txt").write_text("MARK\n")   # the write reached the disk ...
        raise _Crash()                                 # ... and the app died before its result was recorded
    Agent._guarded_tool, real = dies, Agent._guarded_tool
    try:
        with pytest.raises(_Crash):
            a.send("Append MARK to ledger.txt once.")
    finally:
        Agent._guarded_tool = real
    b = Agent.resume(str(tmp_path), a.id, mode="auto")
    tool = [m for m in b.messages if m.get("role") == "tool"]
    assert tool and tool[-1]["content"] == core.RESUMED_UNKNOWN
    assert "Not run" not in tool[-1]["content"]


def test_a_recovered_chat_cannot_overwrite_a_newer_human_edit(tmp_path):
    (tmp_path / "b.txt").write_text("original\n")
    a = Agent(str(tmp_path), mode="auto")
    a._saved_at = 1e18
    replies = [_call("read_file", {"path": "b.txt"}),
               _call("write_file", {"path": "a.txt", "content": "agent\n"}, cid="c2")]

    def post(base, key, body, stream):
        if not replies:
            raise _Crash()
        return {"choices": [{"message": replies.pop(0), "finish_reason": "stop"}], "usage": {}}, False
    a._post = post
    with pytest.raises(_Crash):
        a.send("Update a.txt, then b.txt.")
    (tmp_path / "b.txt").write_text("human edit\n")    # a person edits b.txt while the app is down
    b = Agent.resume(str(tmp_path), a.id, mode="auto")
    with pytest.raises(Exception, match="changed since you last read it"):
        b.ws.write_file("b.txt", "original\nagent line\n")
    assert (tmp_path / "b.txt").read_text() == "human edit\n"
    b.ws.read_file("b.txt")                            # after a fresh read the write goes through
    b.ws.write_file("b.txt", "human edit\nagent line\n")
    assert (tmp_path / "b.txt").read_text() == "human edit\nagent line\n"


def test_a_wait_is_one_sleep_and_ends_when_another_model_is_picked(tmp_path, monkeypatch):
    """The handoff must not turn one wait into many short ones: the rate-limit tests read the wait it asks for."""
    monkeypatch.undo()                                  # the fixture's no-op _sleep: this test wants the real one
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_s")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    a = Agent(str(tmp_path), mode="auto")
    a.model = "model-a"
    a._body_model = "model-a"
    asked = []
    a._sleep = lambda s: asked.append(s)
    a._sleep_unless_switched(600.0)
    assert asked == [600.0]
    import threading
    import time as _t
    a._sleep = Agent._sleep.__get__(a)                  # the real wait, with the switch check in it
    threading.Timer(0.3, lambda: setattr(a, "model", "model-b")).start()
    t0 = _t.time()
    a._sleep_unless_switched(30.0)
    assert _t.time() - t0 < 5                            # the pick ended the wait
    assert not getattr(a, "_switch_wakes", False)
