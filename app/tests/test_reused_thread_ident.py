"""The chat a test left running is waited for also when its thread got the number of a thread that had ended. conftest
remembered the threads of before a test by their ident, and the system gives a finished thread's ident to the next one
(26 to 49 times out of 50, measured), so test_a_summary_started_as_a_turn_ends_is_waited_for failed now and then."""
import threading
import time

import pytest

from meshpool_harness.ui import agent_api as A


class Older(threading.Thread):
    """A chat's thread of before the test: not this test's, so nobody waits for it."""
    waited_for = False

    def join(self, timeout=None):
        self.waited_for = True


@pytest.fixture(scope="module", autouse=True)
def around():
    """Set up before conftest's own fixture looks which threads run, and ended after it waited for the others."""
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
