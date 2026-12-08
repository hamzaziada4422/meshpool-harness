"""Tests for audit findings that came without a repro (M53, M54)."""


def test_the_dcf_says_the_two_terminal_values_use_different_discount_clocks(tmp_path):
    import test_sheets_statements as TS
    from openpyxl import load_workbook

    p = tmp_path / "m.xlsx"
    TS.build_model(p)
    ws = load_workbook(p)["DCF"]
    row = next(r for r in range(1, ws.max_row + 1) if str(ws.cell(row=r, column=1).value).startswith("Discount clocks"))
    f = ws.cell(row=row, column=2).value
    assert f.startswith("=") and "different clocks" in f and "Gordon" in f and "exit multiple" in f


def test_rates_that_disagree_are_pulled_to_their_bounds():
    from engines.sheets.scanned import _rates_consistent
    A = {"risk_free": 0.281, "cost_of_debt": 0.255, "risk_free_terminal": 0.1835, "terminal_growth": 0.227}
    srcs = {}
    _rates_consistent(A, srcs, {})
    assert A["cost_of_debt"] == 0.296 and A["terminal_growth"] == 0.1785
    assert "under the risk-free rate" in srcs["cost_of_debt"] and "terminal risk-free" in srcs["terminal_growth"]
    B = {"risk_free": 0.04, "cost_of_debt": 0.05, "risk_free_terminal": 0.04, "terminal_growth": 0.02}
    _rates_consistent(B, {}, {})
    assert B["cost_of_debt"] == 0.05 and B["terminal_growth"] == 0.02            # consistent rates are untouched
    C = {"risk_free": 0.04, "cost_of_debt": 0.03, "risk_free_terminal": 0.04, "terminal_growth": 0.05}
    _rates_consistent(C, {}, {"cost_of_debt": 0.03, "terminal_growth": 0.05})
    assert C["cost_of_debt"] == 0.03 and C["terminal_growth"] == 0.05            # the user's own figures stand
