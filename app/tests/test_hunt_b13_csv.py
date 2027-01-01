"""A workbook saved as CSV: its dates as the workbook has them, its figures in full (hunt 13.1-h16)."""
import csv
import datetime as D
import subprocess
from pathlib import Path

import openpyxl
import pytest

from meshpool_harness import csv_out, lo_session
from meshpool_harness.agent import office_mcp_server as O

needs_office = pytest.mark.skipif(not O._soffice(), reason="no LibreOffice")
DAY, AT = D.datetime(2017, 9, 1), D.datetime(2017, 9, 1, 14, 30, 15)
CELLS = [  # the number format, the value, what the CSV says
    ("dd/mm/yyyy", DAY, "01/09/2017"), ("dd/mm/yyyy", "=DATE(2017,9,1)+1", "02/09/2017"), ("dd.mm.yyyy", DAY, "01.09.2017"),
    ("mm/dd/yyyy", DAY, "09/01/2017"), ("yyyy-mm-dd", DAY, "2017-09-01"), ("dddd, d mmmm yyyy", DAY, "Friday, 1 September 2017"),
    ("[$-809]d mmmm yyyy", DAY, "1 September 2017"), ("dd/mm/yyyy", AT, "01/09/2017 14:30:15"), ("d mmmm yyyy, dddd", AT, "1 September 2017, Friday 14:30:15"),
    ("mm-dd-yy", DAY, "2017-09-01"), ("d-mmm-yy", DAY, "2017-09-01"), ("mmm yy", DAY, "2017-09-01"), ("m/d/yy h:mm", AT, "2017-09-01 14:30:15"),     # no order, or not all of it
    ("mmmm", DAY, "2017-09-01"), ("mmm", D.datetime(2026, 1, 1), "2026-01-01"), ("[$-409]mmmm;@", AT, "2017-09-01 14:30:15"),       # the month alone
    ("0.0%", 0.731666, "73.1666%"), ('#,##0 "EUR"', -1234567.891, "-1234567.891"), ("#,##0.00", 1234.5, "1234.5"), ("General", 2017, "2017"),
    ("@", "007", "007"), ("000000", 42, "000042"), ("General", "09/01/2017", "09/01/2017"), ("General", 'x, "y"\n10/25/2017', 'x, "y"\n10/25/2017')]


def _book(path: Path, cells=CELLS) -> Path:
    wb = openpyxl.Workbook()
    for i, (code, value, _) in enumerate(cells, 1):
        c = wb.active.cell(i, 1, value)
        c.number_format = code
        wb.active.cell(i, 2, "x,10/25/2017")
    wb.create_sheet("Second")["A1"] = DAY
    wb.save(path)
    return path


def _rows(said: str) -> list:
    with open(said.split("Saved: ")[1].split("\n")[0], encoding="utf-8", newline="") as fh:
        return [r[0] for r in csv.reader(fh)]


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(O._CALL, "project", str(tmp_path), raising=False)
    return tmp_path


@needs_office
def test_dates_are_those_of_the_workbook_and_figures_are_whole(proj):
    said, bad = O.convert_document(str(_book(proj / "List.xlsx")), "csv")
    assert not bad and dict(zip([c[:2] for c in CELLS], _rows(said))) == {c[:2]: c[2] for c in CELLS} and "one sheet of 2" in said
    assert O._as_utf8(proj / "List.xlsx", proj) == proj / "List.xlsx" and openpyxl.load_workbook(proj / "List.xlsx").active["A10"].number_format == "mm-dd-yy"


@needs_office
def test_seconds_that_the_format_hides_are_said_and_so_is_a_failed_second_run(proj, monkeypatch):
    src = _book(proj / "List.xlsx", [("dd/mm/yyyy hh:mm", AT, "")])
    said = O.convert_document(str(src), "csv")[0]
    assert _rows(said) == ["01/09/2017 14:30"] and "without the seconds" in said
    once, run = lo_session.convert, O._run_soffice

    def convert(exe, path, to, *a, **k):
        return None if "StarCalc" in to else once(exe, path, to, *a, **k)

    def soffice(cmd, left):
        if any("StarCalc" in x for x in cmd):
            raise subprocess.TimeoutExpired(cmd, left)
        return run(cmd, left)
    monkeypatch.setattr(lo_session, "convert", convert)
    monkeypatch.setattr(O, "_run_soffice", soffice)
    said = O.convert_document(str(src), "csv")[0]
    assert _rows(said) == ["09/01/2017 14:30:15"] and "month first" in said


@needs_office
def test_an_old_workbook_and_one_without_dates(proj):
    exe = O._soffice()
    subprocess.run([exe, f"-env:UserInstallation={(proj / 'prof').as_uri()}", "--headless", "--convert-to", "xls", "--outdir", str(proj),
                    str(_book(proj / "Old.xlsx", [CELLS[0], ("d-mmm-yy", DAY, ""), ("0.0%", 0.731666, "73.1666%"), ("mmmm", DAY, "")]))], timeout=120, capture_output=True)
    assert _rows(O.convert_document(str(proj / "Old.xls"), "csv")[0]) == ["01/09/2017", "2017-09-01", "73.1666%", "2017-09-01"]
    said = O.convert_document(str(_book(proj / "Plain.xlsx", CELLS[16:20])), "csv")[0]
    assert _rows(said) == [c[2] for c in CELLS[16:20]] and "Tell the user" not in said


def test_two_files_that_do_not_match_are_not_mixed(tmp_path):
    (tmp_path / "a.csv").write_text("Ali,10/25/2017\n", encoding="utf-8")
    (tmp_path / "b.csv").write_text("Ali,x,25/10/2017\n", encoding="utf-8")
    assert "month first" in csv_out.merge(tmp_path / "a.csv", tmp_path / "b.csv") and (tmp_path / "a.csv").read_text(encoding="utf-8") == "Ali,10/25/2017\n"
