"""0.0.32 review: an engine job's pulse and trace, a stuck engine ended and resumed, the real cause of an ending,
no stale or orphan result for a different request, and a notice when a build ends after its turn."""
import json
import sys
import time
from pathlib import Path

from meshpool_harness import heartbeat as HB
from meshpool_harness import job_notices as JN
from meshpool_harness.agent import office_jobs as OJ

APP = Path(__file__).resolve().parents[1]


class _Clock:
    def __init__(self):
        self.t = 0.0

    def elapsed(self):
        return self.t


def _beat(out, **kw):
    rec = {"ts": time.time(), "stage": "Deck: writing the slides", "stage_at": 1.0, "step": "", "calls": 0,
           "inflight": []}
    rec.update(kw)
    (Path(out) / HB.HEARTBEAT).write_text(json.dumps(rec))


def test_the_watch_tells_frozen_hung_call_and_no_progress_apart_in_awake_seconds(tmp_path, monkeypatch):
    monkeypatch.setattr(HB, "FROZEN_S", 100)
    monkeypatch.setattr(HB, "CALL_HANG_S", 300)
    monkeypatch.setattr(HB, "STAGE_HANG_S", 600)
    clock = _Clock()
    w = HB.Watch(tmp_path, clock)
    assert w.look() == ""                                  # no pulse yet (an old engine): never judged
    _beat(tmp_path, ts=1.0)
    assert w.look() == ""
    clock.t = 99
    assert w.look() == ""
    clock.t = 101                                          # the same pulse for 101 awake seconds: frozen
    assert "stopped responding" in w.look() and "while writing the slides" in w.look()

    clock, w = _Clock(), HB.Watch(tmp_path, _Clock())
    w.clock = clock
    for t in range(0, 320, 10):                            # alive, but one model call never answers
        clock.t = t
        _beat(tmp_path, ts=float(t), calls=1, inflight=[{"id": 7, "role": "writer", "since": 0}])
        why = w.look()
    assert "model call (writer) got no answer" in why

    clock, w = _Clock(), HB.Watch(tmp_path, _Clock())
    w.clock = clock
    for t in range(0, 620, 10):                            # alive, no call, nothing moves: stuck
        clock.t = t
        _beat(tmp_path, ts=float(t))
        why = w.look()
    assert "no progress for 10 min" in why

    clock, w = _Clock(), HB.Watch(tmp_path, _Clock())       # a laptop asleep: the awake clock does not move
    w.clock = clock
    _beat(tmp_path, ts=5.0)
    assert w.look() == ""
    time.sleep(0.01)
    assert w.look() == ""


def test_the_pulse_and_trace_inside_a_job(tmp_path, monkeypatch):
    monkeypatch.setattr(HB, "_ST", dict(HB._ST, out=None, inflight={}, calls=0))
    HB.start(tmp_path)
    HB.stage("Deck: planning the storyline")
    HB.stage("Deck: still building (1:10)")               # the server's wait line is not the engine's stage
    cid = HB.call_start("planner", "m")
    HB._beat()
    hb = HB.read(tmp_path)
    assert hb["stage"] == "Deck: planning the storyline" and hb["inflight"][0]["role"] == "planner"
    HB.call_end(cid, usage={"prompt_tokens": 10, "completion_tokens": 5})
    HB.step("storyline")
    try:
        raise ValueError("bad chart")
    except ValueError as e:
        HB.error(e, "engine:slides")
    rows = [json.loads(x) for x in (tmp_path / HB.TRACE).read_text().splitlines()]
    kinds = [r["kind"] for r in rows]
    assert kinds == ["start", "stage", "call", "step", "error"], kinds
    assert rows[2]["tokens_in"] == 10 and rows[2]["role"] == "planner"
    assert "ValueError: bad chart" in rows[4]["tb"]
    line = HB.progress(tmp_path, time.time() - 70)
    assert line.startswith("still building (1:1") and "planning the storyline" in line


def _engine(tmp_path, body: str) -> Path:
    script = tmp_path / "engine.py"
    script.write_text("import os, sys, json, time\nsys.path.insert(0, %r)\nout = sys.argv[sys.argv.index('--out') + 1]\n"
                      "from meshpool_harness import checkpoint as CP\n"
                      "from meshpool_harness import heartbeat as HB\n"
                      "from meshpool_harness.agent.office_jobs import guard_from_env\nguard_from_env()\n" % str(APP)
                      + body)
    return script


def test_a_hung_engine_is_ended_and_resumed_from_its_last_step(tmp_path, monkeypatch):
    """The first run finishes 'research', then waits on a model call that never answers: the runner ends it within
    the hang limit (not the 30-minute job limit) and the resumed run skips research and finishes."""
    script = _engine(tmp_path, (
        "cp = CP.Checkpoint(out, fp='f')\n"
        "log = open(os.path.join(out, 'runs.txt'), 'a')\n"
        "if cp.get('research') is None:\n"
        "    log.write('ran research\\n'); log.flush(); cp.put('research', {})\n"
        "else:\n"
        "    log.write('kept research\\n'); log.flush()\n"
        "if os.environ.get('MH_RESUME') != '1':\n"
        "    HB.stage('Deck: writing the slides'); HB.call_start('writer', 'm')\n"
        "    time.sleep(600)\n"
        "from pptx import Presentation\n"
        "p = os.path.join(out, 'deck.pptx'); Presentation().save(p)\n"
        "print(json.dumps({'ok': True, 'artifacts': [p], 'steps': [{'engine': 'slides', 'ok': True, 'answer': 'done'}]}))\n"))
    monkeypatch.setattr(OJ, "_python_m", lambda: [sys.executable, str(script)])
    monkeypatch.setattr("engines.forge.tools.qa_summary", lambda files: "")
    monkeypatch.setattr(HB, "CALL_HANG_S", 6)
    monkeypatch.setattr(HB, "BEAT_S", 1.0)
    project = tmp_path / "P"
    project.mkdir()
    t0 = time.time()
    jid, _ = OJ.start("slides", "deck for the hang test", [], project, scope="chat-hang")
    OJ.run(jid, timeout=300)
    j = OJ.JOBS[jid]
    assert time.time() - t0 < 120, "ended by the hang watch, not the job limit"
    runs = (j["out"] / "runs.txt").read_text().split("\n")
    assert runs[:2] == ["ran research", "kept research"], runs
    assert j["resumes"] == 1 and j["result"].get("ok")
    trace = (j["out"] / HB.TRACE).read_text()
    assert '"kind": "hung"' in trace and "got no answer" in trace


def test_an_engine_its_own_guard_ended_is_reported_by_that_cause(tmp_path, monkeypatch):
    j = {"engine": "slides", "returncode": -9, "stderr": "", "exit_why": "deadline"}
    assert not OJ._killed(j) and "time limit" in OJ._stop_cause(j)
    j = {"engine": "slides", "returncode": 1, "stderr": "Traceback (most recent call last):\nKeyError: 'x'"}
    assert OJ._stop_cause(j) == "The engine stopped on an error partway through (KeyError: 'x')"
    j = {"engine": "slides", "returncode": -9, "stderr": "loading fonts\nstarting LibreOffice"}
    assert OJ._killed(j) and "by the computer" in OJ._stop_cause(j)       # log lines, no traceback: a signal


def test_a_revision_is_never_attached_to_a_running_build_or_an_orphan(tmp_path, monkeypatch):
    assert OJ._repeat(OJ._words("board deck for Acme"), OJ._words("make a board deck for Acme please"))
    assert not OJ._repeat(OJ._words("board deck for Acme with 5 slides"), OJ._words("board deck for Acme"))
    assert not OJ._repeat(OJ._words("board deck for Acme in Arabic"), OJ._words("board deck for Acme"))
    assert not OJ._repeat(OJ._words("board deck for Acme 2025"), OJ._words("board deck for Acme 2024"))
    monkeypatch.setattr(OJ, "JOBS", {})
    project = tmp_path / "P"
    project.mkdir()
    out = tmp_path / "orphan"
    out.mkdir()
    OJ.JOBS["orph1"] = {"engine": "slides", "scope": "chat-o", "request": "board deck for Acme", "paths": [],
                        "started": time.time(), "adopted": True, "out": out, "root": project}
    started = []
    monkeypatch.setattr(OJ, "new_job", lambda *a, **k: started.append(a) or "new1")
    assert OJ.start("slides", "make the board deck for Acme", [], project, scope="chat-o") == ("new1", "")
    assert started, "a reworded request is not handed an orphan's build"


def test_an_adopted_job_keeps_its_inputs_as_they_were(tmp_path):
    f = tmp_path / "data.xlsx"
    f.write_bytes(b"x")
    fp = OJ._inputs([str(f)])
    rec = {"paths": [str(f)], "inputs_fp": [list(x) for x in fp]}
    assert OJ._rec_inputs(rec) == fp
    f.write_bytes(b"changed!")
    assert OJ._rec_inputs(rec) != OJ._inputs([str(f)])     # the file changed since: not the same request
    assert OJ._rec_inputs({"paths": [str(f)]}) == [(str(f), None, None)]


def test_a_build_that_ends_after_its_turn_leaves_a_notice(tmp_path, monkeypatch):
    from meshpool_harness import config as C
    monkeypatch.setattr(C, "runs_dir", lambda: tmp_path)
    JN.post("chat-n", "j1", "slides", True, "", [str(tmp_path / "Board.pptx")])
    JN.post("chat-n", "j2", "sheets", False, "the model call timed out", [])
    assert {r["jid"] for r in JN.pending("chat-n")} == {"j1", "j2"} and "chat-n" in JN.recent_scopes()
    JN.ack("chat-n", "j2")
    note = JN.take("chat-n")
    assert "slides build j1 finished (Board.pptx)" in note and "j2" not in note
    assert JN.pending("chat-n") == [] and JN.take("chat-n") == ""
