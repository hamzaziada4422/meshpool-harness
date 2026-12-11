"""Resumable engine builds (0.0.32): the journal, the runner's restart of a killed engine, the loop's resume."""
import json
import os
import subprocess
import sys
from pathlib import Path

from meshpool_harness import checkpoint as CP
from meshpool_harness.agent import office_jobs as OJ


def test_the_journal_keeps_finished_steps_and_reads_them_only_when_resuming(tmp_path, monkeypatch):
    monkeypatch.delenv("MH_RESUME", raising=False)
    cp = CP.Checkpoint(tmp_path, fp="a")
    calls = []
    assert cp.step("facts", lambda: calls.append(1) or {"n": 1}) == {"n": 1}
    assert CP.has_journal(tmp_path) and CP.summary(tmp_path) == (1, "facts")
    assert CP.Checkpoint(tmp_path).get("facts") is None                 # a normal build never reads it
    monkeypatch.setenv("MH_RESUME", "1")
    again = CP.Checkpoint(tmp_path, fp="a")
    assert again.step("facts", lambda: calls.append(2) or {"n": 2}) == {"n": 1} and calls == [1]
    with open(tmp_path / CP.DIR / "steps.jsonl", "a") as f:
        f.write('{"step": "half')                                        # killed mid-write: that step is redone
    assert CP.Checkpoint(tmp_path).steps() == ["facts"]
    assert CP.Checkpoint(tmp_path, fp="other").steps() == []             # another request clears the journal


def test_a_step_whose_file_is_gone_is_done_again(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_RESUME", "1")
    f = tmp_path / "deck.pptx"
    f.write_bytes(b"x")
    CP.Checkpoint(tmp_path).put("drawn", {"ok": 1}, files=[f])
    assert CP.Checkpoint(tmp_path).get("drawn") == {"ok": 1}
    f.unlink()
    assert CP.Checkpoint(tmp_path).get("drawn") is None


def _engine(tmp_path, body: str) -> Path:
    script = tmp_path / "engine.py"
    script.write_text("import os, sys, json\nsys.path.insert(0, %r)\nout = sys.argv[sys.argv.index('--out') + 1]\n"
                      "from meshpool_harness import checkpoint as CP\n" % str(Path(__file__).resolve().parents[1])
                      + body)
    return script


def test_an_engine_killed_after_some_steps_is_resumed_from_them(tmp_path, monkeypatch):
    """The computer ended the engine after research and facts: it is run again with MH_RESUME=1, which skips them."""
    script = _engine(tmp_path, (
        "cp = CP.Checkpoint(out, fp='f')\n"
        "log = open(os.path.join(out, 'runs.txt'), 'a')\n"
        "for s in ('research', 'facts', 'slides'):\n"
        "    if cp.get(s) is not None:\n"
        "        log.write('kept ' + s + '\\n'); continue\n"
        "    log.write('ran ' + s + '\\n'); log.flush()\n"
        "    if s == 'slides' and os.environ.get('MH_RESUME') != '1':\n"
        "        os._exit(137)\n"
        "    cp.put(s, {'s': s})\n"
        "from pptx import Presentation\n"
        "p = os.path.join(out, 'deck.pptx'); Presentation().save(p)\n"
        "print(json.dumps({'ok': True, 'artifacts': [p], 'steps': [{'engine': 'slides', 'ok': True, 'answer': 'done'}]}))\n"))
    monkeypatch.setattr(OJ, "_python_m", lambda: [sys.executable, str(script)])
    monkeypatch.setattr("engines.forge.tools.qa_summary", lambda files: "")
    project = tmp_path / "P"
    project.mkdir()
    jid, _ = OJ.start("slides", "board update deck for the resume test", [], project, scope="chat-r")
    OJ.run(jid, timeout=120)
    j = OJ.JOBS[jid]
    runs = (j["out"] / "runs.txt").read_text().split("\n")
    assert runs[:3] == ["ran research", "ran facts", "ran slides"], runs
    assert "kept research" in runs and "kept facts" in runs and runs.count("ran research") == 1, runs
    assert j["resumes"] == 1 and j["result"].get("ok")
    text, failed = OJ.report(jid, rel_to=project)
    assert not failed and "resumed it from its last finished step" in text, text
    assert json.loads((j["out"] / "job.json").read_text())["resumes"] == 1


def test_an_engine_error_with_a_traceback_is_not_resumed(tmp_path, monkeypatch):
    script = _engine(tmp_path, "CP.Checkpoint(out).put('research', {})\nraise ValueError('bad input')\n")
    monkeypatch.setattr(OJ, "_python_m", lambda: [sys.executable, str(script)])
    project = tmp_path / "P"
    project.mkdir()
    jid, _ = OJ.start("slides", "deck from a bad input file", [], project, scope="chat-e")
    OJ.run(jid, timeout=60)
    assert not OJ.JOBS[jid].get("resumes")


def test_a_server_that_finds_a_dead_engine_with_finished_steps_resumes_it(tmp_path, monkeypatch):
    """The server and its engine both died (the app quit): the next server goes on from the journal."""
    script = _engine(tmp_path, (
        "assert os.environ.get('MH_RESUME') == '1'\n"
        "from pptx import Presentation\n"
        "p = os.path.join(out, 'deck.pptx'); Presentation().save(p)\n"
        "print(json.dumps({'ok': True, 'artifacts': [p], 'steps': [{'engine': 'slides', 'ok': True, 'answer': 'ok'}]}))\n"))
    monkeypatch.setattr("engines.forge.tools.qa_summary", lambda files: "")
    monkeypatch.setattr(OJ, "JOBS", {})
    out = tmp_path / "job"
    out.mkdir()
    CP.Checkpoint(out, fp="x").put("research", {})
    rec = {"id": "res0dead", "engine": "slides", "scope": "chat-d", "request": "deck", "paths": [], "started": 1e10,
           "done": 0, "server_pid": 0, "job_pid": 0, "out": str(out), "root": str(tmp_path), "build_no": 1,
           "cmd": [sys.executable, str(script), "run", "deck", "--out", str(out)], "resumes": 0}
    jid = OJ.adopt(rec)
    assert jid == "res0dead"
    assert OJ.JOBS[jid]["event"].wait(60)
    assert OJ.JOBS[jid]["result"].get("ok") and OJ.JOBS[jid]["resumes"] == 1
    out2 = tmp_path / "job2"
    out2.mkdir()
    CP.Checkpoint(out2, fp="x").put("research", {})
    rec.update(id="res1dead", resumes=OJ.RESUMES, out=str(out2))
    assert OJ.adopt(rec) == ""                                          # no restarts left: lost, as before


class _Client:
    def __init__(self, die_at=None):
        self.n, self.die_at, self.seen = 0, die_at, []

    def chat(self, model, messages, tools, **kw):
        self.n += 1
        self.seen.append([m.get("content") for m in messages])
        if self.die_at and self.n == self.die_at:
            raise KeyboardInterrupt("killed")
        if self.n < 3 or (self.die_at is None and self.n < 3):
            call = {"id": f"c{self.n}", "type": "function",
                    "function": {"name": "write_file", "arguments": json.dumps({"path": f"f{self.n}.txt", "content": "x"})}}
            return {"choices": [{"message": {"content": "", "tool_calls": [call]}}], "usage": {}}
        call = {"id": "fin", "type": "function",
                "function": {"name": "finish", "arguments": json.dumps({"answer": "done", "evidence": []})}}
        return {"choices": [{"message": {"content": "", "tool_calls": [call]}}], "usage": {}}


def test_the_agent_loop_resumes_from_its_last_turn(tmp_path, monkeypatch):
    from meshpool_harness.core import loop as L
    from meshpool_harness.core.tools import Workspace
    monkeypatch.setenv("MH_LOOP_CHECKPOINT", "1")
    monkeypatch.delenv("MH_RESUME", raising=False)
    ws = Workspace(str(tmp_path), str(tmp_path / ".run"))
    kw = dict(model="m", profile=None, ws=ws, ctx={"task_id": "t"}, system_text="sys", require_check=False,
              tool_names=["write_file", "finish"])
    first = _Client(die_at=3)
    try:
        L.run("make two files", client=first, **kw)
    except KeyboardInterrupt:
        pass
    assert (tmp_path / "f1.txt").exists() and (tmp_path / "f2.txt").exists()
    monkeypatch.setenv("MH_RESUME", "1")
    second = _Client()
    second.n = 2                                                         # the model is asked for turn 3 only
    res = L.run("make two files", client=second, **kw)
    assert res.ok and res.turns == 3 and second.n == 3, (res.reason, res.turns, second.n)
    assert any("interrupted after step 2" in str(c) for c in second.seen[0])
    lines = (tmp_path / ".run" / "transcript-t.jsonl").read_text().splitlines()
    assert all(json.loads(x) for x in lines)


def test_the_loop_wraps_up_before_the_jobs_deadline(tmp_path, monkeypatch):
    import time
    from meshpool_harness.core import loop as L
    from meshpool_harness.core.tools import Workspace
    monkeypatch.setenv("MH_BUILD_ENDS_MONO", str(time.monotonic() + 100))      # 150 s margin: already past
    ws = Workspace(str(tmp_path), str(tmp_path / ".run"))
    res = L.run("make two files", client=_Client(), model="m", profile=None, ws=ws, ctx={"task_id": "t"},
                system_text="sys", require_check=False, tool_names=["write_file", "finish"])
    assert not res.ok and "time limit" in res.reason and res.turns == 2
    monkeypatch.delenv("MH_BUILD_ENDS_MONO")
    ws = Workspace(str(tmp_path / "b"), str(tmp_path / "b" / ".run"))
    assert L.run("make two files", client=_Client(), model="m", profile=None, ws=ws, ctx={"task_id": "t"},
                 system_text="sys", require_check=False, tool_names=["write_file", "finish"]).ok
