"""Find a listed company's financial statements on the web, primary sources first. Built for Egypt first:

  1. the company's own investor relations site (ir.<company>.com, <company>.com/en/investors, a "results center"),
     whose statements are often PDFs on the company's own storage bucket, linked from that page;
  2. the Egyptian Exchange, which hosts the filed statements under egx.com.eg/downloads/News/ and /downloads/Bulletins/
     (file names are often the company's Arabic name, a language word and the date);
  3. reliable alternates from the source registry (Mubasher, Argaam, Enterprise), for when 1 and 2 are not reachable.
Aggregators (MarketScreener, Investing.com, StockAnalysis ...) are kept only as cross-checks, and blocked sites
(Wikipedia, forums) are dropped. Every step is recorded: what was searched or read, and what came back.

    res = locate("Oriental Weavers", ticker="ORWE", country="EG", year=2025)
    res["filings"][0]          # best candidate: annual, newest, consolidated, English first, issuer or exchange
    path = download(res["filings"][0].url, "reports/")     # the PDF, for dcf_from_scanned to read

Search and page reading go through meshpool_harness.web (the offline guard, blocked domains and public-only fetches
apply); both are injectable for tests.
"""
from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path

from .registry import country_code, load

FS_WORDS = re.compile(r"(?i)financial[\s_-]*statements?|\bFS\b|annual[\s_-]*report|consolidat|separate|standalone|"
                      r"results|القوائم|المالية|مستقلة|مجمعة|نتائج")
ANNUAL = re.compile(r"(?i)annual|year ended|31[\s/-]*(12|dec)|december|\bFY\b|full[\s-]*year|سنوي|31-12")
INTERIM = re.compile(r"(?i)\b(q[1-4]|[1-3]q|9m|6m|h1|h2|interim|quarter|30[\s/_-]*(0?6|0?9|jun\w*|sep\w*)|"
                     r"31[\s/_-]*(0?3|mar\w*))\b|30-9|30-6|31-3|ربع")
PERIOD = re.compile(r"(?i)(?:31[\s/_-]*(?:12|dec\w*)|30[\s/_-]*(?:0?9|sep\w*)|30[\s/_-]*(?:0?6|jun\w*)|"
                    r"31[\s/_-]*(?:0?3|mar\w*)|year[\s_-]+ended[^0-9]{0,30}|\bFY[\s_-]*|[1-4]Q[\s_-]*|Q[1-4][\s_-]*|9M[\s_-]*)"
                    r"[\s,/_-]*(20[1-3]\d)")
PUBDATE = re.compile(r"(?<!\d)(\d{1,2})[-_.](\d{1,2})[-_.](20[1-3]\d)(?!\d)")
PRESENTATION = re.compile(r"(?i)presentation|earnings[\s-]*release|عرض")
ARABIC = re.compile("(?i)[\u0600-\u06FF]|[-_](ar|arabic)\\b")
ENGLISH = re.compile(r"(?i)[-_](en|english)\b|english|انجليز")
AGGREGATORS = ("askborsa.com", "wsj.com", "marketscreener.com", "investing.com", "stockanalysis.com", "zawya.com",
               "simplywall.st", "macrotrends.net", "yahoo.com", "tradingview.com", "gurufocus.com", "marketwatch.com")
EGX_DOWNLOADS = re.compile(r"(?i)^https?://(www\.)?egx\.com\.eg/downloads/")
STORAGE = re.compile(r"(?i)(^|\.)(s3[.-][\w.-]*amazonaws\.com|amazonaws\.com|cloudfront\.net|blob\.core\.windows\.net|"
                     r"storage\.googleapis\.com|digitaloceanspaces\.com)$")
ISSUER_PATH = re.compile(r"(?i)/(investors?|investor-relations|ir|results(-center)?|financial|reports?)(/|$|[-_])")


@dataclass
class Filing:
    url: str
    title: str = ""
    kind: str = "other"          # annual | interim | presentation | other
    year: int | None = None
    language: str = ""           # en | ar | ""
    scope: str = ""              # consolidated | separate | ""
    source_id: str = ""          # registry source: issuer_ir, egx_disclosures, mubasher ...
    tier: int = 3
    found_via: str = ""          # the query or page that led to it

    def rank(self) -> tuple:
        kind = {"annual": 0, "interim": 1, "presentation": 2}.get(self.kind, 3)
        return (self.tier, kind, -(self.year or 0), 0 if self.source_id == "issuer_ir" else 1,
                0 if self.scope == "consolidated" else 1, 0 if self.language == "en" else (1 if self.language == "" else 2))


@dataclass
class Located:
    company: str
    filings: list = field(default_factory=list)       # ranked Filing candidates
    ir_pages: list = field(default_factory=list)      # investor relations pages found
    cross_check: list = field(default_factory=list)   # aggregator pages: corroboration only
    tried: list = field(default_factory=list)         # (step, what, outcome)

    def best(self, kind: str = "annual") -> Filing | None:
        return next((f for f in self.filings if f.kind == kind and f.url.lower().split("?")[0].endswith(".pdf")),
                    self.filings[0] if self.filings else None)


def _tokens(company: str) -> list:
    stop = {"the", "company", "co", "group", "holding", "holdings", "for", "and", "of", "s.a.e", "sae", "plc", "inc",
            "ltd", "corp", "corporation", "egypt", "egyptian", "misr"}
    return [t for t in re.findall(r"[a-z0-9]+", company.lower()) if t not in stop and len(t) > 2]


def _host(url: str) -> str:
    return urllib.parse.urlparse(url).netloc.lower().split(":")[0].removeprefix("www.")


def _mentions(text: str, toks: list, need: int = 1) -> bool:
    low = re.sub(r"[^a-z0-9]+", "", (text or "").lower())
    return sum(1 for t in toks if t in low) >= min(need, len(toks))


def describe(url: str, title: str = "", text: str = "") -> dict:
    """kind, year, language and scope from a link's URL, title and surrounding text."""
    blob = " ".join([urllib.parse.unquote(url), title or "", text or ""])
    period = [int(y) for y in PERIOD.findall(blob)]
    if period:                                         # the period the statements cover: "31 December 2025", "FY2025"
        years = period
    else:
        pub = PUBDATE.findall(urllib.parse.unquote(url))
        # a file name dated in the first four months of a year is usually last year's annual statements
        years = [int(y) - 1 if int(m) <= 4 and not INTERIM.search(blob) else int(y) for d, m, y in pub] or \
            [int(y) for y in re.findall(r"(?<!\d)(20[1-3]\d)(?!\d)", blob)]
    kind = ("presentation" if PRESENTATION.search(blob) else "interim" if INTERIM.search(blob)
            else "annual" if ANNUAL.search(blob) or FS_WORDS.search(blob) else "other")
    lang = "ar" if ARABIC.search(urllib.parse.unquote(url)) and not ENGLISH.search(blob) else (
        "en" if ENGLISH.search(blob) or re.search(r"(?i)financial statements|annual report", blob) else "")
    scope = ("consolidated" if re.search(r"(?i)consolidat|مجمع", blob) else
             "separate" if re.search(r"(?i)separate|standalone|مستقل", blob) else "")
    return {"kind": kind, "year": max(years) if years else None, "language": lang, "scope": scope}


TICKER_COUNTRY = {".CA": "EG", ".SR": "SA", ".AD": "AE", ".DU": "AE", ".KW": "KW", ".QA": "QA"}


def ticker_country(ticker: str) -> str:
    """The country an exchange suffix names (EFID.CA is Egypt), "" when the ticker has no suffix we know. A blank
    country is never read as Egypt (audit M45: Microsoft was searched on the Egyptian exchange)."""
    t = str(ticker or "").upper()
    return next((c for suf, c in TICKER_COUNTRY.items() if t.endswith(suf)), "")


def locate(company: str, ticker: str = "", country: str = "", year: int | None = None, arabic_name: str = "",
           website: str = "", search=None, fetch=None, max_pages: int = 3) -> Located:
    """Ranked statement candidates for the company. search(query, n) -> [{url, title, description}] and
    fetch(url) -> {url, text, links: [(text, url)] or [{url, text}]} default to meshpool_harness.web."""
    if search is None or fetch is None:
        from meshpool_harness import web as W
        search = search or (lambda q, n=8: W.search(q, n))
        fetch = fetch or W.fetch
    reg = load()
    toks = _tokens(company) or _tokens(ticker)
    out = Located(company)
    seen: set = set()
    cc = country_code(country) or ticker_country(ticker)

    def add(url, title, via, source_id, tier, text=""):
        u = url.split("#")[0]
        if u in seen:
            return
        v = reg.classify(u)
        if v.status == "blocked":
            out.tried.append(("drop", u, "blocked source"))
            return
        if v.status == "cross_check" or any(_host(u).endswith(a) for a in AGGREGATORS):
            out.cross_check.append(u)
            seen.add(u)
            return
        seen.add(u)
        out.filings.append(Filing(url=u, title=title, source_id=source_id, tier=tier, found_via=via,
                                  **describe(u, title, text)))

    def run(q, n=8):
        try:
            rows = search(q, n) or []
        except Exception as e:  # noqa: BLE001 - a failed search is recorded and the next step runs
            out.tried.append(("search", q, f"failed: {str(e)[:120]}"))
            return []
        out.tried.append(("search", q, f"{len(rows)} results"))
        return rows

    # 1. the company's own investor relations pages
    ir_candidates = []
    if website:
        ir_candidates.append(website if "://" in website else "https://" + website)
    for q in (f'"{company}" investor relations', f"{company} results center financial statements"):
        for r in run(q):
            u = r.get("url") or ""
            h = _host(u)
            if not u or reg.classify(u).status == "blocked":
                continue
            if reg.classify(u).status == "cross_check" or any(h.endswith(a) for a in AGGREGATORS):
                if u not in out.cross_check:
                    out.cross_check.append(u)          # an aggregator page: kept to corroborate, never as the filing
                continue
            if (h.startswith("ir.") or ISSUER_PATH.search(urllib.parse.urlparse(u).path)) and _mentions(h, toks):
                ir_candidates.append(u)
            elif u.lower().split("?")[0].endswith(".pdf") and _mentions(h + " " + r.get("title", ""), toks) \
                    and not EGX_DOWNLOADS.match(u):
                add(u, r.get("title", ""), q, "issuer_ir", 1, r.get("description", ""))
    for page in list(dict.fromkeys(ir_candidates))[:max_pages]:
        try:
            doc = fetch(page)
        except Exception as e:  # noqa: BLE001
            out.tried.append(("read", page, f"failed: {str(e)[:120]}"))
            continue
        out.ir_pages.append(page)
        links = doc.get("links") or []
        n0 = len(out.filings)
        for ln in links:
            if isinstance(ln, dict):
                u, t = ln.get("url"), ln.get("text", "")
            elif isinstance(ln, (tuple, list)) and len(ln) == 2:      # meshpool_harness.web gives (text, url)
                t, u = ln
            else:
                u, t = str(ln), ""
            if not u:
                continue
            u = urllib.parse.urljoin(page, u)
            blob = urllib.parse.unquote(u) + " " + t
            if not ((u.lower().split("?")[0].endswith(".pdf") or "/documents/" in u)
                    and (FS_WORDS.search(blob) or PRESENTATION.search(blob))):   # presentations carry the guidance
                continue
            h = _host(u)
            if EGX_DOWNLOADS.match(u):                 # the exchange's copy, linked from the company's page
                add(u, t, page, "egx_disclosures", 1)
            elif h == _host(page) or _mentions(h, toks) or STORAGE.search(h):
                add(u, t, page, "issuer_ir", 1)         # the company's own site or its own file storage
            else:
                out.tried.append(("skip", u, "linked from the investor page but not the company's or the exchange's"))
        out.tried.append(("read", page, f"{len(out.filings) - n0} statement links"))
    # 2. the exchange's filed copies
    if cc == "EG":
        qs = [f"site:egx.com.eg/downloads {company} financial statements" + (f" {year}" if year else "")]
        if arabic_name:
            qs.append(f"site:egx.com.eg/downloads {arabic_name} القوائم المالية")
        for q in qs:
            for r in run(q):
                u = r.get("url") or ""
                if EGX_DOWNLOADS.match(u) and (_mentions(r.get("title", "") + " " + r.get("description", "") + " "
                                                         + urllib.parse.unquote(u), toks)
                                               or (arabic_name and arabic_name in urllib.parse.unquote(u))):
                    add(u, r.get("title", ""), q, "egx_disclosures", 1, r.get("description", ""))
    # 3. reliable alternates from the registry, for when the primary sources cannot be read
    prim, alt = reg.order("historical_financials", cc)
    if cc not in ("EG", "SA", "AE", "KW", "QA"):      # the regional aggregators are for their own exchanges (audit M45)
        alt = tuple(a for a in alt if a not in ("mubasher", "argaam", "enterprise_egypt"))
    for sid in alt:
        doms = reg.source(sid).domains
        if not doms:
            continue
        for r in run(f"site:{doms[-1]} {company} {ticker} financial statements".strip(), 5):
            u = r.get("url") or ""
            if any(_host(u).endswith(d) for d in doms) and _mentions(r.get("title", "") + " " + u, toks):
                add(u, r.get("title", ""), f"site:{doms[-1]}", sid, reg.source(sid).tier, r.get("description", ""))
    if year:
        for f in out.filings:
            if f.year and f.year > year:
                f.tier += 1                           # a later period than asked for ranks behind the asked one
    out.filings.sort(key=Filing.rank)
    return out


def download(url: str, dest_dir: str | Path, name: str | None = None) -> Path:
    """Save a public filing (PDF) into dest_dir through the offline guard and the public-only fetcher."""
    from meshpool_harness import offline as _OFF
    from meshpool_harness import web as W
    _OFF.require()
    W.check_domain(url)
    limit = 80_000_000                                 # annual reports with photographs run to tens of megabytes
    st, hdr, body, final = W._get(url, timeout=120, limit=limit, public_only=True)
    if st >= 400:
        raise RuntimeError(f"HTTP {st} from {url}")
    if len(body) >= limit:
        raise RuntimeError(f"{url} is larger than {limit // 1_000_000} MB; not saved, a cut file cannot be read")
    want = int(hdr.get("content-length") or 0)
    if want and len(body) < want:
        raise RuntimeError(f"{url} arrived incomplete ({len(body)} of {want} bytes)")
    if body[:5] != b"%PDF-":
        raise RuntimeError(f"{url} is not a PDF")
    d = Path(dest_dir)
    d.mkdir(parents=True, exist_ok=True)
    fn = name or re.sub(r"[^\w.-]+", "_", urllib.parse.unquote(Path(urllib.parse.urlparse(final).path).name))[-120:]
    p = d / (fn if fn.lower().endswith(".pdf") else fn + ".pdf")
    i = 2
    while p.exists():                                  # never replace a file that is already there
        if _same_bytes(p, body):                       # the same filing again: the copy already there, not "name (2)"
            return p
        p = d / f"{Path(fn).stem} ({i}).pdf"
        i += 1
    p.write_bytes(body)
    return p


def _same_bytes(p: Path, body: bytes) -> bool:
    try:
        return p.stat().st_size == len(body) and p.read_bytes() == body
    except OSError:
        return False
