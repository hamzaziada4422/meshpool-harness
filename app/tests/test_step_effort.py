"""MH_STEP_EFFORT: lowest effort on a routine tool step, and only when the switch is on."""
import json

from meshpool_harness.agent import core
from meshpool_harness.core import modelcaps as MC
from ws23_kit import finish, home, new_chat, proj  # noqa: F401

CAPS = json.dumps({"reasoning": "effort", "efforts": ["low", "medium", "high"]})
PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="


def capture(monkeypatch, caps=CAPS, outs=None, n_calls=1, picture=False, wrote=3000):
    """Real request building; the HTTP send is replaced and records the body. First reply asks for tools. wrote: how many
    characters its first call holds, as a script it writes does."""
    monkeypatch.setenv("MH_CAPS", caps)
    monkeypatch.setenv("MH_AGENT_PERMISSIONS", "skip")
    MC._CACHE.clear()
    sent = []
    replies = {"n": 0}
    tool_outs = list(outs or ["ok"])

    def fake_post(self, base, key, body, stream, tok=None):
        sent.append(dict(body))
        replies["n"] += 1
        if replies["n"] == 1:
            calls = [{"id": f"c{k}", "type": "function",
                      "function": {"name": "read_file", "arguments": json.dumps({"path": f"f{k}.txt", "note": "" if k else "x" * wrote})}}
                     for k in range(n_calls)]
            return ({"choices": [{"message": {"role": "assistant", "content": "", "tool_calls": calls},
                                  "finish_reason": "tool_calls"}],
                     "usage": {"prompt_tokens": 5, "completion_tokens": 1}}, False)
        return ({"choices": [{"message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}],
                 "usage": {"prompt_tokens": 5, "completion_tokens": 1}}, False)

    def fake_run(self, c, cut=False):
        if picture:
            self._office_shots = [("read_file", {"mime": "image/png", "data": PNG})]
        i = int(str((c.get("id") or "c0"))[1:] or 0)
        return tool_outs[i] if i < len(tool_outs) else tool_outs[-1]

    monkeypatch.setattr(core.Agent, "_post", fake_post)
    monkeypatch.setattr(core.Agent, "_run_tool", fake_run)
    return sent


def test_switch_off_tool_turn_has_no_effort(monkeypatch, proj):
    sent = capture(monkeypatch)
    monkeypatch.delenv("MH_STEP_EFFORT", raising=False)
    s = new_chat(proj)
    finish(s, "read the file")
    assert len(sent) >= 2
    assert all("reasoning_effort" not in b for b in sent)
    a = s.agent
    a.messages = list(a.messages)
    # same history, switch unset vs 0: the body stays as it is today
    while a.messages and a.messages[-1].get("role") != "tool":
        a.messages.pop()
    assert a.messages and a.messages[-1].get("role") == "tool"
    today = a._body()
    monkeypatch.setenv("MH_STEP_EFFORT", "0")
    assert a._body() == today
    assert "reasoning_effort" not in today


def test_switch_on_routine_step_gets_lowest(monkeypatch, proj):
    sent = capture(monkeypatch, outs=["short ok"])
    monkeypatch.setenv("MH_STEP_EFFORT", "1")
    s = new_chat(proj)
    finish(s, "read the file")
    assert "reasoning_effort" not in sent[0]
    assert sent[1]["reasoning_effort"] == "low"


def test_switch_on_failed_long_or_picture_gets_none(monkeypatch, proj):
    monkeypatch.setenv("MH_STEP_EFFORT", "1")
    sent = capture(monkeypatch, outs=["[exit 1]\nboom"])
    finish(new_chat(proj), "run it")
    assert all("reasoning_effort" not in b for b in sent)

    sent = capture(monkeypatch, outs=["x" * 2001])
    finish(new_chat(proj), "read it")
    assert all("reasoning_effort" not in b for b in sent)

    sent = capture(monkeypatch, outs=["short ok"], picture=True)
    finish(new_chat(proj), "look")
    assert all("reasoning_effort" not in b for b in sent)


def test_two_tool_results_one_failed_gets_none(monkeypatch, proj):
    sent = capture(monkeypatch, outs=["ok", "[exit 1]\nno"], n_calls=2)
    monkeypatch.setenv("MH_STEP_EFFORT", "1")
    finish(new_chat(proj), "read both")
    assert len(sent) >= 2
    assert "reasoning_effort" not in sent[1]


def test_chosen_effort_and_setting_win(monkeypatch, proj):
    monkeypatch.setenv("MH_STEP_EFFORT", "1")
    sent = capture(monkeypatch, outs=["short ok"])
    finish(new_chat(proj, effort="high"), "read the file")
    assert sent[0]["reasoning_effort"] == "high" and sent[1]["reasoning_effort"] == "high"

    monkeypatch.setenv("MH_REASONING_EFFORT", "medium")
    sent = capture(monkeypatch, outs=["short ok"])
    finish(new_chat(proj), "read the file")
    assert sent[0]["reasoning_effort"] == "medium" and sent[1]["reasoning_effort"] == "medium"


def test_model_without_levels_gets_none(monkeypatch, proj):
    sent = capture(monkeypatch, caps=json.dumps({"reasoning": "none"}), outs=["short ok"])
    monkeypatch.setenv("MH_STEP_EFFORT", "1")
    finish(new_chat(proj), "read the file")
    assert all("reasoning_effort" not in b for b in sent)


def test_no_cut_before_the_turn_has_written_its_main_part(monkeypatch, proj):
    """A run of 28 Dec looked the slide helper up in three short calls, then planned and wrote the whole deck in one step: 64 s
    of thinking right after a short result that worked. That is the thinking to keep."""
    monkeypatch.setenv("MH_STEP_EFFORT", "1")
    sent = capture(monkeypatch, outs=["short ok"], wrote=400)
    finish(new_chat(proj), "make the deck")
    assert len(sent) >= 2 and all("reasoning_effort" not in b for b in sent)


def test_what_an_earlier_message_wrote_does_not_count():
    big = {"role": "assistant", "tool_calls": [{"id": "a", "function": {"name": "shell", "arguments": "x" * 5000}}]}
    small = {"role": "assistant", "tool_calls": [{"id": "b", "function": {"name": "shell", "arguments": "{}"}}]}
    ok = {"role": "tool", "content": "ok"}
    ask = {"role": "user", "content": "now a new deck"}
    assert MC.step_effort([ask, big, ok, small, ok], "low") == "low"
    assert MC.step_effort([ask, big, ok, ask, small, ok], "low") == ""


def test_a_denied_action_is_not_a_routine_step(monkeypatch, proj):
    """The next step has to find another way: that is where thinking belongs."""
    said = "The user denied this action. Do not retry it. Take another approach or ask the user."
    sent = capture(monkeypatch, outs=[said])
    monkeypatch.setenv("MH_STEP_EFFORT", "1")
    finish(new_chat(proj), "write it")
    assert len(sent) >= 2 and all("reasoning_effort" not in b for b in sent)


def test_a_model_that_refuses_minimal_is_asked_for_low(monkeypatch, proj):
    sent = capture(monkeypatch, caps=json.dumps({"reasoning": "effort", "efforts": ["minimal", "low", "medium", "high"]}))
    monkeypatch.setenv("MH_STEP_EFFORT", "1")
    finish(new_chat(proj), "write it")
    assert sent[1]["reasoning_effort"] == "low"
