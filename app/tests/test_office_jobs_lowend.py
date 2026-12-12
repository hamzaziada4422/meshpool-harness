"""Builds on a small laptop: one build at a time on a 4 GB machine, a wait for free memory, a deadline that a closed lid
does not use up, and a deck the engine had already saved kept when the build runs out of time."""
import threading
import time
from pathlib import Path

import pytest

from meshpool_harness.agent import office_jobs as OJ

pytestmark = pytest.mark.fast


def test_a_sleep_does_not_use_up_the_build_time(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(OJ.time, "time", lambda: now[0])
    c = OJ.AwakeClock(gap=5.0)
    for _ in range(10):
        now[0] += 1.0
        c.elapsed()
    now[0] += 3600.0                                   # an hour with the lid closed
    assert c.elapsed() == pytest.approx(15.0)


def test_build_slots_follow_the_machine(monkeypatch):
    monkeypatch.delenv("OFFICE_MAX_JOBS", raising=False)
    from meshpool_harness import lowmem
    for level, n in ((2, 1), (1, 2), (0, 3)):
        monkeypatch.setattr(lowmem, "level", lambda lv=level: lv)
        assert OJ.max_jobs() == n
    monkeypatch.setenv("OFFICE_MAX_JOBS", "5")
    assert OJ.max_jobs() == 5


def test_a_second_build_waits_for_the_first_on_a_small_machine(monkeypatch):
    monkeypatch.setenv("OFFICE_MAX_JOBS", "1")
    monkeypatch.setattr(OJ, "_SLOTS", {"busy": 0})
    a, b = {}, {}
    assert OJ._admit(a)
    got = []
    t = threading.Thread(target=lambda: got.append(OJ._admit(b)))
    t.start()
    time.sleep(0.3)
    assert not got and b.get("waiting") == "waiting for another build to finish"
    OJ._release_slot()
    t.join(5)
    assert got == [True] and "waiting" not in b
    OJ._release_slot()


def test_a_build_waits_for_memory_while_another_runs_then_starts(monkeypatch):
    monkeypatch.setenv("OFFICE_MAX_JOBS", "3")
    monkeypatch.setattr(OJ, "_SLOTS", {"busy": 1})
    monkeypatch.setattr(OJ, "_free_mb", lambda: 200.0)
    j = {}
    got = []
    t = threading.Thread(target=lambda: got.append(OJ._admit(j, wait_s=0.5)))
    t.start()
    time.sleep(0.2)
    assert "memory" in j.get("waiting", "")
    t.join(5)
    assert got == [True]                               # waited long enough: starts anyway rather than never


def test_stop_reaches_a_build_that_is_still_waiting(monkeypatch):
    monkeypatch.setenv("OFFICE_MAX_JOBS", "1")
    monkeypatch.setattr(OJ, "_SLOTS", {"busy": 1})
    assert OJ._admit({}, should_stop=lambda: True) is False


def _deck(p: Path) -> Path:
    from pptx import Presentation
    Presentation().save(p)
    return p


def test_a_timed_out_build_keeps_the_deck_it_saved(tmp_path):
    out = tmp_path / "job"
    out.mkdir()
    deck = _deck(out / "Ferrari Pirelli.pptx")
    res = OJ._partial({"out": out}, 30)
    assert res["partial"] and res["steps"][0]["artifacts"] == [str(deck)]
    assert "draft" in res["steps"][0]["answer"]


def test_a_half_written_deck_is_not_delivered(tmp_path):
    out = tmp_path / "job"
    out.mkdir()
    (out / "deck.pptx").write_bytes(b"PK\x03\x04 half")
    assert OJ._partial({"out": out}, 30) == {}
