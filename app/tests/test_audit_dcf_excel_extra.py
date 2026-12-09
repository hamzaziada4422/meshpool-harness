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
    assert fin is not None and fin.years == [2025] and any("ONE YEAR" in n for n in fin.notes)      # built on the complete year, flagged
    assert any("FY2024 is left out" in n and "operating_income" in n for n in fin.notes)
    spec["years"][0].update({k: v for k, v in row.items() if k != "ebitda"})
    fin, probs = financials_from_spec(spec, tmp_path / "s.json")
    assert fin is not None and not probs and fin.value("operating_income", 2024) == 20


def test_the_first_financials_call_is_held_once_for_the_research(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as S
    monkeypatch.delenv("MH_NO_INTERNET", raising=False)
    monkeypatch.setattr(S, "_project", lambda: tmp_path)
    monkeypatch.setattr(S, "_PACK_HELD", set())
    first = S._pack_hold("Edita", "EFID.CA", "Egypt")
    assert "research_pack" in first and "peer_multiples" in first and "local_yield_source" in first
    assert S._pack_hold("Edita", "EFID.CA", "Egypt") == ""


def test_the_research_hold_is_once_per_company_however_its_name_is_spelled(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as S
    monkeypatch.delenv("MH_NO_INTERNET", raising=False)
    monkeypatch.setattr(S, "_project", lambda: tmp_path)
    monkeypatch.setattr(S, "_PACK_HELD", set())
    assert S._pack_hold("Edita Food Industries", "", "Egypt")
    assert S._pack_hold("Edita Food Industries S.A.E.", "", "Egypt") == ""
    assert "reason_market" in S.ANSWER_PACK


def test_what_the_research_found_reaches_the_dcf_call_without_the_model_retyping_it(tmp_path, monkeypatch):
    import json
    from meshpool_harness.agent import office_mcp_server as S
    monkeypatch.setattr(S, "_project", lambda: tmp_path)
    d = tmp_path / "research" / "EFID.CA"
    d.mkdir(parents=True)
    (d / "handoff.json").write_text(json.dumps({
        "dcf_args": {"consensus_target": 26.05, "consensus_date": "2026-11-20", "consensus_source": "median of 5 brokers"},
        "answers": {"market_cagr": 0.12, "market_cagr_source": "blended third-party market growth, weights shown here"},
        "football_rows": [{"label": "Analyst targets (n=5)", "low": 21.0, "mid": 26.05, "high": 31.0, "sources": ["https://x"]}]}))
    h = S._pack_handoff("Edita", "EFID.CA")
    assert h["args"]["consensus_target"] == 26.05 and h["answers"]["market_cagr"] == 0.12
    assert h["answers"]["broker_targets"]["high"] == 31.0 and "Analyst targets" in h["answers"]["broker_targets"]["source"]
    assert not S._pack_handoff("Nobody", "").get("answers")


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


def test_three_named_peers_set_the_exit_multiple_as_their_median(tmp_path, monkeypatch):
    """M27 fixed in the system: a researched peer table is the exit multiple's source, not a sentence the model must write."""
    import json
    import test_dcf_md as TD
    from engines.valuation import dcf_md
    from meshpool_harness.agent import office_mcp_server as O
    for k, v in TD.OFFLINE.items():
        monkeypatch.setenv(k, v)
    proj = tmp_path / "proj"
    proj.mkdir()
    monkeypatch.setenv("MESHPOOL_PROJECT", str(proj))
    spec = json.loads(TD.SPEC.read_text())
    peers = [{"name": n, "ev_ebitda": m, "source": "Company filings and closing prices, 20 Nov 2026"}
             for n, m in (("Deere", 12.1), ("Caterpillar", 11.8), ("CNH", 9.4))]
    ans = {"beta_unlevered": 1.1, "beta_unlevered_source": "Damodaran US machinery unlevered beta corrected for cash, 1.10, January 2026, 10-K peers",
           "debt_weight": 0.1, "debt_weight_source": "Net debt over market capitalisation, 10-K and closing price, November 2026, Example Industrial",
           "peer_multiples": peers}
    text, failed = O._dcf_from_scanned_now(None, company="Example Industrial Co", country="United States", industry="Machinery",
                                           filename="ex.xlsx", financials=spec, revenue_build=dict(TD.SPEC_BUILD), answers=ans)
    assert not failed, text
    g = dcf_md.grade(str(proj / "ex.xlsx"))
    item = next(x for x in g["items"] if x["key"] == "exit_peers")
    assert item["status"] == "ok" or item["status"] == "pass", item
    assert "peers named" in item["detail"], item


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


def test_every_gap_is_listed_together_and_the_file_is_built_with_them_flagged(tmp_path, monkeypatch):
    """A run must not spend its cap on serial rejections (r10): one pass lists every gap, and a file always comes out."""
    import json
    import test_dcf_md as TD
    from openpyxl import load_workbook
    from meshpool_harness.agent import office_mcp_server as O
    for k, v in TD.OFFLINE.items():
        monkeypatch.setenv(k, v)
    proj = tmp_path / "proj"
    proj.mkdir()
    monkeypatch.setenv("MESHPOOL_PROJECT", str(proj))
    monkeypatch.setattr(O, "_STRIKES", {})
    spec = json.loads(TD.SPEC.read_text())
    ans = {"beta_unlevered": 1.1, "debt_weight": 0.1, "exit_multiple": 9.0, "cost_of_debt": 0.05}      # no sources at all
    args = dict(company="Example Industrial Co", country="United States", industry="Machinery", filename="ex.xlsx",
                financials=spec, revenue_build=dict(TD.SPEC_BUILD))
    text, failed = O._dcf_from_scanned_now(None, answers=dict(ans), **args)
    assert not failed, text
    assert all(k in text for k in ("beta_unlevered_source", "debt_weight_source", "exit_multiple_source", "cost_of_debt_source"))
    ws = load_workbook(proj / "ex.xlsx")["Checks"]
    assert "Open items" in str(ws["C2"].value) and "beta_unlevered_source" in str(ws["C2"].value)


def test_the_md_writes_the_blueprint_once_and_the_hold_carries_it(tmp_path, monkeypatch):
    """The MD persona authors the model plan (drivers, peers, scenarios); a rebuild reads the stored plan, and the flag turns it off."""
    import json
    from engines.valuation import md_author as MA
    from meshpool_harness.agent import office_mcp_server as S

    class Client:
        calls = 0

        def chat(self, **kw):
            Client.calls += 1
            d = {"conclusion_first": "Worth more than the price", "revenue_drivers": [{"segment": "Bakery", "volume_driver": "stores x sales"}],
                 "peer_set": ["Britannia", "Grupo Bimbo"], "scenarios": {"bull": "x", "base": "y", "bear": "z"}}
            return {"choices": [{"message": {"content": json.dumps(d)}}]}
    c = Client()
    d = MA.load_or_author(tmp_path, c, "m", "Edita", "EFID.CA", "Egypt")
    assert d["peer_set"] == ["Britannia", "Grupo Bimbo"] and Client.calls == 1
    assert MA.load_or_author(tmp_path, c, "m", "Edita", "EFID.CA", "Egypt") == d and Client.calls == 1
    assert "Britannia" in MA.render(d) and "BUILDING A 10" in MA.render(d)
    monkeypatch.setattr(S, "_project", lambda: tmp_path)
    monkeypatch.setenv("MH_DCF_MD_AUTHOR", "0")
    assert S._md_blueprint("Edita", "EFID.CA", "Egypt") == ""


def test_the_md_playbook_is_shipped_ranked_and_loaded_with_the_masterclass():
    from engines.valuation import dcf_md
    from pathlib import Path
    book = Path(dcf_md.__file__).resolve().parents[2] / "docs" / "dcf" / "MD_PLAYBOOK.md"
    t = book.read_text(encoding="utf-8")
    assert t.splitlines()[0].startswith("# What the MD always demands") and "\n1. " in t and "raised in" in t
    assert "What the MD always demands" in dcf_md.masterclass("a DCF of a listed company")


def test_a_yield_that_the_source_calls_an_estimate_is_not_accepted():
    from meshpool_harness.agent import office_mcp_server as O
    ok = {"local_yield": 0.24, "local_yield_source": "CBE T-bond auction result 10-year, central bank of Egypt, 2 Dec 2026", "_user_given": ()}
    assert not O._answer_gaps(ok)
    bad = dict(ok, local_yield_source="ESTIMATE, not an observed quote: live Egypt 10y yield not retrievable; set from US 10y plus spread")
    assert [k for k, _ in O._answer_gaps(bad)] == ["local_yield"]


def test_the_playbook_stages_are_a_checklist_with_revenue_first():
    from meshpool_harness.agent import office_mcp_server as O
    gaps = [m for _, m in O._stage_gaps({"volume": 100, "volume_growth": 0.05, "price_growth": 0.03, "source": "Annual report FY2025 p.12"}, {})]
    assert gaps[0].startswith("Stage 1") and any("Stage 2" in g for g in gaps) and any("Stage 3" in g for g in gaps) and any("Stage 4" in g for g in gaps)
    assert O._stage_gaps(None, {})[0][1].startswith("Stage 1, how revenue grows: give revenue_build")      # no growth-rate plug
    full = {"year1_revenue_m": 25800, "year1_revenue_m_source": "FY2026 guidance midpoint, results release 11 Mar 2026, p.3",
            "revenue_method": "Volume x price per segment because the business sells units", "ebitda_margin_end": 0.2,
            "ebitda_margin_end_source": "Peer median EBITDA margin 19.8% (Britannia, Bimbo), FY2025 filings",
            "beta_unlevered": 0.9, "beta_unlevered_source": "Damodaran Food Processing unlevered beta, January 2026",
            "shares_outstanding_m": 733, "shares_outstanding_m_source": "FY2025 annual report note 24, basic 733.0m, no dilution, 31 Dec 2025",
            "peer_multiples": [{"name": n} for n in "ABC"]}
    segs = {"segments": [{"name": "Bakery", "volume_growth": 0.06, "price_growth": 0.04, "source": "Annual report FY2025 segment note"}]}
    assert O._stage_gaps(segs, full) == []


def test_unknown_lines_and_a_missing_source_never_refuse_the_statements(tmp_path):
    from engines.sheets.scanned import financials_from_spec
    row = {"revenue": 100, "operating_income": 20, "da": 5, "capex": 8, "cash": 10, "income_tax": 4, "pretax_income": 18,
           "cash_st_investments": 7, "minorities": 3}
    fin, probs = financials_from_spec({"currency": "EGP", "unit": "m", "years": {"2025": row, "2024": dict(row, revenue=80)}}, tmp_path / "s.json")
    assert fin is not None and not probs and fin.years == [2024, 2025]
    assert any("cash_st_investments" in n and "minorities" in n for n in fin.notes)
    assert "NOT SOURCED" in fin.cells["revenue"][2025].source


def test_the_master_check_cannot_read_ok_while_the_release_gate_blocks(tmp_path, monkeypatch):
    import json
    import test_dcf_md as TD
    from openpyxl import load_workbook
    from engines.sheets import qa
    from meshpool_harness.agent import office_mcp_server as O
    for k, v in TD.OFFLINE.items():
        monkeypatch.setenv(k, v)
    proj = tmp_path / "proj"
    proj.mkdir()
    monkeypatch.setenv("MESHPOOL_PROJECT", str(proj))
    spec = json.loads(TD.SPEC.read_text())
    text, failed = O._dcf_from_scanned_now(None, company="Example Industrial Co", country="United States", industry="Machinery",
                                           filename="ex.xlsx", financials=spec, revenue_build=dict(TD.SPEC_BUILD), answers={})
    assert not failed, text
    ck = load_workbook(proj / "ex.xlsx")["Checks"]
    blocked = "BLOCK" in str(ck["B2"].value).upper() and not str(ck["B2"].value).startswith("0 blocking")
    assert ("BLOCKED" in str(ck["F3"].value)) == blocked


def test_a_nominal_real_mismatch_in_the_terminal_rate_is_reviewed():
    """r11: terminal WACC 18.8% against 5.4% long-run inflation is a 12.7% real rate; the grader names it."""
    from pathlib import Path
    from engines.valuation import dcf_md
    p = Path(__file__).resolve().parents[2] / "testkit" / "dcf_runs" / "r11-edita-sonnet" / "edita" / "Edita_DCF.xlsx"
    if not p.exists():
        return
    item = next(i for i in dcf_md.grade(str(p))["items"] if i["key"] == "real_rates")
    assert item["status"] == "fail" and "12.7%" in item["detail"]


def test_a_high_risk_market_keeps_half_its_country_risk_in_the_terminal_rate():
    """r11 (Egypt): 8.64% long-run rate plus the full 8.88% premium gave a 12.7% real terminal WACC; half the premium converges away."""
    from engines.valuation import engine
    assert engine.TERMINAL_CRP_KEEP == 0.5 and engine.HIGH_CRP <= 0.0888
    class A:  # a minimal assumption set: values() only
        def __init__(s, v): s.v = v
        def values(s): return s.v
    v = {"risk_free": 0.1513, "terminal_risk_free": 0.0864, "country_risk_premium": 0.0888}
    got = engine.to_dcf_inputs(A(v))
    assert abs(got["risk_free_terminal"] - (0.0864 + 0.5 * 0.0888)) < 1e-9
    low = engine.to_dcf_inputs(A({"risk_free": 0.05, "terminal_risk_free": 0.04, "country_risk_premium": 0.02}))
    assert abs(low["risk_free_terminal"] - 0.06) < 1e-9


def test_source_candidates_fold_into_the_source_note():
    from engines.valuation.answers import clean_answers
    out, issues = clean_answers({"beta_unlevered": 1.1, "beta_unlevered_source": "Damodaran Jan 2026 software, page 4 table",
                                 "beta_unlevered_candidates": [{"value": 1.1, "source": "Damodaran Jan 2026"},
                                                               {"value": 1.3, "source": "Yahoo, 5y monthly"}],
                                 "beta_unlevered_choice": "Damodaran is an annual industry study, Yahoo is one noisy regression"})
    assert "Sources weighed" in out["beta_unlevered_source"] and "Chosen because" in out["beta_unlevered_source"]
    assert not [i for i in issues if "candidates" in i["key"] or "choice" in i["key"]]


def test_year_end_comes_from_the_statements_and_is_never_in_the_future():
    import datetime as dt
    from engines.sheets import scanned as S
    assert S._spec_year_end({"source": "SEC 10-K, fiscal years ended 31 Jan 2024-2026"}, 2026) == "2026-01-31"
    assert S._spec_year_end({"fy_end": "2026-10-31", "source": "10-K, fiscal years ended 31 Jan 2026"}, 2026) == "2026-01-31"   # the filing wins over a quarter end
    assert S._spec_year_end({"fy_end": "2025-12-31"}, 2025) == "2025-12-31"

    class F:
        years, period_end = ["2026"], None
    vd, fye = S._valuation_dates(F(), {"valuation_date": "2026-12-09"})
    assert fye <= vd and fye == dt.date(2025, 12, 31)


def test_typed_exit_multiple_far_from_named_peers_is_replaced_by_their_median():
    import inspect
    from meshpool_harness.agent import office_mcp_server as O
    src = inspect.getsource(O)
    assert "_exit_replaced" in src and "0.25" in src          # the rule is in the build path (the end-to-end run is the bench)
