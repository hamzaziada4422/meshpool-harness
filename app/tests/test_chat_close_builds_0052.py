"""0.0.52: a deck or workbook that still builds when its chat closes. The build runs in an office server of its own, so a
chat that is idle can still have one. Only the user's Stop, or deleting the chat, ends it as stopped; quitting ends it
as quit (its finished steps go on at the next start, and with none the chat says why)."""
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from meshpool_harness import checkpoint as CP  # noqa: E402
from meshpool_harness import job_notices as JN  # noqa: E402
from meshpool_harness.agent import office_jobs as OJ  # noqa: E402
from meshpool_harness.harnesses import acp, pi_rpc  # noqa: E402
from meshpool_harness.ui import agent_api as A  # noqa: E402
from test_job_without_file_0052 import DECK  # noqa: E402
from test_reaper import Fake  # noqa: E402

APP = Path(__file__).resolve().parents[1]
CLOSED = "The deck could not be finished because meshpool was closed. Try again."

SERVER = """
import os, sys, threading
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from meshpool_harness import checkpoint as CP
from meshpool_harness.agent import office_jobs as OJ, office_mcp_server as O
tmp = Path(sys.argv[2])
if not (tmp / "runs.txt").exists():
    jid = OJ.new_job("slides", "deck", [], tmp / "P", scope="chat-c")
    if sys.argv[3] == "1":
        CP.Checkpoint(OJ.JOBS[jid]["out"]).put("research", {})
    OJ.JOBS[jid]["cmd"] = [sys.executable, str(tmp / "engine.py"), str(OJ.JOBS[jid]["out"])]
    OJ.JOBS[jid]["bg"] = True
    threading.Thread(target=O._run_job, args=(jid,), daemon=True).start()
O.main()
"""
HARNESS = """
import subprocess, sys
p = subprocess.Popen([sys.executable] + sys.argv[1:], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)
p.wait()
"""


@pytest.fixture
def home(tmp_path, monkeypatch):
    before = set(threading.enumerate())
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MESHPOOL_CONFIG", str(tmp_path / "home" / "c"))
    monkeypatch.setattr(OJ, "JOBS", {})
    monkeypatch.setattr(OJ, "_STOP_AT", {})
    monkeypatch.setattr(A, "LIVE", {})
    monkeypatch.setattr("engines.forge.tools.qa_summary", lambda files: "")
    (tmp_path / "home").mkdir()
    (tmp_path / "P").mkdir()
    yield tmp_path
    # a build writes that it is done, then its notice: one still at that wrote it into the next test's home
    for t in set(threading.enumerate()) - before:
        if t.name.startswith(("adopt-", "resume-")):
            t.join(15)


def _wait(fn, s=40.0):
    end = time.time() + s
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.05)
    return False


def _rec(home):
    return json.loads(next((home / "home").rglob("job.json")).read_text())


def _outside(home, steps, cls=acp.ACPAgent):
    """An outside agent whose office server builds a deck: the engine sleeps the first time and delivers the second."""
    (home / "engine.py").write_text(
        "import json, os, sys, time\nout = sys.argv[1]\nlog = %r\nagain = os.path.exists(log)\n"
        "open(log, 'a').write(os.environ.get('MH_RESUME', '-'))\nif not again:\n    time.sleep(90)\n"
        % str(home / "runs.txt") + DECK)
    (home / "server.py").write_text(SERVER)
    p = subprocess.Popen([sys.executable, "-c", HARNESS, str(home / "server.py"), str(APP), str(home), str(steps)],
                         stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, start_new_session=True)
    a = object.__new__(cls)
    a._p, a.id, a.root = p, "chat-c", home / "P"
    assert _wait(lambda: (home / "runs.txt").exists() and _rec(home)["job_pid"])
    return a


class Chat(Fake):
    def __init__(self, sid, agent, state="idle", **kw):
        super().__init__(state, **kw)
        self.id, self.agent, self.mcp, self.gs, self.lock, self.deleted = sid, agent, None, None, threading.RLock(), False
        self.events, self.queue = [], []

    def emit(self, ev):
        self.events.append(ev)

    _goal_hold = lambda self, on: None               # noqa: E731
    stop, close, quitting = A.Session.stop, A.Session.close, A.Session.quitting


# ------------------------------------------------------------------------------------------------- closing for being idle
@pytest.mark.parametrize("who", ["server", "job"])
def test_a_chat_whose_deck_still_builds_is_not_closed_for_being_idle(home, monkeypatch, who):
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        out = OJ.scratch_root("chat-b") / "j1"
        out.mkdir(parents=True)
        rec = {"id": "j1", "engine": "slides", "scope": "chat-b", "done": 0, "started": time.time(), "out": str(out),
               f"{who}_pid": p.pid, f"{who}_ctime": OJ._job_ctime({"pid": p.pid})}
        (out / "job.json").write_text(json.dumps(rec))
        monkeypatch.setattr(A, "LIVE", {"chat-b": Fake(age=2000), "other": Fake(age=2000)})
        assert A._reap_once(900) == ["other"]
        (out / "job.json").write_text(json.dumps(dict(rec, done=time.time())))
        assert A._reap_once(900) == ["chat-b"]
    finally:
        p.kill()
        p.wait()


# ---------------------------------------------------------------------------------------------------------- quitting
class Own(A.Agent):
    def __init__(self):                              # noqa: D107 - no model, no folder: only stop() is used
        self.mcp, self.sent = SimpleNamespace(stop_chat=lambda: self.sent.append("stop_chat")), []


def _build(home, scope, steps=0):
    jid = OJ.new_job("slides", "deck", [], home / "P", scope=scope)
    if steps:
        CP.Checkpoint(OJ.JOBS[jid]["out"]).put("research", {})
    return jid


def test_quitting_does_not_stop_a_build_as_if_the_user_had_and_marks_it_before_any_chat_is_closed(home, monkeypatch):
    jid = _build(home, "chat-q")
    s, seen = Chat("chat-q", Own()), []
    slow = Fake()
    slow.close = lambda: seen.append(OJ._quitting(dict(OJ.JOBS[jid])))
    monkeypatch.setattr(A, "LIVE", {"slow": slow, "chat-q": s})
    A.close_all()
    assert seen == [True] and s.agent.sent == []


def test_stop_and_deleting_a_chat_still_end_its_builds_as_stopped(home):
    s = Chat("chat-q", Own())
    s.stop()
    assert s.agent.sent == ["stop_chat"]
    s = Chat("chat-q", Own())
    s.deleted = True
    s.close()
    assert s.agent.sent == ["stop_chat"]


@pytest.mark.parametrize("steps", [0, 1])
def test_a_call_cancelled_by_the_quit_does_not_count_as_the_users_stop(home, steps):
    """Quitting mid-turn cancels the call in flight, which reads as Stop: the finished, paid steps were lost."""
    for quits in (True, False):
        jid = _build(home, f"chat-{quits}", steps)
        OJ.JOBS[jid]["cmd"] = [sys.executable, "-c", "import time; time.sleep(60)"]
        go = threading.Event()
        t = threading.Thread(target=OJ.run, args=(jid,), kwargs={"should_stop": go.is_set}, daemon=True)
        t.start()
        assert _wait(lambda: OJ.JOBS[jid].get("pid"))
        if quits:
            OJ.mark_quit([f"chat-{quits}"])
        go.set()
        t.join(20)
        j = OJ.JOBS[jid]
        assert not t.is_alive() and bool(j.get("stopped")) is not quits
        if quits:
            assert bool(j.get("done")) is not bool(steps) and j.get("error", "") == ("" if steps else CLOSED)


@pytest.mark.parametrize("steps", [0, 1])
@pytest.mark.parametrize("cls", [acp.ACPAgent, pi_rpc.PiAgent])
def test_quitting_with_an_outside_agent_ends_as_with_meshpools_own(home, monkeypatch, steps, cls):
    """Its office server is killed with it and writes nothing: the next start ran the build again from nothing."""
    s = Chat("chat-c", _outside(home, steps, cls))
    s.agent.stop = lambda: None
    monkeypatch.setattr(A, "LIVE", {"chat-c": s})
    A.close_all()
    assert _wait(lambda: not OJ.unfinished("chat-c"), 10)
    assert (home / "runs.txt").read_text() == "-"
    for jid in OJ.adopt_orphans():
        assert OJ.JOBS[jid]["event"].wait(60)
    if steps:
        assert (home / "runs.txt").read_text() == "-1" and _rec(home)["outcome"]["ok"]
    else:
        assert (home / "runs.txt").read_text() == "-", "started again from nothing"
        assert _rec(home)["outcome"]["error"] == CLOSED and [n["text"] for n in JN.pending("chat-c")] == [CLOSED]


# --------------------------------------------------------------------------------- the agent is replaced, the chat stays
@pytest.mark.parametrize("steps,end", [(0, "close"), (1, "close"), (1, "_hard_restart")])
def test_a_build_goes_on_when_the_chat_moves_to_another_agent_or_its_agent_hung(home, steps, end):
    a = _outside(home, steps)
    a.acp_session = None
    getattr(a, end)()
    assert _wait(lambda: _rec(home)["done"], 60) and _rec(home)["outcome"]["ok"], _rec(home)
    assert (home / "runs.txt").read_text() == ("-1" if steps else "--")


@pytest.mark.parametrize("swept", [True, False])
@pytest.mark.parametrize("cls", [acp.ACPAgent, pi_rpc.PiAgent])
def test_stop_with_an_outside_agent_ends_its_build_as_stopped(home, swept, cls):
    """Stop ends what the agent started in this turn (swept), or leaves a build of an earlier turn to its server."""
    a = _outside(home, 0, cls)
    a.acp_session, a._write = None, lambda m: None
    try:
        a.stop()
        if swept:
            OJ._kill_pid_tree(_rec(home)["job_pid"])
        assert _wait(lambda: _rec(home)["done"], 20), "it runs on after Stop"
        assert _rec(home)["stopped"] and (home / "runs.txt").read_text() == "-"
    finally:
        a.deleted = True
        a.close()


def test_a_build_stopped_just_before_its_agent_ended_is_not_taken_over(home):
    a = _outside(home, 0)
    acp.stamp_stop("chat-c")
    a.close()
    OJ.settle("chat-c")
    time.sleep(3)
    assert (home / "runs.txt").read_text() == "-" and OJ.JOBS == {} and JN.pending("chat-c") == []


def test_a_deleted_chats_build_is_not_taken_over(home):
    a = _outside(home, 0)
    a.deleted = True
    a.close()
    time.sleep(3)
    assert (home / "runs.txt").read_text() == "-" and OJ.JOBS == {}


# ---------------------------------------------------------------------------------------------- the chat is opened again
def _left(home, age=0.0, steps=0, **kw):
    jid = _build(home, "chat-o", steps)
    out = OJ.JOBS.pop(jid)["out"]
    (home / "e.py").write_text("import json, os\nout = %r\nopen(os.path.join(out, 'runs.txt'), 'a').write('x')\n" % str(out)
                               + DECK)
    rec = json.loads((out / "job.json").read_text())
    rec.update({"server_pid": 0, "job_pid": 0, "started": time.time() - age, "cmd": [sys.executable, str(home / "e.py")]}, **kw)
    (out / "job.json").write_text(json.dumps(rec))
    return out, rec


@pytest.mark.parametrize("age,steps,kw,runs,why", [
    (60, 0, {"quit": True}, 0, CLOSED),
    (60, 1, {"quit": True}, 1, ""),
    (7200, 1, {"quit": True}, 0, CLOSED),                               # hours later: said, not started without being asked
    (7200, 0, {"quit": False}, 0, CLOSED),
    (60, 0, {"quit": False}, 1, ""),                                    # a crash: once more, as at a server's start
    (60, 0, {"quit": False, "retried": True}, 0, "The deck could not be finished because the computer stopped the build. "
                                                 "Try again."),
])
def test_opening_the_chat_ends_or_goes_on_with_a_build_that_was_left(home, age, steps, kw, runs, why):
    out, _ = _left(home, age, steps, **kw)
    OJ.settle("chat-o")
    assert _wait(lambda: json.loads((out / "job.json").read_text())["done"], 60)
    r = json.loads((out / "job.json").read_text())
    assert r["outcome"]["error"] == why and bool(r["delivered"]) is not bool(why)
    assert (out / "runs.txt").exists() == bool(runs)
    OJ.settle("chat-o")
    assert len(JN.pending("chat-o")) == 1


def _ended(home, monkeypatch):
    """A build of chat-n whose engine has just ended without a file."""
    jid = _build(home, "chat-n", 0)
    monkeypatch.setattr(OJ, "deliver", lambda jid: None)
    OJ.JOBS[jid].update(result={}, returncode=1, stderr="No space left on device")
    return jid


def test_a_build_is_not_on_record_as_done_before_its_note_is_written(home, monkeypatch):
    """A build on record as done is never looked at again (settle). When the app closed between the two, nobody was ever told."""
    jid, real, seen = _ended(home, monkeypatch), OJ._write_record, []

    def write(j):
        if OJ.JOBS[j].get("done"):
            seen.append(len(JN.pending("chat-n")))
        real(j)
    monkeypatch.setattr(OJ, "_write_record", write)
    OJ.JOBS[jid]["bg"] = True
    OJ._finish(jid)
    assert seen == [1] and len(JN.pending("chat-n")) == 1


def test_a_build_that_ends_while_its_call_says_still_working_leaves_its_note(home, monkeypatch):
    """The call saw it running, the build ended, and only then did the call hand it to the background."""
    jid = _ended(home, monkeypatch)
    OJ._finish(jid)
    assert JN.pending("chat-n") == []                       # its call is there and tells it
    OJ.still_running(jid)
    OJ.still_running(jid)
    assert len(JN.pending("chat-n")) == 1
    OJ.report(jid)
    assert JN.pending("chat-n") == []


@pytest.mark.parametrize("deleted", [False, True])
def test_stop_and_delete_end_a_build_that_was_taken_up_when_the_chat_was_opened(home, deleted):
    """It runs in the app itself, where the note to the office server does not reach it: it went on, with paid calls."""
    out, _ = _left(home, 60, 1, quit=True)
    (home / "e.py").write_text(f"import time\nopen({str(home / 'runs.txt')!r}, 'a').write('x')\ntime.sleep(60)\n")
    OJ.settle("chat-o")
    assert _wait(lambda: (home / "runs.txt").exists())
    s = Chat("chat-o", Own())
    if deleted:
        s.deleted = True
        s.close()
    else:
        s.stop()
    assert _wait(lambda: json.loads((out / "job.json").read_text())["done"], 15)
    assert json.loads((out / "job.json").read_text())["stopped"] is True


def test_opening_the_chat_leaves_a_stopped_build_and_one_of_an_earlier_version_alone(home):
    out, rec = _left(home, stopped=True)
    OJ.settle("chat-o")
    rec = dict(rec, stopped=False)
    del rec["quit"]                                                     # written before 0.0.52, maybe weeks ago
    (out / "job.json").write_text(json.dumps(rec))
    OJ.settle("chat-o")
    assert not (out / "runs.txt").exists() and JN.pending("chat-o") == []


def test_a_build_lost_twice_still_counts_as_lost_when_the_agent_asks_again(home):
    out, _ = _left(home, 60, quit=False, retried=True)
    OJ.settle("chat-o")
    OJ.JOBS.clear()                                                     # the agent's office server is another process
    assert OJ.disk_job("chat-o", engine="slides", request="deck", paths=[])[0] == "lost"
    assert OJ.lost_count("chat-o", "slides", "deck", []) == 1
