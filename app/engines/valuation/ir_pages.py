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
        kind = "release" if REL.search(blob) and not re.search(r"(?i)financial[\s_-]*statements?", text) else "interim"
        month = pe[5:7]
        q4 = bool(re.search(r"(?i)(?<![A-Za-z0-9])(?:4[-_ ]?Q|Q4|FY|YE|annual|year[- ]end|12M|DEC)", blob))
        if kind != "release" and month == "12" and (q4 or how == "upload month" or not re.search(r"(?i)\b(?:[1-3]Q|Q[1-3]|9M|6M|H1)\b", blob)):
            kind = "annual"
        scope = "standalone" if re.search(r"(?i)standalone|separate", blob) else "consolidated"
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
