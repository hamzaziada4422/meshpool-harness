"""D5, from the review: more wordings that are read right today and must stay so when the word lists are narrowed."""
import pytest

from engines.forge import meaning as MG


@pytest.mark.parametrize("names, about, want", [
    (["Strongly agree", "Agree", "Neutral", "Disagree", "Strongly disagree"], "Staff survey", ["good", "good", "quiet", "bad", "bad"]),
    (["Met", "Partially met", "Not met"], "Service levels", ["good", "warn", "bad"]),
    (["Complete", "On track", "At risk", "Delayed", "Not started"], "Milestones", ["good", "good", "warn", "bad", "quiet"]),
    (["في الموعد", "متأخر"], "المشاريع", ["good", "bad"]),
    (["مرتفع", "متوسط", "منخفض"], "المخاطر", ["bad", "warn", "good"]),
    (["Green hydrogen", "Blue hydrogen", "Grey hydrogen"], "Output, kt", None),
    (["Yellow", "Red"], "Cards shown", None),
    (["Red Sea", "Green Belt"], "Visitors", None),
    (["High", "Medium", "Low"], "Priority", None)])
def test_more_wordings_are_read_right(names, about, want):
    got = MG.statuses(names, about)
    assert (got and [k for k, _ in got]) == want


def test_priority_and_effort_are_not_good_or_bad_and_a_long_status_keeps_its_words():
    rows, got = MG.mark_cells(["Task", "Priority", "Effort", "Status"], [
        ["Pay run", "High", "Low", "Delayed by six weeks: the supplier missed two tests"], ["Lease", "Low", "High", "Complete"]])
    assert got == {(0, 3): "bad", (1, 3): "good"}
    assert rows[0][3] == "■ Delayed by six weeks: the supplier missed two tests"
