"""A task that runs for hundreds of steps keeps its thread: older steps become a handoff note, the task and the recent
messages stay word for word, and the conversation is always valid for the model."""
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness.agent import compaction as K  # noqa: E402
from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402


@pytest.fixture(autouse=True)
def _tmp(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")


def _call(i, name, args):
    return {"id": f"c{i}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


def _convo(steps=40, big=0):
    msgs = [{"role": "system", "content": "sys"}, {"role": "user", "content": "Migrate the billing module to v2."}]
    for i in range(steps):
        name, args = (("edit", {"path": f"src/mod{i % 5}.py", "old": "a", "new": "b"}) if i % 3 == 0
                      else ("bash", {"command": f"pytest tests/t{i}.py"}))
        msgs.append({"role": "assistant", "content": f"Step {i}: working on it.", "tool_calls": [_call(i, name, args)]})
        msgs.append({"role": "tool", "tool_call_id": f"c{i}",
                     "content": ("[exit 1]\nFAILED test" if i == 7 else "[exit 0]\nok") + "x" * big})
    return msgs


def _valid(msgs):
    calls = set()
    for m in msgs:
        if m.get("role") == "assistant":
            calls |= {c["id"] for c in m.get("tool_calls") or []}
        if m.get("role") == "tool":
            assert m["tool_call_id"] in calls, "a tool result lost its call"
    return True


def test_split_never_starts_the_tail_on_a_tool_result_and_keeps_recent_messages():
    msgs = _convo(40)
    head, middle, tail = K.split(msgs)
    assert [m["role"] for m in head] == ["system", "user"]
    assert tail[0]["role"] in ("user", "assistant") and len(tail) >= K.KEEP_RECENT
    assert head + middle + tail == msgs
    assert K.split(_convo(3)) is None                      # too short to be worth it


def test_the_note_has_the_log_facts_even_when_no_model_answers(monkeypatch):
    monkeypatch.setenv("MH_COMPACT_MODEL", "0")
    msgs = _convo(40)
    task, last = msgs[1], msgs[-1]
    r = K.compact_history(msgs)
    assert r and r["removed"] > 20 and r["model"] is False
    assert msgs[1] is task and msgs[-1] is last                     # the task and the latest message, word for word
    note = msgs[2]["content"]
    assert "Files changed:" in note and "src/mod0.py" in note and "Commands that failed" in note and "t7.py" in note
    assert "could not be written" in note and _valid(msgs)
    assert len(msgs) < 20


def test_a_written_summary_goes_in_and_a_failing_model_does_not_break_anything():
    class Fake:
        def chat(self, **kw):
            return {"choices": [{"message": {"content": "Done: moved invoices. Next: update the tests."}}]}

    msgs = _convo(40)
    K.compact_history(msgs, client=Fake())
    assert "Done: moved invoices." in msgs[2]["content"]

    class Broken:
        def chat(self, **kw):
            raise RuntimeError("endpoint down")
    msgs2 = _convo(40)
    assert K.compact_history(msgs2, client=Broken())["model"] is False and _valid(msgs2)


def test_a_three_hundred_step_task_finishes_and_never_overflows(tmp_path, monkeypatch):
    """The agent runs 300 tool steps with big outputs under a small context limit: it must compact along the way,
    send valid requests every time, and still deliver the final answer."""
    monkeypatch.setenv("MH_COMPACT_MODEL", "0")
    monkeypatch.setenv("MH_COMPACT_CHARS", "30000")
    monkeypatch.setenv("MESHPOOL_CONTEXT_WINDOW", "16384")   # a small window: eliding old output is not enough, notes are needed
    monkeypatch.setenv("MH_MAX_STEPS", "400")         # a long task by choice: the 200-step default (S-08) is raised
    (tmp_path / "a.txt").write_text("hello\n")
    a = Agent(str(tmp_path), mode="auto")
    n = {"i": 0}
    sizes, notes = [], []

    def fake(base, key, body, stream):
        msgs = body["messages"]
        assert _valid(msgs)
        sizes.append(core._context_size(msgs))
        notes.append(any("were summarized to save space" in str(m.get("content")) or "elided at compaction" in str(m.get("content"))
                         for m in msgs))        # old output shortened, or the older steps turned into a note
        i = n["i"] = n["i"] + 1
        if i > 300:
            return {"choices": [{"message": {"content": "all 300 steps done"}, "finish_reason": "stop"}], "usage": {}}, False
        cmd = f"python3 -c \"print('step {i} ' + 'y' * 3000)\""
        return {"choices": [{"message": {"content": f"Running step {i}.", "tool_calls": [_call(i, "bash", {"command": cmd})]},
                             "finish_reason": "tool_calls"}], "usage": {}}, False
    a._post = fake
    out = a.send("Run the whole checklist, 300 steps.")
    assert out == "all 300 steps done"
    assert any(notes), "it never compacted"
    assert max(sizes) < 90000, f"the conversation grew to {max(sizes)} characters"
    assert a.messages[1]["content"].startswith("Run the whole checklist")      # the task is still there, word for word


SEARCH = ("Results for Saudi coffee market\n" + "intro text without anything useful. " * 40 + "\n"
          "The Saudi coffee market was worth $1.2 billion in 2024, per Euromonitor.\n"
          + "filler words that say nothing. " * 200 + "\n"
          "Specialty cafes grew 14% a year since 2019 (https://example.org/ksa-coffee-report).\n"
          + "more filler. " * 300)


def test_figures_and_sources_a_search_found_survive_elision_and_every_compaction(monkeypatch):
    """A chat that reached its context limit kept only the first 300 characters of each older tool result, and showed
    the summariser only those: the market size and growth a search found were gone, so the agent searched again or
    wrote the deck without them."""
    from meshpool_harness.core import loop as L
    monkeypatch.setenv("MH_COMPACT_MODEL", "0")
    msgs = _convo(40)
    msgs[5]["content"] = SEARCH                     # an early tool result, far from the kept recent messages
    L._compact(msgs, keep_recent=2)
    el = msgs[5]["content"]
    assert el.startswith("[elided at compaction]") and len(el) < len(SEARCH) // 3
    assert "$1.2 billion in 2024" in el and "14%" in el and "https://example.org/ksa-coffee-report" in el
    K.compact_history(msgs)
    note = msgs[2]["content"]
    assert "Figures and sources:" in note and "$1.2 billion" in note and "example.org/ksa-coffee-report" in note
    for i in range(40, 80):                         # more steps, then a second compaction: the figures roll forward
        msgs.append({"role": "assistant", "content": f"Step {i}.", "tool_calls": [_call(i, "bash", {"command": "ls"})]})
        msgs.append({"role": "tool", "tool_call_id": f"c{i}", "content": "[exit 0]\nok"})
    K.compact_history(msgs)
    note2 = next(m["content"] for m in msgs if m.get("role") == "user" and m["content"].startswith(K.MARK))
    assert "$1.2 billion" in note2 and "14%" in note2 and _valid(msgs)


def test_the_summariser_sees_the_figures_past_a_results_start():
    log = K.render([{"role": "assistant", "content": "", "tool_calls": [_call(1, "web_search", {"q": "x"})]},
                    {"role": "tool", "tool_call_id": "c1", "content": SEARCH}])
    assert "$1.2 billion" in log and "14%" in log


# ---- the user's own words in the note ---------------------------------------------------------------------------------
RULE = "Rule for the whole year: the cap for Berrow Foods is 4,250 EUR a month and Marit signs anything above it."
PASTES = {
    "a delivery list": "here is the list, keep it:\n" + "\n".join(f"301-{k:04d} bath towel qty {k % 37 + 1}" for k in range(700)),
    "one endless line": "x7" * 9000,
    "Arabic": "احفظ هذه القائمة:\n" + "\n".join(f"صنف {k} منشفة بيضاء الكمية {k % 37}" for k in range(600)),
}


def _said(*texts):
    return [m for t in texts for m in ({"role": "user", "content": t}, {"role": "assistant", "content": "Noted."})]


@pytest.mark.parametrize("name", PASTES)
def test_one_long_pasted_text_leaves_the_earlier_rules_in_the_note(name):
    paste = PASTES[name]
    w = K.user_words(_said(RULE, "Always write amounts in EUR, never in USD.", paste))
    assert RULE in w and "never in USD" in w and len(w) < 8600
    flat = paste.replace("\n", " ")
    assert flat[:200] in w and flat[-200:] in w and "left out" in w            # its beginning and end, and it says so
    assert "word for word" not in w.splitlines()[0]
    several = K.user_words(_said(RULE, *[f"{i} {paste}" for i in range(12)], "Send it to Marit."))
    assert RULE in several and "Send it to Marit." in several and "of 14 messages" in several.splitlines()[0]
    assert RULE in K.user_words(_said(RULE, paste), budget=1000)               # a model with a small window


def test_a_long_brief_and_the_newest_change_request_keep_their_middle():
    """A brief of 70 rules came down to 7 of them, though 6,800 characters of the note were free."""
    brief = "Here are the house rules. " + " ".join(
        f"{i}. Rule {i:02d}: the figure for site {i:02d} is capped at {i * 37 + 100} EUR and needs the owner's signature, else leave it out." for i in range(1, 91))
    w = K.user_words(_said("start with site 1", brief, "ok, go on"))
    assert 7500 < len(w) < 8300 and len(set(re.findall(r"Rule (\d\d):", w))) > 60 and "start with site 1" in w and "ok, go on" in w
    changes = "Changes, please. " + " ".join(f"Page {i}: replace the old wording with the one agreed on Tuesday, and set the figure to {i * 1000 + 417:,} EUR." for i in range(1, 15))
    small = [f"and now paragraph {i}, make it shorter and keep the tone, then show me the result again before you go on with the next one" for i in range(80)]
    for after in ([], ["ok, go on"]):
        w = K.user_words(_said(*small, changes, *after))
        assert changes in w and "paragraph 79" in w and len(w) < 8300
    w = K.user_words(_said("y7" * 9000, *small))                                 # an old paste takes a quarter at most from the short ones
    assert len(re.findall(r"now paragraph", w)) >= 45 and len(w) < 8300


@pytest.mark.parametrize("paste, letters", [("y7" * 9000, 155), ("y7" * 1450, 155), ("y7" * 9000, 190), ("y7" * 9000, 195)])
def test_an_old_paste_takes_nothing_from_short_rules_that_all_fit(paste, letters):
    """40 rules of 155 letters after a price list: the two oldest were gone, because the list always got a quarter of the note."""
    rules = [f"rule {i:02d}: ".ljust(letters, "k") for i in range(40)]
    for said in ([paste, *rules], [*rules[:20], paste, *rules[20:]]):
        w = K.user_words(_said(*said))
        assert all(r in w for r in rules) and len(w) < 8300
        assert ("y7y7" in w) == (letters < 195)                                  # it has what they leave, where that is worth having


def test_the_note_says_how_many_of_the_users_messages_are_missing_and_counts_on():
    first = K.user_words(_said(*[f"weekly spend log, week {i}: Berrow Foods {i * 37}, Aldgate {i * 11}" for i in range(258)]))
    kept = [x for x in first.splitlines() if x.startswith("- ")]
    head = first.splitlines()[0]
    assert f"{len(kept)} of 258 messages" in head and "word for word" not in head and "week 257:" in kept[-1]
    second = K.user_words(_said("week 258: nothing", "week 259: nothing"), "note\n" + first + "\n[End of summary.]")
    assert "of 260 messages" in second.splitlines()[0] and "week 259: nothing" in second and "week 257:" in second


def test_words_that_fit_stay_word_for_word_also_from_a_note_an_older_version_wrote():
    old = ("[Earlier steps of this task were summarized to save space.]\nDone: a.\n[What the user said after the task, word for "
           "word (newest last). These still apply:]\n- " + RULE + "\n- Use revision R2.\n[End of the user's words]\n[End of summary.]")
    w = K.user_words(_said("And no weekend work. " * 100), old)
    assert w.splitlines()[0].startswith("[What the user said after the task, word for word (newest last)")
    assert [x[:20] for x in w.splitlines()[1:-1]] == ["- " + RULE[:18], "- Use revision R2.", "- And no weekend wor"]
    assert K.note_parts(old.replace(old[old.index("[What"):old.index("[End of summary")], w + "\n"))[0] == "Done: a."
