"""Found in use, 1 January 2027, eighth round: a scheduled task that waits behind a long one, the folder of a chat that is being deleted,
Undo over an open file, a file sent along from an editor, a paper that was renamed, the card of an Office edit. Stand-ins, no network."""
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))


# ---------- a scheduled task that waits behind a long one --------------------------------------------------------------------------------------
@pytest.fixture()
def queue(tmp_path, monkeypatch):
    """Two due tasks; `meanwhile` is what happens while the first one works. Gives the names that were started, by whom."""
    from meshpool_harness import assistant as AS
    from meshpool_harness import config as C
    from meshpool_harness import scheduler_os as SO
    from meshpool_harness.ui import agent_api as A
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MESHPOOL_HEADLESS", "1")
    monkeypatch.setattr(C, "load_into_env", lambda *a, **k: None)
    started = []

    class Q:
        def now(self, *names, **kw):
            def go(rows):
                for t in rows:
                    if t["name"] in names:
                        t.update({"next_run": time.time() - 1}, **kw)
            AS._mutate(go)

        def over(self, name):
            """The claim of a task that waits runs out (15 minutes)."""
            def go(rows):
                for t in rows:
                    if t["name"] == name:
                        t["lease"]["until"] = time.time() - 1
            AS._mutate(go)

        def id(self, name):
            return next(t["id"] for t in AS.tasks() if t["name"] == name)

        def run(self, meanwhile):
            class Chat:
                events, todo = [], [meanwhile]

                @property
                def state(self):                                 # asked while the first one works
                    while self.todo:
                        self.todo.pop()()
                    return "idle"

            def start(t):
                started.append(t["name"])
                AS.set_thread(t["id"], "chat")
                return "chat"
            chat = Chat()
            monkeypatch.setattr(A, "get", lambda sid: chat)
            monkeypatch.setattr(A, "run_scheduled", start)
            failed = []
            ran = SO.run_due(failed)
            assert failed == [] and ran == len(started)
            return started

        def row(self, name):
            return next(t for t in AS.tasks() if t["name"] == name)
    q = Q()
    AS.add_task("first", "p", "every", minutes=15)
    AS.add_task("second", "p", "every", minutes=15)
    q.now("first", "second")
    return q


def test_a_task_another_process_started_while_it_waited_is_left_out(queue):
    from meshpool_harness import assistant as AS

    def other():
        queue.over("second")
        queue.now("second")
        assert [t["name"] for t in AS.due()] == ["second"]
    assert queue.run(other) == ["first"]
    assert not queue.row("second").get("last_error")


def test_a_task_that_ran_to_its_end_elsewhere_is_not_run_once_more(queue):
    from meshpool_harness import assistant as AS

    def run_now():
        queue.over("second")
        token = AS.claim(queue.id("second"))
        AS.set_thread(queue.id("second"), "other")
        AS.release(queue.id("second"), token)
    assert queue.run(run_now) == ["first"]


def test_a_task_deleted_while_it_waited_is_left_out(queue):
    from meshpool_harness import assistant as AS
    assert queue.run(lambda: AS.delete_task(queue.id("second"))) == ["first"]


def test_a_task_nobody_took_runs_and_is_claimed_again(queue):
    from meshpool_harness import assistant as AS
    assert queue.run(lambda: queue.over("second")) == ["first", "second"]
    assert queue.row("second")["lease"]["until"] > time.time() + 600
    assert AS.claim(queue.id("second")) is None                     # Run now says that it is still running


@pytest.mark.parametrize("lease", ["gone", "of an older version, run out"])
def test_a_one_time_task_is_not_lost_when_who_took_it_never_started_it(queue, lease):
    from meshpool_harness import assistant as AS
    queue.now("second", when="once", at="2099-01-01T09:00")

    def taken():
        queue.over("second")
        token = AS.claim(queue.id("second"))
        if lease == "gone":
            AS.release(queue.id("second"), token)
        else:
            def go(rows):
                for t in rows:
                    if t["name"] == "second":
                        t["lease"] = {"token": "x", "until": time.time() - 1, "pid": os.getpid()}
            AS._mutate(go)
    assert queue.run(taken) == ["first", "second"]


def test_a_live_claim_of_an_older_version_counts(queue):
    from meshpool_harness import assistant as AS

    def taken():
        def go(rows):
            for t in rows:
                if t["name"] == "second":
                    t["lease"] = {"token": "x", "until": time.time() + 600, "pid": 1}
        AS._mutate(go)
    assert queue.run(taken) == ["first"]
