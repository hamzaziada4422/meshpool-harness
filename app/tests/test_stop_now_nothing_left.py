"""Stop now, wherever the turn is: no program of the turn is left, the turn that was left does nothing more, and the next
message runs once. Real programs; only those these tests started are looked at (each carries MH_TEST_MARK)."""
import contextlib
import io
import json
import os
import random
import re
import shutil
import sys
import threading
import time
from pathlib import Path

import psutil
import pytest

from meshpool_harness import config as C
from meshpool_harness import lo_shared
from meshpool_harness.agent import office_jobs as OJ
from meshpool_harness.agent.core import Agent
from meshpool_harness.core import tools as T
from test_stop_ends_office_runs import _answers, _left, _lines, _nothing_left, mark  # noqa: F401
from test_stop_hangs_up import serve  # noqa: F401
from test_stop_now import (READY, SLIDES, _call, _last_user, _pids, _running, _said, build, chat, hung,  # noqa: F401
                           posix)
from test_ws09_turns import A, idle, mk, wait_for  # noqa: F401
from test_ws17_acp import fake_acp, home  # noqa: F401

pytestmark = posix


# ---- before the first step ------------------------------------------------------------------------------------------------
def test_a_turn_that_hangs_before_its_first_step(chat, monkeypatch, mark):  # noqa: F811
    """An attached file on a drive that does not answer: the agent has not even started."""
    s = chat(("bash", {"command": "sleep 300"}))
    gate, inside, real = threading.Event(), threading.Event(), type(s)._body

    def body(self, text, images):
        if "ledger" in text:
            inside.set()
            gate.wait(40)
        return real(self, text, images)
    monkeypatch.setattr(type(s), "_body", body)
    s.send("Read the ledger")
    assert inside.wait(20)
    s.stop(now=True)
    idle(s, READY)
    assert [e["text"] for e in _said(s, "user")] == ["Read the ledger"]            # kept, and shown once
    assert "before it started" in _said(s, "interrupted")[-1]["text"]
    gate.set()
    _answers(s)
    time.sleep(0.5)
    assert len(s.srv.asked) == 1 and _left(mark) == [], "the message that was stopped ran after all"


# ---- programs that left their command --------------------------------------------------------------------------------------
@pytest.mark.parametrize("cmd", ["sleep 301 & echo started", "setsid nohup sleep 302 >/dev/null 2>&1 & echo started",
                                 "(sleep 303 &) ; echo started"], ids=["server &", "setsid nohup", "a daemon"])
def test_a_program_that_left_its_command(chat, mark, cmd):  # noqa: F811
    """The command is over, its program runs on, and no list of the agent has it: the chat names it."""
    s = chat()
    s.srv.script = lambda n, h: (h.headers_out(), _call(h, "bash", {"command": cmd}) if n == 0 else None)[-1]
    s.send("Start it")
    wait_for(lambda: len(s.srv.asked) == 2, 30, "the command to return")
    assert (there := _left(mark)), "the program was not there to begin with"
    s.stop(now=True)
    idle(s, READY)
    wait_for(lambda: any(str(there[-1].pid) in str(e.get("text")) for e in _said(s, "status")), 10, "the line that names it")
    assert [p.pid for p in _left(mark)] == [p.pid for p in there]


def test_the_same_program_of_an_earlier_turn_runs_on(chat, hung, mark):  # noqa: F811
    s = chat(("bash", {"command": "setsid nohup sleep 304 >/dev/null 2>&1 & echo started"}),
             ("read_file", {"path": "network/ledger.csv"}))
    s.send("Start the preview")
    wait_for(lambda: _said(s, "turn_end") and s.state == "idle", 30, "the first turn")
    assert len(_left(mark)) == 1
    s.send("Read the ledger")
    assert hung.inside.wait(20)
    s.stop(now=True)
    idle(s, READY)
    time.sleep(1.5)
    assert [x[:2] for x in _lines(mark)] == [["sleep", "304"]]
    _answers(s)
    assert len(_left(mark)) == 1


# ---- what comes back late ----------------------------------------------------------------------------------------------------
WRITES = {"write_file": {"path": "plan.md", "content": "new line\n"},
          "edit": {"path": "plan.md", "old": "old line", "new": "new line"}}


@pytest.mark.parametrize("stopped", [True, False], ids=["Stop now", "no Stop"])
@pytest.mark.parametrize("tool", list(WRITES))
def test_a_write_that_comes_back_late_writes_nothing(chat, monkeypatch, A, tool, stopped):  # noqa: F811
    """The step hangs on its read, and would write when the drive answers: in the middle of the next message. The same
    step without a Stop does write."""
    f = A.PROJ / "plan.md"
    f.write_text("old line\n")
    gate, inside, real = threading.Event(), threading.Event(), T.read_src

    def slow(p, *a, **k):
        got = real(p, *a, **k)
        if Path(p).name == "plan.md" and not gate.is_set():
            inside.set()
            gate.wait(40)
        return got
    s = chat((tool, WRITES[tool]))
    s.agent.ws.seen[str(f.resolve())] = T.Workspace._hash("old line\n")
    monkeypatch.setattr(T, "read_src", slow)
    s.send("Change the plan")
    assert inside.wait(20)
    if stopped:
        s.stop(now=True)
        idle(s, READY)
    gate.set()
    if stopped:
        _answers(s)
    else:
        idle(s, 20)
    time.sleep(0.5)
    assert f.read_text() == ("old line\n" if stopped else "new line\n")


def test_a_patch_a_command_and_a_program_of_a_turn_that_was_left(tmp_path):
    """The same for the other ways to change the folder, at the step itself."""
    root = tmp_path / "proj"
    root.mkdir()
    (root / "plan.md").write_text("old line\n")
    ws = T.Workspace(str(root), str(tmp_path / "run"))
    patch = "*** Begin Patch\n*** Update File: plan.md\n@@\n-old line\n+new line\n*** End Patch"
    calls = [lambda: ws.apply_patch(patch), lambda: ws.shell(["apply_patch", patch]), lambda: ws.bash("echo x > made.txt"),
             lambda: ws.bash_start("echo x > made.txt"), lambda: ws.exec_command("echo x > made.txt")]
    ws.left = True
    for call in calls:
        with pytest.raises(T.ToolError):
            call()
    time.sleep(0.3)
    assert [p.name for p in root.iterdir()] == ["plan.md"] and (root / "plan.md").read_text() == "old line\n"
    ws.left = False
    ws.apply_patch(patch)
    ws.bash("echo x > made.txt")
    assert (root / "plan.md").read_text() == "new line\n" and (root / "made.txt").exists()


def test_a_search_that_comes_back_late(chat, monkeypatch):  # noqa: F811
    gate, inside = threading.Event(), threading.Event()

    def search(self, *a, **k):
        inside.set()
        gate.wait(40)
        return "late figures"
    monkeypatch.setattr(T.Workspace, "grep", search)
    s = chat(("grep", {"pattern": "revenue"}))
    s.send("Look for revenue")
    assert inside.wait(20)
    s.stop(now=True)
    idle(s, READY)
    gate.set()
    _answers(s)
    assert "late figures" not in json.dumps(s.srv.asked) + json.dumps(s.events)


def test_a_folder_that_stopped_answering(chat, hung, monkeypatch):  # noqa: F811
    """The new agent reads the folder too. The chat is ready without it, and the next message waits until it is there."""
    s = chat(("read_file", {"path": "network/ledger.csv"}))
    s.send("Read the ledger")
    assert hung.inside.wait(20)
    gate, real = threading.Event(), Agent.__init__

    def init(self, *a, **k):
        gate.wait(40)
        return real(self, *a, **k)
    monkeypatch.setattr(Agent, "__init__", init)
    s.stop(now=True)
    idle(s, READY)
    s.send("Capital?")
    time.sleep(0.5)
    assert s.state == "working" and len(s.srv.asked) == 1                          # not on the agent that was left
    s.stop()                                                                        # and this wait can be stopped as well
    idle(s, READY)
    gate.set()
    _answers(s)


# ---- LibreOffice, for real ---------------------------------------------------------------------------------------------------
@pytest.mark.skipif(not (shutil.which("soffice") and sys.platform.startswith("linux")), reason="needs LibreOffice on Linux")
@pytest.mark.parametrize("shared", ["0", "1"], ids=["one-off", "kept warm"])
def test_libreoffice_on_a_large_table_in_arabic(chat, monkeypatch, A, mark, shared):  # noqa: F811
    """120,000 rows, a file with an Arabic name, Stop now in the middle, and the next message at once."""
    monkeypatch.setenv("MH_LO_SHARED", shared)
    monkeypatch.setenv("MH_LO_NEED_MB", "0")
    monkeypatch.delenv("MH_LO_SHARED_DIR")
    with open(A.PROJ / "المبيعات 2026.csv", "w", encoding="utf-8") as f:
        f.writelines(f"{i},منتج {i % 90},{i * 7 % 1000}\n" for i in range(120_000))
    s = chat(("bash", {"command": "soffice --headless --convert-to pdf 'المبيعات 2026.csv'"}))
    s.send("حوّل ملف المبيعات إلى PDF")
    wait_for(lambda: any("soffice.bin" in " ".join(x) for x in _lines(mark)), 40, "LibreOffice")
    time.sleep(1.5)
    assert s.state == "working"
    t0 = time.time()
    s.stop(now=True)
    s.send("Capital? بالعربية من فضلك")
    wait_for(lambda: [e for e in _said(s, "assistant") if e["text"] == "Paris."] and s.state == "idle", 20, "the answer")
    assert time.time() - t0 < 2 * READY
    assert _nothing_left(mark) == []
    time.sleep(1.0)
    assert not list(A.PROJ.rglob("*.pdf")) and [e["text"] for e in _said(s, "user")][1:] == ["Capital? بالعربية من فضلك"]
    assert len([1 for i in range(len(s.srv.asked)) if "Capital?" in _last_user(s.srv, i)]) == 1


@pytest.mark.skipif(not (shutil.which("soffice") and sys.platform.startswith("linux")), reason="needs LibreOffice on Linux")
@pytest.mark.parametrize("now", [True, False], ids=["Stop now", "Stop"])
def test_stop_in_one_chat_leaves_another_chats_libreoffice_alone(chat, monkeypatch, A, mark, now):  # noqa: F811
    """Two chats convert a file at the same time, with the LibreOffice that is kept warm. Each chat's commands have a temporary
    folder of their own, and that LibreOffice lives in it."""
    monkeypatch.setenv("MH_LO_SHARED", "1")
    monkeypatch.setenv("MH_LO_NEED_MB", "0")
    monkeypatch.delenv("MH_LO_SHARED_DIR")
    for name in ("one", "two"):
        (A.PROJ / f"{name}.csv").write_text("".join(f"{i},item {i % 90},{i * 7 % 1000}\n" for i in range(120_000)), encoding="utf-8")

    def runs(s):
        own, out = str(s.agent.ws.__dict__.get("_scratch_dir") or "no folder yet"), []
        for p in _left(mark):
            with contextlib.suppress(psutil.Error):
                if "soffice.bin" in " ".join(p.cmdline()) and own in str(p.environ().get("TMPDIR")):
                    out.append(p.pid)
        return out
    monkeypatch.setattr(C, "bundled_python", lambda *a, **k: sys.executable)          # `soffice` in the shell is meshpool's, as in the app
    monkeypatch.setenv("PATH", C.office_launcher_dir() + os.pathsep + os.environ["PATH"])
    chats = []
    for name in ("one", "two"):
        s = chat(("bash", {"command": f"soffice --headless --convert-to pdf {name}.csv"}))
        s.send(f"Turn {name}.csv into a PDF")
        wait_for(lambda s=s: runs(s), 60, "LibreOffice")
        chats.append(s)
    one, two = chats

    def warm(s):
        """The LibreOffice that is kept warm converts a file, and has started up: in a new profile it ends and starts itself once
        more, a third of a second after its first start, and for a moment there is none."""
        return [f for f in Path(s.agent.ws.__dict__["_scratch_dir"]).glob("meshpool-lo-*/*/client") if lo_shared._ready(f.parent)]
    wait_for(lambda: all(runs(s) and warm(s) for s in chats), 30, "both chats' LibreOffice that is kept warm (without it this tests nothing)")
    assert one.state == two.state == "working"
    one.stop(now=now)
    idle(one, 2 * READY)
    wait_for(lambda: not runs(one), 10, "the stopped chat's LibreOffice to end")
    assert runs(two)
    idle(two, 150)
    assert (A.PROJ / "two.pdf").read_bytes()[:4] == b"%PDF" and not (A.PROJ / "one.pdf").exists()
    assert all(e["ok"] for e in _said(two, "tool_end"))


# ---- an agent from outside, and the terminal ----------------------------------------------------------------------------------
def test_an_outside_agent_that_does_not_answer_a_cancel(fake_acp, monkeypatch, mark):  # noqa: F811
    from meshpool_harness import harnesses as HR
    from meshpool_harness.ui import agent_api
    _, calls, manifest = fake_acp
    monkeypatch.setenv("FAKE_CANCEL_DELAY", "30")
    monkeypatch.setenv("MH_AUTO_RESUME", "0")
    HR.add(json.dumps({k: manifest[k] for k in ("id", "name", "mode", "command", "args", "office", "share_mcp")}))
    s = agent_api.Session(str(Path(manifest["args"][0]).parent / "proj"), harness="fake", kind="cowork")
    try:
        wait_for(lambda: s.state == "idle", 20, "the agent")
        s.send("SLOW job")
        wait_for(lambda: calls("session/prompt"), 20, "the prompt")
        old = _left(mark)
        assert old
        s.stop(now=True)
        idle(s, 2 * READY)
        wait_for(lambda: not any(p.is_running() and p.status() != "zombie" for p in old), 5, "its program to end")
        s.send("next one")
        wait_for(lambda: any("fresh:next one" in e["text"] for e in _said(s, "assistant")) and s.state == "idle", 30, "the answer")
        assert len(calls("session/prompt")) == 2 and len(_said(s, "interrupted")) == 1
    finally:
        s.close()


def test_the_terminal_gives_the_prompt_back(chat, hung):  # noqa: F811
    """Ctrl+C there: the ordinary Stop, and after 4 s the same as Stop now."""
    from meshpool_harness.agent import tui, tui_session
    s = chat(("read_file", {"path": "network/ledger.csv"}))
    front = tui_session.TermFrontend(s, tui.Terminal(print_mode=True, out=io.StringIO(), interactive=False), headless=True)
    old = s.agent
    s.send("Read the ledger")
    assert hung.inside.wait(20)
    t0 = time.time()
    front.stop()
    assert s.state == "idle" and time.time() - t0 < 4 + READY
    assert old.left
    _answers(s)


def test_the_page_is_told_how_long_a_stop_takes(chat, hung):  # noqa: F811
    s = chat(("read_file", {"path": "network/ledger.csv"}))
    assert s.view(0)["stopping"] is None
    s.send("Read the ledger")
    assert hung.inside.wait(20)
    assert s.view(0)["stopping"] is None
    s.stop()
    time.sleep(1.2)
    s.stop()                                                                        # pressed again: the clock goes on
    assert 1.0 <= s.view(0)["stopping"] < 4
    s.stop(now=True)
    idle(s, READY)
    assert s.view(0)["stopping"] is None


# ---- twice, and at any moment --------------------------------------------------------------------------------------------------
def test_twice_in_a_row(chat, hung, mark):  # noqa: F811
    s = chat(("read_file", {"path": "network/a.csv"}), ("read_file", {"path": "network/b.csv"}))
    for text in ("Read a", "Read b"):
        hung.inside.clear()
        s.send(text)
        assert hung.inside.wait(20)
        s.stop(now=True)
        idle(s, READY)
    assert len(_said(s, "interrupted")) == 2 and len(_said(s, "turn_end")) == 2
    _answers(s)
    assert "Read a" in json.dumps(s.srv.asked[-1]) and "Read b" in json.dumps(s.srv.asked[-1])


@pytest.mark.parametrize("seed", range(20))
def test_at_a_random_moment(chat, hung, mark, seed):  # noqa: F811
    """Commands with children, one that runs on, one in the background and a drive that hangs, in one turn. Only the two that
    were put in the background go on."""
    steps = [("bash", {"command": "sleep 0.3 & sleep 0.2; echo one"}),
             ("bash_start", {"command": f"{sys.executable} -c 'import subprocess; subprocess.run([\"sleep\", \"308\"])'"}),
             ("bash", {"command": "setsid nohup sleep 309 >/dev/null 2>&1 & echo two"}),
             ("bash", {"command": "sleep 310 | cat"}), ("read_file", {"path": "network/ledger.csv"})]
    random.Random(seed).shuffle(steps)
    s = chat()

    def script(n, h):
        h.headers_out()
        if "Capital?" in _last_user(s.srv, n):
            h.say("Paris.")
            return h.end()
        return _call(h, *steps[n], cid=f"c{n}") if n < len(steps) else h.end()
    s.srv.script = script
    s.send("Do it all")
    time.sleep(random.Random(seed * 7 + 1).uniform(0, 3))
    s.stop(now=True)
    idle(s, READY)
    def others():
        return [x for x in _lines(mark) if not {"308", "309"} & set(re.findall(r"\d+", " ".join(x)))]
    wait_for(lambda: not others(), 5, "the other commands to end")
    hung.free()
    _answers(s)
    time.sleep(0.3)
    assert others() == []


# ---- nothing to say, nothing to end --------------------------------------------------------------------------------------------
def test_the_same_request_again(chat, hung, A):  # noqa: F811
    """A turn was left while it hung. The very same words are a new turn, which reads the file that is there now."""
    s = chat(("read_file", {"path": "network/ledger.csv"}), ("write_file", {"path": "summary.txt", "content": "Total 12"}))
    s.send("Same as last time")
    assert hung.inside.wait(20)
    s.stop(now=True)
    idle(s, READY)
    s.send("Same as last time")
    wait_for(lambda: len(_said(s, "turn_end")) == 2 and s.state == "idle", 20, "the second turn")
    hung.free()
    time.sleep(0.5)
    assert (A.PROJ / "summary.txt").read_text() == "Total 12"
    assert [e["text"] for e in _said(s, "user")] == ["Same as last time"] * 2
    assert [e["text"] for e in _said(s, "assistant")].count("Done.") == 1 and len(_said(s, "turn_end")) == 2


def test_a_change_of_mind(chat, hung, build):  # noqa: F811
    """A deck was being built. The person ends it and asks for something else: the old build is over, the new wish runs."""
    s = chat(("read_file", {"path": "network/ledger.csv"}), ("bash", {"command": "echo 7 > answer.txt"}))
    jid, pids = build(s.id)
    s.send("Build the deck")
    assert hung.inside.wait(20)
    s.stop(now=True)
    s.send("No deck, only the number")                                 # at once, while the old turn is being ended
    wait_for(lambda: len(_said(s, "turn_end")) == 2 and s.state == "idle", 20, "the new wish")
    wait_for(lambda: not any(map(_running, pids)) and OJ.JOBS[jid].get("done"), 5, "the old build to end")
    assert OJ.JOBS[jid]["stopped"] and len(OJ.JOBS) == 1
    assert [e["text"] for e in _said(s, "user")] == ["Build the deck", "No deck, only the number"]
    assert [e["text"] for e in _said(s, "assistant")].count("Done.") == 1


def test_a_finished_build_and_an_idle_chat_are_left_alone(chat, build):  # noqa: F811
    s = chat()
    jid, pids = build(s.id, SLIDES)
    OJ.JOBS[jid]["done"] = time.time()                                             # it ended before Stop was pressed
    OJ._write_record(jid)
    s.stop(now=True)
    time.sleep(1.0)
    assert not _said(s, "stopped_part") and s.state == "idle"
    _answers(s)


def test_what_a_turn_knew_is_kept(chat, hung, A):  # noqa: F811
    """The new agent has the plan, the permissions of this chat, the usage and the files it had read."""
    (A.PROJ / "notes.txt").write_text("Rent is due on the first.\n")
    s = chat(("read_file", {"path": "notes.txt"}), ("read_file", {"path": "network/ledger.csv"}))
    s.send("Read the notes")
    wait_for(lambda: _said(s, "turn_end") and s.state == "idle", 20, "the first turn")
    old = s.agent
    old.always.add("bash:ls *")
    old.effort = s.effort = "high"
    s.send("Read the ledger")
    assert hung.inside.wait(20)
    s.stop(now=True)
    idle(s, READY)
    wait_for(lambda: s.agent is not old, 5, "the new agent")
    new = s.agent
    assert new.id == old.id and new.mode == "bypass" and new.effort == "high" and "bash:ls *" in new.always
    assert new.usage["in"] == old.usage["in"] and new.usage["calls"] == old.usage["calls"] and new.title == old.title
    assert new.ws.seen == old.ws.seen and new.checkpoint is s.cp and old.checkpoint is None
    assert "Rent is due" in json.dumps(new.messages)
    _answers(s)
    saved = Agent.resume(str(A.PROJ), s.id)
    assert "Capital?" in json.dumps(saved.messages) and "late figures" not in json.dumps(saved.messages)
