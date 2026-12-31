"""The summary a finished chat starts ends with its test: one that outlived it asked for a model slot in the machine's
real temp folder, because the test's own settings were gone by then."""
import sys
import threading
import time

import pytest

from meshpool_harness import summaries as SU
from meshpool_harness.ui import agent_api as A


@pytest.mark.parametrize("one_just_ended", [False, True])
def test_a_summary_started_as_a_turn_ends_is_waited_for(monkeypatch, one_just_ended):
    """Also when a thread from before the test has just ended: the system gives its number to the next one."""
    done = []

    def slow(sid):
        time.sleep(0.4)
        done.append(sid)
    slow.__module__ = SU.__name__
    monkeypatch.setattr(SU, "on_idle", slow)

    def turn_ends():
        time.sleep(0.2)
        SU.on_idle_async("c1")
    turn_ends.__module__ = A.__name__
    old = threading.Thread(target=time.sleep, args=(0.05,))
    if one_just_ended:
        old.start()
    before = set(threading.enumerate())
    if one_just_ended:
        old.join()
    threading.Thread(target=turn_ends, daemon=True).start()
    sys.modules["conftest"]._stop_live_chats(before)      # the copy this run loaded: a second one would move the data folder
    assert done == ["c1"]
