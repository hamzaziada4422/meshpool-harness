"""The 3-hour DCF log of 15 Dec 2026 (0.0.36): the agent stopped in silence after two tool calls and sat for 90
minutes, a typed "resume" lost the DCF instructions, the audit read the kit's limits as a failing master check and
the model fudged audited figures, and check_workbook ran four times chasing a score."""
import json
import sys
import textwrap
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from meshpool_harness import config as C  # noqa: E402
from meshpool_harness.harnesses.acp import ACPAgent  # noqa: E402

FAKE = textwrap.dedent('''
    import json, sys
    log = sys.argv[1]
    def send(o): sys.stdout.write(json.dumps(o) + "\\n"); sys.stdout.flush()
    def upd(sid, u): send({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": sid, "update": u}})
    for line in sys.stdin:
        m = json.loads(line)
        if "method" not in m:
            continue
        meth, mid, p = m["method"], m.get("id"), m.get("params", {})
        if meth == "initialize":
            send({"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": 1, "agentInfo": {"name": "fake"},
                  "agentCapabilities": {}}})
        elif meth == "session/new":
            send({"jsonrpc": "2.0", "id": mid, "result": {"sessionId": "s1"}})
        elif meth == "session/prompt":
            text = p["prompt"][0]["text"]
            with open(log, "a") as f: f.write(json.dumps(text) + "\\n")
            if "Carry on" in text:
                upd("s1", {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "Saved Acme DCF.xlsx."}})
            else:                                     # two tool calls, then the turn ends with no reply
                for i in (1, 2):
                    upd("s1", {"sessionUpdate": "tool_call", "toolCallId": "t%d" % i, "title": "terminal",
                               "kind": "execute", "status": "completed"})
            send({"jsonrpc": "2.0", "id": mid, "result": {"stopReason": "end_turn"}})
        else:
            send({"jsonrpc": "2.0", "id": mid, "result": {}})
''')


@pytest.fixture()
def silent(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MESHPOOL_MCP", str(tmp_path / "none.json"))
    monkeypatch.setenv("MH_OFFICE_FINISH_GATE", "0")
    C.ensure_home()
    script = tmp_path / "fake_acp.py"
    script.write_text(FAKE)
    proj = tmp_path / "proj"
    proj.mkdir()
    log = tmp_path / "prompts.jsonl"
    manifest = {"id": "fake", "name": "Fake", "mode": "cowork", "type": "acp", "command": sys.executable,
                "args": [str(script), str(log)], "office": False, "share_mcp": False}
    a = ACPAgent(manifest, str(proj), mode="auto")
    yield a, log
    a.close()


def test_a_turn_that_stops_in_silence_after_tool_calls_is_told_to_carry_on(silent):
    a, log = silent
    assert a.send("Build the Acme DCF") == "Saved Acme DCF.xlsx."
    prompts = [json.loads(x) for x in log.read_text().splitlines()]
    assert len(prompts) == 2 and "Carry on with my request" in prompts[1]


def test_carry_on_can_be_turned_off(silent, monkeypatch):
    a, log = silent
    monkeypatch.setenv("MH_CARRY_ON", "0")
    a.send("Build the Acme DCF")
    assert len(log.read_text().splitlines()) == 1


ASK = "Build a DCF on Acme Foods with the reports in this folder"


@pytest.mark.parametrize("typed", ["resume", "Resume.", "continue please", "go on", "ok, carry on", "try again"])
def test_a_typed_resume_carries_the_dcf_request_on(typed):
    from meshpool_harness.ui.agent_api import Session
    s = Session.__new__(Session)
    s.lock = threading.Lock()
    s.events = [{"type": "user", "text": ASK}, {"type": "assistant", "text": ""}, {"type": "user", "text": typed}]
    assert s._ask_behind(typed) == ASK


def test_a_new_request_is_not_a_resume():
    from meshpool_harness.ui.agent_api import Session
    s = Session.__new__(Session)
    s.lock = threading.Lock()
    s.events = [{"type": "user", "text": ASK}]
    for t in ("continue the deck with a slide on margins", "resume writing the memo on Q3 results"):
        assert s._ask_behind(t) == t


def _checks_book(path: Path, master):
    from openpyxl import Workbook
    from openpyxl.workbook.defined_name import DefinedName
    wb = Workbook()
    ws = wb.active
    ws.title = "Checks"
    ws.append(["Check", "Result", "Limit"])
    ws.append(["Balance sheet balances", True, 0.005])
    ws.append(["Sensitivity centre matches", True, 1e-06])
    ws.append(["Master check (TRUE when every check holds)", master, None])
    wb.defined_names["master_check"] = DefinedName("master_check", attr_text="Checks!$B$4")
    wb.save(path)
    from openpyxl import load_workbook
    return load_workbook(path), load_workbook(path, data_only=True)


def test_the_audit_reads_the_master_check_not_the_kits_limits(tmp_path):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engines" / "office_kits" / "excel" / "tools"))
    import modelaudit as MA
    assert MA._master_flag(*_checks_book(tmp_path / "ok.xlsx", True)) == ("Checks!B4", True)
    assert MA._master_flag(*_checks_book(tmp_path / "bad.xlsx", False)) == ("Checks!B4", False)


def test_the_third_workbook_check_says_stop_and_deliver(tmp_path, monkeypatch):
    from engines.forge import tools as FT
    monkeypatch.setattr(FT, "_CHECKS", {})
    p = tmp_path / "Acme DCF.xlsx"
    p.write_bytes(b"x")
    ns = [FT._count_check(p) for _ in range(3)]
    assert ns == [1, 2, 3]


def test_the_dcf_skill_builds_with_the_kit_and_never_fudges_audited_figures():
    sk = (Path(__file__).resolve().parents[1] / "defaults" / "skills" / "dcf-model" / "SKILL.md").read_text()
    assert "never by hand" in sk and "Do not hand the job to another engine" not in sk
    assert "Never change a figure typed from the audited statements" in sk and "at most twice" in sk


def test_a_dcf_turn_that_ended_in_silence_gets_the_safety_net(tmp_path, monkeypatch):
    """A 10-second turn that ended with no reply is a failure, however short."""
    import time
    from meshpool_harness import dcf_net as NET
    from meshpool_harness.ui.agent_api import Session
    seen = {}
    monkeypatch.setattr(NET, "needed", lambda folder, asked, took: seen.setdefault("took", took) and False)
    s = Session.__new__(Session)
    s.lock = threading.Lock()
    s.agent, s._stop_req, s.cp, s.workdir, s.t_turn = object(), False, None, str(tmp_path), time.time() - 10
    s.events = [{"type": "user", "text": ASK}, {"type": "assistant", "text": ""}]
    s._dcf_net(0)
    assert seen["took"] >= NET.LONG_TURN
