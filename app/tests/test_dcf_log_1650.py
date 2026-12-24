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
    s.lock = threading.RLock()
    s.events = [{"type": "user", "text": ASK}, {"type": "assistant", "text": ""}, {"type": "user", "text": typed}]
    assert s._ask_behind(typed) == ASK


def test_a_new_request_is_not_a_resume():
    from meshpool_harness.ui.agent_api import Session
    s = Session.__new__(Session)
    s.lock = threading.RLock()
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
    assert MA._master_flag(*_checks_book(tmp_path / "ok.xlsx", True))[:2] == ("Checks!B4", True)
    assert MA._master_flag(*_checks_book(tmp_path / "bad.xlsx", False))[:2] == ("Checks!B4", False)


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
    s.lock = threading.RLock()
    s.agent, s._stop_req, s.cp, s.workdir, s.t_turn = object(), False, None, str(tmp_path), time.time() - 10
    s.events = [{"type": "user", "text": ASK}, {"type": "assistant", "text": ""}]
    s._dcf_net(0)
    assert seen["took"] >= NET.LONG_TURN


# ---- found by the live end-to-end run of 0.0.36 (a scanned report, the first DCF workbook, the audit, the check) ----

def test_a_scanned_report_that_goes_on_to_a_dcf_gets_no_one_sentence_rule(tmp_path, monkeypatch):
    """The reply said "your whole reply is one or two plain sentences ... do not open the file" and then listed the DCF
    steps still to do: two opposite instructions in one tool reply."""
    from types import SimpleNamespace
    from engines.sheets import scanned
    from meshpool_harness.agent import office_mcp_server as O
    (tmp_path / "report.pdf").write_bytes(b"%PDF-1.4\n")
    monkeypatch.setattr(O, "_project", lambda: tmp_path)
    monkeypatch.setattr(O, "_not_a_report", lambda p: "")
    monkeypatch.setattr(scanned, "read_financials", lambda p, pages=None: SimpleNamespace(company="Acme"))
    monkeypatch.setattr(scanned, "build_spread", lambda fin, dest, company="": {
        "path": str(dest), "note": "3 numbers were hard to read; check page 4."})
    monkeypatch.setattr(O, "_dcf_first", lambda spread, company: " The first DCF workbook is already built: Acme DCF.xlsx.")
    out, err = O._spread_from_scanned_now(str(tmp_path / "report.pdf"), company="Acme")
    assert not err and "one or two plain sentences" not in out and "do not open" not in out
    assert "3 numbers were hard to read" in out and "Acme DCF.xlsx" in out
    monkeypatch.setattr(O, "_dcf_first", lambda spread, company: "")
    out, _ = O._spread_from_scanned_now(str(tmp_path / "report.pdf"), company="Acme")
    assert "one or two plain sentences" in out                    # a statements-only ask keeps the short reply


def test_the_kits_open_point_count_is_a_formula_not_a_typed_number(tmp_path):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import test_dcf_kit as T
    from openpyxl import load_workbook
    from meshpool_harness import dcf_net as NET
    out = tmp_path / "Acme DCF.xlsx"
    NET.kit().build(T._filled(), str(out))
    wb = load_workbook(out)
    dest = next(iter(wb.defined_names["open_point_count"].destinations))
    v = wb[dest[0]][dest[1].replace("$", "")].value
    assert isinstance(v, str) and v.startswith("=COUNTIF(")


def test_a_date_row_is_not_asked_for_negatives_in_parentheses(tmp_path):
    from openpyxl import Workbook
    from engines.forge import validate_xlsx as V
    wb = Workbook()
    ws = wb.active
    ws.title = "DCF"
    ws["A1"] = "Fiscal year end (date)"
    for c in "BCDEF":
        ws[f"{c}1"] = "=DATE(2026,12,31)"
        ws[f"{c}1"].number_format = "d mmm yyyy"
    p = tmp_path / "d.xlsx"
    wb.save(p)
    res = V.validate(str(p))
    assert not [f for f in res["failures"] if "negatives in parentheses" in str(f.get("message"))]


def test_the_balance_message_uses_the_sheets_own_units():
    from engines.sheets import truth as TR
    assert TR._as_shown(12_219_850_543) == "12,219,850,543" and "$" not in TR._as_shown(-6_955_282_984)


def _audit_wb(tmp_path, build):
    import importlib, sys
    from openpyxl import Workbook
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engines" / "office_kits" / "excel" / "tools"))
    ma = importlib.import_module("modelaudit")
    wb = Workbook(); build(wb)
    p = tmp_path / "m.xlsx"; wb.save(p)
    from openpyxl import load_workbook
    return ma, ma._master_flag(load_workbook(p), load_workbook(p, data_only=True))


def test_a_sum_master_where_zero_means_pass_is_not_flagged(tmp_path):
    from openpyxl.workbook.defined_name import DefinedName
    def build(wb):
        ws = wb.active; ws.title = "Checks"
        ws["A1"] = "Master check"; ws["B1"] = "=SUM(B3:B4)"
        wb.defined_names["master_check"] = DefinedName("master_check", attr_text="Checks!$B$1")
    ma, flag = _audit_wb(tmp_path, build)
    assert flag is not None and flag[2] is True
    def build2(wb):
        ws = wb.active; ws.title = "Checks"
        ws["A1"] = "Master check (should be 0)"; ws["B1"] = 0
    ma, flag = _audit_wb(tmp_path, build2)
    assert flag and flag[2] is True and ma._master_passes(flag[1], flag[2]) is True
    assert ma._master_passes(0, flag[2]) is True and ma._master_passes(3, flag[2]) is False


def test_a_master_on_the_cover_labelled_overall_is_found_and_text_ok_passes(tmp_path):
    def build(wb):
        ws = wb.active; ws.title = "Cover"
        ws["A5"] = "Overall status"; ws["B5"] = "OK"
    ma, flag = _audit_wb(tmp_path, build)
    assert flag and flag[0] == "Cover!B5" and ma._master_passes(flag[1], flag[2]) is True
    assert ma._master_passes("FAIL", False) is False and ma._master_passes(None, False) is None


def test_limits_in_column_c_are_not_a_flag_but_a_last_true_false_is(tmp_path):
    def build(wb):
        ws = wb.active; ws.title = "Checks"
        ws["A1"] = "Balance"; ws["C1"] = 0.005
        ws["A2"] = "Cash"; ws["C2"] = 1e-06
    ma, flag = _audit_wb(tmp_path, build)
    assert flag is None
    def build2(wb):
        ws = wb.active; ws.title = "Checks"
        ws["A1"] = "Balance"; ws["C1"] = 0.005; ws["C2"] = False
    ma, flag = _audit_wb(tmp_path, build2)
    assert flag and ma._master_passes(flag[1], flag[2]) is False


def _sess(events):
    from meshpool_harness.ui.agent_api import Session
    s = Session.__new__(Session)
    s.lock = threading.RLock()
    s.events = events
    return s


def test_continue_after_a_finished_answer_is_a_message_of_its_own():
    evs = [{"type": "user", "text": "Build an Acme DCF"}, {"type": "assistant", "text": "Done: Acme DCF.xlsx"}]
    assert _sess(evs)._ask_behind("continue") == "continue"
    assert _sess(evs)._ask_behind("go ahead") == "go ahead"
    assert _sess(evs)._ask_behind("resume where you left off") == "Build an Acme DCF"


def test_continue_after_an_error_or_silence_carries_the_request_on():
    evs = [{"type": "user", "text": "Build an Acme DCF"}, {"type": "error", "text": "HTTP 0"}]
    assert _sess(evs)._ask_behind("continue") == "Build an Acme DCF"
    evs = [{"type": "user", "text": "Build an Acme DCF"}, {"type": "tool_end"}]
    assert _sess(evs)._ask_behind("try again") == "Build an Acme DCF"


def test_the_net_stays_out_of_failed_and_plan_mode_turns(tmp_path, monkeypatch):
    from meshpool_harness import dcf_net as NET
    called = []
    monkeypatch.setattr(NET, "needed", lambda *a: called.append(a) or False)
    s = _sess([{"type": "user", "text": "Build an Acme DCF"}, {"type": "error", "text": "out of credit"}])
    s.agent = type("A", (), {"_stop": False})(); s._stop_req = False; s.cp = None; s.workdir = str(tmp_path)
    s.goal = None; s.gs = None; s.plan = False
    assert s._dcf_net(0) is None and not called
    s.events = [{"type": "user", "text": "Build an Acme DCF"}]
    s.plan = True
    assert s._dcf_net(0) is None and not called


def test_the_carry_on_keeps_plan_mode(silent):
    a, log = silent
    a.plan = True
    a.send("Build the Acme DCF")
    prompts = [json.loads(x) for x in log.read_text().splitlines()]
    assert len(prompts) >= 2 and all(p.startswith("[Plan mode]") for p in prompts)
