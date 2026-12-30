"""The chat a test left running is waited for also when its thread got the number of a thread that had ended. conftest
remembered the threads of before a test by their ident, and the system gives a finished thread's ident to the next one
(26 to 49 times out of 50, measured), so test_a_summary_started_as_a_turn_ends_is_waited_for failed now and then."""
import sys
import threading
import time

import pytest

from meshpool_harness.ui import agent_api as A


class Older(threading.Thread):
    """A chat's thread of before the test: not this test's, so nobody waits for it."""
    waited_for = False

    def join(self, timeout=None):
        self.waited_for = True


@pytest.fixture(scope="class")
def around():
    """Set up before conftest's own fixture looks which threads run, and ended right after it waited for the others: the
    scope is the one test, a step wider than a function's, so that it goes around the fixture of every test."""
    go, kept, wrote = threading.Event(), threading.Event(), []
    early = threading.Thread(target=go.wait, daemon=True)          # runs when the test begins, and ends in it
    early.start()

    def chat():
        kept.wait(60)
    chat.__module__ = A.__name__
    older = Older(target=chat, daemon=True)
    older.start()
    yield early, go, wrote
    kept.set()
    assert wrote == ["turn", "summary"], "a thread with the number of an ended one was not waited for"
    assert not older.waited_for


def test_a_turn_whose_thread_has_the_number_of_an_ended_one_is_waited_for(around):
    early, go, wrote = around
    go.set()
    early.join()
    number = early.ident

    class Reused(threading.Thread):                                # what the system does by itself, here every time
        ident = property(lambda self: number)

    def summary():
        time.sleep(0.3)
        wrote.append("summary")

    def turn():                                                    # the thread it starts gets its number, as a summary does
        time.sleep(0.3)
        wrote.append("turn")
        Reused(target=summary, daemon=True).start()
    turn.__module__ = summary.__module__ = A.__name__
    Reused(target=turn, daemon=True).start()


def wait_for_chats(before, wait_s):
    sys.modules["conftest"]._stop_live_chats(before, wait_s)       # the copy this run loaded, as in test_late_summary_0052


def ended_thread():
    t = threading.Thread(target=int, daemon=True)
    t.start()
    t.join()
    return t


@pytest.mark.parametrize("module", ["meshpool_harness.ui.agent_api", "meshpool_harness.agent.core",
                                    "meshpool_harness.summaries"])
def test_a_number_the_system_gave_out_again_hides_no_thread(module):
    """The system's own reuse, nothing forced: again until a thread has the number of the ended one (mostly at once)."""
    wrote = []

    def late():
        time.sleep(0.1)
        wrote.append(module)
    late.__module__ = module
    for n in range(1, 51):
        go = threading.Event()
        early = threading.Thread(target=go.wait, daemon=True)
        early.start()
        before = set(threading.enumerate())
        go.set()
        early.join()
        t = threading.Thread(target=late, daemon=True)
        t.start()
        wait_for_chats(before, wait_s=20)
        assert wrote == [module] * n
        if t.ident == early.ident:
            break


def test_a_chain_of_threads_with_one_number_is_waited_for_to_its_end():
    number, wrote = ended_thread().ident, []

    class Reused(threading.Thread):
        ident = property(lambda self: number)

    def step(left):
        time.sleep(0.1)
        wrote.append(left)
        if left:
            Reused(target=step, args=(left - 1,), daemon=True).start()
    step.__module__ = A.__name__
    before = set(threading.enumerate())
    Reused(target=step, args=(4,), daemon=True).start()
    wait_for_chats(before, wait_s=20)
    assert wrote == [4, 3, 2, 1, 0]


def test_nobody_waits_for_older_threads_for_other_work_or_for_ever():
    go = threading.Event()

    def chat():
        go.wait(60)

    def other():
        go.wait(60)
    chat.__module__ = A.__name__
    older, helper, endless = (threading.Thread(target=f, daemon=True) for f in (chat, other, chat))
    older.start()
    before = set(threading.enumerate())
    helper.start()
    t0 = time.monotonic()
    wait_for_chats(before, wait_s=20)
    assert time.monotonic() - t0 < 10, "waited for a chat of before the test, or for a thread that is no chat's"
    endless.start()
    t0 = time.monotonic()
    wait_for_chats(before, wait_s=0.3)
    assert 0.3 <= time.monotonic() - t0 < 10, "a turn that never ends holds the next test for the time given, no longer"
    go.set()
    for t in (older, helper, endless):
        t.join()
