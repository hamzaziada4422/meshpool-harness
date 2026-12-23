"""A chat used for a week, on disk and on its way to the page: work done per turn, step and poll does not grow with the
chat, and nothing the person said is lost from the thread's file, the search or the export. Counted in bytes and calls."""
from __future__ import annotations

import io
import json
import os
import sys
import time
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "testkit"))

import long_session_cost as L  # noqa: E402
from meshpool_harness import session_store as SS  # noqa: E402
from meshpool_harness.core import runtrace as RT  # noqa: E402
from meshpool_harness.ui import agent_api as A  # noqa: E402


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    monkeypatch.setenv("MESHPOOL_HOME", str(h))
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    from meshpool_harness.agent import core
    for m in (A, core):
        monkeypatch.setattr(m, "SESSIONS", h / "runs" / "sessions")
    A.SESSIONS.mkdir(parents=True)
    for name, v in (("LIVE", {}), ("_METAS", {}), ("_ROWS", {}), ("_RAW", {}), ("_RAW_BYTES", [0])):
        monkeypatch.setattr(A, name, v)
    A.list_dirty()
    yield h
    for s in list(A.LIVE.values()):
        s.close()


def _size(v):
    return len(json.dumps(v, default=str))


# ---------- what goes to the page --------------------------------------------------------------------------------------
def test_a_poll_with_nothing_new_and_a_step_do_not_carry_every_turn(home):
    s = A.get(L.write_chat(home, home / "w", 400, "long-1"))
    n = len(s.events)
    first = s.view(0)
    assert len(first["turns"]) == 400
    assert _size(s.view(n)) < 6000                            # it was 0.4 kB for each turn the chat ever had
    s.emit({"type": "tool_start", "id": "x", "name": "bash", "summary": "ls"})
    step = s.view(n, first["turns_rev"])                      # what the open stream asks for
    assert "turns" not in step and step["events"][0]["id"] == "x" and _size(step) < 6000
    assert "turns" in s.view(n)                               # a poll that has something new cannot know: sent


def test_the_stream_sends_the_turns_again_when_they_changed(home):
    s = A.get(L.write_chat(home, home / "w", 5, "long-2"))
    rev, n = s.view(0)["turns_rev"], len(s.events)
    s.cp.begin_turn("next", None, n)
    s.emit({"type": "user", "text": "next"})
    v = s.view(n, rev)
    assert v["turns"][-1]["title"] == "next" and v["turns_rev"] != rev


# ---------- what a turn reads and writes -------------------------------------------------------------------------------
class _Agent:
    persist, root, messages = True, None, ()

    def __init__(self, d, root):
        self.dir, self.root = d, root
        root.mkdir(exist_ok=True)

    def current_model(self):
        return "m"


def _turns_cost(home, monkeypatch, turns, more=30):
    """(bytes read from the trace, bytes of log written) by `more` turns in a chat of `turns` turns."""
    sid = L.write_chat(home, home / f"w{turns}", turns, f"cost-{turns}")
    a, did = _Agent(A.SESSIONS / sid, home / "empty"), {"read": 0, "log": 0}
    RT.run_start(a, "warm up")
    RT.run_end(a, "ok")
    size = lambda: (a.dir / RT.NAME).stat().st_size                                   # noqa: E731
    rows, render = RT.rows, RT.render_log

    def read(d, start=0):
        did["read"] += size() - start
        return rows(d, start)

    def log(d):
        out = render(d)
        did["log"] += len(out)
        return out
    monkeypatch.setattr(RT, "rows", read)
    monkeypatch.setattr(RT, "render_log", log)
    for _ in range(more):
        RT.run_start(a, "go on")
        RT.run_end(a, "ok")
    monkeypatch.setattr(RT, "rows", rows)
    monkeypatch.setattr(RT, "render_log", render)
    return did


def test_the_run_trace_of_a_turn_does_not_reread_and_rewrite_the_whole_chat(home, monkeypatch):
    did = _turns_cost(home, monkeypatch, 2000)
    trace = (A.SESSIONS / "cost-2000" / RT.NAME).stat().st_size
    assert did["read"] < trace and did["log"] == 0            # 30 turns: it was 60 reads and 30 rewrites of all of it
    small = _turns_cost(home, monkeypatch, 5)
    assert small["log"] > 0                                   # a short chat's log.md is still current after each turn
    assert "2000" in RT.render_log(A.SESSIONS / "cost-2000")   # and whoever asks for the log gets all of it


def test_opening_a_long_chat_and_sending_does_not_rewrite_its_transcript(home, monkeypatch):
    sid = L.write_chat(home, home / "w", 1000, "long-3")       # 7,000 events: the file was cut to its last part
    calls = []
    real = SS.TranscriptLog.rewrite
    monkeypatch.setattr(SS.TranscriptLog, "rewrite", lambda self, evs, run: calls.append(len(evs)) or real(self, evs, run))
    s = A.get(sid)
    n = len(A._transcript(sid)["events"])
    s.emit({"type": "user", "text": "one more"})
    s.emit({"type": "turn_end"})
    s._persist(running=False)
    evs = A._transcript(sid)["events"]
    assert not calls and len(evs) == n + 2 and [e["type"] for e in evs[-2:]] == ["user", "turn_end"]


# ---------- nothing said is lost ---------------------------------------------------------------------------------------
def test_events_past_the_threads_limit_are_kept_and_the_thread_says_so(home):
    d = A.SESSIONS / "t1"
    log = SS.TranscriptLog(d)
    n = 0
    for _ in range(7):
        log.append([{"type": t, "text": f"m{n + j}"} for j, t in enumerate(["user", "assistant", "turn_end"] * 500)])
        n += 1500
    shown = log.read()["events"]
    assert len(shown) <= SS.TRANSCRIPT_MAX_LINES and shown[0]["text"] == SS.OLDER and shown[1]["type"] == "user"
    old = [json.loads(x)["text"] for x in log.old.read_text().splitlines()]
    assert old + [e["text"] for e in shown[1:]] == [f"m{i}" for i in range(n)]       # each once, in order


def test_search_finds_what_was_said_before_a_compaction(home):
    from meshpool_harness.agent import compaction as K
    os.environ["MH_COMPACT_MODEL"] = "0"
    try:
        msgs, evs = [{"role": "system", "content": ""}], []
        for k in range(30):
            for r, t in (("user", f"please do part {k}"), ("assistant", "The zanzibar tariff is set" if k == 4 else f"did {k}")):
                msgs.append({"role": r, "content": t})
                evs.append({"type": r, "text": t})
        assert K.compact_history(msgs)
    finally:
        del os.environ["MH_COMPACT_MODEL"]
    d = A.SESSIONS / "s1"
    d.mkdir()
    SS.write_snapshot(d, {"id": "s1", "workdir": str(home), "title": "Rates", "updated": 1, "messages": msgs[1:]})
    SS.TranscriptLog(d).rewrite(evs, False)
    for _ in range(2):                                        # read, then from the kept text
        assert "zanzibar" in A.search("zanzibar tariff")[0]["snippet"].lower()
    assert A.search("facts from the log follow") == []       # meshpool's own note is not something anyone said
    assert A.search("zanzibar pears") == []


def test_the_export_holds_the_whole_chat(home):
    sid = L.write_chat(home, home / "w", 1300, "long-4")
    from meshpool_harness.ui import account_api as SV
    z = zipfile.ZipFile(io.BytesIO(SV.export_zip()))
    text = "".join(z.read(n).decode() for n in z.namelist() if f"/{sid}/transcript" in n)
    assert '"' + L.SAID[0].format(k=0) + '"' in text and L.SAID[0].format(k=1298) in text


# ---------- files of a chat that is opened again -----------------------------------------------------------------------
def test_a_saved_tool_output_is_not_overwritten_after_a_restart(home):
    from meshpool_harness.core.tools import Workspace
    (home / "p").mkdir()
    first = Workspace(str(home / "p"), str(home / "run"))._cap("first " * 5000, "bash")
    again = Workspace(str(home / "p"), str(home / "run"))._cap("second " * 5000, "bash")
    name = lambda t: Path(t.split("full output in ")[1].split("]")[0].split(" ")[0])  # noqa: E731
    assert name(first) != name(again) and name(first).read_text().startswith("first")


def test_the_command_log_of_a_chat_has_a_limit(home, monkeypatch):
    from meshpool_harness.core import tools as T
    monkeypatch.setattr(T, "CMD_LOG_MAX", 50_000)
    (home / "p").mkdir()
    ws = T.Workspace(str(home / "p"), str(home / "run"))
    for k in range(40):
        ws._log_command(f"cmd {k}", 0, "bash", 0, 0.1, "x" * 3000, None)
    text = ws.all_output()
    assert len(text) < 55_000 and text.startswith("$ cmd ") and "$ cmd 39" in text


def test_a_steps_full_output_is_kept_when_the_chat_is_saved(home):
    d = A.SESSIONS / "b1"
    d.mkdir()
    a = _Agent(d, home / "e")
    ref = RT._blob(a, "7_output.txt", "the whole output")
    old = time.time() - 3600
    pic = d / "blobs" / ("0" * 64 + ".png")
    pic.write_bytes(b"x")
    for f in (d / ref, pic):
        os.utime(f, (old, old))
    SS.write_snapshot(d, {"id": "b1", "messages": []})
    assert (d / ref).read_text() == "the whole output" and not pic.exists()      # an unused picture still goes
