"""Dec 2026: a few failures left an app at "1 of 1 in use" for 20 minutes; the chat waited with no reason given."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness.core import gateway as GW  # noqa: E402


def _gate(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_SLOTS_DIR", str(tmp_path))
    monkeypatch.delenv("MH_MAX_INFLIGHT", raising=False)
    return GW.Gate("g", "https://api.meshpool.ai/v1")


def test_a_degraded_gate_steps_back_up_with_time_not_only_with_finished_calls(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_GATE_RECOVER_S", "0.05")
    g = _gate(tmp_path, monkeypatch)
    g.degrade()
    assert g.limit == 1 and "one at a time" in g.reason()
    time.sleep(0.1)
    assert g.limit == g.cap and g.degraded is False


def test_a_throttled_limit_doubles_back_toward_the_cap(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_GATE_RECOVER_S", "0.05")
    g = _gate(tmp_path, monkeypatch)
    for _ in range(4):
        g.throttled()
    assert g.limit == 1 and "slow down" in g.reason()
    seen = []
    for _ in range(6):
        time.sleep(0.07)
        seen.append(g.limit)
    assert seen == sorted(seen) and seen[-1] == g.cap


def test_the_waiting_event_says_why(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_GATE_RECOVER_S", "600")
    g = _gate(tmp_path, monkeypatch)
    g.degrade()
    first = g.acquire(lambda: None)
    ev = []

    import threading
    t = threading.Thread(target=lambda: g.release(True, g.acquire(lambda: None, ev.append)))
    t.start()
    for _ in range(100):
        if ev:
            break
        time.sleep(0.02)
    g.release(True, first)
    t.join(5)
    gate_ev = [e for e in ev if e.get("type") == "gate" and e.get("state") == "waiting"]
    assert gate_ev and "one at a time" in gate_ev[0]["reason"]


def test_a_run_with_its_own_data_folder_gets_its_own_slots(tmp_path, monkeypatch):
    monkeypatch.delenv("MH_SLOTS_DIR", raising=False)
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "a"))
    a = GW.default_slots_dir()
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "b"))
    assert GW.default_slots_dir() != a


def test_pacing_is_off_by_default_and_holds_the_rate_when_set(monkeypatch):
    monkeypatch.delenv("MH_MAX_RPS", raising=False)
    t0 = time.monotonic()
    for _ in range(50):
        GW.pace()
    assert time.monotonic() - t0 < 0.2                              # not enforced in the product
    monkeypatch.setenv("MH_MAX_RPS", "20")
    GW._PACE_NEXT[0] = 0.0
    t0 = time.monotonic()
    for _ in range(21):
        GW.pace()
    assert time.monotonic() - t0 >= 0.95                            # 21 starts take at least 20 gaps of 50 ms
