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
    monkeypatch.setenv("MH_STALL_S", "0.4")
    evs = []
    a = Agent(str(tmp_path), mode="auto", emit=evs.append)
    _slow_model(a, 0.05)
    a.send("hello there")
    assert not [e for e in evs if e.get("type") == "stall"]
    b = Agent(str(tmp_path), mode="auto", emit=evs.append)
    b._awaiting_user = True
    _slow_model(b, 1.2)
    b.send("hello there")
    assert not [e for e in evs if e.get("type") == "stall"]


def test_a_lost_office_job_says_what_happened_and_what_to_do():
    from meshpool_harness.agent import office_mcp_server as O
    text, failed = O.office_job_status("deadbeef")
    assert failed and "is gone" in text and "start the same request again" in text and "searching the folder" in text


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
    assert failed and "is gone" in text and "start the same request again" in text
    rec["done"] = time.time()
    done = tmp_path / "Deck.pptx"
    done.write_bytes(b"x")
    rec["delivered"] = [str(done)]
    (next((tmp_path / "scratch").glob("*/job.json"))).write_text(json.dumps(rec))
    st, got = OJ.disk_job("chat-x", jid=jid)
    assert st == "finished" and got["delivered"] == [str(done)]
    text, failed = O.office_job_status(jid)
    assert not failed and "Deck.pptx" in text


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
    rec.update(done=0, delivered=[], server_pid=__import__("os").getppid())
    rec_f.write_text(json.dumps(rec))
    text, failed = O._engine("slides", "Make a CIM deck", None)        # running under another process: not built again
    assert not started and "already being built" in text


def test_add_slides_on_a_deck_that_does_not_exist_points_to_make_deck(tmp_path, monkeypatch):
    OJ, O = _office(tmp_path, monkeypatch)
    text, failed = O.add_slides("nothing here.pptx", "add a slide")
    assert failed and "make_deck" in text
