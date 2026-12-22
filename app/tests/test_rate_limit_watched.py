"""A model service that answers 429 to every call, in a chat someone is watching (0.0.52 acceptance run: "Still working
on it" for over ten minutes, with a counter that started again at every try). The chat says the model is busy, when it
tries again and how long it keeps trying; a watched chat gives up after minutes, a scheduled run after 30. No network."""
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402
from meshpool_harness.ui import agent_api as A  # noqa: E402

TURN = {"in": 0, "cached": 0, "out": 0, "calls": 0}
BUSY = "HTTP 429: too many requests"


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    for k in ("MH_RATE_LIMIT_WAIT_S", "MESHPOOL_HEADLESS"):
        monkeypatch.delenv(k, raising=False)


def _agent(tmp_path, msg=BUSY, mode="ask", watched=True, ok_after=None):
    ev, waits, calls = [], [], []
    a = Agent(str(tmp_path), mode=mode, emit=ev.append)
    a.interactive = lambda: watched
    a._sleep = waits.append

    def post(base, key, body, stream):
        calls.append(1)
        if ok_after is not None and len(calls) > ok_after:
            return {"choices": [{"message": {"role": "assistant", "content": "done"}, "finish_reason": "stop"}],
                    "usage": {}}, False
        raise RuntimeError(msg)
    a._post = post
    return a, ev, waits, calls


@pytest.mark.parametrize("mode,watched,secs", [("ask", True, 300), ("auto", True, 900), ("ask", False, 1800),
                                               ("auto", False, 1800)])
def test_how_long_a_busy_model_is_waited_for(tmp_path, mode, watched, secs):
    a, _, waits, _ = _agent(tmp_path, mode=mode, watched=watched)
    with pytest.raises(RuntimeError, match="HTTP 429"):
        a._chat(dict(TURN))
    assert sum(waits) == pytest.approx(secs)


def test_a_run_with_the_app_closed_keeps_the_long_wait(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HEADLESS", "1")
    a, _, waits, _ = _agent(tmp_path)
    with pytest.raises(RuntimeError):
        a._chat(dict(TURN))
    assert sum(waits) == pytest.approx(1800)


def test_a_wait_the_service_states_is_kept_in_a_watched_chat(tmp_path):
    a, _, waits, calls = _agent(tmp_path, BUSY + " [retry-after: 600]", ok_after=1)
    a._chat(dict(TURN))
    assert waits == [600.0] and len(calls) == 2                      # not cut to the 5 minutes, not tried early
    a, _, waits, calls = _agent(tmp_path, BUSY + " [retry-after: 600]")
    with pytest.raises(RuntimeError):
        a._chat(dict(TURN))
    assert waits == [600.0] and len(calls) == 2                      # and once only: then the chat says so and stops
    a, _, waits, calls = _agent(tmp_path, BUSY + " [retry-after: 7200]")
    with pytest.raises(RuntimeError, match="resets in"):
        a._chat(dict(TURN))
    assert waits == [] and len(calls) == 1                           # two hours: said at once, never tried early


def test_the_wait_is_told_with_the_next_try_and_the_time_left(tmp_path):
    a, ev, waits, _ = _agent(tmp_path)
    seen = []
    a._sleep = lambda s: (waits.append(s), seen.append(a.rate_wait()))
    with pytest.raises(RuntimeError):
        a._chat(dict(TURN))
    assert [round(x["next"]) for x in seen] == [round(w) for w in waits]
    left = [x["left"] for x in seen]
    assert left[0] == pytest.approx(300, abs=1) and left == sorted(left, reverse=True)     # it only ever goes down
    assert left[-1] == pytest.approx(waits[-1], abs=1)               # the last try is the end of it
    assert a.rate_wait() is None                                     # the call is over
    first = next(e for e in ev if e.get("busy"))
    assert first["type"] == "status" and "endpoint" not in first["text"]
    assert "busy" in first["text"] and "3 s" in first["text"] and "5 min" in first["text"], first["text"]


def test_the_end_says_how_long_it_tried_and_offers_try_again(tmp_path):
    a, ev, _, _ = _agent(tmp_path)
    a.send("build the report")
    err = [e for e in ev if e["type"] == "error"][-1]
    assert "for 5 min" in err["text"] and "kept" in err["text"] and "Try again" in err["text"] and err["again"] is True
    a, ev, _, _ = _agent(tmp_path, BUSY + " [retry-after: 7200]")
    a.send("build the report")
    err = [e for e in ev if e["type"] == "error"][-1]
    assert "in 2.0 h" in err["text"].split("(HTTP")[0] and err["again"] is True, err["text"]


def test_stop_ends_the_wait_at_once(tmp_path):
    a, ev, _, calls = _agent(tmp_path, BUSY + " [retry-after: 60]")
    del a._sleep                                                     # the real one
    th = threading.Thread(target=a.send, args=("go",), daemon=True)
    th.start()
    end = time.time() + 20
    while a.rate_wait() is None and time.time() < end:
        time.sleep(0.02)
    t0 = time.time()
    a.stop()
    th.join(10)
    assert not th.is_alive() and time.time() - t0 < 2 and len(calls) == 1
    assert [e for e in ev if e["type"] == "interrupted"] and a.rate_wait() is None


def test_the_line_goes_when_the_model_answers(tmp_path):
    a, ev, _, _ = _agent(tmp_path, ok_after=2)
    a.send("go")
    line = next(e for e in ev if e.get("busy"))
    assert A._RETRY_RE.search(line["text"]), line                    # Session.emit marks it, and retry_ok removes it
