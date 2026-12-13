"""Quality faults of the real-model EGX rerun of 11 Dec 2026 (Oriental Weavers, CI Capital):

1. the pre-tax cost of debt sat under the risk-free rate (18.0% against 22.1%, 17.5% against 25.8%), and the reviewer
   quoted a second risk-free rate (16.1%, without the country risk premium);
2. Oriental Weavers was valued from its 2023 annual report while FY2024 and FY2025 were out in its results releases;
3. CI Capital, a lender, had no book equity in the statements and stayed on an indicative FCFF;
4. the answer "capex_pct_revenue" was dropped;
5. a lender was asked for its industry, with a furniture example;
6. 48 well-read numbers on two pages of the Oriental Weavers report were yellow.

Stubs and fixtures only: no model, no network."""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

import pytest

from engines.sheets import scanned as SN

FIX = Path(__file__).parent / "fixtures"
SPEC = FIX / "dcf_spec_example.json"
RELEASE = FIX / "egx" / "orwe_4q2025_release_p3_p5.pdf"
YAHOO = FIX / "egx" / "cich_yahoo_equity.json"
CI = "Diversified financial services (investment banking + non-bank lending)"
OFFLINE = {"MH_NO_INTERNET": "1", "MH_VALUATION_LIVE": "0", "MH_VALUATION_ANALYST": "0",
           "MH_VALUATION_AUTOPILOT": "0", "MH_VALUATION_REVIEW": "0", "MH_VALUATION_GUIDANCE": "0",
           "MH_VALUATION_TARGETS": "0"}


@pytest.fixture
def offline(monkeypatch):
    for k, v in OFFLINE.items():
        monkeypatch.setenv(k, v)


def _fin(tmp_path, drop=()):
    fin, _ = SN.financials_from_spec(json.loads(SPEC.read_text()), tmp_path / "s.json")
    for k in drop:
        fin.cells.pop(k, None)
    return fin


# ------------------------------------------------------------------------------------- 1. cost of debt and one rf
def test_a_cost_of_debt_under_the_risk_free_rate_is_floored_researched_or_sourced_by_the_agent():
    for given in ({"cost_of_debt": 0.175, "_why": {"cost_of_debt": "Researched by the agent, sourced: x"}}, {}):
        A, srcs = {"risk_free": 0.2584, "cost_of_debt": 0.175, "terminal_growth": 0.05}, {}
        SN._rates_consistent(A, srcs, given, None)
        assert A["cost_of_debt"] == pytest.approx(0.2584 + 0.015)
        assert A["_kd_floor_note"].startswith("Floored at 27.3%") and "1.5% default spread" in A["_kd_floor_note"]
        assert ("given" if given else "researched") in A["_kd_floor_note"]
    A = {"risk_free": 0.2584, "cost_of_debt": 0.175}             # the user's own figure stands, said
    SN._rates_consistent(A, {}, {"cost_of_debt": 0.175}, None)
    assert A["cost_of_debt"] == 0.175 and "kept because you gave it" in A["_kd_floor_note"]
    A = {"risk_free": 0.2584, "cost_of_debt": 0.30}
    SN._rates_consistent(A, {}, {"cost_of_debt": 0.30}, None)
    assert A["cost_of_debt"] == 0.30 and "_kd_floor_note" not in A          # a rate above the floor stays


def test_the_spread_is_the_synthetic_rating_of_the_interest_coverage(tmp_path):
    fin = _fin(tmp_path)                                       # EBIT 7,426 over finance costs 3,110: 2.4x
    lo, how = SN.kd_floor(fin, 0.04)
    assert "synthetic rating" in how and "2.4x" in how and "FY2025" in how
    assert 0.04 + 0.005 < lo < 0.04 + 0.06
    fin.cells.pop("interest_expense")
    lo, how = SN.kd_floor(fin, 0.04)
    assert lo == pytest.approx(0.055) and "stated 1.5% default spread" in how


def test_the_floor_is_said_on_inputs(tmp_path, offline):
    from openpyxl import load_workbook
    res = SN.build_dcf(_fin(tmp_path), tmp_path / "dcf.xlsx", company="Example Industrial Co",
                       assumptions={"cost_of_debt": 0.01, "_why": {"cost_of_debt": "Researched by the agent, sourced: x"}},
                       market={"country": "United States", "industry": "Machinery"})
    ws = load_workbook(res["path"])["Inputs"]
    row = next(r for r in ws.iter_rows(values_only=True) if r and r[0] == "Pre-tax cost of debt")
    text = " ".join(str(x) for x in row if x is not None)
    assert "floored" in text and "Floored at" in text and "was under the risk-free rate" in text
    assert row[1] > 0.01


def test_the_reviewer_is_given_the_workbooks_one_risk_free_rate():
    from engines.valuation import review as RV
    from engines.valuation.records import Assumption, AssumptionSet, CompanyProfile, Confidence, Status
    aset = AssumptionSet(company=CompanyProfile(name="CI Capital", country="Egypt", currency="EGP"))
    for k, v in (("risk_free", 0.1613), ("country_risk_premium", 0.0971)):
        aset.assumptions[k] = Assumption(key=k, value=v, unit="pct", method="convention", reason="r",
                                         confidence=Confidence.HIGH, status=Status.PROPOSED)
    text, _ = RV.material(aset)
    assert "The risk-free rate cell on the workbook's Inputs and Cover is 25.84%" in text
    assert "[risk_free] 16.13% plus [country_risk_premium] 9.71%" in text


def test_the_reviewer_judges_the_cost_of_debt_against_the_governments_own_rate():
    """Edita and Juhayna real-model runs: the reviewer was told the cost of debt is never under the risk-free cell
    (which carries the equity's country risk premium) plus a spread, so a cost of debt built as the government's
    own rate plus the company spread became the first Cover point, "impossible", on both workbooks."""
    from engines.valuation import review as RV
    from engines.valuation.records import (Assumption, AssumptionSet, CompanyProfile, Confidence, Figure, SourceRef,
                                           Status)
    aset = AssumptionSet(company=CompanyProfile(name="Juhayna", country="Egypt", currency="EGP"))
    src = SourceRef(source_id="x", publisher="x", as_of="2026-12-01")
    rf = Assumption(key="risk_free", value=0.1763, unit="pct", method="local_bond_less_default_spread", reason="r",
                    confidence=Confidence.HIGH, status=Status.PROPOSED,
                    evidence=[Figure(value=0.1763, unit="pct", source=src, note="derived"),
                              Figure(value=0.24, unit="pct", source=src, note="10-year, EGP")])
    aset.assumptions["risk_free"] = rf
    aset.assumptions["country_risk_premium"] = Assumption(key="country_risk_premium", value=0.0971, unit="pct",
                                                          method="convention", reason="r", confidence=Confidence.HIGH,
                                                          status=Status.PROPOSED)
    text, _ = RV.material(aset)
    assert "never under it plus a company spread" not in text
    assert "the government's own borrowing rate (24.00%" in text
    assert "cost of equity only" in text and "is correct, not an error" in text


# ------------------------------------------------------------------------------- 2. rolled forward to the latest year
def test_a_results_release_gives_the_full_year_columns_only():
    got = SN.release_years(RELEASE)
    assert got["currency"] == "EGP" and {2024, 2025} <= set(got["years"])
    fy25 = got["years"][2025]
    assert fy25["revenue"][0] == 26_623e6 and fy25["ebitda"][0] == 3_576e6 and fy25["net_income"][0] == 2_263e6
    assert fy25["cash"][0] == 4_633e6 and fy25["short_debt"][0] == 6_613e6 and fy25["total_equity"][0] == 20_832e6
    assert fy25["capex"][0] == -974e6                         # from the capex chart, as the cash flow signs it
    assert got["years"][2024]["revenue"][0] == 24_289e6       # not the 4Q 24 quarter (7,087)
    assert "gross_profit" in fy25 and not any("adjusted" in lab.lower() for _, lab, _ in fy25.values())


def _ow_annual():
    """The FY2023 annual report as read (Oriental Weavers, EGP units): no operating profit line, so EBITDA is pre-tax
    profit plus finance costs less the non-operating lines plus D&A."""
    c = {"revenue": (13_255_653_997, 17_658_543_016), "pretax_income": (1_142_737_084, 2_085_613_587),
         "interest_expense": (-304_052_060, -459_366_283), "finance_income": (47_965_991, 101_662_197),
         "other_income": (800_119_891, 329_050_807), "da": (719_274_575, 786_336_437), "rou_da": (104_461_057, 114_863_874),
         "total_assets": (19_175_133_527, 23_107_991_958), "total_liabilities": (7_919_881_078, 8_937_101_927),
         "total_equity": (10_091_076_216, 12_809_356_748), "nci": (1_164_176_233, 1_361_533_283),
         "short_debt": (4_610_032_366, 4_190_742_160), "long_debt": (391_648_532, 246_047_654),
         "income_tax": (-198_563_579, -193_631_564), "cash": (1_419_848_056, 1_799_725_616)}
    cells = {k: {y: SN.FCell(k, y, float(v), "agree", "p67", page=67, label=k) for y, v in zip((2022, 2023), vs)}
             for k, vs in c.items()}
    return SN.Financials(path="Oriental Weavers statements 2023.pdf", years=[2022, 2023], cells=cells, currency="EGP")


def test_old_statements_are_rolled_forward_with_the_release_and_say_so():
    fin = _ow_annual()
    e22, e23 = SN.ebitda_of(fin, 2022), SN.ebitda_of(fin, 2023)
    assert SN.roll_forward(fin, RELEASE, "https://ir.example.com/4Q2025.pdf") == [2024, 2025]
    assert fin.years == [2022, 2023, 2024, 2025] and fin.period_end == "2025-12-31"
    assert SN.ebitda_of(fin, 2022) == pytest.approx(e22) and SN.ebitda_of(fin, 2023) == pytest.approx(e23)
    assert SN.ebitda_of(fin, 2025) == pytest.approx(3_576e6) and SN.ebitda_of(fin, 2024) == pytest.approx(3_514e6)
    assert fin.value("revenue", 2025) == 26_623e6 and fin.cell("revenue", 2025).source.endswith("p2")
    assert fin.cell("da", 2025).source == "estimated" and fin.cell("nci", 2025).source == "estimated"
    assert fin.value("nci", 2025) == pytest.approx(20_832e6 * 1_361_533_283 / (23_107_991_958 - 8_937_101_927))
    assert fin.value("long_debt", 2025) == 246_047_654                # carried, said so
    assert "FY2024 and FY2025 are taken from the results release" in fin.rolled_note
    assert "newest statements that could be read are FY2023" in fin.rolled_note
    assert SN.stub_years(fin, {"valuation_date": "2026-12-11"}) < 1.0   # 11 months, not 35


def test_a_release_in_another_currency_or_with_no_newer_year_adds_nothing():
    fin = _ow_annual()
    fin.currency = "USD"
    assert SN.roll_forward(fin, RELEASE) == [] and fin.years == [2022, 2023]
    fin = _ow_annual()
    fin.years = [2024, 2025]
    assert SN.roll_forward(fin, RELEASE) == []


def test_the_finder_picks_the_newest_full_year_release_after_an_old_annual(tmp_path, monkeypatch):
    from engines.valuation import filings as FL
    from meshpool_harness.agent import office_mcp_server as O
    base = "https://ow.s3.us-east-1.amazonaws.com/"
    res = FL.Located(company="Oriental Weavers", filings=[
        FL.Filing(base + "Annual_Report_2023.pdf", "Annual Report 2023", "annual", 2023, source_id="issuer_ir", tier=1),
        FL.Filing(base + "3_Q_2026_Earnings_Release.pdf", "3Q 2026 Earnings Release", "presentation", 2026,
                  source_id="issuer_ir", tier=1),
        FL.Filing(base + "4_Q_2025_Earnings_Release.pdf", "4Q 2025 Earnings Release", "presentation", 2025,
                  source_id="issuer_ir", tier=1),
        FL.Filing(base + "4_Q_2024_Earnings_Release.pdf", "4Q 2024 Earnings Release", "presentation", 2024,
                  source_id="issuer_ir", tier=1)])
    got = []
    monkeypatch.setattr(O, "_download", lambda url, name: got.append(url) or RELEASE)
    monkeypatch.setattr(O, "_latest_full_year", lambda today=None: 2025)
    assert O._roll_doc(res, "Oriental Weavers", 2023) == (RELEASE, base + "4_Q_2025_Earnings_Release.pdf")
    assert got == [base + "4_Q_2025_Earnings_Release.pdf"]              # not the 3Q 2026 quarter
    assert O._roll_doc(res, "Oriental Weavers", 2025) is None           # the statements are already the latest
    import datetime as dt
    monkeypatch.undo()
    assert O._latest_full_year(dt.date(2026, 12, 11)) == 2025 and O._latest_full_year(dt.date(2026, 2, 1)) == 2024


# ------------------------------------------------------------------------------------- 3. a lender's book equity
def test_book_equity_is_read_from_yahoos_annual_balance_sheet():
    from engines.sheets import market_check as MC
    seen = []
    got = MC.lookup_book_equity("CICH.CA", fetch=lambda url: seen.append(url) or YAHOO.read_text())
    assert "CICH.CA" in seen[0] and "annualStockholdersEquity" in seen[0]
    assert got["years"][2025]["equity"] == pytest.approx(7_881_594_898) and got["years"][2025]["currency"] == "EGP"
    assert got["years"][2025]["nci"] > 0 and "Yahoo Finance" in got["source"]
    assert SN._yahoo_symbol("EGX: CICH") == "CICH.CA" and SN._yahoo_symbol("CICH", "Egypt") == "CICH.CA"


def test_a_lender_without_equity_in_its_statements_is_valued_on_the_equity_looked_up(tmp_path, offline):
    fin = _fin(tmp_path, drop=("total_equity", "total_assets", "total_liabilities", "total_liab_equity"))
    fin.currency = "EGP"
    res = SN.build_dcf(fin, tmp_path / "ci.xlsx", company="CI Capital",
                       market={"country": "Egypt", "industry": CI, "ticker": "CICH.CA",
                               "book_fetch": lambda url: YAHOO.read_text()})
    assert res.get("model") == "excess_return"
    assert fin.value("total_equity", 2025) == pytest.approx((7_881_594_898 + fin.value("nci", 2025) * 1e6) / 1e6)
    assert any(r["code"] == "book_equity" and "Yahoo Finance" in r["message"] for r in res["gate"]["review"])


def test_a_lenders_equity_is_total_assets_less_liabilities_when_both_were_read(tmp_path):
    fin = _fin(tmp_path, drop=("total_equity",))
    note = SN._book_equity_for(fin, {})
    assert fin.value("total_equity", 2025) == 106_700 - 81_600 and "total assets less total liabilities" in note


# ----------------------------------------------------------------------------------------- 4. capex answer names
def test_capex_answers_under_near_names_land_on_capex_end():
    from engines.valuation import answers as AN
    for k, v in (("capex_pct_revenue", 0.035), ("capex_pct", "3.5%"), ("capex_to_revenue", 3.5)):
        a, _ = AN.clean_answers({k: v, k + "_source": "the 4Q 2025 release"})[:2]
        assert a["capex_end"] == pytest.approx(0.035) and a.get("capex_end_source") == "the 4Q 2025 release", k
    a = AN.clean_answers({"capex_pct": 0.035, "capex_end": 0.04})[0]
    assert a["capex_end"] == pytest.approx(0.04)                        # the canonical key wins


def test_the_etsy_answers_under_near_names_are_read():
    from engines.valuation import answers as AN
    a = AN.clean_answers({"industry_detail": "Online marketplaces / specialty e-commerce", "working_capital_pct_revenue": 0.15})[0]
    assert a["industry"].startswith("Online marketplaces") and a["nwc_long_run"] == pytest.approx(0.15)


def test_a_capex_answer_builds_the_capex_path_when_research_left_it_missing(tmp_path, offline):
    fin = _fin(tmp_path, drop=("capex",))
    res = SN.build_dcf(fin, tmp_path / "dcf.xlsx", company="Example Industrial Co",
                       market={"country": "United States", "industry": "Machinery",
                               "answers": {"capex_pct_revenue": 0.06, "capex_pct_revenue_source": "management, FY2025"}})
    cap = (res["assumptions"]["assumptions"] or {}).get("capex_pct_revenue") or {}
    v = cap.get("value")
    assert isinstance(v, list) and v[-1] == pytest.approx(0.06) and cap["status"] == "user"


# ------------------------------------------------------------------------------- 5. no industry question for a lender
def test_a_recognised_lender_is_not_asked_its_industry(tmp_path, offline):
    fin = _fin(tmp_path, drop=("total_equity", "total_assets", "total_liabilities", "total_liab_equity"))
    res = SN.build_dcf(fin, tmp_path / "ci.xlsx", company="CI Capital", market={"country": "Egypt", "industry": CI})
    assert not [q for q in res.get("questions") or [] if q["key"] == "industry"]
    res2 = SN.build_dcf(_fin(tmp_path), tmp_path / "x.xlsx", company="Example Industrial Co",
                        market={"country": "United States"})
    q = next((q for q in res2.get("questions") or [] if q["key"] == "industry"), None)
    assert q is None or "Furn/Home" not in q["ask"]


# --------------------------------------------------------------- 6. well-read figures of a statement that does not add up
def _well(v, n=6):
    from meshpool_harness import scanread as SR
    c = SR.Cell(reads={("vision" if i == 0 else f"vision{i + 1}"): v for i in range(n)})
    SR._set_status(c)
    return c


def _page(index, kind, rows, cols=("2023", "2022")):
    from meshpool_harness import scanread as SR
    return SR.PageData(index=index, kind=kind, columns=list(cols),
                       rows=[SR.RowData(lab, [_well(v) for v in vals]) for lab, vals in rows])


def test_a_note_number_read_into_a_figure_is_taken_out():
    from meshpool_harness import scanread as SR
    assert SR._strip_note("(16) 252 358 760") == ("252 358 760", "16")
    assert SR._strip_note("(252,358,760)") == ("(252,358,760)", "")
    assert SR._strip_note("(4) (1,000)") == ("(1,000)", "4")


def test_a_statement_that_prints_no_line_for_a_gap_keeps_its_figures_and_says_so():
    """Oriental Weavers' 2023 income statement prints no G&A line: operating profit is EGP 513m under the lines above
    it. Every figure was read alike six times, so none is yellow; the page says what is missing."""
    from meshpool_harness import scanread as SR
    p = _page(35, "pl", [("Revenue", ("17,658,543,016", "13,255,653,997")),
                         ("Cost of sales", ("(15,108,838,958)", "(11,999,575,090)")),
                         ("Gross profit", ("2,549,704,058", "1,256,078,907")),
                         ("Selling and distribution expenses", ("(300,000,000)", "(250,000,000)")),
                         ("Operating profit", ("1,736,558,582", "569,204,793"))])
    SR.resolve([p])
    assert not [c for r in p.rows for c in r.cells if c.status == "unsure"]
    assert any("a line is missing from the printed statement" in f and "-513,145,476" in f for f in p.findings)


def test_a_gap_one_misread_digit_explains_is_still_doubted_however_often_it_was_read():
    from meshpool_harness import scanread as SR
    p = _page(35, "pl", [("Revenue", ("1,000", "900")), ("Cost of sales", ("(600)", "(500)")),
                         ("Gross profit", ("490", "400"))])                 # 400 misread as 490 by every look
    SR.resolve([p])
    assert any(c.status == "unsure" for r in p.rows for c in r.cells)
    assert not any("missing from the printed statement" in f for f in p.findings)


def test_an_expected_credit_loss_is_not_taken_for_the_cash_flows_profit():
    from engines.sheets import statement_checks as SC
    pl = SC.Stmt("p1", "pl", ["2023"], [SC.Row("Revenue", ["1,000"]), SC.Row("Profit before tax", ["300"]),
                                        SC.Row("Income tax", ["(60)"]), SC.Row("Net profit for the year", ["240"])])
    cf = SC.Stmt("p2", "cf", ["2023"], [SC.Row("Expected credit loss", ["12"]), SC.Row("Profit before tax", ["300"]),
                                        SC.Row("Depreciation", ["50"])])
    got = [f for f in SC.check_ties({"p1": pl, "p2": cf}) if f.check == "net_income"]
    assert not [f for f in got if f.level == "fail"]


# ---------------------------------------------------------------- 7. a listed company is never on the whole market
ETSY = FIX / "yahoo_search_etsy.json"


def test_an_ecommerce_industry_in_free_text_names_one_industry():
    from engines.valuation import fetchers as VF
    for x in ("E-commerce marketplace", "Online marketplaces / specialty e-commerce", "Internet retail"):
        assert VF.industry_matched(x) and VF.industry_row(x)[0] == "Retail (General)", x
    assert VF.industry_row("Textiles and carpets")[0] == "Furn/Home Furnishings"
    assert not VF.industry_matched("Retail")                     # a word several industries share is still asked


def test_the_listings_industry_is_read_and_mapped():
    from engines.sheets import market_check as MC
    from engines.valuation import fetchers as VF
    got = MC.lookup_industry("ETSY", fetch=lambda url: ETSY.read_text())
    assert got["industry"] == "Internet Retail" and got["sector"] == "Consumer Cyclical"
    assert VF.industry_of_listing(got["industry"], got["sector"])[0] == "Retail (General)"
    assert VF.industry_of_listing("Banks - Regional", "Financial Services")[0] == "Banks (Regional)"
    assert VF.industry_of_listing("Something new", "Technology")[0] == "Software (System & Application)"


def test_a_ticker_with_no_industry_given_takes_its_listings(tmp_path, offline):
    res = SN.build_dcf(_fin(tmp_path), tmp_path / "etsy.xlsx", company="Etsy, Inc.",
                       market={"country": "United States", "ticker": "ETSY",
                               "industry_fetch": lambda url: ETSY.read_text()})
    assert not [q for q in res.get("questions") or [] if q["key"] == "industry"]
    note = next(r for r in res["gate"]["review"] if r["code"] == "industry_listing")
    assert "Retail (General)" in note["message"] and "Internet Retail" in note["message"]
    beta = res["assumptions"]["assumptions"]["beta_unlevered"]
    assert "Total Market" not in beta["reason"]


def test_a_ticker_whose_industry_matches_nothing_and_cannot_be_looked_up_takes_the_closest(tmp_path, offline):
    res = SN.build_dcf(_fin(tmp_path), tmp_path / "x.xlsx", company="Example Industrial Co",
                       market={"country": "United States", "ticker": "EXIN", "industry": "Machines and tools"})
    q = next(q for q in res["questions"] if q["key"] == "industry")
    assert "whole market" not in q["used"] and "was used" in q["ask"]
    assert "Total Market" not in res["assumptions"]["assumptions"]["beta_unlevered"]["reason"]


# ------------------------------------------------------------------------ 8. every research row names its source
def test_each_assumption_row_of_the_research_tab_names_its_source():
    from openpyxl import Workbook
    from engines.sheets import review_digest as RD
    from engines.valuation import workbook as VW
    from engines.valuation.records import (Assumption, AssumptionSet, CompanyProfile, Confidence, Figure, SourceRef,
                                           Status)
    aset = AssumptionSet(company=CompanyProfile(name="CIB Egypt", country="Egypt", currency="EGP"))
    aset.assumptions["country_risk_premium"] = Assumption(
        "country_risk_premium", 0.0971, unit="pct", method="damodaran_rating_based", reason="Egypt CRP",
        confidence=Confidence.HIGH, evidence=[Figure(0.0971, "pct", SourceRef("damodaran_ctryprem",
                                                                              publisher="A. Damodaran, NYU Stern"))])
    aset.assumptions["beta_unlevered"] = Assumption(
        "beta_unlevered", 0.6, unit="num", method="user", status=Status.USER,
        reason="Researched by the agent, sourced: Damodaran emerging-market banks, January 2026")
    rows = VW.research_rows(aset)
    assert rows[0][7] == "A. Damodaran, NYU Stern" and rows[2][7].startswith("Researched by the agent")
    wb = Workbook()
    VW.write_research_tab(wb, aset)
    text = "\n".join(RD.assumptions_section(wb, wb, {}))
    assert "MISSING" not in text and "source: A. Damodaran, NYU Stern" in text
    ws = wb["Assumption research"]                    # a tab written before: the digest reads the evidence rows
    ws["H5"] = None
    assert "source: A. Damodaran, NYU Stern" in "\n".join(RD.assumptions_section(wb, wb, {}))


# ------------------------------------------------------------------- 9. research_pack: speed, periods, targets, currency
def _rp():
    from engines.valuation import research_pack as RP
    return RP


def test_an_ir_title_is_dated_by_its_period_not_its_publication_date():
    RP = _rp()
    assert RP.period_end("Earnings Release2Q 2026 Download Published 11 Aug 2026") == "2026-06-30"
    assert RP.period_end("Earnings Release 3Q 2025") == "2025-09-30"


def _orwe_pack(annual_end: str):
    RP = _rp()
    p = RP.Pack("Oriental Weavers", ticker="ORWE.CA", country="EG", currency="EGP", built="2026-12-11")
    p.add(RP.Fact("filings", f"Annual Report {annual_end[:4]}", url="https://ir.example/ar.pdf", kind="annual",
                  period=annual_end, tier=1))
    p.add(RP.Fact("earnings_releases", "Earnings Release 4Q 2025", url="https://ir.example/ORWE_4Q2025_ER.pdf",
                  kind="presentation", period="2025-12-31", tier=1))
    p.add(RP.Fact("earnings_releases", "Earnings Release 3Q 2026", url="https://ir.example/ORWE_3Q2026_ER.pdf",
                  kind="presentation", period="2026-09-30", tier=1))
    return p


def test_a_4q_release_is_the_latest_full_year_and_the_9m_interim_is_labelled_9_months():
    fr = _rp().freshness(_orwe_pack("2023-12-31"), today=__import__("datetime").date(2026, 12, 11))
    assert fr["latest_annual"]["label"] == "FY2025"
    assert fr["latest_interim"]["label"] == "9M FY2026" and fr["latest_interim"]["months"] == 9
    assert not fr["stale"] and "STALE" not in fr["message"]


def test_an_old_annual_with_a_fresh_interim_says_annual_behind_not_stale():
    RP = _rp()
    p = RP.Pack("Z", built="2026-12-11")
    p.add(RP.Fact("filings", "Annual Report 2024", url="u1", kind="annual", period="2024-12-31", tier=1))
    p.add(RP.Fact("earnings_releases", "Earnings Release 3Q 2026", url="u2", kind="presentation", period="2026-09-30", tier=1))
    fr = RP.freshness(p, today=__import__("datetime").date(2026, 12, 11))
    assert fr["annual_behind"] and not fr["stale"]
    assert fr["message"].startswith("ANNUAL BEHIND") and "STALE" not in fr["message"]
    assert fr["latest_interim"]["label"] == "9M FY2026"


def test_capex_planned_for_next_year_in_a_bulleted_release_is_guidance():
    text = ("• G&A: Increased by 59% YoY, reaching EGP 304M. • Capex: We kept building capacity, raising capex 10% YoY "
            "to EGP 385M (5% of sales), with EGP 1.2B planned for FY 2026 across feeding lines, production capacity "
            "and digital tools. • Net debt fell.")
    g = _rp().read_guidance(text, "https://ir.example/3q2026.pdf", "ir.example", "2026-11-12", "EGP")
    capex = [f for f in g if f.kind == "capex"]
    assert len(capex) == 1 and capex[0].low == capex[0].high == 1200 and capex[0].period == "FY2026"
    assert "1.2B planned for FY 2026" in capex[0].quote


def test_undated_and_community_targets_never_reach_the_consensus(monkeypatch):
    import datetime as dt
    RP = _rp()
    pages = {
        "https://simplywall.st/community/narratives/eg/consumer-durables/orwe/oriental-weavers/abc":
            {"text": "Citi set a price target of EGP 5 on Oriental Weavers.", "date": ""},
        "https://brokers.example/note-undated": {"text": "HC Securities set a price target of EGP 30 on Oriental Weavers.",
                                                 "date": ""},
        "https://brokers.example/note-dated": {"text": "EFG Hermes raised its price target on Oriental Weavers to EGP 31 "
                                                       "and kept a buy rating.", "date": "2026-11-20"},
    }
    src = RP.Sources(search=lambda q, n=8: [{"url": u, "title": "", "description": ""} for u in pages],
                     fetch=lambda u: pages[u], news=lambda q, n=12: [], sec_json=lambda u: {})
    p = RP.Pack("Oriental Weavers", ticker="ORWE.CA", country="EG", currency="EGP", built="2026-12-11")
    RP.collect_analysts(p, src, dt.date(2026, 12, 11))
    t = p.analyst_targets()
    assert t["n"] == 1 and t["median"] == 31 and t["rows"][0]["date"] == "2026-11-20"
    why = " ".join(x[2] for x in p.tried if x[0] == "analyst:rejected")
    assert "community" in why and "undated" in why
    # a pack saved before this rule still keeps an undated or community target out of the handoff
    p.sections["price_targets"].append(RP.Fact("price_targets", "Citi EGP 5", url=list(pages)[0], kind="target",
                                                value=5.0, broker="citi", date="2026-11-01"))
    assert p.analyst_targets()["n"] == 1


def test_analyst_searches_and_collectors_run_side_by_side(monkeypatch):
    import datetime as dt
    import time as _t
    RP = _rp()

    def slow_search(q, n=8):
        _t.sleep(0.3)
        return []
    src = RP.Sources(search=slow_search, fetch=lambda u: {"text": ""}, news=lambda q, n=12: [], sec_json=lambda u: {})
    p = RP.Pack("Oriental Weavers", ticker="ORWE.CA", country="EG", currency="EGP", built="2026-12-11")
    t0 = _t.time()
    RP.collect_analysts(p, src, dt.date(2026, 12, 11))                # 6 searches of 0.3 s each: ~1.8 s one by one
    assert _t.time() - t0 < 1.5 and sum(1 for x in p.tried if x[0].startswith("search:")) == 6

    def nap(name):
        return lambda pack, *a, **k: _t.sleep(0.4)
    for n in ("collect_issuer", "collect_news", "collect_analysts", "collect_transcripts", "collect_market",
              "collect_checklist"):
        monkeypatch.setattr(RP, n, nap(n))
    monkeypatch.setattr(RP, "collect_vendor", lambda pack, src: None)
    monkeypatch.setattr(RP, "collect_model_guidance", lambda pack, src: None)
    t0 = _t.time()
    pk = RP.build("Oriental Weavers", ticker="ORWE.CA", country="EG", currency="EGP", sources=src, today=dt.date(2026, 12, 11))
    assert _t.time() - t0 < 1.5                                     # six collectors of 0.4 s: ~2.4 s one after another
    assert {x[0] for x in pk.tried} >= {"issuer", "news", "analysts", "transcripts", "market", "checklist"}


def test_a_host_that_refused_is_skipped_for_the_rest_of_the_session(monkeypatch):
    RP = _rp()
    monkeypatch.setattr(RP, "_REFUSED", {})
    calls = []

    def fetch(u):
        calls.append(u)
        if "gurufocus" in u:
            raise RuntimeError(f"HTTP 403 from {u} (the site blocks automated reading; try another source)")
        return {"text": "ok"}
    src = RP.Sources(search=lambda q, n=8: [], fetch=fetch, news=lambda q, n=12: [], sec_json=lambda u: {})
    p = RP.Pack("Oriental Weavers", built="2026-12-11")
    urls = ["https://www.gurufocus.com/a", "https://ir.example/b", "https://gurufocus.com/c"]
    got = RP._fetch_all(p, src, urls, "analyst:read", workers=1)
    assert got[1] == {"text": "ok"} and got[0] is None and got[2] is None
    assert calls == urls[:2]                                        # the second gurufocus page was never fetched
    rows = {u: o for n, u, o in p.tried if n == "analyst:read"}
    assert set(rows) == set(urls)                                    # each read names its page ...
    assert rows["https://ir.example/b"].startswith("ok ") and rows["https://ir.example/b"].endswith("s")   # ... and its time
    assert "refused automated reading earlier this session" in rows["https://gurufocus.com/c"]


def test_dcf_from_scanned_takes_a_currency(tmp_path, monkeypatch, offline):
    import inspect
    from meshpool_harness.agent import office_mcp_server as O
    assert "currency" in O.TOOLS["dcf_from_scanned"][2]
    assert "currency" in inspect.signature(O._dcf_from_scanned_core).parameters
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    monkeypatch.setattr(O._CALL, "project", str(tmp_path), raising=False)
    pdf = tmp_path / "Oriental Weavers statements 2025.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%stub\n")
    fin = _fin(tmp_path)
    fin.currency = ""
    seen = {}

    def build(f, dest, **k):
        seen["currency"] = f.currency
        raise RuntimeError("stop here")
    monkeypatch.setattr(SN, "read_financials", lambda p, pages=None: fin)
    monkeypatch.setattr(SN, "build_dcf", build)
    monkeypatch.setattr(O, "_not_a_report", lambda p: "")
    O._dcf_from_scanned_core(path=str(pdf), currency="egp")
    assert seen["currency"] == "EGP"


def test_a_replaced_rate_never_gets_less_than_the_stated_spread(tmp_path):
    fin = _fin(tmp_path)
    fin.cells["interest_expense"] = {y: SN.FCell("interest_expense", y, 1.0, "single", "p1") for y in fin.years}
    lo, how = SN.kd_floor(fin, 0.20)                              # coverage in the thousands: AAA, 0.4%
    assert lo == pytest.approx(0.215) and "held to the stated 1.5%" in how


# --------------------------------------------- priority: the local-currency rate counts Egypt's default risk once
EDITA_CELL, EG_CRP, EG_DS = 0.2807, 0.0971, 0.0637      # Edita, 11 Dec 2026: 24.7% yield - 6.4% spread + 9.7% premium


def test_debt_is_built_on_the_government_yield_not_on_the_cell_that_carries_the_equity_premium(tmp_path):
    gov, how = SN.gov_yield(EDITA_CELL, (EG_CRP, EG_DS))
    assert gov == pytest.approx(0.2473) and "country risk premium" in how and "equity's, not the lender's" in how
    lo, how = SN.kd_floor(None, EDITA_CELL, basis=(EG_CRP, EG_DS))
    assert lo == pytest.approx(0.2473 + 0.015)          # was 28.1% + 1.5% = 29.6%: Egypt's default risk twice
    A = {"risk_free": EDITA_CELL, "cost_of_debt": 0.2528, "_kd_basis": (EG_CRP, EG_DS)}
    SN._rates_consistent(A, {}, {}, None)
    assert A["cost_of_debt"] == 0.2528 and "_kd_floor_note" not in A     # the researched yield + spread stands
    A = {"risk_free": EDITA_CELL, "cost_of_debt": 0.18, "_kd_basis": (EG_CRP, EG_DS)}
    SN._rates_consistent(A, {}, {}, None)
    assert A["cost_of_debt"] == pytest.approx(0.2623) and "government's own borrowing rate 24.7%" in A["_kd_floor_note"]
    assert SN.gov_yield(0.045, (0.0, 0.0))[0] == 0.045                       # a dollar model: the rate itself


def test_the_country_default_cost_of_debt_has_no_equity_premium_in_it():
    from engines.sheets import market_check as MC
    ct = MC.country_ref("Egypt")
    d = MC.country_defaults(ct, 0.045)
    rfl = d["risk_free"][0] - ct["crp"]
    assert d["cost_of_debt"][0] == pytest.approx(rfl + EG_DS + 0.015)
    assert "sovereign default spread" in d["cost_of_debt"][1] and "equity's" in d["cost_of_debt"][1]


def test_inputs_show_the_rate_build_and_the_inflation_it_carries(tmp_path, offline, monkeypatch):
    from openpyxl import load_workbook
    monkeypatch.setenv("MH_RF_POLICY", "damodaran")     # 0.0.34: the old build, kept behind the switch
    fin = _fin(tmp_path)
    fin.currency = "EGP"
    res = SN.build_dcf(fin, tmp_path / "dcf.xlsx", company="Example Egyptian Co", assumptions={"revenue_growth": 0.05},
                       market={"country": "Egypt", "industry": "Furn/Home Furnishings", "valuation_date": "2026-12-11",
                               "answers": {"local_yield": 0.247, "shares_outstanding_m": 500.0}})
    ws = load_workbook(res["path"])["Inputs"]
    row = next(r for r in ws.iter_rows() if str(r[0].value or "").startswith("Risk-free rate"))
    note = str(row[3].value)
    assert "BUILD: 24.70% government bond yield" in note and "less the 6.37% sovereign default spread" in note
    assert "country risk premium (Damodaran) =" in note and "cost of debt is built on the government's own yield" in note
    assert "Inflation this rate prices in:" in note and "long-run inflation (IMF)" in note
    kd = next(r for r in ws.iter_rows() if str(r[0].value or "").startswith("Pre-tax cost of debt"))[1].value
    assert kd < row[1].value                 # under the cell (premium included), above the government's 24.7%
    assert kd >= 0.247 + SN.KD_MIN_SPREAD - 1e-6
    codes = [x["code"] for x in res["gate"]["review"]]
    assert "inflation_basis_open" in codes   # 5% growth against ~15% priced-in inflation is said, not shipped silently


# ------------------------------------------------- integrity of the engine's own workbook (Oriental Weavers, 11 Dec)
import shutil as _sh  # noqa: E402

_LO = pytest.mark.skipif(not (_sh.which("soffice") or _sh.which("libreoffice")), reason="LibreOffice recalculates")


def _two_stage_dcf(path, flat_tv=False):
    """A builder DCF on a WACC path: today's rate fading to a terminal WACC 3 points of risk-free lower."""
    import sys
    sys.path.insert(0, str(Path(__file__).parent))
    import test_sheets_finance as F
    from openpyxl import load_workbook
    from engines.sheets import builder as B
    wb = B.banker_workbook("T", "t", "Test", "2026-11-13", middle=("Inputs", "DCF"))
    book = B.assumption_book(wb["Inputs"], 3)
    for k, v in F.INP.items():
        book.add(k, v, "num", name={"shares": "diluted_shares", "debt": "total_debt"}.get(k, k), source="s", rationale="r")
    book.add("Terminal risk-free rate", F.INP["risk_free"] - 0.03, "pct", name="risk_free_terminal", source="s",
             rationale="r")
    B.dcf_block(wb["DCF"], 3, [2027, 2028, 2029, 2030, 2031],
                [{"key": "units", "label": "Units sold (m)", "start": "units_start", "growth": "units_growth"},
                 {"key": "price", "label": "Price per unit ($)", "start": "price_start", "growth": "price_growth",
                  "fmt": "usd2"}],
                margin=("margin_start", "margin_end"), names={"rf_terminal": "risk_free_terminal", "show_ronic": True})
    wb.save(path)
    if flat_tv:                                  # the error the checker made: the perpetuity at today's WACC
        wb = load_workbook(path)
        ws = wb["DCF"]
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("=IF(dcf_wacc_t<="):
                    c.value = c.value.replace("dcf_wacc_t", "dcf_wacc")
        wb.save(path)
    return path


@_LO
def test_the_recompute_capitalises_the_perpetuity_at_the_terminal_wacc(tmp_path, monkeypatch):
    """X7 put Oriental Weavers' EV at 6,945 against 9,832 (12.06 a share against 6.53): it capitalised the terminal
    value at today's 23.7% WACC while the workbook, rightly, used the 15.3% terminal WACC. The checker now works the
    terminal WACC and the year-by-year path out again, and still catches a perpetuity at the wrong rate."""
    from openpyxl import load_workbook
    from engines.sheets import truth
    from engines.sheets.qa import recalc_values
    monkeypatch.setenv("MH_ALLOW_SYSTEM_SOFFICE", "1")
    p = str(_two_stage_dcf(tmp_path / "ok.xlsx"))
    r = truth.findings(load_workbook(p), recalc_values(p), p)
    assert r["findings"] == [] and r["compared"] >= 6          # WACC, terminal WACC, EV, equity, per share, exit EV
    q = str(_two_stage_dcf(tmp_path / "flat.xlsx", flat_tv=True))
    bad = truth.findings(load_workbook(q), recalc_values(q), q)["findings"]
    assert any("enterprise value on the DCF tab" in f["detail"] for f in bad)


def _ow_pages():
    from meshpool_harness import scanread as SR
    pl = _page(34, "pl", [("Revenue", ("17,658", "13,255")), ("Profit before tax", ("2,000", "1,100"))])
    bs = _page(35, "bs", [("Property, plant and equipment", ("5,000", "4,000")), ("Treasury bills", ("2,127", "1,813")),
                          ("Cash at banks and on hand", ("1,800", "1,420")), ("Total assets", ("8,927", "7,233")),
                          ("Total equity", ("6,000", "5,000")), ("Total liabilities", ("2,927", "2,233")),
                          ("Total liabilities and equity", ("8,927", "7,233"))])
    cf = _page(37, "cf", [("Net cash flows provided by operating activities", ("900", "800")),
                          ("Net change in cash and cash equivalents during the period", ("78", "826")),
                          ("Cash and cash equivalents at the beginning of the period", ("2,195", "1,369")),
                          ("Cash and cash equivalents at end of the period represents in:", ("2,273", "2,195")),
                          ("Cash and cash equivalents", ("1,802", "1,423")), ("Treasury bills", ("2,127", "1,813")),
                          ("Treasury bills due more than three months", ("(1,656)", "(1,041)")),
                          ("Cash and cash equivalents", ("2,273", "2,195"))])
    SR.resolve([pl, bs, cf])
    return SN.financials_from_pages("Oriental Weavers statements 2023.pdf", [pl, bs, cf])


def test_closing_cash_that_counts_treasury_bills_is_bridged_by_the_printed_lines(tmp_path):
    """Oriental Weavers' cash flow closes at 2,195m against 1,420m of balance-sheet cash: it counts treasury bills of
    three months or less, and prints the bridge under the closing cash. The Historicals tab carries that bridge line
    by line (and the small gap between the note's cash and the balance sheet's), and the Checks tab ties it."""
    from openpyxl import load_workbook
    fin = _ow_pages()
    res = SN.build_spread(fin, tmp_path / "s.xlsx")
    wb = load_workbook(res["path"])
    h = wb["Historicals"]
    rec = [(r, h.cell(r, 1).value) for r in range(1, h.max_row + 1)
           if str(h.cell(r, 1).value or "").startswith(SN.RECON_LABEL)]
    assert [lab.split(": ", 1)[1][:30] for _, lab in rec] == [
        "Treasury bills (page 38, as pr", "Treasury bills due more than t", "cash in the cash-flow note les"]
    assert all(str(h.cell(r, 2).value).startswith("='Spread'!") for r, _ in rec)      # printed lines, not a plug
    ck = wb["Checks"]
    labels = [ck.cell(r, 1).value for r in range(4, ck.max_row + 1)]
    assert sum("closing cash on the cash flow equals balance-sheet cash plus the printed reconciling items" in str(x)
               for x in labels) == 2


@_LO
def test_the_bridged_cash_passes_the_workbook_check_and_a_plug_does_not(tmp_path, monkeypatch):
    from openpyxl import load_workbook
    from engines.sheets import truth
    from engines.sheets.qa import recalc_values
    monkeypatch.setenv("MH_ALLOW_SYSTEM_SOFFICE", "1")
    p = str(SN.build_spread(_ow_pages(), tmp_path / "s.xlsx")["path"])
    v = recalc_values(p)
    assert not [f for f in truth.findings(load_workbook(p), v, p)["findings"] if f["check"] == "cash_tie"]
    assert v["Checks"]["F3"].value == "OK"
    wb = load_workbook(p)                       # a "reconciling item" that reads the two cash rows proves nothing
    h = wb["Historicals"]
    rows: dict = {}
    for r in range(1, h.max_row + 1):
        rows.setdefault(str(h.cell(r, 1).value), r)
    cf_, bs_ = rows["Cash at end of year"], rows["Cash and cash equivalents"]
    first = min(r for k, r in rows.items() if k.startswith(SN.RECON_LABEL))
    for r in [r for k, r in rows.items() if k.startswith(SN.RECON_LABEL)]:
        for c in "BC":
            h[f"{c}{r}"] = f"={c}{cf_}-{c}{bs_}" if r == first else 0
    q = str(tmp_path / "plug.xlsx")
    wb.save(q)
    got = truth.findings(load_workbook(q), recalc_values(q), q)["findings"]
    assert any(f["check"] == "cash_tie" for f in got)


def test_hard_to_read_numbers_are_confirmed_one_by_one_and_are_a_review_not_an_error(tmp_path):
    """Checks!B30 was "=48" (a typed count, flagged as a hardcode) and could never clear, so the master check stayed
    red. Each number now has a blue Confirmed cell; the check counts those still at 0 and reads REVIEW."""
    from openpyxl import load_workbook
    fin = _ow_pages()
    assert fin.unsure_cells()
    wb = load_workbook(SN.build_spread(fin, tmp_path / "s.xlsx")["path"])
    ck = wb["Checks"]
    r = next(r for r in range(4, ck.max_row + 1) if "hard to read" in str(ck.cell(r, 1).value))
    assert str(ck.cell(r, 2).value).startswith("=ROWS('Historicals'!C") and "-SUM(" in ck.cell(r, 2).value
    assert '"REVIEW"' in ck.cell(r, 3).value and '"ERROR"' not in ck.cell(r, 3).value
    h = wb["Historicals"]
    first = int(ck.cell(r, 2).value.split("!C")[1].split(":")[0])
    assert h.cell(first - 1, 3).value.startswith("Confirmed") and h.cell(first, 3).value == 0


def test_an_unbridged_cash_gap_makes_the_checks_red_and_that_is_the_covers_first_point(tmp_path, offline):
    from openpyxl import load_workbook
    fin = _fin(tmp_path)
    for y, v in ((2024, 7_000), (2025, 9_000)):                 # 8,224 on the balance sheet; nothing printed bridges it
        fin.cells.setdefault("cash_end", {})[y] = SN.FCell("cash_end", y, float(v), "agree", "cf", page=3,
                                                           label="Cash at end of year")
    res = SN.build_dcf(fin, tmp_path / "dcf.xlsx", company="Example Industrial Co",
                       market={"country": "United States", "industry": "Machinery"})
    status, pts = SN.cover_status(res["path"])
    assert pts and pts[0].startswith(SN.CHECKS_RED) and "closing cash on the cash flow" in pts[0]
    assert res["gate"]["passed"] is False
    SN.cover_not_ready(res["path"], ["The reviewer's own point."])     # the MD's points go in after it, never ahead
    assert SN.cover_status(res["path"])[1][:2] == [pts[0], "The reviewer's own point."]


def test_a_red_master_check_found_after_recalculation_leads_the_cover(tmp_path, offline):
    from openpyxl import Workbook
    res = SN.build_dcf(_fin(tmp_path), tmp_path / "dcf.xlsx", company="Example Industrial Co",
                       market={"country": "United States", "industry": "Machinery"})
    assert not SN.cover_status(res["path"])[1][:1] or not SN.cover_status(res["path"])[1][0].startswith(SN.CHECKS_RED)
    v = Workbook()
    ws = v.active
    ws.title = "Checks"
    ws["A4"], ws["C4"] = "DCF: sensitivity centre equals base value per share", "ERROR"
    ws["A5"], ws["C5"] = "Historicals FY2025: total assets equal total liabilities and equity", "OK"
    assert SN.failing_checks(v) == ["DCF: sensitivity centre equals base value per share"]
    assert SN.cover_checks_red(res["path"], v)
    pts = SN.cover_status(res["path"])[1]
    assert pts[0].startswith(SN.CHECKS_RED) and "sensitivity centre" in pts[0]
    assert SN.cover_checks_red(res["path"], v) and SN.cover_status(res["path"])[1] == pts      # added once


def test_a_capex_placeholder_is_a_labelled_input_not_a_number_in_a_formula(tmp_path, offline):
    from openpyxl import load_workbook
    res = SN.build_dcf(_fin(tmp_path, drop=("capex",)), tmp_path / "dcf.xlsx", company="Example Industrial Co",
                       market={"country": "United States", "industry": "Machinery"})
    ws = load_workbook(res["path"])["Inputs"]
    lit = [(c.coordinate, c.value) for row in ws.iter_rows() for c in row
           if isinstance(c.value, str) and re.fullmatch(r"=-?[\d.]+", c.value)]
    assert lit == []
    row = next(r for r in ws.iter_rows() if str(r[0].value or "").startswith("Capital expenditure / revenue"))
    assert row[1].value == 0.05 and row[2].value == "assumption"


# ------------------------------------------------- exchange-qualified tickers: a bare "CI" is Cigna, not CI Capital
def test_tickers_are_searched_exchange_qualified():
    RP = _rp()
    assert RP.listing("CICH.CA", "Egypt") == ("CICH", "EGX", ["EGX:CICH", "CICH.CA"])
    assert RP.listing("EGX:CICH") == RP.listing("CICH", "EG") == RP.listing("CICH", "EGX")
    assert RP.listing("CI", "United States") == ("CI", "US", ["CI"])
    for u in ("https://stockanalysis.com/stocks/ci/forecast/", "https://www.marketbeat.com/stocks/NYSE/CI/forecast/",
              "https://finance.yahoo.com/quote/CI/"):
        assert RP.other_listing(u, "CICH.CA", "Egypt") and not RP.other_listing(u, "CI", "US")
    for u in ("https://stockanalysis.com/quote/egx/cich/forecast/", "https://finance.yahoo.com/quote/CICH.CA/analysis",
              "https://www.zawya.com/en/markets/equities/eg/cich", "https://www.mubasher.info/news/123"):
        assert not RP.other_listing(u, "CICH.CA", "Egypt")


def test_cignas_targets_never_reach_ci_capitals_pack():
    RP = _rp()
    asked = []

    def search(q, n=8):
        asked.append(q)
        return [{"url": "https://stockanalysis.com/stocks/ci/forecast/", "title": "Cigna (CI) Stock Forecast",
                 "description": "Morgan Stanley price target $361, Buy, Dec 1, 2026"}]
    src = RP.Sources(search=search, fetch=lambda u: {"text": "| Morgan Stanley | Buy Maintains $361 | Dec 1, 2026 |"},
                     news=lambda q, n=12: [], sec_json=lambda u: {})
    p = RP.Pack("CI Capital", ticker="CICH.CA", country="Egypt", currency="EGP", built="2026-12-11")
    RP.collect_analysts(p, src, dt.date(2026, 12, 11))
    assert not p.get("price_targets")
    assert any(x[0] == "analyst:rejected" and "another listing" in x[2] for x in p.tried)
    assert not any(re.search(r"(^|\s)CICH\.CA price|(^|\s)CI price", q) for q in asked)
    assert any('"EGX:CICH"' in q for q in asked) and any('"CICH.CA"' in q for q in asked)


def test_broker_targets_search_the_qualified_ticker_and_skip_other_listings():
    from engines.valuation import guidance as GD
    asked, read = [], []

    def search(q, n=8):
        asked.append(q)
        return [{"url": "https://stockanalysis.com/stocks/ci/forecast/"}, {"url": "https://ir.example.com/cich"}]

    def fetch(u):
        read.append(u)
        return {"text": ""}
    GD.broker_targets("CI Capital", None, ticker="CICH", country="EGX", search=search, fetch=fetch)
    assert '"EGX:CICH" target price' in asked and '"CICH.CA" target price' in asked
    assert "https://stockanalysis.com/stocks/ci/forecast/" not in read and "https://ir.example.com/cich" in read
