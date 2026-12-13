"""Fetchers: where the research engine reads its numbers. Each returns Figures that name the registry source, the URL
read and the date the source states. A fetcher that cannot read its source raises; the engine records the source as
unavailable with the reason and moves down the registry (never a silent substitute, never an invented number).

Snapshots (always available, no network):
    DamodaranSnapshot   data/damodaran.json: country risk, ratings table, Emerging Markets industry averages
    IMFSnapshot         data/imf_weo.json: five-year-ahead real growth and inflation (WEO October 2026)
Live (through meshpool_harness.offline.require(), so nothing is sent when the internet is off):
    TreasuryLive        U.S. Treasury daily par yield curve, 10-year
    DamodaranERPLive    Damodaran's monthly implied equity risk premium
    CBELive             Central Bank of Egypt fixed-coupon treasury bond auction results (accepted weighted yield)
    UAETBondsLive       UAE Ministry of Finance T-Bond / T-Sukuk auction releases (yield to maturity per tranche)
Snapshot: PegSnapshot (data/pegs.json), the dollar pegs that make today's US rate the local rate where no local
yield can be read (Saudi Arabia: NDMC releases carry no yields).

    default_fetchers(live=True)     # the set build_dcf uses; live=False for offline runs and tests
"""
from __future__ import annotations

import datetime as dt
import difflib
import html
import json
import re
import time
import urllib.request
from functools import lru_cache
from pathlib import Path

from .records import Confidence, Figure, SourceRef

DATA = Path(__file__).with_name("data")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
TREASURY = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml"
            "?data=daily_treasury_yield_curve&field_tdr_date_value={year}")
DAMODARAN_HOME = "https://pages.stern.nyu.edu/~adamodar/New_Home_Page/home.htm"
CBE_FIXED = "https://www.cbe.org.eg/en/auctions/egp-t-bonds-fixed-coupon"


class Unavailable(RuntimeError):
    """The source could not be read (blocked, offline, moved, or the page did not hold the figure)."""


def get(url: str, timeout: float = 30, tries: int = 3, label: str = "") -> str:
    """One page through the offline guard, with exponential back-off on 429 and 5xx (brief, appendix B, fallback 6).
    Cached (netcache: in this process, and on disk for the day; these sources change at most daily) and held to the
    build's fetch deadline: every try's timeout and every back-off fits in what is left of it, and a source that does
    not answer in time falls back to the last copy saved, which the reply names with its date."""
    from meshpool_harness import offline as _OFF
    try:
        _OFF.require()
    except Exception as e:  # noqa: BLE001 - the offline guard has its own exception type
        raise Unavailable(f"the internet is off ({e})") from e
    from . import budget, netcache

    def read(first_timeout: float) -> str:
        last = None
        for i in range(tries):
            try:
                t = first_timeout if i == 0 else budget.fetch_timeout(timeout)
            except budget.Spent as e:
                last = e
                break
            try:
                req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en"})
                with urllib.request.urlopen(req, timeout=t) as r:
                    text = r.read().decode("utf-8", "replace")
                if re.search(r"(?i)request rejected|access denied|are you a robot", text[:2000]):
                    raise Unavailable(f"{url} refused the automated request")
                return text
            except Unavailable:
                raise
            except urllib.error.HTTPError as e:
                last = e
                if e.code not in (429, 500, 502, 503, 504):
                    break
            except Exception as e:  # noqa: BLE001 - network errors of every kind end in Unavailable
                last = e
            j = budget.current()
            if i + 1 < tries and (j is None or j.fetch_left() > 2 ** i + 1):
                time.sleep(2 ** i)
            else:
                break
        raise Unavailable(f"{url}: {last}")
    try:
        return netcache.fetch(url, read, ttl=6 * 3600, disk=True, label=label or _label(url), timeout=timeout)
    except Unavailable:
        raise
    except budget.Spent as e:
        raise Unavailable(f"{url}: {e}") from e


def _label(url: str) -> str:
    u = url.lower()
    if "treasury.gov" in u:
        return "The US Treasury yield feed"
    if "stern.nyu.edu" in u:
        return "Damodaran's page"
    if "cbe.org.eg" in u:
        return "The Central Bank of Egypt auction page"
    return url.split("/")[2] if "//" in url else url


def rendered(url: str, timeout_ms: int = 60000) -> str:
    """A page's text after its scripts run, with the bundled headless browser (meshpool ships Playwright for its
    browser engine). Through the offline guard; Unavailable when there is no browser or the site refuses. Cached like
    get(), and its 60 s wait cut to what is left of the build's fetch deadline."""
    from meshpool_harness import offline as _OFF
    try:
        _OFF.require()
    except Exception as e:  # noqa: BLE001
        raise Unavailable(f"the internet is off ({e})") from e
    from . import budget, netcache
    try:
        return netcache.fetch("rendered:" + url, lambda t: _rendered(url, int(t * 1000)), ttl=6 * 3600, disk=True,
                              label=_label(url) + " (rendered)", timeout=timeout_ms / 1000)
    except Unavailable:
        raise
    except budget.Spent as e:
        raise Unavailable(f"{url}: {e}") from e


def _rendered(url: str, timeout_ms: int) -> str:
    try:
        from playwright.sync_api import sync_playwright
    except Exception as e:  # noqa: BLE001
        raise Unavailable(f"no headless browser to render {url}: {e}") from e
    try:
        from meshpool_harness.browser_use import launch_chromium   # the one place meshpool finds and starts Chromium
        with sync_playwright() as pw:
            b = launch_chromium(pw, headless=True)
            try:
                pg = b.new_page(user_agent=UA)
                pg.goto(url, wait_until="networkidle", timeout=timeout_ms)
                text = pg.evaluate("document.body.innerText")
            finally:
                b.close()
    except Exception as e:  # noqa: BLE001
        raise Unavailable(f"{url} could not be rendered: {str(e)[:200]}") from e
    if re.search(r"(?i)request (was )?rejected|access denied", text[:2000]):
        raise Unavailable(f"{url} refused the automated request")
    return text


# ---- live fetchers: one read per source per input and country, shared by every build in the process --------------
LIVE_TTL = 6 * 3600.0              # a good read stands this long
FAIL_TTL = 120.0                   # a failed read is not retried for this long (one build asks the same source often)
_LIVE: dict = {}
_LIVE_GUARD = __import__("threading").Lock()


def _live_memo(fn):
    """Wrap a live fetcher's fetch: the same (source, input, country) asked again is answered from the first read; a
    caller that finds a read in flight waits for it only within the build's fetch deadline, then the engine moves on
    to the next source (the saved snapshot)."""
    import functools
    import threading

    @functools.wraps(fn)
    def wrapper(self, req):
        if getattr(self, "text", None) is not None or getattr(self, "pages", None) is not None:
            return fn(self, req)                       # a test's page: no cache
        from . import budget, netcache
        if not netcache.enabled():
            return fn(self, req)
        from .registry import country_code
        key = (type(self).__name__, req.input_key, country_code(getattr(req.company, "country", "") or ""))
        now = time.monotonic()
        with _LIVE_GUARD:
            ent = _LIVE.get(key)
            if ent and ent["done"].is_set() and now - ent["t"] > (LIVE_TTL if ent["ok"] else FAIL_TTL):
                ent = None
            mine = ent is None
            if mine:
                ent = _LIVE[key] = {"done": threading.Event(), "t": now, "ok": False, "val": None}
        if mine:
            try:
                ent["val"], ent["ok"] = fn(self, req), True
            except Exception as e:  # noqa: BLE001 - kept briefly, raised to every caller as the source's reason
                ent["val"] = e
            finally:
                ent["t"] = time.monotonic()
                ent["done"].set()
        else:
            j = budget.current()
            wait = j.fetch_left() if j is not None else 60.0
            if not ent["done"].wait(max(0.0, wait)):
                raise Unavailable(f"{type(self).__name__.replace('Live', '')} did not answer within the build's time "
                                  "for reading sources")
        if not ent["ok"]:
            raise ent["val"] if isinstance(ent["val"], Exception) else Unavailable("no answer")
        return list(ent["val"] or [])
    return wrapper


def warm(fetchers: list, company, keys=("risk_free_usd", "risk_free_local", "equity_risk_premium")) -> None:
    """Start every live fetcher's read for this company at once, before the research asks for them one by one, and
    wait at most the build's fetch time: the slow ones finish in the background (or are given up) while the research
    goes on with the saved snapshots. The research then reads each from the shared cache."""
    from . import budget
    from .engine import FetchRequest
    jobs = []
    for f in fetchers:
        if not getattr(f, "_live", False) or getattr(f, "text", None) is not None or getattr(f, "pages", None) is not None:
            continue
        for k in keys:
            for sid in tuple(f.source_ids)[:1]:
                jobs.append(lambda f=f, k=k, sid=sid: f.fetch(FetchRequest(k, sid, company, {})))
    if jobs:
        budget.parallel(jobs)


def clear_live() -> None:
    with _LIVE_GUARD:
        _LIVE.clear()


@lru_cache(maxsize=None)
def _json(name: str) -> dict:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def damodaran() -> dict:
    return _json("damodaran.json")


def imf() -> dict:
    return _json("imf_weo.json")


COUNTRY_NAMES = {"EG": "Egypt", "SA": "Saudi Arabia", "AE": "United Arab Emirates", "US": "United States",
                 "KW": "Kuwait", "QA": "Qatar", "BH": "Bahrain", "OM": "Oman", "JO": "Jordan", "MA": "Morocco",
                 "GB": "United Kingdom", "NG": "Nigeria", "IN": "India", "DE": "Germany", "FR": "France"}


REGIONS = (  # how annual reports name regions -> Damodaran's regional averages (ctryprem.xlsx)
    (r"western europe|\beurope\b|european union|\beu\b|euro ?zone|أوروبا|اوروبا", "Western Europe"),
    (r"eastern europe|\bcis\b|russia|أوروبا الشرقية", "Eastern Europe"),
    (r"north america|usa (and|&) canada|americas|أمريكا الشمالية", "North America"),
    (r"latin america|south america|central america|أمريكا اللاتينية|أمريكا الجنوبية", "Central and South America"),
    (r"middle east|\bgcc\b|gulf|\bmena\b|arab (countries|world)|الخليج|الشرق الأوسط|الدول العربية", "Middle East"),
    (r"\bafrica\b|أفريقيا|افريقيا", "Africa"),
    (r"\basia\b|far east|آسيا|اسيا", "Asia"),
    (r"australia|oceania", "Australia & New Zealand"),
    (r"caribbean", "Caribbean"),
    (r"export|international|abroad|overseas|foreign|rest of (the )?world|other countries|outside|تصدير|صادرات|الخارج",
     "Global"),
)


def region_of(name: str) -> str:
    """Damodaran's region for a name an annual report uses ('Europe', 'GCC', 'Exports'); '' when it is none."""
    low = (name or "").strip().lower()
    return next((reg for pat, reg in REGIONS if re.search(pat, low)), "")


def crp_history(country: str) -> dict:
    """A country's rating-based premium in each January edition since 2012 (Damodaran's archive, bundled):
    {"editions": [(year, premium, rating)], "region": str, "url": str}; empty editions when the country is not there."""
    h = damodaran().get("crp_history") or {}
    row = (h.get("rows") or {}).get(country_name(country)) or {}
    eds = [(y, float(v[0]), str(v[1] or "")) for y, v in sorted(row.items())
           if y.isdigit() and isinstance(v, list) and v and isinstance(v[0], (int, float))]
    return {"editions": eds, "region": row.get("region", ""), "url": h.get("url", "")}


def country_name(country: str) -> str:
    from .registry import country_code
    c = country_code(country)
    return COUNTRY_NAMES.get(c, (country or "").strip().title())


INDUSTRY_SYNONYMS = {"furniture": "Furn/Home Furnishings", "carpet": "Furn/Home Furnishings",
                     "carpets": "Furn/Home Furnishings", "rugs": "Furn/Home Furnishings",
                     "textile": "Apparel", "textiles": "Apparel", "garments": "Apparel", "cement": "Building Materials",
                     "steel": "Steel", "telecom": "Telecom. Services", "banking": "Bank (Money Center)"}


# whole sector names (GICS and plain words) that mean one of Damodaran's industries and only that one. A live run
# (10 Dec 2026) valued Apple's "Technology Hardware" on the whole market and offered "Heathcare Information and
# Technology" as the closest. Words that span several industries ("retail", "banks", "real estate", "oil and gas",
# "insurance") stay out: those are asked
INDUSTRY_PHRASES = {
    "technology hardware": "Computers/Peripherals", "technology hardware, storage & peripherals": "Computers/Peripherals",
    "technology hardware, storage and peripherals": "Computers/Peripherals", "computer hardware": "Computers/Peripherals",
    "smartphones": "Computers/Peripherals", "consumer electronics": "Electronics (Consumer & Office)",
    "semiconductors": "Semiconductor", "semiconductor equipment": "Semiconductor Equip",
    "saas": "Software (System & Application)",
    "enterprise software": "Software (System & Application)", "video games": "Software (Entertainment)",
    "it services": "Computer Services", "communications equipment": "Telecom. Equipment",
    "pharmaceuticals": "Drugs (Pharmaceutical)", "pharma": "Drugs (Pharmaceutical)",
    "biotechnology": "Drugs (Biotechnology)", "biotech": "Drugs (Biotechnology)",
    "medical devices": "Healthcare Products", "hospitals": "Hospitals/Healthcare Facilities",
    "renewable energy": "Green & Renewable Energy", "renewables": "Green & Renewable Energy",
    "mining": "Metals & Mining", "gold mining": "Precious Metals", "fertilizers": "Chemical (Basic)",
    "fertilisers": "Chemical (Basic)", "petrochemicals": "Chemical (Basic)", "supermarkets": "Retail (Grocery and Food)",
    "automobiles": "Auto & Truck", "automotive": "Auto & Truck", "airlines": "Air Transport", "hotels": "Hotel/Gaming",
    "tobacco": "Tobacco", "aerospace": "Aerospace/Defense", "defense": "Aerospace/Defense",
    "asset management": "Investments & Asset Management", "investment banking": "Brokerage & Investment Banking",
}


# phrases inside a free-text industry that name one industry, wherever they sit in it ("E-commerce marketplace", the
# Etsy build of 11 Dec 2026, matched nothing and was valued on the whole market). The snapshot has no online retail
# row: Damodaran files online retailers and marketplaces under Retail (General)
INDUSTRY_PATTERNS = [
    (r"e-?commerce|online (retail|market ?place|shopping|store)|internet (retail|market ?place)|"
     r"internet (&|and) direct marketing retail|broadline retail", "Retail (General)"),
    (r"\b(carpets?|rugs?)\b|home furnishings?", "Furn/Home Furnishings"),
    # 0.0.34: a food maker's own description ("packaged snack food", "confectionery") came out as "Packaging &
    # Container" by spelling; what it makes decides the row, before any spelling match
    (r"\bsoft drinks?\b|\bbottled water\b|\bjuices?\b|non-?alcoholic bev", "Beverage (Soft)"),
    (r"\bbrewer|\bbeer\b|\bwines?\b|\bspirits\b|\bdistiller", "Beverage (Alcoholic)"),
    (r"packaged foods?|\bsnacks?\b|confection|\bbakery\b|\bbiscuits?\b|\bcakes?\b|\bdairy\b|\bcereals?\b|"
     r"\bchocolate|\bcandy\b|\bfood (products|processing|manufactur|maker|producer|company)|\bfmcg food", "Food Processing"),
]

# Yahoo Finance's industry names (Morningstar's classification) that map onto one Damodaran industry. Looked up for a
# listed company whose industry was not given or matched nothing, so a ticker never leaves it on the whole market
YAHOO_INDUSTRY = {
    "internet retail": "Retail (General)", "specialty retail": "Retail (Special Lines)", "department stores":
    "Retail (General)", "discount stores": "Retail (General)", "grocery stores": "Retail (Grocery and Food)",
    "home improvement retail": "Retail (Building Supply)", "auto & truck dealerships": "Retail (Automotive)",
    "apparel retail": "Retail (Special Lines)", "luxury goods": "Apparel", "apparel manufacturing": "Apparel",
    "footwear & accessories": "Shoe", "textile manufacturing": "Apparel", "furnishings, fixtures & appliances":
    "Furn/Home Furnishings", "internet content & information": "Software (Internet)", "software—application":
    "Software (System & Application)", "software - application": "Software (System & Application)",
    "software—infrastructure": "Software (System & Application)", "software - infrastructure":
    "Software (System & Application)", "information technology services": "Computer Services",
    "consumer electronics": "Electronics (Consumer & Office)", "computer hardware": "Computers/Peripherals",
    "semiconductors": "Semiconductor", "semiconductor equipment & materials": "Semiconductor Equip",
    "communication equipment": "Telecom. Equipment", "telecom services": "Telecom. Services",
    "electronic gaming & multimedia": "Software (Entertainment)", "entertainment": "Entertainment",
    "banks—regional": "Banks (Regional)", "banks - regional": "Banks (Regional)", "banks—diversified":
    "Bank (Money Center)", "banks - diversified": "Bank (Money Center)", "capital markets":
    "Brokerage & Investment Banking", "asset management": "Investments & Asset Management", "credit services":
    "Financial Svcs. (Non-bank & Insurance)", "financial conglomerates": "Financial Svcs. (Non-bank & Insurance)",
    "insurance—diversified": "Insurance (General)", "insurance - diversified": "Insurance (General)",
    "insurance—life": "Insurance (Life)", "insurance - life": "Insurance (Life)", "insurance—property & casualty":
    "Insurance (Prop/Cas.)", "insurance - property & casualty": "Insurance (Prop/Cas.)", "drug manufacturers—general":
    "Drugs (Pharmaceutical)", "drug manufacturers - general": "Drugs (Pharmaceutical)", "biotechnology":
    "Drugs (Biotechnology)", "medical devices": "Healthcare Products", "building materials": "Building Materials",
    "steel": "Steel", "chemicals": "Chemical (Basic)", "specialty chemicals": "Chemical (Specialty)",
    "agricultural inputs": "Chemical (Basic)", "packaged foods": "Food Processing", "beverages—non-alcoholic":
    "Beverage (Soft)", "beverages - non-alcoholic": "Beverage (Soft)", "tobacco": "Tobacco",
    "real estate—development": "Real Estate (Development)", "real estate - development": "Real Estate (Development)",
    "real estate services": "Real Estate (Operations & Services)", "restaurants": "Restaurant/Dining",
    "lodging": "Hotel/Gaming", "resorts & casinos": "Hotel/Gaming", "airlines": "Air Transport",
    "auto manufacturers": "Auto & Truck", "auto parts": "Auto Parts", "oil & gas integrated": "Oil/Gas (Integrated)",
    "oil & gas e&p": "Oil/Gas (Production and Exploration)", "utilities—regulated electric": "Utility (General)",
    "utilities - regulated electric": "Utility (General)", "specialty industrial machinery": "Machinery",
    "farm & heavy construction machinery": "Machinery", "aerospace & defense": "Aerospace/Defense",
    "education & training services": "Education", "advertising agencies": "Advertising",
}
# the sector when its industry is not in the map above: the nearest broad row
YAHOO_SECTOR = {"consumer cyclical": "Retail (General)", "consumer defensive": "Food Processing",
                "technology": "Software (System & Application)", "communication services": "Telecom. Services",
                "healthcare": "Healthcare Products", "financial services": "Financial Svcs. (Non-bank & Insurance)",
                "industrials": "Machinery", "basic materials": "Chemical (Basic)", "energy": "Oil/Gas (Integrated)",
                "utilities": "Utility (General)", "real estate": "Real Estate (General/Diversified)"}


def industry_of_listing(industry: str, sector: str = "") -> tuple:
    """(Damodaran's industry, how) for a listing's industry and sector as Yahoo Finance gives them; (None, "") for none."""
    ind, sec = re.sub(r"\s+", " ", str(industry or "").strip().lower()), str(sector or "").strip().lower()
    if not ind and not sec:
        return None, ""
    rows = damodaran()["em_industries"]["rows"]
    name = YAHOO_INDUSTRY.get(ind) or YAHOO_INDUSTRY.get(ind.replace("—", " - "))
    if name in rows:
        return name, f"the listing's industry ({industry})"
    if ind and industry_matched(ind):
        return industry_row(ind)[0], f"the listing's industry ({industry})"
    name = YAHOO_SECTOR.get(sec)
    if name in rows:
        return name, f"the listing's sector ({sector}; its industry {industry or 'not given'} has no row of its own)"
    return None, ""


def _pattern_industry(industry: str):
    low = (industry or "").strip().lower()
    return next((name for rx, name in INDUSTRY_PATTERNS if re.search(rx, low)), None) if low else None


def _industry_hits(industry: str) -> list:
    rows = damodaran()["em_industries"]["rows"]
    names = [n for n in rows if not n.startswith("Total Market")]
    low = (industry or "").strip().lower()
    if not low:
        return []
    exact = [n for n in names if n.lower() == low]
    if exact:
        return exact
    hits = [n for n in names if re.search(r"(?<![a-z])" + re.escape(low) + r"(?![a-z])", n.lower())]
    toks = [_stems(t) for t in re.findall(r"[a-z]+", low) if len(t) >= 3]
    if toks:                                # the same words with a plural or -ing taken off: siblings count too
        for n in names:
            ws = set().union(*(_stems(w) for w in re.findall(r"[a-z]+", n.lower())))
            if n not in hits and all(t & ws for t in toks):
                hits.append(n)
    return hits


def _stems(w: str) -> set:
    out = {w}
    for suf in ("ings", "ing", "es", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 4:
            out.add(w[: -len(suf)])
    return out


def industry_matched(industry: str) -> bool:
    """Whether a free-text industry names exactly one of Damodaran's industries: not the Total Market fallback, and
    not a word several industries share ("Retail", "Real Estate"), which is asked instead of taking the first."""
    name, _ = industry_row(industry)
    if not (industry or "").strip() or name.startswith("Total Market"):
        return False
    # a name matched only by spelling (no row shares its words) is asked: "Retailing" is not "Restaurant/Dining";
    # and so is one whose synonym points elsewhere ("Banking" is not "Brokerage & Investment Banking")
    if INDUSTRY_PHRASES.get(re.sub(r"\s+", " ", (industry or "").strip().lower())) == name:
        return True                              # a whole sector name that means this one industry
    if _pattern_industry(industry) == name:
        return True                              # a phrase in it names one industry ("E-commerce marketplace")
    hits = _industry_hits(industry)
    syn = INDUSTRY_SYNONYMS.get((industry or "").strip().lower())
    return len(hits) == 1 and (syn is None or syn == hits[0])


def industry_close(industry: str, n: int = 3) -> list:
    """The names to offer for an industry that matched none, or several: the rows sharing its words, a synonym,
    then the nearest spellings."""
    rows = damodaran()["em_industries"]["rows"]
    names = [x for x in rows if not x.startswith("Total Market")]
    out = list(_industry_hits(industry))
    ph = INDUSTRY_PHRASES.get(re.sub(r"\s+", " ", (industry or "").strip().lower()))
    if ph and ph not in out:
        out.insert(0, ph)
    toks = [t for t in re.findall(r"[a-z]+", (industry or "").lower()) if len(t) >= 3]
    for t in toks:
        syn = INDUSTRY_SYNONYMS.get(t)
        if syn and syn in rows and syn not in out:
            out.append(syn)
        out += [x for x in names if x not in out and any(w.startswith(t[:4]) for w in re.findall(r"[a-z]+", x.lower()))]
    out += [x for x in difflib.get_close_matches(industry or "", names, n=n, cutoff=0.5) if x not in out]
    return out[:max(n, len(_industry_hits(industry)))]


def industry_row(industry: str) -> tuple:
    """(Damodaran Emerging Markets industry name, its row) for a free-text industry; ('Total Market', row) when
    nothing matches closely. The match is reported, so a wrong mapping is visible."""
    rows = damodaran()["em_industries"]["rows"]
    names = [n for n in rows if not n.startswith("Total Market")]
    low = (industry or "").strip().lower()
    if low:
        phrase = INDUSTRY_PHRASES.get(re.sub(r"\s+", " ", low))
        if phrase in rows:
            return phrase, rows[phrase]
        hit = next((n for n in names if n.lower() == low), None)
        phrase = None if hit else _pattern_industry(low)
        if phrase in rows:
            return phrase, rows[phrase]
        hit = next((n for n in names if n.lower() == low), None) or next(
            (n for n in names if re.search(r"(?<![a-z])" + re.escape(low) + r"(?![a-z])", n.lower())), None)
        if hit is None:
            close = difflib.get_close_matches(industry, names, n=1, cutoff=0.6)
            hit = close[0] if close else None
        if hit:
            return hit, rows[hit]
    tot = next((n for n in rows if n.startswith("Total Market (without financials)")), None) or "Total Market"
    return tot, rows[tot]


def dm_row(industry: str, us: bool) -> tuple:
    """(industry name, row, table) from Damodaran's US table (a US company) or his Global one (any other developed
    market): the developed-market beta and debt weight, matched by the same industry names as the Emerging Markets
    table. (None, None, None) when the snapshot has no developed-market table."""
    d = damodaran()
    t = d.get("us_industries" if us else "global_industries")
    if not t:
        return None, None, None
    name, _ = industry_row(industry)
    for n in (name, "Total Market (without financials)", "Total Market"):
        if n and t["rows"].get(n):
            return n, t["rows"][n], t                  # the name of the row actually used
    return None, None, t


def _fig(value, unit, sid, url, as_of, note, conf=Confidence.HIGH, page="") -> Figure:
    return Figure(value=value, unit=unit, source=SourceRef(sid, url=url, as_of=as_of, page=page,
                                                           publisher=_PUB.get(sid, "")),
                  confidence=conf, retrieved=dt.date.today().isoformat(), note=note)


_PUB = {"damodaran_ctryprem": "A. Damodaran, NYU Stern", "damodaran_betas": "A. Damodaran, NYU Stern",
        "damodaran_ratings": "A. Damodaran, NYU Stern", "damodaran_wacc": "A. Damodaran, NYU Stern",
        "damodaran_margins": "A. Damodaran, NYU Stern", "damodaran_capex": "A. Damodaran, NYU Stern",
        "damodaran_wc": "A. Damodaran, NYU Stern", "damodaran_multiples": "A. Damodaran, NYU Stern",
        "damodaran_erp": "A. Damodaran, NYU Stern", "imf_weo": "International Monetary Fund",
        "us_treasury_par_curve": "U.S. Department of the Treasury", "cbe": "Central Bank of Egypt"}


class DamodaranSnapshot:
    """Damodaran's January 2026 data, bundled (refresh with data/refresh_damodaran.py)."""
    source_ids = ("damodaran_ctryprem", "damodaran_betas", "damodaran_ratings", "damodaran_wacc", "damodaran_margins",
                  "damodaran_capex", "damodaran_wc", "damodaran_multiples")

    def fetch(self, req) -> list:
        d = damodaran()
        key, sid, p = req.input_key, req.source_id, req.params
        ct = d["countries"]
        if sid == "damodaran_ctryprem":
            name = country_name(p.get("country") or req.company.country) if key != "equity_risk_premium" \
                else "United States"
            row = ct["rows"].get(name)
            if not row and key == "country_risk_premium":      # a region from a segment note: GDP-weighted average
                reg = region_of(p.get("country") or "")
                rr = (d.get("regions") or {}).get("rows", {}).get(reg) if reg else None
                if rr:
                    what = ("all regions weighted by GDP (the destination is not stated)" if reg == "Global"
                            else f"{reg}, the countries weighted by GDP")
                    return [_fig(rr["crp"], "pct", sid, d["regions"]["url"], d["regions"]["retrieved"],
                                 f"country risk premium for {what}", page=d["regions"]["sheet"])]
            if not row:
                return []
            page = f"row {name}"
            if key == "country_risk_premium":
                return [_fig(row["crp"], "pct", sid, ct["url"], ct["as_of"],
                             f"{name} country risk premium (Moody's {row['rating']})", page=page)]
            if key == "sovereign_rating":
                return [_fig(row["rating"], "text", sid, ct["url"], ct["as_of"], f"{name} Moody's rating", page=page),
                        _fig(row["default_spread"], "pct", sid, ct["url"], ct["as_of"],
                             f"{name} sovereign default spread", page=page)]
            if key == "tax_rate_statutory":
                return [_fig(row["tax"], "pct", sid, ct["url"], ct["as_of"], f"{name} corporate tax rate", page=page)]
            if key == "equity_risk_premium":                       # mature premium: US total less the US country premium
                return [_fig(round(row["erp"] - row["crp"], 6), "pct", sid, ct["url"], ct["as_of"],
                             f"mature market ERP: US total {row['erp']:.2%} less US country premium {row['crp']:.2%}",
                             page=page)]
            return []
        em = d["em_industries"]
        name, row = industry_row(p.get("industry") or req.company.industry)
        page = f"Emerging Markets, {name}"
        field = p.get("field") or {"beta_unlevered": "bu_cash", "debt_weight": "dv", "industry_margin": "ebitda_margin",
                                   "exit_multiple": "ev_ebitda"}.get(key)
        want = {"damodaran_betas": ("bu_cash", "bu", "beta", "de", "firms"), "damodaran_wacc": ("dv", "kd"),
                "damodaran_margins": ("ebitda_margin", "op_margin"),
                "damodaran_capex": ("capex_da", "net_capex_sales", "sales_to_capital"), "damodaran_wc": ("nwc_sales",),
                "damodaran_multiples": ("ev_ebitda",)}.get(sid, ())
        if sid == "damodaran_ratings":
            cov = p.get("coverage")
            if cov is None:
                return []
            table = d["ratings"]["financial" if p.get("financial") else "large_nonfinancial"]
            band = next((b for b in table if b["low"] <= cov <= b["high"]), table[0] if cov < 0 else table[-1])
            return [_fig(band["spread"], "pct", sid, d["ratings"]["url"], d["ratings"]["as_of"],
                         f"default spread for interest coverage {cov:.2f}x: synthetic rating {band['rating']}",
                         page="large non-financial firms" if not p.get("financial") else "financial firms")]
        if field not in want or row.get(field) is None:
            return []
        unit = {"ev_ebitda": "x", "bu_cash": "ratio", "bu": "ratio", "beta": "ratio", "de": "ratio", "firms": "num",
                "capex_da": "ratio", "sales_to_capital": "ratio"}.get(field, "pct")
        return [_fig(row[field], unit, sid, em["url"], em["as_of"],
                     f"{field} for {name} ({int(row.get('firms') or 0)} firms)", page=page)]


class IMFSnapshot:
    source_ids = ("imf_weo",)

    def fetch(self, req) -> list:
        d = imf()
        cname = country_name(req.params.get("country") or req.company.country)
        row = d["rows"].get(cname.lower())
        if not row:
            return []
        field = {"inflation": "inflation", "real_gdp_growth": "real_growth"}.get(req.input_key)
        if not field:
            return []
        return [_fig(row[field], "pct", "imf_weo", d["url"].format(indicator="PCPIPCH" if field == "inflation"
                                                                     else "NGDP_RPCH", iso3=row["iso3"]),
                     d["as_of"], f"{cname} {field.replace('_', ' ')}, 2031 projection "
                                 "(WEO October 2026)", page="2031")]


class TreasuryLive:
    source_ids = ("us_treasury_par_curve",)

    def __init__(self, text: str | None = None):
        self.text = text

    _live = True

    @_live_memo
    def fetch(self, req) -> list:
        if req.input_key not in ("risk_free_usd", "risk_free_local"):
            return []
        year = dt.date.today().year
        url = TREASURY.format(year=year)
        text = self.text if self.text is not None else get(url)
        rows = []
        for ent in re.split(r"<(?:\w+:)?properties[^>]*>", text)[1:]:
            ent = re.split(r"</(?:\w+:)?properties>", ent, maxsplit=1)[0]
            d = re.search(r"<d:NEW_DATE[^>]*>(\d{4}-\d{2}-\d{2})T", ent)
            v = re.search(r"<d:BC_10YEAR(?![^>]*null=\"true\")[^>]*>([\d.]+)<", ent)
            if d and v:
                rows.append((d.group(1), float(v.group(1)) / 100))
        if not rows:
            raise Unavailable("no 10-year yield in the Treasury feed")
        d, v = max(rows)
        return [_fig(v, "pct", "us_treasury_par_curve", url, d, f"US Treasury 10-year par yield on {d}", page="BC_10YEAR")]


class EgyptRules:
    """Egyptian rules with their sources (data/egypt.json): employee profit share, oil and gas tax, the policy rate."""
    source_ids = ("egypt_rules",)

    def fetch(self, req) -> list:
        d = _json("egypt.json")
        key = {"employee_profit_share": "employee_profit_share", "policy_rate": "policy_rate",
               "tax_rate_statutory": "oil_gas_tax" if req.params.get("oil_gas") else None}.get(req.input_key)
        if not key or key not in d:
            return []
        r = d[key]
        f = _fig(r["value"], "pct", "egypt_rules", r["url"], r["as_of"], r["note"])
        return [Figure(value=f.value, unit=f.unit, source=SourceRef("egypt_rules", url=r["url"], as_of=r["as_of"],
                                                                    publisher=r["publisher"]),
                       confidence=f.confidence, retrieved=f.retrieved, note=r["note"])]


class TreasurySnapshot:
    """The last 10-year Treasury yield saved in data/rates.json: used when the live feed cannot be read (stale after a
    week, and flagged so)."""
    source_ids = ("us_treasury_par_curve",)

    def fetch(self, req) -> list:
        if req.input_key not in ("risk_free_usd", "risk_free_local"):
            return []
        r = _json("rates.json")["us_10y"]
        return [_fig(r["value"], "pct", "us_treasury_par_curve", r["url"], r["as_of"], r["note"] + " (saved copy)",
                     page="BC_10YEAR")]


class DamodaranERPLive:
    source_ids = ("damodaran_erp",)

    def __init__(self, text: str | None = None):
        self.text = text

    _live = True

    @_live_memo
    def fetch(self, req) -> list:
        if req.input_key != "equity_risk_premium":
            return []
        raw = self.text if self.text is not None else get(DAMODARAN_HOME)
        t = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", raw)))
        m = re.search(r"Implied ERP on ([A-Z][a-z]+ \d{1,2}, \d{4}) = ([\d.]+) ?%", t)
        if not m:
            raise Unavailable("the implied ERP was not found on Damodaran's home page")
        as_of = dt.datetime.strptime(m.group(1), "%B %d, %Y").date().isoformat()
        us = damodaran()["countries"]["rows"]["United States"]
        v = float(m.group(2)) / 100
        return [_fig(round(v - us["crp"], 6), "pct", "damodaran_erp", DAMODARAN_HOME, as_of,
                     f"implied ERP {v:.2%} on {m.group(1)} less the US country premium {us['crp']:.2%} (mature market)",
                     page="home page, implied ERP")]


def parse_cbe_fixed(text: str) -> list:
    """Accepted results of CBE fixed-coupon bond auctions: [{tenor, yield, date}] from the page (HTML or its text).
    The accepted block is the last 'Weighted Avg. Yield' row; 'Weighted Avg. Rate' rows are submitted bids."""
    t = html.unescape(re.sub(r"(?is)<script.*?</script>|<style.*?</style>", "", text))
    t = re.sub(r"(?i)</t[dh]>", "|", t).replace("\t", "|")       # HTML cells, or a rendered page's tab-separated text
    t = re.sub(r"(?i)</tr>", "\n", t)
    t = re.sub(r"<[^>]+>", "", t)

    def cells(label):
        out = []
        for line in t.splitlines():
            parts = [x.strip() for x in line.strip().strip("|").split("|")]
            if parts and parts[0].lower().startswith(label.lower()):
                out.append(parts[1:])
        return out
    ten, dates, ylds = cells("Tenor (Years)"), cells("Auction Date"), cells("Weighted Avg. Yield")
    if not ten or not ylds:
        return []
    tenors, accepted = ten[-1], ylds[-1]
    ad = dates[-1] if dates else []
    out = []
    for i, (a, b) in enumerate(zip(tenors, accepted)):
        try:
            d = dt.datetime.strptime(ad[i], "%d/%m/%Y").date().isoformat() if i < len(ad) else ""
            out.append({"tenor": float(a), "yield": round(float(b.replace(",", "")) / 100, 6), "date": d})
        except ValueError:
            continue
    return out


class CBELive:
    """The longest fixed-coupon EGP government bond in the latest auction results (accepted weighted average yield)."""
    source_ids = ("cbe",)

    def __init__(self, text: str | None = None):
        self.text = text

    _live = True

    @_live_memo
    def fetch(self, req) -> list:
        if req.input_key != "risk_free_local":
            return []
        from .registry import country_code
        if country_code(req.company.country) != "EG":
            return []
        res = parse_cbe_fixed(self.text if self.text is not None else get(CBE_FIXED))
        if not res and self.text is None:              # the tables are filled in by the page's script: render it
            res = parse_cbe_fixed(rendered(CBE_FIXED))
        if not res:
            raise Unavailable("no accepted fixed-coupon yields on the CBE auction page")
        best = max(res, key=lambda x: (x["tenor"], x["date"]))
        return [_fig(round(best["yield"], 6), "pct", "cbe", CBE_FIXED, best["date"],
                     f"EGP government bond, {best['tenor']:g}-year fixed coupon, accepted weighted average yield at "
                     f"the {best['date']} auction", page=f"{best['tenor']:g}-year")]


# ---- UAE: Ministry of Finance T-Bond / T-Sukuk auctions -----------------------------------------------------------
_MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov",
                                       "dec"), 1)}
_PCT = r"(\d{1,2}\.\d{1,3})\s*(?:%|per\s?cent)"
_MAT = r"matur\w*\s+(?:in\s+)?(?:the\s+)?\(?([A-Za-z]{3,9})\.?\s+(20\d\d)"
YTM_FWD = re.compile(r"(?i)" + _PCT + r"[^%]{0,90}?" + _MAT)
YTM_REV = re.compile(r"(?i)" + _MAT + r"[^%]{0,60}?" + _PCT)
UAE_QUERIES = (("UAE Treasury Sukuk Bonds auction yield to maturity", "wam.ae"),
               ("Treasury Bonds auction yield to maturity", "mof.gov.ae"),
               ("UAE Ministry of Finance Treasury Bonds auction yield to maturity percent", ""))
UAE_OFFICIAL = ("mof.gov.ae", "wam.ae")


def _month(name: str) -> int:
    return _MONTHS.get((name or "").lower()[:3], 0)


def parse_auction_yields(text: str) -> list:
    """[{yield, maturity (date)}] from an auction release: '4.95 percent for the tranche maturing in October 2029',
    'Treasury Bonds: 5.05 per cent, maturing in January 2031', 'maturing in May 2027 ... 4.32%'."""
    t = re.sub(r"\s+", " ", text or "")
    out, seen = [], set()
    for m in YTM_FWD.finditer(t):
        out.append((float(m.group(1)), m.group(2), m.group(3)))
    if not out:                                    # 'maturing in May 2027 ... 4.32%' only when the usual order is absent
        for m in YTM_REV.finditer(t):
            out.append((float(m.group(3)), m.group(1), m.group(2)))
    res = []
    for y, mon, yr in out:
        mo = _month(mon)
        if not mo or not 0.5 <= y <= 40:
            continue
        key = (round(y, 3), mo, int(yr))
        if key in seen:
            continue
        seen.add(key)
        res.append({"yield": round(y / 100, 6), "maturity": dt.date(int(yr), mo, 15)})
    return res


_DATE_PATTERNS = ((r"(20\d\d)-(\d\d)-(\d\d)", "ymd"), (r"(\d{1,2})/(\d{1,2})/(20\d\d)", "dmy"),
                  (r"([A-Z][a-z]{2,8})\.? (\d{1,2}),? (20\d\d)", "mdy"), (r"(\d{1,2}) ([A-Z][a-z]{2,8}) (20\d\d)", "dMy"))


def page_date(text: str, meta: str = "") -> str:
    """The date a page states (its metadata first, then the first date in the text), ISO; '' when none."""
    for src in (meta or "", (text or "")[:6000]):
        for pat, kind in _DATE_PATTERNS:
            m = re.search(pat, src)
            if not m:
                continue
            try:
                g = m.groups()
                if kind == "ymd":
                    d = dt.date(int(g[0]), int(g[1]), int(g[2]))
                elif kind == "dmy":
                    d = dt.date(int(g[2]), int(g[1]), int(g[0]))
                elif kind == "mdy":
                    d = dt.date(int(g[2]), _month(g[0]), int(g[1]))
                else:
                    d = dt.date(int(g[2]), _month(g[1]), int(g[0]))
                return d.isoformat()
            except ValueError:
                continue
    return ""


def _search_pages(queries, official, limit: int = 6) -> list:
    """[(url, text, date)] for the best results of the queries: official pages rendered when their text is filled in
    by script. Pages the registry blocks are never read."""
    from meshpool_harness import web
    from . import registry as _reg
    reg = _reg.load()
    urls = []
    for q, site in queries:
        try:
            for r in web.search(q, n=8, site=site):
                u = r.get("url") or ""
                if u and u not in urls and not reg.is_blocked(u):
                    urls.append(u)
        except Exception:  # noqa: BLE001 - the next query
            continue
        if len(urls) >= limit * 2:
            break
    pages = []
    for u in urls[: limit * 2]:
        text, meta = "", ""
        try:
            d = web.fetch(u)
            text, meta = d.get("text") or "", d.get("date") or ""
        except Exception as _e:  # noqa: BLE001 - one page that will not load: the next one is tried
            from meshpool_harness.core.swallowed import swallowed
            swallowed(_e, "valuation.fetchers.auction_page")
        if not parse_auction_yields(text) and any(u.split("/")[2].endswith(o) for o in official):
            try:
                text = rendered(u)
            except Unavailable:
                pass
        if parse_auction_yields(text):
            pages.append((u, text, meta))
        if len(pages) >= limit:
            break
    return pages


class UAETBondsLive:
    """The longest dirham government bond in the latest Ministry of Finance auction (yield to maturity). Official
    pages (mof.gov.ae, wam.ae) are the source; a press report of the same release is rated and kept only when it
    names the ministry, so it can corroborate or stand in at lower confidence."""
    source_ids = ("uae_mof_tbonds",)

    def __init__(self, pages: list | None = None):
        self.pages = pages                         # [(url, text, date)] for tests

    _live = True

    @_live_memo
    def fetch(self, req) -> list:
        if req.input_key != "risk_free_local":
            return []
        from . import registry as _reg
        if _reg.country_code(req.company.country) != "AE":
            return []
        reg = _reg.load()
        if self.pages is not None:
            pages = self.pages
        else:                                      # the latest months first, so the newest release is found
            t = dt.date.today()
            months = [(t.replace(day=1) - dt.timedelta(days=31 * i)) for i in range(3)]
            recent = tuple((f"Treasury Sukuk Bonds auction {m.strftime('%B %Y')} yield to maturity", "")
                           for m in months)
            pages = _search_pages(recent + UAE_QUERIES, UAE_OFFICIAL, limit=8)
        cands = []
        for url, text, meta in pages:
            host = _reg._host(url)
            official = any(host == o or host.endswith("." + o) for o in UAE_OFFICIAL)
            r = None if official else reg.rate(url, text=text)
            if r is not None and not r.can_set:
                continue
            d = page_date(text, meta)
            if not d:
                continue
            for y in parse_auction_yields(text):
                tenor = (y["maturity"] - dt.date.fromisoformat(d)).days / 365.25
                if tenor >= 0.5:
                    cands.append((d, tenor, y, url, official))
        if not cands:
            raise Unavailable("no UAE treasury auction release with yields to maturity was found")
        latest = max(c[0] for c in cands)
        recent = [c for c in cands if (dt.date.fromisoformat(latest) - dt.date.fromisoformat(c[0])).days <= 10]
        top = max(c[1] for c in recent)
        figs, hosts = [], set()
        for d, tenor, y, url, official in sorted(recent, key=lambda c: not c[4]):
            if abs(tenor - top) > 0.3 or _reg._host(url) in hosts:
                continue
            hosts.add(_reg._host(url))
            mat = y["maturity"].strftime("%B %Y")
            figs.append(Figure(value=y["yield"], unit="pct",
                               source=SourceRef("uae_mof_tbonds" if official else "unlisted", url=url, as_of=d,
                                                page=f"tranche maturing {mat}",
                                                publisher="UAE Ministry of Finance" if official else _reg._host(url)),
                               confidence=Confidence.HIGH if official else Confidence.LOW,
                               retrieved=dt.date.today().isoformat(),
                               note=f"AED government bond, {tenor:.1f}-year (maturing {mat}), yield to maturity at the "
                                    f"auction released {d}" + ("" if official else ", as reported by the press")))
        return figs


class PegSnapshot:
    """Fixed dollar pegs (data/pegs.json), each from its central bank."""
    source_ids = ("currency_pegs",)

    def fetch(self, req) -> list:
        if req.input_key != "currency_peg":
            return []
        from .registry import country_code
        d = _json("pegs.json")
        row = d["rows"].get(country_code(req.params.get("country") or req.company.country))
        if not row:
            return []
        return [Figure(value=row["per_usd"], unit="ratio",
                       source=SourceRef("currency_pegs", url=row["url"], as_of=d["as_of"], publisher=row["publisher"]),
                       confidence=Confidence.HIGH, retrieved=dt.date.today().isoformat(),
                       note=f"{row['currency']} fixed at {row['per_usd']:g} per US dollar since {row['since']}")]


class DistressSnapshot:
    """Altman's ten-year default probabilities by rating (data/distress.json), with the distress sale fraction."""
    source_ids = ("altman_default_rates",)

    def fetch(self, req) -> list:
        if req.input_key != "default_probability":
            return []
        d = _json("distress.json")
        r = (req.params.get("rating") or "").split("/")[-1].strip().upper()
        if r not in d["ten_year_default"]:
            return []
        how = " (interpolated between BBB and BB)" if r in d["interpolated"] else ""
        return [Figure(value=d["ten_year_default"][r], unit="pct",
                       source=SourceRef("altman_default_rates", url=d["url"], as_of=d["as_of"], publisher=d["publisher"],
                                        page="Table 8.19"),
                       confidence=Confidence.MEDIUM, retrieved=dt.date.today().isoformat(),
                       note=f"ten-year default probability for a {r} rating{how}")]


def default_fetchers(live: bool = True) -> list:
    snaps = [DamodaranSnapshot(), IMFSnapshot(), TreasurySnapshot(), EgyptRules(), PegSnapshot(), DistressSnapshot()]
    return ([TreasuryLive(), DamodaranERPLive(), CBELive(), UAETBondsLive()] if live else []) + snaps
