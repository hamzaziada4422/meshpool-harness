"""0.0.52, soak finding: what the app keeps for each turn and each chat has to be let go again. An app left open grew
by about 1 MB a minute of steady use."""
import gc
import weakref

import pytest

from meshpool_harness.core import usage as U


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    monkeypatch.delenv("MH_USAGE_LEDGER", raising=False)
    U._TASKS.clear()
    getattr(U, "_TASKS_RECENT", {}).clear()
    yield tmp_path
    U.flush()


def _turn(n: int) -> "U.Task":
    t = U.start_task(chat=f"c{n}", budget_usd=1.0, label="task")
    for _ in range(3):
        U.record("deepseek-v4-flash", {"prompt_tokens": 1000, "completion_tokens": 50}, task=t)
    return t


def test_the_calls_of_old_turns_are_not_kept_in_memory(home):
    refs = [weakref.ref(_turn(n)) for n in range(300)]
    gc.collect()
    assert sum(r() is not None for r in refs) <= 64


def test_an_old_turn_reads_back_with_its_limit_and_its_spending(home):
    first = _turn(0)
    tid, spent, budget = first.id, first.spent(), first.budget
    assert spent > 0
    del first
    for n in range(1, 200):
        _turn(n)
    U.flush()
    gc.collect()
    again = U.get_task(tid)
    assert again.budget == budget and again.spent() == pytest.approx(spent) and len(again.records()) == 3


def test_a_turn_still_running_stays_the_same_object(home):
    """A second object would report the turn's calls twice (poll)."""
    running = _turn(0)
    assert len(running.poll()) == 3
    for n in range(1, 200):
        _turn(n)
    assert U.get_task(running.id) is running and running.poll() == []


def test_a_sub_task_counts_toward_its_parent_after_many_turns(home):
    parent = _turn(0)
    before = parent.spent()
    for n in range(1, 200):
        _turn(n)
    child = U.start_task(chat="c0", parent=parent, label="subagent")
    U.record("deepseek-v4-flash", {"prompt_tokens": 1000, "completion_tokens": 50}, task=child)
    assert parent.spent() > before and [t.id for t in child.chain()] == [child.id, parent.id]
