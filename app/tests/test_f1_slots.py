"""qa1-008: "Waiting: other meshpool chats are using the model right now (16 of 16)" with two chats open.

The slots are model requests, shared by every process on the computer, and a chat's own helper steps take some too, so the
old line named chats and a count that did not mean chats. The line is plain now and carries no numbers; the numbers go to the
log. A slot is also always given back, including when the wait itself is cut short."""
import glob
import os
import threading
import time

import pytest

from meshpool_harness.core import gateway as GW


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_CONFIG", str(tmp_path / "none.config"))
    monkeypatch.setenv("MH_SLOTS_DIR", str(tmp_path / "slots"))
    monkeypatch.setenv("MH_MAX_INFLIGHT", "3")
    GW._CFG["t"] = 0
    GW.reset()
    yield tmp_path / "slots"
    GW._CFG["t"] = 0
    GW.reset()


def _locked(folder) -> int:
    import fcntl
    n = 0
    for p in glob.glob(os.path.join(str(folder), "*.lock")):
        with open(p, "a+b") as f:
            try:
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)
            except OSError:
                n += 1
    return n


def test_the_wait_line_is_plain_and_has_no_count_of_chats():
    line = GW.wait_line(16, 16)
    assert "16" not in line and "chats" not in line and "busy" in line
    assert "16 of 16" in GW.log_line(16, 16, 2) and "2 of them by this app" in GW.log_line(16, 16, 2)


@pytest.mark.skipif(os.name == "nt", reason="flock probe is POSIX")
def test_slots_are_all_given_back_after_calls_that_end_in_many_ways(env):
    h = GW.health("https://llm.meshpool.ai/v1", "k-f1-slots")
    held = []
    for i in range(3):                                   # three calls hold every slot at once
        held.append(h.acquire(lambda: None))
    assert _locked(env) == 3 and h.gate.mine == 3 and h.gate.inflight == 3

    def late(i):                                         # a fourth call waits, then its wait is cut (Stop)
        calls = {"n": 0}

        def stop():
            calls["n"] += 1
            if calls["n"] > 2:
                raise KeyboardInterrupt()
        try:
            h.acquire(stop, lambda ev: None)
        except KeyboardInterrupt:
            pass
    t = threading.Thread(target=late, args=(0,))
    t.start()
    t.join(10)
    for s in held[:2]:
        h.release(True, s)
    h.release(False, held[2])
    assert h.gate.inflight == 0 and h.gate.mine == 0 and _locked(env) == 0


@pytest.mark.skipif(os.name == "nt", reason="flock probe is POSIX")
def test_a_failing_status_line_does_not_leak_the_slot(env):
    """The call took its slot, then the front end failed while saying so: nobody holds the slot, so it must be freed."""
    h = GW.health("https://llm.meshpool.ai/v1", "k-f1-slots2")
    first = [h.acquire(lambda: None) for _ in range(3)]

    def emit(ev):
        if ev.get("state") == "acquired":
            raise RuntimeError("the page went away")
    out = []

    def go():
        try:
            out.append(h.acquire(lambda: None, emit))
        except RuntimeError as e:
            out.append(e)
    t = threading.Thread(target=go)
    t.start()
    time.sleep(0.6)
    h.release(True, first[0])
    t.join(10)
    assert isinstance(out[0], RuntimeError), out
    for s in first[1:]:
        h.release(True, s)
    assert h.gate.inflight == 0 and h.gate.mine == 0 and _locked(env) == 0, (h.gate.inflight, h.gate.mine, _locked(env))
