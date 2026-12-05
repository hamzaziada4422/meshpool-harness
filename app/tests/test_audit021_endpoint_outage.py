"""Audit 0.0.21 B5: an endpoint outage must not keep an interactive chat "working" for 30 minutes.

A chat someone is in waits 3 minutes in total (all recoveries together), then says it can't reach the endpoint by
name, with Try again and Open Settings. A scheduled or unattended run keeps the 30 minute wait. While it waits, the
chat's outage line names the host and offers Retry now, Stop and Open Settings."""
import time

import pytest

from meshpool_harness.agent import core
from meshpool_harness.agent.core import Agent
from test_err018 import _free_port, env  # noqa: F401  (fixture)


def _agent(env, monkeypatch, watched, mode="edits"):  # noqa: F811
    monkeypatch.delenv("MH_RECOVER_MIN", raising=False)
    a = Agent(str(env), mode=mode)
    a.interactive = (lambda: True) if watched else (lambda: False)
    return a


def test_interactive_chat_waits_3_min_unattended_run_keeps_30(env, monkeypatch):  # noqa: F811
    assert _agent(env, monkeypatch, True)._recover_budget() == 180
    assert _agent(env, monkeypatch, False)._recover_budget() == 1800
    assert _agent(env, monkeypatch, True, "auto")._recover_budget() == 900   # Full access waits out a short outage
    monkeypatch.setenv("MH_RECOVER_INTERACTIVE_MIN", "2")
    assert _agent(env, monkeypatch, True)._recover_budget() == 120
    monkeypatch.setenv("MH_RECOVER_MIN", "7")                       # an explicit setting still wins for both
    a = Agent(str(env), mode="auto")
    a.interactive = lambda: True
    assert a._recover_budget() == 420


def test_the_budget_is_shared_by_every_recovery_of_a_call(env, monkeypatch):  # noqa: F811
    a = _agent(env, monkeypatch, True)
    seen, events = [], []
    a.emit = events.append

    class H:
        def wait_until_up(self, probe, sleep, emit, budget_s, check_stop):
            seen.append(budget_s)
            emit({"type": "status", "down": True, "text": "The model endpoint isn't answering. Checking again in 9 s."})
            return False
    a._down_spent = 170.0                                            # earlier recoveries already waited 170 s
    assert a._await_endpoint(H(), "http://x", "k", "m") is False
    assert seen == [pytest.approx(10.0, abs=1)]
    assert events[0]["host"] == a._endpoint_host()                   # the page names the endpoint


def test_outage_in_a_chat_ends_with_the_host_and_the_way_out(env, monkeypatch):  # noqa: F811
    port = _free_port()
    monkeypatch.setenv("MESHPOOL_BASE_URL", f"http://127.0.0.1:{port}/v1")
    monkeypatch.setenv("MH_RECOVER_INTERACTIVE_MIN", "0.02")         # about a second instead of 3 min
    monkeypatch.setattr(core.GW, "BACKOFF_S", 0.05)
    a = _agent(env, monkeypatch, True)
    ev: list = []
    a.emit = ev.append
    t0 = time.time()
    a.send("hi")
    assert time.time() - t0 < 30
    errs = [e for e in ev if e.get("type") == "error"]
    assert len(errs) == 1, ev
    err = errs[0]
    # an address and port mean nothing to the people meshpool is for: the text says "the model service" and the event
    # still carries the host for the page
    assert err["text"].startswith("Can't reach the model service. It did not answer for 1 min,"), err
    assert "Settings" in err["text"] and err.get("again") and err.get("settings") and err.get("host")
    down = [e for e in ev if e.get("type") == "status" and e.get("down") is True]
    assert down and all(e.get("host") == f"127.0.0.1:{port}" for e in down)


def test_retry_now_skips_the_backoff(monkeypatch, tmp_path):
    from meshpool_harness.core import gateway as GW
    GW.reset()
    monkeypatch.setenv("MH_SLOTS_DIR", str(tmp_path / "slots"))
    h = GW.health("http://127.0.0.1:9/v1", "k", "m")
    h.check(lambda: "HTTP 0: refused")
    assert h.is_down() and h.next_probe > time.time()
    assert GW.probe_now() >= 1
    assert h.next_probe == 0.0
    GW.reset()


def test_probe_route_is_served():
    from pathlib import Path
    src = (Path(core.__file__).resolve().parents[1] / "ui" / "server.py").read_text(encoding="utf-8")
    assert "|retry|probe)" in src
