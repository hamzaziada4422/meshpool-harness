"""The LBO recipe's second half: honest names for the two ability-to-pay figures, the cover's author, the sensitivity
tables, the value-creation bridge and the optional deal structure (revolver, PIK notes, rollover, dividend recap).
Every figure the workbook shows is compared with the same deal worked out directly in Python."""
import copy

import pytest

from engines.forge.common import find_soffice
from engines.sheets import recipe_deal as R

pytestmark = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")

BASE = {"company": "BaseCo", "first_year": 2027, "years": 5,
        "inputs": {"revenue_ltm": {"value": 500, "source": "user request"},
                   "growth_first": {"value": 0.08, "source": "user request"},
                   "growth_last": {"value": 0.04, "source": "user request"},
                   "margin_ltm": {"value": 0.20, "source": "user request"},
                   "margin_last": {"value": 0.24, "source": "user request"},
                   "da_pct": {"value": 0.03}, "capex_pct": {"value": 0.035}, "nwc_pct": {"value": 0.10},
                   "tax_rate": {"value": 0.25}, "lbo_entry_multiple": {"value": 10, "source": "user request"},
                   "lbo_fees_pct": {"value": 0.025},
                   "lbo_exit_multiple": {"value": 10, "source": "user request"}, "lbo_irr_low": {"value": 0.20},
                   "lbo_irr_high": {"value": 0.25}, "sens_step": {"value": 1}},
        "tranches": [{"label": "Term Loan B", "multiple": 4.0, "rate": 0.09, "amort": 0.01, "sweep": True},
                     {"label": "Senior Notes", "multiple": 1.5, "rate": 0.11, "amort": 0, "sweep": False}]}


def irr_of(flows):
    lo, hi = -0.9, 5.0
    for _ in range(200):
        mid = (lo + hi) / 2
        npv = sum(f / (1 + mid) ** t for t, f in enumerate(flows))
        lo, hi = (mid, hi) if npv > 0 else (lo, mid)
    return (lo + hi) / 2


def ref(n=5, g_shift=0.0, m_shift=0.0, scale=1.0, min_cash=0.0, rev_limit=0.0, rev_rate=0.08, pik_x=0.0,
        pik_rate=0.12, recap_year=0, recap_amt=0.0, exit_mult=10.0, exit_year=None, capex=0.035, entry=10.0):
    """The base deal worked out year by year in plain Python: (irr, moic, exit equity, entry equity, rows)."""
    ltm = 100.0
    ev = entry * ltm
    fees = ev * 0.025
    tlb, notes, pik = 4 * ltm * scale, 1.5 * ltm * scale, pik_x * ltm * scale
    tlb0 = tlb
    eq = ev + fees + min_cash - tlb - notes - pik
    cash, rev_bal, prev = min_cash, 0.0, 500.0
    flows, rows = [-eq], {}
    for t in range(1, n + 1):
        g = 0.08 + (0.04 - 0.08) * (t - 1) / (n - 1) + g_shift
        r = prev * (1 + g)
        e = r * (0.20 + (0.24 - 0.20) * t / n + m_shift)
        cash_int = tlb * 0.09 + notes * 0.11 + rev_bal * rev_rate
        pik_int = pik * pik_rate
        tax = max(0.0, e - r * 0.03 - cash_int - pik_int) * 0.25
        fcf = e - cash_int - tax - r * capex - (r - prev) * 0.10
        mand = min(tlb, tlb0 * 0.01)
        pre = cash + fcf - mand
        draw = min(max(0.0, min_cash - pre), max(0.0, rev_limit - rev_bal))
        repay = min(rev_bal, max(0.0, pre - min_cash))
        sweep = min(tlb - mand, max(0.0, pre - min_cash - repay))
        tlb = tlb - mand - sweep + (recap_amt if t == recap_year else 0.0)
        rev_bal += draw - repay
        pik *= 1 + pik_rate
        cash = pre + draw - repay - sweep
        flows.append(recap_amt if t == recap_year else 0.0)
        rows[t] = {"ebitda": e, "debt": tlb + notes + pik + rev_bal, "cash": cash, "rev": rev_bal, "pik": pik}
        prev = r
    k = exit_year or n
    xeq = exit_mult * rows[k]["ebitda"] - rows[k]["debt"] + rows[k]["cash"]
    fl = flows[:k + 1]
    fl[k] += xeq
    return irr_of(fl), sum(flows[1:k + 1]) / eq + xeq / eq, xeq, eq, rows


def build(tmp_path, monkeypatch, spec=None, name="m.xlsx"):
    monkeypatch.setenv("MH_ALLOW_SYSTEM_SOFFICE", "1")
    from engines.sheets.qa import recalc_values
    res = R.build_from(copy.deepcopy(spec or BASE), tmp_path, name=name)
    return res, recalc_values(res["path"])


def structured(**st):
    s = copy.deepcopy(BASE)
    s["structure"] = st
    return s


def all_checks_ok(v):
    ws = v["Checks"]
    rows = [(ws.cell(row=r, column=1).value, ws.cell(row=r, column=3).value) for r in range(4, ws.max_row + 1)
            if ws.cell(row=r, column=1).value]
    assert rows
    return [(a, b) for a, b in rows if b != "OK"]


def nm(v, name):
    loc = v.defined_names[name]
    sh, cell = str(loc.attr_text).replace("$", "").split("!")
    return v[sh.strip("'")][cell].value


def test_the_base_case_is_unchanged_and_every_check_is_green(tmp_path, monkeypatch):
    res, v = build(tmp_path, monkeypatch)
    assert v["Returns"]["D7"].value == pytest.approx(0.2222, abs=5e-5)
    assert nm(v, "lbo_moic") == pytest.approx(2.7274, abs=5e-5)
    irr, moic, *_ = ref()
    assert v["Returns"]["D7"].value == pytest.approx(irr, abs=1e-7) and nm(v, "lbo_moic") == pytest.approx(moic, abs=1e-7)
    assert all_checks_ok(v) == []


def test_the_ability_to_pay_names_say_which_hurdle_they_hold(tmp_path, monkeypatch):
    res, v = build(tmp_path, monkeypatch)
    names = {k.lower() for k in v.defined_names.keys()}
    assert {"lbo_max_ev_at_hurdle_high", "lbo_max_ev_at_hurdle_low"} <= names
    assert not {"lbo_max_ev_low", "lbo_max_ev_high"} & names
    hi_hurdle, lo_hurdle = nm(v, "lbo_max_ev_at_hurdle_high"), nm(v, "lbo_max_ev_at_hurdle_low")
    assert hi_hurdle < lo_hurdle                       # a bigger return asked for means a smaller price paid
    assert "at_hurdle_high" in v["Valuation"].parent.defined_names["lbo_max_ev_at_hurdle_high"].name
    text = v["Outputs"]["B4"].value
    assert f"{lo_hurdle:,.0f}" in text.split("To earn 20%")[1].split("to earn 25%")[0]    # 20% hurdle: the larger price
    labels = {v["Outputs"].cell(row=r, column=1).value: v["Outputs"].cell(row=r, column=2).value for r in range(7, 20)}
    assert labels["Most a sponsor could pay, higher hurdle ($m EV)"] == pytest.approx(hi_hurdle)
    assert labels["Most a sponsor could pay, lower hurdle ($m EV)"] == pytest.approx(lo_hurdle)


def test_the_old_names_still_read_in_older_workbooks_and_the_new_ones_win():
    from engines.forge import finance_pages as FP

    class Old:
        def __init__(self, d):
            self.d = d

        def name(self, n):
            return self.d.get(n)
    assert FP._max_ev(Old({"lbo_max_ev_low": 900, "lbo_max_ev_high": 1000})) == (900, 1000)
    assert FP._max_ev(Old({"lbo_max_ev_at_hurdle_high": 950, "lbo_max_ev_at_hurdle_low": 1045})) == (950, 1045)


def test_prepared_by_is_the_profile_name_else_meshpool(tmp_path, monkeypatch):
    from meshpool_harness.ui import account_api
    monkeypatch.setattr(account_api, "profile", lambda: {"name": "Dana Lee"})
    res, v = build(tmp_path, monkeypatch)
    assert v["Cover"]["C5"].value == "Dana Lee"
    monkeypatch.setattr(account_api, "profile", lambda: {"name": ""})
    res, v = build(tmp_path, monkeypatch, name="m2.xlsx")
    assert v["Cover"]["C5"].value == "meshpool"
    monkeypatch.setattr(account_api, "profile", lambda: (_ for _ in ()).throw(RuntimeError("no profile")))
    assert R.prepared_by() == "meshpool"


def test_the_leverage_table_is_a_full_rerun_of_the_deal(tmp_path, monkeypatch):
    res, v = build(tmp_path, monkeypatch)
    rw = v["Returns"]
    assert [rw.cell(row=r, column=1).value for r in range(21, 26)] == [4.5, 5.0, 5.5, 6.0, 6.5]
    for r, lev in ((21, 4.5), (25, 6.5)):
        for col, ex in (("B", 8.0), ("D", 10.0), ("F", 12.0)):
            assert rw[f"{col}{r}"].value == pytest.approx(ref(scale=lev / 5.5, exit_mult=ex)[0], abs=1e-7), (r, col)


def test_the_exit_year_table_reads_each_year_of_the_schedule(tmp_path, monkeypatch):
    res, v = build(tmp_path, monkeypatch)
    rw = v["Returns"]
    assert [rw.cell(row=r, column=1).value for r in range(30, 33)] == [3, 4, 5]
    for r, yr in ((30, 3), (31, 4), (32, 5)):
        for col, ex in (("B", 8.0), ("D", 10.0), ("F", 12.0)):
            assert rw[f"{col}{r}"].value == pytest.approx(ref(exit_year=yr, exit_mult=ex)[0], abs=1e-7), (yr, col)
    assert "7-year" in str(rw["A33"].value)


def test_a_seven_year_model_shows_exit_years_three_to_seven(tmp_path, monkeypatch):
    spec = copy.deepcopy(BASE)
    spec["years"] = 7
    res, v = build(tmp_path, monkeypatch, spec)
    rw = v["Returns"]
    assert [rw.cell(row=r, column=1).value for r in range(30, 35)] == [3, 4, 5, 6, 7]
    assert all_checks_ok(v) == []


def test_the_growth_and_margin_table_shifts_every_forecast_year(tmp_path, monkeypatch):
    res, v = build(tmp_path, monkeypatch)
    rw = v["Returns"]
    assert [round(rw.cell(row=36, column=c).value, 4) for c in range(2, 7)] == [-0.02, -0.01, 0.0, 0.01, 0.02]
    for r, gs in ((37, -0.02), (39, 0.0), (41, 0.02)):
        for col, ms in (("B", -0.02), ("D", 0.0), ("F", 0.02)):
            assert rw[f"{col}{r}"].value == pytest.approx(ref(g_shift=gs, m_shift=ms)[0], abs=1e-7), (r, col)
    assert rw["F41"].value > rw["D39"].value > rw["B37"].value          # better growth and margin, better return


def test_the_bridge_splits_the_gain_and_adds_up(tmp_path, monkeypatch):
    res, v = build(tmp_path, monkeypatch)
    out = v["Outputs"]
    rows = {out.cell(row=r, column=1).value: out.cell(row=r, column=2).value for r in range(24, 31)}
    irr, moic, xeq, eq, r5 = ref()
    start, end = rows["Sponsor equity put in at entry"], rows["Sponsor equity at exit, with any dividends"]
    assert start == pytest.approx(eq) and end == pytest.approx(xeq)
    parts = [k for k in rows if k not in ("Sponsor equity put in at entry", "Sponsor equity at exit, with any dividends")]
    assert sum(rows[k] for k in parts) == pytest.approx(xeq - eq)
    assert rows["Higher EBITDA, valued at the entry multiple"] == pytest.approx((r5[5]["ebitda"] - 100) * 10)
    assert rows["Exit multiple above (or below) the entry multiple"] == pytest.approx(0.0)
    assert rows["Fees and costs paid at entry"] == pytest.approx(-25.0)
    assert (end - start) == pytest.approx((moic - 1) * eq)
    assert len(out._charts) == 1                                         # the waterfall


def test_a_higher_exit_multiple_shows_up_as_multiple_expansion(tmp_path, monkeypatch):
    spec = copy.deepcopy(BASE)
    spec["inputs"]["lbo_exit_multiple"] = {"value": 12, "source": "user request"}
    res, v = build(tmp_path, monkeypatch, spec)
    out = v["Outputs"]
    rows = {out.cell(row=r, column=1).value: out.cell(row=r, column=2).value for r in range(24, 31)}
    e5 = ref()[4][5]["ebitda"]
    assert rows["Exit multiple above (or below) the entry multiple"] == pytest.approx(2 * e5)
    assert all_checks_ok(v) == []


def test_a_revolver_with_a_minimum_cash_balance_draws_when_cash_runs_short(tmp_path, monkeypatch):
    spec = structured(min_cash=20, revolver_limit=200, revolver_rate=0.08)
    spec["inputs"]["capex_pct"] = {"value": 0.12}                       # cash flow turns negative in the early years
    res, v = build(tmp_path, monkeypatch, spec)
    irr, moic, xeq, eq, rows = ref(min_cash=20, rev_limit=200, capex=0.12)
    assert max(r["rev"] for r in rows.values()) > 5                      # the case really draws the revolver
    assert nm(v, "lbo_irr") == pytest.approx(irr, abs=1e-7) and nm(v, "lbo_moic") == pytest.approx(moic, abs=1e-7)
    lbo = v["LBO"]
    cash = next(r for r in range(1, lbo.max_row + 1) if str(lbo.cell(row=r, column=1).value).startswith("Cash balance"))
    assert min(lbo.cell(row=cash, column=c).value for c in range(2, 8)) >= 20 - 1e-6      # never below the minimum
    assert all_checks_ok(v) == []


def test_a_revolver_that_is_too_small_turns_a_check_red(tmp_path, monkeypatch):
    spec = structured(min_cash=20, revolver_limit=5)
    spec["inputs"]["capex_pct"] = {"value": 0.20}
    res, v = build(tmp_path, monkeypatch, spec)
    bad = [a for a, b in all_checks_ok(v)]
    assert any("cash stays above zero" in a for a in bad), bad


def test_pik_notes_add_interest_to_the_balance_not_to_cash_costs(tmp_path, monkeypatch):
    res, v = build(tmp_path, monkeypatch, structured(pik_x=1.0, pik_rate=0.12))
    irr, moic, xeq, eq, rows = ref(pik_x=1.0)
    assert nm(v, "lbo_irr") == pytest.approx(irr, abs=1e-7)
    assert rows[5]["pik"] == pytest.approx(100 * 1.12 ** 5)
    assert all_checks_ok(v) == []
    base = build(tmp_path, monkeypatch, name="b.xlsx")[1]
    assert nm(v, "lbo_max_ev_at_hurdle_low") != pytest.approx(nm(base, "lbo_max_ev_at_hurdle_low"))


def test_a_management_rollover_shrinks_the_sponsor_cheque_not_the_return(tmp_path, monkeypatch):
    res, v = build(tmp_path, monkeypatch, structured(mgmt_rollover=0.20))
    irr, moic, xeq, eq, _ = ref()
    assert nm(v, "lbo_irr") == pytest.approx(irr, abs=1e-7)
    out = v["Outputs"]
    meas = {out.cell(row=r, column=1).value: out.cell(row=r, column=2).value for r in range(7, 20)}
    assert meas["Sponsor equity ($m)"] == pytest.approx(0.8 * eq)
    rows = {out.cell(row=r, column=1).value: out.cell(row=r, column=2).value for r in range(24, 31)}
    assert rows["Sponsor equity at exit, with any dividends"] == pytest.approx(0.8 * xeq)      # the sponsor's share
    assert all_checks_ok(v) == []


def test_a_dividend_recap_makes_the_return_depend_on_when_cash_comes_back(tmp_path, monkeypatch):
    res, v = build(tmp_path, monkeypatch, structured(recap_year=3, recap_amount=100))
    irr, moic, xeq, eq, _ = ref(recap_year=3, recap_amt=100)
    assert nm(v, "lbo_irr") == pytest.approx(irr, abs=1e-6)
    assert nm(v, "lbo_moic") == pytest.approx(moic, abs=1e-7)
    assert nm(v, "lbo_irr") > ref()[0]                                   # cash back earlier lifts the IRR
    assert nm(v, "lbo_moic") < ref()[1]                                  # and costs money multiple (extra interest)
    assert v["Returns"]["D7"].value == "n/a"                             # the closed-form grids say so, not a wrong number
    out = v["Outputs"]
    rows = {out.cell(row=r, column=1).value: out.cell(row=r, column=2).value for r in range(24, 31)}
    assert rows["Dividends paid out during the hold"] == pytest.approx(100.0)
    assert all_checks_ok(v) == []
    # the growth and margin table still works: it re-runs the deal, dividend included
    assert v["Returns"]["D39"].value == pytest.approx(irr, abs=1e-6)


def test_paying_the_most_a_sponsor_could_pay_earns_exactly_the_hurdle(tmp_path, monkeypatch):
    st = dict(min_cash=25, pik_x=0.5, recap_year=4, recap_amount=60)
    res, v = build(tmp_path, monkeypatch, structured(**st))
    top = nm(v, "lbo_max_ev_at_hurdle_low")                              # the price at the lower (20%) hurdle
    spec = structured(**st)
    spec["inputs"]["lbo_entry_multiple"] = {"value": top / 100.0, "source": "user request"}
    res2, v2 = build(tmp_path, monkeypatch, spec, name="at_max.xlsx")
    assert nm(v2, "lbo_irr") == pytest.approx(0.20, abs=1e-6)


def test_every_structure_at_once_keeps_the_checks_green(tmp_path, monkeypatch):
    spec = structured(min_cash=15, revolver_limit=80, pik_x=0.5, mgmt_rollover=0.15, recap_year=3, recap_amount=40)
    res, v = build(tmp_path, monkeypatch, spec)
    irr, moic, *_ = ref(min_cash=15, rev_limit=80, pik_x=0.5, recap_year=3, recap_amt=40)
    assert nm(v, "lbo_irr") == pytest.approx(irr, abs=1e-6)
    assert all_checks_ok(v) == []
    from engines.forge.validate_xlsx import validate
    rules = validate(res["path"])["rules"]
    assert not [k for k, st in rules.items() if st == "fail"], rules


def test_the_optional_structure_is_on_the_inputs_tab_switched_off(tmp_path, monkeypatch):
    res, v = build(tmp_path, monkeypatch)
    inp = v["Inputs"]
    labels = {inp.cell(row=r, column=1).value: inp.cell(row=r, column=2).value for r in range(1, inp.max_row + 1)}
    assert labels["Revolver size ($m, 0 for none)"] == 0
    assert labels["Dividend recap: year it happens (0 for none)"] == 0
    assert labels["PIK notes: amount (x LTM EBITDA, 0 for none)"] == 0
    assert any("switched off" in n for n in res["notes"])
