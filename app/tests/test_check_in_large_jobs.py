"""Ten minutes without an answer, whatever the size of the job: a large one is not over then, and the card only says where it
stands. It waits while new files of the person's are opened, and it counts a version put back under its old date."""
import os
import shutil

import pytest

from test_check_in_cases import turn  # noqa: F401


@pytest.mark.parametrize("ask", [
    "Update plan.xlsx with the actuals from January to December from the 12 bank statements in this folder and reconcile every difference",
    "Research the market size of each country and add it to plan.xlsx",
    "Clean up plan.xlsx, remove duplicates and match every payment to its invoice"])
def test_a_large_job_that_opens_new_files_is_left_alone_and_then_told_once(turn, ask):  # noqa: F811
    w = turn(ask)
    for n in range(12):
        (w.folder / f"statement {n}.pdf").write_bytes(b"%PDF-")
        os.utime(w.folder / f"statement {n}.pdf", (1e9, 1e9))
    w.look()
    for n in range(12):
        w.step("read_file", f"statement {n}.pdf")
        w.work(2)
    assert not w.cards_said()
    w.work(30)
    card, = w.cards_said()
    assert "file" not in card and card["blocked"] == "" and not w.agent._stop


def _book(path, b4):
    from openpyxl import Workbook
    b = Workbook()
    b.active["B4"] = b4
    b.save(path)


def test_an_older_version_put_back_is_a_change(turn):  # noqa: F811
    """A copy that keeps its date (cp -p, copy2, a zip): the file is another one, and its time is last week's."""
    w = turn("Fix plan.xlsx: put last week's version back")
    (w.folder / "old").mkdir()
    _book(w.folder / "old" / "plan.xlsx", 120)
    week = w.clock.now - 7 * 86400
    os.utime(w.folder / "old" / "plan.xlsx", (week, week))
    w.look()
    shutil.copy2(w.folder / "old" / "plan.xlsx", w.folder / "plan.xlsx")
    w.work(12)
    assert [c["file"] for c in w.cards_said()] == ["plan.xlsx"]


def test_also_when_the_request_names_the_older_one(turn):  # noqa: F811
    w = turn("Update plan.xlsx: put the version of old.xlsx back")
    old = w.folder / "old.xlsx"
    _book(old, 7)
    os.utime(old, (1e9, 1e9))
    w.look()
    shutil.copy2(old, w.folder / "plan.xlsx")
    w.work(12)
    assert [c["file"] for c in w.cards_said()] == ["plan.xlsx"]
