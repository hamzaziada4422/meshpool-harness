"""0.0.34: the owner's review of the Edita DCF (Model 2 against their own model). Each test pins one item of it."""
from __future__ import annotations

from types import SimpleNamespace as NS

import openpyxl
import pytest

from engines.sheets import builder as B
from engines.sheets import multiples as MU
from engines.sheets import scanned as SN
from engines.sheets import schedules as SCH
from engines.valuation import corporate_events as CE
from engines.valuation import engine as EN
from meshpool_harness.core import endpoint as EP


# ---- the vision reader on Claude 5 models (every scanned page failed with HTTP 400) ---------------------------------
@pytest.mark.parametrize("model,fixed", [("claude-sonnet-5-5", True), ("claude-opus-5-5", True), ("claude-fable-5-2", True),
                                         ("claude-haiku-5-5", True), ("claude-sonnet-4-5", False), ("gpt-4o", False),
                                         ("deepseek-v4.1-flash", False), ("", False)])
def test_fixed_sampling_models(model, fixed):
    assert EP.fixed_sampling_model(model) is fixed


def test_adapt_drops_temperature_for_claude5_only():
    b = EP.adapt("generic", {"model": "claude-sonnet-5-5", "temperature": 0, "top_p": 1, "max_tokens": 10})
    assert "temperature" not in b and "top_p" not in b and b["max_tokens"] == 10
    b = EP.adapt("generic", {"model": "gpt-4o", "temperature": 0})
    assert b["temperature"] == 0


# ---- the risk-free rate: the local yield as published, no country premium on top ------------------------------------
class _Aset:
    def __init__(self, vals, items):
        self._v, self._i = vals, items

    def values(self):
        return dict(self._v)

    def get(self, k):
        return self._i.get(k)


def _edita_aset(method="local_bond_less_default_spread"):
    ev = [NS(value=0.18362), NS(value=0.24732), NS(value=0.0637)]
    rf = NS(method=method, value=0.18362, evidence=ev)
    crp = NS(value=0.0971)
    crp_t = NS(value=0.0866)
    vals = {"risk_free": 0.18362, "terminal_risk_free": 0.0851, "country_risk_premium": 0.0971,
            "terminal_country_risk_premium": 0.0866}
    return _Aset(vals, {"risk_free": rf, "country_risk_premium": crp, "terminal_country_risk_premium": crp_t})


def test_local_policy_uses_the_published_yield(monkeypatch):
    monkeypatch.delenv("MH_RF_POLICY", raising=False)
    out = EN.to_dcf_inputs(_edita_aset())
    assert out["risk_free"] == pytest.approx(0.24732)          # not 18.4% + 9.7% = 28.1%
    assert out["risk_free_terminal"] <= out["risk_free"]
    assert "crp_fade" not in out and "ds_fade" not in out


def test_wacc_band_stands_on_the_same_rate_as_the_wacc(monkeypatch):
    # the band added no country premium under the local policy but still took the default spread off the yield, so
    # an Edita WACC on 24.7% was tested against a band built on 18.4% and every EGX build read REVIEW
    monkeypatch.delenv("MH_RF_POLICY", raising=False)
    a = _edita_aset()
    a._i["risk_free"].at = lambda i: 0.18362
    rf, note = SN.rf_observed(a, "Today's local government bond yield")
    assert rf == pytest.approx(EN.to_dcf_inputs(a)["risk_free"]) == pytest.approx(0.24732)
    assert "as published" in note
    monkeypatch.setenv("MH_RF_POLICY", "damodaran")
    rf, note = SN.rf_observed(a, "Today's local government bond yield")
    assert rf == pytest.approx(0.18362) and "default spread" in note


def test_damodaran_policy_keeps_the_old_build(monkeypatch):
    monkeypatch.setenv("MH_RF_POLICY", "damodaran")
    out = EN.to_dcf_inputs(_edita_aset())
    assert out["risk_free"] == pytest.approx(0.18362 + 0.0971)


def test_dollar_rate_still_carries_the_premium(monkeypatch):
    monkeypatch.delenv("MH_RF_POLICY", raising=False)
    a = _edita_aset("us_treasury_10y")
    assert EN.to_dcf_inputs(a)["risk_free"] == pytest.approx(0.18362 + 0.0971)
    assert SN.kd_basis(a, "Egypt") != (0.0, 0.0)


def test_kd_floor_base_is_the_yield_itself(monkeypatch):
    monkeypatch.delenv("MH_RF_POLICY", raising=False)
    assert SN.kd_basis(_edita_aset(), "Egypt") == (0.0, 0.0)


def test_typed_local_yield_is_used_as_given(monkeypatch):
    monkeypatch.delenv("MH_RF_POLICY", raising=False)
    assert SN._rf_from_answer({"local_yield": 21}, "Egypt", "EGP")["risk_free"] == pytest.approx(0.21)


# ---- peers: shifted columns, outliers and unnamed precedents are left out, with the reason --------------------------
def test_peer_rows_are_checked():
    rows = [{"name": "Peer A", "ev_ebitda": 8.0, "ev_revenue": 1.2, "source": "S&P Capital IQ, 2026-12-10"},
            {"name": "Peer B", "ev_ebitda": 9.0, "ev_revenue": 9.5, "source": "Exchange filing, 2026-11-30"},
            {"name": "Peer C", "ev_ebitda": 26.0, "ev_revenue": 3.0, "source": "Annual report 2025"},
            {"name": "Peer D", "ev_ebitda": 7.5, "source": "Annual report 2025"},
            {"name": "Indicative regional deal", "ev_ebitda": 10.0, "source": "indicative"},
            {"name": "Peer E", "ev_ebitda": 8.5, "source": "a website"}]
    keep, why = MU.clean_rows(rows)
    names = [r["name"] for r in keep]
    assert names == ["Peer A", "Peer B", "Peer D"]
    assert "ev_revenue" not in keep[1]                      # 9.5x revenue over 9.0x EBITDA: a shifted column
    joined = " ".join(why)
    assert "Peer C" in joined and "Indicative" in joined and "Peer E" in joined


def test_multiples_use_the_share_count():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Inputs"
    for i, (n, v) in enumerate((("revenue_base", 20915), ("ebitda_margin_hist", 0.2), ("dcf_ev", 50000),
                                ("dcf_equity", 45000), ("dcf_per_share", 28.0), ("diluted_shares", 2083.5)), 1):
        ws.cell(row=i, column=2, value=v)
        B.define_name(wb, n, f"'Inputs'!$B${i}")
    rows = [{"name": f"Peer {c}", "ev_ebitda": 8 + i, "source": "Annual report 2025"} for i, c in enumerate("ABC")]
    assert MU.write_multiples_tabs(wb, {"peer_multiples": rows})["multiples"]
    m = wb["Multiples"]
    cells = [(m.cell(row=r, column=1).value, m.cell(row=r, column=2).value) for r in range(1, m.max_row + 1)]
    assert ("Shares (m): the model's diluted share count", "=diluted_shares") in cells


# ---- Iraq: control is over half, so a subsidiary, not an associate --------------------------------------------------
def test_majority_stake_is_a_subsidiary():
    ev, why = CE.clean([{"type": "associate", "date": "2025-09-01", "entity": "Iraqi snacks maker", "stake_after": 0.51,
                         "source": "Company press release, 1 Sep 2025"}])
    assert ev[0]["type"] == "subsidiary" and "control" in ev[0]["note"]
    ev, _ = CE.clean([{"type": "associate", "date": "2025-09-01", "entity": "X", "stake_after": 0.49,
                       "source": "Company press release, 1 Sep 2025"}])
    assert ev[0]["type"] == "associate"


# ---- history from several audited reports, the agent's figures only where the statements are silent ----------------
def _fin(path, years, data, scale=1.0):
    cells = {k: {y: SN.FCell(k, y, v, "agree", f"scanned p.{i + 1}", page=i + 1, label=k)
                 for i, (y, v) in enumerate(row.items())} for k, row in data.items()}
    return SN.Financials(path=path, years=years, cells=cells, scale=scale, currency="EGP")


def test_merge_newest_wins_and_older_years_are_added():
    new = _fin("FY2025.pdf", [2024, 2025], {"revenue": {2024: 16146.5, 2025: 20915.1}})
    old = _fin("FY2023.pdf", [2022, 2023], {"revenue": {2022: 7671.1, 2023: 12126.0}, "da": {2023: 284.4}})
    oldest = _fin("FY2021.pdf", [2020, 2021], {"revenue": {2020: 4000.0, 2021: 5251.2}})
    m = SN.merge_financials(new, [old, oldest])
    assert m.years == [2020, 2021, 2022, 2023, 2024, 2025]
    assert m.value("revenue", 2021) == 5251.2 and m.value("revenue", 2025) == 20915.1
    assert "FY2023.pdf" in m.cell("da", 2023).source


def test_merge_puts_amounts_on_one_unit():
    new = _fin("a.pdf", [2025], {"revenue": {2025: 20915.1}}, scale=1e6)
    old = _fin("b.pdf", [2023], {"revenue": {2023: 12126000.0}}, scale=1e3)
    assert SN.merge_financials(new, [old]).value("revenue", 2023) == pytest.approx(12126.0)


def test_spec_fills_only_missing_lines():
    aud = _fin("FY2025.pdf", [2024, 2025], {"revenue": {2024: 16146.5, 2025: 20915.1}})
    spec = _fin("spec.json", [2024, 2025, 2026], {"revenue": {2024: 1.0, 2025: 2.0, 2026: 25800.0},
                                                    "payables": {2025: 2900.0}})
    filled = SN.fill_from_spec(aud, spec)
    assert filled == [("payables", 2025)]
    assert aud.value("revenue", 2025) == 20915.1 and aud.cell("payables", 2025).source == "researched by the agent"
    assert 2026 not in aud.years


# ---- FY2026E anchored on the nine months reported --------------------------------------------------------------------
def test_ytd_anchor_keeps_the_year_to_date_growth():
    fin = _fin("FY2025.pdf", [2025], {"revenue": {2025: 20915.1e6}})
    yt = SN.ytd_anchor(fin, {"ytd_revenue_m": 19550, "ytd_revenue_prior_m": 14744, "ytd_months": 9,
                             "ytd_source": "9M 2026 earnings release, 12 Nov 2026"}, 2025)
    assert yt["year"] == 2026
    assert yt["anchor"] == pytest.approx(19550 + (20915.1 - 14744) * 19550 / 14744)
    assert yt["g"] > 0.30                                   # not 25,800 (Q4 up 1%)


def test_ytd_anchor_refuses_a_quarter_for_nine_months():
    fin = _fin("FY2025.pdf", [2025], {"revenue": {2025: 20915.1e6}})
    assert SN.ytd_anchor(fin, {"ytd_revenue_m": 7000, "ytd_revenue_prior_m": 5200, "ytd_months": 9}, 2025) is None


# ---- schedules: fixed assets, debt, working capital, cost structure --------------------------------------------------
def _book():
    wb = openpyxl.Workbook()
    hs = wb.active
    hs.title = "Historicals"
    data = {"revenue": (16146.5, 20915.1), "cogs": (-11240.2, -13829.2), "sga": (-1086.7, -1494.0),
            "operating_income": (2500.0, 3700.0), "da": (350.8, 442.2), "capex": (-1238.6, -1020.2),
            "ppe": (4491.1, 5473.0), "receivables": (847.0, 1280.3), "inventory": (3034.0, 2315.1),
            "payables": (1744.0, 2728.4), "short_debt": (1185.0, 1587.9), "long_debt": (2301.4, 2904.6),
            "lease_liab": (236.8, 527.4), "cash": (518.3, 716.8), "interest_expense": (-402.6, -602.9),
            "ebitda": (2850.8, 4142.2)}
    r = 1
    for k, (a, b) in data.items():
        hs.cell(row=r, column=1, value=k)
        hs.cell(row=r, column=2, value=a)
        hs.cell(row=r, column=3, value=b)
        B.define_name(wb, f"h_{k}_2024", f"'Historicals'!$B${r}")
        B.define_name(wb, f"h_{k}_2025", f"'Historicals'!$C${r}")
        r += 1
    hs.cell(row=r, column=2, value=1)
    B.define_name(wb, "h_to_m", f"'Historicals'!$B${r}")
    B.define_name(wb, "revenue_base", "'Historicals'!$C$1")
    d = wb.create_sheet("DCF")
    for row, lab in ((9, "Revenue (EGP m)"), (11, "EBITDA margin (%)"), (12, "EBITDA (EGP m)"),
                     (13, "Depreciation and amortisation (EGP m, negative)"), (17, "Capex (EGP m, negative)"),
                     (18, "Investment in working capital (EGP m, negative)")):
        d.cell(row=row, column=1, value=lab)
        for c in range(2, 7):
            d.cell(row=row, column=c, value=-1.0)
    fin = _fin("FY2025.pdf", [2024, 2025], {"revenue": {2024: 1, 2025: 1}})
    return wb, fin


def test_no_three_statements_without_receivables_in_the_last_year():
    """Working capital needs receivables at the last year end: without them the history's other net assets are blank
    and the forecast balance sheet cannot tie, so the tab is left out rather than shipped untied."""
    def book(receivables):
        wb, fin = _book()
        hs = wb["Historicals"]
        for k, v in (("total_equity", 5900.0), ("net_income", 2400.0)):
            r = hs.max_row + 1
            hs.cell(row=r, column=3, value=v)
            B.define_name(wb, f"h_{k}_2025", f"'Historicals'!$C${r}")
        if not receivables:
            del wb.defined_names["h_receivables_2025"]
        return wb, SCH.add_schedules(wb, fin, 5)
    assert "Three statements" in book(True)[1]
    wb, got = book(False)
    assert "Three statements" not in got and "Three statements" not in wb.sheetnames


def test_schedules_are_written_and_linked():
    wb, fin = _book()
    got = SCH.add_schedules(wb, fin, 5)
    assert got == ["Fixed assets", "Debt schedule", "Working capital", "Cost structure"]
    fa = wb["Fixed assets"]
    formulas = [str(fa.cell(row=r, column=c).value) for r in range(1, fa.max_row + 1) for c in range(1, 9)]
    assert any("h_ppe_2025" in f for f in formulas)
    assert any("'DCF'!B17" in f for f in formulas) and any("'DCF'!B13" in f for f in formulas)
    labels = [fa.cell(row=r, column=1).value for r in range(1, fa.max_row + 1)]
    assert "Closing PPE" in labels and "D&A / opening PPE (%)" in labels


def test_schedules_need_the_dcf_tab():
    wb, fin = _book()
    wb.remove(wb["DCF"])
    assert SCH.add_schedules(wb, fin, 5) == []


def test_notes_are_spread_as_printed():
    wb, fin = _book()
    cell = lambda v, st="agree": NS(pick=v, status=st)  # noqa: E731
    fin.pages = [NS(index=40, kind="notes", title="Cost of sales", units="EGP", columns=["2025", "2024"],
                    rows=[NS(label="Raw materials", cells=[cell("9,100,000"), cell("7,400,000")]),
                          NS(label="Depreciation", cells=[cell("300,000", "unsure"), cell("250,000")])]),
                 NS(index=8, kind="bs", title="Balance sheet", units="", columns=[], rows=[NS(label="x", cells=[])])]
    assert SCH.add_notes(wb, fin) == "Notes"
    ws = wb["Notes"]
    vals = [ws.cell(row=r, column=c).value for r in range(1, ws.max_row + 1) for c in range(1, 4)]
    assert "Raw materials" in vals and 9100000 in vals
    assert any(isinstance(v, str) and "page 41" in v and "Cost of sales" in v for v in vals)


# ---- what a company makes decides its industry row, not the spelling of its description ----------------------------
@pytest.mark.parametrize("text", ["Packaged snack food: cakes, rusks, wafers", "Confectionery and bakery",
                                  "packaged food", "Dairy products maker"])
def test_food_makers_map_to_food_processing(text):
    from engines.valuation import fetchers as F
    assert F.industry_row(text)[0] == "Food Processing" and F.industry_matched(text)


def test_cost_of_debt_on_the_local_yield(monkeypatch):
    from engines.valuation import derive as D
    monkeypatch.delenv("MH_RF_POLICY", raising=False)
    rf = NS(method="local_bond_less_default_spread", evidence=[NS(value=0.18), NS(value=0.2473), NS(value=0.064)])
    assert D._local_yield(rf) == pytest.approx(0.2473)
    monkeypatch.setenv("MH_RF_POLICY", "damodaran")
    assert D._local_yield(rf) is None
    monkeypatch.delenv("MH_RF_POLICY")
    assert D._local_yield(NS(method="us_treasury_10y", evidence=[])) is None


def test_ytd_answers_are_read():
    from engines.valuation import answers as AN
    out, issues = AN.clean_answers({"ytd_revenue_m": 19550, "ytd_revenue_prior_m": 14741, "ytd_months": 9,
                            "ytd_source": "9M results, Nov 2026", "staff_obligations_m": 114})
    assert out["ytd_revenue_m"] == 19550 and out["ytd_months"] == 9 and out["staff_obligations_m"] == 114


def test_cash_flow_cash_net_of_overdraft_ties():
    fin = _fin("FY2025.pdf", [2024, 2025], {"cash": {2024: 518.3, 2025: 716.8}, "cash_end": {2024: -290.1, 2025: -54.6}})
    wb = openpyxl.Workbook()
    sp = wb.active
    sp.title = "Spread"
    sp.append(["Cash and cash equivalents", "Cash", 518.3, 716.8])
    sp.append(["Bank overdraft", "Short-term borrowings", 808.4, 771.4])
    got = SN._overdraft_item(fin, sp, {2024: "C", 2025: "D"}, [2024, 2025], lambda v: 0.05, "Spread")
    assert got and "overdraft" in got[0][0] and got[0][1][2025] == "=-ABS('Spread'!D2)"
    sp["D2"] = 700.0
    assert SN._overdraft_item(fin, sp, {2024: "C", 2025: "D"}, [2024, 2025], lambda v: 0.05, "Spread") is None


def test_a_results_release_is_not_an_annual_report():
    from meshpool_harness.agent import office_mcp_server as S
    rel = _fin("Edita-3Q2026-Earnings-Release.pdf", [2025, 2026], {"revenue": {2025: 5493.4, 2026: 7299.5},
                                                                    "total_assets": {2026: 1.0}, "cash_end": {2026: 1.0}})
    assert not S._annual_report(rel)
    ann = _fin("FY2026 audited.pdf", [2025, 2026], {"revenue": {2026: 1.0}, "total_assets": {2026: 1.0},
                                                    "cash_end": {2026: 1.0}})
    ann.pages = [NS(title="Consolidated statement of cash flows", columns=["2026", "2025"])]
    assert S._annual_report(ann)


def test_ytd_anchor_refuses_an_impossible_year():
    fin = _fin("Q3.pdf", [2026], {"revenue": {2026: 7299.5e6}})
    assert SN.ytd_anchor(fin, {"ytd_revenue_m": 19550, "ytd_revenue_prior_m": 7000, "ytd_months": 9}, 2026) is None


def test_merged_years_keep_their_own_values_on_historicals():
    new = _fin("FY2025.pdf", [2024, 2025], {"revenue": {2024: 16146.5, 2025: 20915.1}})
    old = _fin("FY2021.pdf", [2020, 2021], {"revenue": {2020: 4021.1, 2021: 5251.2}})   # same page, same label
    m = SN.merge_financials(new, [old])
    wb = openpyxl.Workbook()
    sp = wb.active
    sp.title = "Spread"
    spread = SN.write_spread(sp, m, 3)
    hs = wb.create_sheet("Historicals")
    hist = SN.write_historicals(hs, m, 3, spread)
    r = hist["rows"]["revenue"]
    vals = [hs[f"{hist['cols'][y]}{r}"].value for y in (2020, 2021)]
    assert vals == [4021.1, 5251.2]


def test_a_cairo_price_when_yahoo_is_stale(monkeypatch):
    from engines.sheets import market_check as MC
    page = ('<div class="text-4xl font-bold transition-colors">21.30</div> ... At close: Dec 10, 2026 ...')

    def fetch(url):
        if "stockanalysis.com/quote/egx/EXMP/" in url:
            return page
        raise ValueError("HTTP Error 429")
    monkeypatch.setattr(MC, "_fresh", lambda t, when: None)
    got = MC.lookup_price("EXMP.CA", fetch=fetch)
    assert got["price"] == 21.30 and got["currency"] == "EGP" and got["date"] == "2026-12-10"


def test_one_year_off_does_not_fail_every_cash_check():
    fin = _fin("FY2025.pdf", [2024, 2025], {
        "cash": {2024: 500.0, 2025: 700.0}, "cash_end": {2024: 100.0, 2025: -60.0},
        "overdraft": {2024: 300.0, 2025: 760.0},           # FY2025 ties (700 - 760), FY2024 does not
        "revenue": {2024: 1000.0, 2025: 1200.0}, "total_assets": {2024: 2000.0, 2025: 2400.0},
        "total_liab_equity": {2024: 2000.0, 2025: 2400.0}})
    wb = openpyxl.Workbook()
    sp = wb.active
    sp.title = "Spread"
    spread = SN.write_spread(sp, fin, 3)
    hist = SN.write_historicals(wb.create_sheet("Historicals"), fin, 3, spread)
    assert hist["cash_tie"] is False and hist["cash_ok"] == {2025}


def test_treasury_bills_and_money_market_funds_add_up():
    from meshpool_harness import scanread as SR
    rows = [("Treasury bills", "3,445.4", "805.9"), ("Financial Assets measured at fair value through p&L", "579.0", "-"),
            ("Cash and bank balances", "716.8", "518.3")]
    page = SR.PageData(index=2, kind="bs", title="Statement of financial position", units="EGP millions",
                       columns=["31 December 2025", "31 December 2024"], method="vision")
    page.rows = [SR.RowData(a, [SR.Cell({"vision": b}, b, "single"), SR.Cell({"vision": c}, c, "single")])
                 for a, b, c in rows]
    fin = SN.financials_from_pages("x.pdf", [page])
    assert fin.value("fin_investments", 2025) == pytest.approx(4024.4, rel=1e-6)


def test_operating_profit_derived_when_the_statement_prints_none():
    from meshpool_harness import scanread as SR
    rows = [("Revenue", "1,000", "800"), ("Cost of sales", "(600)", "(500)"), ("GROSS PROFIT", "400", "300"),
            ("Distribution cost", "(100)", "(80)"), ("Administrative expenses", "(50)", "(40)"),
            ("Other income", "10", "-"), ("Finance income", "20", "15"), ("Finance cost", "(30)", "(25)"),
            ("PROFIT BEFORE INCOME TAX", "250", "170")]
    page = SR.PageData(index=7, kind="pl", title="Consolidated statement of profit or loss", units="EGP",
                       columns=["2023 EGP", "2022 EGP"], method="vision")
    page.rows = [SR.RowData(a, [SR.Cell({"vision": b}, b, "single"), SR.Cell({"vision": c}, c, "single")])
                 for a, b, c in rows]
    fin = SN.financials_from_pages("x.pdf", [page])
    assert fin.value("operating_income", 2023) == 260 and fin.value("operating_income", 2022) == 180


def test_cash_flow_note_as_second_table_on_a_notes_page():
    from meshpool_harness import scanread as SR
    page = SR.PageData(index=60, kind="notes", title="Notes to the consolidated financial statements (continued)",
                       units="EGP", columns=["Cash", "Borrowings", "Total"], method="vision")
    blank = lambda: SR.Cell({}, "", "blank")  # noqa: E731
    one = lambda a, b: [SR.Cell({"vision": a}, a, "single"), SR.Cell({"vision": b}, b, "single"), blank()]  # noqa: E731
    page.rows = [SR.RowData("Net debt as at December 31, 2021", one("(241)", "(197)")),
                 SR.RowData("B. Cash generated from operations", [blank(), blank(), blank()]),
                 SR.RowData("[Second table columns: Notes | 2021 | Restated 2020]", [blank(), blank(), blank()]),
                 SR.RowData("Profit for the year before income tax", one("634", "413")),
                 SR.RowData("Depreciation and amortization", one("193", "194"))]
    fin = SN.financials_from_pages("x.pdf", [page])
    assert fin.value("da", 2021) == 193 and fin.value("da", 2020) == 194


def test_debt_weight_uses_the_companys_own_market_leverage():
    from types import SimpleNamespace
    from engines.valuation.records import Assumption
    from engines.sheets import market_check as MC
    vals = {"short_debt": 1_500e6, "long_debt": 3_000e6, "lease_liab": 500e6}
    fin = SimpleNamespace(years=[2025], scale=1.0, currency="EGP", value=lambda k, y: vals.get(k))
    mi = MC.MarketInputs(price=20.0, shares_m=2_000.0, currency="EGP")
    a = Assumption("debt_weight", 0.275, "pct", "convention", "Industry average.", [])
    aset = {"debt_weight": a}
    SN._market_debt_weight(aset, fin, mi)
    assert a.value == pytest.approx(5_000 / 45_000, rel=1e-5) and a.low == a.value < a.high == 0.275
    b = Assumption("debt_weight", 0.30, "pct", "convention", "Given.", [])
    SN._market_debt_weight({"debt_weight": b}, fin, mi, {"debt_weight": 0.30})
    assert b.value == 0.30


def test_combined_receivables_line_is_named_as_printed():
    wb, fin = _book()
    lab = NS(label="Trade and other receivables")
    fin.cell = lambda k, y: lab if k == "receivables" else None
    SCH.add_schedules(wb, fin, 5)
    ws = wb["Working capital"]
    labels = [ws.cell(row=r, column=1).value for r in range(1, ws.max_row + 1)]
    assert "Trade and other receivables (as printed)" in labels and "Trade payables" in labels


@pytest.mark.parametrize("min_cash,inventory,light", [(None, True, False), (1e6, True, False), (None, False, False),
                                                       (None, False, True)])
def test_three_statements_tie_after_a_recalc(tmp_path, min_cash, inventory, light):
    """inventory=False: a software or service company with no inventory line (0.0.34 Autodesk run: the history's
    working capital and other net assets were left blank and the forecast balance sheet was 3,158 m out).
    light=True: D&A mostly amortisation of intangibles, far above PPE and capex (the same run: PPE of 121 m went
    below zero in the first forecast year)."""
    from engines.sheets import qa
    wb, fin = _book()
    if not inventory:
        for y in (2024, 2025):
            del wb.defined_names[f"h_inventory_{y}"]
    if light:
        hs = wb["Historicals"]
        for r in range(1, hs.max_row + 1):
            k = hs.cell(row=r, column=1).value
            if k in ("ppe", "capex", "da"):
                hs.cell(row=r, column=2).value, hs.cell(row=r, column=3).value = \
                    {"ppe": (117.0, 121.0), "capex": (-40.0, -43.0), "da": (180.0, 195.0)}[k]
    hs = wb["Historicals"]
    extra = {"total_equity": (4000.0, 5900.0), "net_income": (1400.0, 2400.0), "pretax_income": (1950.0, 3400.0),
             "income_tax": (-550.0, -1000.0), "dividends": (-600.0, -700.0), "finance_income": (170.0, 575.0),
             "share_capital": (140.0, 280.0), "reserves": (70.0, 140.0), "retained_earnings": (3700.0, 5300.0),
             "nci": (100.0, 300.0)}
    r = hs.max_row + 1
    for k, (a, b) in extra.items():
        hs.cell(row=r, column=1, value=k)
        hs.cell(row=r, column=2, value=a)
        hs.cell(row=r, column=3, value=b)
        B.define_name(wb, f"h_{k}_2024", f"'Historicals'!$B${r}")
        B.define_name(wb, f"h_{k}_2025", f"'Historicals'!$C${r}")
        r += 1
    d = wb["DCF"]
    for row, lab in ((14, "EBIT (EGP m)"), (15, "Tax on EBIT (EGP m, negative; none on losses)")):
        d.cell(row=row, column=1, value=lab)
    for j, c in enumerate("BCDEF"):
        rev = 25000.0 * 1.1 ** j
        da, cx = (0.008, 0.002) if light else (0.06, 0.08)
        for row, v in ((9, rev), (12, rev * 0.2), (13, -rev * da), (17, -rev * cx), (18, -100.0)):
            d[f"{c}{row}"] = v
    for k, v in (("cost_of_debt", 0.2), ("risk_free", 0.18), ("tax_rate", 0.225), ("non_op_investments", 4000.0)):
        d[f"H{1 + len(wb.defined_names)}"] = v
        B.define_name(wb, k, f"'DCF'!$H${len(wb.defined_names)}")
    assert "Three statements" in SCH.add_schedules(wb, fin, 5)
    if min_cash:                                       # a cash floor far above the cash: the revolving line must draw
        ds = wb["Debt schedule"]
        r_min = SCH._row_of(ds, "Minimum cash the forecast keeps")
        for cell in ds[r_min][1:]:
            if isinstance(cell.value, (int, float)):
                cell.value = min_cash
    src = tmp_path / "m.xlsx"
    wb.save(src)
    try:
        out = qa.recalc(str(src), str(tmp_path / "out"))
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"no LibreOffice here: {e}")
    ws = openpyxl.load_workbook(out, data_only=True)["Three statements"]
    ppe = next(r for r in range(1, ws.max_row + 1) if ws.cell(row=r, column=1).value == "Property, plant and equipment")
    assert all(ws.cell(row=ppe, column=c).value >= 0 for c in range(4, 9)), [ws.cell(row=ppe, column=c).value
                                                                            for c in range(2, 9)]
    fa = openpyxl.load_workbook(out, data_only=True)["Fixed assets"]
    fr = next(r for r in range(1, fa.max_row + 1) if str(fa.cell(row=r, column=1).value).startswith("Check: closing"))
    assert [fa.cell(row=fr, column=c).value for c in range(4, 9)] == [1] * 5
    row = next(r for r in range(1, ws.max_row + 1) if str(ws.cell(row=r, column=1).value).startswith("Check: net assets"))
    vals = [ws.cell(row=row, column=c).value for c in range(2, 9)]
    assert all(v is not None and abs(float(v)) < 1e-6 for v in vals), vals
    eq = openpyxl.load_workbook(out, data_only=True)["Equity and dividends"]
    er = next(r for r in range(1, eq.max_row + 1) if str(eq.cell(row=r, column=1).value).startswith("Check: total equity"))
    ev = [eq.cell(row=er, column=c).value for c in range(4, 9)]
    assert all(v is not None and abs(float(v)) < 1e-6 for v in ev), ev   # equity ties to the Three statements
    rcf = next(r for r in range(1, ws.max_row + 1) if str(ws.cell(row=r, column=1).value).startswith("of which the rev"))
    cash = next(r for r in range(1, ws.max_row + 1) if ws.cell(row=r, column=1).value == "Cash")
    drawn = [float(ws.cell(row=rcf, column=c).value or 0) for c in range(2, ws.max_column)
             if isinstance(ws.cell(row=rcf, column=c).value, (int, float))]
    if min_cash:
        assert drawn and drawn[0] > 0, drawn                  # drawn to hold the floor
        last = [ws.cell(row=cash, column=c).value for c in range(2, ws.max_column)]
        assert any(isinstance(v, (int, float)) and abs(v - min_cash) < 1e-3 for v in last), last
    else:
        assert not any(drawn), drawn
