"""The check-in is for a small change. Hours of honest work also begin with "update budget.xlsx": the size of a job stands in
its words, and a card after ten minutes of it says nothing is happening when it is. And the small changes it doesn't see."""
import os
import shutil

import pytest

from test_check_in_cases import turn  # noqa: F401


@pytest.mark.parametrize("ask", [
    "Update plan.xlsx with the actuals from January to December from the 12 bank statements in this folder and reconcile every difference",
    "Research the market size of each country and add it to plan.xlsx",
    "Update the comps in plan.xlsx with today's prices for all 30 companies",
    "Clean up plan.xlsx, remove duplicates and match every payment to its invoice"])
def test_no_card_for_a_large_job_said_in_one_line(turn, ask):  # noqa: F811
    w = turn(ask)
    for n in range(12):
        w.step("read_file", f"statement {n}.pdf")
    w.work(30)
    assert not w.cards_said()


@pytest.mark.parametrize("ask", ["هل يمكنك تغيير الخلية B4 في plan.xlsx إلى 120؟", "ممكن تغير الخلية B4 في plan.xlsx إلى 120؟",
                                 "Can you change B4 in plan.xlsx to 120?", "Peux-tu changer la cellule B4 de plan.xlsx ?"])
def test_a_change_asked_for_as_a_question_is_one(turn, ask):  # noqa: F811
    w = turn(ask)
    w.step("bash", "python3 -c \"wb.save('plan.xlsx')\"", ok=False)
    w.work(12)
    assert len(w.cards_said()) == 1


def test_an_older_version_put_back_is_a_change(turn):  # noqa: F811
    """A copy that keeps its date (cp -p, copy2, a zip): the file is another one, and its time is last week's."""
    w = turn("Fix plan.xlsx: put last week's version back")
    (w.folder / "old").mkdir()
    from openpyxl import Workbook
    b = Workbook()
    b.active["B4"] = 120
    b.save(w.folder / "old" / "plan.xlsx")
    week = w.clock.now - 7 * 86400
    os.utime(w.folder / "old" / "plan.xlsx", (week, week))
    w.look()
    shutil.copy2(w.folder / "old" / "plan.xlsx", w.folder / "plan.xlsx")
    w.work(12)
    assert not w.cards_said()


def test_also_when_the_request_names_the_older_one(turn):  # noqa: F811
    w = turn("Update plan.xlsx: put the version of old.xlsx back")
    old = w.folder / "old.xlsx"
    old.write_bytes(b"old")
    os.utime(old, (1e9, 1e9))
    w.look()
    shutil.copy2(old, w.folder / "plan.xlsx")
    w.work(12)
    assert not w.cards_said()
    q = turn("Update plan.xlsx: put the version of old.xlsx back")
    q.work(12)
    assert "file" not in q.cards_said()[-1]              # which of the two is meant is not known: none is named
