"""0.0.52: what a deck waited for without need: one slow web page, and the slide library read at the first draw."""
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout

import pytest

from engines.forge import library_index as LX
from engines.research import library as RL


def test_one_slow_page_does_not_hold_the_research(monkeypatch):
    monkeypatch.setattr(RL, "QUIET_S", 0.2)
    stop, got, t = threading.Event(), [], time.time()
    with ThreadPoolExecutor(5) as ex:
        futs = {ex.submit(lambda i=i: i if i else stop.wait(20)): i for i in range(5)}
        with pytest.raises(FutureTimeout):
            for f in RL._until_quiet(futs, time.time() + 20):
                got.append(futs[f])
        took = time.time() - t
        stop.set()
    assert sorted(got) == [1, 2, 3, 4] and took < 5


def test_research_waits_for_most_pages_until_its_time_is_up(monkeypatch):
    monkeypatch.setattr(RL, "QUIET_S", 0.05)
    with ThreadPoolExecutor(3) as ex:
        futs = {ex.submit(lambda i=i: time.sleep(0.3 * bool(i)) or i): i for i in range(3)}
        assert sorted(f.result() for f in RL._until_quiet(futs, time.time() + 9)) == [0, 1, 2]     # one of three is not most
        assert sorted(f.result() for f in RL._until_quiet(futs, None)) == [0, 1, 2]


def test_the_library_is_read_before_the_first_slide_is_drawn(monkeypatch):
    built, sig = [], "s1"
    monkeypatch.setattr(LX, "on", lambda: True)
    monkeypatch.setattr(LX, "_signature", lambda: sig)
    monkeypatch.setattr(LX, "_MEM", {})
    monkeypatch.setattr(LX, "index", lambda: built.append(1) or LX._MEM.setdefault(sig, {}))
    LX.warm().join(5)
    assert built == [1] and LX.warm() is None
    monkeypatch.setattr(LX, "_signature", lambda: 1 / 0)
    assert LX.warm() is None                                    # never stops a build
