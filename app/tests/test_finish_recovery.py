"""0.0.21 step 1: the loop finishes the whole ask and recovers instead of quitting.

- A reply that ends the turn with part of the request untouched (an item of a list, a file asked for) gets one push.
- "I don't have a tool for that" mid-task asks for get_capability in the same turn.
No network: the transport is replaced by a script (as in test_e2e_autonomy.py)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402
from meshpool_harness.core import finishing as F  # noqa: E402


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    monkeypatch.setenv("MH_LEAN_WORK", "0")


def _call(i, name, args):
    return {"id": f"c{i}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


def _agent(tmp_path, replies, **kw):
    proj = tmp_path / "proj"
    proj.mkdir(exist_ok=True)
    a = Agent(str(proj), mode="auto", **kw)
    seq, seen, evs = list(replies), [], []

    def fake(base, key, body, stream):
        seen.append(body)
        return {"choices": [{"message": seq.pop(0), "finish_reason": "stop"}], "usage": {}}, False
    a._post = fake
    a.emit = evs.append
    return a, seen, evs, proj


def _say(text):
    return {"role": "assistant", "content": text}


def _work(text):
    """A reply after a call: a reply that says the work is done with no call behind it is its own case (agent/intent.py)."""
    return [{"role": "assistant", "content": "", "tool_calls": [_call(9, "bash", {"command": "echo ok"})]}, _say(text)]


def _nudges(a, mark="[meshpool]"):
    return [m["content"] for m in a.messages if m.get("role") == "user" and str(m.get("content", "")).startswith(mark)]


# ---------- the pure checks ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("ask,said,missing", [
    # review of 0.0.21 step 1: none of these is a job left half done
    ("Which should I pick? 1. Migrate everything to Kubernetes 2. Stay on bare metal servers", "Go with Kubernetes.", []),
    ("Summarize these notes in one sentence:\n- Revenue grew strongly\n- Hiring slowed down\n- Churn stayed flat",
     "Revenue grew while hiring slowed.", []),
    ("Apply this:\n```\n1. Rename the config loader\n2. Update the changelog\n```", "Applied.", []),
    ("Apply this patch\ndiff --git a/x b/x\n--- a/x\n+++ b/x\n- removed line here\n- another removed line", "Done.", []),
    ("1. Rename the config loader\n2. Update the changelog\n3. Bump the version number",
     "Renamed the config loader and updated the changelog.", ["Bump the version number"]),
    ("1. Rename the config loader\n2. Update the changelog", "Renamed the loader. Changelog updated.", []),
    ("What does this function return?", "It returns None.", []),
    ("- Summarise the quarterly figures\n- Draft an email to finance", "I need your login to send it.", []),
    ("1. Fix it\n2. Test it", "", []),                              # items without two content words: never judged
    # second review of step 1: a reworded or inflected mention counts
    ("Please do these:\n- Optimize database queries\n- Improve error messages",
     "Optimized the DB query and improved the errors.", []),
    # a list followed by the real instruction is context, not jobs
    ("Our stack:\n- PostgreSQL database\n- Redis caching layer\nSet up docker compose for it so it runs locally.",
     "image: postgres:16", []),
    # a closing line after the list keeps it a list of jobs
    ("Do these:\n- Rename the config loader\n- Update the changelog entry\nThanks!", "Renamed the config loader.",
     ["Update the changelog entry"]),
    # a full-width question mark is a question
    ("这个能做吗？\n- Rename the config loader\n- Update the changelog entry", "", []),
])
def test_unaddressed_items(ask, said, missing):
    assert F.unaddressed(ask, said) == missing


@pytest.mark.parametrize("ask", [
    "Explain what the script that writes report.md does",
    "Where does the code save output.csv?",
    "check if create_report writes summary.txt",
])
def test_a_question_about_a_file_never_asks_for_the_file(tmp_path, ask):
    assert F.unaddressed(ask, "It is in build.py.", tmp_path) == []


def test_the_finish_check_takes_text_only():
    assert F.unaddressed([{"type": "text", "text": "1. Do a thing here\n2. Another thing there"}], "x") == []
    assert F.unaddressed("1. Rename the config loader\n2. Update the changelog", None) != []


def test_unaddressed_names_a_file_the_request_asked_for(tmp_path):
    assert F.unaddressed("Write a summary to report.md", "Done.", tmp_path) == ["write report.md"]
    (tmp_path / "report.md").write_text("x")
    assert F.unaddressed("Write a summary to report.md", "Done.", tmp_path) == []


def test_a_file_written_in_a_subfolder_counts(tmp_path):
    ask = "Create a new React app in web/ and generate a package.json"
    assert F.unaddressed(ask, "Done.", tmp_path) == ["write package.json"]
    assert F.unaddressed(ask, '{"path": "web/package.json"}', tmp_path) == []      # the turn names it
    (tmp_path / "web").mkdir()
    (tmp_path / "web" / "package.json").write_text("{}")
    assert F.unaddressed(ask, "Done.", tmp_path) == []                              # it is in the project


# ---------- the loop -------------------------------------------------------------------------------------------------
ASK3 = "1. Rename the config loader\n2. Update the changelog\n3. Bump the version number"


def test_a_list_item_left_out_gets_one_push_and_the_next_reply_ends_the_turn(tmp_path):
    a, seen, _, _ = _agent(tmp_path, _work("Renamed the config loader and updated the changelog.")
                           + [_say("Bumped the version number to 1.2.")])
    a.send(ASK3)
    assert len(seen) == 3
    (n,) = [x for x in _nudges(a) if "no trace" in x]
    n = n.split("Already there")[0]
    assert "Bump the version number" in n and "Rename" not in n


def test_a_fully_answered_list_is_not_pushed(tmp_path):
    a, seen, _, _ = _agent(tmp_path, _work("Renamed the config loader, updated the changelog, bumped the version."))
    a.send(ASK3)
    assert len(seen) == 2


def test_work_that_is_only_claimed_is_asked_for(tmp_path):
    a, seen, _, _ = _agent(tmp_path, [_say("Done. I renamed the config loader, updated the changelog and bumped the version.")]
                           + _work("Renamed the config loader, updated the changelog, bumped the version."))
    a.send(ASK3)
    assert len(seen) == 3 and any("no tool was called" in x for x in _nudges(a))


def test_a_short_question_is_not_pushed(tmp_path):
    a, seen, _, _ = _agent(tmp_path, [_say("It returns None.")])
    a.send("What does load_config return?")
    assert len(seen) == 1


def test_the_push_is_capped_at_one_per_turn(tmp_path):
    a, seen, _, _ = _agent(tmp_path, _work("Renamed the config loader and updated the changelog.")
                           + [_say("Renamed the config loader and updated the changelog.")] * 2)
    a.send(ASK3)
    assert len(seen) == 3


def test_a_missing_file_gets_a_push(tmp_path):
    a, seen, _, proj = _agent(tmp_path, [_say("Here is the summary: all good."),
                                         {"role": "assistant", "content": "",
                                          "tool_calls": [_call(1, "write_file", {"path": "report.md", "content": "ok"})]},
                                         _say("Saved report.md.")])
    a.send("Write a short summary of this folder to report.md")
    assert any("write report.md" in x for x in _nudges(a))
    assert (proj / "report.md").exists()


def test_goal_mode_sub_agents_and_the_switch_are_not_pushed(tmp_path, monkeypatch):
    a, seen, _, _ = _agent(tmp_path, [_say("Renamed the config loader and updated the changelog.")])
    a.goal_active = True
    a.send(ASK3)
    assert not [x for x in _nudges(a) if "no trace" in x]
    b, _, _, _ = _agent(tmp_path, [_say("Renamed the config loader and updated the changelog.")])
    b._delegate_depth = 1
    b.send(ASK3)
    assert not [x for x in _nudges(b) if "no trace" in x]
    monkeypatch.setenv("MH_FINISH_CHECK", "0")
    c, seen_c, _, _ = _agent(tmp_path, [_say("Renamed the config loader and updated the changelog.")])
    c.send(ASK3)
    assert len(seen_c) == 1


def test_a_missing_tool_mid_task_asks_for_get_capability_in_the_same_turn(tmp_path):
    a, seen, _, _ = _agent(tmp_path, [_say("I don't have a tool for Jira, so I can't create the ticket."),
                                      _say("Nothing can reach Jira from here.")])
    a.send("Create a Jira ticket for the login bug")
    assert len(seen) == 2
    assert any("get_capability" in x for x in _nudges(a))
    names = [t["function"]["name"] for t in seen[1].get("tools") or []]
    assert "get_capability" in names


def test_no_capability_push_when_get_capability_is_off(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_GET_CAPABILITY", "0")
    a, seen, _, _ = _agent(tmp_path, [_say("I don't have a tool for Jira, so I can't create the ticket."),
                                      _say("ok")])
    a.send("Create a Jira ticket for the login bug")
    assert not any("get_capability" in x for x in _nudges(a))
    assert all(x.startswith("[meshpool] Your tools are available") for x in _nudges(a))   # only the older nudge


JIRA_NO = "I don't have a tool for Jira, so I can't create the ticket."


def test_plan_mode_is_never_pushed(tmp_path):
    a, seen, _, _ = _agent(tmp_path, [_say("Plan: rename the config loader and update the changelog.")] * 2)
    a.plan = True
    a.send(ASK3)
    assert len(seen) == 1 and not _nudges(a)
    b, seen_b, _, _ = _agent(tmp_path, [_say(JIRA_NO)] * 2)
    b.plan = True
    b.send("Create a Jira ticket for the login bug")
    assert len(seen_b) == 1 and not any("get_capability" in x for x in _nudges(b))


def test_no_capability_push_in_goal_mode(tmp_path):
    a, seen, _, _ = _agent(tmp_path, [_say(JIRA_NO)] * 2)
    a.goal_active = True
    a.send("Create a Jira ticket for the login bug")
    assert not any("get_capability" in x for x in _nudges(a))


def test_a_plain_answer_to_a_question_is_not_pushed_to_get_a_tool(tmp_path):
    """Second review: "There is no tool for that built into Python" answered a question; the push made an extra round
    and get_capability could add or build a tool nobody asked for."""
    a, seen, _, _ = _agent(tmp_path, [_say("There is no tool for that built into Python; most people use ruff."),
                                      _say("ok")])
    a.send("Is there a built-in formatter for Python")
    assert len(seen) == 1 and not any("get_capability" in x for x in _nudges(a))


def test_no_second_push_after_get_capability_already_ran(tmp_path):
    a, seen, _, _ = _agent(tmp_path, [{"role": "assistant", "content": "", "tool_calls": [
                                           _call(1, "get_capability", {"need": "create Jira tickets"})]},
                                      _say("get_capability found no connector for Jira, so I can't create it."),
                                      _say("ok")])
    a.send("Create a Jira ticket for the login bug")
    assert len(seen) == 2 and not any("get_capability" in x for x in _nudges(a))


def test_a_steer_after_the_list_is_not_judged_against_the_old_list(tmp_path):
    """Second review: "thanks, now run the tests" after a finished list got "Part of the request has no trace" for the
    list again, because the check read the first message of the chat, not the steer."""
    a, seen, _, _ = _agent(tmp_path, _work("Renamed the config loader, updated the changelog, bumped the version.")
                           + _work("All 40 tests pass.") + [_say("ok")])
    a.send(ASK3)
    a.steer("thanks, now run the tests")
    a.resume_steers()
    assert len(seen) == 4 and not [x for x in _nudges(a) if "no trace" in x]


def test_a_big_file_written_last_does_not_hide_the_earlier_work(tmp_path):
    """Second review: only the last 60,000 characters were read, so one big write pushed the earlier steps out."""
    a, seen, _, _ = _agent(tmp_path, [{"role": "assistant",
                                       "content": "Renamed the config loader and updated the changelog.",
                                       "tool_calls": [_call(1, "write_file", {"path": "big.txt", "content": "x" * 80000})]},
                                      _say("Bumped the version."), _say("ok")])
    a.send(ASK3)
    assert not [x for x in _nudges(a) if "no trace" in x]


def test_a_message_with_an_image_ends_normally(tmp_path):
    a, seen, evs, _ = _agent(tmp_path, [_say("A cat on a sofa.")], profile="work")
    a.send("What is in this picture?", images=[{"mime": "image/png", "data": "iVBORw0KGgo=", "name": "p.png"}])
    assert not [e for e in evs if e.get("type") == "error"], evs
    assert len(seen) == 1


def test_an_attached_files_bullets_are_not_items(tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "notes.md").write_text("- Ship the billing export\n- Rotate the signing keys\n- Archive old invoices\n")
    a, seen, _, _ = _agent(tmp_path, [_say("Three tasks about billing, keys and invoices.")], profile="work")
    a.send("Summarize @notes.md")
    assert len(seen) == 1


def test_the_system_message_stays_byte_identical_across_pushes(tmp_path):
    a, seen, _, _ = _agent(tmp_path, [_say("Renamed the config loader and updated the changelog."),
                                      _say("Bumped the version number.")])
    a.send(ASK3)
    assert seen[0]["messages"][0] == seen[1]["messages"][0]
