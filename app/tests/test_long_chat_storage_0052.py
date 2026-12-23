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
    file = A.SESSIONS / sid / "transcript.jsonl"
    was = file.read_bytes()
    s.emit({"type": "user", "text": "one more"})
    s.emit({"type": "turn_end"})
    s._persist(running=False)
    now = file.read_bytes()
    assert not calls and now.startswith(was)
    assert [json.loads(x)["type"] for x in now[len(was):].splitlines()] == ["user", "turn_end"]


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
    disk = lambda: [json.loads(x)["text"] for x in log.path.read_text().splitlines()]   # noqa: E731
    assert disk() == [f"m{i}" for i in range(n)] and [e["text"] for e in shown[1:]] == disk()[-len(shown) + 1:]
    log.rewrite(shown[:101], False)                          # Undo: what the thread does not show stays, what went is gone
    assert disk() == [f"m{i}" for i in range(n - len(shown) + 101)]


def test_a_failed_save_on_a_full_disk_leaves_nothing_twice(home, monkeypatch):
    log = SS.TranscriptLog(A.SESSIONS / "t2")
    log.append([{"type": "user", "text": "first"}])
    real, full = open, [True]

    def opened(p, mode="r", *a, **k):
        f = real(p, mode, *a, **k)
        if full[0] and mode == "ab" and str(p).endswith("transcript.jsonl"):
            class Full:
                def __enter__(self):
                    return self

                def __exit__(self, *x):
                    f.close()

                def __getattr__(self, n):
                    return getattr(f, n)

                def write(self, b):
                    f.write(b[: len(b) * 2 // 3])
                    f.flush()
                    raise OSError(28, "No space left on device")
            return Full()
        return f
    monkeypatch.setattr(SS, "open", opened, raising=False)
    more = [{"type": "user", "text": f"m{i}"} for i in range(9)]
    for _ in range(3):
        with pytest.raises(OSError):
            log.append(more)
    full[0] = False
    log.append(more)
    assert [e["text"] for e in log.read()["events"]] == ["first", *[f"m{i}" for i in range(9)]]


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
    from meshpool_harness import chat_rewind as CR
    assert SS.said(A.SESSIONS / CR.fork(sid)) == SS.said(A.SESSIONS / sid)           # and so does a fork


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


# ---------- the data folder does not grow without a limit --------------------------------------------------------------
def _chat_with_undo(root, sid):
    from meshpool_harness.checkpoints import Checkpoints
    root.mkdir(parents=True, exist_ok=True)
    SS.write_snapshot(A.SESSIONS / sid, {"id": sid, "workdir": str(root), "messages": [{"role": "user", "content": "x"}]})
    cp = Checkpoints(str(root), A.SESSIONS / sid / "checkpoints", mode="journal")
    f = root / f"{sid}.txt"
    f.write_text("before " + sid)
    cp.begin_turn("t", 1, 0)
    with cp.tool("write_file", {"path": f.name}):
        f.write_text("after " + sid)
    cp.end_turn()
    return cp


def test_deleting_a_chat_deletes_its_undo_copies_but_not_those_of_another_chat(home):
    a, b = _chat_with_undo(home / "proj", "ca"), _chat_with_undo(home / "proj", "cb")
    A._purge("ca", force=True)
    assert b.shared.is_dir() and b.revert_to_before(1)["restored"] == ["cb.txt"]      # the other chat still can
    A._purge("cb", force=True)
    assert not [f for f in a.shared.rglob("*") if f.is_file() and f.suffix != ".lock"]


def test_the_sweep_drops_undo_copies_no_chat_can_use(home, monkeypatch):
    import shutil

    from meshpool_harness import storage_keeper as SK
    dead, alive = _chat_with_undo(home / "p1", "c1"), _chat_with_undo(home / "p2", "c2")
    shutil.rmtree(A.SESSIONS / "c1")                         # as chats deleted by an earlier version
    later = time.time() + 2 * 86400
    out = SK.sweep(later)
    assert not (dead.shared / "objects").exists() and alive.shared.is_dir() and out["undo"] > 0


def test_over_the_limit_the_oldest_step_outputs_go_and_the_chat_stays(home, monkeypatch):
    from meshpool_harness import storage_keeper as SK
    d = A.SESSIONS / "big"
    SS.write_snapshot(d, {"id": "big", "workdir": str(home), "messages": [{"role": "user", "content": "keep me"}]})
    (d / "blobs").mkdir()
    (d / "tool-output").mkdir()
    pic = d / "blobs" / ("a" * 64 + ".png")
    pic.write_bytes(b"p" * 400_000)
    old = time.time() - 9000
    for k in range(10):
        f = (d / "blobs" / f"{k}_output.txt") if k % 2 else (d / "tool-output" / f"out_{k:03d}_bash.txt")
        f.write_text("o" * 100_000)
        os.utime(f, (old + k, old + k))
    os.utime(pic, (1, 1))
    monkeypatch.setattr(SK, "limit_bytes", lambda: 1_000_000)
    out = SK.sweep()
    left = sorted(f.name for s in ("blobs", "tool-output") for f in (d / s).iterdir())
    assert pic.exists() and "9_output.txt" in left and "out_000_bash.txt" not in left and out["steps"] > 0
    assert not out["over"] and SS.read(d)["messages"][0]["content"] == "keep me"


def _moved(home, monkeypatch, tmp_path):
    """The data folder in another place, as after a new user name or a restored backup."""
    import shutil
    new = tmp_path / "another place"
    shutil.move(home, new)
    monkeypatch.setenv("MESHPOOL_HOME", str(new))
    from meshpool_harness.agent import core
    for m in (A, core):
        monkeypatch.setattr(m, "SESSIONS", new / "runs" / "sessions")
    A._METAS.clear()


@pytest.mark.parametrize("how", ["sweep", "delete", "gc"])
def test_undo_copies_survive_a_data_folder_that_moved(home, monkeypatch, tmp_path, how):
    from meshpool_harness import storage_keeper as SK
    from meshpool_harness.checkpoints import Checkpoints
    proj = tmp_path / "proj"
    _chat_with_undo(proj, "ca")
    _chat_with_undo(proj, "cb")
    _moved(home, monkeypatch, tmp_path)
    store = lambda sid: Checkpoints(str(proj), A.SESSIONS / sid / "checkpoints", mode="journal")    # noqa: E731
    if how == "sweep":
        assert SK.sweep(time.time() + 2 * 86400)["undo"] == 0
    elif how == "delete":
        A._purge("ca", force=True)
    else:
        cp = store("ca")
        for f in cp.objects.rglob("*"):
            os.utime(f, (1, 1))
        cp.gc(force=True)
    assert store("cb").revert_to_before(1)["restored"] == ["cb.txt"] and (proj / "cb.txt").read_text() == "before cb"


def test_a_chat_that_starts_while_the_last_one_is_deleted_keeps_its_undo(home, monkeypatch):
    import threading

    from meshpool_harness import checkpoints as CP
    first = _chat_with_undo(home / "proj", "ca")
    th = threading.Thread(target=lambda: _chat_with_undo(home / "proj", "cb"))
    real = CP.shutil.rmtree

    class Sh:
        def __getattr__(self, n):
            return getattr(__import__("shutil"), n)

        def rmtree(self, *a, **k):                             # the new chat signs in just before the copies go
            if not th.ident:
                th.start()
                th.join(0.4)
            real(*a, **k)
    monkeypatch.setattr(CP, "shutil", Sh())
    import shutil
    shutil.rmtree(A.SESSIONS / "ca")
    CP.forget_chat(A.SESSIONS / "ca" / "checkpoints", home / "proj")
    th.join(20)
    cp = CP.Checkpoints(str(home / "proj"), A.SESSIONS / "cb" / "checkpoints", mode="journal")
    assert cp.revert_to_before(1)["restored"] == ["cb.txt"] and first.shared == cp.shared


# ---------- going back to an older version -----------------------------------------------------------------------------
def _saved_keys(d):
    """Every field inside a saved message, in the snapshot and in the journal, as the files hold them."""
    data = json.loads((d / "session.json").read_text())
    msgs = list(data["messages"])
    if (d / "session.journal").exists():
        msgs += [m for ln in (d / "session.journal").read_text().splitlines() for m in json.loads(ln)["messages"]]
    return {k for m in msgs for k in m}


def test_the_saved_messages_hold_only_what_a_model_service_knows(home):
    """0.0.51 sends them as they are, and a strict service refuses a message with any other field."""
    from test_long_chat_rewind_0052 import PNG, _Live
    (home / "p").mkdir()
    c = _Live(home / "p")
    c.send("the first job")
    c.send("look", images=[{"name": "a.png", "mime": "image/png", "data": PNG}])
    c.send("more", add="and this")
    d = A.SESSIONS / c.s.id
    known = {"role", "content", "tool_calls", "tool_call_id", "name", "reasoning_content", "refusal"}
    assert _saved_keys(d) <= known
    c.s.agent.save()
    c.s.agent.messages.append({"role": "user", "content": "x", "uid": "id-x"})
    c.s.agent.save()                                         # a journal line
    assert _saved_keys(d) <= known and (d / "session.journal").exists()
    back = SS.read(d)
    assert [m.get("uid") for m in back["messages"]] == [m.get("uid") for m in c.s.agent.messages[1:]]
    assert SS.IDS not in back
    ids = [m["uid"] for m in SS.read(A.SESSIONS / c.s.fork(0 if c.s.events[0]["type"] == "user" else 1))["messages"] if m.get("uid")]
    assert ids and _saved_keys(d) <= known


def test_chats_with_the_ids_inside_are_moved_once(home, monkeypatch):
    d = A.SESSIONS / "in"
    d.mkdir()
    m = [{"role": "user", "content": "one", "uid": "a1"}, {"role": "assistant", "content": "ok"}]
    (d / "session.json").write_text(json.dumps({"id": "in", "messages": m, "_jgen": "g"}))
    (d / "session.journal").write_text(json.dumps(
        {"from": 2, "gen": "g", "meta": {"title": "T"}, "messages": [{"role": "user", "content": "two", "uid": "b2"}]}) + "\n")
    other = A.SESSIONS / "ok"
    SS.write_snapshot(other, {"id": "ok", "messages": m})
    was = (other / "session.json").stat().st_mtime_ns
    A._move_ids_once()
    assert _saved_keys(d) == {"role", "content"} and (other / "session.json").stat().st_mtime_ns == was
    assert '"uid"' not in (d / "session.json.bak").read_text()
    got = SS.read(d)
    assert [x.get("uid") for x in got["messages"]] == ["a1", None, "b2"] and got["title"] == "T"
    monkeypatch.setattr(SS, "move_ids_out", lambda p: pytest.fail("twice"))
    A._move_ids_once()


# ---------- the part the thread does not show --------------------------------------------------------------------------
def test_a_save_never_drops_the_part_the_thread_does_not_show(home, monkeypatch):
    monkeypatch.setattr(SS, "TRANSCRIPT_MAX_LINES", 20)
    monkeypatch.setattr(SS, "TRANSCRIPT_KEEP_LINES", 7)
    log = SS.TranscriptLog(A.SESSIONS / "h")
    evs = [{"type": t, "text": f"{t} {k}"} for k in range(12) for t in ("user", "assistant")]
    evs.insert(19, {"type": "user", "text": "added", "steer": True})          # the limit falls on this one
    log.append(evs)
    shown = log.read()["events"]
    assert shown[1]["type"] == "user" and not shown[1].get("steer")
    texts = lambda: [json.loads(x)["text"] for x in log.path.read_text().splitlines()]   # noqa: E731
    hidden = texts()[: len(evs) - len(shown) + 1]
    fresh = SS.TranscriptLog(log.dir)
    fresh.rewrite(shown[1:3], False)                          # the line that says so was lost on the way
    assert texts() == hidden + [e["text"] for e in shown[1:3]]
    fresh.rewrite([], False)
    assert texts() == hidden
    fresh.hidden = 0                                          # the whole chat, on purpose
    fresh.rewrite(evs[:2], False)
    assert texts() == ["user 0", "assistant 0"]
