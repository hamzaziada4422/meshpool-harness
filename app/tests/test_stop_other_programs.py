"""Stop, and whose program it is: one that Python starts by itself (it closes every open file, as it does by default), one that
a server of an earlier turn starts while this turn runs, the other chat's in the same folder, and
the work a message was sent into. Real sessions and real processes; only programs these tests started are ended."""
import os
import signal
import time

import pytest

from test_stop_hangs_up import serve  # noqa: F401
from test_stop_now import READY, _call, _gone, _pids, _running, _said, chat, posix  # noqa: F401
from test_ws09_turns import A, idle, mk, wait_for  # noqa: F401

pytestmark = posix


@pytest.fixture
def ended():
    """The files with the numbers of what a test started: whatever still runs at its end is ended by its number."""
    files = []
    yield files.append
    for f in files:
        for p in [int(x) for x in f.read_text().split()] if f.exists() else []:
            if _running(p):
                os.kill(p, signal.SIGKILL)


def _one_command(s, tool, cmd):
    s.srv.script = lambda n, h: (h.headers_out(), _call(h, tool, {"command": cmd}, cid=f"c{n}") if s.srv.asked[n][-1]["role"] == "user" else None)[-1]


OWN = "import os, subprocess, tempfile\nsubprocess.Popen(['sh', '-c', 'echo $$ >> \"{f}\"; exec sleep 300'], start_new_session=True, env={env})"
ENVS = {"the environment as it is": "None", "a temporary folder of its own": "{**os.environ, 'TMPDIR': tempfile.mkdtemp()}", "only a path": "{'PATH': os.environ['PATH']}"}


@pytest.mark.parametrize("now", [True, False], ids=["Stop now", "Stop"])
@pytest.mark.parametrize("env", ENVS)
def test_a_program_that_python_started_by_itself(chat, tmp_path, ended, env, now):  # noqa: F811
    f = tmp_path / "pids"
    ended(f)
    s = chat()
    _one_command(s, "bash", "python3 - <<'PY'\n" + OWN.replace("{f}", str(f)).replace("{env}", ENVS[env]) + "\nPY\necho started")
    s.send("Start it")
    wait_for(lambda: len(s.srv.asked) == 2, 30, "the command to return")
    pids = _pids(f, 1)
    s.stop(now=now)
    idle(s, READY)
    left = _gone(pids)
    said = " ".join(str(e.get("text")) for e in s.events)
    assert left == [] or all(str(p) in said for p in left), "it runs on and nobody says so"


def test_what_a_server_of_an_earlier_turn_starts_meanwhile_goes_on(chat, tmp_path, ended):  # noqa: F811
    """A preview server that hands a job to a helper of its own while the next message is at work."""
    f, go, g = tmp_path / "server", tmp_path / "go", tmp_path / "helper"
    ended(f), ended(g)
    serve_it = (f"nohup sh -c 'echo $$ >> \"{f}\"; while [ ! -e \"{go}\" ]; do sleep 0.1; done; "
                f"(setsid sh -c \"echo \\$\\$ >> \\\"{g}\\\"; exec sleep 300\" &) ; exec sleep 300' >/dev/null 2>&1 & echo started")
    s = chat(("bash", {"command": serve_it}), ("bash", {"command": "sleep 30"}))
    s.send("Start the server")
    wait_for(lambda: _said(s, "turn_end") and s.state == "idle", 20, "the first turn")
    server = _pids(f, 1)
    s.send("Now the summary")
    wait_for(lambda: s.state == "working" and len(s.srv.asked) >= 3, 20, "the second turn")
    time.sleep(1)
    go.write_text("")
    helper = _pids(g, 1)
    s.stop()
    idle(s, READY)
    time.sleep(2)
    assert all(map(_running, server)), "the server of the earlier turn was ended"
    assert all(map(_running, helper)), "the helper of the earlier turn's server was ended"


@pytest.mark.parametrize("now", [True, False], ids=["Stop now", "Stop"])
def test_the_other_chat_in_the_same_folder_keeps_its_program(chat, tmp_path, ended, now):  # noqa: F811
    f, g = tmp_path / "one", tmp_path / "two"
    ended(f), ended(g)
    run = "setsid nohup sh -c 'echo $$ >> \"{f}\"; exec sleep 300' >/dev/null 2>&1 & echo started; sleep 20"
    a, b = chat(), chat()

    def script(n, h):                                          # both chats ask the model of the one that was made last
        h.headers_out()
        last = b.srv.asked[n][-1]
        if last["role"] == "user":
            return _call(h, "bash", {"command": run.format(f=f if "One" in str(last["content"]) else g)}, cid=f"c{n}")
        h.say("Done.")
        return h.end()
    b.srv.script = script
    a.send("One")
    b.send("Two")
    mine, other = _pids(f, 1), _pids(g, 1)
    a.stop(now=now)
    try:
        idle(a, READY)
        wait_for(lambda: any(str(mine[0]) in str(e.get("text")) for e in _said(a, "status")), 10, "the line that names it")
        assert all(map(_running, [*mine, *other])) and b.state == "working"
        assert str(other[0]) not in " ".join(str(e.get("text")) for e in _said(a, "status")), "the other chat's program is named here"
    finally:
        b.stop(now=True)
        idle(b, 10)


@pytest.mark.parametrize("now", [True, False], ids=["Stop now", "Stop"])
def test_stop_after_a_message_was_sent_into_the_work(chat, tmp_path, ended, now):  # noqa: F811
    """"Fill the table" starts a program that writes Budget.csv; "and make it blue" is sent into the work; then the person presses
    Stop. The page says it was stopped, and the file is still being written."""
    f, out = tmp_path / "pids", tmp_path / "Budget.csv"
    ended(f)
    s = chat()
    write = f"sh -c 'echo $$ >> \"{f}\"; for i in $(seq 1 600); do echo \"row,$i\" >> \"{out}\"; sleep 0.2; done'"

    def script(n, h):
        h.headers_out()
        if any(m["role"] == "tool" for m in s.srv.asked[n]):
            return _call(h, "bash", {"command": "sleep 60"}, cid=f"c{n}")
        return _call(h, "bash_start", {"command": write}, cid=f"c{n}")
    s.srv.script = script
    s.send("Fill the table")
    wait_for(lambda: len(s.srv.asked) >= 2 and out.exists(), 30, "the program to write")
    pids = _pids(f, 1)
    s.send("and make it blue")
    wait_for(lambda: len(s.srv.asked) >= 3, 30, "the second message to be at work")
    time.sleep(1)
    s.stop(now=now)
    idle(s, READY)
    left = _gone(pids)
    said = [str(e.get("text")) for e in s.events if e.get("type") in ("status", "interrupted")]
    assert left == [] or any(str(left[0]) in t for t in said), ("it writes on, and the chat only says", said[-2:])
