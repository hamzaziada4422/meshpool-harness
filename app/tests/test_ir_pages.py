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
