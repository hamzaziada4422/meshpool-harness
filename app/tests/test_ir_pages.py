"""Results-page parsing for EGX issuers, from pages captured live on 8 Dec 2026 (tests/fixtures/egx). No network."""
import datetime as dt
import json
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))

from engines.valuation import ir_pages as IR  # noqa: E402
from engines.valuation import research_pack as RP  # noqa: E402

FX = Path(__file__).parent / "fixtures" / "egx"
TODAY = dt.date(2026, 12, 8)


def load(name):
    return [tuple(x) for x in json.loads((FX / name).read_text())["links"]]


def test_edita_results_center_gives_fy2025_and_9m_2026():
    docs = IR.parse_links(load("edita_results_center.json"), TODAY)
    ann, inter = IR.latest(docs, "annual"), IR.latest(docs, "interim")
    rel = IR.latest(docs, "release")
    assert ann["period"] == "2025-12-31" and "4Q2025" in ann["title"] and ann["basis"] == "IFRS"
    assert inter["period"] == "2026-09-30" and "3Q2026" in inter["title"]
    assert rel["period"] == "2026-09-30" and rel["url"].endswith("Edita-3Q2026-Earnings-Release-E-v2.pdf")


def test_orwe_results_page_gives_releases_and_skips_the_exchange_home_link():
    docs = IR.parse_links(load("orwe_results.json"), TODAY)
    assert all("egx.com.eg" not in d["url"] for d in docs)
    r = IR.latest(docs, "release")
    assert r["period"] == "2026-09-30" and r["title"] == "3Q 2026 Earnings Release"
    assert any(d["period"] == "2025-12-31" and d["kind"] == "release" for d in docs)       # 4Q 2025 release = FY2025


def test_juhayna_periods_come_from_file_names_and_upload_months():
    docs = IR.parse_links(load("juhayna_financial_statements.json"), TODAY)
    by = {(d["period"], d["kind"]): d for d in docs}
    q3 = by[("2026-09-30", "interim")]
    assert q3["lang"] == "en" and q3["period_how"] in ("file", "upload month")
    q2 = by[("2026-06-30", "interim")]                       # FS-English-Consolidated.pdf uploaded 2026/08: inferred
    assert q2["period_how"] == "upload month" and q2["url"].endswith("FS-English-Consolidated.pdf")
    fy = by[("2025-12-31", "annual")]                        # JFI-English-Cons-FS-YE-2025.pdf uploaded 2026/03
    assert fy["lang"] == "en" and fy["url"].endswith("JFI-English-Cons-FS-YE-2025.pdf")
    assert not any(d["lang"] == "ar" for d in docs if (d["period"], d["kind"], d["scope"]) in {(x["period"], x["kind"], x["scope"]) for x in docs if x["lang"] == "en"})


def test_no_company_address_is_written_in_the_code_and_a_found_page_is_remembered(tmp_path, monkeypatch):
    """The Egypt-only SEEDS table is gone: a results page found by discovery is remembered per listing instead."""
    assert not hasattr(IR, "SEEDS")
    monkeypatch.setenv("MH_NETCACHE", "1")
    monkeypatch.setenv("MH_NETCACHE_DIR", str(tmp_path / "net"))
    assert IR.seed_urls("EFID.CA") == []
    g = IR.seed_urls("XYZ.CA", "www.example.com.eg")
    assert g[0] == "https://www.example.com.eg/en/results-center" and len(g) == len(IR.GUESS_PATHS)
    IR.remember("EFID.CA", "https://ir.edita.com.eg/en/results-center")
    assert IR.seed_urls("EGX:EFID") == ["https://ir.edita.com.eg/en/results-center"]


def test_profile_pages_for_any_market():
    assert IR.profile_url("EFID.CA", "Egypt") == "https://stockanalysis.com/quote/egx/EFID/company/"
    assert IR.profile_url("2280", "Saudi Arabia") == "https://stockanalysis.com/quote/tadawul/2280/company/"
    assert IR.profile_url("BN", "France") == "https://stockanalysis.com/quote/epa/BN/company/"
    assert IR.profile_url("KHC", "US") == "https://stockanalysis.com/stocks/khc/company/"
    assert IR.profile_url("BIMBOA", "Mexico") == ""              # no profile pages there: the website is searched
    res = [{"url": "https://www.marketscreener.com/quote/stock/GRUPO-BIMBO/"}, {"url": "https://www.grupobimbo.com/en/investors"}]
    assert IR.website_from_search(res, "Grupo Bimbo") == "https://www.grupobimbo.com"


def _profile(ticker, website):
    return f"https://stockanalysis.com/quote/egx/{ticker}/company/", {"text": f"Website | [{website}](https://{website}/)"}


def test_pack_resolves_the_latest_actuals_from_the_results_page_without_any_search():
    prof, page = _profile("EFID", "edita.com.eg")

    def fetch(url):
        if url == prof:
            return page
        if url == "https://ir.edita.com.eg/en/results-center":
            return {"text": "Results Center", "links": load("edita_results_center.json")}
        return {"text": ""}
    boom = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("search is down"))  # noqa: E731
    src = RP.Sources(search=boom, fetch=fetch, news=boom, sec_json=boom, locate=boom)
    p = RP.build("Edita Food Industries", ticker="EFID.CA", country="EG", currency="EGP", sources=src, today=TODAY)
    fr = p.freshness()
    assert fr["labels"]["annual"].startswith("FY2025") and fr["labels"]["interim"].startswith("9M FY2026") and not fr["stale"]
    assert p.get("earnings_releases") and p.get("filings")


def _build(ticker, name, page, fixture, website):
    prof, pp = _profile(ticker.split(".")[0], website)

    def fetch(url):
        if url == prof:
            return pp
        return {"text": "x", "links": load(fixture)} if url == page else {"text": ""}
    boom = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("search is down"))  # noqa: E731
    src = RP.Sources(search=boom, fetch=fetch, news=boom, sec_json=boom, locate=boom)
    return RP.build(name, ticker=ticker, country="EG", currency="EGP", sources=src, today=TODAY)


def test_orwe_and_juhayna_resolve_without_search():
    o = _build("ORWE.CA", "Oriental Weavers", "https://orientalweavers.com/en/investors/results", "orwe_results.json",
               "orientalweavers.com")
    assert o.freshness()["newest_actual"]["end"] == "2026-09-30" and o.get("earnings_releases")
    j = _build("JUFO.CA", "Juhayna Food Industries", "https://www.juhayna.com/financial-statements/",
               "juhayna_financial_statements.json", "www.juhayna.com")
    fr = j.freshness()
    assert fr["labels"]["annual"].startswith("FY2025") and fr["labels"]["interim"].startswith("9M FY2026") and not fr["stale"]
    assert any("upload month" in f.text for f in j.get("filings")) or any(f.period == "2026-09-30" for f in j.get("filings"))


def _unseen(ticker, name):
    """No remembered page, no search, no locator: only the ticker's profile page and the company's own site."""
    pages = json.loads((FX / "unseen_names.json").read_text())["pages"]
    asked = []

    def fetch(url):
        asked.append(url)
        pg = pages.get(url)
        return {"text": pg["text"], "links": pg["links"]} if pg else {"text": ""}
    boom = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("search is down"))  # noqa: E731
    src = RP.Sources(search=boom, fetch=fetch, news=boom, sec_json=boom, locate=boom)
    assert IR.seed_urls(ticker) == []
    return RP.build(name, ticker=ticker, country="EG", currency="EGP", sources=src, today=TODAY), asked


def test_telecom_egypt_found_from_ticker_via_profile_website_and_ir_subdomain():
    p, asked = _unseen("ETEL.CA", "Telecom Egypt")
    assert asked[0].startswith("https://stockanalysis.com/quote/egx/ETEL")
    assert any(u.startswith("https://ir.te.eg/") for u in asked)
    fr = p.freshness()
    assert fr["newest_actual"]["end"] == "2026-09-30" and not fr["stale"]
    assert any("ir.te.eg" in f.url for f in p.get("filings") + p.get("earnings_releases"))
    assert not any("Transcript" in f.url or "Fact_Book" in f.url for f in p.get("filings") + p.get("earnings_releases"))


def test_talaat_moustafa_found_from_ticker_via_company_site_investor_link():
    p, asked = _unseen("TMGH.CA", "Talaat Moustafa Group")
    assert any(u.startswith("https://talaatmoustafa.com/") for u in asked)
    docs = p.get("filings") + p.get("earnings_releases")
    assert docs and all("talaatmoustafa.com/" in f.url for f in docs)
    assert p.freshness()["newest_actual"] is not None
