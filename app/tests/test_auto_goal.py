"""0.0.21 step 3: a bigger ask runs as a goal on its own (goal.auto_reason, Session._auto_goal).

The rule is narrow (a wrong guess costs turns): a request that ends with three or more steps, each an instruction.
Never a question, a short message, a bug report's steps, a list of errors, a list in a code block, plan mode, a
one-shot run, a scheduled run, an ACP agent or a chat with a goal already. An automatic goal starts once its rubric
is drafted (no 60 s wait), its budgets are capped, and the message reaches the first turn whole."""
import threading
import time

import pytest

from meshpool_harness.agent import goal as G
from test_goal_mode import _until, chat  # noqa: F401  (the fixture: a real session on a fake model)

STEPS = ("Please do the following:\n1. Add a /health endpoint to the API\n2. Write tests for the new endpoint\n"
         "3. Update the README with the new route")


def test_a_request_that_ends_with_three_steps_is_a_goal():
    assert G.auto_reason(STEPS) == "a request with 3 steps"


@pytest.mark.parametrize("text", [
    "What does this function do and why is it slow in production when the input list is long?",
    "Fix the typo in README.md where it says recieve instead of receive, thanks a lot for that.",
    "Can you build an app that tracks my running times and shows a weekly chart of my progress?",
    "explain how the build system works end to end in this repository, step by step please",
    "/review the changes",
    "1. a\n2. b\n3. c",
    # second review of step 3: ordinary requests that a phrase alone used to turn into a goal
    "Run the end-to-end tests and tell me which ones fail, with the error for each one please, thanks a lot.",
    "Don't rewrite it from scratch, just fix the null check in parser.py where the token can be missing at the end.",
    "Please build the frontend and paste the error output here so I can see what breaks in the bundle step.",
    "We are not going to build a dashboard; just export the numbers to a CSV file in the reports folder please.",
    "The app crashes on save. Steps to reproduce:\n1. Open the editor window\n2. Type some text\n3. Press save twice",
    "I get these errors when the page loads in production after the deploy:\n- TypeError in app.js\n- ReferenceError "
    "foo\n- Warning about keys",
    "Can you tell me whether these modules are still used anywhere in the project code:\n- parser\n- lexer\n- cache",
    "Fix this workflow file so it runs on push to main and only once for each commit:\n```\nsteps:\n- run: a\n- run: "
    "b\n- run: c\n```",
])
def test_questions_short_messages_and_lists_that_are_not_jobs_are_not(text):
    assert G.auto_reason(text) == ""


def test_the_setting_turns_it_off(monkeypatch):
    monkeypatch.setenv("MH_AUTO_GOAL", "0")
    assert G.auto_reason(STEPS) == ""


def test_automatic_goals_are_capped_but_never_above_the_users_own_budget(monkeypatch):
    assert G.auto_budgets() == {"turns": 12, "checks": 4, "hours": 1.0}
    monkeypatch.setenv("MH_GOAL_TURNS", "5")
    assert G.auto_budgets()["turns"] == 5
    monkeypatch.setenv("MH_GOAL_HOURS", "0")                       # "no limit" for the user's own goals
    assert G.auto_budgets()["hours"] == 1.0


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


# ---------- second review of step 3 -------------------------------------------------------------------------------------
def _slow_draft(s):
    """The rubric draft waits until released, so a test can act while the goal is still drafting."""
    go = threading.Event()

    def drafter(sess, st):
        go.wait(20)
        return G.fallback_rubric(st["goal"], st["mode"])
    s.goal_drafter = drafter
    return go


def _user_texts(s):
    return [e.get("text", "") for e in s.events if e.get("type") == "user"]


def test_clearing_before_it_starts_sends_the_message_as_a_normal_turn(chat):  # noqa: F811
    s = chat()
    go = _slow_draft(s)
    assert s.send(STEPS).get("goal")
    s.set_goal("")                                                  # the goal card's Clear, while the rubric drafts
    go.set()
    _until(lambda: any(STEPS in t for t in _user_texts(s)), 30, "the message sent as a normal turn")
    assert s.gs.get("status") == "cleared" and sum(STEPS in t for t in _user_texts(s)) == 1


def test_stop_before_it_starts_cancels_it_and_sends_nothing(chat):  # noqa: F811
    s = chat()
    go = _slow_draft(s)
    assert s.send(STEPS).get("goal")
    s.stop()
    go.set()
    time.sleep(1.0)
    assert s.gs.get("status") == "cleared" and not _user_texts(s)
    assert any("was not sent" in e.get("text", "") for e in s.events if e.get("type") == "status")


def test_a_message_sent_while_the_rubric_drafts_joins_the_first_turn(chat):  # noqa: F811
    s = chat()
    go = _slow_draft(s)
    assert s.send(STEPS).get("goal")
    assert s.send("Also use TypeScript for the new endpoint, please.").get("goal")
    assert "Also use TypeScript" in s.gs["first"] and s.gs["first"].startswith(STEPS)
    go.set()
    _until(lambda: any("Also use TypeScript" in t for t in _user_texts(s)), 30, "the first goal turn")
    assert all(not t.startswith("Also use TypeScript") for t in _user_texts(s))     # never ahead of the request


def test_the_whole_message_reaches_the_first_turn(chat):  # noqa: F811
    s = chat()
    go = _slow_draft(s)
    long_ask = ("Context: " + "the service handles payments for many shops across regions. " * 60 + "\n" + STEPS)
    assert len(long_ask) > 2000
    assert s.send(long_ask).get("goal")
    assert s.gs["first"] == long_ask and len(s.gs["goal"]) <= 2000
    go.set()
    _until(lambda: any("Update the README with the new route" in t for t in _user_texts(s)), 30, "the first turn")


def test_one_shot_runs_plan_mode_and_acp_agents_never_start_one(chat):  # noqa: F811
    s = chat()
    s.agent.headless = True                                         # meshpool -p
    assert not s.send(STEPS).get("goal") and not s.gs
    t = chat()
    t.set_plan(True)
    assert not t.send(STEPS).get("goal") and not t.gs
    u = chat()
    u.harness = {**u.harness, "type": "acp"}
    assert u._auto_goal(STEPS, STEPS) is False
