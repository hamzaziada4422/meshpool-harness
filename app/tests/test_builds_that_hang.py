"""What test_first_sign_of_life.py starts, further: other ways an engine hangs before it shows life, what must not be called
a hang (sleep, a full disk, a slow start), the count that survives a closed app, and the words the person reads."""
import errno
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from meshpool_harness import checkpoint as CP  # noqa: E402
from meshpool_harness import heartbeat as HB  # noqa: E402
from meshpool_harness import job_notices as JN  # noqa: E402
from meshpool_harness.agent import office_jobs as OJ  # noqa: E402
from meshpool_harness.ui import agent_api as API  # noqa: E402
from test_first_sign_of_life import BEAT, DECK, HANG, HEAD, STEP, Clock, _left, _running, job  # noqa: E402, F401
from test_stop_hangs_up import serve  # noqa: E402, F401
from test_stop_now import chat, hung  # noqa: E402, F401
from test_ws09_turns import A, mk  # noqa: E402, F401

APP = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
UI = APP / "meshpool_harness" / "ui"
TWICE = ("The deck could not be finished because the build stopped answering twice, so close meshpool, open it again and ask "
         "for it once more.")
AGAIN = "meshpool started the deck again, because the build stopped answering."
FULL = "The deck could not be finished because the disk is full. Free some space, then ask for it again."
unix = pytest.mark.skipif(os.name == "nt", reason="signals")


# ---- other ways to hang before the first sign of life --------------------------------------------------------------------
@pytest.mark.parametrize("body", [
    # it talks, and never says it lives
    "print('loading fonts', flush=True)\n" + HANG,
    # it will not end when asked to, nor will the program it started
    pytest.param("import signal; signal.signal(signal.SIGTERM, signal.SIG_IGN)\n" + HANG, marks=unix),
    # it is held by the system: not even its own guard runs
    pytest.param(HANG.replace("import time; time.sleep(300)\n", "import signal; os.kill(os.getpid(), signal.SIGSTOP)\n"), marks=unix),
])
def test_every_kind_of_silent_start_is_ended_and_started_once_more(job, body):
    j, runs, _ = job(body, timeout=60)
    assert runs == 2 and j["error"] == TWICE and _left(j["out"]) == []
    assert [r["say"] for r in JN.lines("chat-hang")] == [AGAIN]


def test_a_hang_in_the_middle_and_then_one_at_the_start_are_two_hangs(job, monkeypatch):
    monkeypatch.setattr(HB, "FROZEN_S", 3)
    j, runs, _ = job("if n == 1:\n    " + (STEP + BEAT).replace("\n", "\n    ").rstrip() + "\n" + HANG, timeout=60)
    assert runs == 2 and j["error"] == TWICE and _left(j["out"]) == []


@pytest.mark.parametrize("first,then,runs", [
    (HANG, "os._exit(137)\n", 2),                          # hung, then ended by the computer with no step finished
    ("os._exit(137)\n", HANG, 3),                          # the computer's restart, then the hung one's own
])
def test_a_hang_and_a_kill_have_a_count_each(job, first, then, runs):
    j, n, _ = job("if n == 1:\n    " + first.replace("\n", "\n    ").rstrip() + "\n" + then, timeout=60)
    assert n == runs and j["error"] and _left(j["out"]) == []


def test_a_hung_restart_that_stops_on_an_error_of_its_own_says_that_error(job):
    j, runs, _ = job("if n == 1:\n    " + HANG.replace("\n", "\n    ").rstrip() + "\n"
                     "print(json.dumps({'ok': False, 'steps': [{'engine': 'slides', 'ok': False, 'reason': 'x', "
                     "'answer': 'Board.pptx has 5 slides; there is no slide 9.'}]}))\n")
    assert runs == 2 and j["error"] == "The deck could not be finished: Board.pptx has 5 slides; there is no slide 9."


# ---- what is no hang -----------------------------------------------------------------------------------------------------
@unix
def test_a_computer_that_sleeps_before_the_first_sign_of_life_ends_nothing(tmp_path):
    """The engine and the app are both stopped for 20 s, as in sleep; the limit is 8 s."""
    (tmp_path / "engine.py").write_text(HEAD + "open(os.path.join(out, 'pids.txt'), 'w').write(str(os.getpid()))\nimport time; time.sleep(5)\n"
                                        + BEAT + DECK)
    (tmp_path / "server.py").write_text(
        "import json, sys\nsys.path.insert(0, sys.argv[1])\nfrom pathlib import Path\nfrom meshpool_harness import heartbeat as HB\n"
        "from meshpool_harness.agent import office_jobs as OJ\nHB.FIRST_BEAT_S = 8\ntmp = Path(sys.argv[2])\n"
        "OJ._python_m = lambda: [sys.executable, str(tmp / 'engine.py')]\n"
        "jid, _ = OJ.start('slides', 'market entry deck', [], tmp / 'P', scope='chat-sleep')\nOJ.run(jid)\n"
        "print(json.dumps([OJ.JOBS[jid]['result'].get('ok'), OJ.JOBS[jid].get('hang_restarts')]))\n")
    (tmp_path / "P").mkdir()
    p = subprocess.Popen([sys.executable, str(tmp_path / "server.py"), str(APP), str(tmp_path)], stdout=subprocess.PIPE, text=True,
                         env=dict(os.environ, MESHPOOL_HOME=str(tmp_path / "home")))
    engine = 0
    try:
        end = time.time() + 30
        while not engine and time.time() < end:
            time.sleep(0.05)
            engine = next((int(f.read_text() or 0) for f in (tmp_path / "home").rglob("pids.txt")), 0)
        assert engine
        time.sleep(1)
        for pid in (p.pid, engine):
            os.kill(pid, signal.SIGSTOP)
        time.sleep(20)
        for pid in (engine, p.pid):
            os.kill(pid, signal.SIGCONT)
        out, _ = p.communicate(timeout=60)
    finally:
        for pid in (p.pid, engine):
            if pid and _running(pid):
                os.kill(pid, signal.SIGKILL)
        p.wait()
    assert json.loads(out.splitlines()[-1]) == [True, None]
    assert sum(len(f.read_text().splitlines()) for f in (tmp_path / "home").rglob("runs.txt")) == 1


def test_a_working_engine_on_a_full_disk_still_shows_life(tmp_path, monkeypatch):
    """Its beat could not be written, so it looked frozen: the file's time says it lives."""
    monkeypatch.setattr(HB, "_ST", dict(HB._ST, out=tmp_path, inflight={}))
    monkeypatch.setattr(HB, "FROZEN_S", 100)
    clock = Clock()
    w = HB.Watch(tmp_path, clock)
    HB._beat()
    assert w.look() == ""

    def full(*a, **k):
        raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(HB.os, "replace", full)
    for t in range(30, 400, 30):
        clock.t = t
        time.sleep(0.01)
        HB._beat()
        assert w.look() == "", t
    clock.t = 600                                                  # and when it really stops, it is ended
    assert "stopped responding" in w.look()


@pytest.mark.parametrize("down", [True, False])
def test_a_call_that_waits_for_the_network_is_no_hang(tmp_path, monkeypatch, down):
    """A laptop that woke with the internet off: the first call waits up to 30 min for the network (gateway), the build was
    ended after 15 as one that hangs, twice, and the person was told to close meshpool."""
    from meshpool_harness.core import gateway as G
    monkeypatch.setattr(HB, "_ST", dict(HB._ST, out=tmp_path, inflight={}))
    monkeypatch.setattr(G, "_REG", {})
    h = G.health("http://127.0.0.1:9/v1", "test-key-a3", "some-model")
    monkeypatch.setattr(h, "is_down", lambda: down)
    clock = Clock()
    w = HB.Watch(tmp_path, clock)
    HB.call_start("worker", "some-model")
    got = []
    for t in range(0, 1800, 60):
        clock.t = t
        HB._beat()
        got.append(w.look())
    assert any(got) is (not down) and (down or "got no answer for 16 min" in "".join(got))
    if down:                                                       # the network is back and this call still hangs: ended
        monkeypatch.setattr(h, "is_down", lambda: False)
        for t in range(1800, 2820, 60):
            clock.t = t
            HB._beat()
        assert "got no answer" in w.look()


def test_a_beat_that_cannot_be_read_just_now_is_not_a_missing_first_one(tmp_path, monkeypatch):
    monkeypatch.setattr(HB, "FIRST_BEAT_S", 100)
    monkeypatch.setattr(HB, "FROZEN_S", 300)
    clock = Clock()
    w = HB.Watch(tmp_path, clock)
    (tmp_path / HB.HEARTBEAT).write_text(json.dumps({"ts": 1.0, "stage": "Deck: planning", "stage_at": 1.0}))
    clock.t = 90
    assert w.look() == ""
    (tmp_path / HB.HEARTBEAT).write_text("")
    clock.t = 200
    assert w.look() == ""


# ---- meshpool closed in between ------------------------------------------------------------------------------------------
@pytest.fixture()
def left(tmp_path, monkeypatch):
    """left(steps, **kw): a build whose app and engine are both gone; its engine makes the deck if it is started."""
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(OJ, "JOBS", {})
    monkeypatch.setattr(OJ, "_STOP_AT", {})
    monkeypatch.setattr("engines.forge.tools.qa_summary", lambda files: "")
    (tmp_path / "P").mkdir()

    def make(steps, **kw):
        jid = OJ.new_job("slides", "deck", [], tmp_path / "P", scope="chat-l")
        out = OJ.JOBS.pop(jid)["out"]
        for i in range(steps):
            CP.Checkpoint(out).put(f"slide:{i}", {})
        (tmp_path / "engine.py").write_text(HEAD + DECK)
        rec = json.loads((out / "job.json").read_text())
        rec.update({"server_pid": 0, "job_pid": 0, "cmd": [sys.executable, str(tmp_path / "engine.py"), "--out", str(out)]}, **kw)
        (out / "job.json").write_text(json.dumps(rec))
        for j in OJ.adopt_orphans():
            assert OJ.JOBS[j]["event"].wait(60)
        runs = out / "runs.txt"
        return len(runs.read_text().splitlines()) if runs.exists() else 0, json.loads((out / "job.json").read_text())
    return make


@pytest.mark.parametrize("steps,rec,runs,error", [
    # closed while its one restart ran, and nothing was finished since the hang: no third start, and the reason is said
    (0, dict(hang_restarts=1, hang_at=0, retried=True), 0, "the computer stopped the build"),
    (3, dict(hang_restarts=1, hang_at=3, retried=True, resumes=1), 0, "the computer stopped the build"),
    (3, dict(hang_restarts=1, hang_at=3, retried=True, resumes=1, quit=True), 0, "meshpool was closed"),
    # the restart had gone on: its finished steps are not thrown away
    (5, dict(hang_restarts=1, hang_at=3, retried=True, resumes=1, quit=True), 1, ""),
    # closed between the hang and the restart: it gets the one it is owed
    (0, dict(hang_restarts=1, hang_at=-1, retried=True), 1, ""),
    (3, dict(hang_restarts=1, hang_at=-1, retried=True, resumes=1), 1, ""),
])
def test_the_count_of_a_hung_build_survives_closing_meshpool(left, steps, rec, runs, error):
    n, r = left(steps, **rec)
    assert n == runs and r["done"] and r["hang_restarts"] == 1
    assert (error in r["outcome"]["error"]) if error else (r["outcome"]["ok"] and r["delivered"])
    assert bool(JN.pending("chat-l"))                              # nobody waits for it: its end is told


@pytest.mark.parametrize("since,runs", [(0, 1), (2, 2)])
def test_an_engine_taken_over_and_then_gone_gets_no_third_start(tmp_path, monkeypatch, since, runs):
    """It ended together with its server and was in the process list for a moment longer: taken over as a living one, it
    was started a third time. One that has finished steps since the hang goes on."""
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(OJ, "JOBS", {})
    (tmp_path / "P").mkdir()
    (tmp_path / "engine.py").write_text(HEAD + DECK)
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(3)"])
    jid = OJ.new_job("slides", "deck", [], tmp_path / "P", scope="chat-l")
    out = OJ.JOBS.pop(jid)["out"]
    for i in range(1 + since):
        CP.Checkpoint(out).put(f"slide:{i}", {})
    (out / "runs.txt").write_text("run\n")
    threading.Thread(target=p.wait, daemon=True).start()
    OJ.adopt(dict(json.loads((out / "job.json").read_text()), server_pid=0, job_pid=p.pid, hang_restarts=1, hang_at=1, resumes=1,
                  retried=True, cmd=[sys.executable, str(tmp_path / "engine.py"), "--out", str(out)]))
    assert OJ.JOBS[jid]["event"].wait(60)
    assert len((out / "runs.txt").read_text().split()) == runs and bool(OJ.JOBS[jid]["error"]) == (runs == 1)


def test_an_engine_that_cannot_be_ended_does_not_hold_its_build_for_ever(tmp_path, monkeypatch):
    """Taken over from another server, it hangs in the system itself and no kill reaches it."""
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(OJ, "JOBS", {})
    monkeypatch.setattr(HB, "FIRST_BEAT_S", 0.5)
    monkeypatch.setattr(OJ, "_kill_pid_tree", lambda pid: None)
    monkeypatch.setattr(OJ, "time", SimpleNamespace(**{**vars(time), "sleep": lambda s: time.sleep(s / 10)}))
    (tmp_path / "P").mkdir()
    (tmp_path / "engine.py").write_text(HEAD + DECK)
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    try:
        jid = OJ.new_job("slides", "deck", [], tmp_path / "P", scope="chat-l")
        out = OJ.JOBS.pop(jid)["out"]
        rec = dict(json.loads((out / "job.json").read_text()), server_pid=0, job_pid=p.pid,
                   cmd=[sys.executable, str(tmp_path / "engine.py"), "--out", str(out)])
        OJ.adopt(rec)
        assert OJ.JOBS[jid]["event"].wait(60)
        assert OJ.JOBS[jid]["result"]["ok"] and OJ.JOBS[jid]["hang_restarts"] == 1
    finally:
        p.kill()
        p.wait()


# ---- two at once ---------------------------------------------------------------------------------------------------------
def test_two_builds_one_hangs_and_the_other_is_stopped(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("OFFICE_MAX_JOBS", "2")
    monkeypatch.setattr(OJ, "JOBS", {})
    monkeypatch.setattr(OJ, "_STOP_AT", {})
    monkeypatch.setattr(HB, "FIRST_BEAT_S", 3)
    monkeypatch.setattr("engines.forge.tools.qa_summary", lambda files: "")
    jids, ts = {}, []
    for name, body in (("hangs", "if n == 1:\n    " + HANG.replace("\n", "\n    ").rstrip() + "\n" + DECK),
                       ("works", BEAT + HANG)):
        (tmp_path / name).mkdir()
        (tmp_path / f"{name}.py").write_text(HEAD + body)
        monkeypatch.setattr(OJ, "_python_m", lambda name=name: [sys.executable, str(tmp_path / f"{name}.py")])
        jids[name] = OJ.start("slides", f"deck {name}", [], tmp_path / name, scope=f"chat-{name}")[0]
        ts.append(threading.Thread(target=OJ.run, args=(jids[name],), daemon=True))
        ts[-1].start()
    a, b = OJ.JOBS[jids["hangs"]], OJ.JOBS[jids["works"]]
    end = time.time() + 20
    while not (b["out"] / "pids.txt").exists() and time.time() < end:
        time.sleep(0.05)
    OJ.stop_scope("chat-works")
    for t in ts:
        t.join(60)
    assert b["stopped"] and not b.get("error") and not b.get("hang_restarts") and JN.lines("chat-works") == []
    assert len((b["out"] / "runs.txt").read_text().splitlines()) == 1
    assert a["result"]["ok"] and a["hang_restarts"] == 1 and len((a["out"] / "runs.txt").read_text().splitlines()) == 2
    assert _left(a["out"]) == [] and _left(b["out"]) == []


def test_stop_during_a_hang_starts_nothing_again(job):
    t = threading.Timer(1.5, lambda: OJ.stop_scope("chat-hang"))
    t.start()
    j, runs, said = job(HANG)
    assert runs == 1 and j["stopped"] and not j["error"] and not said and _left(j["out"]) == []


# ---- a full disk ---------------------------------------------------------------------------------------------------------
@pytest.fixture()
def full(tmp_path, monkeypatch):
    """A file system of 2 MB of its own as meshpool's folder; full() fills it to the last byte."""
    d = tmp_path / "small"
    d.mkdir()
    if sys.platform != "linux" or os.geteuid() or subprocess.run(["mount", "-t", "tmpfs", "-o", "size=2m", "tmpfs", str(d)],
                                                                 capture_output=True).returncode:
        pytest.skip("a small file system can only be made as root on Linux")
    monkeypatch.setenv("MESHPOOL_HOME", str(d / "home"))
    (d / "filler").touch()

    def fill():
        with open(d / "filler", "ab", buffering=0) as f:
            try:
                while True:
                    f.write(b"x" * 1024)
            except OSError:
                pass
    fill.free = lambda: os.truncate(d / "filler", 0)
    yield fill
    subprocess.run(["umount", "-l", str(d)], capture_output=True)


def test_a_disk_that_fills_up_is_the_reason_and_the_build_does_not_run_again(job, full, monkeypatch, tmp_path):
    """The engine could not write why it ended: "the computer stopped the build", three times, each with its model calls."""
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "small" / "home"))
    j, runs, _ = job(STEP + f"with open({str(tmp_path / 'small' / 'filler')!r}, 'ab', buffering=0) as f:\n    try:\n"
                     "        while True:\n            f.write(b'x' * 1024)\n    except OSError:\n        pass\n"
                     "open(os.path.join(out, 'plan.pptx'), 'wb').write(b'x' * 100000)\n")
    assert runs == 1 and j["error"] == FULL and list((tmp_path / "P").iterdir()) == []
    text, failed = OJ.report(next(iter(OJ.JOBS)))
    assert failed and text.startswith(FULL) and "Do not call the build tool again" in text


@pytest.mark.parametrize("how", [dict(disk_full=True, returncode=1), dict(returncode=-9, resumes=2),
                                 dict(returncode=-9, hung="x", hang_restarts=1, retried=True)])
@pytest.mark.parametrize("reopened", [False, True])
def test_a_build_that_ended_while_it_saved_goes_on_from_its_steps(tmp_path, monkeypatch, how, reopened):
    """The half written deck in the job's folder was taken for its result: asked for again, the build began from zero."""
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(OJ, "JOBS", {})
    monkeypatch.setattr("engines.forge.tools.qa_summary", lambda files: "")
    (tmp_path / "P").mkdir()
    jid, _ = OJ.start("slides", "a deck on water", [], tmp_path / "P", scope="chat-w")
    j = OJ.JOBS[jid]
    CP.Checkpoint(j["out"]).put("research", {})
    (j["out"] / "Board.pptx").write_bytes(b"PK\x03\x04 half")
    j.update(result={}, stderr="", **how)
    OJ._finish(jid)
    assert j["error"] and list((tmp_path / "P").iterdir()) == []
    if reopened:
        OJ.JOBS.clear()
    again, _ = OJ.start("slides", "a deck on water", [], tmp_path / "P", scope="chat-w")
    assert again != jid and OJ.JOBS[again].get("carry") and CP.summary(OJ.JOBS[again]["out"]) == (1, "research")


def test_the_end_of_a_build_is_told_once_the_disk_takes_it(full, monkeypatch, tmp_path):
    monkeypatch.setattr(OJ, "JOBS", {})
    monkeypatch.setattr("engines.forge.tools.qa_summary", lambda files: "")
    (tmp_path / "P").mkdir()
    jid = OJ.new_job("slides", "deck", [], tmp_path / "P", scope="chat-full")
    j = OJ.JOBS[jid]
    j.update(bg=True, result={}, returncode=1, stderr="")
    later, args = OJ._say_later, []
    monkeypatch.setattr(OJ, "_say_later", lambda jid: args.append(jid) or later(jid, every=0.2))
    full()
    OJ._finish(jid)
    rec = j["out"] / "job.json"
    assert j["error"] == FULL and JN.pending("chat-full") == [] and not json.loads(rec.read_text())["done"]
    full.free()
    end = time.time() + 10
    while not (JN.pending("chat-full") and json.loads(rec.read_text())["done"]) and time.time() < end:
        time.sleep(0.05)
    assert args == [jid] and [n["text"] for n in JN.pending("chat-full")] == [FULL]


@pytest.mark.parametrize("e,is_full", [(OSError(errno.ENOSPC, "x"), True), (OSError(errno.EACCES, "x"), False),
                                       (OSError(errno.ENOENT, "x"), False), (None, False)])
def test_only_a_full_disk_is_called_full(tmp_path, monkeypatch, e, is_full):
    def write(self, data):
        if e:
            raise e
    monkeypatch.setattr(Path, "write_bytes", write)
    j = {"engine": "slides", "out": tmp_path, "result": {}, "returncode": 1, "stderr": ""}
    assert OJ._disk_full(j) is is_full


def test_a_notice_after_a_half_written_one_is_read(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    assert JN.post("chat-s", "j1", "slides", True, "", ["/x/a.pptx"])
    f = JN._file("chat-s")
    f.write_bytes(f.read_bytes() + b'{"jid": "j2", "engine": "sli')
    assert JN.post("chat-s", "j2", "slides", False, "Résumé \u0639")
    assert [(n["jid"], n["text"]) for n in JN.pending("chat-s")] == [("j1", ""), ("j2", "Résumé \u0639")]


# ---- what the person reads -----------------------------------------------------------------------------------------------
class Chat(SimpleNamespace):
    def __init__(self, state):
        super().__init__(id="chat-s", state=state, lock=threading.RLock(), events=[])

    def emit(self, ev):
        self.events.append(ev)


@pytest.mark.parametrize("state", ["working", "idle"])
def test_the_chat_says_once_that_the_build_was_started_again(tmp_path, monkeypatch, state):
    """The stage line of a build is never shown as such ("Making your deck" stays), so this is a line of its own."""
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    s = Chat(state)
    monkeypatch.setattr(API, "LIVE", {"chat-s": s})
    JN.say("chat-s", "j1", AGAIN)
    for _ in range(3):
        API._notice_pass()
    assert [(e["type"], e["text"]) for e in s.events] == [("status", AGAIN)]
    assert JN.pending("chat-s") == [] and JN.take("chat-s") == ""  # not an end: the agent is not told of one


def test_a_chat_opened_again_says_it_once(A):  # noqa: F811
    s = mk(A)
    s.emit({"type": "user", "text": "make a deck"})
    s.emit({"type": "turn_end"})
    s.agent.save()
    s.close()
    A.LIVE.pop(s.id, None)
    JN.say(s.id, "j1", AGAIN)
    for _ in range(2):
        s = A.get(s.id)
        A._notice_pass()
        assert [e["text"] for e in s.events if e.get("job_line")] == [AGAIN]
        s.close()
        A.LIVE.pop(s.id, None)


def test_the_terminal_says_it_once_while_the_build_goes_on(chat, hung):  # noqa: F811
    """No server looks for the line there."""
    import io

    from meshpool_harness.agent import tui, tui_session
    s, out = chat(("read_file", {"path": "network/ledger.csv"})), io.StringIO()
    term = tui.Terminal(out=out, width=200, interactive=False)
    front = tui_session.TermFrontend(s, term)
    turn = threading.Thread(target=front.send, args=("Read the ledger",), daemon=True)
    turn.start()
    assert hung.inside.wait(20)
    JN.say(s.id, "j1", AGAIN)
    end = time.time() + 15
    while AGAIN not in out.getvalue() and time.time() < end:
        time.sleep(0.05)
    assert AGAIN in out.getvalue() and s.state == "working"
    hung.free()
    turn.join(20)
    assert not turn.is_alive() and out.getvalue().count(AGAIN) == 1 and "Done." in out.getvalue()


@pytest.mark.parametrize("down,answer,said", [
    (True, "the model wrote nothing for this deck", " because the model can't be reached. Check the internet connection, then ask "
                                                    "for it again."),
    (False, "the model wrote nothing for this deck", "."),
    (True, "Board.pptx has 5 slides; there is no slide 9.", ": Board.pptx has 5 slides; there is no slide 9."),
])
def test_a_build_without_the_internet_says_so(tmp_path, down, answer, said):
    """It said only "The deck could not be finished."."""
    (tmp_path / HB.HEARTBEAT).write_text(json.dumps({"ts": 1.0, **({"down": True} if down else {})}))
    j = {"engine": "slides", "out": tmp_path, "root": tmp_path, "returncode": 1, "stderr": "", "result": {"ok": False, "steps": [
        {"engine": "slides", "ok": False, "reason": "x", "answer": answer}]}}
    assert OJ._why_no_file(j) == "The deck could not be finished" + said


@pytest.mark.parametrize("draft", [False, True])
def test_a_build_nobody_waits_for_says_what_to_do_after_its_second_hang(tmp_path, monkeypatch, draft):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(OJ, "JOBS", {})
    monkeypatch.setattr("engines.forge.tools.qa_summary", lambda files: "")
    (tmp_path / "P").mkdir()
    jid = OJ.new_job("slides", "deck", [], tmp_path / "P", scope="chat-s")
    j = OJ.JOBS[jid]
    if draft:
        from pptx import Presentation
        Presentation().save(j["out"] / "plan.pptx")
    j.update(bg=True, result={}, hung="the engine stopped responding for 121 s", returncode=-9, hang_restarts=1, retried=True)
    OJ._finish(jid)
    s = Chat("idle")
    API._say_failed_builds(s, JN.pending("chat-s"))
    assert [e["text"] for e in s.events] == [
        "The deck could not be finished because the build stopped answering twice, so a draft is in your folder. Ask meshpool to "
        "finish it." if draft else TWICE]
    assert len(list((tmp_path / "P").rglob("*.pptx"))) == draft


@pytest.mark.skipif(not NODE, reason="node is not installed")
def test_every_sentence_about_a_build_has_its_arabic(tmp_path, monkeypatch):
    monkeypatch.setattr(OJ, "_no_file", lambda j: True)
    monkeypatch.setattr(OJ, "_libreoffice_stopped", lambda j: j.get("lo"))
    monkeypatch.setattr(OJ, "_disk_full", lambda j: j.get("full"))
    monkeypatch.setattr(OJ, "_own_reason", lambda j: "")
    monkeypatch.setattr(HB, "read", lambda out: {"down": True})
    how = [dict(hung="x", hang_restarts=1), dict(full=1), dict(quit=1), dict(lo=1), dict(returncode=-9), dict(returncode=0),
           dict(down=1, returncode=1, result={"ok": False})]
    said = [OJ._why_no_file(dict(h, engine=e, out=tmp_path)) for e in ("slides", "sheets", "data", "other") for h in how]
    said.append(said[0].replace("so close meshpool, open it again and ask for it once more.",
                                "so a draft is in your folder. Ask meshpool to finish it."))
    lines = [f"meshpool started {w} again, because the build stopped answering." for w in ("the deck", "the workbook", "the analysis", "the file")]
    en, ar = (json.loads((UI / "strings" / f"{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar"))
    src = (UI / "app.js").read_text(encoding="utf-8")
    plain = next(x for x in src.splitlines() if x.startswith("const plainStatus = "))
    prog = ("global.window = global; global.document = {documentElement: {}}; window.MP_STRINGS = "
            + json.dumps({"lang": "ar", "en": en, "cur": ar}) + ";\n" + (UI / "i18n.js").read_text(encoding="utf-8") + "\n" + plain
            + f"\nconsole.log(JSON.stringify([{json.dumps(said)}.map(x => TW('err.', x)), {json.dumps(lines)}.map(plainStatus)]))")
    (tmp_path / "p.js").write_text(prog, encoding="utf-8")
    got = json.loads(subprocess.run([NODE, str(tmp_path / "p.js")], capture_output=True, text=True, check=True).stdout)
    for x in got[0] + got[1]:
        assert x and "{" not in x and not [w for w in x.replace("meshpool", "").replace("LibreOffice", "").split() if w.isascii()
                                           and any(c.isalpha() for c in w)], x
    assert len(set(got[0])) == 29 and len(set(got[1])) == 4
