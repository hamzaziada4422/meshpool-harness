"""An engine that hangs before its first sign of life is ended, as one that hangs later is; it is started once more by
itself, once in all, and the chat says so. heartbeat.Watch gave no answer for as long as there was no heartbeat, so such a
build was "Still working" for ever; and a build that hung after it had finished a step was started three times."""
import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from meshpool_harness import checks as CK
from meshpool_harness import heartbeat as HB
from meshpool_harness.agent import office_jobs as OJ

APP = Path(__file__).resolve().parents[1]
DECK = ("from pptx import Presentation\np = os.path.join(out, 'plan.pptx'); Presentation().save(p)\n"
        "print(json.dumps({'ok': True, 'steps': [{'engine': 'slides', 'ok': True, 'artifacts': [p], 'answer': 'ok'}]}))\n")
HANG = ("import subprocess\nkid = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(300)'])\n"
        "open(os.path.join(out, 'pids.txt'), 'a').write(f'{os.getpid()} {kid.pid} ')\nimport time; time.sleep(300)\n")
STEP = "sys.path.insert(0, %r)\nfrom meshpool_harness import checkpoint as CP\nCP.Checkpoint(out).put('research', {})\n" % str(APP)
BEAT = "open(os.path.join(out, '.heartbeat.json'), 'w').write(json.dumps({'ts': 1.0, 'stage': 'Deck: planning', 'stage_at': 1.0}))\n"
HEAD = ("import json, os, sys\nout = sys.argv[sys.argv.index('--out') + 1]\nlog = os.path.join(out, 'runs.txt')\n"
        "open(log, 'a').write('run\\n')\nn = len(open(log).readlines())\n")
SERVER = """
import sys
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from meshpool_harness import heartbeat as HB
from meshpool_harness.agent import office_jobs as OJ
HB.FIRST_BEAT_S = 3
tmp = Path(sys.argv[2])
OJ._python_m = lambda: [sys.executable, str(tmp / "engine.py")]
OJ.run(OJ.start("slides", "market entry deck", [], tmp / "P", scope="chat-hang")[0])
"""


class Clock:
    t = 0.0

    def elapsed(self):
        return self.t


def _running(pid):
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        if Path("/proc/self/stat").exists():
            return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _left(out):
    f = Path(out) / "pids.txt"
    pids = [int(x) for x in f.read_text().split()] if f.exists() else []
    end = time.time() + 5
    while any(map(_running, pids)) and time.time() < end:
        time.sleep(0.1)
    return [p for p in pids if _running(p)]


@pytest.fixture()
def job(tmp_path, monkeypatch):
    """job(body) runs a stand-in engine through the real runner: its record, how often it ran and what the chat was told."""
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(OJ, "JOBS", {})
    monkeypatch.setattr("engines.forge.tools.qa_summary", lambda files: "")
    monkeypatch.setattr(HB, "FIRST_BEAT_S", 3, raising=False)
    said = []
    monkeypatch.setattr(CK, "stage", lambda text: said.append(text) or True)
    (tmp_path / "P").mkdir()
    outs = []

    def run(body, timeout=30):
        (tmp_path / "engine.py").write_text(HEAD + body)
        monkeypatch.setattr(OJ, "_python_m", lambda: [sys.executable, str(tmp_path / "engine.py")])
        jid, _ = OJ.start("slides", "market entry deck for the board", [], tmp_path / "P", scope="chat-hang")
        outs.append(OJ.JOBS[jid]["out"])
        OJ.run(jid, timeout=timeout)
        j = OJ.JOBS[jid]
        return j, len((j["out"] / "runs.txt").read_text().splitlines()), said
    run.outs = outs
    yield run
    for o in outs:                                                 # a test that failed leaves none of its own programs
        for p in _left(o):
            os.kill(p, signal.SIGKILL)


# ---- the watch itself ----------------------------------------------------------------------------------------------------
def test_no_first_beat_is_a_reason_after_its_limit_and_not_before(tmp_path, monkeypatch):
    monkeypatch.setattr(HB, "FIRST_BEAT_S", 100, raising=False)
    clock = Clock()
    w = HB.Watch(tmp_path, clock)
    for t in (0, 50, 99):
        clock.t = t
        assert w.look() == ""
    clock.t = 101
    assert w.look() and "101 s" in w.look()


def test_the_limit_is_about_two_minutes():
    assert 60 <= HB.FIRST_BEAT_S <= 300


def test_a_late_first_beat_a_wait_for_a_place_and_a_sleeping_laptop_are_no_hang(tmp_path, monkeypatch):
    monkeypatch.setattr(HB, "FIRST_BEAT_S", 100, raising=False)
    clock = Clock()
    clock.t = 900                                                  # it waited 15 minutes for its place: not its own time
    w = HB.Watch(tmp_path, clock)
    assert w.look() == ""
    clock.t = 999
    assert w.look() == ""
    (tmp_path / HB.HEARTBEAT).write_text(json.dumps({"ts": 1.0, "stage": "", "stage_at": 0}))
    assert w.look() == ""
    clock.t = 1050                                                 # past the limit, and it is alive
    assert w.look() == ""
    c = OJ.AwakeClock()                                            # eight hours asleep count as one short step
    asleep = HB.Watch(tmp_path / "other", c)
    c.last -= 8 * 3600
    assert asleep.look() == ""


# ---- real engines ----------------------------------------------------------------------------------------------------------
def test_an_engine_that_never_shows_life_is_ended_and_started_once_more(job):
    j, runs, said = job(HANG)
    assert j.get("exit_why") != "timeout", "nothing but the job's own time limit ended it"
    assert runs == 2, runs
    assert _left(j["out"]) == []
    assert j["error"].startswith("The deck could not be finished") and "computer" not in j["error"], j["error"]
    told = [s for s in said if "stopped answering" in s]
    assert len(told) == 1 and "again" in told[0], said


def test_the_second_start_makes_the_deck(job, tmp_path):
    j, runs, said = job("if n == 1:\n    " + HANG.replace("\n", "\n    ").rstrip() + "\n" + DECK)
    assert runs == 2 and not j.get("error") and list((tmp_path / "P").glob("*.pptx"))
    assert [s for s in said if "stopped answering" in s] and _left(j["out"]) == []


def test_a_build_that_hangs_after_a_finished_step_is_started_once_more_not_twice(job, monkeypatch):
    monkeypatch.setattr(HB, "FROZEN_S", 3)
    j, runs, _ = job(STEP + BEAT + HANG, timeout=60)
    assert runs == 2, f"{runs} runs"
    assert _left(j["out"]) == [] and j["error"]


def test_a_build_the_computer_ended_keeps_its_two_restarts(job):
    j, runs, said = job(STEP + "os._exit(137)\n")
    assert runs == 1 + OJ.RESUMES and j["error"]
    assert not [s for s in said if "stopped answering" in s]


def test_a_slow_start_that_lives_is_left_alone(job, monkeypatch):
    monkeypatch.setattr(HB, "FIRST_BEAT_S", 14, raising=False)
    j, runs, _ = job("import time; time.sleep(8)\n" + BEAT + "time.sleep(1)\n" + DECK)
    assert runs == 1 and not j.get("error") and j["result"]["ok"]


@pytest.mark.skipif(os.name == "nt", reason="ends a server with SIGKILL")
def test_the_app_closing_in_between_does_not_give_it_another_go(job, tmp_path):
    (tmp_path / "engine.py").write_text(HEAD + HANG)
    (tmp_path / "server.py").write_text(SERVER)
    server = subprocess.Popen([sys.executable, str(tmp_path / "server.py"), str(APP), str(tmp_path)],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    runs = lambda: sum(len(f.read_text().splitlines()) for f in (tmp_path / "home").rglob("runs.txt"))  # noqa: E731
    try:
        end = time.time() + 30
        while runs() < 2 and time.time() < end:
            time.sleep(0.2)
        job.outs += [f.parent for f in (tmp_path / "home").rglob("runs.txt")]
        assert runs() == 2, "the first hang was not ended"
        time.sleep(0.5)                                            # (the record of the second start is written)
    finally:
        server.kill()
        server.wait()
    rec = json.loads(next((tmp_path / "home").rglob("job.json")).read_text())
    jid = OJ.adopt(rec)                                            # the app opens again
    done = threading.Event()
    end = time.time() + 40
    while not (OJ.JOBS.get(jid) or {}).get("done") and time.time() < end:
        done.wait(0.2)
    assert OJ.JOBS[jid].get("done"), "taken up, and never ended"
    assert runs() == 2 and OJ.JOBS[jid]["error"] and _left(rec["out"]) == []
