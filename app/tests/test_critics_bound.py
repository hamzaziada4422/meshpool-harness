"""The deck review runs page batches and reviewers in nested pools (4 x 2 calls with images from one build): one
shared bound keeps the reviewer calls in flight to a handful, and a slot is freed only when its call really ends."""
from __future__ import annotations

import threading
import time

from engines.forge import critics as C


def test_nested_panels_never_run_more_reviewer_calls_than_the_bound(monkeypatch):
    monkeypatch.setattr(C, "_SLOTS", threading.BoundedSemaphore(3))
    now, peak, calls = [0], [0], []
    lock = threading.Lock()

    def review(client, persona, target, material, model, task_id=None, bar=None):
        with lock:
            now[0] += 1
            peak[0] = max(peak[0], now[0])
            calls.append(persona)
        time.sleep(0.15)
        with lock:
            now[0] -= 1
        return {"persona": persona, "target": target, "status": "ok", "verdict": "sign_off", "overall": 8,
                "scores": {}, "issues": [], "research_requests": []}
    monkeypatch.setattr(C.P, "review", review)
    from meshpool_harness.core import modelcaps
    monkeypatch.setattr(modelcaps, "is_missing", lambda *a, **k: False)
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(lambda i: C.run_panel(None, "deck", [i], ["m"], who=("partner", "md")), range(4)))
    assert len(calls) == 8
    assert peak[0] == 3


def test_a_timed_out_call_keeps_its_slot_until_it_ends(monkeypatch):
    monkeypatch.setattr(C, "_SLOTS", threading.BoundedSemaphore(1))
    gate = threading.Event()

    def review(*a, **k):
        gate.wait(5)
        return {"status": "ok", "verdict": "sign_off", "overall": 8, "issues": [], "research_requests": [],
                "scores": {}}
    monkeypatch.setattr(C.P, "review", review)
    from meshpool_harness.core import modelcaps
    monkeypatch.setattr(modelcaps, "is_missing", lambda *a, **k: False)
    r = C.review_one(None, "partner", "deck", [], ["m"], timeout=0.2)
    assert r["status"] == "not_run"
    assert not C._SLOTS.acquire(blocking=False)     # the call still runs upstream: its slot is still taken
    gate.set()
    time.sleep(0.3)
    assert C._SLOTS.acquire(blocking=False)
    C._SLOTS.release()
