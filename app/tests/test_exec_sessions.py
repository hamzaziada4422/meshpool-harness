"""exec_command's sessions (profile c171): a command still running when its wait ends is not killed; it keeps running as
a session and write_stdin polls it. No network, no model calls."""
import json
import re
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402
from meshpool_harness.core import tools as T  # noqa: E402
from meshpool_harness.hrouter import profiles as PROF  # noqa: E402
from meshpool_harness.hrouter.route import Route  # noqa: E402


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_PROFILES_DEFAULTS", "none")
    monkeypatch.setenv("MH_SANDBOX", "off")
    for var in ("MH_ENGINE_STYLE", "MH_HARNESS_PROFILE", "MH_PROFILE", "MH_ALLOW", "MH_DENY", "MH_EXEC_SESSIONS"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("MH_EXEC_MIN_S", "1")                     # the wait is one second: sessions appear quickly


def _ws(tmp_path):
    root = tmp_path / "proj"
    root.mkdir(exist_ok=True)
    return T.Workspace(str(root), str(root / ".run"))


def _agent(tmp_path):
    root = tmp_path / "proj"
    root.mkdir(exist_ok=True)
    a = Agent(str(root), mode="auto", emit=lambda e: None)
    a.set_route(Route(spec="code.debug", family="code", sub="debug", base="code", profile="c171",
                      settings=PROF.settings("c171")), "fix it")
    return a


def test_a_command_that_ends_within_the_wait_answers_as_before(tmp_path):
    w = _ws(tmp_path)
    out = w.exec_command("echo hi", yield_time_ms=1000)
    assert re.match(r"Chunk ID: [0-9a-f]{6}\nWall time: \d+\.\d{4} seconds\nProcess exited with code 0\n"
                    r"Original token count: 1\nOutput:\nhi\n\Z", out)
    assert len(w.commands) == 1 and w.commands[0]["code"] == 0 and w.commands[0]["cmd"] == "echo hi"
    assert not w._xs()                                        # no session was made


def test_a_long_command_keeps_running_and_write_stdin_collects_it(tmp_path):
    w = _ws(tmp_path)
    w.edits = 4
    first = w.exec_command("echo start; sleep 3; echo done", yield_time_ms=1000)
    assert "Process running with session ID 1\n" in first and "Process exited" not in first
    assert T.exec_session_id(first) == 1 and T.exec_exit_code(first) is None
    assert first.endswith("Output:\nstart\n")
    assert w.commands == []                                   # not logged while it runs
    w.edits = 9                                               # edits made while it ran
    last = w.write_stdin(1, yield_time_ms=5000)
    assert "Process exited with code 0" in last and "done" in last and "Process running" not in last
    assert len(w.commands) == 1
    c = w.commands[0]
    assert c["code"] == 0 and c["after_edit"] == 4 and c["cmd"].startswith("echo start")   # the count at its START
    with pytest.raises(T.ToolError, match="no session 1"):
        w.write_stdin(1)


def test_a_failing_detached_command_logs_its_exit_code(tmp_path):
    w = _ws(tmp_path)
    assert "session ID 1" in w.exec_command("sleep 2; echo bad >&2; exit 3", yield_time_ms=1000)
    out = w.write_stdin(1, yield_time_ms=5000)
    assert "Process exited with code 3" in out and "bad" in out
    assert [c["code"] for c in w.commands] == [3]


def test_an_ended_session_is_logged_at_the_next_command_even_if_never_polled(tmp_path):
    w = _ws(tmp_path)
    w.exec_command("sleep 2; exit 5", yield_time_ms=1000)
    end = time.time() + 30                                     # poll for the session's end, never a fixed sleep
    while w._xs()[1]["th"].is_alive() and time.time() < end:
        time.sleep(0.05)
    assert not w._xs()[1]["th"].is_alive()
    w.exec_command("echo next")
    assert [c["code"] for c in w.commands] == [5, 0]          # the finished session first, then the new command


def test_stdin_is_closed_without_tty_and_typing_needs_tty(tmp_path):
    w = _ws(tmp_path)
    t0 = time.time()
    out = w.exec_command("cat; echo eof", yield_time_ms=1000)    # a command that reads stdin gets EOF at once
    assert "Process exited with code 0" in out and "eof" in out and time.time() - t0 < 5
    assert "session ID 1" in w.exec_command("sleep 3", yield_time_ms=1000)
    with pytest.raises(T.ToolError, match=r"without stdin \(tty false\); rerun it with tty: true"):
        w.write_stdin(1, chars="x\n")


def test_tty_true_lets_write_stdin_type(tmp_path):
    w = _ws(tmp_path)
    out = w.exec_command("echo ready; read x; echo got $x", yield_time_ms=1000, tty=True)
    assert "session ID 1" in out and "ready" in out
    out = w.write_stdin(1, chars="hi\n", yield_time_ms=3000)
    assert "got hi" in out and "Process exited with code 0" in out


def test_unknown_session_lists_the_running_ones(tmp_path):
    w = _ws(tmp_path)
    w.exec_command("sleep 3", yield_time_ms=1000)
    with pytest.raises(T.ToolError, match=r"no session 7.*Running sessions: 1"):
        w.write_stdin(7)


def test_sessions_off_kills_at_the_limit_as_before(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_EXEC_SESSIONS", "0")
    monkeypatch.setenv("MH_EXEC_MIN_S", "0")
    w = _ws(tmp_path)
    out = w.exec_command("sleep 5", yield_time_ms=1000)
    assert "Process exited with code 124" in out and "timed out after 1s" in out
    assert not w._xs()
    a = _agent(tmp_path)
    assert a._tool_names_base() == ["exec_command"]
    monkeypatch.delenv("MH_EXEC_SESSIONS")
    assert _agent(tmp_path)._tool_names_base() == ["exec_command", "write_stdin"]


def test_stop_ends_a_long_poll_at_once(tmp_path):
    w = _ws(tmp_path)
    w.exec_command("sleep 20", yield_time_ms=1000)
    stop = threading.Event()
    w.should_stop = stop.is_set
    threading.Timer(0.5, stop.set).start()
    t0 = time.time()
    out = w.write_stdin(1, yield_time_ms=60000)
    assert time.time() - t0 < 5
    assert "Process running with session ID 1" in out        # Stop ends the wait, not the command
    w.should_stop = None
    T._kill_sessions(w._xs())


def test_with_six_sessions_running_a_new_command_runs_as_before(tmp_path):
    """Never refused: a quick command still answers, and a slow one is ended at its limit instead of kept."""
    w = _ws(tmp_path)
    for _ in range(w.MAX_BG):
        assert "session ID" in w.exec_command("sleep 30", yield_time_ms=1000)
    assert "Process exited with code 0" in w.exec_command("echo more")
    out = w.exec_command("sleep 30", yield_time_ms=2000)
    assert "session ID" not in out and "Process exited with code" in out
    T._kill_sessions(w._xs())


def test_a_poll_waits_its_window_while_a_chatty_command_prints(tmp_path):
    """Returning at the first new output had the model poll a build that prints every second, once a second."""
    w = _ws(tmp_path)
    w.exec_command("for i in $(seq 1 30); do echo $i; sleep 0.5; done", yield_time_ms=1000)
    t0 = time.time()
    out = w.write_stdin(1, yield_time_ms=4000)
    assert time.time() - t0 >= 3.5 and "session ID 1" in out
    T._kill_sessions(w._xs())


def test_the_private_tmpdir_and_redaction_still_apply_to_a_session(tmp_path):
    w = _ws(tmp_path)
    first = w.exec_command('echo "T=$TMPDIR"; sleep 2; echo end', yield_time_ms=1000)
    scratch = w.__dict__["_scratch_dir"]
    assert f"T={scratch}" in first and "meshpool-scratch-" in scratch
    assert "end" in w.write_stdin(1, yield_time_ms=5000)


def test_write_stdin_schema_is_codexs_and_the_agent_runs_a_poll_without_asking(tmp_path):
    cap = json.loads((Path(core.__file__).resolve().parents[3] / "docs" / "results" / "codex171-request" /
                      "tools.json").read_text())
    want = next(t for t in cap if t.get("name") == "write_stdin")
    ours = T.SCHEMAS["write_stdin"]["function"]
    assert ours["name"] == "write_stdin" and ours["description"] == want["description"]
    assert ours["parameters"] == want["parameters"]
    a = _agent(tmp_path)
    assert a._permit("write_stdin", {"session_id": 1, "chars": "y\n"}) == (True, "")
    assert "write_stdin" in a._STUCK_SKIP


def test_a_turn_runs_a_long_command_then_polls_it(tmp_path):
    a = _agent(tmp_path)
    seq = [
        {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {
            "name": "exec_command", "arguments": json.dumps({"cmd": "sleep 2; echo built", "yield_time_ms": 1000})}}]},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "c2", "type": "function", "function": {
            "name": "write_stdin", "arguments": json.dumps({"session_id": 1, "yield_time_ms": 5000})}}]},
        {"role": "assistant", "content": "Built."},
    ]

    def fake(base, key, body, stream):
        msg = seq.pop(0)
        return {"choices": [{"message": msg, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 10}}, bool(msg.get("content"))
    a._post = fake
    assert a.send("run the build") == "Built."
    outs = [m["content"] for m in a.messages if m["role"] == "tool"]
    assert "Process running with session ID 1" in outs[0] and "Process exited with code 0" in outs[1] and "built" in outs[1]
    assert [t["tool"] for t in a.trace] == ["exec_command", "write_stdin"] and all(t["ok"] for t in a.trace)
    assert a.ws.commands[-1]["code"] == 0
