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


# ---------------------------------------------------------------------------------------------- guidance and targets
import json as _json  # noqa: E402

from engines.valuation import guidance as GD  # noqa: E402
from engines.valuation.records import SourceRef as _SR  # noqa: E402
from meshpool_harness.core.client import MockClient  # noqa: E402

REPORT = ("Revenue rose 18% in 2025. Going forward, management expects revenue to grow by 12% in 2026 as the new "
          "line ramps up. The company plans capital expenditure of EGP 1.2 billion over the next two years. "
          "We target an EBITDA margin of 16% by 2027. Our people are our strength.")


def _reply(items):
    return MockClient([{"role": "assistant", "content": _json.dumps({"items": items})}])


def test_only_forward_looking_sentences_with_numbers_are_sent():
    c = GD.candidates(REPORT)
    assert "expects revenue to grow by 12%" in c and "EBITDA margin of 16%" in c
    assert "Revenue rose 18% in 2025" not in c and "people are our strength" not in c


def test_guidance_is_kept_only_when_the_quote_and_number_are_in_the_document():
    client = _reply([
        {"metric": "revenue_growth", "value": 0.12, "unit": "pct", "period": "FY2026",
         "quote": "management expects revenue to grow by 12% in 2026"},
        {"metric": "ebitda_margin", "value": 0.20, "unit": "pct", "period": "2027",
         "quote": "We target an EBITDA margin of 16% by 2027"},                 # number not in the quote: dropped
        {"metric": "revenue_growth", "value": 0.30, "unit": "pct", "period": "",
         "quote": "revenue will triple to 30%"},                                # not in the document: dropped
    ])
    src = _SR("issuer_ir", url="https://ir.example.com/ar2025.pdf", as_of="2025-12-31", title="ar2025.pdf")
    figs = GD.guidance_from_text(REPORT, client, src, models=["m"])
    assert [(k, f.value) for k, f in figs] == [("revenue_growth", 0.12)]
    assert "“management expects revenue to grow by 12% in 2026”" in figs[0][1].note
    assert figs[0][1].confidence == Confidence.MEDIUM


def test_guidance_becomes_citable_evidence_on_the_assumption():
    import test_valuation_engine as TE
    from engines.valuation import review as RV
    a = V.research_assumptions(TE._egp(), company="X", country="Egypt", industry="Apparel",
                               fetchers=F.default_fetchers(live=False), today=TODAY)
    f = Figure(0.12, "pct", _SR("issuer_ir", url="https://ir.example.com/ar.pdf", as_of="2025-12-31"),
               confidence=Confidence.MEDIUM, note="management guidance, revenue growth (FY2026): “...”")
    rows = GD.attach(a, [("revenue_growth", f)])
    assert rows and f in a["revenue_growth"].evidence
    assert any(x.code == "guidance" for x in a["revenue_growth"].flags)
    _, ev = RV.material(a)
    assert any(fig is f for _, fig in ev.values())                            # the analyst and reviewer can cite it


def test_broker_targets_are_verified_rated_and_recent():
    pages = {
        "https://www.reuters.com/x": {"text": "December 1, 2026. EFG Hermes raised its target price for Oriental "
                                              "Weavers to EGP 34.5 per share, the broker said in a note.",
                                      "date": "2026-12-01"},
        "https://old-news.example/x": {"text": "January 3, 2025. CI Capital set a fair value of EGP 20 for Oriental "
                                               "Weavers, according to the note.", "date": "2025-01-03"},
    }
    client = MockClient([
        {"role": "assistant", "content": _json.dumps({"items": [
            {"broker": "EFG Hermes", "target": 34.5, "currency": "EGP", "date": "2026-12-01",
             "quote": "EFG Hermes raised its target price for Oriental Weavers to EGP 34.5 per share"}]})},
        {"role": "assistant", "content": _json.dumps({"items": [
            {"broker": "CI Capital", "target": 20, "currency": "EGP", "date": "2025-01-03",
             "quote": "CI Capital set a fair value of EGP 20 for Oriental Weavers"}]})},
    ])
    t = GD.broker_targets("Oriental Weavers", client, search=lambda q, n=8: [{"url": u} for u in pages],
                          fetch=lambda u: pages[u], today=TODAY, models=["m"])
    assert [(x["broker"], x["target"]) for x in t] == [("EFG Hermes", 34.5)]  # the 2025 one is too old
    assert "press" in t[0]["rating"]
    assert "cross-check, not used in the model" in GD.targets_summary(t, "EGP")


class _Gateway:
    """A model endpoint that refuses any request mentioning a person's name, and answers the rest from a table."""
    def __init__(self, answers):
        self.answers, self.calls = answers, 0

    def chat(self, model, messages, **kw):
        self.calls += 1
        text = messages[-1]["content"]
        if "Jane Doe" in text:
            raise RuntimeError("HTTP 400: the request was rejected as invalid")
        items = [it for key, it in self.answers if key in text]
        return {"choices": [{"message": {"content": _json.dumps({"items": items})}}]}


def test_a_revenue_target_becomes_implied_growth_and_a_refused_sentence_is_retried_without_the_name():
    text = ("Acme Carpets, the maker chaired by Jane Doe, now expects revenue of EGP29 billion for the year 2026.\n"
            "The company targets an EBITDA margin of 17% next year.")
    gw = _Gateway([("EGP29 billion", {"metric": "revenue", "value": 29e9, "unit": "amount", "period": "FY2026",
                                       "quote": "now expects revenue of EGP29 billion for the year 2026"}),
                   ("17%", {"metric": "ebitda_margin", "value": 0.17, "unit": "pct", "period": "FY2027",
                            "quote": "targets an EBITDA margin of 17% next year"})])
    figs = GD.guidance_from_text(text, gw, _SR("issuer_ir", url="https://ir.acme.example/p.pdf"), models=["m"])
    assert sorted(k for k, _ in figs) == ["ebitda_margin", "revenue_growth"]
    assert gw.calls <= GD.MAX_CALLS

    class _Set:
        checks: dict = {}

        def get(self, k):
            return None
    rows = GD.attach(_Set(), figs, base_revenue=24.29e9)
    g = next(r for r in rows if r["key"] == "revenue_growth")
    assert g["value"] == pytest.approx(29 / 24.29 - 1, abs=1e-6) and "implied growth" in g["note"]
    # without a base revenue the level stays out of the growth evidence
    assert next(r for r in GD.attach(_Set(), figs) if r["unit"] == "num")["key"] == ""


# ---------------------------------------------------------------------------------------------- revenue by geography
from engines.valuation import segments as SG  # noqa: E402

NOTE = ("Notes to the consolidated financial statements\n"
        "34. Segment information\n"
        "Geographical information. Revenue by geographical market for the year ended 31 December 2025 (EGP 000):\n"
        "Egypt 7,250,400 6,100,200\n"
        "Europe 9,811,000 8,002,300\n"
        "North America 4,903,300 4,450,100\n"
        "Gulf countries 1,210,000 990,000\n"
        "Other export markets 1,115,300 870,400\n"
        "Total revenue 24,290,000 20,413,000\n"
        "35. Related parties\nThe company paid 1,234 to a related party.")


def _seg_client(items, total=None, year=2025):
    return MockClient([{"role": "assistant", "content": _json.dumps({"year": year, "items": items, "total": total})}])


def test_segment_passages_keep_the_geographic_note_and_drop_the_rest():
    p = SG.passages(NOTE)
    assert "Europe 9,811,000" in p and "Gulf countries" in p


def test_revenue_split_is_verified_and_feeds_the_country_premium():
    items = [{"region": "Egypt", "amount": 7250400, "quote": "Egypt 7,250,400 6,100,200"},
             {"region": "Europe", "amount": 9811000, "quote": "Europe 9,811,000 8,002,300"},
             {"region": "North America", "amount": 4903300, "quote": "North America 4,903,300 4,450,100"},
             {"region": "Gulf countries", "amount": 1210000, "quote": "Gulf countries 1,210,000 990,000"},
             {"region": "Other export markets", "amount": 1115300, "quote": "Other export markets 1,115,300 870,400"},
             {"region": "Japan", "amount": 500000, "quote": "Japan 500,000"},                 # not in the note: dropped
             {"region": "Total", "amount": 24290000, "quote": "Total revenue 24,290,000"}]    # a total: dropped
    got = SG.from_text(NOTE, _seg_client(items, {"amount": 24290000, "quote": "Total revenue 24,290,000 20,413,000"}),
                       _SR("issuer_ir", url="https://ir.example.com/ar.pdf"), revenue=24290000, models=["m"])
    assert set(got["mix"]) == {"Egypt", "Europe", "North America", "Gulf countries", "Other export markets"}
    assert got["mix"]["Europe"] == pytest.approx(9811000 / 24290000, abs=1e-6)
    assert got["checks"]["gap_to_revenue"] == pytest.approx(0.0, abs=1e-9) and got["year"] == 2025
    assert all("segment note" in f.note for f in got["figures"])
    import test_valuation_engine as TE
    a = V.research_assumptions(TE._egp(), company="X", country="Egypt", industry="Apparel",
                               fetchers=F.default_fetchers(live=False), today=TODAY, revenue_mix=got["mix"])
    c = a["country_risk_premium"]
    rg = F.damodaran()["regions"]["rows"]
    eg = F.damodaran()["countries"]["rows"]["Egypt"]["crp"]
    want = sum(got["mix"][k] * v for k, v in (("Egypt", eg), ("Europe", rg["Western Europe"]["crp"]),
                                              ("North America", rg["North America"]["crp"]),
                                              ("Gulf countries", rg["Middle East"]["crp"]),
                                              ("Other export markets", rg["Global"]["crp"])))
    assert c.value == pytest.approx(want, abs=1e-6) and c.value < eg
    assert any(f.code == "crp_export_unspecified" for f in c.flags)


def test_parts_that_overshoot_the_stated_total_are_not_trusted_and_a_shortfall_is_unallocated():
    rows = [{"region": "Egypt", "amount": 7250400, "quote": "Egypt 7,250,400 6,100,200"},
            {"region": "Europe", "amount": 9811000, "quote": "Europe 9,811,000 8,002,300"}]
    tot = {"amount": 24290000, "quote": "Total revenue 24,290,000 20,413,000"}
    got = SG.from_text(NOTE, _seg_client(rows, tot), _SR("issuer_ir"), models=["m"])
    assert got["mix"]["Unallocated"] == pytest.approx(1 - (7250400 + 9811000) / 24290000, abs=1e-6)
    over = rows + [{"region": "Egypt prior", "amount": 6100200, "quote": "Egypt 7,250,400 6,100,200"},
                   {"region": "Europe prior", "amount": 8002300, "quote": "Europe 9,811,000 8,002,300"},
                   {"region": "NA", "amount": 4903300, "quote": "North America 4,903,300 4,450,100"}]
    assert SG.from_text(NOTE, _seg_client(over, tot), _SR("issuer_ir"), models=["m"]) is None


def test_no_split_in_the_document_gives_none():
    assert SG.from_text("Revenue rose. The board met four times.", _seg_client([]), _SR("issuer_ir"),
                        models=["m"]) is None


def test_regions_and_exports_map_to_damodarans_regional_averages():
    assert F.region_of("Europe") == "Western Europe" and F.region_of("GCC countries") == "Middle East"
    assert F.region_of("صادرات") == "Global" and F.region_of("Export sales") == "Global"
    assert F.region_of("Egypt") == ""


def test_a_scanned_segment_note_is_read_from_the_pages_already_read():
    from meshpool_harness import scanread as SR
    c = lambda v: SR.Cell(reads={"vision": v}, pick=v, status="agree")  # noqa: E731
    pg = SR.PageData(index=33, kind="notes", title="34. Segment information - revenue by geographical market",
                     rows=[SR.RowData("Local sales", [c("7,250,400"), c("6,100,200")]),
                           SR.RowData("Export sales", [c("17,039,600"), c("14,312,800")])])
    t = SG.pages_text([pg])
    assert "Local sales 7,250,400 6,100,200" in t and "[page 34]" in t
    items = [{"region": "Local", "amount": 7250400, "quote": "Local sales 7,250,400 6,100,200"},
             {"region": "Export", "amount": 17039600, "quote": "Export sales 17,039,600 14,312,800"}]
    got = SG.from_file("/nonexistent.pdf", _seg_client(items), _SR("issuer_ir"), pages=[pg], models=["m"])
    assert got["mix"] == pytest.approx({"Local": 7250400 / 24290000, "Export": 17039600 / 24290000})


def test_shares_in_the_management_discussion_count_and_the_rest_of_an_export_share_is_local():
    text = ("Management discussion. The company continues to expand abroad, exporting 64% of its revenues in 2025 "
            "to over 130 countries. Europe accounted for 20% of international revenues.")
    items = [{"region": "International", "amount": None, "share": 0.64, "quote": "exporting 64% of its revenues"},
             {"region": "Europe", "amount": None, "share": 0.5, "quote": "Europe accounted for 20%"}]  # 50% not quoted
    got = SG.from_text(text, _seg_client(items), _SR("issuer_ir"), models=["m"])
    assert got["mix"] == pytest.approx({"International": 0.64, "Local": 0.36})


# ---------------------------------------------------------------------------------------------- the release gate
def _params(**kw):
    from engines.sheets import market_check as MC
    base = dict(rb=1000.0, g=0.08, m=0.25, da=0.04, capex=0.06, nwc=0.10, tax=0.25, gt=0.03, debt=200.0, cash=100.0,
                shares=100.0, rf=0.045, bu=0.9, erp=0.05, kd=0.06, dw=0.2, n=5, fade=1.0, gtf=0.03, dm=0.0,
                dcx=-0.015)
    base.update(kw)
    return MC.Params(**base)


def test_a_coherent_model_passes_the_gate():
    from engines.valuation import gate as GT
    g = GT.evaluate(_params())
    assert g["passed"], g["block"]
    assert GT.EXIT_MULTIPLE[0] <= g["metrics"]["implied_exit_multiple"] <= GT.EXIT_MULTIPLE[1]


def test_the_gate_blocks_what_an_md_would_refuse_and_cannot_be_talked_past():
    from engines.valuation import gate as GT
    starved = GT.evaluate(_params(capex=0.20, dcx=0.0))                     # capex eats the terminal year
    assert not starved["passed"] and {"terminal_fcf"} <= {x["code"] for x in starved["block"]}
    wasteful = GT.evaluate(_params(capex=0.10, dcx=0.0))                    # reinvests far beyond its growth
    assert any(x["code"] in ("ronic", "exit_multiple") for x in wasteful["block"])
    unread = GT.evaluate(_params(), extras={"bridge_unread": ["Debt"], "review_score": 4, "missing": ["beta_unlevered"]})
    assert {"bridge", "review", "inputs"} <= {x["code"] for x in unread["block"]} and unread["score"] < 50
    apart = GT.evaluate(_params(), extras={"per_share": 10.0, "per_share_exit": 30.0})
    assert any(x["code"] == "methods" for x in apart["block"])


def test_the_terminal_year_is_made_a_steady_state_at_a_return_equal_to_the_cost_of_capital():
    import test_valuation_engine as TE
    from engines.valuation import derive as DV, rules as RU
    a = V.research_assumptions(TE._egp(), company="X", country="Egypt", industry="Apparel",
                               fetchers=F.default_fetchers(live=False), today=TODAY)
    ss = DV.steady_state(a, 5)
    w, g = RU._wacc_terminal(a), a["terminal_growth"].value      # the perpetuity's rate: any premium fade in
    m, da, t, nwc = a["ebitda_margin"].path[-1], a["da_pct_revenue"].value, a["tax_rate"].value, a["nwc_pct_revenue"].value
    need = g / w * (m - da) * (1 - t)
    assert ss is not None
    assert a["capex_pct_revenue"].path[-1] == pytest.approx(max(da, da + need - nwc * g / (1 + g)), abs=2e-6)
    assert a["capex_pct_revenue"].path[-1] >= da


def test_the_perpetuity_ties_up_working_capital_at_terminal_growth_even_without_a_fade():
    from engines.sheets import market_check as MC
    p = _params(fade=0.0, g=0.20, gt=0.03)                  # the last year still grows at 20%
    r = MC._rev(p, p.g, p.n)
    k = (p.m + p.dm) - p.tax * max(0.0, p.m + p.dm - p.da) - (p.capex + p.dcx)
    assert MC.terminal_fcf(p) == pytest.approx(r * k - p.nwc * r * p.gt / (1 + p.gt), rel=1e-12)
    faded = _params()                                       # with the fade the last year already grows at g
    assert MC.terminal_fcf(faded) == pytest.approx(MC._fcf(faded, faded.g, faded.m, faded.n), rel=1e-9)


def test_each_year_is_discounted_at_its_own_rate_moving_to_the_terminal_wacc():
    import math
    from engines.sheets import market_check as MC
    p = _params(rft=0.02)                                   # the long-run rate 2.5 points under today's
    w, wt = p.wacc, p.wacc_t
    rates = [math.exp(math.log(1 + w) + (math.log(1 + wt) - math.log(1 + w)) * (t - 1) / (p.n - 1)) - 1
             for t in range(1, p.n + 1)]
    df, acc = [], 1.0
    for t, rt in enumerate(rates, start=1):
        df.append(acc / (1 + rt) ** (1 - p.mid / 2))
        acc /= 1 + rt
    for t in range(1, p.n + 1):
        assert math.exp(-MC.disc_exp(p, t, w)) == pytest.approx(df[t - 1], rel=1e-12)
    flat = _params()
    assert math.exp(-MC.disc_exp(flat, 3, flat.wacc)) == pytest.approx((1 + flat.wacc) ** -(3 - flat.mid / 2), rel=1e-12)


def test_a_reason_cannot_make_a_wide_methods_gap_ready():
    from engines.valuation import gate as GT
    p = _params()
    ps = 10.0
    for reason in ("x", "Egypt is risky."):
        g = GT.evaluate(p, extras={"per_share": ps, "per_share_exit": ps / 0.66, "sector_multiple": 30.0,
                                   "reasons": {"methods": reason}})
        assert any(r["code"] == "methods_reasoned" for r in g["review"]), g
        assert g["status"] == "draft"


def test_a_capex_solve_over_one_and_a_half_points_is_reviewed():
    from engines.valuation import gate as GT

    class A:
        checks = {"steady_state": {"changed": True, "was": 0.067, "capex_end": 0.0477}}

        def get(self, k):
            return None
    g = GT.evaluate(_params(), aset=A())
    assert any(r["code"] == "capex_solve" for r in g["review"])
