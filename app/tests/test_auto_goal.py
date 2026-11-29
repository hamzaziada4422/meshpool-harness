"""0.0.21 step 3: a bigger ask runs as a goal on its own (goal.auto_reason, Session._auto_goal).

The rule is narrow (a wrong guess costs turns): a request that ends with three or more steps, or says plainly it wants
the whole thing. Never a question, a short message, plan mode, a scheduled run or a chat with a goal already. An
automatic goal starts once its rubric is drafted (no 60 s wait) and its budgets are capped."""
import pytest

from meshpool_harness.agent import goal as G
from test_goal_mode import _until, chat  # noqa: F401  (the fixture: a real session on a fake model)

STEPS = ("Please do the following:\n1. Add a /health endpoint to the API\n2. Write tests for the new endpoint\n"
         "3. Update the README with the new route")


@pytest.mark.parametrize("text,why", [
    (STEPS, "a request with 3 steps"),
    ("Build me a small website for my bakery with a menu page, an about page and a contact form.", "Build me a small website"),
    ("Make all the tests pass in this repo, then commit the fix with a clear message please.", "Make all the tests pass"),
    ("Set up the whole data pipeline end to end: ingest the CSVs, clean them and load them into the warehouse.", "end to end"),
])
def test_a_bigger_ask_is_a_goal(text, why):
    assert why in G.auto_reason(text)


@pytest.mark.parametrize("text", [
    "What does this function do and why is it slow in production when the input list is long?",
    "Fix the typo in README.md where it says recieve instead of receive, thanks a lot for that.",
    "Can you build an app that tracks my running times and shows a weekly chart of my progress?",
    "explain how the build system works end to end in this repository, step by step please",
    "Our stack:\n- PostgreSQL database\n- Redis caching layer\n- Celery workers\nWhich one should we upgrade first?",
    "/review the changes",
    "1. a\n2. b\n3. c",                                          # three items, but far too short to be a job
])
def test_questions_short_messages_and_commands_are_not(text):
    assert G.auto_reason(text) == ""


def test_the_setting_turns_it_off(monkeypatch):
    monkeypatch.setenv("MH_AUTO_GOAL", "0")
    assert G.auto_reason(STEPS) == ""


def test_automatic_goals_are_capped_but_never_above_the_users_own_budget(monkeypatch):
    assert G.auto_budgets() == {"turns": 12, "checks": 4, "hours": 1.0}
    monkeypatch.setenv("MH_GOAL_TURNS", "5")
    assert G.auto_budgets()["turns"] == 5


def test_sending_a_bigger_ask_starts_a_goal_without_the_edit_wait(chat):  # noqa: F811
    s = chat()
    out = s.send(STEPS)
    assert out == {"queued": False, "goal": True}
    st = s.gs
    assert st and st["auto"] == "a request with 3 steps" and st["budgets"]["freeze_s"] == 0
    assert st["budgets"]["turns"] == 12 and st["budgets"]["checks"] == 4
    assert any(e.get("type") == "status" and e.get("auto") and "bigger job" in e.get("text", "") for e in s.events)
    _until(lambda: s.gs.get("status") not in ("drafting", "review"), 30, "the automatic goal starting")


def test_a_normal_message_stays_a_normal_turn(chat, monkeypatch):  # noqa: F811
    s = chat()
    s.send("Fix the typo in README.md where it says recieve instead of receive, thanks a lot for that.")
    assert not s.gs or not s.gs.get("auto")
    monkeypatch.setenv("MH_AUTO_GOAL", "0")
    t = chat()
    assert t.send(STEPS).get("goal") is None and not t.gs


def test_plan_mode_never_starts_an_automatic_goal(chat):  # noqa: F811
    s = chat()
    s.agent.plan = True
    assert s.send(STEPS).get("goal") is None and not s.gs
