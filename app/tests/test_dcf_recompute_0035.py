"""The DCF workbook, recalculated by LibreOffice, against an independent recomputation (0.0.35, the owner: "the DCF
gives wrong numbers and broken formulas"). The Edita fixture (public figures) is built offline, recalculated headless,
and then:
- no cell on any tab holds an error value (#REF!, #NAME?, #VALUE!, #DIV/0!, #N/A, a LibreOffice Err: code such as
  Err:522 for a circular reference), every formula's sheet reference and every defined name points at a tab that
  exists, and the DCF's forecast and bridge rows are formulas, not typed numbers;
- free cash flow, the WACC of each year, the discount factors, the terminal value, the enterprise value, the bridge to
  equity and the value per share are recomputed here in plain Python from the engine's own inputs, without reading
  any formula, and match the recalculated cells and the value the engine reported.
Offline: no network, no model. Skipped where there is no LibreOffice."""
import copy
import json
import math
import os
import re
import shutil
import sys
from pathlib import Path

import pytest
from openpyxl import load_workbook

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))

from engines.sheets import scanned as SN  # noqa: E402

FX = Path(__file__).parent / "fixtures"
SPEC = json.loads((FX / "edita_spec.json").read_text())
OFF = {"MH_NO_INTERNET": "1", "MH_VALUATION_LIVE": "0", "MH_VALUATION_ANALYST": "0", "MH_VALUATION_AUTOPILOT": "0",
       "MH_VALUATION_REVIEW": "0", "MH_VALUATION_GUIDANCE": "0", "MH_VALUATION_TARGETS": "0", "MH_DOC_CACHE": "0",
       "MESHPOOL_API_KEY": "x"}
HAS_LO = bool(shutil.which("soffice") or shutil.which("libreoffice"))
pytestmark = pytest.mark.skipif(not HAS_LO, reason="LibreOffice needed")
ERR = re.compile(r"^(#(REF!|NAME\?|VALUE!|DIV/0!|N/A|NUM!|NULL!)|Err:\d+)")
SHEET_REF = re.compile(r"(?:'((?:[^']|'')+)'|\b([A-Za-z_][A-Za-z0-9_.]*))!\$?[A-Z]{1,3}\$?\d+")


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    d = tmp_path_factory.mktemp("recompute")
    for k, v in OFF.items():
        mp.setenv(k, v)
    mp.setenv("MESHPOOL_HOME", str(d / "home"))
    mp.setenv("MH_ALLOW_SYSTEM_SOFFICE", os.environ.get("MH_ALLOW_SYSTEM_SOFFICE", "1"))
    try:
        fin, probs = SN.financials_from_spec(copy.deepcopy(SPEC), d / "e.json")
        assert fin, probs
        m = {"country": "Egypt", "industry": "Food Processing", "market_price": 21.30,
             "answers": {"shares_outstanding_m": 2094.5}}
        res = SN.build_dcf(fin, d / "Edita.xlsx", company="Edita", market=m)
        from engines.sheets.qa import recalc_values
        try:
            vals = recalc_values(res["path"])
        except Exception as e:  # noqa: BLE001
            pytest.skip(f"LibreOffice could not recalculate here: {e}")
        yield {"res": res, "vals": vals, "forms": load_workbook(res["path"])}
    finally:
        mp.undo()


def _named(wb, name):
    sh, _, c = str(wb.defined_names[name].attr_text).rpartition("!")
    return wb[sh.strip("'").replace("''", "'")][c.replace("$", "")].value


def test_no_error_values_after_a_recalc(built):
    bad = [f"{ws.title}!{c.coordinate}={c.value}" for ws in built["vals"].worksheets for row in ws.iter_rows()
           for c in row if isinstance(c.value, str) and ERR.match(c.value)]
    assert not bad, bad[:20]
    assert _named(built["vals"], "MasterCheck") == "OK"


def test_every_reference_points_at_a_tab_that_exists(built):
    wb = built["forms"]
    tabs = set(wb.sheetnames)
    missing = []
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("="):
                    for q, plain in SHEET_REF.findall(c.value):
                        name = (q.replace("''", "'") if q else plain)
                        if name not in tabs:
                            missing.append(f"{ws.title}!{c.coordinate} -> {name}")
    for n, d in wb.defined_names.items():
        for q, plain in SHEET_REF.findall(str(d.attr_text)):
            if (q.replace("''", "'") if q else plain) not in tabs:
                missing.append(f"name {n} -> {d.attr_text}")
    assert not missing, missing[:20]


def test_the_forecast_and_the_bridge_are_formulas(built):
    ctx = built["res"]["market"]["ctx"]["dcf"]
    ws = built["forms"][ctx["sheet_name"]]
    rows, cols = ctx["rows"], ctx["cols"]
    typed = [f"{c}{rows[k]}" for k in ("revenue", "ebitda", "da", "tax", "capex", "nwc", "fcf", "wacc_y", "df", "pv")
             for c in cols if not str(ws[f"{c}{rows[k]}"].value).startswith("=")]
    typed += [f"B{rows[k]}" for k in ("tv", "pv_tv", "sum_pv", "ev", "b_ev", "b_debt", "b_cash", "equity", "equity_vd",
                                       "per_share", "wacc", "wacc_t", "ke")
              if not str(ws[f"B{rows[k]}"].value).startswith("=")]
    assert not typed, typed


def test_every_figure_matches_an_independent_recomputation(built):
    """From the engine's inputs (Params) and the bridge items on the Inputs tab, in plain Python: revenue, EBITDA, tax
    on EBIT, capex, working capital and free cash flow by year; the WACC from its build-up, faded to the terminal
    WACC; each year's discount factor as the product of the years before it at their own rates and half of its own
    (mid-year); the value-driver terminal value; the enterprise value; the bridge to equity; the value per share."""
    v, res = built["vals"], built["res"]
    P = res["market"]["ctx"]["params"]
    ctx = res["market"]["ctx"]["dcf"]
    ws = v[ctx["sheet_name"]]
    rows, cols = ctx["rows"], ctx["cols"]
    n = len(cols)
    cell = lambda k, j=0: ws[f"{cols[j]}{rows[k]}"].value  # noqa: E731
    near = lambda a, b, what: pytest.approx(b, rel=1e-7, abs=1e-6) == a or pytest.fail(f"{what}: {a} against {b}")  # noqa: E731

    # inputs on the workbook are the engine's inputs
    for name, want in (("rev_growth", P.g), ("ebitda_margin", P.m), ("da_pct", P.da), ("capex_pct", P.capex),
                       ("nwc_pct", P.nwc), ("tax_rate", P.tax), ("terminal_growth", P.gt), ("risk_free", P.rf),
                       ("beta_unlevered", P.bu), ("equity_risk_premium", P.erp), ("cost_of_debt", P.kd),
                       ("debt_weight", P.dw), ("revenue_base", P.rb), ("diluted_shares", P.shares),
                       ("total_debt", P.debt), ("cash", P.cash), ("stub_years", P.stub)):
        near(_named(v, name), want, name)

    # the WACC from its build-up, and the terminal WACC
    bl = P.bu * (1 + (1 - P.tax) * P.dw / (1 - P.dw))
    ke = P.rf + bl * P.erp
    wacc = (1 - P.dw) * ke + P.dw * P.kd * (1 - P.tax)
    wacc_t = (wacc - ((1 - P.dw) + P.dw * (1 - P.tax)) * (P.rf - P.rft) - (1 - P.dw) * P.crpf
              - P.dw * (1 - P.tax) * P.dsf)
    near(cell("ke"), ke, "cost of equity")
    near(cell("wacc"), wacc, "WACC")
    near(cell("wacc_t"), wacc_t, "terminal WACC")

    # free cash flow, year by year
    prev_rev, rev, pv_sum, df_run = P.rb, None, 0.0, 1.0
    for j in range(n):
        t = j + 1
        frac = (t - 1) / max(1, n - 1)
        g_t = math.exp(math.log(1 + P.g) + P.fade * (math.log(1 + P.gt) - math.log(1 + P.g)) * frac) - 1
        rev = prev_rev * (1 + g_t)
        ebitda = rev * (P.m + P.dm * frac)
        da = rev * P.da
        ebit = ebitda - da
        tax = max(0.0, ebit) * P.tax
        capex = rev * (P.capex + P.dcx * frac)
        dnwc = (rev - prev_rev) * P.nwc
        fcf = ebitda - tax - capex - dnwc
        w_t = math.exp(math.log(1 + wacc) + (math.log(1 + wacc_t) - math.log(1 + wacc)) * frac) - 1
        df = df_run * (1 + w_t) ** -(1 - P.mid / 2)
        for k, want in (("revenue", rev), ("ebitda", ebitda), ("da", -da), ("tax", -tax), ("capex", -capex),
                        ("nwc", -dnwc), ("fcf", fcf), ("wacc_y", w_t), ("df", df), ("pv", fcf * df)):
            near(cell(k, j), want, f"{k} {cols[j]}")
        pv_sum += fcf * df
        df_run /= (1 + w_t)
        prev_rev = rev
        last = {"ebit": ebit, "tax": tax, "df": df}

    # terminal value (value driver), enterprise value
    ronic = wacc_t + P.rs
    nopat = last["ebit"] - last["tax"]
    tv = nopat * (1 + P.gt) * (1 - P.gt / ronic) / (wacc_t - P.gt)
    ev = pv_sum + tv * last["df"]
    near(cell("sum_pv"), pv_sum, "sum of PV")
    near(cell("tv"), tv, "terminal value")
    near(cell("pv_tv"), tv * last["df"], "PV of terminal value")
    near(cell("ev"), ev, "enterprise value")

    # the bridge to equity and the value per share
    eq = (ev - P.debt + P.cash - _named(v, "nci_claims") - _named(v, "lease_liabilities")
          + _named(v, "non_op_investments"))
    eq_vd = eq * (1 + ke) ** P.stub - _named(v, "dividends_since_fye")
    near(cell("equity"), eq, "equity value")
    near(cell("equity_vd"), eq_vd, "equity value at the valuation date")
    near(cell("per_share"), eq_vd / P.shares, "value per share")

    # what the engine reported is what the workbook computes
    near(res["market"]["ev"], ev, "reported EV")
    near(res["market"]["dcf_per_share"], eq_vd / P.shares, "reported value per share")
    near(res["market"]["wacc"], wacc, "reported WACC")
