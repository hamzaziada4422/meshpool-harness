"""The office tools leave nothing in the temporary folder (testkit/all_tools.py, 0.0.52): each look at a workbook left a
copy of it there, and each check of a deck its PDF. 9,000 of those filled a test computer's disk."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import openpyxl

APP = Path(__file__).resolve().parents[1]


def test_the_workbook_tools_leave_no_copy_behind(tmp_path):
    wb = openpyxl.Workbook()
    wb.active.append(["Growth", 0.05])
    wb.active.append(["Next", "=B1*2"])
    wb.save(tmp_path / "model.xlsx")
    tmp = tmp_path / "tmp"
    tmp.mkdir()
    env = dict(os.environ, TMPDIR=str(tmp), TEMP=str(tmp), TMP=str(tmp))
    tools = APP / "engines" / "office_kits" / "excel" / "tools"
    for args in (["modelmap.py", "map", "model.xlsx"], ["modelmap.py", "whatif", "model.xlsx", "--set", "Sheet!B1=0.1"],
                 ["modelaudit.py", "model.xlsx"]):
        subprocess.run([sys.executable, str(tools / args[0]), *args[1:]], cwd=tmp_path, env=env, capture_output=True, timeout=300)
        assert not list(tmp.rglob("*.xlsx")), args


def test_the_pdf_a_deck_check_reads_is_removed_again(tmp_path, monkeypatch):
    from engines.forge import common as C, render_text_check as RTC
    from meshpool_harness import tempdirs as TD
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(C, "soffice_convert", lambda src, kind, d: Path(d) / "deck.pdf")
    made = Path(RTC._pdf("deck.pptx")).parent
    assert made.is_dir() and str(made) in TD._MADE              # removed at exit, or by the next sweep after a crash
