"""Job-runner holes found by the 0.0.32 audit, each of which lost a build that was otherwise fine."""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness.agent import busy  # noqa: E402
from meshpool_harness.agent import office_jobs as OJ  # noqa: E402


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    saved = dict(OJ.JOBS)
    yield tmp_path
    OJ.JOBS.clear()
    OJ.JOBS.update(saved)


def test_the_engine_deadline_starts_when_the_engine_starts_not_before_the_wait_for_a_slot(tmp_path, monkeypatch):
    seen = {}

    def slow_admit(j, should_stop=None, wait_s=None):
        time.sleep(2.0)                                 # another build held the slot
        return True

    def fake_popen(cmd, **kw):
        seen["at"], seen["deadline"] = time.time(), float(kw["env"]["MH_JOB_DEADLINE"])
        raise RuntimeError("not started in this test")
    monkeypatch.setattr(OJ, "_admit", slow_admit)
    monkeypatch.setattr(OJ.subprocess, "Popen", fake_popen)
    OJ.JOBS["d1"] = {"engine": "slides", "cmd": ["true"], "out": tmp_path, "started": time.time(), "scope": "c",
                     "event": threading.Event(), "env_extra": {"MH_USAGE_TEST": "1"}}
    try:
        OJ.run("d1", timeout=5)
    except RuntimeError:
        pass
    assert seen["deadline"] - seen["at"] > 64.5         # the whole 5 s + 60 s, none of it spent waiting


def test_the_engine_guard_watches_the_app_not_the_apps_launcher(monkeypatch):
    monkeypatch.setattr(OJ, "_PARENT", [0])
    assert OJ._app_pid() == os.getpid()                 # office_task in the app's own process: the app itself
    monkeypatch.setattr(OJ.os, "getppid", lambda: 4242)
    OJ.note_parent()                                    # the office server, started by the app
    assert OJ._app_pid() == 4242


def test_an_adopted_build_holds_its_server_until_it_is_done(tmp_path, monkeypatch):
    eng = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(3)"])
    out = tmp_path / "job"
    out.mkdir()
    monkeypatch.setattr(OJ, "_finish", lambda jid: OJ.JOBS[jid].update(done=time.time()))
    rec = {"id": "adopt1", "out": str(out), "job_pid": eng.pid, "engine": "slides", "scope": "chat-x",
           "request": "r", "started": time.time()}
    assert OJ.adopt(rec) == "adopt1"
    time.sleep(0.5)
    assert busy.held(os.getpid())                       # the idle reaper leaves this server alone
    eng.wait(10)
    t0 = time.time()
    while not OJ.JOBS["adopt1"].get("done") and time.time() - t0 < 10:
        time.sleep(0.2)
    time.sleep(0.3)
    assert OJ.JOBS["adopt1"].get("done") and not busy.held(os.getpid())


def test_a_long_sleep_does_not_expire_a_running_builds_marker():
    assert busy.MAX_S >= 12 * 3600


def test_a_slow_call_with_no_file_is_not_restarted_when_the_folder_changes(tmp_path, monkeypatch):
    """A DCF from SEC data names no file: the key used the project folder's time, which the build itself changes."""
    from meshpool_harness.agent import office_mcp_server as S
    proj = tmp_path / "proj"
    proj.mkdir()
    monkeypatch.setattr(S, "_resolve", lambda f, find=True: proj)
    monkeypatch.setattr(S, "WAIT", 0.2)
    started, gate = [], threading.Event()

    def build(path, **kw):
        started.append(1)
        (proj / "Apple statements.json").write_text("{}")   # the build writes into the folder
        gate.wait(10)
        return "built", False
    first = S._slow("dcf_from_scanned", build, "", company="Apple")
    time.sleep(0.3)
    second = S._slow("dcf_from_scanned", build, "", company="Apple")
    gate.set()
    assert "again with exactly the same arguments" in first[0] and len(started) == 1, (first, second, started)


def test_the_deck_engine_builds_with_the_chats_model(tmp_path):
    """build.py reads its model at import, before engine.py applied --model: decks used the settings' model."""
    code = ("import sys, os; sys.argv=['meshpool','run','x','--engine','nope','--out',sys.argv[1],'--model','chat-model'];"
            "from meshpool_harness import cli; from meshpool_harness.agent import office_jobs as OJ;"
            "cli.run_request=lambda *a, **k: (print('MODEL=' + os.environ.get('MH_MODEL', '')), {'ok': True})[1];"
            "OJ.guard_from_env=lambda: None; cli.main()")
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1]), MH_MODEL="settings-model")
    r = subprocess.run([sys.executable, "-c", code, str(tmp_path)], env=env, capture_output=True, text=True, timeout=120)
    assert "MODEL=chat-model" in r.stdout, (r.stdout[-500:], r.stderr[-1500:])


def test_engines_draw_charts_without_a_window():
    import inspect
    assert 'env.setdefault("MPLBACKEND", "Agg")' in inspect.getsource(OJ._run)


def test_an_engine_killed_after_saving_its_deck_delivers_it_as_a_draft(tmp_path, monkeypatch):
    """The system ended the engine (memory) after deck.pptx was saved: the deck was dropped and the report said
    nothing was saved. It is delivered as a draft, as after a timeout."""
    script = tmp_path / "killed.py"
    script.write_text(
        "import os, sys\n"
        "out = sys.argv[sys.argv.index('--out') + 1]\n"
        "from pptx import Presentation\n"
        "Presentation().save(os.path.join(out, 'deck.pptx'))\n"
        "os._exit(137)\n")                              # ended from outside, no result printed
    monkeypatch.setattr(OJ, "_python_m", lambda: [sys.executable, str(script)])
    monkeypatch.setattr("engines.forge.tools.qa_summary", lambda files: "")
    project = tmp_path / "P"
    project.mkdir()
    jid, _ = OJ.start("slides", "board update deck for the quarter", [], project, scope="chat-k")
    OJ.run(jid, timeout=60)
    text, failed = OJ.report(jid, rel_to=project)
    assert "stopped partway through by the computer" in text and "draft" in text, text
    assert any(p.suffix == ".pptx" for p in project.iterdir())


def test_a_stop_or_an_engine_error_does_not_count_as_a_kill_for_the_rebuild_limit(tmp_path):
    """Two Stops (or two errors) of the same request blocked a third build as if the computer had killed it twice."""
    import time as _t
    from meshpool_harness.agent import office_jobs as OJ
    for marks in ({"stopped": True, "returncode": -15}, {"returncode": None}, {"returncode": 0}):
        ids = []
        for _ in range(2):
            jid = OJ.new_job("slides", "Quarter review deck", [], tmp_path, scope=f"t-{marks}", work=tmp_path / "w")
            OJ.JOBS[jid].update(result={}, stderr="", done=_t.time(), delivered=[], **marks)
            _t.sleep(0.01)
            ids.append(jid)
        assert OJ._lost_again(OJ.JOBS[ids[1]]) == ""


def test_an_update_waits_while_a_build_runs_after_its_chat_went_idle(monkeypatch):
    """An app update restarted the app while a deck still built in the background, so the deck was lost."""
    from meshpool_harness.agent import mcp as M
    from meshpool_harness.agent import office_jobs as OJ
    from meshpool_harness.ui import agent_api as A
    monkeypatch.setattr(A, "LIVE", {})
    monkeypatch.setattr(OJ, "JOBS", {})
    monkeypatch.setattr(M, "building", lambda: True)
    assert A.quiesce() is False
    monkeypatch.setattr(M, "building", lambda: False)
    monkeypatch.setattr(OJ, "JOBS", {"j": {"pid": 123}})
    assert A.quiesce() is False
    monkeypatch.setattr(OJ, "JOBS", {"j": {"pid": 123, "done": 1.0}})
    try:
        assert A.quiesce() is True
    finally:
        A.resume()


def test_a_document_open_in_word_is_saved_beside_it_not_lost(tmp_path, monkeypatch):
    """Windows: re-saving a .docx open in Word raised a raw PermissionError and no file was written."""
    from docx import Document
    from meshpool_harness import fsio as F
    target = tmp_path / "Memo.docx"
    target.write_bytes(b"old")
    real = F._replace

    def locked(src, dst):
        if dst == str(target):
            raise PermissionError(13, "in use")
        real(src, dst)
    monkeypatch.setattr(F, "_replace", locked)
    out = F.save_office(Document(), target, beside_if_locked=True)
    assert out.name == "Memo (2).docx" and out.stat().st_size > 0 and target.read_bytes() == b"old"
    import pytest
    with pytest.raises(PermissionError):
        F.save_office(Document(), target)


def test_no_statement_years_says_what_the_reader_found():
    """With no OCR and no vision model, zero pages were read and the message dropped the reader's own notes."""
    from engines.sheets import scanned as S
    from meshpool_harness.agent import office_mcp_server as O
    fin = S.Financials(path="x.pdf", years=[], cells={})
    fin.notes += ["Page 3 could not be read: no local OCR and no vision model.", ""]
    import pytest
    with pytest.raises(ValueError) as e:
        S.build_spread(fin, "/nonexistent/out.xlsx")
    msg = O._no_years_or("x.pdf", e.value, "")
    assert "no local OCR and no vision model" in msg and "read_document" in msg
