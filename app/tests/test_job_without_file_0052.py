"""A build that ends without its file is a failure the user is told about, never "done" (0.0.52, issue 5).

LibreOffice killed during a deck build: the job ended done, with an empty result, no file and no error. It is run once
more in a fresh LibreOffice, and if there is still no file it ends with a sentence the chat shows."""
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from meshpool_harness import checkpoint as CP  # noqa: E402
from meshpool_harness import job_notices as JN  # noqa: E402
from meshpool_harness.agent import office_jobs as OJ  # noqa: E402
from test_wf_ui018 import _fake_chat, app, page  # noqa: E402,F401

ROOT = Path(__file__).resolve().parents[2]
LO_SAID = "The deck could not be finished because LibreOffice stopped. Try again."
LO_FAIL = ("print(json.dumps({'ok': False, 'steps': [{'engine': 'slides', 'ok': False, 'artifacts': [], "
           "'reason': 'LibreOffice stopped with exit code 137'}]}))\n")
DECK = ("from pptx import Presentation\np = os.path.join(out, 'plan.pptx'); Presentation().save(p)\n"
        "print(json.dumps({'ok': True, 'steps': [{'engine': 'slides', 'ok': True, 'artifacts': [p], 'answer': 'ok'}]}))\n")


@pytest.fixture()
def job(tmp_path, monkeypatch):
    """job(body, engine) runs a stand-in engine through the real runner; returns its record and how often it ran."""
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(OJ, "JOBS", {})
    monkeypatch.setattr("engines.forge.tools.qa_summary", lambda files: "")
    project = tmp_path / "P"
    project.mkdir()

    def run(body, engine="slides", scope="chat-nofile", **mark):
        script = tmp_path / "engine.py"
        script.write_text(
            "import json, os, sys\nsys.path.insert(0, %r)\nout = sys.argv[sys.argv.index('--out') + 1]\n"
            "log = os.path.join(out, 'runs.txt')\n"
            "open(log, 'a').write(' '.join([os.environ.get(k, '-') for k in "
            "('MH_RESUME', 'MH_LO_SHARED', 'MH_LO_RESIDENT')]) + '\\n')\n"
            "n = len(open(log).readlines())\n" % str(ROOT / "app") + body)
        monkeypatch.setattr(OJ, "_python_m", lambda: [sys.executable, str(script)])
        jid, _ = OJ.start(engine, "market entry deck for the board", [], project, scope=scope)
        OJ.JOBS[jid].update(mark)
        OJ.run(jid, timeout=120)
        j = OJ.JOBS[jid]
        return jid, j, (j["out"] / "runs.txt").read_text().splitlines()
    run.project = project
    return run


@pytest.mark.parametrize("body", ["sys.exit(0)\n", "os._exit(137)\n"], ids=["ended-quietly", "killed-before-a-step"])
def test_a_job_that_ends_with_no_file_is_retried_once_then_reported_as_failed(job, body):
    jid, j, runs = job(body, bg=True)
    assert len(runs) == 2, runs
    assert j["error"].startswith("The deck could not be finished") and j["error"].endswith("Try again.")
    rec = json.loads((j["out"] / "job.json").read_text())
    assert rec["outcome"]["ok"] is False and rec["outcome"]["error"] == j["error"]
    note = JN.pending("chat-nofile")[-1]
    assert note["ok"] is False and note["text"] == j["error"]
    text, failed = OJ.report(jid)
    assert failed and j["error"] in text and "Call the same tool again" not in text, text


def test_libreoffice_stopping_twice_ends_with_the_sentence_that_names_it(job):
    jid, j, runs = job(LO_FAIL)
    assert len(runs) == 2 and j["error"] == LO_SAID
    text, failed = OJ.report(jid)
    assert failed and LO_SAID in text, text


def test_the_second_run_gets_a_fresh_libreoffice_and_its_deck_is_delivered(job):
    jid, j, runs = job("if n == 1:\n    " + LO_FAIL + "    sys.exit(1)\n" + DECK)
    assert len(runs) == 2 and runs[1].split()[1:] == ["0", "0"], runs      # no kept or shared LibreOffice
    assert runs[1].split()[0] == "-", runs                                 # nothing was finished: from the start
    assert not j.get("error") and j["result"]["ok"] and list(job.project.glob("*.pptx"))
    assert not OJ.report(jid)[1]


def test_the_second_run_keeps_the_finished_steps(job):
    _, j, runs = job("from meshpool_harness import checkpoint as CP\nCP.Checkpoint(out).put('research', {})\n"
                     "if n == 1:\n    " + LO_FAIL + "    sys.exit(1)\n" + DECK)
    assert [r.split()[0] for r in runs] == ["-", "1"], runs               # paid model work is not done twice
    assert not j.get("error")


def test_a_crash_the_engine_never_mentions_is_still_put_down_to_libreoffice(job):
    _, j, runs = job("from meshpool_harness import heartbeat as HB, incidents as IN\nHB.start()\n"
                     "IN.record('libreoffice', 'crash', 'convert', msg='exit 137', recovered=True)\nos._exit(137)\n")
    assert len(runs) == 2 and j["error"] == LO_SAID


def test_a_file_saved_by_an_engine_that_said_nothing_is_delivered_as_a_draft(job):
    jid, j, runs = job("from pptx import Presentation\nPresentation().save(os.path.join(out, 'plan.pptx'))\nsys.exit(0)\n")
    assert len(runs) == 1 and not j.get("error") and list(job.project.glob("*.pptx"))
    assert "draft" in OJ.report(jid)[0]


def test_an_engines_own_error_is_failed_but_not_run_again(job):
    _, j, runs = job("raise ValueError('bad input')\n")
    assert len(runs) == 1 and j["error"] == "The deck could not be finished."


def test_the_agent_is_told_the_reason_and_not_to_run_the_same_request_again(job):
    """It read "Why: error. Call the same tool again once": a second run at the user's cost, to the same end."""
    jid, _, _ = job(_own_answer("error", "Board.pptx has 5 slides; there is no slide 9."))
    text, failed = OJ.report(jid)
    assert failed and "there is no slide 9." in text and "Do not send the same request again" in text, text
    assert "Call the same tool again once" not in text
    jid, _, _ = job("raise ValueError('bad input')\n", scope="chat-other")               # no reason of its own: as before
    assert "Call the same tool again once" in OJ.report(jid)[0]


def _own_answer(reason, answer):
    return ("print(json.dumps({'ok': False, 'steps': [{'engine': 'slides', 'ok': False, 'artifacts': [], 'reason': "
            f"{reason!r}, 'answer': {answer!r}}}]}}))\n")


def test_an_engines_own_answer_is_shown(job):
    """Seen by the reviewer: "Board.pptx has 5 slides; there is no slide 9." reached the user as "could not be finished"."""
    _, j, runs = job(_own_answer("error", "Board.pptx has 5 slides; there is no slide 9."))
    assert len(runs) == 1
    assert j["error"] == "The deck could not be finished: Board.pptx has 5 slides; there is no slide 9."
    assert JN.pending("chat-nofile") == [] and OJ.failed_jobs("chat-nofile", 0)[0]["error"] == j["error"]


@pytest.mark.parametrize("reason,answer,shown", [
    ("error", "/home/u/My Work/Q3 board.pptx has no slides to redesign.", ": Q3 board.pptx has no slides to redesign."),
    ("error", "C:\\Users\\u\\Board.pptx has no slides to redesign.", ": Board.pptx has no slides to redesign."),
    ("error", "Board.pptx now has 6 slides but its plan has 5. Use add_slides to build the slide again. Tell the user "
     "that.", ": Board.pptx now has 6 slides but its plan has 5."),
    ("error", "Board.pptx could not be opened to redesign it (PackageNotFoundError).",
     ": Board.pptx could not be opened to redesign it."),
    ("State the loan amount, e.g. 'a $10m term loan'; I will not assume one.", "",
     ": State the loan amount, e.g. 'a $10m term loan'; I will not assume one."),
    ("The slides engine stopped on an error: KeyError: 'title'", "", "."),
    ("error", "Traceback (most recent call last):\n  File \"/x/build.py\", line 3, in go\nValueError: no title", "."),
    ("error", "The work folder /root/.local/share/x is full.", "."),
    ("error", '{"error": {"code": 500}}', "."),
    ("exit code 1", "", "."),
    ("budget", "", "."),
    ("turn cap 40; no workbook saved", "Stopped at the turn cap 40 before any workbook was saved; nothing to deliver. Run "
     "again with a larger turn budget (MH_SHEETS_MAX_TURNS) or a narrower request.", "."),
    ("model stopped calling tools; no workbook saved", "The model stopped calling tools before it called finish, and no "
     "workbook was saved; nothing to deliver.", "."),
    ("need_context; no workbook saved", "", "."),
    ("done; no workbook saved", "", "."),
    ("exceeded retry limit, last status: 504 Gateway Timeout", "", "."),                 # the service's, not the engine's
])
def test_only_the_plain_words_of_an_engines_answer_are_shown(reason, answer, shown):
    j = {"engine": "slides", "out": Path("/nowhere"), "root": None, "returncode": 1, "stderr": "", "delivered": [],
         "result": {"ok": False, "steps": [{"ok": False, "artifacts": [], "reason": reason, "answer": answer}]}}
    assert OJ._why_no_file(j) == "The deck could not be finished" + shown


def test_a_question_and_a_stop_are_not_failures(job):
    _, j, runs = job("print(json.dumps({'ok': False, 'steps': [{'ok': False, 'artifacts': [], 'reason': "
                     "'needs an answer', 'answer': 'Which year?'}]}))\n", engine="sheets")
    assert len(runs) == 1 and not j.get("error")
    j = {"engine": "slides", "stopped": True, "result": {}, "out": Path("."), "root": None}
    assert OJ._why_no_file(j) == ""


def test_an_adopted_job_is_retried_and_failed_the_same_way(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(OJ, "JOBS", {})
    out = tmp_path / "job"
    out.mkdir()
    script = tmp_path / "engine.py"
    script.write_text("import json\nopen('runs.txt', 'a').write('x')\n" + LO_FAIL)
    (out / ".engine-stdout.txt").write_text(subprocess.run([sys.executable, str(script)], cwd=out, capture_output=True,
                                                           text=True).stdout)
    jid = OJ.adopt({"id": "nofile01", "engine": "slides", "scope": "chat-ad", "request": "deck", "paths": [],
                    "started": time.time(), "done": 0, "server_pid": 0, "job_pid": 0, "out": str(out),
                    "root": str(tmp_path), "build_no": 1, "cmd": [sys.executable, str(script)], "resumes": 0})
    assert jid and OJ.JOBS[jid]["event"].wait(60)
    assert (out / "runs.txt").read_text() == "xx" and OJ.JOBS[jid]["error"] == LO_SAID


@pytest.mark.parametrize("retried", [False, True])
def test_a_build_lost_with_its_server_before_its_first_step_is_started_again_once(tmp_path, monkeypatch, retried):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(OJ, "JOBS", {})
    monkeypatch.setattr("engines.forge.tools.qa_summary", lambda files: "")
    out = tmp_path / "job"
    out.mkdir()
    script = tmp_path / "engine.py"
    script.write_text("import json, os\nout = %r\n" % str(out) + DECK)
    jid = OJ.adopt({"id": "lost0001", "engine": "slides", "scope": "chat-l", "request": "deck", "paths": [],
                    "started": time.time(), "done": 0, "server_pid": 0, "job_pid": 0, "out": str(out),
                    "root": str(tmp_path), "build_no": 1, "cmd": [sys.executable, str(script)], "resumes": 0,
                    "retried": retried}, restart=True)
    if retried:                                        # the same end twice: not started forever
        assert jid == ""
        return
    assert jid and OJ.JOBS[jid]["event"].wait(60)
    assert OJ.JOBS[jid]["result"]["ok"] and [p for p in OJ._made(OJ.JOBS[jid]) if p.suffix == ".pptx"]


def test_a_build_ended_because_the_app_quits_is_not_started_again(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(OJ, "JOBS", {})
    jid = OJ.new_job("slides", "deck", [], tmp_path, scope="chat-q")
    OJ.JOBS[jid]["cmd"] = [sys.executable, "-c", "import time; open('runs.txt', 'a').write('x'); time.sleep(60)"]
    t = threading.Thread(target=OJ.run, args=(jid,), daemon=True)
    t.start()
    runs = OJ.JOBS[jid]["out"] / "runs.txt"
    for _ in range(200):
        if runs.is_file() and runs.read_text():
            break
        time.sleep(0.05)
    OJ.kill_jobs()
    t.join(20)
    assert not t.is_alive() and runs.read_text() == "x"
    assert OJ.JOBS[jid]["error"] == "The deck could not be finished because meshpool was closed. Try again."


def _record(jid):
    return json.loads((OJ.JOBS[jid]["out"] / "job.json").read_text())


def test_quitting_while_a_build_starts_is_not_lost(tmp_path, monkeypatch):
    """The record the runner writes as the engine starts was made before the quit and written after it: the next start
    read "not quit" and ran the build again."""
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(OJ, "JOBS", {})
    jid = OJ.new_job("slides", "deck", [], tmp_path, scope="chat-q")
    OJ.JOBS[jid]["cmd"] = [sys.executable, "-c", "import time; time.sleep(60)"]
    real, made = json.dumps, threading.Event()

    def slow(o, *a, **k):
        text = real(o, *a, **k)
        if threading.current_thread() is t and isinstance(o, dict) and o.get("job_pid") and not o.get("quit"):
            made.set()
            time.sleep(0.6)
        return text
    monkeypatch.setattr(json, "dumps", slow)
    monkeypatch.setattr(OJ, "_finish", lambda i: OJ.JOBS[i]["event"].set())          # the app is gone before this
    t = threading.Thread(target=OJ.run, args=(jid,), daemon=True)
    t.start()
    assert made.wait(20)
    OJ.kill_jobs()
    t.join(20)
    assert not t.is_alive() and _record(jid)["quit"] is True


@pytest.mark.parametrize("steps", [0, 1])
def test_an_engine_still_ending_at_the_next_start_was_ended_by_the_quit_too(tmp_path, monkeypatch, steps):
    """meshpool opened again at once (an update): the killed engine is still there for a moment. Its end was read as a
    loss, and the build the user had quit ran again."""
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(OJ, "JOBS", {})
    monkeypatch.setattr("engines.forge.tools.qa_summary", lambda files: "")
    out = tmp_path / "job"
    out.mkdir()
    if steps:
        CP.Checkpoint(out).put("research", {})
    script = tmp_path / "engine.py"
    script.write_text("import json, os\nout = %r\nopen(os.path.join(out, 'runs.txt'), 'a').write('x')\n" % str(out) + DECK)
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1.5)"])
    threading.Thread(target=p.wait, daemon=True).start()
    jid = OJ.adopt({"id": f"ending0{steps}", "engine": "slides", "scope": "chat-e", "request": "deck", "paths": [],
                    "started": time.time(), "done": 0, "server_pid": 0, "job_pid": p.pid, "out": str(out),
                    "job_ctime": OJ._job_ctime({"pid": p.pid}), "root": str(tmp_path), "build_no": 1, "quit": True,
                    "cmd": [sys.executable, str(script)], "resumes": 0}, restart=True)
    assert jid and p.poll() is None and OJ.JOBS[jid]["event"].wait(60)
    if steps:
        assert (out / "runs.txt").read_text() == "x" and OJ.JOBS[jid]["result"]["ok"]
    else:
        assert not (out / "runs.txt").exists(), "started again"
        assert OJ.JOBS[jid]["error"] == "The deck could not be finished because meshpool was closed. Try again."


def test_quitting_reaches_a_build_that_waits_and_an_engine_that_starts_just_then(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(OJ, "JOBS", {})
    monkeypatch.setattr(OJ, "_PROCS", set())
    waits = OJ.new_job("slides", "deck", [], tmp_path, scope="chat-q")
    OJ.kill_jobs()                                                                   # no engine runs yet
    assert _record(waits)["quit"] is True
    jid, real = OJ.new_job("slides", "second deck", [], tmp_path, scope="chat-q"), subprocess.Popen
    OJ.JOBS[jid]["cmd"] = [sys.executable, "-c", "import time; time.sleep(60)"]
    started = []

    def quits_first(cmd, *a, **k):
        if cmd == OJ.JOBS[jid]["cmd"]:
            OJ.kill_jobs()                                                           # read its list a moment too early
        p = real(cmd, *a, **k)
        if cmd == OJ.JOBS[jid]["cmd"]:
            started.append(p)
        return p
    monkeypatch.setattr(OJ.subprocess, "Popen", quits_first)
    t = threading.Thread(target=OJ.run, args=(jid,), daemon=True)
    t.start()
    t.join(15)
    alive = [p for p in started if p.poll() is None]
    for p in alive:
        p.kill()
    assert started and not alive and not t.is_alive()


QUIT = """
import os, sys, threading, time
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from meshpool_harness.agent import office_jobs as OJ
tmp, out_at_once = Path(sys.argv[2]), sys.argv[3] == "at once"
jid = OJ.new_job("slides", "deck", [], tmp, scope="chat-quit")
OJ.JOBS[jid]["cmd"] = [sys.executable, str(tmp / "engine.py"), sys.argv[1], str(tmp)]
t = threading.Thread(target=OJ.run, args=(jid,), daemon=True)
t.start()
while not (tmp / "ready").exists():
    time.sleep(0.05)
OJ.kill_jobs()
if not out_at_once:
    t.join(20)
os._exit(0)
"""


@pytest.mark.parametrize("when", ["at once", "after its threads ended"])
@pytest.mark.parametrize("steps", [0, 1])
def test_quitting_ends_a_new_build_and_the_next_start_goes_on_with_one_that_has_finished_steps(tmp_path, monkeypatch,
                                                                                                steps, when):
    """Quitting is the user's own act. A build with nothing finished ends there, says so, and is never started again at
    their cost; one with finished (paid) steps is not started by the app that quits, and the next start goes on."""
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(OJ, "JOBS", {})
    monkeypatch.setattr("engines.forge.tools.qa_summary", lambda files: "")
    (tmp_path / "engine.py").write_text(
        "import json, os, sys, time\nsys.path.insert(0, sys.argv[1])\nout, tmp = os.getcwd(), sys.argv[2]\n"
        "again = os.path.exists(os.path.join(tmp, 'ready'))\n"
        "open(os.path.join(tmp, 'runs.txt'), 'a').write(os.environ.get('MH_RESUME', '-'))\n"
        + ("from meshpool_harness import checkpoint as CP\nCP.Checkpoint(out).put('research', {})\n" if steps else "")
        + "if not again:\n    open(os.path.join(tmp, 'ready'), 'w').close()\n    time.sleep(60)\n" + DECK)
    subprocess.run([sys.executable, "-c", QUIT, str(ROOT / "app"), str(tmp_path), when], timeout=90, check=True)
    assert (tmp_path / "runs.txt").read_text() == "-", "started again by the app that was quitting"
    for jid in OJ.adopt_orphans():
        assert OJ.JOBS[jid]["event"].wait(60)
    rec = json.loads(next((tmp_path / "home").rglob("job.json")).read_text())
    note = JN.pending("chat-quit")
    if steps:
        assert (tmp_path / "runs.txt").read_text() == "-1" and rec["outcome"]["ok"] and rec["delivered"]
    else:
        assert (tmp_path / "runs.txt").read_text() == "-", "started again at the next start"
        said = "The deck could not be finished because meshpool was closed. Try again."
        assert rec["done"] and rec["outcome"]["error"] == said and [n["text"] for n in note] == [said]


# ------------------------------------------------------------------------------------------------- what the chat shows
def _session(tmp_path, reply="The deck is not ready.", events=()):
    from meshpool_harness.ui import agent_api as A
    s = A.Session.__new__(A.Session)
    s.id, s.lock, s.goal, s.gs, s.cp = "chat-ui5", threading.RLock(), None, None, None
    s.agent, s._stop_req, s.t_turn, s.workdir = type("Ag", (), {})(), False, time.time() - 5, str(tmp_path)
    s.events = [{"type": "user", "text": "make a deck"}, {"type": "assistant", "text": reply}, *events]
    s.emit = s.events.append
    return s


def _ended(name, t=0.0, **outcome):
    d = OJ.scratch_root("chat-ui5") / f"20261221-000000-slides-{name}"
    d.mkdir(parents=True)
    (d / "job.json").write_text(json.dumps({
        "id": name, "engine": "slides", "done": time.time() + t, "started": time.time() - 3,
        "delivered": [] if outcome.get("error") else ["/x/plan.pptx"], "outcome": outcome}))


def test_the_chat_knows_which_builds_already_ran_twice(job):
    scope = "chat-ui5"
    job(LO_FAIL, scope=scope)
    job("raise ValueError('bad input')\n", scope=scope, engine="sheets")
    assert {r["engine"]: r["retried"] for r in OJ.failed_jobs(scope, 0)} == {"slides": True, "sheets": False}


def test_the_chat_shows_the_error_once_whatever_the_agent_says(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    _ended("bad", ok=False, error=LO_SAID)
    s = _session(tmp_path)
    s._job_failed(0)
    s._job_failed(0)
    assert [e["text"] for e in s.events if e["type"] == "error"] == [LO_SAID]


@pytest.mark.parametrize("case", ["built after", "saved another way", "asks the user", "an older turn"])
def test_no_error_when_the_turn_got_its_deck_or_the_agent_asks(tmp_path, monkeypatch, case):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    _ended("bad", t=-600 if case == "an older turn" else 0, ok=False, error=LO_SAID)
    if case == "built after":
        _ended("good", ok=True)
    s = _session(tmp_path, "Which file did you mean?" if case == "asks the user" else "Here is the deck.",
                 [{"type": "files", "files": [{"name": "plan.pptx"}]}] if case == "saved another way" else [])
    if case == "asks the user":                          # the reader of the reply says so; a "?" at the end used to be enough
        from engines.review import job
        job.save(s.id, {**job._new(), "waits": True})
    s._job_failed(0)
    assert not [e for e in s.events if e["type"] == "error"]


def test_the_deck_the_agent_only_read_does_not_hide_the_failed_build(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    _ended("bad", ok=False, error=LO_SAID)
    s = _session(tmp_path, events=[{"type": "files", "files": [{"name": "brief.pptx", "new": False}]}])
    s._job_failed(0)
    assert [e["text"] for e in s.events if e["type"] == "error"] == [LO_SAID]


def test_the_sentence_is_on_the_page_after_the_turn_ended(page):
    _fake_chat(page, "t-0052-nofile", view={"workdir": page.app["work"]})
    evs = [{"type": "user", "text": "make a deck"}, {"type": "assistant", "text": "Your deck is on its way."},
           {"type": "turn_end"}, {"type": "checkpoint", "turns": []}, {"type": "error", "text": LO_SAID, "job": "a"}]
    got = page.evaluate("""evs => { S.cur.view.turns = []; S.cur.view.state = "idle";
        evs.forEach((e, i) => applyEv({...e, i}));
        return [...document.querySelectorAll("#col .note.bad")].filter(n => n.checkVisibility()).map(n => n.innerText.trim()); }""", evs)
    assert len(got) == 1 and LO_SAID in got[0] and page.errors == [], (got, page.errors)


# ---------------------------------------------------------------------------------------------------- the chaos script
def _chaos():
    sys.path.insert(0, str(ROOT / "testkit"))
    import engine_chaos
    return engine_chaos


def test_the_chaos_run_fails_on_a_job_with_neither_file_nor_error():
    EC = _chaos()
    good = {"job": "a", "request": "r", "done": True, "delivered": ["x.pptx"], "error": "", "stopped": False}
    said = dict(good, job="b", delivered=[], error=LO_SAID)
    quiet = dict(good, job="c", delivered=[])
    rep = {"scenario": "lo", "hung": [], "leftover": {"soffice": [], "engines": []}, "jobs": [good, said]}
    assert EC.problems(rep) == []
    assert "c" in EC.problems(dict(rep, jobs=[good, quiet]))[0]
    assert EC.problems(dict(rep, hung=["a"])) and EC.problems({"scenario": "server", "adopt": {"error": "x"}})
    assert EC.problems({"scenario": "server", "adopt": {"jobs": [quiet]}, "jobs_started": ["c"]})


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="reads /proc")
def test_the_chaos_run_sees_only_its_own_libreoffice(tmp_path, monkeypatch):
    EC = _chaos()
    exe = tmp_path / "soffice.bin"
    exe.symlink_to(os.path.realpath(sys.executable))        # not sleep: on Ubuntu 26.04 it refuses to run under another name
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "mine"))
    ps = [subprocess.Popen([str(exe), "-S", "-E", "-c", "import time; time.sleep(60)"], env=dict(os.environ, MESHPOOL_HOME=h))
          for h in (str(tmp_path / "mine"), str(tmp_path / "another"))]
    try:
        time.sleep(0.5)
        assert [p.poll() for p in ps] == [None, None], "the stand-ins run"
        assert [p.pid for p in ps if p.pid in EC.soffice()] == [ps[0].pid]
    finally:
        for p in ps:
            p.kill()
            p.wait()
