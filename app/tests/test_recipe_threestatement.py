"""The three-statement recipe (audit M48): built from filings in code, linked, balanced, no model call."""
import shutil
from unittest import mock

import pytest
from openpyxl import load_workbook

import test_sheets_statements as TS
from engines.sheets import recipe_threestatement as R
from engines.sheets import sec_financials as SF
from engines.sheets import spreading as S

lo = pytest.mark.skipif(not (shutil.which("soffice") or shutil.which("libreoffice")), reason="LibreOffice needed")


def test_which_requests_the_recipe_takes():
    assert R.applies("Build a three-statement model for Autodesk")
    assert R.applies("build a 3-statement model of Apple (AAPL)")
    assert not R.applies("LBO model with a three-statement build for Acme")
    assert not R.applies("build a DCF of Autodesk")
    from meshpool_harness.office_intent import three_statement_target
    assert three_statement_target("Build a three-statement model for Autodesk Inc in Excel")[0].startswith("Autodesk")
    assert three_statement_target("a three-statement model for Apple (AAPL)") == ("Apple", "AAPL")
    assert three_statement_target("a spreadsheet of sales") == ("", "")


@lo
def test_the_model_balances_ties_and_passes_the_workbook_rules(tmp_path):
    sp = S.spread(S.load_companyfacts(TS.AAPL), 3)
    with mock.patch.object(SF, "sec_spread", return_value=(sp, "")):
        res = R.build("Apple", "AAPL", str(tmp_path / "apple.xlsx"))
    assert res["checks_ok"] is True and not res.get("question")
    wb = load_workbook(res["path"])
    assert wb.sheetnames == ["Cover", "Historicals", "Inputs", "Model", "Checks"]
    from engines.forge import validate_xlsx as VX
    r = VX.validate(res["path"])
    bad = {k: v for k, v in r["rules"].items() if v not in ("pass", "not_run")}
    assert not bad, (bad, [f["message"][:160] for f in r["failures"] if f["status"] == "fail"][:4])


def test_a_company_the_sec_does_not_list_gets_one_question(tmp_path):
    with mock.patch.object(SF, "sec_spread", return_value=(None, "I could not find Acme among SEC filers.")):
        res = R.build("Acme", "", str(tmp_path / "a.xlsx"))
    assert res == {"question": "I could not find Acme among SEC filers.", "not_sec": True}   # rerouted (pipeline.Reroute)
