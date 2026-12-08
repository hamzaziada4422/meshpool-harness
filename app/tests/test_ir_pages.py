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


def test_seeds_and_guessed_paths():
    assert IR.seed_urls("EFID.CA") == ["https://ir.edita.com.eg/en/results-center"]
    g = IR.seed_urls("XYZ.CA", "www.example.com.eg")
    assert g[0] == "https://www.example.com.eg/en/results-center" and len(g) == len(IR.GUESS_PATHS)


def test_pack_resolves_the_latest_actuals_from_the_results_page_without_any_search():
    def fetch(url):
        if url == "https://ir.edita.com.eg/en/results-center":
            return {"text": "Results Center", "links": load("edita_results_center.json")}
        return {"text": ""}
    boom = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("search is down"))  # noqa: E731
    src = RP.Sources(search=boom, fetch=fetch, news=boom, sec_json=boom, locate=boom)
    p = RP.build("Edita Food Industries", ticker="EFID.CA", country="EG", currency="EGP", sources=src, today=TODAY)
    fr = p.freshness()
    assert fr["labels"]["annual"].startswith("FY2025") and fr["labels"]["interim"].startswith("9M FY2026") and not fr["stale"]
    assert p.get("earnings_releases") and p.get("filings")


def _build(ticker, name, page, fixture):
    def fetch(url):
        return {"text": "x", "links": load(fixture)} if url == page else {"text": ""}
    boom = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("search is down"))  # noqa: E731
    src = RP.Sources(search=boom, fetch=fetch, news=boom, sec_json=boom, locate=boom)
    return RP.build(name, ticker=ticker, country="EG", currency="EGP", sources=src, today=TODAY)


def test_orwe_and_juhayna_resolve_without_search():
    o = _build("ORWE.CA", "Oriental Weavers", "https://orientalweavers.com/en/investors/results", "orwe_results.json")
    assert o.freshness()["newest_actual"]["end"] == "2026-09-30" and o.get("earnings_releases")
    j = _build("JUFO.CA", "Juhayna Food Industries", "https://www.juhayna.com/financial-statements/", "juhayna_financial_statements.json")
    fr = j.freshness()
    assert fr["labels"]["annual"].startswith("FY2025") and fr["labels"]["interim"].startswith("9M FY2026") and not fr["stale"]
    assert any("upload month" in f.text for f in j.get("filings")) or any(f.period == "2026-09-30" for f in j.get("filings"))


def _unseen(ticker, name):
    """No SEEDS entry, no search, no locator: only the ticker's profile page and the company's own site."""
    pages = json.loads((FX / "unseen_names.json").read_text())["pages"]
    asked = []

    def fetch(url):
        asked.append(url)
        pg = pages.get(url)
        return {"text": pg["text"], "links": pg["links"]} if pg else {"text": ""}
    boom = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("search is down"))  # noqa: E731
    src = RP.Sources(search=boom, fetch=fetch, news=boom, sec_json=boom, locate=boom)
    assert IR.seed_urls(ticker) == [] or ticker.split(".")[0] not in IR.SEEDS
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


def test_script_filled_results_pages_are_read_after_rendering():
    """Live on the Mac the app's plain fetch returned these pages with text but no links (lists filled by script)."""
    pages = json.loads((FX / "unseen_names.json").read_text())["pages"]
    scripted = ("https://ir.te.eg/en/FinancialInformation/FinancialStatements", "https://ir.te.eg/en/FinancialInformation/QuarterlyResults",
                "https://talaatmoustafa.com/investor-relations/")
    rendered = []

    def fetch(url):
        pg = pages.get(url)
        if not pg:
            return {"text": ""}
        return {"text": pg["text"] + " board of directors " * 12, "links": [] if url in scripted else pg["links"]}

    def render(url):
        rendered.append(url)
        return {"text": pages[url]["text"], "links": pages[url]["links"]} if url in pages else None
    boom = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("search is down"))  # noqa: E731
    src = RP.Sources(search=boom, fetch=fetch, news=boom, sec_json=boom, locate=boom, render=render)
    te = RP.build("Telecom Egypt", ticker="ETEL.CA", country="EG", currency="EGP", sources=src, today=TODAY)
    assert te.freshness()["newest_actual"]["end"] == "2026-09-30" and any("ir.te.eg" in f.url for f in te.get("filings"))
    assert any(t[0] == "ir:rendered" for t in te.tried)
    tm = RP.build("Talaat Moustafa Group", ticker="TMGH.CA", country="EG", currency="EGP", sources=src, today=TODAY)
    assert tm.freshness()["labels"]["interim"].startswith("9M FY2026")
    assert len(rendered) <= 8


def test_interim_label_counts_from_the_fiscal_year_end_even_when_the_annual_is_old():
    p = RP.Pack(company="X", ticker="X.CA")
    p.add(RP.Fact(section="filings", text="Annual report 2023", url="u1", date="2024-03-01", period="2023-12-31", kind="annual", tier=1, quote="q"))
    p.add(RP.Fact(section="earnings_releases", text="3Q 2026 Earnings Release", url="u2", date="2026-11-01", period="2026-09-30", kind="presentation", tier=1, quote="q"))
    fr = p.freshness()
    assert fr["labels"]["interim"].startswith("9M FY2026") and fr["annual_behind"]


def test_missing_renderer_is_logged_not_skipped():
    """Mac probe: ir.te.eg statements page = 320 chars of text ('Loading..'), 0 links, so without a renderer nothing is read."""
    long = "Financial Statements Loading.. Q1 2026 EAS Consolidated Statement " * 6

    def fetch(url):
        if url == "https://ir.te.eg/en/":
            return {"text": long, "links": [("Financial Statements", "https://ir.te.eg/en/FinancialInformation/FinancialStatements")]}
        if url == "https://ir.te.eg/en/FinancialInformation/FinancialStatements":
            return {"text": long, "links": []}
        if "stockanalysis" in url:
            return {"text": "Website | [te.eg](https://www.te.eg/)", "links": []}
        return {"text": ""}

    def no_render(url):
        raise RuntimeError("page renderer unavailable (Playwright or its Chromium missing)")
    boom = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("down"))  # noqa: E731
    src = RP.Sources(search=boom, fetch=fetch, news=boom, sec_json=boom, locate=boom, render=no_render)
    p = RP.build("Telecom Egypt", ticker="ETEL.CA", country="EG", currency="EGP", sources=src, today=TODAY)
    assert any(t[0].startswith("ir-render") and "renderer unavailable" in t[2] for t in p.tried)
    assert any("renderer is unavailable" in g["reason"] for g in p.gaps)
