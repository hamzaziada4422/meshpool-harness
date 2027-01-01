"""A turn speaks of the Office files it wrote, and of no other: not of another chat's in the same folder, nor of what the person saves meanwhile."""
from __future__ import annotations

import json
import os
import sys
import time
import types

import openpyxl
import pytest

from meshpool_harness import office_finish as OF
from meshpool_harness.agent import core as A
from meshpool_harness.checkpoints import Checkpoints
from meshpool_harness.harnesses.acp import ACPAgent
from meshpool_harness.harnesses.pi_rpc import PiAgent

LIMA = "The capital of Peru is Lima."
DONE = "The plan is ready. It has the sales, the commission and what is left."
SENT = "[meshpool] Before you finish"


def plan(p, sales: int = 900) -> None:
    """A plan whose commission of 2029 takes the discounts for the sales."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Plan"
    for r in [["USD", 2026, 2027, 2028, 2029, 2030], ["Sales", sales, 930, 960, 990, 1020], ["Rate", *[.05] * 5],
              ["Discounts", -20, -21, -22, -23, -24], ["Commission", "=B2*B3", "=C2*C3", "=D2*D3", "=E4*E3", "=F2*F3"],
              ["Net", *[f"={c}2+{c}4-{c}5" for c in "BCDEF"]]]:
        ws.append(r)
    wb.save(p)


@pytest.fixture
def firm(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "SESSIONS", tmp_path / "sessions")
    monkeypatch.setenv("MH_OFFICE_FINISH_GATE", "1")
    monkeypatch.setenv("MH_OFFICE_GATE_RENDER", "0")
    root = tmp_path / "Firm"
    root.mkdir()
    return root


def own(firm, monkeypatch, steps, say, mode="journal", meanwhile=lambda: None):
    """meshpool's own agent: its model runs the commands, something happens in the folder, and it answers. -> agent, answer, events"""
    def chat(self, turn):
        turn["calls"] += 1
        if not self.steps:
            self.meanwhile, now = (lambda: None), self.meanwhile
            now()
            return {"role": "assistant", "content": self.say}, False
        name = next(n for n in ("bash", "shell", "exec_command") if n in self._tool_names())
        cmd = self.steps.pop(0)
        args = {"bash": {"command": cmd}, "shell": {"command": ["bash", "-lc", cmd]}, "exec_command": {"cmd": cmd}}[name]
        return {"role": "assistant", "content": "", "tool_calls": [
            {"id": "1", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}, False
    monkeypatch.setattr(A.Agent, "_chat", chat)
    events: list = []
    a = A.Agent(str(firm), mode="skip", profile="work", emit=events.append)
    a.checkpoint = Checkpoints(firm, firm.parent / f"turns-{a.id}", mode=mode)
    a.steps, a.say, a.meanwhile = list(steps), say, meanwhile
    a.checkpoint.begin_turn("x", 0)
    try:
        return a, a.send("What is the capital of Peru?" if say == LIMA else "Build me a plan of the sales and the commission in Excel"), events
    finally:
        a.checkpoint.end_turn()


def sent(a) -> list:
    return [m["content"] for m in a.messages if m.get("role") == "user" and str(m.get("content")).startswith(SENT)]


@pytest.mark.parametrize("mode", ["journal", "scan"])
@pytest.mark.parametrize("there", [False, True], ids=["another chat makes it", "the person saves theirs"])
def test_a_workbook_that_only_changed_meanwhile_is_not_spoken_of(firm, monkeypatch, there, mode):
    p = firm / "plan.xlsx"
    if there:
        plan(p)
        os.utime(p, (time.time() - 9999,) * 2)

    def other():
        time.sleep(0.3)                              # not in the moment of a step of this chat
        plan(p, 901)
        other.bytes = p.read_bytes()
    a, said, events = own(firm, monkeypatch, ["echo hello > note.txt"], LIMA, mode, other)
    assert said == LIMA and not sent(a)
    assert p.read_bytes() == other.bytes                                             # nor filled, mended or put back
    assert not [e for e in events if "plan.xlsx" in str(e.get("text"))]


@pytest.mark.parametrize("cmd", ["cp '{made}' plan.xlsx", "{py} build.py", "{py} build.py && sleep 0.3"],
                         ids=["named", "no name", "no name, and it goes on"])
def test_a_workbook_that_a_step_wrote_is_the_turns(firm, monkeypatch, cmd):
    made = firm.parent / "made.xlsx"
    plan(made)
    (firm / "build.py").write_text(f"import shutil\nshutil.copyfile({str(made)!r}, 'plan' + '.xlsx')\n")
    a, said, _ = own(firm, monkeypatch, [cmd.format(made=made, py=sys.executable)], DONE)
    assert len(sent(a)) == 1 and "Plan!E5" in sent(a)[0]
    assert "Plan!E5" in said and openpyxl.load_workbook(firm / "plan.xlsx", data_only=True)["Plan"]["B6"].value == 835


@pytest.mark.parametrize("cmd, ours", [("{py} build.py", False), ("{py} build.py plan.xlsx", True)], ids=["no name", "named"])
def test_when_another_chat_ran_a_step_at_that_moment_only_a_name_tells(firm, monkeypatch, cmd, ours):
    from meshpool_harness import turn_steps as TS
    other = TS.Steps(firm, key="another chat")
    other.begin("1", "python theirs.py")
    made = firm.parent / "made.xlsx"
    plan(made)
    (firm / "build.py").write_text(f"import shutil\nshutil.copyfile({str(made)!r}, 'plan' + '.xlsx')\n")
    a, said, _ = own(firm, monkeypatch, [cmd.format(py=sys.executable)], DONE)
    assert ("Plan!E5" in said) == bool(sent(a)) == ours
    other.end("1")
    assert not other.owns("plan.xlsx")


def test_a_step_of_another_program_counts_too(firm):
    """The windows of other processes are read from the shared file."""
    import subprocess
    from meshpool_harness import turn_steps as TS
    mine = TS.Steps(firm, key="a")
    mine.begin("1", "python build.py")
    subprocess.run([sys.executable, "-c", "import sys; from meshpool_harness.turn_steps import Steps; s = Steps(sys.argv[1], key='b');"
                    " s.begin(1, 'x'); s.end(1)", str(firm)], check=True, cwd=os.path.dirname(os.path.dirname(OF.__file__)))
    plan(firm / "plan.xlsx")
    mine.end("1")
    assert not mine.owns("plan.xlsx")


def test_what_was_saved_while_the_person_was_asked_or_a_server_ran_is_not_the_steps(firm):
    from meshpool_harness import turn_steps as TS
    b = TS.Steps(firm, key="a")
    b.begin("1", "python build.py")
    b.begin("2", "python -m http.server")
    b.goes_on("2", lambda: None)
    plan(firm / "plan.xlsx")
    time.sleep(0.3)
    b.asked("1", True)
    b.end("1")
    assert not b.owns("plan.xlsx")


def _acp(tmp_path, root, write):
    a = ACPAgent({"id": "fake", "name": "Fake", "command": sys.executable}, str(root))
    a._ensure_session_tracked = lambda: None
    a._descendants = lambda: set()

    def note(**u):
        a._notification({"method": "session/update", "params": {"update": u}})

    def prompt(p):
        a.asked.append(p[0]["text"])
        if len(a.asked) == 1:
            write(lambda cmd: note(sessionUpdate="tool_call", toolCallId="t", title=cmd, kind="execute", status="in_progress", rawInput={"command": ["bash", "-lc", cmd]}),
                  lambda: note(sessionUpdate="tool_call_update", toolCallId="t", status="completed"))
        note(sessionUpdate="agent_message_chunk", content={"type": "text", "text": a.say})
        return {"stopReason": "end_turn"}
    a._prompt_call = prompt
    return a


def _pi(tmp_path, root, write):
    a = PiAgent({"id": "pi", "name": "Pi"}, str(root))
    a._start_tracked = lambda: None
    a._p = types.SimpleNamespace(poll=lambda: None, pid=os.getpid())

    def request(cmd, timeout=0):
        if cmd["type"] != "prompt":
            return {}
        a.asked.append(cmd["message"])
        if len(a.asked) == 1:
            write(lambda c: a._on({"type": "tool_execution_start", "toolCallId": "t", "toolName": "bash", "args": {"command": c}}),
                  lambda: a._on({"type": "tool_execution_end", "toolCallId": "t", "toolName": "bash", "result": {}}))
        a._on({"type": "message_update", "assistantMessageEvent": {"type": "text_delta", "delta": a.say}})
        a._on({"type": "message_end", "message": {"role": "assistant", "content": [{"type": "text", "text": a.say}]}})
        a._on({"type": "agent_end"})
        return {}
    a._request = request
    return a


@pytest.mark.parametrize("make", [_acp, _pi])
@pytest.mark.parametrize("case", ["it wrote it", "another chat made it"])
def test_an_outside_agent_is_told_of_its_own_workbook_only(firm, tmp_path, monkeypatch, make, case):
    monkeypatch.setenv("MH_RUNS_DIR", str(tmp_path / "runs"))

    def write(start, end):
        start("python build.py" if case == "it wrote it" else "ls")
        plan(firm / "plan.xlsx")
        end()
    a = make(tmp_path, firm, write)
    a.asked, a.say = [], DONE if case == "it wrote it" else LIMA
    said = a.send("Build me a plan in Excel" if case == "it wrote it" else "What is the capital of Peru?")
    if case == "it wrote it":
        assert "Plan!E5, 'Commission' (2029), in plan.xlsx" in said
    else:
        assert len(a.asked) == 1 and said == LIMA


def test_the_app_fills_no_results_into_anothers_workbook(firm, tmp_path):
    from meshpool_harness import turn_steps as TS
    from meshpool_harness.ui.agent_api import Session
    cp = Checkpoints(firm, tmp_path / "turns", mode="scan")
    cp.begin_turn("x", 0)
    agent = types.SimpleNamespace(root=firm)
    book = TS.begin(agent, key="a", whole=True)
    session = types.SimpleNamespace(cp=cp, agent=agent, t_turn=time.time(), emit=lambda e: None, attachments_dir=lambda: tmp_path / "sent")
    plan(firm / "plan.xlsx")
    was = (firm / "plan.xlsx").read_bytes()
    assert not Session._finish_values(session) and (firm / "plan.xlsx").read_bytes() == was
    book.begin("1", "save it as plan.xlsx")
    plan(firm / "plan.xlsx")
    book.end("1")
    assert Session._finish_values(session)
