"""The test kits' recalculation reads fresh values. practical.py used `soffice --convert-to xlsx` on the default profile,
which keeps the values cached in an xlsx, so a workbook with stale values could pass its value checks; it now goes
through the independent grader's recalc (gradekit), whose own profile recalculates on load."""
import shutil
import sys
from pathlib import Path

import openpyxl
import pytest

from tests.test_recalc_stale_paths import stale_workbook

TESTKIT = Path(__file__).resolve().parents[2] / "testkit"


@pytest.fixture
def gradekit():
    sys.path.insert(0, str(TESTKIT))
    try:
        import gradekit as G
        if not shutil.which(G.find_soffice()) and not Path(G.find_soffice()).exists():
            pytest.skip("LibreOffice is not installed")
        yield G
    finally:
        sys.path.remove(str(TESTKIT))


def test_the_independent_grader_recalculates_a_stale_workbook(gradekit, tmp_path):
    p = stale_workbook(tmp_path)
    out = gradekit.recalc_xlsx(p, tmp_path / "out")
    v = openpyxl.load_workbook(out, data_only=True).active
    assert (v["A2"].value, v["A3"].value) == (30, 31)              # not the cached 20 and 21
    assert not list(tmp_path.glob("profile"))                      # its profile is not left in the workspace


def test_the_practical_kit_reads_the_recalculated_values(gradekit, tmp_path, monkeypatch):
    sys.path.insert(0, str(TESTKIT / "practical"))
    try:
        import practical
    finally:
        sys.path.remove(str(TESTKIT / "practical"))
    p = stale_workbook(tmp_path)
    v = openpyxl.load_workbook(practical.recalc(p), data_only=True).active
    assert (v["A2"].value, v["A3"].value) == (30, 31)
