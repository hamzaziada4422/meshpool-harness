"""The keyless search chain: no single engine is a point of failure (DuckDuckGo was unreachable on a customer's Mac and
research was skipped), the Yahoo and Wikipedia engines, and research()'s second path through Wikipedia and SEC EDGAR.
No network: every engine and page is replaced."""
import json
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness import open_data  # noqa: E402
from meshpool_harness import web as W  # noqa: E402

NAMES = ("_parallel", "_exa", "_mwmbl", "_you", "_tavily_keyless", "_context", "_ddgs", "_ddg", "_brave_html", "_mojeek", "_bing", "_yahoo", "_wikipedia")


def rows(tag, n=4, q="nvidia data center revenue"):
    return [{"title": f"{tag} {q} {i}", "url": f"https://{tag.lower()}-{i}.example.com/nvidia", "snippet": q}
            for i in range(n)]


@pytest.fixture(autouse=True)
def _wikipedia_allowed(monkeypatch):
    """Wikipedia is not a source by default (MH_WIKIPEDIA=1 allows it); this file tests the allowed path, and
    test_web_store.py tests the default."""
    monkeypatch.setenv("MH_WIKIPEDIA", "1")
    monkeypatch.setenv("MH_PARALLEL", "1")           # the chain tests cover every engine; the default is tested in test_web_store.py
    monkeypatch.setenv("MH_MOJEEK", "1")


@pytest.fixture
def engines(monkeypatch):
    """Every engine fails unless a test sets it; calls are recorded."""
    calls = []

    def fail(name):
        def f(*a, **k):
            calls.append(name)
            raise W.WebError(f"HTTP 429 from {name}")
        return f
    for n in NAMES:
        monkeypatch.setattr(W, n, fail(n))
    monkeypatch.setattr(W, "_api_backends", lambda: [])
    monkeypatch.setattr(W, "_COOL", {})

    def set_(name, result=None, fn=None):
        def ok(*a, **k):
            calls.append(name)
            return result
        monkeypatch.setattr(W, name, fn or ok)
    set_.calls = calls
    return set_


def test_duckduckgo_is_not_needed(engines):
    engines("_bing", rows("Bing"))
    engines("_yahoo", rows("Yahoo"))
    out = W.search("nvidia data center revenue", 8)
    assert len(out) == 8 and {r["title"].split()[0] for r in out} == {"Bing", "Yahoo"}
    assert "_ddg" not in engines.calls and "_brave_html" not in engines.calls   # tier 1 was enough
    assert out[0]["title"].startswith("Bing") and out[1]["title"].startswith("Yahoo")   # interleaved


def test_a_hanging_engine_does_not_hold_the_search(engines, monkeypatch):
    """An unreachable host makes its engine wait for the connect timeout; the chain moves on without it."""
    release = threading.Event()
    engines("_ddg", fn=lambda *a, **k: release.wait(30) and [])
    engines("_wikipedia", rows("Wikipedia", 3))
    monkeypatch.setenv("MH_SEARCH_S", "0.5")
    t = time.monotonic()
    try:
        out = W.search("nvidia data center revenue", 8)
    finally:
        release.set()
    assert time.monotonic() - t < 5
    assert [r["title"].split()[0] for r in out] == ["Wikipedia"] * 3


def test_every_engine_failing_still_explains_why(engines):
    with pytest.raises(W.WebError) as e:
        W.search("nvidia data center revenue", 8)
    msg = str(e.value)
    for name in ("Bing", "Yahoo", "Brave", "DuckDuckGo", "Wikipedia", "metasearch"):
        assert name in msg, (name, msg)
    assert "Add a search key" in msg


def test_unrelated_results_are_dropped_but_wikipedia_is_kept_as_it_comes(engines):
    engines("_bing", [{"title": "Cleopatra", "url": "https://x.example.com/", "snippet": "queen"}] * 3)
    engines("_wikipedia", [{"title": "Nvidia", "url": "https://en.wikipedia.org/wiki/Nvidia", "snippet": ""}])
    out = W.search("nvidia data center revenue", 8)
    assert [r["title"] for r in out] == ["Nvidia"]


YAHOO = """<html><body><ol>
<li><div class="dd algo algo-sr relsrch Sr"><div class="compTitle options-toggle"><a class="d-ib" href="https://r.search.yahoo.com/_ylt=A;_ylu=B/RV=2/RE=1/RO=10/RU=https%3a%2f%2fexample.com%2fnvidia%2fdata-center-revenue%2f/RK=2/RS=x-"><div><span>Example</span>https://example.com</div><h3 class="title"><span>Nvidia Data Center Revenue &mdash; Breakdown</span></h3></a></div><div class="compText aAbs"><p><span class="fc-smoke">Mar 3, 2026 · </span> Explore <b>Nvidia</b>'s <b>data</b> center revenue.</p></div></div></li>
<li><div class="dd algo algo-sr relsrch Sr"><div class="compTitle"><a href="https://r.search.yahoo.com/_ylt=C/RV=2/RE=1/RO=10/RU=https%3a%2f%2fourworldindata.org%2fnvidia/RK=2/RS=y-"><h3><span>Nvidia revenue from data centers</span></h3></a></div><div class="compText"><p>Grew 1300-fold.</p></div></div></li>
</ol></body></html>"""


def test_yahoo_results_are_read_and_unwrapped(monkeypatch):
    monkeypatch.setenv("MH_SHARP_FETCH", "off")
    seen = {}

    def get(url, **k):
        seen["url"] = url
        return 200, {"content-type": "text/html; charset=utf-8"}, YAHOO.encode(), url
    monkeypatch.setattr(W, "_get", get)
    out = W._yahoo("nvidia data center revenue", 8)
    assert "search.yahoo.com/search?" in seen["url"] and "p=nvidia" in seen["url"]
    assert [r["url"] for r in out] == ["https://example.com/nvidia/data-center-revenue/", "https://ourworldindata.org/nvidia"]
    assert out[0]["title"] == "Nvidia Data Center Revenue — Breakdown"
    assert out[0]["snippet"].startswith("Explore Nvidia") and "Mar 3" not in out[0]["snippet"]


def test_yahoo_with_no_results_is_an_error(monkeypatch):
    monkeypatch.setenv("MH_SHARP_FETCH", "off")
    monkeypatch.setattr(W, "_get", lambda url, **k: (500, {}, b"", url))
    with pytest.raises(W.WebError, match="Yahoo answered 500"):
        W._yahoo("x", 5)


def test_wikipedia_names_itself_and_builds_article_links(monkeypatch):
    seen = {}

    def get(url, headers=None, **k):
        seen.update(url=url, ua=(headers or {}).get("User-Agent", ""))
        body = {"query": {"search": [{"title": "Nvidia", "snippet": "<span>American</span> company",
                                      "timestamp": "2026-12-01T00:00:00Z"},
                                     {"title": "Data center", "snippet": "a building"}]}}
        return 200, {}, json.dumps(body).encode(), url
    monkeypatch.setattr(W, "_get", get)
    out = W._wikipedia("nvidia data center site:example.com", 5)
    assert seen["ua"].startswith("meshpool/") and "site%3A" not in seen["url"]
    assert out[0] == {"title": "Nvidia", "url": "https://en.wikipedia.org/wiki/Nvidia", "snippet": "American company",
                      "date": "2026-12-01"}
    assert out[1]["url"] == "https://en.wikipedia.org/wiki/Data_center"


def test_sec_and_wikipedia_pages_are_fetched_with_a_named_user_agent(monkeypatch):
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    assert "@" in W._site_headers("https://www.sec.gov/Archives/edgar/data/1/2/a.htm")["User-Agent"]
    assert W._site_headers("https://en.wikipedia.org/wiki/Nvidia")["User-Agent"] == W.WIKI_UA
    assert W._site_headers("https://example.com/") is None
    monkeypatch.setenv("SEC_USER_AGENT", "Acme Research analyst@acme.example")
    assert W._site_headers("https://efts.sec.gov/x")["User-Agent"] == "Acme Research analyst@acme.example"


def test_edgar_finds_the_named_company_and_lists_its_latest_reports(monkeypatch):
    W._TICKERS.clear()
    seen = []
    tickers = {"0": {"cik_str": 769397, "ticker": "ADSK", "title": "AUTODESK, INC."},
               "1": {"cik_str": 852437, "ticker": "AVAT", "title": "AVATECH SOLUTIONS INC"}}
    subs = {"filings": {"recent": {"form": ["8-K", "10-K", "4", "10-Q"],
                                   "accessionNumber": ["0-26-1", "0000769397-26-000012", "0-26-3", "0-26-4"],
                                   "primaryDocument": ["a.htm", "adsk-20260131.htm", "x.xml", "q.htm"],
                                   "filingDate": ["2026-05-01", "2026-03-10", "2026-03-01", "2026-06-01"],
                                   "primaryDocDescription": ["Earnings", "Annual report", "", "Quarterly"]}}}

    def get(url, headers=None, **k):
        seen.append((url, (headers or {}).get("User-Agent", "")))
        return 200, {}, json.dumps(tickers if "company_tickers" in url else subs).encode(), url
    monkeypatch.setattr(W, "_get", get)
    out = W._edgar("Autodesk", 3)
    assert all("@" in ua for _u, ua in seen) and "CIK0000769397.json" in seen[-1][0]
    assert [r["title"].split()[-3] for r in out] == ["10-K", "10-Q", "8-K"]       # annual and quarterly first
    assert out[0]["url"] == "https://www.sec.gov/Archives/edgar/data/769397/000076939726000012/adsk-20260131.htm"
    assert W._edgar("ADSK", 1)[0]["title"].startswith("AUTODESK")                  # a ticker works too
    assert W._edgar("Nonexistent Corp", 3) == []


def _page(url, refresh=False):
    return {"url": url, "title": url.rsplit("/", 1)[-1], "date": "",
            "text": "Autodesk total revenue grew 12 percent in fiscal 2026 to 6.9 billion dollars. " * 8}


def test_research_uses_wikipedia_and_edgar_when_the_engines_fail(monkeypatch):
    monkeypatch.setattr(W, "search", lambda *a, **k: (_ for _ in ()).throw(W.WebError("search failed: all engines")))
    asked = {}
    monkeypatch.setattr(W, "_wikipedia", lambda q, n, *a: asked.setdefault("wiki", q) and
                        [{"title": "Autodesk", "url": "https://en.wikipedia.org/wiki/Autodesk", "snippet": ""}])
    monkeypatch.setattr(W, "_edgar", lambda q, n=4: asked.setdefault("edgar", q) and
                        [{"title": "AUTODESK 10-K", "url": "https://www.sec.gov/Archives/edgar/data/769397/1/a.htm",
                          "snippet": ""}])
    monkeypatch.setattr(W, "fetch", _page)
    monkeypatch.setattr(W, "_COOL", {})
    monkeypatch.setattr(open_data, "news", lambda *a, **k: [])         # no open source answers over the real network
    monkeypatch.setattr(open_data, "scholar", lambda *a, **k: [])
    monkeypatch.setattr(open_data, "macro", lambda *a, **k: [])
    out = W.research("What did Autodesk report for fiscal 2026 total revenue?")
    assert asked["edgar"] == "Autodesk" and "autodesk" in asked["wiki"]
    assert "Read 2 sources" in out and "wikipedia.org/wiki/Autodesk" in out and "sec.gov/Archives" in out
    assert out.index("sec.gov/Archives") < out.index("wikipedia.org/wiki/Autodesk")      # the filing comes first


def test_research_skips_edgar_for_a_question_not_about_company_numbers(monkeypatch):
    monkeypatch.setattr(W, "search", lambda *a, **k: [])
    called = []
    monkeypatch.setattr(W, "_wikipedia", lambda q, n, *a: called.append("wiki") or [])
    monkeypatch.setattr(W, "_edgar", lambda q, n=4: called.append("edgar") or [])
    monkeypatch.setattr(open_data, "news", lambda *a, **k: [])
    monkeypatch.setattr(open_data, "scholar", lambda *a, **k: [])
    monkeypatch.setattr(W, "_COOL", {})
    out = W.research("How do hummingbirds hover?")
    assert called == ["wiki"] and out.startswith("No results")


def test_research_with_enough_engine_results_does_not_add_the_extras(monkeypatch):
    monkeypatch.setattr(W, "search", lambda q, *a, **k: rows("Bing", 8, q))
    monkeypatch.setattr(W, "_wikipedia", lambda *a: pytest.fail("not needed"))
    monkeypatch.setattr(W, "_edgar", lambda *a, **k: pytest.fail("not needed"))
    monkeypatch.setattr(open_data, "news", lambda *a, **k: [])
    monkeypatch.setattr(open_data, "scholar", lambda *a, **k: pytest.fail("not needed"))
    monkeypatch.setattr(W, "fetch", _page)
    assert "Read 6 sources" in W.research("how do hummingbirds hover in autodesk")


def test_a_company_numbers_question_gets_its_filings_even_when_engines_answered(monkeypatch):
    monkeypatch.setattr(W, "search", lambda q, *a, **k: rows("Bing", 8, q))
    monkeypatch.setattr(W, "_wikipedia", lambda *a: pytest.fail("engines answered: no Wikipedia"))
    monkeypatch.setattr(W, "_edgar", lambda q, n=4: [{"title": "AUTODESK 10-K", "snippet": "", "url":
                                                     "https://www.sec.gov/Archives/edgar/data/769397/1/a.htm"}])
    monkeypatch.setattr(W, "fetch", _page)
    monkeypatch.setattr(W, "_COOL", {})
    monkeypatch.setenv("MH_RESEARCH_S", "120")                 # a loaded test worker must not cut the page reads short
    monkeypatch.setattr(open_data, "news", lambda *a, **k: [])
    monkeypatch.setattr(open_data, "scholar", lambda *a, **k: [])
    out = W.research("What did Autodesk report for fiscal 2026 revenue?")
    assert out.index("sec.gov/Archives") < out.index("bing-0.example.com")


def test_a_possessive_company_name_still_finds_its_filings(monkeypatch):
    asked = []
    monkeypatch.setattr(W, "_edgar", lambda q, n=4: asked.append(q) or [])
    monkeypatch.setattr(W, "_wikipedia", lambda *a: [])
    W._extra_sources("How did Nvidia's data center revenue change in its most recent quarter?", ["x"], few=False)
    W._extra_sources("How did Nvidia\u2019s data center revenue change?", ["x"], few=False)
    assert asked == ["Nvidia", "Nvidia"]


def test_mojeek_page_is_parsed(monkeypatch):
    page = ('<ul class="results-standard"><li><h2><a class="title" href="https://example.com/a">Autodesk &amp; revenue</a>'
            '</h2><p class="s">Revenue grew 12%.</p></li><li><a class="title" href="https://example.org/b">Second</a></li></ul>')
    monkeypatch.setattr(W, "_engine_get", lambda *a, **k: (200, {"content-type": "text/html"}, page.encode(), ""))
    got = W._mojeek("autodesk revenue", 5)
    assert [r["url"] for r in got] == ["https://example.com/a", "https://example.org/b"]
    assert got[0]["snippet"] == "Revenue grew 12%." and "&" in got[0]["title"]
# ---------- the browser as the last resort for pages ---------------------------------------------------------------
SHELL = b"<html><head><title>App</title><script src=/app.js></script></head><body><div id=root></div></body></html>"


def test_a_403_page_is_read_in_the_browser_as_a_last_resort(monkeypatch):
    from meshpool_harness import browser_fetch as BF
    monkeypatch.setattr(W, "_load_page", lambda url: (403, {"content-type": "text/html"}, b"denied", url, "plain"))
    page = "<html><body><main>" + "Revenue grew twelve percent to a record. " * 30 + "</main></body></html>"
    asked = []
    monkeypatch.setattr(BF, "render", lambda url, timeout=25.0: asked.append(url) or (url + "?ok", page, 200))
    p = W.fetch("https://blocked.example.com/page", refresh=True)
    assert asked == ["https://blocked.example.com/page"] and p.get("via") == "browser" and "Revenue grew" in p["text"]


def test_a_403_page_stays_an_error_without_a_browser(monkeypatch):
    from meshpool_harness import browser_fetch as BF
    monkeypatch.setattr(W, "_load_page", lambda url: (403, {"content-type": "text/html"}, b"denied", url, "plain"))
    monkeypatch.setattr(BF, "render", lambda url, timeout=25.0: None)
    with pytest.raises(W.WebError, match="HTTP 403"):
        W.fetch("https://blocked2.example.com/page", refresh=True)


def test_a_script_shell_is_rendered_but_a_short_plain_page_is_not(monkeypatch):
    from meshpool_harness import browser_fetch as BF
    asked = []
    page = "<html><body><main>" + "Quarterly revenue and margin table. " * 30 + "</main></body></html>"
    monkeypatch.setattr(BF, "render", lambda url, timeout=25.0: asked.append(url) or (url, page, 200))
    monkeypatch.setattr(W, "_load_page", lambda url: (200, {"content-type": "text/html"}, SHELL, url, "plain"))
    p = W.fetch("https://spa.example.com/", refresh=True)
    assert p.get("via") == "browser" and "Quarterly revenue" in p["text"] and "note" not in p
    monkeypatch.setattr(W, "_load_page", lambda url: (200, {"content-type": "text/html"},
                                                     b"<html><body><p>ok</p></body></html>", url, "plain"))
    W.fetch("https://short.example.com/", refresh=True)
    assert asked == ["https://spa.example.com/"]


def test_the_browser_switch_and_offline_mode(monkeypatch):
    from meshpool_harness import browser_fetch as BF
    monkeypatch.setenv("MH_BROWSER_FETCH", "0")
    assert not BF.enabled() and BF.render("https://x.example.com/") is None


def test_the_browser_never_loads_a_private_address(monkeypatch):
    from meshpool_harness import browser_fetch as BF
    monkeypatch.delenv("MH_ALLOW_PRIVATE_FETCH", raising=False)
    BF._HOSTS.clear()
    assert not BF._public("http://127.0.0.1:8080/admin") and not BF._public("http://169.254.169.254/latest")
    assert BF._public("data:text/plain,hi")


def test_keywords_drop_possessives():
    from meshpool_harness import web
    assert web._keywords("Who are Databricks' main investors and its last funding round?").startswith("Databricks main")
    assert "Nvidia data center" in web._keywords("How did Nvidia's data center revenue change?")


def test_research_asks_again_with_names_when_engines_give_little(monkeypatch):
    from meshpool_harness import web
    asked = []

    def fake_search(q, *a, **k):
        asked.append(q)
        return [] if len(asked) == 1 else [{"title": "t", "url": "https://example.org/a", "snippet": "s"}]

    monkeypatch.setattr(web, "search", fake_search)
    monkeypatch.setattr(web, "_extra_sources", lambda *a, **k: ([], []))
    monkeypatch.setattr(web, "fetch", lambda url, *a, **k: {"url": url, "title": "t", "text": "Databricks raised funds. " * 30})
    out = web.research("Who are Databricks' main investors and what was its last funding round?")
    assert asked[0].startswith("Databricks main") and asked[1] == "Databricks investors funding round"
    assert "example.org/a" in out


def test_relevance_keeps_results_from_the_site_named_in_the_query():
    from meshpool_harness import web
    rows = [{"title": "Autodesk | 3D Design Software", "snippet": "Software for makers", "url": "https://www.autodesk.com/"},
            {"title": "Sign in", "snippet": "Account", "url": "https://manage.autodesk.com/"}]
    assert web._relevant(rows, "autodesk fiscal 2026 revenue growth") == rows
    junk = [{"title": "HP Inc", "snippet": "printers", "url": "https://en.wikipedia.org/wiki/HP_Inc."}]
    assert web._relevant(junk, "autodesk fiscal 2026 revenue growth") == []


# ---------- hosted keyless search first, scraped engines only when it brings too little ----------------------------------
def _json_get(payload, status=200, seen=None):
    def get(url, data=None, headers=None, timeout=20, **k):
        if seen is not None:
            seen.append((url, data, headers))
        return status, {"content-type": "application/json"}, json.dumps(payload).encode(), url
    return get


def test_you_tavily_and_context_rows_are_read(monkeypatch):
    seen = []
    monkeypatch.setattr(W, "_get", _json_get({"results": {"web": [{"url": "https://a.example.com/x", "title": "A",
                                                                    "snippets": ["alpha beta"]}]}}, seen=seen))
    assert W._you("databricks funding", 5) == [{"title": "A", "url": "https://a.example.com/x", "snippet": "alpha beta",
                                                 "date": ""}]
    assert seen[0][0].startswith("https://api.you.com/v1/agents/search?") and "X-API-Key" not in seen[0][2]
    monkeypatch.setattr(W, "_get", _json_get({"results": [{"url": "https://b.example.com", "title": "B", "content": "c"}]},
                                             seen=seen))
    assert W._tavily_keyless("q", 3)[0]["url"] == "https://b.example.com"
    assert seen[-1][2]["X-Tavily-Access-Mode"] == "keyless" and json.loads(seen[-1][1])["query"] == "q"
    monkeypatch.setattr(W, "_get", _json_get({"results": [{"url": "https://c.example.com", "title": "C",
                                                            "description": "d"}]}, seen=seen))
    assert W._context("q", 3)[0]["snippet"] == "d" and "Authorization" not in seen[-1][2]


def test_hosted_search_can_be_switched_off_and_a_429_rests_it(monkeypatch):
    monkeypatch.setenv("MH_HOSTED_SEARCH", "0")
    with pytest.raises(W.WebError, match="switched off"):
        W._you("q", 3)
    monkeypatch.setenv("MH_HOSTED_SEARCH", "1")
    monkeypatch.setattr(W, "_get", _json_get({}, status=429))
    monkeypatch.setattr(W, "_COOL", {})
    with pytest.raises(W.WebError, match="429"):
        W._try("You.com", W._you, "q", 3)
    assert W._COOL["You.com"] - time.time() > 3000          # a daily allowance rests for an hour, not five minutes


def test_hosted_results_are_enough_the_scraped_engines_are_not_asked(engines):
    engines("_you", rows("You"))
    engines("_tavily_keyless", rows("Tavily"))
    out = W.search("nvidia data center revenue", 8)
    assert len(out) == 8
    assert not {"_bing", "_yahoo", "_ddgs", "_ddg", "_brave_html"} & set(engines.calls)


def test_junk_from_an_engine_rests_it_and_a_repeat_question_is_answered_from_memory(engines):
    engines("_bing", [{"title": "Free Online Games", "url": "https://poki.example.com", "snippet": "play"}] * 4)
    engines("_yahoo", rows("Yahoo"))
    first = W.search("nvidia data center revenue", 4)
    assert first and "Bing" in W._COOL and W._COOL["Bing"] - time.time() > 500
    n = len(engines.calls)
    assert W.search("nvidia data center revenue", 4) == first and len(engines.calls) == n     # no query the second time


def test_calls_to_one_engine_are_spaced(monkeypatch):
    monkeypatch.setattr(W, "_PACE_AT", {})
    t = time.time()
    W._pace("bing.com")
    W._pace("bing.com")
    assert time.time() - t >= W._PACE["bing.com"] - 0.05


def test_macro_questions_get_the_data_series_from_the_official_sources(monkeypatch):
    monkeypatch.setattr(open_data, "_countries", lambda: [("Egypt, Arab Rep.", "EGY"), ("United States", "USA")])
    us = [r["url"] for r in open_data.macro("What is the current US federal funds rate and the latest CPI inflation?")]
    assert any("markets.newyorkfed.org" in u for u in us) and any("api.bls.gov" in u for u in us)
    eg = [r["url"] for r in open_data.macro("What is Egypt's inflation rate and the Egyptian pound to dollar rate?")]
    assert any("api.worldbank.org/v2/country/EGY/indicator/FP.CPI.TOTL.ZG" in u for u in eg)
    assert any("open.er-api.com" in u for u in eg) and not any("bls.gov" in u for u in eg)
    assert open_data.macro("How do hummingbirds hover?") == []


def test_bing_asks_for_the_us_english_market_by_default(monkeypatch):
    seen = {}

    def get(url, **k):
        seen["url"] = url
        return 200, {"content-type": "text/html"}, b'<li class="b_algo"><h2><a href="https://example.com/x">Autodesk revenue</a></h2><p>x</p></li>', ""
    monkeypatch.setattr(W, "_engine_get", get)
    monkeypatch.setattr("meshpool_harness.sharp_fetch.mode", lambda: "off")
    W._bing("autodesk revenue", 5)
    assert "mkt=en-US" in seen["url"] and "cc=US" in seen["url"]
