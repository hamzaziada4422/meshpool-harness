"""/goal: when a chat keeps going on its own, and the branch change list in the Git panel."""
import subprocess
import threading
from pathlib import Path

from meshpool_harness.agent.core import Agent
from meshpool_harness.ui import agent_api as A
from meshpool_harness.ui import workbench as W


def session(goal="ship it"):
    s = A.Session.__new__(A.Session)
    s.events, s.lock, s.goal, s._goal_idle, s.id = [], threading.RLock(), goal, 0, "test-goal"
    s.emit = lambda ev: s.events.append(ev)
    return s


def turn(s, reply, acted=True, extra=(), after=()):
    s.events += [{"type": "user", "text": "go"}, *([{"type": "tool_end"}] if acted else []), *extra,
                 {"type": "assistant", "text": reply}, *after, {"type": "turn_end"}]


def checker(status):
    """A fake independent check (goal mode, 0.0.20): every criterion of the frozen rubric gets `status`."""
    return lambda s, st, why: {"items": [{"id": c["id"], "status": status, "evidence": "looked"} for c in st["rubric"]],
                               "gates": []}


def test_goal_continues_until_the_independent_check_says_it_is_met(monkeypatch):
    # 0.0.20: "GOAL: DONE" is read as READY. It asks for a check; the check, not the agent, ends the goal.
    monkeypatch.setattr(A, "write_meta", lambda *a, **k: {})
    s = session()
    s.goal_checker = checker("met")
    turn(s, "Wrote part 1.\nGOAL: CONTINUE with part 2")
    assert s._goal_next(0) == (A.GOAL_NEXT, [])
    n = len(s.events)
    turn(s, "All done and tested.\nGOAL: DONE")
    assert s._goal_next(n) is None and s.goal == ""
    assert s.events[-1]["text"].startswith("Met: 10/10 after 1 check.")


def test_the_agents_own_done_never_ends_the_goal(monkeypatch):
    monkeypatch.setattr(A, "write_meta", lambda *a, **k: {})
    s = session()
    s.goal_checker = checker("not_met")
    turn(s, "All done.\nGOAL: DONE")
    assert s._goal_next(0) == (A.GOAL_NEXT, []) and s.goal == "ship it"
    assert any(e.get("type") == "goal_check" and "Below the bar" in e["text"] for e in s.events)


def test_goal_pauses_for_the_user_errors_and_no_progress(monkeypatch):
    monkeypatch.setattr(A, "write_meta", lambda *a, **k: {})
    s = session()
    turn(s, "Which database should I use?")                       # a question: no GOAL line
    assert s._goal_next(0) is None and s.goal == "ship it" and s.gs["status"] == "paused"
    s._goal_turn_start("Use Postgres")                             # the user's reply carries the goal on
    n = len(s.events)
    turn(s, "GOAL: CONTINUE", after=[{"type": "error", "text": "API down"}])   # the turn ENDED on the error
    assert s._goal_next(n) is None and "error" in s.events[-1]["text"]
    s._goal_turn_start("try again")
    n = len(s.events)
    turn(s, "Thinking.\nGOAL: CONTINUE", acted=False)
    assert s._goal_next(n) == (A.GOAL_NEXT, [])
    n = len(s.events)
    turn(s, "Still thinking.\nGOAL: CONTINUE", acted=False)       # two idle turns in a row: stuck, it stops
    assert s._goal_next(n) is None and "without doing anything" in s.events[-1]["text"]


def test_runs_stop_only_at_a_very_high_ceiling_by_default(tmp_path):
    # no step cap by default (owner, Dec 2026: long tasks run to the end); MH_MAX_STEPS or max_steps sets one
    assert Agent(str(tmp_path))._step_cap() == 0
    assert Agent(str(tmp_path), max_steps=12)._step_cap() == 12


def test_branch_changes(tmp_path, monkeypatch):
    monkeypatch.setattr(W, "check_root", lambda r: Path(r))
    g = lambda *a: subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *a], cwd=tmp_path,  # noqa: E731
                                  check=True, capture_output=True)
    g("init", "-q", "-b", "main")
    (tmp_path / "keep.py").write_text("a\nb\nc\n")
    (tmp_path / "old.txt").write_text("gone\n")
    (tmp_path / "move.md").write_text("same text\n" * 5)
    g("add", "-A"); g("commit", "-qm", "base")
    g("checkout", "-qb", "feature")
    (tmp_path / "keep.py").write_text("a\nB\nc\nd\n")
    (tmp_path / "new.py").write_text("x\ny\n")
    (tmp_path / "old.txt").unlink()
    (tmp_path / "move.md").rename(tmp_path / "moved.md")
    g("add", "-A"); g("commit", "-qm", "work")
    c = W.branch_changes(str(tmp_path), "main")
    by = {f["path"]: f for f in c["files"]}
    assert c["base"] == "main" and c["count"] == 4
    assert by["new.py"]["status"] == "added" and by["new.py"]["added"] == 2
    assert by["old.txt"]["status"] == "deleted" and by["old.txt"]["removed"] == 1
    assert by["keep.py"]["status"] == "changed" and (by["keep.py"]["added"], by["keep.py"]["removed"]) == (2, 1)
    assert by["moved.md"]["status"] == "renamed" and by["moved.md"]["from"] == "move.md"
    assert (c["added"], c["removed"]) == (4, 2)


def test_goal_never_gives_up_on_an_outage(monkeypatch):
    monkeypatch.setattr(A, "write_meta", lambda *a, **k: {})
    monkeypatch.setattr(A, "GOAL_NET_WAIT_S", 0.01)
    s = session()
    s.agent = type("Ag", (), {"_stop": False})()
    down = {"type": "error", "text": "Couldn't reach the model, even after waiting. (HTTP 0: timed out)"}
    busy = {"type": "error", "text": "The model is busy right now. Wait a minute. (HTTP 429: Max parallel request "
                                     "limit reached)"}
    n = len(s.events)
    turn(s, "", extra=[busy])                                      # a key whose slots are full: wait it out too
    assert s._goal_next(n) == (A.GOAL_NEXT, [])
    s._goal_net = 0
    for i in range(1, 6):                                         # however long the outage: pick up again
        n = len(s.events)
        turn(s, "", extra=[down])
        assert s._goal_next(n) == (A.GOAL_NEXT, []) and f"(try {i})" in s.events[-1]["text"]
    n = len(s.events)
    turn(s, "Back on it.\nGOAL: CONTINUE")                        # a good turn resets the count
    assert s._goal_next(n) == (A.GOAL_NEXT, []) and s._goal_net == 0
    s.agent._stop = True                                           # Stop ends the wait
    n = len(s.events)
    turn(s, "", extra=[down])
    assert s._goal_next(n) is None
    s.agent._stop, s.goal = False, ""                              # so does clearing the goal
    n = len(s.events)
    turn(s, "", extra=[down])
    assert s._goal_next(n) is None


def test_a_message_queued_during_the_outage_wait_goes_next(monkeypatch):
    import time
    monkeypatch.setattr(A, "write_meta", lambda *a, **k: {})
    monkeypatch.setattr(A, "GOAL_NET_WAIT_S", 5)
    s = session()
    s.queue, s._stop_req = [], False
    s.agent = type("Ag", (), {"_stop": False})()                   # an ACP harness: no steers, a queue instead
    threading.Timer(0.3, lambda: s.queue.append(("stop the report and summarise", []))).start()
    turn(s, "", extra=[{"type": "error", "text": "Couldn't reach the model. (HTTP 0: timed out)"}])
    t0 = time.time()
    assert s._goal_next(0) == ("stop the report and summarise", []) and time.time() - t0 < 10
    assert s.queue == []
