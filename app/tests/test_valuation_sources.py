"""Sources the registry has never seen are rated on their merits; today's rate in the UAE (Ministry of Finance auction
releases) and Saudi Arabia (the dollar peg, since NDMC releases carry no yields); freshness rules per country."""
import copy
import datetime as dt
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import engines.valuation as V  # noqa: E402
from engines.valuation import fetchers as F, rating as RT  # noqa: E402
from engines.valuation.records import Confidence, Figure, SourceRef  # noqa: E402

TODAY = dt.date(2026, 12, 5)
REG = V.load_registry()

WAM = ("https://www.wam.ae/en/article/c30qgnv-treasury-sukuk-bonds-auction-for-october-2026",
       "Treasury Sukuk & Bonds Auction for October 2026 attracts bids worth AED4.54 billion. ABU DHABI, 31st October "
       "2026 (WAM) -- The Ministry of Finance announced ... The auction results highlighted competitive, market-driven "
       "pricing with a YTM of 4.95 percent for the new T-Sukuk tranche maturing in October 2029 and 5.05 percent for "
       "the T-Bonds tranche maturing in January 2031.", "2026-10-31")
PRESS = ("https://www.arabianbusiness.com/finance/uae-treasury-sukuk-and-bonds-attract-1-24bn-in-bids",
         "October 31, 2026. The Ministry of Finance (MoF) announced the results. Islamic Treasury Sukuk: 4.95 per cent, "
         "maturing in October 2029. Treasury Bonds: 5.05 per cent, maturing in January 2031.", "2026-10-31T21:22:03+04:00")
OLD = ("https://www.wam.ae/en/article/bhtgr7l-islamic-treasury-bonds-auction-for-january",
       "January 25, 2026 (WAM) Yield to Maturity (YTM) of 4.32% for the tranche maturing in May 2027", "2026-01-25")


def _fin(cur):
    import test_scanread as TS
    fin = copy.deepcopy(TS._read_report())
    fin.currency = cur
    return fin


# ---------------------------------------------------------------------------------------------- the rater
@pytest.mark.parametrize("url,kind,tier,can", [
    ("https://mof.gov.ae/en/news/x", "government", 1, True),
    ("https://www.cbk.gov.kw/en/x", "central_bank", 1, True),
    ("https://www.imf.org/en/x", "multilateral", 1, True),
    ("https://www.boursakuwait.com.kw/x", "market", 1, True),
    ("https://www.wam.ae/en/article/x", "news_agency", 2, True),
    ("https://www.aucegypt.edu/x", "academic", 2, True),
    ("https://www.reuters.com/markets/x", "press", 2, False),
    ("https://some-finance-blog.biz/x", "unknown", 3, False),
    ("https://en.wikipedia.org/wiki/Egypt", "blocked", 3, False),
    ("https://finance.fandom-like-wiki.org/x", "user_content", 3, False),
])
def test_an_unlisted_page_is_rated_by_who_publishes_it(url, kind, tier, can):
    r = REG.rate(url)
    assert (r.kind, r.tier, r.can_set) == (kind, tier, can), r.summary()
    assert r.reasons


def test_an_unlisted_source_never_reaches_high_on_its_own_but_the_issuer_does():
    assert REG.rate("https://mof.gov.ae/x").max_confidence == Confidence.MEDIUM
    assert REG.rate("https://ir.example-co.com/ar2025.pdf", issuer_domains=("example-co.com",)).max_confidence \
        == Confidence.HIGH


def test_the_press_may_set_a_figure_only_when_it_names_the_primary_source():
    bare = REG.rate("https://www.reuters.com/x", text="Dec 3, 2026. Yields rose to 5%.")
    named = REG.rate("https://www.reuters.com/x", text="Dec 3, 2026. Yields rose to 5%, the Ministry of Finance said "
                                                       "in a statement.")
    assert not bare.can_set and named.can_set and named.max_confidence == Confidence.LOW


def test_undated_promotional_or_unencrypted_pages_are_marked_down():
    good = REG.rate("https://mof.gov.ae/x", text="Published 3 December 2026 by the Ministry")
    bad = REG.rate("http://mof.gov.ae/x", text="Sponsored content. Yields are attractive.")
    assert good.max_confidence == Confidence.MEDIUM and bad.max_confidence == Confidence.LOW
    assert any("unencrypted" in x or "without encryption" in x for x in bad.reasons)


def test_grading_an_unlisted_figure_uses_the_rating_and_corroboration_lifts_it():
    f = Figure(0.05, "pct", SourceRef("unlisted", url="https://www.mof.gov.kw/en/x", as_of="2026-12-01"))
    conf, flags = REG.grade(f, "risk_free_local", TODAY, country="AE")
    assert conf == Confidence.MEDIUM and any(x.code == "unlisted_source" for x in flags)
    conf2, _ = REG.grade(f, "risk_free_local", TODAY, corroborated=True, country="AE")
    assert conf2 == Confidence.HIGH
    weak = Figure(0.05, "pct", SourceRef("unlisted", url="https://random.biz/x", as_of="2026-12-01"))
    conf3, flags3 = REG.grade(weak, "risk_free_local", TODAY, country="AE")
    assert conf3 == Confidence.LOW and any(x.code == "unlisted_source" and x.severity.value == "review" for x in flags3)


def test_freshness_rules_can_differ_by_country():
    f = Figure(0.05, "pct", SourceRef("uae_mof_tbonds", url=WAM[0], as_of="2026-10-31"))
    _, ae = REG.grade(f, "risk_free_local", TODAY, country="AE")
    g = Figure(0.25, "pct", SourceRef("cbe", url="https://www.cbe.org.eg/x", as_of="2026-10-31"))
    _, eg = REG.grade(g, "risk_free_local", TODAY, country="EG")
    assert not any(x.code == "stale" for x in ae) and any(x.code == "stale" for x in eg)


# ---------------------------------------------------------------------------------------------- UAE
def test_uae_auction_release_parses_yield_to_maturity_per_tranche():
    res = F.parse_auction_yields(WAM[1])
    assert res == [{"yield": 0.0495, "maturity": dt.date(2029, 10, 15)},
                   {"yield": 0.0505, "maturity": dt.date(2031, 1, 15)}]
    assert F.page_date(PRESS[1], PRESS[2]) == "2026-10-31"


def test_uae_risk_free_is_the_latest_longest_tranche_less_the_default_spread_and_the_press_corroborates():
    a = V.research_assumptions(_fin("AED"), company="X", country="United Arab Emirates", industry="Retail (General)",
                               fetchers=[F.UAETBondsLive(pages=[OLD, PRESS, WAM])] + F.default_fetchers(live=False),
                               today=TODAY)
    rf = a["risk_free"]
    assert rf.method == "local_bond_less_default_spread"
    ys = [e for e in rf.evidence if e.unit == "pct" and e.value == pytest.approx(0.0505)]
    srcs = {e.source.source_id for e in ys}
    assert "uae_mof_tbonds" in srcs and "unlisted" in srcs          # the official page and the press report
    off = next(e for e in ys if e.source.source_id == "uae_mof_tbonds")
    assert off.source.as_of == "2026-10-31" and "2031" in off.source.page
    assert off.confidence == Confidence.HIGH
    spread = rf.value - 0.0505
    assert -0.02 < spread < 0                                     # Aa2 sovereign: a small default spread


def test_uae_fetcher_raises_when_no_release_has_yields():
    with pytest.raises(F.Unavailable):
        F.UAETBondsLive(pages=[("https://www.wam.ae/en/x", "No numbers here. 1 November 2026", "")]).fetch(
            V.engine.FetchRequest("risk_free_local", "uae_mof_tbonds",
                                  V.records.CompanyProfile(name="X", country="AE"), {}))


def test_press_without_attribution_cannot_set_the_uae_rate():
    page = ("https://unknown-gulf-news.biz/x", "October 31, 2026. Bonds: 5.05 per cent, maturing in January 2031.", "")
    with pytest.raises(F.Unavailable):
        F.UAETBondsLive(pages=[page]).fetch(V.engine.FetchRequest(
            "risk_free_local", "uae_mof_tbonds", V.records.CompanyProfile(name="X", country="AE"), {}))


# ---------------------------------------------------------------------------------------------- Saudi Arabia
def test_saudi_risk_free_is_todays_us_rate_through_the_peg():
    a = V.research_assumptions(_fin("SAR"), company="X", country="Saudi Arabia", industry="Retail (General)",
                               fetchers=F.default_fetchers(live=False), today=TODAY)
    rf = a["risk_free"]
    us = next(e for e in rf.evidence if e.source.source_id == "us_treasury_par_curve")
    peg = next(e for e in rf.evidence if e.source.source_id == "currency_pegs")
    assert rf.method == "usd_peg" and rf.value == us.value
    assert "3.75" in peg.note and "1986" in peg.note
    assert any(f.code == "pegged_currency" for f in rf.flags)
    assert not any(f.code == "rf_fallback" for f in rf.flags)


def test_a_floating_currency_still_falls_back_to_the_inflation_differential():
    a = V.research_assumptions(_fin("NGN"), company="X", country="Nigeria", industry="Retail (General)",
                               fetchers=F.default_fetchers(live=False), today=TODAY)
    assert a["risk_free"].method == "inflation_differential"


# ---------------------------------------------------------------------------------------------- banks and insurers
def test_excess_return_and_dividend_discount_agree_by_clean_surplus():
    from engines.sheets import financial as FN
    p = FN.Params(bv0=1000.0, ke=0.2, roe=[0.25, 0.24, 0.23, 0.22, 0.21], payout=[0.4, 0.45, 0.5, 0.55, 0.6], g=0.08)
    v = FN.value(p)
    assert v["equity_value_m"] == pytest.approx(v["ddm_value_m"], rel=1e-12)
    assert v["equity_value_m"] > 1000.0                                # ROE above ke: worth more than book
    q = FN.value(FN.Params(bv0=1000.0, ke=0.2, roe=[0.15] * 5, payout=[0.5] * 5, g=0.08))
    assert q["equity_value_m"] < 1000.0                                # ROE below ke: worth less than book
    flat = FN.value(FN.Params(bv0=1000.0, ke=0.2, roe=[0.2] * 5, payout=[0.6] * 5, g=0.08))
    assert flat["equity_value_m"] == pytest.approx(1000.0)              # ROE equal to ke: worth exactly book


def test_bank_research_fades_roe_toward_the_cost_of_equity_and_sets_a_sustainable_payout():
    a = V.research_assumptions(_fin("EGP"), company="B", country="Egypt", industry="Banks (Regional)",
                               fetchers=F.default_fetchers(live=False), today=TODAY)
    assert a.route["path"] == "financial"
    roe, po, g = a["return_on_equity"], a["payout_ratio"], a["terminal_growth"].value
    ke = roe._cost_of_equity
    r0, rs = roe.value[0], roe.value[-1]
    assert abs(rs - ke) <= abs(r0 - ke) + 1e-12 and abs(rs - ke) <= 0.03 + 1e-12
    assert po.value[-1] == pytest.approx(1 - g / rs, abs=1e-6)
    assert a["beta_levered"].method == "industry_levered"
    assert "ebitda_margin" not in a.assumptions


def test_bank_workbook_recalculates_to_the_python_value(tmp_path):
    from engines.sheets import qa, scanned as SN
    res = SN.build_dcf(_fin("EGP"), tmp_path / "bank.xlsx",
                       market={"country": "Egypt", "industry": "Banks (Regional)", "market_price": 30.0})
    try:
        wb = qa.recalc_values(res["path"])
    except Exception as e:  # noqa: BLE001
        if type(e).__name__ == "Unavailable":
            pytest.skip("LibreOffice is not installed")
        raise

    def nv(n):
        sh, ref = wb.defined_names[n].attr_text.split("!")
        return wb[sh.strip("'")][ref.replace("$", "")].value
    assert nv("equity_value") == pytest.approx(res["value"]["equity_value_m"], rel=1e-9)
    assert nv("ddm_value") == pytest.approx(nv("equity_value"), rel=1e-9)
    assert wb["Checks"]["F3"].value == "OK"


# ---------------------------------------------------------------------------------------------- distress, geography
def test_a_distressed_company_is_weighted_by_altmans_default_rate(tmp_path):
    import test_valuation_engine as TE
    fin = TE._Fin({"revenue": [800, 900, 1000], "operating_income": [60, 55, 50], "da": [-30, -32, -35],
                   "interest_expense": [-70, -75, -80], "capex": [-60, -60, -60], "ppe": [400, 420, 440]})
    a = V.research_assumptions(fin, company="X", country="Egypt", industry="Apparel",
                               fetchers=F.default_fetchers(live=False), today=TODAY)
    d = a["distress_probability"]
    assert d.method == "altman_rating" and d.value == pytest.approx(0.85)      # coverage 0.62x: C, 85% (Altman)
    assert any(e.source.source_id == "altman_default_rates" and "Table 8.19" in e.source.page for e in d.evidence)
    assert any(f.code == "distress_weighted" for f in d.flags)


def test_a_healthy_company_keeps_its_going_concern_value():
    import test_valuation_engine as TE
    a = V.research_assumptions(TE._egp(), company="X", country="Egypt", industry="Apparel",
                               fetchers=F.default_fetchers(live=False), today=TODAY)
    d = a["distress_probability"]
    assert d.value == 0.0 and d.method in ("not_material", "convention")


def test_distress_weighted_value_in_the_workbook_matches_python(tmp_path):
    from engines.sheets import qa, scanned as SN
    import test_market_check as TM
    fin = TM._orwe()
    y = fin.years[-1]
    ebit = fin.value("operating_income", y) or fin.value("pretax_income", y)
    fin.cells["interest_expense"] = {yy: SN.FCell("interest_expense", yy, -abs(ebit) / 1.1, "agree", "test", page=1,
                                                  label="Finance costs") for yy in fin.years}
    # finance costs set for the test: EBIT is pre-tax profit plus these, so coverage falls to about 2x (BB)
    res = SN.build_dcf(fin, tmp_path / "d.xlsx", market={"country": "Egypt", "industry": "Furn/Home Furnishings",
                                                         "market_price": 27.5, "shares_outstanding_m": 665.107268})
    d = res["distress"]
    assert d is not None and d["probability"] >= 0.16                 # BB or worse: material
    assert d["per_share"] <= d["going_concern_per_share"] + 1e-9         # distress never adds value
    try:
        wb = qa.recalc_values(res["path"])
    except Exception as e:  # noqa: BLE001
        if type(e).__name__ == "Unavailable":
            pytest.skip("LibreOffice is not installed")
        raise

    def nv(n):
        sh, ref = wb.defined_names[n].attr_text.split("!")
        return wb[sh.strip("'")][ref.replace("$", "")].value
    assert nv("dcf_per_share") == pytest.approx(d["going_concern_per_share"], rel=1e-9)
    assert nv("dcf_per_share_distress") == pytest.approx(d["per_share"], rel=1e-9)


def test_country_premium_is_weighted_by_where_revenue_is_earned():
    import test_valuation_engine as TE
    a = V.research_assumptions(TE._egp(), company="X", country="Egypt", industry="Apparel",
                               fetchers=F.default_fetchers(live=False), today=TODAY,
                               revenue_mix={"Local": 0.6, "Germany": 0.3, "Atlantis": 0.1})
    c = a["country_risk_premium"]
    eg = F.damodaran()["countries"]["rows"]["Egypt"]["crp"]
    de = F.damodaran()["countries"]["rows"]["Germany"]["crp"]
    assert c.method == "revenue_weighted"
    assert c.value == pytest.approx(0.6 * eg + 0.3 * de + 0.1 * eg, abs=1e-6)  # Atlantis keeps the home premium
    assert any(f.code == "crp_unplaced" and "Atlantis" in f.message for f in c.flags)
