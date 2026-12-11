"""A key assumption changed after the build carries its basis. Regression (Edita PE DCF, Dec 2026): after the engine
built the model, the agent typed the WACC from 27% down to 16.4% and terminal growth up to 6% by hand, with no source
and no research finding behind either, and nothing on the file or in the reply said so. Offline: no network, no model."""
import copy
import json
import os
import sys
from pathlib import Path

from openpyxl import load_workbook

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
sys.path.insert(0, str(APP / "tests"))

from engines.sheets import assumption_log as AL  # noqa: E402
from engines.sheets import scanned as SN  # noqa: E402
from meshpool_harness import office_finish as OF  # noqa: E402
from meshpool_harness.agent import office_mcp_server as S  # noqa: E402

FX = Path(__file__).parent / "fixtures"
SPEC = json.loads((FX / "edita_spec.json").read_text())
ENV = {"MH_NO_INTERNET": "1", "MH_VALUATION_LIVE": "0", "MH_VALUATION_ANALYST": "0", "MH_VALUATION_AUTOPILOT": "0",
       "MH_VALUATION_REVIEW": "0", "MH_VALUATION_GUIDANCE": "0", "MH_VALUATION_TARGETS": "0", "MH_DOC_CACHE": "0",
       "MESHPOOL_API_KEY": "x"}
BASIS = ("Terminal growth 6%: Edita's FY2026 guidance of high-teens nominal growth (edita.com.eg, 6 Dec 2026) and "
         "Egypt's long-run inflation of 7% (IMF WEO, Oct 2026)")


def _built(tmp_path, monkeypatch):
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(S, "_project", lambda: tmp_path)
    fin, probs = SN.financials_from_spec(copy.deepcopy(SPEC), tmp_path / "e.json")
    assert fin, probs
    m = {"country": "Egypt", "industry": "Food Processing", "market_price": 21.30,
         "answers": {"shares_outstanding_m": 2094.5}}
    res = SN.build_dcf(fin, tmp_path / "Edita.xlsx", company="Edita", market=m)
    return Path(res["path"])


def test_the_build_records_its_key_assumptions(tmp_path, monkeypatch):
    p = _built(tmp_path, monkeypatch)
    rec = json.loads(Path(str(p) + ".provenance.json").read_text())["assumptions"]
    assert {"terminal_growth", "exit_multiple", "risk_free", "equity_risk_premium", "rev_growth_base",
            "ebitda_margin_base", "capex_pct", "nwc_pct"} <= set(rec)
    assert rec["terminal_growth"]["ref"] == "Inputs!B52" and isinstance(rec["terminal_growth"]["value"], float)
    assert AL.unexplained(p) == []


def test_an_unexplained_change_fails_the_check_by_cell_old_and_new(tmp_path, monkeypatch):
    p = _built(tmp_path, monkeypatch)
    old = load_workbook(p)["Inputs"]["B52"].value
    msg, failed = S.edit_office_file(str(p), [{"op": "set_cell", "sheet": "Inputs", "cell": "B52", "value": 0.06}])
    assert "with no source or reason" in msg and "Inputs!B52 (terminal growth)" in msg
    bad = AL.unexplained(p)
    assert [(b["ref"], b["old"], b["new"]) for b in bad] == [("Inputs!B52", old, 0.06)]
    assert f"from {old:.4g} to 0.06" in bad[0]["message"]
    from engines.forge.tools import check_workbook
    text, _ = check_workbook(str(p))
    assert "FAIL (content/error) assumptions changed after the build" in text and "Inputs!B52" in text
    rep = OF.check_file(tmp_path, p.name, render=False, light=True)
    fails = [f for f in rep["fails"] if f["rule"] == OF.ASSUMPTION_RULE]
    assert fails and "Inputs!B52" in fails[0]["message"]
    rep["engine_built"] = True                         # built by the engine this turn, then edited by hand
    assert OF.fixable({"files": [rep]}) and OF.fixable({"files": [rep]})[0]["fails"][0]["rule"] == OF.ASSUMPTION_RULE


def test_a_change_with_its_basis_is_recorded_and_stated(tmp_path, monkeypatch):
    p = _built(tmp_path, monkeypatch)
    side = Path(str(p) + ".provenance.json")
    t0 = side.stat().st_mtime
    msg, failed = S.edit_office_file(str(p), [{"op": "set_cell", "sheet": "Inputs", "cell": "B52", "value": 0.06,
                                               "source": BASIS}])
    assert not failed and "basis: Terminal growth 6%" in msg and "-> 0.06" in msg
    assert load_workbook(p)["Inputs"]["C52"].value == BASIS          # in the Inputs source column
    d = json.loads(side.read_text())
    assert d["assumption_changes"][-1]["ref"] == "Inputs!B52" and d["assumption_changes"][-1]["new"] == 0.06
    assert side.stat().st_mtime == t0                  # never read as a fresh engine build
    assert AL.unexplained(p) == []


def test_a_script_edit_is_judged_by_the_source_written_beside_it(tmp_path, monkeypatch):
    p = _built(tmp_path, monkeypatch)
    wb = load_workbook(p)
    wb["Inputs"]["B48"] = 0.03                         # equity risk premium, by a script
    wb.save(p)
    assert [b["ref"] for b in AL.unexplained(p)] == ["Inputs!B48"]
    wb = load_workbook(p)
    wb["Inputs"]["C48"] = "updated"                    # not a basis
    wb.save(p)
    assert [b["ref"] for b in AL.unexplained(p)] == ["Inputs!B48"]
    wb = load_workbook(p)
    wb["Inputs"]["C48"] = "Damodaran mature-market ERP 4.3%, Jan 2026 update, less 1.3 pts for the IFC-backed lender base"
    wb.save(p)
    assert AL.unexplained(p) == []


def test_a_workbook_with_no_record_is_not_judged(tmp_path):
    from openpyxl import Workbook
    wb = Workbook()
    wb.active["A1"] = 1
    f = tmp_path / "plain.xlsx"
    wb.save(f)
    assert AL.unexplained(f) == []
    assert not os.path.exists(str(f) + ".provenance.json")
