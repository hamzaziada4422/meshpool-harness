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
        assert all(d.get(k) for k in ("work.nothing", "work.part", "work.language", "work.not_there")) and "{part}" in d["work.part"]


def test_a_file_put_in_the_message_with_an_at_sign_needs_no_step(tmp_path):
    a, seen, evs = _chat(tmp_path, [_say("It tells Mr Hill when the work starts.")] * 2)
    a.send("Summarize @letter.md")
    assert len(seen) == 1 and "No file was" not in _shown(evs)


REPORT = "Revenue in 2023 was 4.2 million EUR, up from 3.5 million EUR in 2022.\nStaff: 57 people.\n\nCosts, EUR thousand\nEnergy 310\nRent 240\nPay 1,850\n"


def _asked(tmp_path, answers, ask="From report.md: what was the revenue in 2023?"):
    read = {"role": "assistant", "content": None, "tool_calls": [_call(1, "read_file", {"path": "report.md"})]}
    a, seen, evs, proj = _agent(tmp_path, [read, *[_say(x) for x in answers]])
    (proj / "report.md").write_text(REPORT)
    a.send(ask)
    return a, seen, evs


@pytest.mark.parametrize("mended", [True, False])
def test_a_figure_the_file_does_not_hold_goes_back_once(tmp_path, mended):
    wrong = "Revenue in 2023 was 6.8 million EUR."
    a, seen, evs = _asked(tmp_path, [wrong, "Revenue in 2023 was 4.2 million EUR." if mended else wrong, wrong])
    assert len(seen) == 3 and "6.8 million" in _nudges(a)[0]
    assert ("was not found in report.md. Check it before you use it." in _shown(evs)) is not mended


@pytest.mark.parametrize("answer", [
    "Revenue in 2023 was 4.2 million EUR.", "It was EUR 4,200,000.", "It was 4,200 thousand EUR.",
    "It rose by 20%, from 3.5 to 4.2 million EUR.", "It rose by 0.7 million EUR.",
    "The three costs come to 2,400 thousand EUR.", "On average that is 800 thousand EUR a line.",
    "Revenue per person was about 73,684 EUR (4.2 million EUR over 57 people).",
    "Costs were 2.4 million EUR, which leaves 1.8 million EUR, or 42.9% of revenue of 4.2 million EUR.",
    "100% of the revenue comes from 57 people."])
def test_a_figure_that_is_there_or_follows_costs_nothing(tmp_path, answer):
    a, seen, evs = _asked(tmp_path, [answer] * 2)
    assert len(seen) == 2 and not _nudges(a), _nudges(a)


def test_an_answer_about_no_file_may_hold_any_figure(tmp_path):
    a, seen, evs = _asked(tmp_path, ["A common rule of thumb is 3.75%."] * 2, ask="What is a usual rate for this?")
    assert len(seen) == 2 and not _nudges(a)


def test_reading_a_document_is_not_a_change(tmp_path):
    a, seen, evs = _asked(tmp_path, ["Yes, on the first line."] * 2, ask='Does report.md say "revenue for the year"?')
    for m in a.messages:                                   # the same turn, read with the document tool of the office server
        for c in m.get("tool_calls") or []:
            c["function"]["name"] = "mcp__meshpool_office__read_document"
        if m.get("role") == "tool":
            m["content"] = "Revenue in 2023"
    from meshpool_harness.agent import work_rule
    assert work_rule.left_out(a, {"msg0": 0}) == ([], [])


def test_what_the_app_put_in_the_message_is_no_source_for_a_figure(tmp_path):
    """The clock and the folder's number made an invented 6.8 million "follow", so the case passed or not by the minute."""
    hidden = ("\n\n\u200bToday is Saturday 26 December 2026, 06:08 local time (UTC+00:00).\nAbout the user: sells 19 boats"
              "\n\n\u200b[meshpool] Work in 68 steps.\n\n\u200b<environment_context>\n  <cwd>/tmp/case-68</cwd>\n</environment_context>\n\n"
              "<workspace>\n\nFiles:\nb.md (68 B)\n\n<file path=\"b.md\">\nRent 240\n</file>\n\n</workspace>")
    a, seen, evs = _asked(tmp_path, ["Revenue in 2023 was 6.8 million EUR.", "Revenue in 2023 was 4.2 million EUR."],
                          ask="From report.md: what was the revenue in 2023?" + hidden)
    assert len(seen) == 3 and "6.8 million" in _nudges(a)[0]
    from meshpool_harness.agent.work_rule import _given
    assert _given("How much?" + hidden).split() == "How much? About the user: sells 19 boats Rent 240".split()


def test_a_sum_of_money_is_no_percentage():
    """6.2 million "followed", because some figure of the file is 6.2% above another."""
    from meshpool_harness.agent import honesty
    from meshpool_harness.agent.work_rule import Figures
    known = Figures([[[abs(n.value) for n in honesty._numbers(line)] for line in REPORT.splitlines()]])
    passing = [i for i in range(1, 100) if known.holds(honesty._numbers(f"{i / 10:.1f} million EUR")[0], [])]
    assert 42 in passing and 35 in passing and 62 not in passing and len(passing) < 30, passing
