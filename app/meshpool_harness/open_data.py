"""Keyless open sources for research: news headlines, scholarly works, and macro data series.

Search engines throttle a customer's network after a few dozen quick queries (Bing then serves unrelated pages), so
research() also asks sources that publish for programs and need no key: Google News' RSS feed, Crossref, OpenAlex,
FRED's CSV download, the World Bank API and the open exchange-rate feed. Each answers a script that names itself,
at a rate far below its limits, and each row carries a URL the page reader can open (a data series is text).
No site's terms are worked around: these are the interfaces the sites publish for this use.
"""
from __future__ import annotations

import datetime as _dt
import json
import re
import time
import urllib.parse
from html import unescape

from meshpool_harness import web
from meshpool_harness.web import WebError

_UA = "meshpool research (hello@meshpool.ai)"
_CACHE: dict[str, tuple[float, object]] = {}


def _cached(key: str, ttl: float, make):
    hit = _CACHE.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    val = make()
    _CACHE[key] = (time.time(), val)
    return val


def _get_text(url: str, timeout: float = 12) -> str:
    from meshpool_harness import offline
    if offline.blocked():
        raise WebError("offline mode: the web is off")
    st, hdr, body, _ = web._get(url, timeout=timeout, headers={"User-Agent": _UA, "Accept": "*/*"})
    if st != 200:
        raise WebError(f"{urllib.parse.urlparse(url).netloc} answered {st}")
    return web._decode(body, hdr.get("content-type", ""))


def news(query: str, n: int = 6) -> list[dict]:
    """Recent headlines for a query from Google News' RSS feed. The link opens the publisher's page."""
    def make():
        url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
            {"q": query, "hl": "en-US", "gl": "US", "ceid": "US:en"})
        text = _get_text(url)
        rows = []
        for item in re.findall(r"<item>(.*?)</item>", text, re.S):
            def tag(name):
                m = re.search(rf"<{name}[^>]*>(.*?)</{name}>", item, re.S)
                return unescape(re.sub(r"<!\[CDATA\[|\]\]>", "", m.group(1))).strip() if m else ""
            title, link, src, date = tag("title"), tag("link"), tag("source"), tag("pubDate")
            if title and link.startswith("http"):
                rows.append({"title": title, "url": link, "snippet": f"{src}, {date[:16]}".strip(", "), "date": date})
        return rows
    return _cached("news:" + query.lower(), 600, make)[:n]


def scholar(query: str, n: int = 4) -> list[dict]:
    """Scholarly works on a topic: Crossref (DOI landing pages) and OpenAlex."""
    def make():
        rows = []
        try:
            j = json.loads(_get_text("https://api.crossref.org/works?" + urllib.parse.urlencode(
                {"query": query, "rows": n, "select": "title,URL,abstract,container-title,issued",
                 "mailto": "hello@meshpool.ai"})))
            for w in j.get("message", {}).get("items", []):
                t = (w.get("title") or [""])[0]
                if t and w.get("URL"):
                    year = ((w.get("issued") or {}).get("date-parts") or [[""]])[0][0]
                    rows.append({"title": t, "url": w["URL"], "date": str(year),
                                 "snippet": re.sub(r"<[^>]+>", " ", w.get("abstract") or "")[:300] or
                                 ", ".join(w.get("container-title") or [])})
        except (WebError, ValueError):
            pass
        try:
            j = json.loads(_get_text("https://api.openalex.org/works?" + urllib.parse.urlencode(
                {"search": query, "per-page": n, "select": "title,doi,publication_year,primary_location",
                 "mailto": "hello@meshpool.ai"})))
            for w in j.get("results", []):
                if w.get("title") and w.get("doi"):
                    rows.append({"title": w["title"], "url": w["doi"], "date": str(w.get("publication_year") or ""),
                                 "snippet": ""})
        except (WebError, ValueError):
            pass
        return rows
    return _cached("scholar:" + query.lower(), 3600, make)[:n * 2]


# ---------- macro data ----------------------------------------------------------------------------------------------
_FRED = (                                                       # pattern in the question -> FRED series, transformation
    (r"fed(eral)? funds|policy rate|fed rate|interest rate", "FEDFUNDS", "", "Federal funds rate, percent"),
    (r"\bcpi\b|inflation|consumer prices", "CPIAUCSL", "pc1", "US CPI, percent change from a year earlier"),
    (r"core pce|\bpce\b", "PCEPILFE", "pc1", "US core PCE, percent change from a year earlier"),
    (r"unemployment", "UNRATE", "", "US unemployment rate, percent"),
    (r"10[- ]?year|treasury yield", "DGS10", "", "10-year Treasury yield, percent"),
    (r"\bgdp\b", "A191RL1Q225SBEA", "", "US real GDP growth, annualised quarterly percent"),
    (r"mortgage", "MORTGAGE30US", "", "30-year mortgage rate, percent"),
    (r"\boil\b|\bwti\b", "DCOILWTICO", "", "WTI crude oil, US$ per barrel"),
    (r"\bbrent\b", "DCOILBRENTEU", "", "Brent crude oil, US$ per barrel"),
    (r"s&p ?500", "SP500", "", "S&P 500 index"),
)
_US_OFFICIAL = (                                                # pattern, feed URL, what it is
    (r"fed(eral)? funds|policy rate|fed rate|interest rate|\beffr\b",
     "https://markets.newyorkfed.org/api/rates/unsecured/effr/last/8.json",
     "New York Fed: effective federal funds rate, latest days (percentRate, targetRateFrom/To)"),
    (r"\bcpi\b|inflation|consumer prices",
     "https://api.bls.gov/publicAPI/v1/timeseries/data/CUUR0000SA0",
     "BLS: CPI-U all items index, monthly (inflation is the change from the same month a year earlier)"),
    (r"unemployment|jobless",
     "https://api.bls.gov/publicAPI/v1/timeseries/data/LNS14000000",
     "BLS: US unemployment rate, monthly, percent"),
)
_WB = (
    (r"inflation|\bcpi\b|consumer prices", "FP.CPI.TOTL.ZG", "inflation, consumer prices (annual %)"),
    (r"gdp growth|economic growth|\bgdp\b", "NY.GDP.MKTP.KD.ZG", "GDP growth (annual %)"),
    (r"unemployment", "SL.UEM.TOTL.ZS", "unemployment (% of labour force)"),
    (r"population", "SP.POP.TOTL", "population"),
    (r"current account", "BN.CAB.XOKA.GD.ZS", "current account balance (% of GDP)"),
)
_FX = re.compile(r"\b(exchange rate|fx|currency|pound|dollar|euro|yen|riyal|dirham|lira|egp|aed|sar|eur|gbp|jpy|try)\b", re.I)
_CODES = {"egyptian pound": "EGP", "egp": "EGP", "saudi riyal": "SAR", "riyal": "SAR", "dirham": "AED", "aed": "AED",
          "euro": "EUR", "eur": "EUR", "pound sterling": "GBP", "gbp": "GBP", "yen": "JPY", "jpy": "JPY",
          "yuan": "CNY", "lira": "TRY", "turkish lira": "TRY"}
_MACRO = re.compile("|".join([p for p, *_ in _FRED] + [p for p, *_ in _WB] + [_FX.pattern]), re.I)


def is_macro(question: str) -> bool:
    return bool(_MACRO.search(question or ""))


def _countries() -> list[tuple[str, str]]:
    def make():
        j = json.loads(_get_text("https://api.worldbank.org/v2/country?format=json&per_page=400"))
        return [(c["name"], c["id"]) for c in j[1] if c.get("region", {}).get("value", "").strip() != "Aggregates"]
    try:
        return _cached("wb-countries", 86400, make)
    except (WebError, ValueError, IndexError, KeyError):
        return []


def macro(question: str, n: int = 4) -> list[dict]:
    """Data series that answer a macro question: FRED (US), the World Bank (any country) and exchange rates."""
    q = (question or "").lower()
    rows: list[dict] = []
    since = (_dt.date.today() - _dt.timedelta(days=500)).isoformat()
    us = bool(re.search(r"\bus\b|u\.s\.|united states|american|fed(eral)?\b|treasury|wall street|\bfomc\b", q))
    named = [(name, iso) for name, iso in _countries() if re.search(r"\b" + re.escape(name.lower()) + r"\b", q)
             or (name == "Egypt, Arab Rep." and "egypt" in q) or (name == "Korea, Rep." and "korea" in q)]
    for pat, url, label in _US_OFFICIAL:                    # the issuing agencies' own feeds, before FRED
        if (us or not named) and re.search(pat, q):
            rows.append({"title": label, "url": url, "snippet": "official US source, free data feed", "date": ""})
    for pat, sid, tr, label in _FRED:
        if (us or not named) and re.search(pat, q):
            url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}&cosd={since}" + (f"&transformation={tr}" if tr else "")
            rows.append({"title": f"FRED {sid}: {label} (monthly or daily observations, latest last)", "url": url,
                         "snippet": "Federal Reserve Bank of St. Louis, free data download", "date": ""})
    for name, iso in named[:2]:
        for pat, ind, label in _WB:
            if re.search(pat, q):
                url = f"https://api.worldbank.org/v2/country/{iso}/indicator/{ind}?format=json&mrv=6"
                rows.append({"title": f"World Bank: {name} {label}, latest years", "url": url,
                             "snippet": "World Bank open data", "date": ""})
    if _FX.search(q):
        codes = {c for k, c in _CODES.items() if re.search(rf"\b{re.escape(k)}\b", q)}
        base = "USD"
        if codes:
            rows.append({"title": f"Exchange rates against the {base}: {', '.join(sorted(codes))} and more (updated daily)",
                         "url": f"https://open.er-api.com/v6/latest/{base}",
                         "snippet": "Rates By Exchange Rate API, https://www.exchangerate-api.com", "date": ""})
    try:
        rows += macro_dynamic(question, n)
    except (WebError, ValueError, KeyError, IndexError, TypeError, AttributeError) as e:
        web.swallowed(e, "open_data.macro_dynamic")
    return rows[:n + 4]


# ---- any indicator, any country: the World Bank's and the IMF's catalogues are searched, not listed by hand ------------
_ECON = re.compile(r"\b(gdp|growth|inflation|debt|deficit|surplus|reserves|exports?|imports?|trade|unemployment|poverty|population|"
                   r"wages?|income|investment|savings|fiscal|budget|tax|interest|credit|remittances|fdi|current account|"
                   r"electricity|energy|emissions|agricultur\w*|manufactur\w*|industry|services|inequality|life expectancy|"
                   r"literacy|enrol\w*|internet|mobile|urban\w*|labou?r|economy|economic|macro\w*|forecast)\b", re.I)
_NOISE = set("the a an and or of to in on for with by from at is are was were be what which how much many does do latest "
             "current recent data rate rates level levels total per percent annual year years country economy economic "
             "outlook forecast trend trends since over last".split())
_WB_BASE = "https://api.worldbank.org/v2"
_IMF_BASE = "https://www.imf.org/external/datamapper/api/v1"


def _kept(key: str, ttl: float, make):
    """In memory, then on disk (a week): the catalogues are big and change slowly."""
    hit = _CACHE.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    from meshpool_harness import web_store as _ws
    got = _ws.get("page", key)
    if got is None:
        got = make()
        from meshpool_harness import web_store
        web_store.put("page", key, got)
    _CACHE[key] = (time.time(), got)
    return got


def _wb_catalog() -> list[tuple[str, str, str]]:
    def make():
        j = json.loads(_get_text(f"{_WB_BASE}/indicator?format=json&per_page=20000&source=2", timeout=25))
        return [(i["id"], i.get("name", ""), (i.get("sourceNote") or "")[:300]) for i in ((j[1] if j and len(j) > 1 else None) or []) if i and i.get("id")]
    return [tuple(x) for x in _kept("wb-indicators", 604800, make)]


def _imf_catalog() -> list[tuple[str, str, str]]:
    def make():
        j = json.loads(_get_text(f"{_IMF_BASE}/indicators", timeout=25))
        return [(k, (v or {}).get("label", ""), ((v or {}).get("description") or "")[:300]) for k, v in ((j or {}).get("indicators") or {}).items()]
    return [tuple(x) for x in _kept("imf-indicators", 604800, make)]


def _stem(w: str) -> str:
    return re.sub(r"(ies|es|s|ing|ed)$", "", w) if len(w) > 4 else w


def _rank(catalog, q: str, k: int = 2) -> list[tuple[str, str]]:
    """The k indicators whose names best match the question's words (a name hit counts three times a description hit)."""
    words = {_stem(w) for w in re.findall(r"[a-z]{3,}", q.lower()) if w not in _NOISE}
    if not words:
        return []
    scored = []
    for iid, label, desc in catalog:
        lw = {_stem(w) for w in re.findall(r"[a-z]{3,}", label.lower())}
        dw = {_stem(w) for w in re.findall(r"[a-z]{3,}", desc.lower())}
        name_hits = len(words & lw)
        if not name_hits:
            continue
        score = name_hits * 3 + len(words & dw) - len(lw - words) * 0.15
        scored.append((score, iid, label))
    scored.sort(reverse=True)
    return [(i, l) for _, i, l in scored[:k]]


def _named_countries(q: str) -> list[tuple[str, str]]:
    q = q.lower()
    return [(name, iso) for name, iso in _countries() if re.search(r"\b" + re.escape(name.lower()) + r"\b", q)
            or (name == "Egypt, Arab Rep." and "egypt" in q) or (name == "Korea, Rep." and "korea" in q)
            or (name == "Iran, Islamic Rep." and "iran" in q) or (name == "Turkiye" and "turkey" in q)][:2]


def wants_series(question: str) -> bool:
    """A question that names a country and asks about its economy, in any sector or region."""
    return bool(_ECON.search(question or "")) and bool(_named_countries(question or ""))


def macro_dynamic(question: str, n: int = 4) -> list[dict]:
    """World Bank (all of its World Development Indicators) and IMF (WEO, with forecasts) series for the countries a
    question names, found by searching the catalogues. Rows carry the data URL; render_series() turns it into text."""
    if not wants_series(question):
        return []
    rows = []
    for name, iso in _named_countries(question):
        for iid, label in _rank(_wb_catalog(), question, 2):
            rows.append({"title": f"World Bank: {name}, {label}", "url": f"{_WB_BASE}/country/{iso}/indicator/{iid}?format=json&mrv=8",
                         "snippet": "World Bank open data", "date": ""})
        for iid, label in _rank(_imf_catalog(), question, 2):
            rows.append({"title": f"IMF: {name}, {label}", "url": f"{_IMF_BASE}/{iid}/{iso}",
                         "snippet": "IMF DataMapper (World Economic Outlook, with forecasts)", "date": ""})
    return rows[:max(n, 4)]


def render_series(url: str) -> str:
    """The data of a World Bank or IMF series URL as readable lines with units and the source named, or '' when the url is not
    one of those or the answer has no data."""
    if url.startswith(_WB_BASE + "/country/"):
        j = json.loads(_get_text(url))
        pts = [r for r in (j[1] if len(j) > 1 and j[1] else []) if r.get("value") is not None]
        if not pts:
            return ""
        head = f"{pts[0]['country']['value']}: {pts[0]['indicator']['value']} (World Bank, indicator {pts[0]['indicator']['id']})"
        return head + "\n" + "\n".join(f"{r['date']}: {r['value']:,.4g}" for r in pts)
    if url.startswith(_IMF_BASE + "/"):
        j = json.loads(_get_text(url))
        out = []
        for ind, by_country in ((j or {}).get("values") or {}).items():
            meta = next((l for i, l, _ in _imf_catalog() if i == ind), ind)
            for iso, series in (by_country or {}).items():
                last = sorted((series or {}).items())[-12:]
                if not last:
                    continue
                out.append(f"{iso}: {meta} (IMF World Economic Outlook, indicator {ind}; later years are IMF projections)\n"
                           + "\n".join(f"{y}: {v}" for y, v in last))
        return "\n".join(out)
    return ""
