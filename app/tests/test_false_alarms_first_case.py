"""False alarms and slips of the app's own checks, met while an agent was the model in one whole case (25 December,
docs/plan/finance/found.md, first table). Every test plants a real fault beside the false one: the check may not go blind."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


# ---- row 3: a decision to buy a machine is not a takeover ------------------------------------------------------------
@pytest.mark.parametrize("ask", [
    "Board pack for Thursday. Should we buy the second kiln or renew with Tarnow? One slide.",
    "Should Kelda Ceramics buy the second kiln?", "Should Kelda purchase Class A shares in Tarnow?",
    "Should the fund buy Tarnow at 14 times earnings?", "Should Kelda buy Salesforce or build its own system?",
    "Should we acquire the freehold of the Leith works?", "Should Kelda take over Tarnow's lease?",
    "Should we sell the Leith works?", "Should the fund invest in Tarnow?"])
def test_a_purchase_that_is_not_a_company_is_not_planned_as_a_takeover(ask):
    from engines.forge import gates as G
    assert G.decision_frame(ask) is None
    assert not G.acquisition_asks(["Buy the kiln: it saves 350 a year"], ask)
    assert not G.question_fit(["Buy the kiln: it saves 350 a year"], ask)


@pytest.mark.parametrize("ask,actor", [("Should Kelda acquire Tarnow?", "Kelda"), ("should we acquire Tarnow Clay for cash?", "the buyer"),
                                       ("Should Kelda Ceramics merge with Tarnow", "Kelda Ceramics"), ("Should the company take over Tarnow, and when?", "the company")])
def test_a_takeover_of_a_named_company_is_still_held_to_its_parts(ask, actor):
    from engines.forge import gates as G
    fr = G.decision_frame(ask)
    assert fr["actor"] == actor and fr["target"].startswith("Tarnow")
    got = " ".join(m for _, m in G.question_fit(["Kelda had a good year"], ask) + G.acquisition_asks(["Kelda had a good year"], ask))
    assert "does not answer the question" in got and "path to control" in got


# ---- row 4: "some of the workbook's own checks fail" is said only when one does --------------------------------------
@pytest.fixture
def recorder(tmp_path, monkeypatch):
    from meshpool_harness import checks as K
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("MH_CHECK_RUN", raising=False)
    K.begin("r")
    yield K
    os.environ.pop("MH_CHECK_RUN", None)


def _kiln_book(path, answers=("yes", "no"), master='=IF(COUNTIF(C2:C3,"{0}")=ROWS(C2:C3),"{0}","{1}")', cost=300, limit=400):
    from openpyxl import Workbook
    from openpyxl.workbook.defined_name import DefinedName
    good, bad = answers
    wb = Workbook()
    ws = wb.active
    ws.title = "Inputs"
    for r in [["Driver", "Value", "Unit", "Source"], ["Kiln price", cost, "thousand pounds", "Quote"], ["Fitting", 50, "thousand pounds", "Quote"],
              ["Money set aside", limit, "thousand pounds", "Board minutes"], ["Rounding", 0.01, "", "Our choice"]]:
        ws.append(r)
    ws = wb.create_sheet("Plan")
    for r in [["Thousands of pounds", 2027], ["Paid for the kiln, fitted", "=Inputs!B2+Inputs!B3"], ["Left over", "=Inputs!B4-B2"]]:
        ws.append(r)
    ws = wb.create_sheet("Checks")
    for r in [["Check", "Room", "Passes"], ["Within the money set aside", "=Plan!B3", f'=IF(B2>=0,"{good}","{bad}")'],
              ["Parts add up", "=Plan!B2-SUM(Inputs!B2:B3)", f'=IF(ABS(B3)<Inputs!B5,"{good}","{bad}")'],
              ["All", None, master.format(good, bad)]]:
        ws.append(r)
    wb.defined_names["MasterCheck"] = DefinedName("MasterCheck", attr_text="Checks!$C$4")
    wb.save(path)
    return str(path)


SAID = "some of the workbook's own checks fail"


@pytest.mark.parametrize("answers,master", [
    (("yes", "no"), None), (("OK", "FAIL"), None), (("sí", "no"), None),
    (("yes", "no"), '=IF(COUNTIF(C2:C3,"{1}")=0,"ready","stop")'), (("yes", "no"), '=AND(C2="{0}",C3="{0}")')])
def test_the_workbooks_own_checks_are_said_to_fail_only_when_one_does(tmp_path, recorder, answers, master):
    from engines.forge.validate_xlsx import validate
    kw = {"answers": answers, **({"master": master} if master else {})}
    good = validate(_kiln_book(tmp_path / "Kiln.xlsx", **kw))
    assert [f["message"] for f in good["failures"] if f["rule"] == "X12"] == []
    assert SAID not in recorder.summary("r")["line"]
    bad = validate(_kiln_book(tmp_path / "Kiln.xlsx", limit=200, **kw))                 # 350 is paid out of 200
    assert ["Checks!C2" in f["message"] for f in bad["failures"] if f["rule"] == "X12"] == [True], bad["failures"]
    assert SAID in recorder.summary("r")["line"]
    validate(_kiln_book(tmp_path / "Kiln.xlsx", **kw))                                  # put right again: no longer said
    assert SAID not in recorder.summary("r")["line"]


def test_a_missing_check_row_is_not_told_as_a_failing_check(tmp_path, recorder):
    from openpyxl import load_workbook

    from engines.forge.validate_xlsx import validate
    p = _kiln_book(tmp_path / "Kiln.xlsx")
    wb = load_workbook(p)
    for c in ("C2", "C3"):
        wb["Checks"][c] = None
    wb.save(p)
    got = [f["message"] for f in validate(p)["failures"] if f["rule"] == "X12"]
    assert "The checks sheet has no TRUE/FALSE check cells." in got                     # the maker hears it
    assert SAID not in recorder.summary("r")["line"]                                    # the person is told no such thing
