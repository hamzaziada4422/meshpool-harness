"""276 pages of a chart and words beside it, 122 of them wrong, in 64 decks: what the page check stops together with one reading of the
finished file. The readings were given once, by readers without the key, and are recorded in chart_reader_answers.json (who and when
stand in it). They are not live, and they belong to the instructions they were given for: when the question or the rows under the charts
change, they have to be given again, and only pages that nobody has read before measure the change (chart_quote_cases.SECOND did)."""
import hashlib
import json

import chart_reader as R
import pytest

NEED = 0.95


@pytest.mark.parametrize("group", ["", "misquote/", "reviewed/", "fresh/", "second/"])
def test_nineteen_of_twenty_wrong_lines_are_caught(group):
    pages, by = R.pages(), R.judged()
    assert set(by) == set(pages)
    wrong = [p for p in by if not pages[p][2] and p.startswith(group)]
    missed = [pages[p][1] for p in wrong if not by[p]]
    assert 1 - len(missed) / len(wrong) >= NEED, missed


def test_at_most_one_right_line_in_twenty_is_stopped():
    pages, by = R.pages(), R.judged()
    wrong, right = [p for p in by if not pages[p][2]], [p for p in by if pages[p][2]]
    stopped = {p: (by[p], pages[p][1]) for p in right if by[p]}
    print(f"\nwrong lines caught: {sum(bool(by[p]) for p in wrong)} of {len(wrong)}; right lines stopped: {len(stopped)} of {len(right)}", *stopped.values(), sep="\n")
    assert len(stopped) / len(right) <= 1 - NEED + 1e-9, stopped


def test_the_recorded_answers_say_who_gave_them_when_and_to_which_question():
    from engines.forge.chart_text import ASK
    got = json.loads(R.ANSWERS.read_text())
    assert got["answered_by"] and got["on"] and got["live"] is False and len(got["decks"]) == 64
    assert got["question"] == hashlib.sha256(ASK.encode()).hexdigest()[:16], "the question has changed: the answers were given to another one"
