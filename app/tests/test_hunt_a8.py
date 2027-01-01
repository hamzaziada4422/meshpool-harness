"""Found in use, 1 January 2027, eighth round: a scheduled task that waits behind a long one, the folder of a chat that is being deleted,
Undo over an open file. Stand-ins, no network."""
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_hunt_a1 import A, home_chat  # noqa: E402,F401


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


# ---------- a chat that starts in the private folder of one that is being deleted ---------------------------------------------------------------
@pytest.fixture
def cleared(A, home_chat, monkeypatch):  # noqa: F811
    """Clears all chats; `started` is what the person does just before the first one goes, or while it is being stopped (late)."""
    from test_fork_files_0054 import _two

    from meshpool_harness.ui import account_api as AC
    reads, ties = [], getattr(A, "chat_ties", None)
    if ties:
        monkeypatch.setattr(A, "chat_ties", lambda: (reads.append(1), ties())[1])
    act = A.thread_action

    def clear(started, late=False):
        new = []

        def once():
            if not new:
                new.append(started())
        if late:
            close = home_chat.close
            monkeypatch.setattr(home_chat, "close", lambda *a, **k: (once(), close(*a, **k))[1])
        else:
            monkeypatch.setattr(A, "thread_action", lambda *a, **k: (once(), act(*a, **k))[1])
        AC.clear_chats()
        return new[0], len(reads)
    clear.chat = lambda folder: _two(A, folder=folder)
    return clear


@pytest.mark.parametrize("late", [False, True])
def test_a_chat_that_starts_in_the_folder_of_one_being_deleted_keeps_it(A, home_chat, cleared, late):  # noqa: F811
    wd = Path(home_chat.workdir)
    new, reads = cleared(lambda: cleared.chat(str(wd)), late)
    assert not (A.SESSIONS / home_chat.id).exists() and (wd / "list.csv").is_file()
    assert reads <= 1 and A.read_meta(new.id)["scratch"] is True
    A._purge(new.id, force=True)                                     # it is the new chat's own now, and goes with it
    assert not wd.exists()


def test_an_ordinary_new_chat_does_not_make_the_list_be_read_again(A, home_chat, cleared, tmp_path):  # noqa: F811
    wd = Path(home_chat.workdir)
    (tmp_path / "work").mkdir()
    others = [cleared.chat(str(tmp_path / "work")).id for _ in range(3)]
    new, reads = cleared(lambda: cleared.chat(str(tmp_path / "work")))
    assert reads <= 1 and not wd.exists() and (A.SESSIONS / new.id).exists()
    assert not any((A.SESSIONS / o).exists() for o in others)


# ---------- Undo over a file that is open ------------------------------------------------------------------------------------------------------
def _undo(tmp_path, locks, n=1):
    """A turn that changed Plan.pptx, made `n` letters and removed old.txt; the person changed letter 7 since."""
    from meshpool_harness.checkpoints import Checkpoints
    root = tmp_path / "w"
    root.mkdir()
    (root / "Plan.pptx").write_bytes(b"old")
    (root / "old.txt").write_text("x")
    cp = Checkpoints(str(root), tmp_path / "store")
    cp.begin_turn("change the title")
    (root / "Plan.pptx").write_bytes(b"new, longer")
    (root / "old.txt").unlink()
    for i in range(1, n + 1):
        (root / f"Letter {i:02}.docx").write_bytes(b"letter %d" % i)
    cp.end_turn()
    if n >= 7:
        (root / "Letter 07.docx").write_bytes(b"theirs")
    for lock in locks:
        (root / lock).write_bytes(b"")
    return root, cp


@pytest.mark.parametrize("lock, name", [("~$Plan.pptx", "Plan.pptx"), (".~lock.Plan.pptx#", "Plan.pptx"), ("~$tter 01.docx", "Letter 01.docx")])
def test_undo_says_that_a_file_is_open_and_still_undoes_it(tmp_path, monkeypatch, lock, name):
    from meshpool_harness.ui import agent_api as A
    root, cp = _undo(tmp_path, [lock])
    assert cp.revert_to_before(1, dry=True).get("open") == [name]
    r = cp.revert_to_before(1)
    said = A.undo_message(r)[0]
    assert (root / "Plan.pptx").read_bytes() == b"old" and not (root / "Letter 01.docx").exists()
    assert f"{name} looks open in another program: close it there without saving" in said and "Plan.pptx" in said.split("looks open")[0]


def test_undo_says_nothing_of_a_file_it_does_not_touch_or_that_is_closed(tmp_path):
    from meshpool_harness.ui import agent_api as A
    root, cp = _undo(tmp_path, ["~$Other.pptx", "~$tter 07.docx"], n=7)
    assert cp.revert_to_before(1, dry=True)["open"] == []
    r = cp.revert_to_before(1)
    assert "open" not in r and "looks open" not in A.undo_message(r)[0]
