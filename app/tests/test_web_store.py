"""Research that survives blocking and restarts: the disk cache, the circuit breaker kept across restarts, the polite
limits of public-data hosts, main-text extraction with its fallback, and the worldwide query variants. No network."""
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness import web as W  # noqa: E402
from meshpool_harness import web_store as S  # noqa: E402

NAMES = ("_parallel", "_exa", "_mwmbl", "_you", "_tavily_keyless", "_context", "_ddgs", "_ddg", "_brave_html", "_mojeek", "_bing", "_yahoo", "_wikipedia")


def rows(tag, n=4, q="edita foods annual report"):
    return [{"title": f"{tag} {q} {i}", "url": f"https://{tag.lower()}-{i}.example.com/edita", "snippet": q} for i in range(n)]


@pytest.fixture
def engines(monkeypatch):
    calls = []

    def make(name, result=None, exc=None):
        def f(*a, **k):
            calls.append(name)
            if exc:
                raise W.WebError(exc)
            return result
        monkeypatch.setattr(W, name, f)
    for n in NAMES:
        make(n, exc="HTTP 500 from " + n)
    monkeypatch.setattr(W, "_api_backends", lambda: [])
    monkeypatch.setattr(W, "_COOL", {})
    monkeypatch.setattr(W, "_SEARCH_CACHE", {})
    make.calls = calls
    return make


def test_search_answers_survive_a_restart(engines):
    engines("_bing", rows("Bing"))
    first = W.search("edita foods annual report", 4)
    assert first and engines.calls
    engines.calls.clear()
    W._SEARCH_CACHE.clear()                       # a new process: the memory is empty, the disk is not
    for n in NAMES:
        engines(n, exc="HTTP 500")
    again = W.search("Edita  Foods annual report", 4)       # same question, spacing and case differ
    assert again == first and engines.calls == []


def test_a_refusal_rests_only_that_engine_and_survives_a_restart(engines):
    engines("_ddgs", exc="free metasearch: No results found")
    engines("_bing", rows("Bing"))
    W.search("edita foods annual report", 4)
    assert "_ddgs" in engines.calls and "_bing" in engines.calls
    assert S.resting_until("metasearch") > time.time() + 200 and S.resting_until("Bing") == 0
    W._COOL.clear()                               # restart
    engines.calls.clear()
    W._SEARCH_CACHE.clear()
    S.clear()
    W.search("edita foods results 2026", 4)
    assert "_ddgs" not in engines.calls and "_bing" in engines.calls


def test_empty_answers_trip_the_breaker_after_three_and_rest_longer_each_time(monkeypatch):
    assert S.trip("X", False) == 0 and S.trip("X", False) == 0
    t1 = S.trip("X", False)
    assert 280 < t1 - time.time() <= 300
    monkeypatch.setattr(S, "resting_until", lambda n: 0.0)
    S._run("UPDATE breaker SET until=0 WHERE name='X'")
    assert 1700 < S.trip("X", True) - time.time() <= 1800            # second trip in a row: 30 minutes
    S._run("UPDATE breaker SET until=0 WHERE name='X'")
    assert 21000 < S.trip("X", True) - time.time() <= 21600          # third: 6 hours
    S._run("UPDATE breaker SET until=0 WHERE name='X'")
    S.ok("X")
    assert 280 < S.trip("X", True) - time.time() <= 300              # an answer forgave it


def test_being_offline_does_not_rest_an_engine(engines):
    engines("_bing", exc="could not reach www.bing.com: Name or service not known")
    for _ in range(4):
        with pytest.raises(W.WebError):
            W.search("edita foods annual report 20%d" % _, 4)
    assert S.resting_until("Bing") == 0


def test_the_search_cache_can_be_cleared_and_turned_off(engines, monkeypatch):
    engines("_bing", rows("Bing"))
    W.search("edita foods annual report", 4)
    assert S.clear() >= 1
    monkeypatch.setenv("MH_SEARCH_CACHE_S", "0")
    engines.calls.clear()
    W._SEARCH_CACHE.clear()
    W.search("edita foods annual report", 4)
    assert "_bing" in engines.calls and S.get("search", S.search_key("edita foods annual report", 4, "", "")) is None


def test_public_data_hosts_are_limited_across_threads(monkeypatch):
    monkeypatch.setattr(S, "LIMITS", (("sec.gov", 8, 0.4), ("arxiv.org", 1, 0.3)))
    monkeypatch.setattr(S, "_HITS", {})
    stamps, lock = [], threading.Lock()

    def hit(host):
        S.polite(host)
        with lock:
            stamps.append(time.monotonic())
    ts = [threading.Thread(target=hit, args=("data.sec.gov" if i % 2 else "www.sec.gov",)) for i in range(40)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    stamps.sort()
    assert len(stamps) == 40
    assert all(stamps[i + 8] - stamps[i] >= 0.39 for i in range(len(stamps) - 8))      # never 9 inside one window
    t0 = time.monotonic()
    S.polite("export.arxiv.org")
    S.polite("export.arxiv.org")
    assert time.monotonic() - t0 >= 0.29
    S.polite("example.com")                                        # other hosts are not slowed


def test_a_retry_after_holds_everyone(monkeypatch):
    monkeypatch.setattr(S, "_HOLD", {})
    S.retry_after("en.wikipedia.org", 0.4)
    t0 = time.monotonic()
    S.polite("fr.wikipedia.org")
    assert time.monotonic() - t0 >= 0.35


def test_the_sec_user_agent_is_declared_on_every_call():
    assert "@" in W._sec_ua()


ARTICLE = """<html><head><title>Edita posts record revenue</title><meta property="article:published_time" content="2026-03-01"></head>
<body><nav>Home News Contact</nav><article><h1>Edita posts record revenue</h1>
<p>Edita Food Industries reported revenue of EGP 21.4 billion for 2025, up 24 percent, driven by Molto and Todo volumes and
price increases across the portfolio. Management said exports to Algeria and Saudi Arabia grew faster than domestic sales.</p>
<table><tr><th>Segment</th><th>Revenue EGP m</th></tr><tr><td>Cakes</td><td>9,800</td></tr><tr><td>Rusks</td><td>4,100</td></tr></table>
<p>Gross margin widened to 31 percent as wheat and sugar costs eased, and the board proposed a dividend of EGP 0.5 per share.</p>
</article><footer>Cookie policy</footer></body></html>"""


def test_trafilatura_reads_the_main_text_and_keeps_tables():
    import trafilatura  # noqa: F401 - a requirement
    r = W.html_to_text(ARTICLE, "https://example.com/news/edita")
    assert "EGP 21.4 billion" in r["text"] and "Cakes" in r["text"] and "9,800" in r["text"]
    assert "Cookie policy" not in r["text"] and r["title"].startswith("Edita posts")


def test_the_lxml_routine_reads_the_page_when_trafilatura_finds_too_little(monkeypatch):
    monkeypatch.setattr(W, "_trafilatura_text", lambda page, base="": "short")
    r = W.html_to_text(ARTICLE, "https://example.com/news/edita")
    assert "EGP 21.4 billion" in r["text"]


def test_trafilatura_can_fail_without_failing_the_fetch(monkeypatch):
    import trafilatura

    def boom(*a, **k):
        raise RuntimeError("bad html")
    monkeypatch.setattr(trafilatura, "extract", boom)
    assert "EGP 21.4 billion" in W.html_to_text(ARTICLE, "https://example.com/x")["text"]


def test_fetched_pages_are_kept_on_disk(monkeypatch):
    n = []

    def load(url):
        n.append(url)
        return 200, {"content-type": "text/html"}, ARTICLE.encode(), url, "plain"
    monkeypatch.setattr(W, "_load_page", load)
    monkeypatch.setattr(W, "_CACHE", {})
    monkeypatch.setattr(W, "check_domain", lambda u: None)
    a = W.fetch("https://example.com/news/edita")
    W._CACHE.clear()                                               # a restart
    b = W.fetch("https://example.com/news/edita")
    assert n == ["https://example.com/news/edita"] and a["text"] == b["text"]
    W._CACHE.clear()
    W.fetch("https://example.com/news/edita", refresh=True)
    assert len(n) == 2


@pytest.mark.parametrize("q, site", [
    ("What was Edita's revenue growth in 2025? Egyptian packaged food", "egx.com.eg"),
    ("Saudi Aramco dividend policy and capex guidance", "saudiexchange.sa"),
    ("Tata Motors India margin guidance for fiscal 2026", "bseindia.com"),
    ("Siemens Germany segment revenue", "unternehmensregister.de"),
])
def test_company_questions_also_search_the_annual_report_and_the_local_exchange(q, site):
    qs = W._worldwide_queries(q, [W._keywords(q)])
    assert any("annual report" in x and "filetype:pdf" in x for x in qs)
    assert any(f"site:{site}" in x for x in qs)


def test_other_questions_get_no_extra_searches():
    assert W._worldwide_queries("how does photosynthesis work", ["photosynthesis work"]) == []


def test_a_filetype_operator_does_not_make_results_look_unrelated():
    got = [{"title": "Edita annual report 2025", "url": "https://edita.com/ar.pdf", "snippet": "Edita Food Industries"}]
    assert W._relevant(got, "Edita annual report filetype:pdf") == got


# ---- deep research and the blocked-site ladder ----------------------------------------------------------------------
def _page(url, text):
    return {"url": url, "title": url.split("/")[-1], "text": text, "date": "2026-03-01", "status": 200}


def test_the_next_round_is_built_from_what_the_last_round_returned(monkeypatch):
    searched = []
    pages = {
        "https://edita.com/ar2025.pdf": "Edita Food Industries revenue reached EGP 21.4 billion in 2025, up 24 percent year on year, "
                                        "with gross margin of 31 percent as wheat costs eased across the year.",
        "https://egx.com.eg/edita-disclosure": "Edita Food Industries General Assembly approved a dividend of EGP 0.5 per share for the year 2025 "
                                               "on 14 March 2026, to be paid to all shareholders registered that week.",
        "https://news.example.com/a": "Board decisions at Edita Food Industries were announced after the General Assembly, with no per-share figure given yet.",
        "https://example.com/blog": "A post about baking cakes at home with no company figures in it at all, just recipes and tips.",
    }

    def search(q, n=8, recency="", region="", site=""):
        searched.append((q, n))
        if "General Assembly" in q:                     # only a query that names what round 0 turned up finds the disclosure
            return [{"title": "Disclosure", "url": "https://egx.com.eg/edita-disclosure", "snippet": "General Assembly dividend"}]
        if "dividend" in q:
            return [{"title": "Edita board decisions General Assembly", "url": "https://news.example.com/a", "snippet": "General Assembly of Edita"},
                    {"title": "Edita General Assembly date set", "url": "https://example.com/blog", "snippet": "the General Assembly meets"}]
        return [{"title": "ar", "url": "https://edita.com/ar2025.pdf", "snippet": ""}]
    monkeypatch.setattr(W, "search", search)
    monkeypatch.setattr(W, "fetch", lambda u, refresh=False: _page(u, pages[u]))
    steps = []
    out = W.deep_research("Edita Food Industries 2025", ["Edita revenue 2025 EGP billion", "Edita dividend per share 2025"], budget_s=30,
                          on_step=steps.append)
    assert "EGP 21.4 billion" in out and "EGP 0.5 per share" in out
    assert "have at least one answering source" in out and "Search trail" in out
    assert any("General Assembly" in q for q, _ in searched)    # round 1 followed the results
    assert all(n == 20 for _, n in searched)                    # wide: twenty results a search
    assert any(x.startswith("Searched the web: ") for x in steps) and any(x.startswith("Reading ") for x in steps)
    assert "[follows the earlier results]" in out
    got = []
    W.deep_research("Edita Food Industries 2025", ["Edita revenue 2025 EGP billion"], budget_s=30, on_step=lambda t, src=None: got.append((t, src)))
    first = next(x for x in got if x[0].startswith("Searched the web: "))
    assert first[1] == [{"url": "https://edita.com/ar2025.pdf", "title": "ar"}]      # each search tells which pages it found


def test_a_sub_question_is_closed_only_by_two_independent_publishers_and_copies_count_once(monkeypatch):
    text = "Saudi Aramco said on 3 December 2026 that a tower in Riyadh was hit and 11 people were injured in the attack."
    monkeypatch.setattr(W, "search", lambda q, n=8, recency="", region="", site="": [
        {"title": "a", "url": "https://www.bbc.co.uk/news/1", "snippet": ""}, {"title": "b", "url": "https://news.bbc.co.uk/news/2", "snippet": ""},
        {"title": "c", "url": "https://wire-copy.example.org/x", "snippet": ""}, {"title": "d", "url": "https://other.example.net/y", "snippet": ""}])
    body = {"https://www.bbc.co.uk/news/1": text, "https://news.bbc.co.uk/news/2": text + " Officials gave more detail.",
            "https://wire-copy.example.org/x": text, "https://other.example.net/y":
            "In Riyadh a tower was struck on 3 December 2026; civil defence reported 11 injured after the attack on the financial district."}
    monkeypatch.setattr(W, "fetch", lambda u, refresh=False: _page(u, body[u]))
    out = W.deep_research("Saudi Aramco tower attack Riyadh injured", budget_s=30)
    assert "Corroborated by 2 independent publishers (" in out and "other.example.net" in out
    assert "more were copies of the same text" in out
    assert "3 December 2026" in out and "Facts, with dates and sources:" in out


def test_deep_research_names_what_is_unavailable_and_what_blocked_it(monkeypatch):
    monkeypatch.setattr(W, "search", lambda q, n=8, recency="", region="", site="": [{"title": "x", "url": "https://locked.example.com/r.pdf", "snippet": ""}])

    def fetch(u, refresh=False):
        raise W.WebError(f"HTTP 403 from {u} (the site blocks automated reading; try another source)")
    monkeypatch.setattr(W, "fetch", fetch)
    out = W.deep_research("Zorbex Corp backlog 2025", budget_s=30)
    assert "Not found after" in out and "locked.example.com/r.pdf" in out and "refused automated reading" in out


def test_deep_research_never_cites_wikipedia(monkeypatch):
    monkeypatch.setattr(W, "search", lambda q, n=8, recency="", region="", site="": [
        {"title": "w", "url": "https://en.wikipedia.org/wiki/Edita", "snippet": ""}])
    monkeypatch.setattr(W, "fetch", lambda u, refresh=False: _page(u, "Edita Food Industries revenue 2025 was 21.4 billion pounds and grew 24 percent."))
    assert "Not found" in W.deep_research("Edita revenue 2025", budget_s=20)


def test_a_blocked_page_is_read_from_the_archive(monkeypatch):
    html = ("<html><body><article>" + "<p>Edita revenue reached EGP 21.4 billion in 2025 with growth in every segment of the business.</p>" * 6
            + "</article></body></html>").encode()
    monkeypatch.setattr(W, "_load_page", lambda url: (403, {"content-type": "text/html"}, b"denied", url, "plain"))
    monkeypatch.setattr(W, "_browser_page", lambda url: None)
    monkeypatch.setattr(W, "_wayback", lambda url: (url, {"content-type": "text/html"}, html))
    monkeypatch.setattr(W, "_CACHE", {})
    monkeypatch.setattr(W, "check_domain", lambda u: None)
    r = W.fetch("https://locked.example.com/results")
    assert "EGP 21.4 billion" in r["text"] and r["via"] == "archive" and "Archive" in r["note"]


def test_a_page_nobody_can_read_still_fails_with_the_blocked_message(monkeypatch):
    monkeypatch.setattr(W, "_load_page", lambda url: (403, {"content-type": "text/html"}, b"denied", url, "plain"))
    monkeypatch.setattr(W, "_browser_page", lambda url: None)
    monkeypatch.setattr(W, "_wayback", lambda url: None)
    monkeypatch.setattr(W, "_CACHE", {})
    monkeypatch.setattr(W, "check_domain", lambda u: None)
    with pytest.raises(W.WebError, match="blocks automated reading"):
        W.fetch("https://locked.example.com/other")


def test_pdfs_are_not_cut_at_eight_megabytes():
    assert W.PAGE_LIMIT >= 40_000_000


def test_wikipedia_is_not_a_source_by_default(monkeypatch):
    monkeypatch.delenv("MH_WIKIPEDIA", raising=False)
    called = []
    for n in NAMES:
        monkeypatch.setattr(W, n, lambda *a, _n=n, **k: called.append(_n) or (_ for _ in ()).throw(W.WebError("HTTP 429")))
    monkeypatch.setattr(W, "_api_backends", lambda: [])
    monkeypatch.setattr(W, "_COOL", {})
    monkeypatch.setattr(W, "_SEARCH_CACHE", {})
    with pytest.raises(W.WebError):
        W.search("edita foods annual report", 4)
    assert "_wikipedia" not in called
    from meshpool_harness import open_data
    monkeypatch.setattr(open_data, "news", lambda *a, **k: [])
    monkeypatch.setattr(open_data, "scholar", lambda *a, **k: [])
    monkeypatch.setattr(W, "_edgar", lambda *a, **k: [])
    rows, _ = W._extra_sources("Edita Food Industries revenue 2025", ["edita revenue"], True)
    assert "_wikipedia" not in called


def _long_pdf(path, pages=150, at=120):
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path))
    for i in range(1, pages + 1):
        c.drawString(72, 760, f"Chairman message page {i}: we thank our people, customers and partners for the year.")
        if i == at:
            c.drawString(72, 700, "Consolidated income statement: revenue 21,400 million, gross profit 6,634 million, net profit 2,310 million.")
            c.drawString(72, 680, "Revenue 2024 17,250 million; gross profit 5,170 million; net profit 1,820 million.")
        c.showPage()
    c.save()


def test_the_pages_that_match_are_found_wherever_they_sit_in_a_long_pdf(tmp_path):
    fp = tmp_path / "ar.pdf"
    _long_pdf(fp)
    assert 120 in W.pdf_best_pages(str(fp), W._terms("revenue gross profit net profit income statement"), k=5)
    out = W.pdf_read_best(str(fp), W._terms("revenue gross profit net profit income statement"), k=5)
    assert "21,400 million" in out


def test_deep_research_reads_the_right_pages_of_a_long_report(monkeypatch, tmp_path):
    fp = tmp_path / "ar.pdf"
    _long_pdf(fp)
    monkeypatch.setattr(W, "search", lambda q, n=8, recency="", region="", site="": [{"title": "ar", "url": "https://edita.com/ar.pdf", "snippet": ""}])
    monkeypatch.setattr(W, "fetch", lambda u, refresh=False: {"url": u, "title": "ar", "date": "", "pdf_path": str(fp),
                                                                "text": "Chairman message page 1: we thank our people, customers and partners for the year."})
    out = W.deep_research("Edita revenue gross profit net profit income statement", budget_s=60)
    assert "21,400 million" in out and "have at least one answering source" in out


# ---- macro series for any country: the catalogues are searched ------------------------------------------------------
WB_CAT = {"id": "x"}


def _macro_fixture(monkeypatch):
    from meshpool_harness import open_data as O
    wb = [None, [{"id": "GC.DOD.TOTL.GD.ZS", "name": "Central government debt, total (% of GDP)", "sourceNote": "Debt is the entire stock of direct government fixed-term contractual obligations."},
                 {"id": "NY.GDP.MKTP.KD.ZG", "name": "GDP growth (annual %)", "sourceNote": "Annual percentage growth rate of GDP."},
                 {"id": "EG.ELC.ACCS.ZS", "name": "Access to electricity (% of population)", "sourceNote": "x"}]]
    imf = {"indicators": {"GGXWDG_NGDP": {"label": "General government gross debt (Percent of GDP)", "description": "Gross debt"},
                          "NGDP_RPCH": {"label": "Real GDP growth (Annual percent change)", "description": "growth"}}}
    countries = [None, [{"id": "EGY", "name": "Egypt, Arab Rep.", "region": {"value": "Middle East"}},
                        {"id": "NGA", "name": "Nigeria", "region": {"value": "Sub-Saharan Africa"}}]]
    series_wb = [{}, [{"indicator": {"id": "GC.DOD.TOTL.GD.ZS", "value": "Central government debt, total (% of GDP)"},
                       "country": {"value": "Egypt, Arab Rep."}, "date": "2023", "value": 91.6},
                      {"indicator": {"id": "GC.DOD.TOTL.GD.ZS", "value": "Central government debt, total (% of GDP)"},
                       "country": {"value": "Egypt, Arab Rep."}, "date": "2022", "value": 88.1}]]
    series_imf = {"values": {"GGXWDG_NGDP": {"EGY": {"2023": 95.7, "2024": 90.9, "2027": 82.0}}}}

    def get_text(url, timeout=12):
        if "/indicator?" in url:
            return json.dumps(wb)
        if url.endswith("/indicators"):
            return json.dumps(imf)
        if "/country?" in url:
            return json.dumps(countries)
        if "/country/EGY/indicator/GC.DOD" in url:
            return json.dumps(series_wb)
        if "datamapper/api/v1/GGXWDG_NGDP/EGY" in url:
            return json.dumps(series_imf)
        raise W.WebError("unexpected " + url)
    monkeypatch.setattr(O, "_get_text", get_text)
    monkeypatch.setattr(O, "_CACHE", {})
    return O


import json  # noqa: E402


def test_the_world_bank_and_imf_catalogues_are_searched_for_any_indicator(monkeypatch):
    O = _macro_fixture(monkeypatch)
    q = "What is Egypt's government debt as a share of GDP?"
    assert O.wants_series(q) and not O.wants_series("what is the best pasta shape")
    rows = O.macro_dynamic(q)
    urls = [r["url"] for r in rows]
    assert any("/country/EGY/indicator/GC.DOD.TOTL.GD.ZS" in u for u in urls)
    assert any(u.endswith("/GGXWDG_NGDP/EGY") for u in urls)
    assert not any("EG.ELC" in u for u in urls)                 # electricity is not about debt


def test_series_are_rendered_with_their_source_and_the_imf_marks_projections(monkeypatch):
    O = _macro_fixture(monkeypatch)
    wb = O.render_series("https://api.worldbank.org/v2/country/EGY/indicator/GC.DOD.TOTL.GD.ZS?format=json&mrv=8")
    assert "2023: 91.6" in wb and "World Bank" in wb
    imf = O.render_series("https://www.imf.org/external/datamapper/api/v1/GGXWDG_NGDP/EGY")
    assert "2027: 82.0" in imf and "projections" in imf and O.render_series("https://example.com/x") == ""


def test_deep_research_cites_the_series_for_a_country_economy_question(monkeypatch):
    _macro_fixture(monkeypatch)
    monkeypatch.setattr(W, "search", lambda *a, **k: [])
    out = W.deep_research("Egypt government debt share of GDP", budget_s=20)
    assert "1 of 1 sub-questions have an answering source" in out or "2023: 91.6" in out
    assert "api.worldbank.org" in out and "imf.org" in out


# ---- traceability: the evidence ledger and the number check ----------------------------------------------------------
def _ledger_run(monkeypatch):
    monkeypatch.setattr(W, "search", lambda q, n=8, recency="", region="", site="": [{"title": "ar", "url": "https://edita.com/ar2025.pdf", "snippet": ""}])
    monkeypatch.setattr(W, "fetch", lambda u, refresh=False: _page(
        u, "## Page 118\nEdita Food Industries revenue reached EGP 21,400 million in 2025, up 24 percent, with gross margin of 31 percent."))
    return W.deep_research("Edita revenue 2025 EGP million", budget_s=20)


def test_every_source_carries_its_link_time_hash_and_page(monkeypatch, tmp_path):
    out = _ledger_run(monkeypatch)
    assert "https://edita.com/ar2025.pdf" in out and "retrieved 20" in out and "content sha " in out and "page 118" in out
    lid = out.split("this ledger (")[1].split(")")[0]
    from meshpool_harness import config
    assert (config.home() / "cache" / "evidence" / f"{lid}.json").exists()


def test_the_number_check_accepts_supported_figures_in_any_unit_and_flags_the_rest(monkeypatch):
    out = _ledger_run(monkeypatch)
    lid = out.split("this ledger (")[1].split(")")[0]
    good = W.verify_numbers("Revenue was EGP 21.4 billion in 2025, up 24%, with a 31% gross margin.", lid)
    assert good.startswith("All 3 figures")
    bad = W.verify_numbers("Revenue was EGP 21.4 billion and net profit was EGP 9.9 billion.", lid)
    assert bad.startswith("1 figures are supported; 1 are NOT found") and "'9.9'" in bad and "'21.4'" not in bad
    W._LEDGERS.clear()
    assert "No evidence ledger" in W.verify_numbers("Revenue 5 billion", "nope")


def test_the_number_check_catches_a_wrong_figure_and_ignores_years():
    W._LEDGERS["t"] = {"sources": [{"passage": "Revenue was 21,400 million in 2025.", "title": "x"}]}
    assert "NOT found" in W.verify_numbers("Revenue was 21,900 million in 2025.", "t")
    assert W.verify_numbers("In 2025 revenue was 21,400 million.", "t").startswith("All 1 figures")


def test_unsourced_figures_go_back_only_when_a_research_ledger_exists(monkeypatch):
    W._LEDGERS.clear()
    assert W.unsourced_figures(["Revenue was 99 billion."], 0) == ""            # no research this turn: nothing to trace against
    out = _ledger_run(monkeypatch)
    assert W.unsourced_figures(["Revenue was EGP 21.4 billion, up 24%."], 0) == ""
    msg = W.unsourced_figures(["Revenue was EGP 21.4 billion and net profit EGP 9.9 billion."], 0)
    assert "9.9" in msg and "estimate" in msg
    assert W.unsourced_figures(["Net profit 9.9 billion."], time.time() + 60) == ""   # an older turn's research does not count
    assert out


def test_the_agent_sends_unsourced_figures_back_once_before_the_reply_is_shown(tmp_path, monkeypatch):
    from meshpool_harness.agent import core
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.setenv("MH_AGENT_V3", "1")
    a = core.Agent(str(tmp_path), mode="auto")
    seen = []
    replies = [{"role": "assistant", "content": "Revenue was EGP 21.4 billion and net profit EGP 9.9 billion."},
               {"role": "assistant", "content": "Revenue was EGP 21.4 billion. Net profit: I could not source it."}]

    def fake(base, key, body, stream):
        seen.append([m for m in body["messages"] if m["role"] == "user"][-1]["content"])
        return {"choices": [{"message": replies.pop(0), "finish_reason": "stop"}], "usage": {}}, False
    a._post = fake
    monkeypatch.setattr(W, "_LEDGERS", {"x": {"ts": time.time() + 3600, "sources": [
        {"passage": "Revenue reached EGP 21,400 million in 2025.", "title": "ar"}]}})
    out = a.send("what was Edita revenue and profit")
    assert "9.9" in seen[-1] and seen[-1].startswith("[meshpool] These figures are not in any source")
    assert out == "Revenue was EGP 21.4 billion. Net profit: I could not source it."
    assert len(seen) == 2                                  # once: the corrected reply is shown, not checked again


def test_the_ground_truth_scorer_matches_to_the_rounding_in_any_unit():
    import importlib.util
    spec = importlib.util.spec_from_file_location("research_bench", Path(__file__).resolve().parents[2] / "testkit" / "research_bench.py")
    rb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rb)
    assert rb.matches(5.497e9, 5.497e9, "money") and rb.matches(5.5e9, 5.497e9, "money")       # 5.5 billion: 3 significant digits
    assert not rb.matches(5.6e9, 5.497e9, "money") and not rb.matches(5.0e9, 5.497e9, "money")
    assert rb.matches(3.8, 3.8, "percent") and rb.matches(3.9, 3.8, "percent") and not rb.matches(4.5, 3.8, "percent")
    items = json.loads((Path(__file__).resolve().parents[2] / "testkit" / "research_truth.json").read_text(encoding="utf-8"))["items"]
    assert len(items) >= 12 and all(i["kind"] in ("money", "percent") and i["source_hint"] and i["verified"] == "" for i in items)


def test_empty_or_null_series_payloads_do_not_crash_a_country_question(monkeypatch):
    O = _macro_fixture(monkeypatch)
    real = O._get_text

    def get_text(url, timeout=12):
        if "datamapper/api/v1/GGXWDG_NGDP/EGY" in url:
            return json.dumps({"values": {"GGXWDG_NGDP": {"EGY": None}}})      # the IMF has no data for the country
        if "/country/EGY/indicator/GC.DOD" in url:
            return json.dumps([{"page": 1}, None])                            # the World Bank answers with no rows
        return real(url, timeout)
    monkeypatch.setattr(O, "_get_text", get_text)
    monkeypatch.setattr(W, "search", lambda *a, **k: [])
    assert O.render_series("https://www.imf.org/external/datamapper/api/v1/GGXWDG_NGDP/EGY") == ""
    assert O.render_series("https://api.worldbank.org/v2/country/EGY/indicator/GC.DOD.TOTL.GD.ZS?format=json&mrv=8") == ""
    out = W.deep_research("Egypt government debt share of GDP", budget_s=20)      # names what it could not read, never raises
    assert "Egypt" in out


def test_indian_crore_and_lakh_figures_are_read_in_rupees():
    vals = {round(v) for v, _, _ in W._numbers("Total revenue was Rs 4,37,928 crore; PAT 0.31 lakh crore; ten lakh units 10,00,000 lakh")}
    assert 4379280000000 in vals and 310000000000 in vals
    assert W.verify_numbers("Revenue was INR 4.38 lakh crore.", _leds=[{"sources": [{"passage": "Total revenue Rs 4,37,928 crore", "title": "", "url": "u", "at": "", "sha": "", "pages": ""}]}]).startswith("All 1")


def test_a_bare_table_figure_is_tried_at_the_scale_of_its_table_heading():
    import importlib.util
    spec = importlib.util.spec_from_file_location("research_bench", Path(__file__).resolve().parents[2] / "testkit" / "research_bench.py")
    rb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rb)
    text = "All figures in Rs crore. Revenue from operations 73,303.08 65,757.33 437,927.77 345,966.97"
    assert any(rb.matches(v, 4379280000000, "money") for v in rb.bare_scaled(W._numbers(text)))
    assert not any(rb.matches(v, 4379280000000, "money") for v in rb.bare_scaled(W._numbers("Revenue from operations 12,345.00")))


def test_the_figure_check_reads_a_bare_table_cell_in_the_unit_of_its_heading():
    src = {"sources": [{"passage": "Consolidated, Rs crore. Revenue from operations 73,303.08 65,757.33 437,927.77 345,966.97",
                        "title": "", "url": "u", "at": "", "sha": "", "pages": ""}]}
    ok = lambda a: W.verify_numbers(a, _leds=[src])  # noqa: E731
    assert ok("Revenue was INR 4.38 lakh crore.").startswith("All 1")
    assert ok("Revenue was Rs 4,37,928 crore.").startswith("All 1")
    assert ok("Revenue was INR 4.379 trillion.").startswith("All 1")
    assert "NOT found" in ok("Revenue was INR 9.9 lakh crore.")
    plain = {"sources": [{"passage": "Revenue from operations 437,927.77", "title": "", "url": "u", "at": "", "sha": "", "pages": ""}]}
    assert "NOT found" in W.verify_numbers("Revenue was INR 4.38 lakh crore.", _leds=[plain])   # no unit in the source: no leap of scale


# ---- a connected data vendor answers first ---------------------------------------------------------------------------
def _fake_vendor(monkeypatch, result=None, boom=None, connected=True):
    from meshpool_harness import marketdata as M
    from meshpool_harness.marketdata import base as MB
    seen = []

    class V:
        id, name = "capiq", "S&P Capital IQ"
    monkeypatch.setattr(M, "connected", lambda: [V()] if connected else [])

    def fetch(kind, ref, *a, **k):
        seen.append((kind, ref))
        if boom:
            raise boom
        return result
    monkeypatch.setattr(M, "fetch", fetch)
    monkeypatch.setattr(M, "last_errors", lambda: {"capiq": "signed out"})
    return seen, MB


def test_a_connected_vendor_answers_a_company_question_first_and_is_in_the_ledger(monkeypatch):
    seen, MB = _fake_vendor(monkeypatch)
    res = MB.Result("fundamentals", "ADSK", "capiq", "S&P Capital IQ (meshpool connector), retrieved 2026-12-09",
                    rows=[MB.Datum("Revenue", 5497.0, "USD m", "FY2024")], retrieved="2026-12-09")
    seen, MB = _fake_vendor(monkeypatch, result=res)
    monkeypatch.setattr(W, "search", lambda *a, **k: [{"title": "ar", "url": "https://autodesk.com/ar.pdf", "snippet": ""}])
    monkeypatch.setattr(W, "fetch", lambda u, refresh=False: _page(u, "## Page 3\nAutodesk total revenue was $5,497 million in fiscal 2024."))
    out = W.deep_research("Autodesk (ADSK) revenue fiscal 2024", budget_s=20)
    assert seen[0] == ("fundamentals", "ADSK")
    assert "Licensed data: S&P Capital IQ" in out and "connector://capiq/fundamentals/ADSK" in out and "Revenue: 5497.0" in out
    assert "autodesk.com" in out                                              # the web is still the second source
    assert "Corroborated by 2 independent publishers" in out


def test_a_vendor_that_fails_or_is_absent_changes_nothing(monkeypatch):
    for kw in (dict(boom=RuntimeError("licence expired")), dict(result=None), dict(connected=False)):
        seen, _ = _fake_vendor(monkeypatch, **kw)
        monkeypatch.setattr(W, "search", lambda *a, **k: [{"title": "ar", "url": "https://autodesk.com/ar.pdf", "snippet": ""}])
        monkeypatch.setattr(W, "fetch", lambda u, refresh=False: _page(u, "## Page 3\nAutodesk total revenue was $5,497 million in fiscal 2024."))
        out = W.deep_research("Autodesk (ADSK) revenue fiscal 2024", budget_s=20)
        assert "autodesk.com/ar.pdf" in out and "connector://" not in out
        assert ("Licensed data" in out) == bool(kw.get("boom") or "result" in kw)       # a trail note, only when one was asked
    assert not seen


def test_a_non_company_question_never_asks_a_vendor(monkeypatch):
    seen, _ = _fake_vendor(monkeypatch)
    monkeypatch.setattr(W, "search", lambda *a, **k: [])
    W.deep_research("What is the best pasta shape for carbonara", budget_s=10)
    assert not seen


def test_parallel_and_mojeek_are_off_by_default_and_exa_stays_on(monkeypatch):
    for k in ("MH_PARALLEL", "MH_MOJEEK"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("MH_SEARCH_CACHE_S", "0")
    monkeypatch.setattr(W, "_COOL", {})                    # an engine rested by an earlier test in this worker
    monkeypatch.setattr(S, "resting_until", lambda n: 0.0)
    called = []

    def eng(name):
        def f(q, n=8, recency="", region=""):
            called.append(name)
            return [{"title": q, "url": f"https://{name.lower()}.example.com/{q.replace(' ', '-')}", "snippet": q}] * 2
        return f
    for name, attr in W.ENGINES.items():
        monkeypatch.setattr(W, attr, eng(name))
    W.search("zzz default engines question", 20)
    assert "Parallel" not in called and "Mojeek" not in called and "Exa" in called
    monkeypatch.setenv("MH_PARALLEL", "1")
    monkeypatch.setenv("MH_MOJEEK", "1")
    W._SEARCH_CACHE.clear()
    called.clear()
    W.search("zzz flagged engines question", 20)
    assert "Parallel" in called
