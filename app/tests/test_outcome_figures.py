"""Outcome checks on the files finance people work with: a rate is not there because another figure has the same digits, a
change asked for in two files is done in both, and the cell that was asked for is never "also changed"."""
import os
import shutil
import time

import pytest
from docx import Document
from openpyxl import Workbook, load_workbook

from meshpool_harness.agent import outcome as OC


@pytest.fixture
def job(tmp_path):
    d = tmp_path / "work"
    d.mkdir()
    wb = Workbook()
    for r in (["Discount rate", 0.08], ["Exit multiple", 9.5], ["Rent", 1200000], ["Growth", 0.19], ["Close date", "2026-03-31"], ["Value", "=B3/B1"]):
        wb.active.append(r)
    wb.save(d / "Model.xlsx")
    x = Document()
    x.add_paragraph("The discount rate is 8%. The value is 15.0m. Growth is 19%.")
    x.save(d / "Memo.docx")
    for f in d.iterdir():
        os.utime(f, (time.time() - 100,) * 2)
    old = tmp_path / "before"
    shutil.copytree(d, old)

    def run(asked, reply, cells=None, memo=None):
        time.sleep(0.1)
        t0 = time.time()
        if cells:
            wb = load_workbook(d / "Model.xlsx")
            for c, v in cells.items():
                wb.active[c] = v
            wb.save(d / "Model.xlsx")
        if memo:
            x = Document(d / "Memo.docx")
            x.paragraphs[0].text = x.paragraphs[0].text.replace(*memo)
            x.save(d / "Memo.docx")
        before = [(n, old / n, d / n) for n in ("Model.xlsx", "Memo.docx") if (old / n).read_bytes() != (d / n).read_bytes()]
        found = OC.problems(asked, reply, d, t0, [], "Model.xlsx Memo.docx", before=before) or OC.unasked(asked, reply, before)
        return [p.key for p in found]
    return run


@pytest.mark.parametrize("asked", [
    "In Model.xlsx change the discount rate to 9%", "Change the discount rate in Model.xlsx to 9.0%", "غيّر معدل الخصم في Model.xlsx إلى 9%",
    "In Model.xlsx set the exit multiple to 5x", "In Model.xlsx set the exit multiple to 9 EUR", "In Model.xlsx change the rent to 1.9m"])
def test_the_same_digits_in_another_figure_are_not_the_change(job, asked):
    assert job(asked, "Done." if asked.isascii() else "تم.") == ["unchanged:Model.xlsx"]


@pytest.mark.parametrize("asked", ["In Model.xlsx change the discount rate to 8%", "In Model.xlsx set the exit multiple to 9.5x", "In Model.xlsx set the rent to 1.2m",
                                   "In Model.xlsx set the rent to $1,200 thousand", "In Model.xlsx set the discount rate to 800 bps"])
def test_a_file_that_says_it_already_is_left_alone(job, asked):
    assert job(asked, "Done.") == []


@pytest.mark.parametrize("asked,cells", [
    ("In Model.xlsx change the discount rate to 9%", {"B1": 0.09}), ("غيّر معدل الخصم في Model.xlsx إلى 9%", {"B1": 0.09}),
    ("In Model.xlsx set the rent to 1.3m and the exit multiple to 10x", {"B3": 1300000, "B2": 10}),
    ("In Model.xlsx set the rent to 1.3m and the exit multiple to 10x", {"B3": 1300000, "B2": "10.0x"}),
    ("In Model.xlsx set growth to 250 bps", {"B4": 0.025}), ("In Model.xlsx set the discount rate to 9%", {"B1": 9})])
def test_the_change_that_was_asked_for_is_quiet(job, asked, cells):
    assert job(asked, "Done." if asked.isascii() else "تم.", cells) == []


def test_one_of_two_changes_is_named(job):
    assert job("In Model.xlsx set the rent to 1.3m and the exit multiple to 10x", "Both are in.", {"B3": 1300000}) == ["value:10x"]


@pytest.mark.parametrize("asked", ["Change the discount rate to 9% in Model.xlsx and Memo.docx", "غيّر معدل الخصم إلى 9% في Model.xlsx و Memo.docx",
                                   "In Memo.docx and Model.xlsx, change the discount rate to 9%"])
def test_a_change_asked_for_in_two_files_is_done_in_both(job, asked):
    done = "Both are changed." if asked.isascii() else "تم."
    assert job(asked, done, {"B1": 0.09}) == ["unchanged:Memo.docx"]
    assert job(asked, done, None, ("8%", "9%")) == []


@pytest.mark.parametrize("asked", ["In Model.xlsx change the discount rate to 9%. Memo.docx stays as it is.",
                                   "Change the discount rate to 9% in Model.xlsx and tell me what Memo.docx says about it"])
def test_a_file_that_is_only_mentioned_is_not_asked_to_change(job, asked):
    assert job(asked, "Done. The memo speaks of 8 percent.", {"B1": 0.09}) == []
