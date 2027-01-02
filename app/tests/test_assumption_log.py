"""A key assumption changed after the build carries its basis. Regression (Edita PE DCF, Dec 2026): after the engine
built the model, the agent typed the WACC from 27% down to 16.4% and terminal growth up to 6% by hand, with no source
and no research finding behind either, and nothing on the file or in the reply said so. Offline: no network, no model."""
import copy
import json
import os
import re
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


def _tg(p) -> str:
    """The terminal growth input's cell, as the build recorded it (the Inputs rows move as inputs are added)."""
    return _ref(p, "terminal_growth")


def _ref(p, key: str) -> str:
    """An input's cell, as the build recorded it (the Inputs rows move as inputs are added)."""
    return json.loads(Path(str(p) + ".provenance.json").read_text())["assumptions"][key]["ref"].split("!")[1]


def test_the_build_records_its_key_assumptions(tmp_path, monkeypatch):
    p = _built(tmp_path, monkeypatch)
    rec = json.loads(Path(str(p) + ".provenance.json").read_text())["assumptions"]
    assert {"terminal_growth", "risk_free", "equity_risk_premium", "rev_growth_base",
            "ebitda_margin_base", "capex_pct", "nwc_pct"} <= set(rec)
    assert re.fullmatch(r"Inputs!B\d+", rec["terminal_growth"]["ref"]) and isinstance(rec["terminal_growth"]["value"], float)
    assert AL.unexplained(p) == []


def test_an_unexplained_change_is_recorded_by_cell_old_and_new_and_is_no_fault(tmp_path, monkeypatch):
    p = _built(tmp_path, monkeypatch)
    c = _tg(p)
    old = load_workbook(p)["Inputs"][c].value
    msg, failed = S.edit_office_file(str(p), [{"op": "set_cell", "sheet": "Inputs", "cell": c, "value": 0.06}])
    assert "with no source or reason" in msg and f"Inputs!{c} (terminal growth)" in msg
    bad = AL.unexplained(p)
    assert [(b["ref"], b["old"], b["new"]) for b in bad] == [(f"Inputs!{c}", old, 0.06)]
    assert f"from {old:.4g} to 0.06" in bad[0]["message"]
    from engines.forge.tools import check_workbook
    text, _ = check_workbook(str(p))                    # who changed it and why is not in the file: an opinion, in the log (0.0.55)
    assert "assumptions changed after the build" not in text
    rep = OF.check_file(tmp_path, p.name, render=False, light=True)       # a question at the end of the turn, with what hangs on it (30 Dec 2026)
    asked = [f for f in rep["tell"] if f["rule"] == OF.ASSUMPTION_RULE]
    assert len(asked) == 1 and f"Inputs!{c}" in asked[0]["message"] and OF.level(asked[0]) == "question"
    assert asked[0]["effect"] and asked[0]["effect"][0]["now"] < asked[0]["effect"][0]["fixed"], asked[0]      # 6% is less than the build's rate: less value
    assert "per share" in asked[0]["effect"][0]["label"].lower() and "+/-" not in asked[0]["effect"][0]["label"], asked[0]      # the answer, not a row of the sensitivities
    from meshpool_harness.filereply import point
    assert "was changed from " in point(asked[0], p.name) and " to 6% and no reason is given. At " in point(asked[0], p.name), point(asked[0], p.name)
    given = OF.check_file(tmp_path, p.name, render=False, light=True, request="set terminal growth to 6%")
    assert not [f for f in given["tell"] if f["rule"] == OF.ASSUMPTION_RULE]                                  # they asked for it


def test_assumptions_changed_without_a_reason_are_one_question(tmp_path, monkeypatch):
    p = _built(tmp_path, monkeypatch)
    wb = load_workbook(p)
    wb["Inputs"][_ref(p, "terminal_growth")], wb["Inputs"][_ref(p, "tax_rate") if "tax_rate" in json.loads(Path(str(p) + ".provenance.json").read_text())["assumptions"] else _ref(p, "capex_pct")] = 0.06, 0.09
    wb.save(p)
    asked = [f for f in OF.check_file(tmp_path, p.name, render=False, light=True)["tell"] if f["rule"] == OF.ASSUMPTION_RULE]
    assert len(asked) == 1 and asked[0]["count"] == 2 and len(asked[0]["about"]) == 2, asked


def test_a_change_with_its_basis_is_recorded_and_stated(tmp_path, monkeypatch):
    p = _built(tmp_path, monkeypatch)
    c = _tg(p)
    side = Path(str(p) + ".provenance.json")
    t0 = side.stat().st_mtime
    msg, failed = S.edit_office_file(str(p), [{"op": "set_cell", "sheet": "Inputs", "cell": c, "value": 0.06,
                                               "source": BASIS}])
    assert not failed and "basis: Terminal growth 6%" in msg and "-> 0.06" in msg
    assert load_workbook(p)["Inputs"]["C" + c[1:]].value == BASIS          # in the Inputs source column
    d = json.loads(side.read_text())
    assert d["assumption_changes"][-1]["ref"] == f"Inputs!{c}" and d["assumption_changes"][-1]["new"] == 0.06
    assert side.stat().st_mtime == t0                  # never read as a fresh engine build
    assert AL.unexplained(p) == []


def test_a_script_edit_is_judged_by_the_source_written_beside_it(tmp_path, monkeypatch):
    p = _built(tmp_path, monkeypatch)
    c = _ref(p, "equity_risk_premium")
    n = "C" + c[1:]
    wb = load_workbook(p)
    wb["Inputs"][c] = 0.03                         # equity risk premium, by a script
    wb.save(p)
    assert [b["ref"] for b in AL.unexplained(p)] == [f"Inputs!{c}"]
    wb = load_workbook(p)
    wb["Inputs"][n] = "updated"                    # not a basis
    wb.save(p)
    assert [b["ref"] for b in AL.unexplained(p)] == [f"Inputs!{c}"]
    wb = load_workbook(p)
    wb["Inputs"][n] = "Damodaran mature-market ERP 4.3%, Jan 2026 update, less 1.3 pts for the IFC-backed lender base"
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
