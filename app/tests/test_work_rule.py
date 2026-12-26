"""A reply that says more than the turn did (agent/work_rule.py): it goes back once, then one true line stands below it. No network."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from meshpool_harness.agent import core  # noqa: E402
from test_finish_recovery import _agent, _call, _env, _nudges, _say  # noqa: E402, F401

LETTER = "Dear Mr Hill,\n\nThank you for choosing Acme. The work starts on 3 March.\n"
ASK = "In letter.md change Acme to Globex and the start date to 10 April."
DONE = "Both are changed in letter.md."


def _write(i, text):
    return {"role": "assistant", "content": None, "tool_calls": [_call(i, "write_file", {"path": "letter.md", "content": text})]}


def _chat(tmp_path, replies):
    a, seen, evs, proj = _agent(tmp_path, replies)
    f = proj / "letter.md"
    f.write_text(LETTER)                                   # saved just before the message, as people do
    return a, seen, evs


def _shown(evs):
    return " ".join(str(e.get("text") or "") for e in evs if e.get("type") == "assistant")


def test_done_without_a_step_goes_back_once_and_the_truth_stands_below(tmp_path):
    a, seen, evs = _chat(tmp_path, [_say(DONE)] * 3)
    a.send(ASK)
    assert len(seen) == 2 and "letter.md" in _nudges(a)[0]
    assert "No file was opened or changed for this answer." in _shown(evs) and DONE in _shown(evs)


def test_work_done_after_the_push_gets_no_line(tmp_path):
    full = LETTER.replace("Acme", "Globex").replace("3 March", "10 April")
    a, seen, evs = _chat(tmp_path, [_say(DONE), _write(1, full), _say(DONE), _say(DONE)])
    a.send(ASK)
    assert len(seen) == 3 and "No file was" not in _shown(evs) and "was not found" not in _shown(evs)


@pytest.mark.parametrize("mended", [True, False])
def test_a_figure_that_was_left_out_is_asked_about_once(tmp_path, mended):
    half = LETTER.replace("Acme", "Globex")
    a, seen, evs = _chat(tmp_path, [_write(1, half), _say(DONE), *([_write(2, half.replace("3 March", "10 April"))] if mended else []), _say(DONE), _say(DONE)])
    a.send(ASK)
    assert len([n for n in _nudges(a) if "10" in n]) == 1
    assert ("“10” was not found in what was changed." in _shown(evs)) is not mended


def test_a_right_change_costs_no_request_more(tmp_path):
    a, seen, evs = _chat(tmp_path, [_write(1, LETTER.replace("Acme", "Globex").replace("3 March", "10 April")), _say(DONE)])
    a.send(ASK)
    assert len(seen) == 2 and not _nudges(a)


@pytest.mark.parametrize("ask, reply", [
    ("What is a covenant?", "A promise in a loan agreement."),                      # no file is named
    ("Change the date in letter.md", "Which date do you want?"),                   # it asks back
    ("Write a letter to letter.mdx@example.com", "Dear all,")])                    # not that file
def test_an_ordinary_answer_is_left_alone(tmp_path, ask, reply):
    a, seen, evs = _chat(tmp_path, [_say(reply)] * 2)
    if "mdx" in ask:
        (Path(a.root) / "letter.md").rename(Path(a.root) / "other.md")
    a.send(ask)
    assert len(seen) == 1 and not _nudges(a)


def test_a_file_the_chat_has_read_before_can_be_talked_about(tmp_path):
    a, seen, evs = _chat(tmp_path, [{"role": "assistant", "content": None, "tool_calls": [_call(1, "read_file", {"path": "letter.md"})]},
                                    _say("It thanks Mr Hill."), _say("It is polite.")])
    a.send("What does letter.md say?")
    a.send("Is the tone of letter.md right?")
    assert len(seen) == 3 and not _nudges(a)


def test_the_lines_are_there_in_arabic_too():
    for lang in ("en", "ar"):
        d = json.loads((Path(core.__file__).resolve().parents[1] / "ui" / "strings" / f"{lang}.json").read_text(encoding="utf-8"))
        assert all(d.get(k) for k in ("work.nothing", "work.part", "work.language")) and "{part}" in d["work.part"]


def test_a_file_put_in_the_message_with_an_at_sign_needs_no_step(tmp_path):
    a, seen, evs = _chat(tmp_path, [_say("It tells Mr Hill when the work starts.")] * 2)
    a.send("Summarize @letter.md")
    assert len(seen) == 1 and "No file was" not in _shown(evs)
