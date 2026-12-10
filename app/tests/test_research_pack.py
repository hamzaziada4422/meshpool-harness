"""The pre-DCF research pack: readers, collectors with canned sources, gates, projection checks. No network, no model."""
import datetime as dt
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))

from engines.valuation import research_pack as RP  # noqa: E402

TODAY = dt.date(2026, 12, 8)

RELEASE = ("Autodesk reports third quarter results. For fiscal 2027, the company expects total revenue between $7.15 billion "
           "and $7.20 billion. Full-year non-GAAP operating margin is expected to be 36% to 37%. The company now expects "
           "free cash flow of approximately $2.30 billion. Consensus calls for revenue of $7.1 billion.")
TRANSCRIPT = ("Operator: Welcome to the call. " + "Filler sentence about the quarter that goes on for a while. " * 40 +
              "We are on track to deliver net revenue retention of 101% this year. We expect billings to grow in the second half "
              "as demand stays healthy across the pipeline. Going forward we see tailwinds from the new pricing model.")
BROKER_NOTE = ("Morgan Stanley raised its price target on Autodesk to $345 from $320 and kept an overweight rating. "
               "Goldman Sachs set a target price of $310 with a neutral rating. Analysts expect revenue of $7.12 billion for fiscal 2027.")


def fake_sec(url):
    if url.endswith("company_tickers.json"):
        return {"0": {"cik_str": 769397, "ticker": "ADSK", "title": "AUTODESK, INC."}}
    if "submissions" in url:
        return {"filings": {"recent": {
            "form": ["8-K", "10-Q", "10-K", "8-K"], "accessionNumber": ["0001-26-000009", "0001-26-000008", "0001-26-000001", "0001-26-000010"],
            "primaryDocument": ["a.htm", "q.htm", "k.htm", "b.htm"], "filingDate": ["2026-11-25", "2026-12-01", "2026-03-01", "2026-11-01"],
            "reportDate": ["2026-11-25", "2026-10-31", "2026-01-31", ""], "items": ["2.02,9.01", "", "", "5.02,2.05"],
            "primaryDocDescription": ["", "", "", ""]}}}
    if url.endswith("index.json"):
        return {"directory": {"item": [{"name": "ex99.htm"}, {"name": "a.htm"}]}}
    raise AssertionError(url)


def fake_fetch(url):
    if "ex99" in url:
        return {"text": RELEASE}
    if "transcript" in url:
        return {"text": TRANSCRIPT, "date": "2026-11-26"}
    if "broker" in url:
        return {"text": BROKER_NOTE, "date": "2026-12-02"}
    return {"text": ""}


def fake_search(q, n=8):
    if "transcript" in q:
        return [{"url": "https://x.example/adsk-q3-transcript", "title": "Autodesk Q3 2027 earnings call transcript", "description": ""}]
    return [{"url": "https://y.example/broker-note", "title": "Autodesk analysts", "description": "Autodesk price target news"}]


def fake_news(q, n=12):
    return [{"title": "Autodesk raises full-year outlook after strong quarter", "url": "https://n.example/1", "snippet": "Reuters, Tue, 24 Nov 2026 10:00", "date": "Tue, 24 Nov 2026 10:00:00 GMT"},
            {"title": "Autodesk faces investigation over sales practices", "url": "https://n.example/2", "snippet": "WSJ, Mon, 02 Nov 2026 10:00", "date": "Mon, 02 Nov 2026 10:00:00 GMT"},
            {"title": "Autodesk CEO to step down", "url": "https://n.example/3", "snippet": "FT, Fri, 30 Oct 2026 10:00", "date": "Fri, 30 Oct 2026 10:00:00 GMT"},
            {"title": "Unrelated company hits record", "url": "https://n.example/4", "snippet": "AP, Fri, 30 Oct 2026", "date": "Fri, 30 Oct 2026"},
            {"title": "Autodesk 2019 note", "url": "https://n.example/5", "snippet": "AP, Fri, 01 Mar 2019", "date": "Fri, 01 Mar 2019"}]


def sources(**kw):
    return RP.Sources(search=fake_search, fetch=fake_fetch, news=fake_news, sec_json=fake_sec, **kw)


def test_read_guidance_range_point_and_quote():
    g = RP.read_guidance(RELEASE, "u", "pub", "2026-11-25")
    by = {f.kind: f for f in g}
    assert by["revenue"].low == 7150 and by["revenue"].high == 7200 and by["revenue"].unit == "m"
    assert by["operating_margin"].low == 0.36 and by["operating_margin"].high == 0.37
    assert by["free_cash_flow"].low == by["free_cash_flow"].high == 2300
    assert all(f.quote and f.quote in RELEASE for f in g)          # every figure carries words found in the page


def test_read_targets_needs_a_broker_and_skips_years():
    t = RP.read_targets(BROKER_NOTE, "u", "p", "2026-12-02")
    assert {(f.broker, f.value) for f in t} == {("Morgan Stanley", 345.0), ("Goldman Sachs", 310.0)}
    assert all(f.value != 2026 for f in RP.read_targets("Morgan Stanley set a price target of 2026 for the shares in its note.", "u"))
    r = RP.read_ratings(BROKER_NOTE, "u", "p", "2026-12-02")
    assert any(f.broker == "Morgan Stanley" and f.kind == "overweight" for f in r)


def test_read_consensus_and_kpis():
    c = RP.read_consensus(RELEASE, "u", "p", "d")
    assert c and c[0].kind == "revenue" and c[0].value == 7100
    k = RP.read_kpis(TRANSCRIPT, "u", "p", "d")
    assert any("net revenue retention" in f.kind and abs(f.value - 1.01) < 1e-9 for f in k)


def test_build_us_pack_end_to_end():
    p = RP.build("Autodesk", ticker="ADSK", country="US", currency="USD", sources=sources(), today=TODAY)
    assert {f.kind for f in p.get("filings")} == {"10-K", "10-Q"}
    assert p.get("earnings_releases") and p.get("earnings_releases")[0].publisher == "SEC EDGAR"
    ev = " ".join(f.text for f in p.get("events"))
    assert "8-K item 5.02" in ev and "8-K item 2.05" in ev
    assert len(p.get("news")) == 3                                    # unrelated and 2019 items dropped
    assert any("investigation" in r["text"] for r in p.risks())
    a = {x["metric"]: x for x in p.guidance_anchors()}
    assert a["revenue"]["low"] == 7150 and a["revenue"]["url"].endswith("ex99.htm")
    t = p.analyst_targets()
    assert t["n"] == 2 and t["low"] == 310 and t["high"] == 345 and t["median"] == 327.5 and t["currency"] == "USD"
    assert p.ratings()["buy"] >= 1
    assert any(f.kind == "commentary" for f in p.get("transcripts")) and any(f.kind == "transcript" for f in p.get("transcripts"))
    assert p.coverage()["passes"], p.gate_message()
    for s in RP.SECTIONS:                                             # nothing unsourced, and dates where the page gave one
        for f in p.get(s):
            assert f.url, (s, f)


def test_check_projection_against_guidance_and_street():
    p = RP.build("Autodesk", ticker="ADSK", country="US", currency="USD", sources=sources(), today=TODAY)
    out = {f["metric"] + f["status"]: f for f in p.check_projection({"revenue": 7175, "free_cash_flow": 1500, "eps": 9.0})}
    assert "revenueinside" in out and "free_cash_flowoutside" in out and "epsno_anchor" in out
    assert "OUTSIDE" in out["free_cash_flowoutside"]["message"]


def test_missing_sections_become_gaps_not_inventions():
    def boom(*a, **k):
        raise RuntimeError("offline")
    src = RP.Sources(search=boom, fetch=boom, news=boom, sec_json=boom, locate=boom)
    p = RP.build("Oriental Weavers", ticker="ORWE.CA", country="EG", sources=src, today=TODAY)
    assert not p.coverage()["passes"] and p.gaps
    assert {g["section"] for g in p.gaps} >= {"news", "guidance"}
    assert "thin" in p.gate_message()
    assert any("failed" in t[2] for t in p.tried)


def test_non_us_uses_issuer_pages_and_reads_presentation():
    class F:
        def __init__(s, url, title, kind, year=2026):
            s.url, s.title, s.kind, s.year = url, title, kind, year

    class R:
        filings = [F("https://ir.orwe.example/fs-2026.pdf", "Consolidated financial statements 31 Dec 2025", "annual", 2025),
                   F("https://ir.orwe.example/q3-2026-presentation.pdf", "Q3 2026 earnings presentation", "presentation")]

    def fetch(url):
        return {"text": "The company expects revenue growth of 12% to 15% for 2027 and plans capex of EGP 1.2 billion in 2027."}
    src = RP.Sources(search=lambda q, n=8: [], fetch=fetch, news=lambda q, n=12: [], sec_json=fake_sec,
                     locate=lambda c, **k: R())
    p = RP.build("Oriental Weavers", ticker="ORWE.CA", country="EG", currency="EGP", sources=src, today=TODAY)
    assert p.get("filings") and p.get("earnings_releases")
    a = {x["metric"]: x for x in p.guidance_anchors()}
    assert a["revenue_growth"]["low"] == 0.12 and a["capex"]["low"] == 1200


def test_vendor_rows_come_first_and_label_the_source():
    class D:
        def __init__(s, name, value, period="FY2027", unit="m", as_of="2026-12-08"):
            s.name, s.value, s.period, s.unit, s.as_of = name, value, period, unit, as_of

    class Res:
        source = "S&P Capital IQ via Meshpool connector, 2026-12-08"
        retrieved = "2026-12-08"
        text = ""
        rows = [D("Revenue mean estimate", 7120), D("Price target median", 330, unit="per_share")]

    p = RP.build("Autodesk", ticker="ADSK", country="US", currency="USD", sources=sources(vendor=lambda k, t: Res()), today=TODAY)
    assert any(c["publisher"].startswith("S&P") and c["metric"] == "revenue" for c in p.consensus())
    assert any(f.via == "vendor" for f in p.get("price_targets"))


def test_save_load_roundtrip_and_run(tmp_path):
    p = RP.build("Autodesk", ticker="ADSK", country="US", currency="USD", sources=sources(), today=TODAY)
    paths = p.save(str(tmp_path))
    q = RP.Pack.load(paths["json"])
    assert q.analyst_targets()["median"] == p.analyst_targets()["median"] and q.guidance_anchors() == p.guidance_anchors()
    md = Path(paths["markdown"]).read_text()
    assert "Research pack: Autodesk" in md and "7150" in md and "ex99.htm" in md
    assert "Guidance revenue" in p.brief() or "Guidance revenue " in p.brief()
    assert p.football_rows()[0]["mid"] == 327.5


TABLE = """| Analyst | Firm | Rating | Price Target | Upside | Action | Date |
| Joseph Bonner | Argus Research | buy | $355\u2192$325 | +36.66% | Reiterated | 11/27/26 |
| Tyler Radke | Citi | hold | $276\u2192$260 | +9.33% | Reiterated | 11/25/26 |
"""


def test_broker_table_reads_new_target_and_row_date():
    t = RP.read_table_targets(TABLE, "u", "tipranks.com")
    assert {(f.broker, f.value, f.date, f.kind) for f in t} == {("Argus", 325.0, "2026-11-27", "buy"), ("Citi", 260.0, "2026-11-25", "hold")}


def test_guidance_does_not_cross_into_another_metric_and_fills_period():
    txt = ("We have raised our revenue outlook for fiscal 2027 and our billings guidance range to between $7.465 billion and $7.525 billion. "
           "Our GAAP operating margin guidance range is 26% to 28%. Non-GAAP operating margin guidance for fiscal 2027 is 38.5% to 39%. "
           "We expect revenue growth of 12% to 15% in fiscal 2027.")
    g = {(f.kind): f for f in RP.read_guidance(txt, "u", "p", "d")}
    assert "revenue" not in g                                   # billings range is not revenue, growth is not revenue
    assert g["gaap_operating_margin"].low == 0.26 and g["gaap_operating_margin"].period == "FY2027"
    assert g["operating_margin"].low == 0.385
    assert g["revenue_growth"].low == 0.12


def test_tool_offline_says_so_and_registers(monkeypatch, tmp_path):
    from meshpool_harness.agent import office_mcp_server as S
    assert "research_pack" in S.TOOLS if hasattr(S, "TOOLS") else True
    monkeypatch.setenv("MH_NO_INTERNET", "1")
    msg, err = S.research_pack("Autodesk", ticker="ADSK")
    assert err and "do not invent" in msg


def test_tool_runs_and_saves(monkeypatch, tmp_path):
    from meshpool_harness.agent import office_mcp_server as S
    monkeypatch.delenv("MH_NO_INTERNET", raising=False)
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    real = RP.build
    monkeypatch.setattr(RP, "build", lambda *a, **k: real(*a, **{**k, "sources": sources(), "today": TODAY}))
    msg, err = S.research_pack("Autodesk", ticker="ADSK", country="US", currency="USD")
    assert not err and "consensus_target" in msg and (tmp_path / ".meshpool" / "research" / "ADSK" / "research_pack.json").exists()
    assert "7150" in msg or "7,150" in msg or "revenue" in msg


def test_market_view_blends_three_views_with_weights_and_sources():
    txt = ("The global design software market is expected to grow at a CAGR of 8.5% from 2026 to 2031. "
           "The industry was valued at $12 billion in 2025.")
    ms = RP.read_market(txt, "https://r.example/m", "r.example", "2026-10-01", "Prepackaged Software")
    assert {f.kind for f in ms} == {"cagr", "size"} and [f for f in ms if f.kind == "cagr"][0].value == 0.085
    p = RP.build("Autodesk", ticker="ADSK", country="US", currency="USD", industry="Services-Prepackaged Software", sources=sources(), today=TODAY)
    for f in ms:
        p.add(f)
    p.add(RP.Fact("financials", "Revenue", url="u", kind="revenue", value=7000.0, period="2026-01-31", unit="m", tier=1))
    mv = p.market_view()
    a = mv["answers"]
    assert a and 0.0 < a["market_cagr"] < 0.12 and len(a["market_cagr_source"]) > 60
    assert a["revenue_method"].startswith("SaaS") and "top-down" in a["market_triangulation"]
    assert abs(sum(v["w"] for v in mv["views"]) - 1) < 1e-9 and len(mv["views"]) == 3


def test_market_view_refuses_to_blend_fewer_than_two_views():
    p = RP.Pack("X", built="2026-12-08")
    mv = p.market_view()
    assert mv["answers"] is None and mv["why"]


def test_segment_guidance_never_looks_like_group_guidance():
    txt = ("For fiscal year 2027, we expect Production & Precision Ag net sales to increase 5%-15%. "
           "For fiscal 2027 we expect net sales to increase 3% to 5%.")
    g = RP.read_guidance(txt, "u", "p", "d")
    kinds = {f.kind for f in g}
    assert "revenue_growth" in kinds                                # the group line
    assert any(k.startswith("revenue_growth:production") for k in kinds)   # the segment line carries its scope
    assert [a for a in RP.Pack("x", sections={**{s: [] for s in RP.SECTIONS}, "guidance": g}).guidance_anchors() if a["metric"] == "revenue_growth"][0]["low"] == 0.03


def test_segment_cagrs_do_not_set_the_market_growth():
    txt = ("The carpets and rugs market is projected to grow at a 4.7% CAGR through 2031. "
           "Online retailers expanded at a 7.5% CAGR through 2031 in the carpets and rugs market.")
    ms = RP.read_market(txt, "u", "p", "d")
    assert [f.value for f in ms if f.kind == "cagr"] == [0.047] and any(f.kind == "cagr_segment" for f in ms)


def test_period_end_reads_titles_and_file_names():
    pe = RP.period_end
    assert pe("OW-Consolidated-Financial-30-Sep-2024.pdf") == "2024-09-30"
    assert pe("Consolidated financial statements 31-12-2025") == "2025-12-31"
    assert pe("3_Q_2026_Investors_Presentation.pdf") == "2026-09-30"
    assert pe("9M 2026 results") == "2026-09-30" and pe("H1 2026") == "2026-06-30" and pe("FY2025 annual report") == "2025-12-31"
    assert pe("no period here") == ""


class _F:
    def __init__(self, url, title, kind, year=None):
        self.url, self.title, self.kind, self.year = url, title, kind, year


def test_stale_pack_chases_the_latest_results_and_labels_them():
    """Edita on 8 Dec 2026: the first search stops at FY2024; the pack must find FY2025 and 9M 2026 and say so."""
    calls = []

    def locate(c, ticker="", country="", year=None):
        calls.append(year)
        if year in (None, 2024):
            return type("R", (), {"filings": [_F("https://i/edita-fs-31-12-2024.pdf", "Consolidated financial statements 31-12-2024", "annual", 2024)]})()
        return type("R", (), {"filings": [_F("https://i/edita-fs-31-12-2025.pdf", "Consolidated financial statements 31-12-2025", "annual", 2025),
                                            _F("https://i/edita-q3-30-9-2026.pdf", "Interim financial statements 30-9-2026", "interim", 2026)]})()
    src = RP.Sources(search=lambda q, n=8: [], fetch=lambda u: {"text": ""}, news=lambda q, n=12: [], sec_json=fake_sec, locate=locate)
    p = RP.build("Edita Food Industries", ticker="EFID.CA", country="EG", currency="EGP", sources=src, today=TODAY, year=2024)
    fr = p.freshness()
    assert fr["latest_annual"]["label"] == "FY2025" and fr["latest_interim"]["label"] == "9M FY2026" and not fr["stale"]
    assert "never an estimate" in fr["message"] and set(calls) >= {2024, 2025}


def test_pack_flags_stale_actuals_more_than_15_months_old():
    p = RP.Pack("Edita", built="2026-12-08")
    p.add(RP.Fact("filings", "FS 2025", url="u", kind="annual", period="2025-12-31", tier=1))
    fr = p.freshness()
    assert fr["stale"] is False and fr["annual_behind"] is False        # 11 months: fine
    p2 = RP.Pack("Edita", built="2026-12-08")
    p2.add(RP.Fact("filings", "FS 2024", url="u", kind="annual", period="2024-06-30", tier=1))
    assert p2.freshness()["stale"] and "STALE" in p2.freshness()["message"] and not p2.coverage()["passes"]
    assert RP.Pack("Z", built="2026-12-08").freshness()["stale"]


def test_chase_finds_newer_results_by_targeted_search():
    def locate(c, ticker="", country="", year=None):
        return type("R", (), {"filings": [_F("https://i/edita-fs-31-12-2024.pdf", "Consolidated financial statements 31-12-2024", "annual", 2024)]})()

    def search(q, n=8):
        if "9M 2026" in q:
            return [{"url": "https://ir.example/edita-9m-2026-earnings-release.pdf", "title": "Edita Food Industries 9M 2026 Earnings Release", "description": ""}]
        if "FY2025" in q and "release" in q:
            return [{"url": "https://ir.example/edita-fy2025-earnings-release.pdf", "title": "Edita FY2025 Earnings Release", "description": ""},
                    {"url": "https://other.example/x", "title": "Unrelated Corp FY2025", "description": ""}]
        return []
    src = RP.Sources(search=search, fetch=lambda u: {"text": ""}, news=lambda q, n=12: [], sec_json=fake_sec, locate=locate)
    p = RP.build("Edita Food Industries", ticker="EFID.CA", country="EG", currency="EGP", sources=src, today=TODAY)
    fr = p.freshness()
    assert fr["newest_actual"]["end"] == "2026-09-30" and not fr["stale"]
    assert any(f.period == "2025-12-31" for f in p.get("earnings_releases")) and not any("Unrelated" in f.text for s in RP.SECTIONS for f in p.get(s))


def test_chase_ignores_look_alike_words_and_encyclopedia_pages():
    def locate(c, ticker="", country="", year=None):
        return type("R", (), {"filings": [_F("https://i/edita-fs-31-12-2024.pdf", "Consolidated financial statements 31-12-2024", "annual", 2024)]})()

    def search(q, n=8):
        return [{"url": "https://en.wikipedia.org/wiki/Meditation", "title": "Meditation 9M 2026 results", "description": "meditation"},
                {"url": "https://x.example/a", "title": "Meditation retreat Q3 2026 results", "description": "edita and meditation"}]
    src = RP.Sources(search=search, fetch=lambda u: {"text": ""}, news=lambda q, n=12: [], sec_json=fake_sec, locate=locate)
    p = RP.build("Edita Food Industries", ticker="EFID.CA", country="EG", sources=src, today=TODAY)
    assert p.freshness()["newest_actual"]["end"] == "2024-12-31"
