"""Where office engine work lands (persona run: Lina, Maya, Priya). A "Meshpool outputs" folder appeared inside the
user's own folder, with job folders, stale workbook copies, staged copies of her inputs, hidden .run folders with build
scripts, transcripts and logs, and dossier.md. The agent then told the user to delete it herself.

Now a job works in meshpool's own data (the chat's office-jobs folder) and only the deliverable is copied into the
user's folder, under its own name. A job that outlives its tool call returns a "still running" handle; a retry waits
on that build instead of starting a second one, and the file lands once (Lina: make_spreadsheet "timed out" three
times while it kept writing workbooks, and the turn took 45 minutes). Fake engine processes, no model calls."""
from __future__ import annotations

import json
import sys
import textwrap
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness.agent import office_jobs as OJ  # noqa: E402
from meshpool_harness.agent import office_mcp_server as O  # noqa: E402

# A fake sheets engine: what the real one leaves in its folder (the workbook, its build script, a .run folder with a
# transcript and a log, a research dossier and the staged copy of the input), then the result JSON on stdout.
FAKE = textwrap.dedent("""
    import json, os, sys, time
    out = sys.argv[sys.argv.index("--out") + 1]
    time.sleep(float(os.environ.get("FAKE_SLEEP", "0")))
    os.makedirs(os.path.join(out, ".run", "scripts"), exist_ok=True)
    open(os.path.join(out, ".run", "transcript-req-1-sheets.jsonl"), "w").write("{}")
    open(os.path.join(out, ".run", "commands.log"), "w").write("$ python build_workbook.py")
    open(os.path.join(out, ".run", "scripts", "build_workbook.py"), "w").write("print(1)")
    open(os.path.join(out, "dossier.md"), "w").write("# notes")
    open(os.path.join(out, "dossier.json"), "w").write("{}")
    open(os.path.join(out, "sales_2025.csv"), "w").write("staged copy")
    import openpyxl
    wb = openpyxl.Workbook(); wb.active.title = "Summary"; wb.active.append(["Region", "Orders"])
    wb.save(os.path.join(out, "region_summary.xlsx"))
    print(json.dumps({"ok": True, "steps": [{"engine": "sheets", "ok": True, "answer": "Built region_summary.xlsx.",
                                             "artifacts": [os.path.join(out, "region_summary.xlsx")]}]}))
""")


@pytest.fixture()
def fake_engine(tmp_path, monkeypatch):
    script = tmp_path / "fake_engine.py"
    script.write_text(FAKE)
    monkeypatch.setattr(OJ, "_python_m", lambda: [sys.executable, str(script)])
    monkeypatch.setattr("engines.forge.tools.qa_summary", lambda files: "")
    saved = dict(OJ.JOBS)
    OJ.JOBS.clear()
    yield script
    OJ.JOBS.clear()
    OJ.JOBS.update(saved)


@pytest.fixture()
def project(tmp_path):
    p = tmp_path / "LinaData"
    p.mkdir()
    (p / "sales_2025.csv").write_text("order_id,region\n1,North\n")
    return p


def _tree(p: Path) -> set:
    return {str(x.relative_to(p)) for x in p.rglob("*")}


def test_a_sheets_job_in_a_project_folder_leaves_exactly_one_new_file(project, fake_engine):
    before = _tree(project)
    jid, how = OJ.start("sheets", "region summary workbook from sales_2025.csv", [str(project / "sales_2025.csv")],
                        project, scope="chat-lina")
    assert how == ""
    OJ.run(jid, timeout=60)
    text, failed = OJ.report(jid, rel_to=project)
    assert not failed, text
    assert _tree(project) - before == {"region_summary.xlsx"}, sorted(_tree(project) - before)
    assert not (project / "Meshpool outputs").exists()
    out = OJ.JOBS[jid]["out"]
    assert project not in out.parents and (out / ".run" / "commands.log").is_file()   # kept in meshpool's own data
    assert "- region_summary.xlsx" in text and "dossier" not in text and ".run" not in text
    assert OJ._made(OJ.JOBS[jid]) == [(project / "region_summary.xlsx").resolve()]


def test_a_rebuild_replaces_this_chats_own_earlier_file_and_never_the_users(project, fake_engine):
    a, _ = OJ.start("sheets", "region summary", [], project, scope="chat-lina")
    OJ.run(a, timeout=60)
    OJ.report(a)
    b, _ = OJ.start("sheets", "a different summary of regions by month", [], project, scope="chat-lina")
    OJ.run(b, timeout=60)
    OJ.report(b)
    assert sorted(x.name for x in project.glob("region_summary*")) == ["region_summary.xlsx"]
    (project / "region_summary.xlsx").write_bytes(b"opened and saved since")        # still this chat's own file
    c, _ = OJ.start("sheets", "regional summary for the board", [], project, scope="chat-lina")
    OJ.run(c, timeout=60)
    OJ.report(c)
    assert sorted(x.name for x in project.glob("region_summary*")) == ["region_summary.xlsx"]
    assert (project / "region_summary.xlsx").read_bytes() != b"opened and saved since"   # a revision, same file (qa2)
    (project / "board.xlsx").write_bytes(b"the user's own file")                      # not made by this chat: never touched
    assert OJ._own_earlier(project / "board.xlsx", "chat-lina") is False


def test_a_file_open_elsewhere_gets_a_copy_and_the_report_says_so_plainly(project, fake_engine, monkeypatch):
    a, _ = OJ.start("sheets", "region summary", [], project, scope="chat-open")
    OJ.run(a, timeout=60)
    OJ.report(a)
    real = OJ.os.replace
    calls = {"n": 0}

    def locked(src, dst):                                       # the first replace of the existing file is refused
        if str(dst).endswith("region_summary.xlsx") and calls["n"] == 0:
            calls["n"] += 1
            raise PermissionError("in use")
        return real(src, dst)
    monkeypatch.setattr(OJ.os, "replace", locked)
    b, _ = OJ.start("sheets", "a different summary of regions by month", [], project, scope="chat-open")
    OJ.run(b, timeout=60)
    text, _ = OJ.report(b)
    assert (project / "region_summary (2).xlsx").is_file()
    assert "open in another program" in text and "region_summary.xlsx" in text, text


def test_the_report_asks_for_a_short_plain_reply(project, fake_engine):
    a, _ = OJ.start("sheets", "region summary", [], project, scope="chat-short")
    OJ.run(a, timeout=60)
    text, _ = OJ.report(a)
    assert "two to four short plain sentences" in text and "No headings" in text, text


def test_a_slow_job_returns_a_still_running_handle_and_lands_once(project, fake_engine, monkeypatch):
    """make_spreadsheet on a job that outlives the call: "still running" (never a timeout), a retry of the same build
    waits on it instead of starting another, office_job_status gets the result, and the one file lands."""
    monkeypatch.setenv("FAKE_SLEEP", "3")
    monkeypatch.setattr(O, "WAIT", 0.5)
    monkeypatch.setattr(O, "_project", lambda: project)
    before = _tree(project)
    req = "Build region_summary.xlsx from the cleaned sales file: one row per region with order count"
    text, failed = O.make_spreadsheet(req)
    assert not failed and text.startswith("Still working") and "timed out" not in text.lower(), text
    jid = text.split("Job id: ")[1].split(".")[0]
    assert "office_job_status" in text and "Call office_job_status with this id" in text
    assert _tree(project) == before                                        # nothing half-made in her folder
    again, _ = O.make_spreadsheet(req + ", retrying the same request")    # a reworded retry: the same build
    assert f"Job id: {jid}" in again and len(OJ.JOBS) == 1, again
    deadline = time.time() + 60
    while True:
        monkeypatch.setattr(O, "WAIT", 5)
        text, failed = O.office_job_status(jid)
        if not text.startswith("Still working") or time.time() > deadline:
            break
    assert not failed and "region_summary.xlsx" in text, text
    assert _tree(project) - before == {"region_summary.xlsx"}
    assert len(OJ.JOBS) == 1


def test_a_client_that_gives_up_waiting_does_not_stop_the_job(project, fake_engine, monkeypatch):
    """The office client cancels a call it waited too long for ("no reply within 330 s"); that is not the user's
    Stop, so the build goes on and its file lands. A Stop still ends it."""
    from meshpool_harness.agent import mcp_stdio
    ev = threading.Event()
    ev.reason = "no reply within 330 s"
    ev.set()
    mcp_stdio._CALL.cancel = ev
    try:
        assert mcp_stdio.cancel_check()() is True and mcp_stdio.stop_check()() is False
        ev.reason = "cancelled by the user"
        assert mcp_stdio.stop_check()() is True
    finally:
        mcp_stdio._CALL.cancel = None


def test_an_unnamed_document_goes_to_the_top_of_the_folder(project, monkeypatch):
    monkeypatch.setattr(O, "_project", lambda: project)
    monkeypatch.setenv("MH_CLARITY", "0")
    msg, err = O.make_document("# Notes\n\nHello.")
    assert not err and (project / "document.docx").is_file(), msg
    assert not (project / "Meshpool outputs").exists()


def test_office_task_books_the_delivered_file_so_undo_takes_it_back(tmp_path, project, fake_engine, monkeypatch):
    """office_task runs without asking but writes the deliverable into the folder: the turn's checkpoint books it,
    and Undo removes it again (ad27fe76). The job's own files never enter the folder."""
    from meshpool_harness import config as C
    from meshpool_harness.agent import core
    from meshpool_harness.checkpoints import Checkpoints
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MESHPOOL_MCP", str(tmp_path / "none.json"))
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    for k in ("MH_GRADER", "MH_LOOK_REVIEW", "MH_LEARN", "MH_CACHE_FORMULAS", "MH_LEAN_WORK"):
        monkeypatch.setenv(k, "0")
    C.ensure_home()
    call = {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {
        "name": "office_task", "arguments": json.dumps({"engine": "sheets", "request": "region summary workbook"})}}]}
    replies = [call, {"role": "assistant", "content": "Your workbook is region_summary.xlsx."}]

    def fake(self_, base, key, body, stream):
        nxt = replies.pop(0) if replies else {"role": "assistant", "content": "Done."}
        return {"choices": [{"message": nxt, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 10}}, False
    monkeypatch.setattr(core.Agent, "_post", fake)
    before = _tree(project)
    evs = []
    a = core.Agent(str(project), emit=evs.append, mode="auto", profile="work")
    cp = Checkpoints(str(project), tmp_path / "store", mode="journal")
    a.checkpoint = cp
    cp.begin_turn("make the workbook", 1, 0)
    a.send("Make a region summary workbook")
    cp.end_turn()
    ends = [e.get("output") for e in evs if e.get("type") == "tool_end"]
    assert _tree(project) - before == {"region_summary.xlsx"}, ends
    changed = [c["path"] for t in cp.turns() for c in t.get("changed") or []]
    assert changed == ["region_summary.xlsx"], changed
    r = cp.revert_to_before(1)
    assert not (project / "region_summary.xlsx").exists(), r
    assert _tree(project) == before


def test_listing_labels_reads_max_column_once_per_sheet(tmp_path, monkeypatch):
    """Lina's 50,000-row export: the workbook rules asked openpyxl for max_column on every row, and openpyxl works it
    out from every cell each time, so checking the workbook took over ten minutes. Read once per sheet now."""
    import openpyxl
    from openpyxl.worksheet.worksheet import Worksheet
    from engines.forge import validate_xlsx as VX
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Data"
    ws.append(["Region", "Revenue ($)"])
    for i in range(3000):
        ws.append(["North", i])
    calls = {"n": 0}
    real = Worksheet.max_column

    def counted(self):
        calls["n"] += 1
        return real.fget(self)
    monkeypatch.setattr(Worksheet, "max_column", property(counted))
    labels = [VX._label(ws, r) for r in range(1, ws.max_row + 1)]
    assert labels[0] == "Region" and labels[5] == "North"
    assert calls["n"] < 50, calls


def test_a_revision_over_a_hand_edited_file_can_be_undone_to_the_hand_edited_bytes(project, fake_engine, tmp_path,
                                                                                   monkeypatch):
    """Finding A: the revision replaces the chat's own file even after the user edited it by hand, and Undo of that turn
    gives the hand-edited version back, byte for byte."""
    from meshpool_harness.checkpoints import Checkpoints
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    a, _ = OJ.start("sheets", "region summary", [], project, scope="chat-undo")
    OJ.run(a, timeout=60)
    OJ.report(a)
    book = project / "region_summary.xlsx"
    hand = b"edited by hand in Excel, outside meshpool"
    book.write_bytes(hand)
    cp = Checkpoints(str(project), tmp_path / "cp", mode="journal", shared=tmp_path / "shared")
    cp.begin_turn("revise the summary")
    with cp.tool("office_task", {"request": "revise"}):
        b, _ = OJ.start("sheets", "a different summary of regions by month", [], project, scope="chat-undo")
        OJ.run(b, timeout=60)
        OJ.report(b)
    cp.end_turn()
    assert book.read_bytes() != hand and not list(project.glob("region_summary (2)*"))
    cp.revert_to_before(1)
    assert book.read_bytes() == hand


def test_a_build_outlives_its_server_and_the_next_server_delivers_it(project, fake_engine, monkeypatch):
    """A server that crashed or was killed mid-build took the build with it (its engine wrote to the server's pipes
    and ended when the server did). The engine now writes to files in its job folder and outlives the server; the
    next server adopts the job and delivers the file."""
    import os
    import subprocess
    monkeypatch.setenv("FAKE_SLEEP", "2")
    monkeypatch.setattr(O, "_project", lambda: project)
    monkeypatch.setattr(O, "_scope", lambda: "chat-adopt")
    before = _tree(project)
    jid = OJ.new_job("sheets", "Build region_summary.xlsx", [], project, scope="chat-adopt")
    j = OJ.JOBS[jid]
    out_f, err_f = OJ._out_files(j["out"])
    with open(out_f, "wb") as fo, open(err_f, "wb") as fe:     # what run() starts, as a server that then died
        proc = subprocess.Popen(j["cmd"], cwd=str(j["out"]), stdout=fo, stderr=fe, stdin=subprocess.DEVNULL)
    threading.Thread(target=proc.wait, daemon=True).start()    # reaped as launchd would: no zombie after it ends
    j["pid"] = proc.pid
    OJ._write_record(jid)
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    rec_f = Path(j["out"]) / "job.json"
    rec = json.loads(rec_f.read_text())
    rec["server_pid"] = dead.pid                                 # its server is gone
    rec_f.write_text(json.dumps(rec))
    OJ.JOBS.clear()                                              # a new server: empty table
    assert OJ.disk_job("chat-adopt", jid=jid)[0] == "running"
    monkeypatch.setattr(O, "WAIT", 30)
    text, failed = O.office_job_status(jid)                      # it takes the job over and waits for it
    proc.wait(timeout=30)
    assert not failed and "region_summary.xlsx" in text, text
    assert _tree(project) - before == {"region_summary.xlsx"}
    assert json.loads(rec_f.read_text())["done"]
    assert OJ.lost_count("chat-adopt", "sheets", "Build region_summary.xlsx") == 0
    assert os.environ.get("MH_JOB_PARENT") is None


def test_a_build_that_finished_while_no_server_held_it_is_delivered_at_start(project, fake_engine, monkeypatch):
    import subprocess
    monkeypatch.setattr(O, "_project", lambda: project)
    before = _tree(project)
    jid = OJ.new_job("sheets", "Build region_summary.xlsx", [], project, scope="chat-adopt2")
    j = OJ.JOBS[jid]
    out_f, err_f = OJ._out_files(j["out"])
    with open(out_f, "wb") as fo, open(err_f, "wb") as fe:
        subprocess.run(j["cmd"], cwd=str(j["out"]), stdout=fo, stderr=fe, stdin=subprocess.DEVNULL, check=True)
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    rec_f = Path(j["out"]) / "job.json"
    rec = json.loads(rec_f.read_text())
    rec["server_pid"] = dead.pid
    rec_f.write_text(json.dumps(rec))
    OJ.JOBS.clear()
    monkeypatch.setattr(OJ, "scratch_root", lambda scope="": Path(j["out"]).parent)
    assert OJ.adopt(rec) == jid
    assert OJ.JOBS[jid]["event"].wait(30)
    assert _tree(project) - before == {"region_summary.xlsx"}


def test_a_crashed_server_leaves_its_jobs_running(monkeypatch):
    killed = []
    monkeypatch.setattr(OJ, "_PROCS", {object()})
    monkeypatch.setattr("meshpool_harness.agent.mcp.kill_tree", lambda p: killed.append(p))
    monkeypatch.setattr(OJ, "KEEP_JOBS", [True])
    OJ.kill_jobs()
    assert not killed


def test_the_engine_command_starts_python_whatever_the_app_was_started_with(monkeypatch):
    """The Mac app runs as `<python> -m meshpool_harness app`; the engine command was cut from the relaunch command
    (the launcher alone), which left nothing: office_task failed with "No such file or directory: 'run'"."""
    import os
    import subprocess
    monkeypatch.setattr(sys, "argv", ["meshpool", "app", "--desktop"])
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr("meshpool_harness.updater.mac_launcher", lambda: "/Applications/meshpool.app/Contents/MacOS/meshpool",
                        raising=False)
    cmd = OJ._python_m()
    assert cmd and Path(cmd[0]).name.startswith("python") and "run" not in cmd and "app" not in cmd
    r = subprocess.run(cmd + ["--version"], capture_output=True, text=True, timeout=60,
                       env=dict(os.environ, PYTHONPATH=str(OJ.APP)))
    assert r.returncode == 0, r.stderr


def test_stop_in_the_chat_ends_a_build_whose_call_returned_long_ago(project, fake_engine, monkeypatch):
    """Stop reached only a call still in flight: a build left running after its call returned built on, and its file
    landed after the user had stopped the chat."""
    monkeypatch.setenv("FAKE_SLEEP", "30")
    monkeypatch.setattr(OJ, "_STOP_AT", {})
    jid, _ = OJ.start("sheets", "region summary workbook from sales_2025.csv", [str(project / "sales_2025.csv")],
                      project, scope="chat-stop")
    t = threading.Thread(target=OJ.run, args=(jid,), kwargs={"timeout": 60}, daemon=True)
    t0 = time.time()
    t.start()
    time.sleep(1.5)
    assert OJ.stop_scope("chat-other") == 0
    assert OJ.stop_scope("chat-stop") == 1
    t.join(20)
    assert not t.is_alive() and time.time() - t0 < 20
    assert OJ.JOBS[jid]["stopped"] and not (project / "region_summary.xlsx").exists()


def test_a_build_started_after_stop_runs(project, fake_engine, monkeypatch):
    monkeypatch.setattr(OJ, "_STOP_AT", {"chat-stop": time.time() - 5})
    jid, _ = OJ.start("sheets", "region summary workbook from sales_2025.csv", [str(project / "sales_2025.csv")],
                      project, scope="chat-stop")
    OJ.run(jid, timeout=60)
    assert not OJ.JOBS[jid].get("stopped") and (project / "region_summary.xlsx").exists()


def test_stop_reaches_the_office_server_for_this_chat_only():
    from meshpool_harness.agent import mcp as M
    sent = []
    s = M.Server.__new__(M.Server)
    s.spec, s.status = {"chat_id": "chat-a"}, "connected"
    s.t = type("T", (), {"notify": lambda self, m, p=None: sent.append((m, p))})()
    assert s.stop_chat() and sent == [("meshpool/stop_chat", {"chat": "chat-a"})]
    s.spec = {}                                              # a connector the user added: never sent meshpool's notice
    assert not s.stop_chat() and len(sent) == 1


def test_the_office_server_hears_the_stop_notice(monkeypatch):
    import io
    from meshpool_harness.agent import mcp_stdio as MS
    got = []
    monkeypatch.setitem(MS.NOTIFY, "meshpool/stop_chat", got.append)
    lines = ['{"jsonrpc":"2.0","method":"meshpool/stop_chat","params":{"chat":"chat-a"}}\n',
             '{"jsonrpc":"2.0","method":"meshpool/unknown","params":{}}\n']
    monkeypatch.setattr(MS, "_protocol_streams", lambda: (iter(lines), io.StringIO()))
    MS.serve("t", {})
    assert got == [{"chat": "chat-a"}]


def test_a_file_that_cannot_be_saved_is_said_and_leaves_no_part_file(project, fake_engine, monkeypatch):
    import errno
    import shutil

    def full(src, dst, *a, **k):
        Path(dst).write_bytes(b"half")
        raise OSError(errno.ENOSPC, "No space left on device")
    jid, _ = OJ.start("sheets", "region summary workbook from sales_2025.csv", [str(project / "sales_2025.csv")],
                      project, scope="chat-full")
    monkeypatch.setattr(shutil, "copy2", full)
    OJ.run(jid, timeout=60)
    text, failed = OJ.report(jid, rel_to=project)
    assert failed and "NOT SAVED" in text and "the disk is full" in text
    assert not list(project.glob(".*.part")) and not (project / "region_summary.xlsx").exists()
