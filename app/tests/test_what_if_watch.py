"""What `watch` of excel_whatif takes (31 Dec 2026: a range was looked at only after all results were told, and the run then ended as an error)."""
import pytest
from openpyxl import Workbook, load_workbook

import build_desk as D
from engines.forge.common import find_soffice

pytestmark = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")


def _plan(path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Plan, 2027"
    for r in (["Line", 2027, 2028], ["Sales", 100, "=B2*2"], ["Net", "=B2-10", "=C2-10"]):
        ws.append(r)
    wb.save(path)


def test_a_range_is_watched_cell_by_cell(tmp_path):
    _plan(tmp_path / "m.xlsx")
    text, bad = D.office("excel_whatif", tmp_path, path="m.xlsx", sets=["Plan, 2027!B2=120"], watch="'Plan, 2027'!B3:C3, Plan, 2027!C2", output="w.xlsx")
    seen = text.split("Watched:")[1]
    assert not bad and (tmp_path / "w.xlsx").exists() and "w.xlsx" in text, text
    assert seen.count("!B3") == 1 and seen.count("!C3") == 1 and seen.count("!C2") == 1 and "230" in seen, seen


@pytest.mark.parametrize("watch", ["Net", "Plan, 2027!C3:nowhere", "Other!B2"])
def test_a_watch_that_is_no_cell_is_named_and_the_result_stands(watch, tmp_path):
    _plan(tmp_path / "m.xlsx")
    text, bad = D.office("excel_whatif", tmp_path, path="m.xlsx", sets=["Plan, 2027!B2=120"], watch=f"{watch}, Plan, 2027!C3", output="w.xlsx")
    assert not bad and load_workbook(tmp_path / "w.xlsx")["Plan, 2027"]["B2"].value == 120, text
    assert f"Not watched: {watch}" in text and "230" in text.split("Watched:")[1], text


def test_a_very_large_range_is_not_written_out_whole(tmp_path):
    _plan(tmp_path / "m.xlsx")
    text, bad = D.office("excel_whatif", tmp_path, path="m.xlsx", sets=["Plan, 2027!B2=120"], watch="Plan, 2027!A1:Z5000", output="w.xlsx")
    seen = text.split("Watched:")[1]
    assert not bad and "!C3" in seen and seen.count("\n") < 80, seen[:500]
