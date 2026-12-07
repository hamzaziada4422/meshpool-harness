"""Caches that grew for as long as the app ran are bounded, with the same behaviour inside the bound: office jobs,
the Office server's conversions and their locks, the harness classifier, the chat-opening gates, the icon caches."""
from __future__ import annotations

import threading
import time
from pathlib import Path

from meshpool_harness.agent import office_jobs as OJ


# ---------------------------------------------------------------- office_jobs.JOBS
def _job(scope, engine, started, done=None, delivered=None):
    return {"engine": engine, "scope": scope, "started": started, "done": done, "request": "deck",
            "paths": [], "delivered_sha": delivered or {}, "event": threading.Event()}


def test_finished_office_jobs_older_than_an_hour_are_dropped(monkeypatch, tmp_path):
    now = time.time()
    old = now - 3 * 3600
    deck = tmp_path / "Board.pptx"
    deck.write_bytes(b"pptx")
    jobs = {
        "old-done": _job("chat-1", "slides", old, old + 60, {str(deck.resolve()): "abc"}),
        "latest-done": _job("chat-1", "slides", old + 600, old + 700),         # the chat's last deck: kept
        "old-sheet": _job("chat-1", "sheets", old, old + 60),                  # the chat's last workbook: kept
        "old-sheet-2": _job("chat-1", "sheets", old - 60, old),
        "running": _job("chat-2", "slides", old - 3600),                       # still running: kept
        "recent-done": _job("chat-2", "data", now - 600, now - 300),           # finished 5 minutes ago: kept
    }
    monkeypatch.setattr(OJ, "JOBS", jobs)
    monkeypatch.setattr(OJ, "_DELIVERED", {})
    OJ._prune(now)
    assert set(jobs) == {"latest-done", "old-sheet", "running", "recent-done"}
    assert OJ._own_earlier(deck, "chat-1")              # a revision still replaces what the dropped job delivered
    assert not OJ._own_earlier(deck, "chat-2")


def test_new_job_prunes_and_delivered_files_are_bounded_too(monkeypatch, tmp_path):
    now = time.time()
    jobs = {f"j{i}": _job(f"chat-{i}", "slides", now - 7200 - i, now - 7100 - i, {f"/x/{i}.pptx": "s"})
            for i in range(30)}
    for i in range(30):                                  # a newer job per chat, so the old ones are not the latest
        jobs[f"k{i}"] = _job(f"chat-{i}", "slides", now - 7000, now - 6900)
    monkeypatch.setattr(OJ, "JOBS", jobs)
    monkeypatch.setattr(OJ, "_DELIVERED", {})
    monkeypatch.setattr(OJ, "_DELIVERED_SCOPES", 10)
    OJ.new_job("data", "a chart of the sales csv", [], tmp_path, scope="chat-new", work=tmp_path / "work")
    assert not any(k.startswith("j") for k in jobs) and len(jobs) == 31
    assert len(OJ._DELIVERED) == 10


# ---------------------------------------------------------------- office_mcp_server conversions
def test_conversions_remembered_are_capped_and_their_locks_go_away(monkeypatch, tmp_path):
    from meshpool_harness.agent import office_mcp_server as OS
    monkeypatch.setattr(OS, "CONVERTED", {})
    monkeypatch.setattr(OS, "_CONVERT_LOCKS", {})
    monkeypatch.setattr(OS, "CONVERTED_MAX", 5)
    for i in range(12):
        f = tmp_path / f"r{i}.pdf"
        f.write_bytes(b"%PDF" + bytes([i]))
        key = ("chat", str(tmp_path / f"r{i}.docx"), "pdf")
        with OS._convert_lock(key):
            OS._remember_conversion(key, f)
    assert len(OS.CONVERTED) == 5 and ("chat", str(tmp_path / "r11.docx"), "pdf") in OS.CONVERTED
    assert OS._own_conversion(("chat", str(tmp_path / "r11.docx"), "pdf"), None) == tmp_path / "r11.pdf"
    assert OS._CONVERT_LOCKS == {}


def test_the_conversion_lock_still_keeps_one_conversion_of_a_file_at_a_time(monkeypatch):
    from meshpool_harness.agent import office_mcp_server as OS
    monkeypatch.setattr(OS, "_CONVERT_LOCKS", {})
    inside, most, guard = [0], [0], threading.Lock()

    def work():
        with OS._convert_lock(("chat", "/a.docx", "pdf")):
            with guard:
                inside[0] += 1
                most[0] = max(most[0], inside[0])
            time.sleep(0.03)
            with guard:
                inside[0] -= 1
    ths = [threading.Thread(target=work) for _ in range(6)]
    for t in ths:
        t.start()
    for t in ths:
        t.join(10)
    assert most[0] == 1 and OS._CONVERT_LOCKS == {}


# ---------------------------------------------------------------- the harness classifier
def test_the_classifier_cache_keeps_the_most_recently_used(monkeypatch):
    from meshpool_harness.hrouter import classify as CL
    monkeypatch.setattr(CL, "_CACHE", {})
    monkeypatch.setattr(CL, "CACHE_MAX", 3)
    monkeypatch.setenv("MH_CLASSIFY", "always")
    monkeypatch.delenv("MH_CLASSIFY_LOCAL", raising=False)
    monkeypatch.setattr(CL, "project_signals", lambda *a, **k: "")
    asked = []
    monkeypatch.setattr(CL, "ask_model", lambda text, sig, c, m: asked.append(text) or ("code", {}))
    for t in ("one", "two", "three"):
        CL.classify(f"fix the bug {t}", client=object())
    assert CL.classify("fix the bug one", client=object())["cached"]          # used again: now the newest
    CL.classify("fix the bug four", client=object())                           # pushes out "two"
    assert len(CL._CACHE) == 3
    assert CL.classify("fix the bug one", client=object())["cached"]
    assert not CL.classify("fix the bug two", client=object())["cached"]
    assert asked.count("fix the bug two") == 2


# ---------------------------------------------------------------- opening a saved chat
def test_the_chat_opening_gates_are_dropped_once_unused():
    from meshpool_harness.ui import agent_api as A
    A._OPENING.clear()
    inside, most, guard = [0], [0], threading.Lock()

    def open_it():
        with A._opening("chat-x"):
            with guard:
                inside[0] += 1
                most[0] = max(most[0], inside[0])
            time.sleep(0.03)
            with guard:
                inside[0] -= 1
    ths = [threading.Thread(target=open_it) for _ in range(5)]
    for t in ths:
        t.start()
    for t in ths:
        t.join(10)
    assert most[0] == 1                                  # one Session built at a time, as before
    for i in range(50):
        with A._opening(f"chat-{i}"):
            pass
    assert A._OPENING == {}


def test_get_uses_the_gate():
    import inspect

    from meshpool_harness.ui import agent_api as A
    src = inspect.getsource(A.get)
    assert "with _opening(sid):" in src and "_OPENING.setdefault" not in src


# ---------------------------------------------------------------- icons
def test_icon_caches_have_a_bound_that_fits_every_set():
    import sys
    app = Path(__file__).resolve().parents[1]
    if str(app) not in sys.path:
        sys.path.insert(0, str(app))
    from engines import icons as IC
    for fn in (IC._bundle, IC._tags, IC.index, IC._prepared, IC._meanings, IC._shared_tags):
        size = fn.cache_info().maxsize
        assert size is not None, fn.__name__
    for fn in (IC._bundle, IC._tags, IC.index, IC._prepared):
        assert fn.cache_info().maxsize >= len(IC.SETS) + 1, fn.__name__     # index(None) and one per set
