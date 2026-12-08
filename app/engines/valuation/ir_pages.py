"""Investor-relations results pages of listed companies, read deterministically (no search engine in the loop).

Egyptian issuers (and many others) publish statements and earnings releases as PDF lists on their own "results
center" page. Search engines find those pages only sometimes; the pages themselves are stable. This module holds the
addresses of pages checked live (SEEDS), reads any page's links into dated documents, and says how each period was
dated, so a reviewer can tell a read period from an inferred one:

    docs = parse_links([("3Q2026 Consolidated Financial Statements (IFRS)", "https://.../x.pdf"), ...], today=today)
    docs[0]  -> {"url", "title", "period", "period_how", "kind", "scope", "basis", "lang"}

kind: annual | interim | release ; period is the ISO end date; period_how is "title", "file" or "upload month" (the last
one is an inference: Q1 files go up in May, Q2 in August, Q3 in November, the annual in March).
"""
from __future__ import annotations

import datetime as dt
import re
import urllib.parse

# Verified live on 8 Dec 2026 (page read, document links listed). A page that stops answering is a recorded failure,
# never a reason to guess another address.
SEEDS = {
    "EFID": ["https://ir.edita.com.eg/en/results-center"],
    "ORWE": ["https://orientalweavers.com/en/investors/results"],
    "JUFO": ["https://www.juhayna.com/financial-statements/"],
}
GUESS_PATHS = ("/en/results-center", "/en/investors/results", "/investors/results", "/financial-statements/",
               "/en/investor-relations/financial-results", "/investor-relations/financial-results")

REL = re.compile(r"(?i)earnings[\s_-]*release|press[\s_-]*release|results[\s_-]*(?:release|presentation)|investor[\s_-]*presentation|"
                 r"\bER\b|[-_ ]ER[-_ ]")
FS = re.compile(r"(?i)financial[\s_-]*statements?|\bFS\b|[-_ ]FS[-_ ]|consolidat|standalone|separate|IFRS|\bEAS\b|condensed|interim|audited")
ARABIC = re.compile(r"[؀-ۿ]|(?i:arabic|[-_/]ar[-_.]|[-_]ar\b|-AR-)")
SKIP_HOST = ("egx.com.eg/",)           # the exchange's home page is not a document


def ticker_base(ticker: str) -> str:
    return (ticker or "").split(".")[0].upper()


def seed_urls(ticker: str, website: str = "") -> list:
    """Pages to read for a company: the verified address first, then the usual paths on its own website."""
    out = list(SEEDS.get(ticker_base(ticker), []))
    if website:
        base = website if "://" in website else "https://" + website
        p = urllib.parse.urlparse(base)
        root = f"{p.scheme}://{p.netloc}"
        for g in GUESS_PATHS:
            u = root + g
            if u not in out:
                out.append(u)
    return out


def _upload_period(url: str, today: dt.date) -> str:
    """Files uploaded in /uploads/YYYY/MM/: the latest quarter end at least a month before the upload."""
    m = re.search(r"/(20[12]\d)/(0[1-9]|1[0-2])/", url)
    if not m:
        return ""
    y, mo = int(m.group(1)), int(m.group(2))
    ends = [(y - 1, 12), (y, 3), (y, 6), (y, 9), (y, 12)]
    cand = [c for c in ends if c[0] * 12 + c[1] <= y * 12 + mo - 1]
    if not cand:
        return ""
    yy, mm = max(cand)
    day = dt.date(yy + (mm == 12), mm % 12 + 1, 1) - dt.timedelta(days=1)
    return day.isoformat() if day <= today else ""


def parse_links(pairs: list, today: dt.date | None = None, base: str = "") -> list:
    """(link text, url) pairs from a results page -> dated documents, newest first. Arabic duplicates are dropped when an
    English file exists for the same period and kind; consolidated statements come before standalone ones."""
    from .research_pack import period_end
    today = today or dt.date.today()
    docs, seen = [], set()
    for text, url in pairs:
        url = urllib.parse.urljoin(base, url) if base else url
        text = re.sub(r"\s+", " ", text or "").strip()
        low = urllib.parse.unquote(url).lower()
        if any(h in url for h in SKIP_HOST) and url.rstrip("/").endswith("egx.com.eg"):
            continue
        if not (low.split("?")[0].endswith((".pdf", ".xlsx", ".xls")) or "irfiles" in low or "/uploads/" in low):
            continue
        if url in seen:
            continue
        seen.add(url)
        blob = f"{text} {urllib.parse.unquote(url.rsplit('/', 1)[-1])}"
        pe, how = period_end(text), "title"
        if not pe:
            pe, how = period_end(urllib.parse.unquote(url.rsplit("/", 1)[-1])), "file"
        if not pe:
            pe, how = _upload_period(url, today), "upload month"
        if not pe or pe > today.isoformat():
            continue
        if re.search(r"(?i)transcript|fact[\s_-]*book|webcast|video|governance|board of directors|summary of the board|minutes|invitation", blob):
            continue                                           # real documents, but not statements or earnings material
        kind = "release" if REL.search(blob) and not re.search(r"(?i)financial[\s_-]*statements?", text) else "interim"
        month = pe[5:7]
        q4 = bool(re.search(r"(?i)(?<![A-Za-z0-9])(?:4[-_ ]?Q|Q4|FY|YE|annual|year[- ]end|12M|DEC)", blob))
        if kind != "release" and month == "12" and (q4 or how == "upload month" or not re.search(r"(?i)\b(?:[1-3]Q|Q[1-3]|9M|6M|H1)\b", blob)):
            kind = "annual"
        scope = "standalone" if re.search(r"(?i)standalone|separate|seperate", blob) else "consolidated"
        basis = "IFRS" if re.search(r"(?i)ifrs", blob) else ("EAS" if re.search(r"\bEAS\b", blob) else "")
        lang = "ar" if ARABIC.search(blob) else "en"
        docs.append({"url": url, "title": text or urllib.parse.unquote(url.rsplit("/", 1)[-1]), "period": pe, "period_how": how,
                     "kind": kind, "scope": scope, "basis": basis, "lang": lang})
    keyed: dict = {}
    for d in docs:                                           # one document per (period, kind, scope): English, IFRS first
        k = (d["period"], d["kind"], d["scope"])
        rank = (d["lang"] != "en", d["basis"] != "IFRS", d["period_how"] != "title")
        if k not in keyed or rank < keyed[k][0]:
            keyed[k] = (rank, d)
    out = [v[1] for v in keyed.values()]
    out.sort(key=lambda d: (d["period"], d["scope"] == "consolidated"), reverse=True)
    return out


def latest(docs: list, kind: str, scope: str = "consolidated") -> dict | None:
    c = [d for d in docs if d["kind"] == kind and d["scope"] == scope]
    return max(c, key=lambda d: d["period"]) if c else None


# ----------------------------------------------------------------------------- finding the page for an unseen company
PROFILE = "https://stockanalysis.com/quote/egx/{base}/company/"
IR_WORDS = re.compile(r"(?i)investor|\bIR\b|shareholder|results[\s_-]*cent|financial[\s_-]*(?:information|results|statements|reports?)|"
                      r"quarterly[\s_-]*results|earnings|annual[\s_-]*reports?|financials|المستثمر|النتائج المالية|القوائم")
RESULT_WORDS = re.compile(r"(?i)results|quarterly|financial|statements|earnings|annual|reports?|downloads?|filings")
SECOND_LEVEL = {"com", "co", "org", "net", "gov", "edu"}


def profile_url(ticker: str, exchange: str = "egx") -> str:
    return PROFILE.format(base=ticker_base(ticker)).replace("/egx/", f"/{exchange}/")


def website_from_profile(text: str) -> str:
    """The company's website from a profile page ('Website | [te.eg](https://www.te.eg/)' or 'Website: te.eg')."""
    m = re.search(r"(?i)website[^\n]{0,12}?\|?\s*\[[^\]]*\]\((https?://[^)\s]+)\)", text or "") or \
        re.search(r"(?i)website\W{0,6}(https?://[^\s|)]+|(?:[a-z0-9-]+\.)+[a-z]{2,}[^\s|)]*)", text or "")
    if not m:
        return ""
    u = m.group(1).strip()
    return u if "://" in u else "https://" + u


def registrable(host: str) -> str:
    h = host.lower().removeprefix("www.")
    parts = h.split(".")
    if len(parts) >= 3 and parts[-2] in SECOND_LEVEL:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def candidate_pages(website: str) -> list:
    """Where a company keeps its results, from its website alone: the investor sub-domain (ir.<domain>) and the usual
    paths; the homepage's own links are added by ir_links once it has been read."""
    if not website:
        return []
    p = urllib.parse.urlparse(website if "://" in website else "https://" + website)
    host = p.netloc.lower()
    dom = registrable(host)
    out = [f"https://ir.{dom}/en/", f"https://ir.{dom}/", f"https://{host}/investor-relations/", f"https://{host}/investors/"]
    out += [f"https://{host}{g}" for g in GUESS_PATHS]
    return list(dict.fromkeys(out))


def ir_links(pairs: list, base: str, limit: int = 8, words=None) -> list:
    """Links on a page that lead toward results: by anchor text or address, same site or its ir. sub-domain, no files,
    no fragments, no Arabic duplicates."""
    words = words or IR_WORDS
    dom = registrable(urllib.parse.urlparse(base).netloc)
    out = []
    for text, url in pairs:
        u = urllib.parse.urljoin(base, url).split("#")[0]
        pu = urllib.parse.urlparse(u)
        if not pu.scheme.startswith("http") or registrable(pu.netloc) != dom or u.lower().split("?")[0].endswith((".pdf", ".xlsx", ".jpg", ".png")):
            continue
        blob = f"{text} {urllib.parse.unquote(pu.path)}"
        if ARABIC.search(blob) or "/ar/" in u or not words.search(blob):
            continue
        if u not in out and not re.search(r"(?i)press|news|event|career|contact|login|privacy|terms", pu.path):
            out.append(u)
    return out[:limit]


def label_by_sequence(page_text: str, pairs: list) -> list:
    """Pages that group documents under period headings ('Q3 2026' then 'Earnings Release', 'Fact Book' ...) give the
    links no dates of their own. Walk the page text in order: each link whose text is found next in the text takes the
    latest period heading above it. Returns pairs with the heading prepended to the link text (read from the page)."""
    heads = [(m.start(), m.group(0)) for m in re.finditer(r"(?i)(?<![A-Za-z0-9])(?:Q[1-4][-_ ]?20[12]\d|[1-4]Q[-_ ]?20[12]\d|"
                                                           r"H[12][-_ ]?20[12]\d|FY[-_ ]?20[12]\d|9M[-_ ]?20[12]\d)", page_text or "")]
    out, cur = [], 0
    for text, url in pairs:
        t = re.sub(r"\s+", " ", text or "").strip()
        if not t or not heads:
            out.append((text, url))
            continue
        i = (page_text or "").find(t, cur)
        if i < 0:
            out.append((text, url))
            continue
        cur = i + len(t)
        above = [h for pos, h in heads if pos <= i]
        out.append((f"{above[-1]} {t}" if above and not re.search(r"(?i)20[12]\d", t) else t, url))
    return out
