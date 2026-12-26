"""Edita, 0.0.29: a chat showed "Working on the" for 31 minutes after its deck job vanished. The working line names the
step in full, a turn with no activity for MH_STALL_S says so (event + incident), and a lost office job says what to do."""
import json
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from meshpool_harness import incidents  # noqa: E402
from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402

UI = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui" / "app.js"


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.setenv("MH_AGENT_V3", "1")


def _slow_model(agent, secs):
    def fake(base, key, body, stream):
        time.sleep(secs)
        return {"choices": [{"message": {"role": "assistant", "content": "done"}, "finish_reason": "stop"}],
                "usage": {}}, False
    agent._post = fake


def test_a_silent_turn_says_so_and_is_logged(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_STALL_S", "0.4")
    log = tmp_path / "inc.jsonl"
    monkeypatch.setenv("MH_INCIDENTS", str(log))
    incidents.reset()
    evs = []
    a = Agent(str(tmp_path), mode="auto", emit=evs.append)
    _slow_model(a, 1.6)
    assert a.send("hello there") == "done"
    stalls = [e for e in evs if e.get("type") == "stall"]
    assert stalls and stalls[0]["idle"] >= 0 and "No activity" in stalls[0]["text"]
    assert any(json.loads(x)["code"] == "stall" for x in log.read_text().splitlines())


def test_a_quick_turn_and_a_turn_waiting_on_the_user_are_not_stalls(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_STALL_S", "5")                    # far above a quick turn, also on a busy computer
    evs = []
    a = Agent(str(tmp_path), mode="auto", emit=evs.append)
    _slow_model(a, 0.05)
    a.send("hello there")
    assert not [e for e in evs if e.get("type") == "stall"]
    monkeypatch.setenv("MH_STALL_S", "0.4")
    b = Agent(str(tmp_path), mode="auto", emit=evs.append)
    b._awaiting_user = True
    _slow_model(b, 1.2)
    b.send("hello there")
    assert not [e for e in evs if e.get("type") == "stall"]


def test_a_lost_office_job_says_what_happened_and_what_to_do():
    from meshpool_harness.agent import office_mcp_server as O
    text, failed = O.office_job_status("deadbeef")
    assert failed and "is gone" in text and "once more with the same request" in text and "never loop" in text and "searching the folder" in text


def test_the_working_line_is_never_cut_to_three_words():
    src = UI.read_text(encoding="utf-8")
    assert '.split(" ").slice(0, 3).join(" ")' not in src and "function workWords" in src
    assert 'case "stall"' in src
    node = shutil.which("node")
    if not node:
        return
    fn = re.search(r"function workWords\(.*?\n\}\n", src, re.S).group(0)
    js = fn + '\nconst o = [workWords("Working on the file Edita Food Industries - DCF and Valuation Model (4).xlsx"),' \
              ' workWords("Working on the file"), workWords("")]; console.log(JSON.stringify(o));'
    out = json.loads(subprocess.run([node, "-e", js], capture_output=True, text=True, timeout=30).stdout)
    assert out[0].startswith("Working on the file Edita Food") and out[0].endswith("…") and len(out[0]) <= 65
    assert out[1] == "Working on the file" and out[2] == "Working"


# ---- a restarted office server must not lose a job or build it twice ---------------------------------------------------
def _office(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_jobs as OJ
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setattr(OJ, "scratch_root", lambda scope="": tmp_path / "scratch")
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    monkeypatch.setattr(O, "_scope", lambda: "chat-x")
    OJ.JOBS.clear()
    return OJ, O


def test_a_job_leaves_a_record_a_restarted_server_can_read(tmp_path, monkeypatch):
    OJ, O = _office(tmp_path, monkeypatch)
    jid = OJ.new_job("slides", "Make a CIM deck", [], tmp_path, scope="chat-x")
    rec = json.loads((OJ.JOBS[jid]["out"] / "job.json").read_text())
    assert rec["id"] == jid and rec["request"] == "Make a CIM deck" and not rec["done"]
    OJ.JOBS.clear()                                     # the server restarted: its table is empty
    assert OJ.disk_job("chat-x", jid=jid)[0] == "lost"
    text, failed = O.office_job_status(jid)
    assert failed and "is gone" in text and "once more with the same request" in text and "never loop" in text
    rec["done"] = time.time()
    done = tmp_path / "Deck.pptx"
    done.write_bytes(b"x")
    rec["delivered"] = [str(done)]
    (next((tmp_path / "scratch").glob("*/job.json"))).write_text(json.dumps(rec))
    st, got = OJ.disk_job("chat-x", jid=jid)
    assert st == "finished" and got["delivered"] == [str(done)]
    text, failed = O.office_job_status(jid)
    assert not failed and "Deck.pptx" in text


def test_a_finished_job_without_a_file_is_reported_as_it_ended_not_as_lost(tmp_path, monkeypatch):
    """0.0.32 audit: a restarted server read every done job whose file was not there as "lost" and told the agent to
    rebuild it; a failed build's reason, a question for the user and a Stop were all lost."""
    OJ, O = _office(tmp_path, monkeypatch)
    jid = OJ.new_job("sheets", "Three-statement model for Acme", [], tmp_path, scope="chat-x")
    j = OJ.JOBS[jid]
    rec_f = j["out"] / "job.json"
    cases = [
        ({"ok": False, "steps": [{"ok": False, "reason": "needs an answer", "answer": "Which fiscal year end?"}]}, {},
         "Which fiscal year end?", False),
        ({}, {"stopped": True}, "was stopped", False),
        ({"ok": False, "steps": [{"ok": False, "reason": "the SEC did not answer", "answer": ""}]}, {},
         "the SEC did not answer", True),
    ]
    for result, extra, want, failed_want in cases:
        OJ.JOBS[jid] = dict(j, result=result, done=time.time(), **extra)
        OJ._write_record(jid)
        rec = json.loads(rec_f.read_text())
        OJ.JOBS.clear()
        st, got = OJ.disk_job("chat-x", jid=jid)
        assert st == "ended", (st, rec)
        text, failed = O.office_job_status(jid)
        assert want in text and failed == failed_want and "is gone" not in text, text


def test_continue_after_a_lost_build_says_so_and_a_finished_or_running_one_is_not_rebuilt(tmp_path, monkeypatch):
    OJ, O = _office(tmp_path, monkeypatch)
    started = []
    monkeypatch.setattr(OJ, "start", lambda *a, **k: (started.append(a) or "zz", "done"))
    monkeypatch.setattr(O, "_report", lambda jid, reused="": ("built it", False))
    jid = OJ.new_job("slides", "Make a CIM deck", [], tmp_path, scope="chat-x")
    OJ.JOBS.clear()
    text, failed = O._engine("slides", "Make a CIM deck", None)        # lost: a fresh build, with the note
    assert started and text.startswith("The earlier build of this request") and text.endswith("built it")
    assert "lost when the office engine restarted" in text
    started.clear()
    rec_f = next((tmp_path / "scratch").glob("*/job.json"))
    rec = json.loads(rec_f.read_text())
    done = tmp_path / "Deck.pptx"
    done.write_bytes(b"x")
    rec.update(done=time.time(), delivered=[str(done)])
    rec_f.write_text(json.dumps(rec))
    text, failed = O._engine("slides", "Make a CIM deck", None)        # finished: not built again
    assert not started and "Already built" in text and "Deck.pptx" in text
    ppid = __import__("os").getppid()                 # its own start time too: under xdist the parent started earlier
    rec.update(done=0, delivered=[], server_pid=ppid, server_ctime=OJ._ctime(ppid))
    rec_f.write_text(json.dumps(rec))
    text, failed = O._engine("slides", "Make a CIM deck", None)        # running under another process: not built again
    assert not started and "already being built" in text


def test_add_slides_on_a_deck_that_does_not_exist_points_to_make_deck(tmp_path, monkeypatch):
    OJ, O = _office(tmp_path, monkeypatch)
    text, failed = O.add_slides("nothing here.pptx", "add a slide")
    assert failed and "make_deck" in text


# ---- golden case: a two-company workbook and a brief that swaps or invents the rows -------------------------------------
def _two_company_workbook(path):
    import openpyxl
    wb = openpyxl.Workbook()
    f = wb.active
    f.title = "ADJ. FS F"
    f.append(["Ferrari N.V. adjusted financials", "EUR m"])
    f.append(["Revenue", 6634, 7202, 7681, 8080, 8479, 8877])
    f.append(["Net income", 1543, 1716, 1861, 1979, 2097, 2214])
    p = wb.create_sheet("ADJ. FS P")
    p.append(["Pirelli & C. adjusted financials", "EUR m"])
    p.append(["Revenue", 6750, 6919, 7127, 7377, 7672, 7979])
    p.append(["Net income", 454, 466, 480, 488, 516, 529])
    wb.save(path)


def test_a_brief_that_swaps_two_companies_rows_or_invents_a_series_is_asked_about(tmp_path, monkeypatch):
    from meshpool_harness.agent import series_check as SC
    xl = tmp_path / "model.xlsx"
    _two_company_workbook(xl)
    good = ("Ferrari revenue 6,634 7,202 7,681 8,080 8,479 8,877\nPirelli revenue 6,750 6,919 7,127 7,377 7,672 7,979\n"
            "Ferrari net income 1,543 1,716 1,861 1,979 2,097 2,214\nPirelli net income 454 466 480 488 516 529")
    assert SC.audit(good, [xl]) == []
    swapped = good.replace("Pirelli revenue 6,750 6,919 7,127 7,377 7,672 7,979", "Pirelli revenue 6,634 7,202 7,681 8,080 8,479 8,877")
    bad = SC.audit(swapped, [xl])
    joined = " ".join(bad).lower()
    assert bad and "adj. fs f" in joined and "ferrari" in joined and "pirelli" in joined
    invented = good + "\nFerrari EBITDA 1,019 1,138 1,198 1,272 1,340 1,396"
    bad = SC.audit(invented, [xl])
    assert len(bad) == 1 and "not in any row or column" in bad[0]
    assert SC.audit("Ferrari growth 3.1% 7.5%", [xl]) == [] and SC.audit(swapped, []) == []


def test_make_deck_builds_a_swapped_brief_and_asks_which_company_is_meant(tmp_path, monkeypatch):
    OJ, O = _office(tmp_path, monkeypatch)
    xl = tmp_path / "model.xlsx"
    _two_company_workbook(xl)
    built = []
    monkeypatch.setattr(O, "_engine", lambda *a, **k: (built.append(a) or "built", False))
    req = "Pirelli revenue 6,634 7,202 7,681 8,080 8,479 8,877\nFerrari net income 454 466 480 488 516 529"
    text, failed = O.make_deck(req, files=[str(xl)])
    assert not failed and "BRIEF NEEDED" in text and not built            # its own questions come first, as for every brief
    text, failed = O.make_deck(req, files=[str(xl)], brief_ok=True)
    assert built and not failed and text.startswith("built") and "about ferrari, not pirelli" in text and "?" in text
    monkeypatch.setenv("MH_FIGURE_AUDIT", "0")
    assert O.make_deck(req, files=[str(xl)], brief_ok=True)[0] == "built"


def test_two_companies_with_the_same_margin_series_are_flagged(tmp_path):
    from meshpool_harness.agent import series_check as SC
    xl = tmp_path / "model.xlsx"
    _two_company_workbook(xl)
    req = "Ferrari EBITDA margin 26.3% 26.7% 27.2%\nPirelli EBITDA margin 26.3% 26.7% 27.2%"
    bad = SC.audit(req, [xl])
    assert len(bad) == 1 and "copied" in bad[0] and "pirelli" in bad[0].lower()
    assert SC.audit("Ferrari EBITDA margin 26.3% 26.7% 27.2%\nPirelli EBITDA margin 14.7% 14.6% 14.7%", [xl]) == []


def test_a_request_lost_twice_is_not_built_a_third_time(tmp_path, monkeypatch):
    """Autodesk, Dec 2026: 7 silent rebuilds in 80 minutes, each lost the same way. The cap counted the in-memory
    table, which every restart emptied; the job records on disk count across restarts."""
    OJ, O = _office(tmp_path, monkeypatch)
    started = []
    monkeypatch.setattr(OJ, "start", lambda *a, **k: (started.append(a) or "zz", "done"))
    monkeypatch.setattr(O, "_report", lambda jid, reused="": ("built it", False))
    OJ.new_job("sheets", "Build a DCF valuation for Autodesk", [], tmp_path, scope="chat-x")
    OJ.JOBS.clear()                                                    # lost once: one fresh build is fine
    text, failed = O._engine("sheets", "Build a DCF valuation for Autodesk", None)
    assert started and not failed and "lost when the office engine restarted" in text
    started.clear()
    time.sleep(0.01)
    OJ.new_job("sheets", "Build a DCF valuation for Autodesk", [], tmp_path, scope="chat-x")
    OJ.JOBS.clear()                                                    # lost again: stop, and say why
    text, failed = O._engine("sheets", "Build a DCF valuation for Autodesk", None)
    assert failed and not started and text.startswith("Not rebuilt") and "kept stopping" in text
    text, failed = O._engine("sheets", "Please build the DCF valuation for Autodesk now", None)   # reworded: same
    assert failed and not started and text.startswith("Not rebuilt")
    text, failed = O._engine("sheets", "Make a sales pipeline tracker with stages and owners", None)  # other request
    assert started and not failed


def test_an_office_server_exit_is_recorded_once_with_its_cause(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as O
    seen = []
    monkeypatch.setattr(incidents, "record", lambda *a, **k: seen.append((a, k)))
    monkeypatch.setattr(O, "_EXIT_NOTED", [])
    monkeypatch.setattr(O, "JOBS", {"ab12cd34": {"engine": "sheets"}})
    O._note_exit("stopped by SIGTERM (the app or the system ended this server)")
    O._note_exit("its input closed: the app stopped this server (idle, chat closed or app quit)")
    assert len(seen) == 1 and "SIGTERM" in seen[0][1]["msg"] and "ab12cd34:sheets" in seen[0][1]["msg"]


def test_a_shell_sleep_while_an_office_build_runs_is_sent_to_office_job_status():
    a = Agent.__new__(Agent)
    g = {}
    c = {"function": {"name": "bash", "arguments": json.dumps({"command": "sleep 180 && ls ~/Desktop"})}}
    assert a._office_wait_guard("bash", c, g) == ""                    # no build running: a sleep is the user's business
    g["office_job"] = "3f22250a"
    why = a._office_wait_guard("bash", c, g)
    assert why.startswith("[meshpool] Not run") and "office_job_status" in why and "3f22250a" in why
    quick = {"function": {"name": "bash", "arguments": json.dumps({"command": "sleep 1; ls"})}}
    assert a._office_wait_guard("bash", quick, g) == ""
    assert a._office_wait_guard("read_file", c, g) == ""


def test_the_running_build_is_tracked_from_tool_answers():
    from meshpool_harness.agent.office_jobs import JOBS  # noqa: F401 - the module the answers come from
    m = Agent._JOB_ID.search("Still working: the sheets job is building (1 min so far); nothing failed. Job id: 3f22250a.")
    assert m and (m.group(1) or m.group(2)) == "3f22250a"
    assert Agent._JOB_OVER.search("The job 3f22250a is gone: the office engine was restarted")
    assert Agent._JOB_OVER.search("Not rebuilt: this request was built 2 times")
    assert not Agent._JOB_OVER.search("Still working: the sheets job is building")


def test_waiting_on_a_build_is_not_counted_as_going_round_in_circles():
    """Status calls on a 30-minute build were counted as steps that changed nothing; after 6 of them and 360 s the
    tools went off mid-build ("the last 6 steps changed nothing")."""
    from types import SimpleNamespace
    from meshpool_harness.agent import agent_guards as AG
    a = Agent.__new__(Agent)
    a.ws = SimpleNamespace(commands=[], edits=0)
    g = {"edits0": 0}
    call = {"function": {"name": "meshpool-office__office_job_status", "arguments": '{"job_id": "3f22250a"}'}}
    for _ in range(12):
        a._track_progress([call], ["Still working: the sheets job is building (4 min so far)."], g)
    assert g["np_x"] == 0
    assert a._budget_escalation(dict(g, t0=time.time() - 3600), {}) == ""
    same = {"function": {"name": "read_file", "arguments": '{"path": "a.txt"}'}}
    for _ in range(4):
        a._track_progress([same], ["hello"], g)
    assert g["np_x"] == 3                                              # a real repeat still counts
    assert AG._waiting({"function": {"name": "make_spreadsheet", "arguments": "{}"}}, "Still working: x")
    assert not AG._waiting({"function": {"name": "make_spreadsheet", "arguments": "{}"}}, "Saved as: x.xlsx")
