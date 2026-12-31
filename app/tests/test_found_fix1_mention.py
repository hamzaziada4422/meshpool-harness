"""PR 6, repairs of the first review: where the name after an @ ends (agent/extras.expand_mentions). Files in a temporary folder only."""
import time

import pytest

from meshpool_harness.agent import extras as EX


@pytest.fixture
def folder(tmp_path):
    for n in ("sales 2026.csv", "sales.csv", "budget (2).csv", "Q3. plan.csv", "مبيعات نوفمبر.csv"):
        (tmp_path / n).write_text(f"the rows of {n}", encoding="utf-8")
    (tmp_path / "notes").mkdir()
    return tmp_path


@pytest.mark.parametrize("name", ["sales 2026.csv", "budget (2).csv", "Q3. plan.csv", "مبيعات نوفمبر.csv"])
@pytest.mark.parametrize("said", ["Look at @{}. Then chart it", "(see @{})", 'Use "@{}"', 'Use @"{}" here', "@{}'s rows", "@{}؟", "@{}؛ ثم", "«@{}»", "@{}…", "**@{}**", "@{}/", "@{} – sum it up"])
def test_a_name_with_a_space_ends_at_any_mark(folder, name, said):
    got = EX.expand_mentions(said.format(name), folder)
    assert got.count("[@") == 1 and f"[@{name}]\nthe rows of {name}\n" in got


@pytest.mark.parametrize("text", ["meet @ . ok", "mail @. now", "@.. up", "@/ x", "5 @ notes", "@ sales.csv", "@…", "@- and @_"])
def test_marks_alone_are_no_name(folder, text):
    assert EX.expand_mentions(text, folder) == text


def test_the_longest_name_there_is(folder):
    assert "[@sales 2026.csv]" in EX.expand_mentions("@sales 2026.csv, not @sales.csv.", folder)
    assert "[@sales.csv]" in EX.expand_mentions("@sales.csv 2026", folder)


def test_a_long_text_full_of_at_signs_is_read_quickly(folder):
    t = time.perf_counter()
    EX.expand_mentions(("@property def x of the thing (here, and there) " * 6 + "\n") * 500, folder)
    assert time.perf_counter() - t < 3
