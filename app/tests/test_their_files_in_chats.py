"""The doors of a chat to a person's own template: excel_template, and fetch_financials with `into` (31 Dec 2026). The reading of the pages is a
stand-in: report_pages.py gives the statements."""
import pytest
from openpyxl import load_workbook

import build_desk as D
import report_pages as P
import test_fill_their_template as F
import test_new_report_and_restated_figures as R
import test_statements_to_their_own_lines as T
from engines.forge.common import find_soffice
from engines.sheets import scanned as SN

pytestmark = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")


@pytest.fixture()
def desk(tmp_path, monkeypatch):
    (tmp_path / "report.pdf").write_bytes(b"%PDF-1.4\n%")
    monkeypatch.setattr("meshpool_harness.agent.office_mcp_server._not_a_report", lambda p: "")
    monkeypatch.setattr(SN, "read_financials", lambda p, pages=None, **kw: P.report(str(p), bs=None))
    return tmp_path


def test_a_template_is_listed_and_filled(tmp_path):
    F.template(tmp_path / "plan.xlsx")
    text, bad = D.office("excel_template", tmp_path, path="plan.xlsx")
    assert not bad and "Sales | 2026 Plan!C4, 2027 Plan!D4" in text and "empty" in text, text
    assert "values" in text and "sources" in text, "the list says how to fill it"
    text, bad = D.office("excel_template", tmp_path, path="plan.xlsx", values={"Plan!C4": 5000, "Plan!K40": 7}, sources={"Plan!C4": "till.csv, line 9"})
    assert not bad and "Plan!K40" in text and "till.csv, line 9" in text and "Still empty" in text, text
    out = next(p for p in tmp_path.glob("*.xlsx") if p.name != "plan.xlsx")
    assert load_workbook(out)["Plan"]["C4"].value == 5000 and load_workbook(tmp_path / "plan.xlsx")["Plan"]["C4"].value is None
    text, bad = D.office("excel_template", tmp_path, path="plan.xlsx", values={"Plan!K40": 7}, output="none.xlsx")
    assert bad and "Plan!K40" in text and not (tmp_path / "none.xlsx").exists(), text


def test_a_report_goes_into_their_lines_in_two_calls(desk):
    T.theirs(desk / "ours.xlsx")
    text, bad = D.office("fetch_financials", desk, path="report.pdf", into="ours.xlsx")
    assert not bad and "Overheads" in text and "Administrative expenses" in text and "map" in text, text
    text, bad = D.office("fetch_financials", desk, path="report.pdf", into="ours.xlsx", map=T.MAP, filename="spread.xlsx")
    assert not bad and "?" not in text, text
    assert load_workbook(desk / "spread.xlsx", data_only=True)["Our view"]["C11"].value == 1940                     # worked out, not only written
    assert load_workbook(desk / "ours.xlsx")["Our view"]["C4"].value is None


def test_a_new_report_updates_a_copy(desk, monkeypatch):
    monkeypatch.setattr(SN, "read_financials", lambda p, pages=None, **kw: P.report("AR 2025.pdf", pl=R.NEW, bs=None))
    R._model(desk / "m.xlsx")
    text, bad = D.office("fetch_financials", desk, path="report.pdf", into="m.xlsx", filename="new.xlsx")
    assert not bad and "restated" in text and "11,300" in text and "11,500" in text, text
    assert "Changes" in load_workbook(desk / "new.xlsx").sheetnames


def test_a_file_outside_the_project_is_refused(desk, tmp_path_factory):
    away = tmp_path_factory.mktemp("away")
    T.theirs(away / "ours.xlsx")
    text, bad = D.office("fetch_financials", desk, path="report.pdf", into=str(away / "ours.xlsx"))
    assert bad and "outside the project" in text, text
