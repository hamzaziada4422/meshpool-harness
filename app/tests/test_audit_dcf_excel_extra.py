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


def test_the_terminal_capex_is_shown_as_maintenance_plus_growth(tmp_path, monkeypatch):
    import test_dcf_md as TD
    import test_valuation_engine as TV
    from engines.sheets import scanned as SN
    from openpyxl import load_workbook

    for k, v in TD.OFFLINE.items():
        monkeypatch.setenv(k, v)
    res = SN.build_dcf(TV._egp(), tmp_path / "egp.xlsx", market={"country": "Egypt", "industry": "Apparel"})
    labs = [str(c.value) for ws in load_workbook(res["path"]) for c in ws["A"] if c.value]
    assert any(x.startswith("Terminal capex, maintenance part") for x in labs)
    assert any(x.startswith("Terminal capex, growth part") for x in labs)


def test_statements_in_the_agents_shapes_are_read_and_a_missing_prior_year_is_asked_for(tmp_path):
    from engines.sheets.scanned import financials_from_spec
    row = {"revenue": 100, "operating_profit": 20, "ebitda": 25, "depreciation": 5, "capital_expenditure": 8,
           "cash": 10, "income_tax": 4, "profit_before_tax": 18}
    spec = {"currency": "EGP", "unit": "m", "source": "FY2025 release, 11 Mar 2026",
            "years": [{"year": "FY2024", "revenue": 80}, {"year": 2025, **row}]}
    fin, probs = financials_from_spec(spec, tmp_path / "s.json")
    assert fin is None and any("FY2024 lacks" in x and "operating_income" in x for x in probs)
    spec["years"][0].update({k: v for k, v in row.items() if k != "ebitda"})
    fin, probs = financials_from_spec(spec, tmp_path / "s.json")
    assert fin is not None and not probs and fin.value("operating_income", 2024) == 20


def test_year_one_revenue_sits_on_the_evidence_the_model_gives(tmp_path, monkeypatch):
    import test_dcf_md as TD
    import test_valuation_engine as TV
    from engines.sheets import scanned as SN
    from openpyxl import load_workbook

    for k, v in TD.OFFLINE.items():
        monkeypatch.setenv(k, v)
    fin = TV._egp()
    rev = abs(fin.value("revenue", fin.years[-1])) * fin.scale / 1e6
    ans = {"year1_revenue_m": rev * 1.30, "year1_revenue_m_source": "FY2026 guidance midpoint, results release, 11 Mar 2026"}
    res = SN.build_dcf(fin, tmp_path / "y1.xlsx", market={"country": "Egypt", "industry": "Apparel", "answers": ans})
    ws = load_workbook(res["path"], data_only=False)["Inputs"]
    r = next(r for r in range(1, ws.max_row + 1) if str(ws.cell(r, 1).value).startswith("Revenue growth, first forecast"))
    assert abs(float(ws.cell(r, 2).value) - 0.30) < 0.005


def test_revenue_from_reported_segments_gets_its_own_tab_and_ties_to_the_dcf(tmp_path, monkeypatch):
    import test_dcf_md as TD
    import test_valuation_engine as TV
    from engines.sheets import scanned as SN
    from openpyxl import load_workbook

    for k, v in TD.OFFLINE.items():
        monkeypatch.setenv(k, v)
    fin = TV._egp()
    rev = abs(fin.value("revenue", fin.years[-1])) * fin.scale / 1e6
    segs = [{"name": "Domestic", "revenue_m": rev * 0.7, "volume_growth": 0.05, "price_growth": 0.08, "source": "Segment note p.31, FY2025 annual report"},
            {"name": "Export", "revenue_m": rev * 0.3, "volume_growth": 0.10, "price_growth": 0.12, "source": "Segment note p.31, FY2025 annual report"}]
    res = SN.build_dcf(fin, tmp_path / "seg.xlsx", market={"country": "Egypt", "industry": "Apparel", "revenue_build": {"segments": segs}})
    assert res["revenue_build"]["used"], res["revenue_build"]
    wb = load_workbook(res["path"])
    assert "Revenue build" in wb.sheetnames
    labs = [str(c.value) for c in wb["Revenue build"]["A"] if c.value]
    assert "Domestic: revenue" in labs and "Largest gap over the forecast" in labs
    bad = SN.build_dcf(TV._egp(), tmp_path / "bad.xlsx", market={"country": "Egypt", "industry": "Apparel", "revenue_build": {
        "segments": [dict(segs[0], revenue_m=rev * 0.2), dict(segs[1], revenue_m=rev * 0.2)]}})
    assert not bad["revenue_build"]["used"] and "add up" in bad["revenue_build"]["why"]


def test_reference_index_names_the_blocks_a_sheet_lacks(tmp_path):
    from openpyxl import Workbook
    from engines.valuation import reference_index as RI
    wb = Workbook()
    ws = wb.active
    ws.title = "DCF"
    for i, lab in enumerate(["Revenue", "EBITDA", "Depreciation", "EBIT", "Tax", "Capex", "Free cash flow", "Terminal value"], 1):
        ws.cell(i, 1, lab)
    got = {t: (role, miss) for t, role, miss in RI.gaps(wb)}
    role, miss = got["DCF"]
    assert role == "dcf" and "discount factor" in miss and "present value" in miss and "revenue" not in miss
    assert "terminal value" not in miss


def test_the_rubric_carries_the_reference_depth_item(tmp_path):
    import test_sheets_statements as TS
    from engines.valuation import dcf_md
    p = tmp_path / "m.xlsx"
    TS.build_model(p)
    items = {i["key"] if "key" in i else i["id"]: i for i in dcf_md.grade(str(p))["items"]}
    assert any(k == "reference_depth" or v.get("id") == "M40" for k, v in items.items())


def test_an_incomplete_earlier_year_is_left_out_and_a_debt_total_is_kept(tmp_path):
    from engines.sheets.scanned import financials_from_spec
    row = {"revenue": 100, "operating_income": 20, "da": 5, "capex": 8, "cash": 10, "income_tax": 4, "pretax_income": 18, "debt": 30}
    spec = {"currency": "EGP", "unit": "m", "source": "FY2025 release",
            "years": {"2023": {"revenue": 70}, "2024": dict(row, revenue=80), "2025": row}}
    fin, probs = financials_from_spec(spec, tmp_path / "s.json")
    assert fin is not None and not probs and fin.years == [2024, 2025]
    assert fin.value("long_debt", 2025) == 30 and any("FY2023 is left out" in n for n in fin.notes)


def test_the_md_playbook_is_shipped_ranked_and_loaded_with_the_masterclass():
    from engines.valuation import dcf_md
    from pathlib import Path
    book = Path(dcf_md.__file__).resolve().parents[2] / "docs" / "dcf" / "MD_PLAYBOOK.md"
    t = book.read_text(encoding="utf-8")
    assert t.splitlines()[0].startswith("# What the MD always demands") and "\n1. " in t and "raised in" in t
    assert "What the MD always demands" in dcf_md.masterclass("a DCF of a listed company")
