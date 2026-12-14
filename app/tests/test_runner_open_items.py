"""Job runner open items from the 0.0.32 failure-mode list (R18-R26)."""
import os
import sys
import time
from pathlib import Path

from meshpool_harness.agent import busy
from meshpool_harness.agent import office_jobs as OJ


def test_the_busy_marker_is_found_by_the_key_the_pool_gave_not_by_pid(tmp_path, monkeypatch):
    """Windows venv launcher: the pid the pool watched was not the pid that wrote the marker (R18); the pool and the
    server can see different MESHPOOL_HOME folders (R26)."""
    monkeypatch.setenv("MH_BUSY_KEY", "k123")
    monkeypatch.setenv("MH_BUSY_DIR", str(tmp_path / "b"))
    busy.enter()
    try:
        assert busy.held(999999, "k123", str(tmp_path / "b"))
        assert not busy.held(999999, "other", str(tmp_path / "b"))
    finally:
        busy.leave()
    assert not busy.held(999999, "k123", str(tmp_path / "b"))


def test_an_engine_does_not_inherit_the_servers_busy_key():
    import inspect
    assert 'env.pop("MH_BUSY_KEY", None)' in inspect.getsource(OJ._run)


def test_build_slots_count_other_office_processes(tmp_path, monkeypatch):
    """Each office process counted only its own builds (R22)."""
    monkeypatch.setattr(OJ, "_slot_dir", lambda: tmp_path)
    (tmp_path / str(os.getppid())).write_text("2")
    (tmp_path / "999999").write_text("5")                       # a process that is gone: not counted, removed
    assert OJ._others_busy() == 2 and not (tmp_path / "999999").exists()
    monkeypatch.setattr(OJ, "max_jobs", lambda: 2)
    j = {}
    t0 = time.time()
    assert OJ._admit(j, wait_s=0.5)                             # after its wait it still starts, one at a time here
    assert time.time() - t0 >= 0.4
    OJ._release_slot()
    assert not (tmp_path / str(os.getpid())).exists()


def test_a_reused_pid_does_not_make_a_dead_job_look_alive():
    """R20: the record keeps when the process started; another program with the same pid is not the job."""
    me = os.getpid()
    real = OJ._ctime(me)
    assert real and OJ._rec_alive({"job_pid": os.getppid(), "job_ctime": OJ._ctime(os.getppid())}, "job")
    assert not OJ._rec_alive({"job_pid": os.getppid(), "job_ctime": OJ._ctime(os.getppid()) - 500}, "job")
    assert OJ._rec_alive({"job_pid": os.getppid()}, "job")      # an old record without the time: as before


def test_two_servers_do_not_adopt_the_same_job(tmp_path):
    """R21: a claim by a live server keeps another out; a claim by a dead one is taken over."""
    (tmp_path / ".adopted").write_text(f"{os.getppid()} {OJ._ctime(os.getppid())}")
    assert not OJ._claim(tmp_path)
    (tmp_path / ".adopted").write_text("999999 1")
    assert OJ._claim(tmp_path) and (tmp_path / ".adopted").read_text().split()[0] == str(os.getpid())
    assert OJ._claim(tmp_path)                                  # its own claim again


def test_a_long_request_goes_to_the_engine_in_a_file(tmp_path, monkeypatch):
    """R23: Windows refuses a command line over 32,767 characters."""
    req = "Build a deck. " + "word " * 3000
    jid = OJ.new_job("slides", req, [], tmp_path, scope="chat-long", work=tmp_path / "w")
    cmd = OJ.JOBS[jid]["cmd"]
    assert "--request-file" in cmd and req not in cmd
    assert Path(cmd[cmd.index("--request-file") + 1]).read_text(encoding="utf-8") == req
    from meshpool_harness import cli
    seen = {}
    monkeypatch.setattr(cli, "run_request", lambda request, *a, **k: seen.setdefault("r", request) and {"ok": True})
    monkeypatch.setattr(OJ, "guard_from_env", lambda: None)
    try:
        cli.main(["run", "--request-file", cmd[cmd.index("--request-file") + 1], "--engine", "slides",
                  "--out", str(tmp_path / "o")])
    except SystemExit:
        pass
    assert seen.get("r") == req


def test_a_file_that_was_not_saved_is_copied_again_not_rebuilt(tmp_path, monkeypatch):
    """R24: "NOT SAVED" (a full disk) made the agent call the tool again, which rebuilt the whole deck."""
    project = tmp_path / "P"
    project.mkdir()
    jid = OJ.new_job("slides", "quarterly board deck", [], project, scope="chat-ns", work=tmp_path / "w")
    j = OJ.JOBS[jid]
    from pptx import Presentation
    Presentation().save(j["out"] / "deck.pptx")
    j.update(result={"ok": True, "artifacts": [str(j["out"] / "deck.pptx")], "steps": []}, done=time.time(),
             delivered=[], not_delivered=[("deck.pptx", "the disk is full")], returncode=0)
    again, how = OJ.start("slides", "quarterly board deck", [], project, scope="chat-ns")
    assert again == jid and how == "done"
    assert any(p.suffix == ".pptx" for p in project.iterdir())


def test_a_client_that_gave_up_waiting_does_not_stop_the_build():
    """R25: other clients cancel with "Request timed out"; their builds were killed as if Stop were pressed."""
    from meshpool_harness.agent.mcp_stdio import _timed_out
    assert _timed_out("no reply within 330 s") and _timed_out("MCP error -32001: Request timed out")
    assert not _timed_out("cancelled by the user") and not _timed_out("")
