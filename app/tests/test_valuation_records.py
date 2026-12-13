"""Provenance records, the engine skeleton and the sanity rules of engines/valuation. No network: fetchers are stand-ins
that return canned figures."""
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))

from engines.valuation import (Assumption, AssumptionSet, CompanyProfile, Confidence, Figure,  # noqa: E402
                               HistoricalStatements, ResearchEngine, Severity, SourceRef, Status, Yardsticks, check,
                               history_evidence, register, to_dcf_inputs)
from engines.valuation import engine as E, rules as RU  # noqa: E402

TODAY = dt.date(2026, 12, 5)
CO = CompanyProfile("Test Co", country="EG", currency="egp", ticker="TST.CA", exchange="EGX")


def fig(v=0.1, sid="statements", as_of="2025-12-31", unit="pct", url=""):
    return Figure(value=v, unit=unit, source=SourceRef(sid, url=url, as_of=as_of))


# ---------------------------------------------------------------------------------------------- records
def test_assumption_needs_reason_and_evidence():
    with pytest.raises(ValueError, match="reason"):
        Assumption("tax_rate", 0.225, evidence=[fig()])
    with pytest.raises(ValueError, match="evidence"):
        Assumption("tax_rate", 0.225, reason="statutory")
    Assumption("mid_year", 1.0, unit="num", method="convention", reason="mid-year convention")
    Assumption("tax_rate", 0.2, reason="Given by the user.", status="user")


def test_missing_has_no_value_and_no_confidence():
    a = Assumption("beta_unlevered", None, unit="ratio", status="missing", reason="not found")
    assert a.confidence == Confidence.NONE and a.path == []
    with pytest.raises(ValueError):
        Assumption("beta_unlevered", 0.9, unit="ratio", status="missing", reason="x")
    with pytest.raises(ValueError):
        Assumption("beta_unlevered", None, unit="ratio", reason="x", evidence=[fig()])


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), [0.1, float("nan")], [], True, "0.1"])
def test_values_must_be_finite_numbers(bad):
    with pytest.raises(ValueError):
        Assumption("revenue_growth", bad, reason="r", evidence=[fig()])


def test_bad_dates_and_units_are_refused():
    with pytest.raises(ValueError):
        SourceRef("imf_weo", as_of="October 2026")
    with pytest.raises(ValueError):
        Figure(0.1, "percent", SourceRef("imf_weo"))
    with pytest.raises(ValueError):
        SourceRef("")


def test_path_and_at():
    a = Assumption("revenue_growth", [0.12, 0.10, 0.08], reason="fade", evidence=[fig()])
    assert a.at(0) == 0.12 and a.at(7) == 0.08
    assert Assumption("tax_rate", 0.2, reason="r", evidence=[fig()]).at(3) == 0.2


def test_flag_moves_status():
    a = Assumption("tax_rate", 0.1, reason="effective", evidence=[fig()])
    a.flag("x", "info", "fine")
    assert a.status == Status.PROPOSED
    a.flag("tax_vs_statutory", "review", "far from statutory")
    assert a.status == Status.FLAGGED and not a.blocked
    a.flag("b", Severity.BLOCK, "no")
    assert a.blocked


def test_set_values_skip_missing_and_blocked_and_json_round_trip():
    s = AssumptionSet(company=CO, created="2026-12-05")
    s.add(Assumption("tax_rate", 0.225, reason="statutory", evidence=[fig(0.225, "pwc_tax_summaries", "2026-08-17",
                                                                          url="https://taxsummaries.pwc.com/egypt")],
                     confidence="high", low=0.2, high=0.25))
    s.add(Assumption("beta_unlevered", None, unit="ratio", status="missing", reason="none"))
    b = s.add(Assumption("revenue_growth", [0.3, 0.2], reason="x", evidence=[fig(0.3)]))
    b.flag("bad", "block", "impossible")
    assert s.values() == {"tax_rate": 0.225}
    assert s.missing() == ["beta_unlevered"] and s.flagged() == [b]
    d = json.loads(json.dumps(s.to_dict()))
    back = AssumptionSet.from_dict(d)
    assert back.to_dict() == d
    assert back["tax_rate"].evidence[0].source.url.startswith("https://taxsummaries")
    assert back.company.currency == "EGP"
    with pytest.raises(ValueError):
        AssumptionSet.from_dict({**d, "schema_version": 99})


def test_derived_figure_keeps_its_inputs():
    a, b = fig(0.04, "imf_weo", "2026-10-15"), fig(0.054, "imf_weo", "2026-10-15")
    n = Figure(0.0964, "pct", SourceRef("derived", as_of="2026-10-15"), inputs=(a, b), note="(1+real)(1+infl)-1")
    s = AssumptionSet(company=CO)
    s.add(Assumption("terminal_growth", 0.0964, reason="nominal GDP", evidence=[n]))
    assert AssumptionSet.from_dict(s.to_dict())["terminal_growth"].evidence[0].inputs[1].value == 0.054


# ---------------------------------------------------------------------------------------------- statements evidence
class _Cell:
    def __init__(self, unsure=False, page=3):
        self.unsure, self.page = unsure, page


class _Fin:
    """The few attributes of scanned.Financials the adapter reads."""
    years = [2023, 2024, 2025]
    currency, scale, path = "EGP", 1000.0, "ar.pdf"
    data = {"revenue": [1000, 1100, 1105], "operating_income": [150, 170, 160], "da": [-40, -44, -45],
            "capex": [-60, -50, -42], "receivables": [200, 210, 230], "inventory": [150, 160, 150],
            "payables": [100, 110, 120], "pretax_income": [120, 140, 130], "income_tax": [-27, -32, -30]}

    def value(self, k, y):
        v = self.data.get(k)
        return None if v is None else v[self.years.index(y)]

    def cell(self, k, y):
        return _Cell(unsure=(k, y) == ("inventory", 2025)) if k in self.data else None


def test_history_evidence_uses_levels_not_deltas():
    st = HistoricalStatements.from_financials(_Fin())
    ev = history_evidence(st)
    assert [round(f.value, 4) for f in ev["revenue_growth"]] == [0.1, 0.0045]
    nwc = ev["nwc_pct_revenue"]
    assert [round(f.value, 4) for f in nwc] == [0.25, round(260 / 1100, 4), round(260 / 1105, 4)]
    # a 0.45% revenue change would make the old delta ratio explode; the level stays near 24%
    assert nwc[-1].confidence == Confidence.LOW and "hard to read" in nwc[-1].note
    assert nwc[0].source.source_id == "statements" and nwc[0].source.page == "p.3"
    assert [round(f.value, 3) for f in ev["capex_to_da"]] == [1.5, round(50 / 44, 3), round(42 / 45, 3)]
    assert round(ev["effective_tax"][0].value, 3) == 0.225


# ---------------------------------------------------------------------------------------------- engine
class _Fetch:
    def __init__(self, figs):
        self.figs = figs
        self.source_ids = tuple(figs)
        self.calls = []

    def fetch(self, req):
        self.calls.append((req.input_key, req.source_id))
        return list(self.figs.get(req.source_id, []))


def test_engine_offline_returns_missing_never_placeholders():
    s = ResearchEngine(today=TODAY, derivers={}).research(CO)
    assert set(s.assumptions) == set(E.PATH_KEYS["fcff"])          # a company valued on its operating cash flow
    assert all(a.status == Status.MISSING for a in s.assumptions.values())
    assert s.values() == {} and to_dcf_inputs(s) == {}
    assert {f.code for f in s.all_flags()} == {"not_researched"}


def test_engine_gather_follows_registry_order_and_drops_blocked():
    f = _Fetch({"cbe": [fig(0.215, "cbe", "2026-12-01", url="https://www.cbe.org.eg/en/auctions/egp-t-bonds")],
                "method_local_rf": [Figure(0.205, "pct", SourceRef("method_local_rf", as_of="2026-12-01"))],
                "mof_egypt": [fig(0.2, "mof_egypt", "2026-12-01", url="https://en.wikipedia.org/wiki/Egypt")]})
    eng = ResearchEngine(fetchers=[f], today=TODAY, derivers={})
    got = eng.gather("risk_free_local", CO)
    assert [c[1] for c in f.calls] == ["cbe", "mof_egypt", "method_local_rf"]
    assert [g.source.source_id for g in got] == ["cbe", "method_local_rf"]
    assert got[0].confidence == Confidence.HIGH and got[1].confidence == Confidence.HIGH   # method corroborated by cbe
    assert len(eng.rejected) == 1 and eng.rejected[0][1][0].code == "blocked_source"
    eng2 = ResearchEngine(fetchers=[f], today=TODAY, derivers={}, stop_at_first=True)
    assert [g.source.source_id for g in eng2.gather("risk_free_local", CO)] == ["cbe"]


def test_engine_uses_derivers_and_overrides_and_runs_rules():
    def tg(ctx):
        rf = ctx.fetch("risk_free_local")
        return Assumption("terminal_growth", 0.12, reason="nominal GDP", evidence=rf, method="gdp_cap")
    f = _Fetch({"cbe": [fig(0.10, "cbe", "2026-12-01", url="https://www.cbe.org.eg/x")]})
    s = ResearchEngine(fetchers=[f], today=TODAY, derivers={"terminal_growth": tg}).research(
        CO, overrides={"tax_rate": 0.225}, yardsticks=Yardsticks(nominal_gdp=0.105, rf_local=0.10))
    assert s["tax_rate"].status == Status.USER
    assert s["terminal_growth"].evidence[0].source.source_id == "cbe"
    assert {f.code for f in s["terminal_growth"].flags} == {"tg_above_gdp", "tg_above_rf"}
    assert s["terminal_growth"].status == Status.FLAGGED
    with pytest.raises(KeyError):
        ResearchEngine(today=TODAY).research(CO, overrides={"beta": 1.0})


def test_register_rejects_unknown_keys():
    with pytest.raises(KeyError):
        register("beta")


def test_to_dcf_inputs_folds_country_risk_into_risk_free():
    s = AssumptionSet(company=CO)
    for k, v in (("risk_free", 0.205), ("country_risk_premium", 0.0971), ("beta_unlevered", 0.8),
                 ("revenue_growth", [0.2, 0.1])):
        s.add(Assumption(k, v, reason="r", evidence=[fig()], unit="ratio" if k == "beta_unlevered" else "pct"))
    out = to_dcf_inputs(s)
    assert out == {"beta_unlevered": 0.8, "risk_free": pytest.approx(0.3021)}


# ---------------------------------------------------------------------------------------------- rules
def _set(**kv):
    s = AssumptionSet(company=CO)
    for k, v in kv.items():
        s.add(Assumption(k, v, reason="r", evidence=[fig()], unit="ratio" if k == "beta_unlevered" else "pct"))
    return s


def test_rules_flag_each_problem():
    s = _set(terminal_growth=0.08, risk_free=0.10, equity_risk_premium=0.0423, beta_unlevered=3.0, cost_of_debt=0.09,
             debt_weight=0.3, tax_rate=0.12, revenue_growth=[0.2, 0.15, 0.12], capex_pct_revenue=[0.05, 0.03],
             da_pct_revenue=[0.04, 0.04], nwc_pct_revenue=[0.40])
    st = HistoricalStatements.from_financials(_Fin())
    codes = {f.code for f in check(s, Yardsticks(nominal_gdp=0.07, rf_local=0.10, statutory_tax=0.225,
                                                 history=history_evidence(st)))}
    assert codes == {"tg_above_gdp", "growth_not_faded", "capex_below_da", "tax_vs_statutory", "beta_range",
                     "nwc_pct_revenue_vs_history"}


def test_rules_block_wacc_at_or_below_growth():
    s = _set(terminal_growth=0.10, risk_free=0.05, equity_risk_premium=0.04, beta_unlevered=0.8, cost_of_debt=0.06,
             debt_weight=0.3, tax_rate=0.2)
    check(s, Yardsticks())
    assert s["terminal_growth"].blocked and "terminal_growth" not in s.values()


def test_rules_clean_set_has_no_flags():
    s = _set(terminal_growth=0.06, risk_free=0.20, equity_risk_premium=0.0423, beta_unlevered=0.8, cost_of_debt=0.22,
             debt_weight=0.3, tax_rate=0.225, revenue_growth=[0.15, 0.10, 0.07], capex_pct_revenue=[0.05, 0.045],
             da_pct_revenue=[0.04, 0.04])
    assert check(s, Yardsticks(nominal_gdp=0.10, rf_local=0.20, statutory_tax=0.225)) == []


def test_margin_outside_history_but_inside_peers_is_info():
    st = HistoricalStatements.from_financials(_Fin())
    s = _set(ebitda_margin=[0.30])
    fl = check(s, Yardsticks(history=history_evidence(st), peer_margin=(0.2, 0.35)))
    assert [(f.code, f.severity) for f in fl] == [("ebitda_margin_vs_history", Severity.INFO)]


def test_thresholds_match_the_workbook_market_check():
    from engines.sheets import market_check as MC
    assert RU.MIN_SPREAD == MC.MIN_SPREAD and RU.TAX_TOL == MC.TAX_TOL


def test_package_imports_without_network_or_forge():
    code = ("import socket, sys\n"
            "def no(*a, **k): raise RuntimeError('network used')\n"
            "socket.socket.connect = no; socket.create_connection = no\n"
            "import engines.valuation as V\n"
            "V.ResearchEngine().research(V.CompanyProfile('X'))\n"
            "bad = [m for m in sys.modules if m.startswith(('engines.forge', 'engines.sheets'))]\n"
            "assert not bad, bad\n")
    r = subprocess.run([sys.executable, "-c", code], cwd=str(APP), capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr


def test_research_tab_traces_every_number(tmp_path):
    from openpyxl import Workbook, load_workbook
    from engines.valuation.workbook import TAB, write_research_tab
    s = AssumptionSet(company=CO, created="2026-12-05", registry_version="test")
    s.add(Assumption("tax_rate", 0.225, reason="Egypt statutory rate", method="statutory", confidence="high",
                     evidence=[fig(0.225, "pwc_tax_summaries", "2026-08-17",
                                   url="https://taxsummaries.pwc.com/egypt/corporate/taxes-on-corporate-income")]))
    s.add(Assumption("beta_unlevered", None, unit="ratio", status="missing", reason="no peers found"))
    g = s.add(Assumption("terminal_growth", 0.12, reason="nominal GDP", evidence=[fig(0.105, "imf_weo", "2026-10-15")]))
    g.flag("tg_above_gdp", "review", "Terminal growth 12.0% is above 10.5%.")
    wb = Workbook()                                   # stands in for the user's own Excel file
    wb.active.title = "Model"
    write_research_tab(wb, s)
    write_research_tab(wb, s)                         # a second run replaces the tab, never duplicates it
    p = tmp_path / "m.xlsx"
    wb.save(p)
    ws = load_workbook(p)[TAB]
    assert load_workbook(p).sheetnames == ["Model", TAB]
    vals = [[c.value for c in r] for r in ws.iter_rows(min_row=5)]
    assert vals[0][:2] == ["tax rate", "22.50%"] and vals[1][7] == "pwc_tax_summaries"
    assert ws.cell(6, 10).hyperlink.target.startswith("https://taxsummaries.pwc.com")
    assert vals[2][1] == "not found" and ws.cell(7, 1).fill.fgColor.rgb.endswith("EDEDED")
    assert "REVIEW" in vals[3][6] and ws.cell(8, 1).fill.fgColor.rgb.endswith("FCE4D6")


@pytest.fixture(autouse=True)
def _old_rate_policy(monkeypatch):
    """These cases were calibrated on the yield-less-spread-plus-premium build; 0.0.34 made the published local yield
    the default (tests/test_dcf_review_0034.py covers it). They keep checking the old build behind its switch."""
    monkeypatch.setenv("MH_RF_POLICY", "damodaran")
    monkeypatch.setenv("MH_EG_PROFIT_SHARE_TAX", "1")      # and the profit share folded into tax, as then
