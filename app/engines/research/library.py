"""Research library: collect sources, keep them as passages with stable ids, rank them, extract numbers, and export
what was found to reports, decks and models with passage-level citations.

    from engines.research import library as R
    c = R.Corpus(".")                                   # sources.json in the working folder (loaded if present)
    c.search_and_read(["nvidia data center revenue fy2026", "hyperscaler capex 2026 guidance"], per_query=6)
    c.add_url("https://www.sec.gov/..."); c.add_file("cim.pdf"); c.add_text("Call notes", text, publisher="Client")
    print(c.overview())                                 # id, tier, publisher, date, title, passages, duplicates
    for p in c.find("data center revenue growth", k=8): print(p.cite, p.source.label, p.text[:300])
    for n in c.numbers("data center revenue", k=20): print(n)    # values with unit, scale and passage id
    c.save()
    R.finalize("report.md", c)                          # appends the Sources list, writes report.docx

Citations in a report are passage ids in square brackets: [S3.p12] or [S3.p12; S7.p2]. Every number must appear in
a cited passage (scale-aware: "$4.2bn" matches "$4,200 million"), or be a calculation written as
[calc: 4.2/3.1-1] whose inputs appear in the cited passages. Quotes must be verbatim. verify.check() enforces it.

Authority tiers (1 is best): 1 primary (filings, regulators, statistics agencies, central banks, issuer releases
and investor-relations pages), 2 reputable secondary (wire services and financial press, rating agencies, academic
and major research institutions), 3 other (trade press, consultancies' blogs, encyclopaedias, company blogs),
4 low (forums, user-generated content, content farms). Duplicates (syndicated copies) are marked and not counted as
independent confirmation.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import threading
import time
import urllib.parse
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, as_completed, wait
from concurrent.futures import TimeoutError as FutureTimeout   # a separate class before Python 3.11
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


STORE = "sources.json"
PASSAGE_CHARS = (300, 900)                 # merge paragraphs to at least / split above (characters)

def _hosts(*names: str) -> str:
    """Host regex matching whole domain labels: _hosts("ft.com") matches ft.com and www.ft.com, not microsoft.com."""
    return r"(^|\.)(" + "|".join(re.escape(n) for n in names) + r")$"


TIER_RULES: list[tuple[int, str, str]] = [  # (tier, kind, host regex), first match wins; hosts are www-stripped
    (1, "filing", _hosts("sec.gov", "companieshouse.gov.uk", "esma.europa.eu", "disclosure.edinet-fsa.go.jp",
                         "filings.xbrl.org")),
    (1, "regulator / statistics", r"\.gov(\.[a-z]{2})?$|\.gouv\.fr$|\.gob\.[a-z]{2}$|\.go\.jp$|" + _hosts(
        "europa.eu", "federalreserve.gov", "bankofengland.co.uk", "bis.org", "imf.org", "worldbank.org", "oecd.org",
        "un.org", "iea.org", "fred.stlouisfed.org", "stlouisfed.org", "ons.gov.uk", "ecb.europa.eu")),
    (1, "issuer release", _hosts("prnewswire.com", "businesswire.com", "globenewswire.com") +
        r"|^(ir|investors?|investor-relations|newsroom)\.[^.]+\."),     # ir.<company>.<tld>, not investors.com
    (2, "financial press / wire", _hosts(
        "reuters.com", "bloomberg.com", "ft.com", "wsj.com", "economist.com", "nytimes.com", "apnews.com",
        "cnbc.com", "barrons.com", "nikkei.com", "asia.nikkei.com", "handelsblatt.com", "lesechos.fr",
        "theinformation.com", "axios.com", "marketwatch.com", "fortune.com", "forbes.com")),
    (2, "rating agency / data", _hosts("spglobal.com", "moodys.com", "fitchratings.com", "morningstar.com",
                                       "msci.com", "factset.com", "pitchbook.com", "gartner.com", "idc.com")),
    (2, "bank / broker research", _hosts(
        "goldmansachs.com", "gs.com", "morganstanley.com", "jpmorgan.com", "jpmorganchase.com", "ubs.com",
        "bofa.com", "bankofamerica.com", "ml.com", "citi.com", "citigroup.com", "db.com", "barclays.com",
        "barclays.co.uk", "credit-suisse.com", "jefferies.com", "lazard.com", "evercore.com", "bernstein.com",
        "alliancebernstein.com", "rbccm.com", "bmo.com", "hsbc.com", "nomura.com", "macquarie.com",
        "wellsfargo.com", "piper.com", "pipersandler.com", "williamblair.com", "cowen.com", "td.com",
        "kbw.com", "raymondjames.com", "stifel.com", "baird.com", "berenberg.com", "kepler-cheuvreux.com",
        "bnpparibas.com", "socgen.com", "natixis.com", "mizuhogroup.com", "daiwa.co.jp", "cicc.com")),
    (2, "academic / research institution", r"\.edu$|\.ac\.[a-z]{2}$|" + _hosts(
        "nber.org", "ssrn.com", "arxiv.org", "nature.com", "sciencedirect.com", "jstor.org", "mckinsey.com",
        "bcg.com", "bain.com")),
    (4, "user-generated / forum", _hosts(
        "reddit.com", "quora.com", "medium.com", "tumblr.com", "stackexchange.com", "wallstreetoasis.com",
        "fool.com", "investorplace.com", "benzinga.com", "tipranks.com", "wordpress.com", "blogspot.com",
        "substack.com")),
    (3, "encyclopaedia / explainer", _hosts("wikipedia.org", "investopedia.com", "britannica.com",
                                            "corporatefinanceinstitute.com", "statista.com", "seekingalpha.com")),
]
ISSUER_PATH = re.compile(r"/(investor|investors|investor-relations|ir|annualreport|annual-report|earnings)(/|$|[-_])",
                         re.I)
# Market-data sites, aggregators and blogs whose URLs carry /earnings-..., /investors/... pages about OTHER companies:
# the issuer-path rule above only counts on a company's own domain.
NOT_ISSUER = _hosts(
    "nasdaq.com", "nyse.com", "marketbeat.com", "investing.com", "yahoo.com", "zacks.com", "marketscreener.com",
    "stocktitan.net", "streetinsider.com", "gurufocus.com", "macrotrends.net", "stockanalysis.com", "finviz.com",
    "simplywall.st", "earningswhispers.com", "wallstreethorizon.com", "thestreet.com", "insidermonkey.com",
    "advfn.com", "investorshub.com", "msn.com", "google.com", "tradingview.com", "alphaspread.com",
    "companiesmarketcap.com", "investors.com", "kiplinger.com", "quiverquant.com", "fintel.io", "barchart.com",
    "cnn.com", "businessinsider.com", "linkedin.com", "x.com", "twitter.com", "youtube.com", "facebook.com")
JUNK = re.compile(r"request (has been|was) blocked|access denied|are you a robot|verify you are (a )?human|"
                  r"enable javascript|captcha|sign in or create|403 forbidden|404 not found|page not found|"
                  r"subscribe to (continue|read)|this content is for subscribers", re.I)
TIER_WEIGHT = {1: 1.35, 2: 1.2, 3: 1.0, 4: 0.6}


def classify(url: str | None, publisher: str | None = None) -> tuple[int, str]:
    """(tier, kind) for a URL. Unknown hosts are tier 3. A user's own file is tier 1 (it is the primary document)."""
    if not url:
        return (1, "provided document") if publisher else (3, "unknown")
    p = urllib.parse.urlparse(url if "://" in url else "https://" + url)
    host = p.netloc.lower().split("@")[-1].split(":")[0].removeprefix("www.")
    for tier, kind, rx in TIER_RULES:
        if re.search(rx, host):
            return tier, kind
    if ISSUER_PATH.search(p.path) and not re.search(NOT_ISSUER, host):   # a company's own investor-relations pages
        return 1, "issuer release"
    return 3, "other"


@dataclass
class Source:
    id: str
    title: str
    url: str | None = None
    publisher: str | None = None
    date: str | None = None                 # published / as-of date, ISO where known
    retrieved: str | None = None
    tier: int = 3
    kind: str = "other"
    sha: str = ""
    duplicate_of: str | None = None
    n_passages: int = 0
    note: str | None = None
    path: str | None = None                 # the file it was read from
    unread: list[str] = field(default_factory=list)      # parts of the file that were not read, each with the reason

    @property
    def label(self) -> str:
        bits = [self.publisher or (urllib.parse.urlparse(self.url).netloc.removeprefix("www.") if self.url else None),
                self.title, self.date[:10] if self.date else None]
        return ", ".join(b for b in bits if b)

    def citation(self) -> str:
        """Bibliography line: [S3] Publisher, "Title", date. URL. Retrieved date. Tier."""
        s = f"[{self.id}] {self.publisher + ', ' if self.publisher else ''}\"{self.title}\""
        s += f", {self.date[:10]}" if self.date else ", undated"
        s += f". {self.url}" if self.url else ""
        s += f". Retrieved {self.retrieved[:10]}" if self.retrieved else ""
        s += f". Tier {self.tier} ({self.kind})"
        return s + (f"; duplicate of {self.duplicate_of}" if self.duplicate_of else "") + "."


@dataclass
class Passage:
    id: str                                 # "S3.p12"
    source_id: str
    text: str
    page: int | None = None
    section: str | None = None

    source: Source | None = field(default=None, repr=False, compare=False)
    score: float = field(default=0.0, repr=False, compare=False)

    @property
    def cite(self) -> str:
        return f"[{self.id}]"

    def to_json(self) -> dict:
        return {"id": self.id, "source_id": self.source_id, "text": self.text, "page": self.page,
                "section": self.section}


# ------------------------------------------------------------------------------------------------ text handling
_WORD = re.compile(r"[^\W_]+", re.U)
STOP = set("a an the and or of to in on for by with at from as is are was were be been it its this that these those "
           "into than then over under per vs via not no but if so such can may will would should could has have had "
           "do does did what which who whom how why when where".split())


def tokens(s: str) -> list[str]:
    return [w for w in (m.group(0).lower() for m in _WORD.finditer(s)) if w not in STOP and len(w) > 1]


def split_passages(text: str) -> list[tuple[str, int | None, str | None]]:
    """Paragraphs merged to 300-900 characters, keeping the page number (docread's '## Page N' markers) and the
    nearest heading. Returns [(text, page, section)]."""
    out: list[tuple[str, int | None, str | None]] = []
    page, sect, buf = None, None, ""

    def flush():
        nonlocal buf
        t = re.sub(r"[ \t]+", " ", buf).strip()
        while len(t) > PASSAGE_CHARS[1]:
            lo, hi = PASSAGE_CHARS[0], PASSAGE_CHARS[1]
            cut = t.rfind("\n|", lo, hi)            # between two rows of a table, never in one
            if cut <= 0 and (cut := t.rfind(". ", lo, hi)) > 0:
                cut += 1
            if cut <= 0:                            # no sentence end: cut on a line break or space, never mid-word
                cut = max(t.rfind("\n", lo, hi), t.rfind(" ", lo, hi))
            if cut <= 0:
                cut = hi
            out.append((t[:cut].strip(), page, sect))
            t = t[cut:].strip()
        if t:
            out.append((t, page, sect))
        buf = ""
    # docread writes "## Page N" with the page's text on the next line: make each marker its own paragraph
    text = re.sub(r"(?im)^(#+\s*Page\s+\d+\b[^\n]*)$", r"\n\n\1\n\n", text or "")
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if not para:
            continue
        m = re.match(r"^#+\s*Page\s+(\d+)\b[^\n]*$", para, re.I)
        if m:
            flush()
            page = int(m.group(1))
            continue
        head, _, rest = para.partition("\n")        # the lines under a heading are text: a short slide was read as its own title
        if re.match(r"^#{1,6}\s", head) and len(head) < 160:
            flush()
            sect = head.lstrip("#").strip()
            para = f"{sect}\n{rest}".strip()
        buf = (buf + "\n" + para) if buf else para
        if len(buf) >= PASSAGE_CHARS[0]:
            flush()
    flush()
    return out


def _shingles(text: str, k: int = 8) -> set[int]:
    w = tokens(text)[:6000]
    return {hash(" ".join(w[i:i + k])) for i in range(max(0, len(w) - k + 1))}


# ------------------------------------------------------------------------------------------------ numbers
SCALE = {"thousand": 1e3, "k": 1e3, "million": 1e6, "mn": 1e6, "mm": 1e6, "m": 1e6, "billion": 1e9, "bn": 1e9,
         "b": 1e9, "trillion": 1e12, "tn": 1e12, "t": 1e12}
CURRENCY = {"$": "USD", "us$": "USD", "usd": "USD", "€": "EUR", "eur": "EUR", "£": "GBP", "gbp": "GBP",
            "¥": "JPY", "jpy": "JPY", "chf": "CHF", "a$": "AUD", "c$": "CAD"}
NUM_RE = re.compile(
    r"(?P<cur>US\$|A\$|C\$|[$€£¥]|\b(?:USD|EUR|GBP|JPY|CHF)\s?)?"
    r"(?P<num>(?<![\w.])-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|(?<![\w.])-?\d+(?:\.\d+)?)"
    r"(?:\s?(?P<scale>thousand|million|billion|trillion|mn|mm|bn|tn|[kmbt])\b)?"
    r"\s?(?P<unit>%|percent\b|per cent\b|bps\b|basis points\b|x\b|times\b|pp\b|percentage points\b)?",
    re.I)
_PCT_FIRST = re.compile(r"(٪)([٠-٩۰-۹](?:[٠-٩۰-۹٬٫]*[٠-٩۰-۹])?)(?!\s?٪)")          # ٪٧٫٥ is ٧٫٥٪


@dataclass
class Number:
    value: float                            # in base units (USD, %, x...) after scale
    raw: str
    unit: str                               # "USD", "%", "x", "bps", "" ...
    decimals: int                           # digits after the decimal point as written (for rounding tolerance)
    scale: float
    passage_id: str | None = None
    context: str = ""

    def __str__(self):
        return f"{self.raw!r} = {self.value:g} {self.unit} ({self.passage_id}): {self.context}"


def parse_numbers(text: str, passage_id: str | None = None, keep_years: bool = False) -> list[Number]:
    """Numbers with currency, scale and unit. Plain years (1900-2100 without a unit) are skipped unless keep_years."""
    out, text = [], text or ""
    from meshpool_harness.numnorm import digits
    plain = digits(_PCT_FIRST.sub(r"\2\1", text)).replace("٪", "%")        # one character for one: a place in it is the same place in the text
    for m in NUM_RE.finditer(plain):
        num = m.group("num")
        cur = (m.group("cur") or "").strip().lower()
        sc = (m.group("scale") or "").lower()
        unit = (m.group("unit") or "").lower()
        try:
            v = float(num.replace(",", ""))
        except ValueError:
            continue
        # single-letter scales only count after a currency (avoids "5 m" distance, "3 t" weights)
        if sc in ("k", "m", "b", "t") and not cur:
            sc = ""
        if not keep_years and not cur and not sc and not unit and "," not in num and "." not in num \
                and 1900 <= v <= 2100:
            continue
        mult = SCALE.get(sc, 1.0)
        u = CURRENCY.get(cur, "")
        if unit in ("%", "percent", "per cent"):
            u = "%"
        elif unit in ("pp", "percentage points"):
            u = "pp"
        elif unit in ("bps", "basis points"):
            u = "bps"
        elif unit in ("x", "times"):
            u = "x"
        dec = len(num.split(".")[1]) if "." in num else 0
        s, e = max(0, m.start() - 70), min(len(text), m.end() + 70)
        raw = text[m.start():m.end()].strip()
        out.append(Number(v * mult, raw, u, dec, mult, passage_id, text[s:e].replace("\n", " ")))
    return out


def same_number(a: Number, b: Number, rel: float = 0.006) -> bool:
    """a (as written in a report) matches b (in a source): equal units (a bare number matches any unit) and equal
    within rounding of a's written precision or 0.6%."""
    if a.unit and b.unit and a.unit != b.unit and not ({a.unit, b.unit} <= {"pp", "%"}):
        return False
    if b.value == a.value:
        return True
    tol = max(abs(b.value) * rel, 0.5 * 10 ** (-a.decimals) * a.scale)
    return abs(a.value - b.value) <= tol


# ------------------------------------------------------------------------------------------------ the corpus
_SEARCH_SLOTS = threading.Semaphore(3)
_LIMITED = re.compile(r"(?i)rate limit|resting|too many|busy|limiting this computer|try again in a minute")


QUIET_S = 8.0          # seconds without a page after which the slow rest is left, once most have been read
QUIET_SHARE = 2 / 3


def _until_quiet(futs: dict, deadline: float | None):
    """The page reads as they finish, until the deadline (TimeoutError), or until two thirds are in and nothing came for
    QUIET_S: one slow site held every deck's research to the last second of its time (0.0.52)."""
    if deadline is None:
        yield from as_completed(futs)
        return
    left, done_n = set(futs), 0
    while left:
        room = deadline - time.time()
        most = done_n >= QUIET_SHARE * len(futs)
        done, left = wait(left, timeout=max(0.0, min(room, QUIET_S) if most else room), return_when=FIRST_COMPLETED)
        if not done:
            raise FutureTimeout()
        done_n += len(done)
        yield from done


class Corpus:
    """Sources and passages for one research task, persisted as sources.json in the working folder."""

    def __init__(self, folder: str = ".", search_fn=None, fetch_fn=None, now: str | None = None):
        self.folder = Path(folder)
        self.path = self.folder / STORE
        self.qcount, self.qbudget = 0, int(os.environ.get("MH_RESEARCH_QUERY_BUDGET", "0") or 0)   # searches sent (cache hits are free); 0 = no cap
        self._lock = threading.RLock()                         # questions are read in parallel: one writer at a time
        self.sources: dict[str, Source] = {}
        self.passages: dict[str, Passage] = {}
        self.queries: list[str] = []
        self.failures: list[dict] = []
        self.deadline: float | None = None      # wall clock (time.time()) after which no search or read is waited for
        self._search, self._fetch = search_fn, fetch_fn
        self.now = now or time.strftime("%Y-%m-%d")
        self._sh: dict[str, set[int]] = {}
        self.load_error: str | None = None
        if self.path.exists():
            self.load()

    # ---- persistence
    def load(self):
        from meshpool_harness import fsio
        self.load_error = None
        try:
            d = fsio.read_json(self.path, {})
            if not isinstance(d, dict):
                raise ValueError("not a JSON object")
        except (fsio.CorruptFile, ValueError) as e:
            cause = getattr(e, "cause", e)
            if isinstance(cause, OSError):     # locked or unreadable for now (Windows sharing violation): the file
                raise                          # may be fine, so it is never moved aside
            # A damaged file (older version, killed save): keep it for inspection, start empty, say why.
            moved = fsio.quarantine(self.path)
            self.load_error = f"{self.path} was damaged ({cause}); moved to {moved or 'nowhere (could not move it)'}"
            d = {}
        self.sources = {s["id"]: Source(**s) for s in d.get("sources", [])}
        self.passages = {}
        for p in d.get("passages", []):
            pp = Passage(**p)
            pp.source = self.sources.get(pp.source_id)
            self.passages[pp.id] = pp
        self.queries = d.get("queries", [])
        self.failures = d.get("failures", [])
        for sid in self.sources:
            self._sh[sid] = _shingles(" ".join(p.text for p in self.passages.values() if p.source_id == sid))
        self._index = None

    def save(self) -> str:
        self.folder.mkdir(parents=True, exist_ok=True)
        from meshpool_harness import fsio
        fsio.atomic_write_text(self.path, json.dumps({
            "created": self.now, "queries": self.queries, "failures": self.failures[-50:],
            "sources": [asdict(s) for s in self.sources.values()],
            "passages": [p.to_json() for p in self.passages.values()]}, indent=1))
        return str(self.path)

    # ---- adding sources
    def _next_id(self) -> str:
        return f"S{len(self.sources) + 1}"

    def add_text(self, *a, **k) -> Source | None:
        with self._lock:
            return self._add_text(*a, **k)

    def _add_text(self, title: str, text: str, url: str | None = None, publisher: str | None = None,
                  date: str | None = None, tier: int | None = None, kind: str | None = None,
                  note: str | None = None, path: str | None = None, unread: list | None = None, own: bool = False) -> Source | None:
        """Add a document's text. Returns the Source (an existing one if the same URL or identical text was added; own=True: only when it is the
        same file)."""
        text = (text or "").strip()
        if len(text) < 80 and not (own and text):              # a short file of the person is a file all the same
            self.failures.append({"what": url or title, "why": "too little text"})
            return None
        if len(text) < 3000 and (JUNK.search(title or "") or JUNK.search(text[:1500])):
            self.failures.append({"what": url or title, "why": "blocked, login or error page, not content"})
            return None
        sha = hashlib.sha256(re.sub(r"\s+", " ", text).encode()).hexdigest()[:16]
        for s in self.sources.values():
            if (url and s.url == url) or s.sha == sha and (not own or s.path == path):
                return s
        t, k = classify(url, publisher)
        sid = self._next_id()
        src = Source(sid, (title or url or sid).strip()[:200], url, publisher, (date or None), self.now,
                     tier if tier is not None else t, kind or k, sha, note=note, path=path, unread=list(unread or []))
        sh = _shingles(text)
        for oid, osh in self._sh.items():                       # syndicated copies are not independent
            if sh and osh and len(sh & osh) / max(1, min(len(sh), len(osh))) > 0.6 \
                    and min(len(sh), len(osh)) / max(len(sh), len(osh)) >= 0.5:   # a copy is about the same length: a
                # long earnings release sharing a short notice's boilerplate is a different document, not its copy
                src.duplicate_of = self.sources[oid].duplicate_of or oid
                break
        self._sh[sid] = sh
        parts = split_passages(text)
        for i, (pt, page, sect) in enumerate(parts, start=1):
            pid = f"{sid}.p{i}"
            self.passages[pid] = Passage(pid, sid, pt, page, sect, src)
        src.n_passages = len(parts)
        self.sources[sid] = src
        self._index = None
        return src

    def add_url(self, url: str, publisher: str | None = None) -> Source | None:
        fetch = self._fetch or _web().fetch
        try:
            page = fetch(url)
        except Exception as e:                                   # noqa: BLE001 - a dead source is recorded, not fatal
            self.failures.append({"what": url, "why": str(e)[:700]})
            return None
        return self.add_text(page.get("title") or url, page.get("text") or "", page.get("url") or url,
                             publisher or _publisher(page.get("url") or url), page.get("date"))

    def add_file(self, path: str, title: str | None = None, publisher: str | None = None,
                 date: str | None = None, whole: bool = False, own: bool = False) -> Source | None:
        """A provided document (PDF, Word, Excel, PowerPoint, text). Pages are kept for PDF citations. whole=True reads it to its end, and
        Source.unread names what could not be read. own=True: a source of its own, though another file has the same text."""
        from meshpool_harness import docread
        p, unread = Path(path), []
        try:
            text = _whole(p, unread) if whole else docread.extract(str(p))
            if isinstance(text, docread.Unread):                 # a sentence about the file, not its text
                raise ValueError(str(text))
        except Exception as e:                                   # noqa: BLE001
            self.failures.append({"what": str(p), "why": str(e)[:700]})
            return None
        return self.add_text(title or p.name, text, None, publisher or "Provided document", date, tier=1,
                             kind="provided document", path=str(p.resolve()), unread=unread, own=own)

    def search(self, query: str, n: int = 8, recency: str = "", site: str = "") -> list[dict]:
        search = self._search or _web().search
        self.queries.append(query + (f" site:{site}" if site else ""))
        from engines.research import cache as _C
        hit = None if self._search else _C.get("search", f"{query}|{site}|{recency}", _C.SEARCH_TTL)
        if hit:
            return hit
        if self.qbudget and self.qcount >= self.qbudget and not self._search:
            self.failures.append({"what": f"search: {query}", "why": f"search budget of {self.qbudget} used: read known pages instead"})
            return []
        with self._lock:
            self.qcount += 1
        err = None
        for attempt in range(3):                                 # every free engine "resting": wait for the cool-down, then ask again
            try:
                with _SEARCH_SLOTS:                              # a few searches at a time: dozens at once get all engines limited
                    got = search(query, n, recency, "", site)
                if got and not self._search:
                    _C.put("search", f"{query}|{site}|{recency}", got)
                return got
            except Exception as e:                               # noqa: BLE001
                err = e
                if attempt < 2 and _LIMITED.search(str(e)) and not self._search:
                    # 0.0.36 gate: every engine was resting (five minutes or more), and each question still slept 12 s
                    # and 24 s before failing: 36 s a question, about 110 s of a deck's research. Wait only when an
                    # engine is free again within that time; else the question goes on with filings and known pages.
                    pause = 12 * (attempt + 1)
                    try:
                        back = _web().soonest_free() - time.time()
                    except Exception:  # noqa: BLE001 - unknown: the old wait
                        back = pause
                    if back > pause or (self.deadline is not None and time.time() + max(back, 0) >= self.deadline):
                        break
                    time.sleep(max(0.5, back))
                    continue
                break
        self.failures.append({"what": f"search: {query}", "why": str(err)[:700]})
        return []

    def search_and_read(self, queries: list[str], per_query: int = 6, recency: str = "", site: str = "",
                        max_new: int = 30, workers: int = 6) -> list[Source]:
        """Run the queries, open the top results (best first, interleaved across queries, skipping social sites and
        already-read URLs) in parallel, and add them. Returns the new sources."""
        if self._late():
            return []
        rows = self._parallel([lambda q=q: self.search(q, per_query, recency, site) for q in queries],
                              max(1, min(len(queries), workers)))
        return self._read_rows([r or [] for r in rows], max_new, workers)

    def _late(self) -> bool:
        return self.deadline is not None and time.time() >= self.deadline

    def _parallel(self, jobs: list, workers: int) -> list:
        """Run the jobs in parallel and return their results in order; a job not done by the deadline (or failed) is
        None, and the call returns at the deadline instead of waiting for it (a one-slide dossier ran 275 s against a
        120 s budget because every search and read was waited for)."""
        out: list = [None] * len(jobs)
        ex = ThreadPoolExecutor(max(1, workers))
        try:
            futs = {ex.submit(j): i for i, j in enumerate(jobs)}
            left = None if self.deadline is None else max(0.0, self.deadline - time.time())
            try:
                for f in as_completed(futs, timeout=left):
                    try:
                        out[futs[f]] = f.result()
                    except Exception as e:                          # noqa: BLE001
                        self.failures.append({"what": "parallel job", "why": str(e)[:300]})
            except (TimeoutError, FutureTimeout):
                self.failures.append({"what": "research", "why": "time budget used: slower searches and pages skipped"})
        finally:
            ex.shutdown(wait=self.deadline is None, cancel_futures=True)
        return out

    def _read_rows(self, rows: list[list[dict]], max_new: int = 30, workers: int = 6) -> list[Source]:
        with self._lock:
            seen = {s.url for s in list(self.sources.values()) if s.url}
        order, keys = [], set()
        for i in range(max((len(r) for r in rows), default=0)):
            for r in rows:
                if i < len(r):
                    u = r[i].get("url")
                    k = _norm(u) if u else None
                    if not u or k in keys or u in seen or any(h in u for h in _skip_hosts()):
                        continue
                    keys.add(k)
                    order.append(r[i])
        order.sort(key=lambda r: -_primary_score(r.get("url") or ""))      # agencies, filings and papers first (stable)
        spare, order = order[max_new:], order[:max_new]
        new = []
        fetch = self._fetch or _cached_fetch
        got = {}
        todo = list(order)
        for _wave in range(3):                                   # a refused page (403) is replaced by the next result
            if not todo or self._late():
                break
            failed = 0
            ex = ThreadPoolExecutor(max(1, workers))
            try:
                futs = {ex.submit(fetch, r["url"]): r for r in todo}
                try:
                    for f in _until_quiet(futs, self.deadline):
                        r = futs[f]
                        try:
                            got[r["url"]] = f.result()
                        except Exception as e:                   # noqa: BLE001
                            failed += 1
                            self.failures.append({"what": r["url"], "why": str(e)[:700]})
                except (TimeoutError, FutureTimeout):            # the budget is spent, or the rest is slow: what was read is kept
                    self.failures.append({"what": "pages", "why": "time budget used: slower pages skipped"})
                    break
            finally:
                ex.shutdown(wait=self.deadline is None, cancel_futures=True)
            todo, spare = spare[:failed], spare[failed:]
            order += todo
        follow: list[dict] = []
        for r in order:                                          # Wikipedia is a pointer: its cited primary references are read
            pg = got.get(r["url"])
            if pg and re.search(r"wikipedia\.org", r["url"]):
                refs = [u for _t, u in (pg.get("links") or []) if re.match(r"https?://", str(u)) and _primary_score(str(u)) > 0
                        and "wikipedia" not in str(u) and "wikimedia" not in str(u)]
                follow += [{"url": u} for u in dict.fromkeys(refs)][:3]
        for r in follow[:6]:
            if r["url"] in got or r["url"] in seen or self._late():
                continue
            try:
                got[r["url"]] = fetch(r["url"])
                order.append(r)
            except Exception as e:                               # noqa: BLE001
                self.failures.append({"what": r["url"], "why": str(e)[:300]})
        for r in order:                                          # add in rank order so ids follow relevance
            page = got.get(r["url"])
            if not page:
                continue
            s = self.add_text(page.get("title") or r.get("title") or r["url"], page.get("text") or "",
                              page.get("url") or r["url"], _publisher(page.get("url") or r["url"]),
                              page.get("date") or r.get("date"))
            if s is not None and s not in new:
                new.append(s)
        return new

    # ---- existing reports: a strong starting point, never the final word
    REPORT_QUERIES = [
        '{s} equity research report filetype:pdf', '{s} initiating coverage pdf', '{s} analyst report price target pdf',
        '{s} investor presentation pdf', '{s} annual report pdf', '{s} industry report pdf',
        '{s} market report filetype:pdf', '"{s}" report.pdf', '{s} deep dive pdf']

    def find_reports(self, subject: str, extra: list[str] | None = None, per_query: int = 5, max_new: int = 12,
                     pdf_only: bool = False) -> list[Source]:
        """Search for reports others already wrote about the subject (broker and equity research, industry and market
        reports, investor presentations, annual reports), mostly PDFs found with filetype:pdf / "report.pdf" queries.
        They are marked as existing reports: use their structure, drivers and conclusions as hypotheses, then verify
        each figure you rely on against primary sources (c.corroborate). Returns the new sources."""
        qs = [q.format(s=subject) for q in self.REPORT_QUERIES] + list(extra or [])
        rows = [self.search(q, per_query) for q in qs]
        keep = []
        for r in rows:
            for x in r:
                u = (x.get("url") or "").lower()
                is_pdf = u.split("?")[0].endswith(".pdf")
                if pdf_only and not is_pdf:
                    continue
                if is_pdf or re.search(r"report|research|presentation|outlook|initiat|coverage|annual", u + " "
                                       + (x.get("title") or "").lower()):
                    keep.append(x)
        new = self._read_rows([keep], max_new)
        for src in new:
            src.note = "existing report: a starting point; verify the figures you use against primary sources"
            if src.kind in ("other", "encyclopaedia / explainer"):
                src.kind = "existing report"
        return new

    def corroborate(self, number_or_pid, text: str | None = None, k: int = 8) -> list[dict]:
        """Independent confirmation of a figure. number_or_pid: a passage id ("S4.p2", checks every figure in it) or
        a figure as written ("$170 billion"); text: words around it (metric, period) to search with. Returns, per
        figure, the passages in OTHER independent sources that state the same value: [{figure, from, confirmed_by:
        [(passage id, tier)], best_tier}]. A figure only one secondary source states is a hypothesis, not a fact."""
        if isinstance(number_or_pid, str) and re.match(r"^S\d+\.p\d+$", number_or_pid.strip("[]")):
            p = self.passage(number_or_pid)
            if not p:
                raise KeyError(number_or_pid)
            figs, origin, query = parse_numbers(p.text, p.id), p.source_id, text or p.text
        else:
            figs = parse_numbers(str(number_or_pid), keep_years=False)
            origin, query = None, text or str(number_or_pid)
        root = lambda sid: (self.sources[sid].duplicate_of or sid) if sid in self.sources else sid  # noqa: E731
        cands = self.find(query, k=max(k, 20), per_source=4, include_duplicates=False)
        out = []
        for f in figs:
            hits = []
            for p in cands:
                if origin and root(p.source_id) == root(origin):
                    continue
                if any(same_number(f, n) for n in parse_numbers(p.text, p.id)):
                    hits.append((p.id, self.sources[p.source_id].tier))
            out.append({"figure": f.raw, "from": f.passage_id, "confirmed_by": hits,
                        "best_tier": min((t for _, t in hits), default=None)})
        return out

    # ---- SEC EDGAR full-text search (filings and exhibits since 2001)
    def edgar_search(self, query: str, forms: str = "", start: str = "", end: str = "", ciks: str = "",
                     n: int = 10) -> list[dict]:
        """EDGAR full-text search. query supports quotes, OR, NEAR(); forms e.g. "10-K,10-Q,8-K"; dates YYYY-MM-DD;
        ciks comma-separated. Returns [{url, title, form, filed, period, company, adsh}] (main documents first)."""
        import urllib.parse as up
        qs = {"q": query}
        if forms:
            qs["forms"] = forms
        if start or end:
            qs.update(dateRange="custom", startdt=start or "2001-01-01", enddt=end or self.now)
        if ciks:
            qs["ciks"] = ciks
        self.queries.append(f"EDGAR: {query} {forms}".strip())
        try:
            from engines.sheets.spreading import _get, default_user_agent
            d = json.loads(_get("https://efts.sec.gov/LATEST/search-index?" + up.urlencode(qs), default_user_agent()))
        except Exception as e:                                   # noqa: BLE001
            self.failures.append({"what": f"EDGAR search: {query}", "why": str(e)[:700]})
            return []
        out = []
        for h in d.get("hits", {}).get("hits", []):
            src = h.get("_source", {})
            adsh, _, fname = h.get("_id", "").partition(":")
            cik = (src.get("ciks") or ["0"])[0]
            company = re.sub(r"\s*\(CIK \d+\)\s*$", "", (src.get("display_names") or [""])[0]).strip()
            out.append({"url": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{adsh.replace('-', '')}/{fname}",
                        "title": f"{src.get('form', '')} for period ending {src.get('period_ending') or 'n/a'} "
                                 f"({fname})",
                        "form": src.get("form"), "filed": src.get("file_date"), "period": src.get("period_ending"),
                        "company": re.sub(r"\s+", " ", company), "adsh": adsh,
                        "exhibit": not fname.lower().startswith(adsh.replace("-", "")[:10].lower())
                        and bool(re.search(r"ex|exhibit", fname, re.I))})
        out.sort(key=lambda r: r["exhibit"])
        return out[:n]

    def add_edgar(self, hit_or_url, title: str | None = None) -> Source | None:
        """Read one EDGAR document (a hit from edgar_search or a sec.gov URL) with the SEC User-Agent; the source
        is dated with the filing date and published as the company's filing (tier 1)."""
        hit = hit_or_url if isinstance(hit_or_url, dict) else {"url": hit_or_url}
        url = hit["url"]
        try:
            if self._fetch is not None:
                page = self._fetch(url)
            else:
                from engines.sheets.spreading import _get, default_user_agent
                page = _web().html_to_text(_get(url, default_user_agent()).decode("utf-8", "replace"), url)
        except Exception as e:                                   # noqa: BLE001
            self.failures.append({"what": url, "why": str(e)[:700]})
            return None
        return self.add_text(title or hit.get("title") or page.get("title") or url, page.get("text") or "", url,
                             hit.get("company") or "SEC EDGAR", hit.get("filed") or page.get("date"),
                             tier=1, kind=f"filing {hit.get('form') or ''}".strip())

    # ---- reading
    def overview(self) -> str:
        rows = ["id   tier  kind                       date        passages  publisher / title"]
        for s in self.sources.values():
            rows.append(f"{s.id:<5}{s.tier:<6}{s.kind[:26]:<27}{(s.date or '')[:10]:<12}{s.n_passages:<10}"
                        f"{(s.publisher or '')[:28]} | {s.title[:70]}" + (f"  (dup of {s.duplicate_of})"
                                                                           if s.duplicate_of else ""))
        if self.failures:
            rows.append(f"{len(self.failures)} sources could not be read (see failures in sources.json)")
        return "\n".join(rows)

    def _build_index(self):
        docs = {pid: tokens(p.text + " " + (p.section or "") + " " + (p.source.title if p.source else ""))
                for pid, p in self.passages.items()}
        df: dict[str, int] = {}
        for t in docs.values():
            for w in set(t):
                df[w] = df.get(w, 0) + 1
        avg = sum(len(t) for t in docs.values()) / max(1, len(docs))
        self._index = (docs, df, avg)

    def find(self, query: str, k: int = 8, per_source: int = 2, min_tier: int = 4, prefer_recent: bool = True,
             include_duplicates: bool = False, source_ids=None) -> list[Passage]:
        """Best passages for a question: BM25 relevance x authority tier x recency, at most per_source passages per
        source, duplicates of an already-used source skipped."""
        if not self.passages:
            return []
        if self._index is None:
            self._build_index()
        docs, df, avg = self._index
        q = tokens(query)
        N = len(docs)
        scored = []
        for pid, toks in docs.items():
            p = self.passages[pid]
            if source_ids is not None and p.source_id not in source_ids:
                continue                                        # ranked inside the allowed sources only
            s = p.source or self.sources.get(p.source_id)
            if s is None or s.tier > min_tier or (s.duplicate_of and not include_duplicates):
                continue
            tf: dict[str, int] = {}
            for w in toks:
                tf[w] = tf.get(w, 0) + 1
            sc = 0.0
            for w in set(q):
                if w in tf:
                    idf = math.log(1 + (N - df[w] + 0.5) / (df[w] + 0.5))
                    sc += idf * tf[w] * 2.2 / (tf[w] + 1.2 * (0.25 + 0.75 * len(toks) / max(avg, 1)))
            if sc <= 0:
                continue
            if len(q) > 1:                                      # phrase proximity: query word pairs side by side
                pairs = set(zip(toks, toks[1:]))
                hits = sum((a, b) in pairs for a, b in zip(q, q[1:]))
                sc *= 1 + 0.6 * hits / (len(q) - 1)
            sc *= TIER_WEIGHT.get(s.tier, 1.0)
            if prefer_recent and s.date:
                age = _age_years(s.date, self.now)
                if age is not None:
                    sc *= 1.0 if age <= 1 else max(0.7, 1 - 0.06 * (age - 1))
            scored.append((sc, p, s))                           # local: find() runs from many threads (grid)
        scored.sort(key=lambda x: -x[0])
        out, per, texts = [], {}, set()
        for sc, p, s in scored:
            key = re.sub(r"\W+", "", p.text.lower())[:300]
            if per.get(p.source_id, 0) >= per_source or key in texts:     # filings repeat risk factors verbatim
                continue
            texts.add(key)
            per[p.source_id] = per.get(p.source_id, 0) + 1
            out.append(replace(p, source=s, score=sc))          # a copy: the shared passage is never mutated
            if len(out) >= k:
                break
        return out

    def numbers(self, query: str, k: int = 20, unit: str | None = None) -> list[Number]:
        """Numbers in the passages that best match the query (to triangulate a figure across sources)."""
        out = []
        for p in self.find(query, k=max(k, 12), per_source=3):
            for n in parse_numbers(p.text, p.id):
                if unit is None or n.unit == unit:
                    out.append(n)
        return out[:k]

    def passage(self, pid: str) -> Passage | None:
        return self.passages.get(pid.strip("[]"))

    # ---- exports
    def bibliography(self, cited: set[str] | None = None) -> str:
        ids = [s for s in self.sources if cited is None or s in cited]
        return "\n".join(f"- {self.sources[s].citation()}" for s in ids)

    def facts(self, pids: list[str]) -> list[dict]:
        """Deck facts (forge format plus provenance): one per passage sentence that carries a number."""
        out = []
        for pid in pids:
            p = self.passage(pid)
            if not p:
                continue
            for sent in re.split(r"(?<=[.!?])\s+", p.text):
                if parse_numbers(sent):
                    s = self.sources[p.source_id]
                    out.append({"id": f"F{len(out) + 1}", "text": sent.strip(), "passage": p.id,
                                "source": s.label, "url": s.url, "page": p.page})
        return out

    def assumption_source(self, pid: str) -> dict:
        """Source and Evidence text for an assumption-book row, from a passage id."""
        p = self.passage(pid)
        if not p:
            raise KeyError(pid)
        s = self.sources[p.source_id]
        where = f", p.{p.page}" if p.page else ""
        return {"source": f"{s.label}{where}. {s.url or ''} [{p.id}]".strip(),
                "evidence": p.text[:400]}


def finalize(report_path: str, corpus: Corpus, docx: bool = True) -> dict:
    """Append a Sources section listing every cited source (and a note of what could not be read), save the
    corpus, and write a .docx next to the report. Returns {"report", "docx", "cited"}."""
    from .verify import citations_in, split_sources
    p = Path(report_path)
    text = split_sources(p.read_text(encoding="utf-8"))[0].rstrip() + "\n"
    cited = {c.split(".")[0] for c in citations_in(text)}
    text += "\n## Sources\n" + corpus.bibliography(cited) + "\n"
    from meshpool_harness import fsio
    fsio.atomic_write_text(p, text)
    corpus.save()
    out = {"report": str(p), "cited": sorted(cited, key=lambda x: int(x[1:]))}
    if docx:
        try:
            out["docx"] = _to_docx(text, p.with_suffix(".docx"))
        except Exception as e:                                  # noqa: BLE001 - the markdown report stands alone
            out["docx_error"] = str(e)
    return out


def _runs(par, text: str) -> None:
    """Add text to a paragraph, rendering **bold** as bold runs (no literal asterisks)."""
    for i, part in enumerate(re.split(r"\*\*(.+?)\*\*", text)):
        if part:
            par.add_run(part).bold = bool(i % 2)


def _is_row(line: str) -> bool:
    t = line.strip()
    return t.startswith("|") and t.endswith("|") and len(t) > 1


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _to_docx(md: str, path: Path) -> str:
    import docx
    d = docx.Document()
    lines = md.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        i += 1
        if not line:
            continue
        if _is_row(line):                                      # a markdown pipe table becomes a docx table
            rows = [line]
            while i < len(lines) and _is_row(lines[i]):
                rows.append(lines[i].rstrip())
                i += 1
            body = [_cells(r) for r in rows if not re.fullmatch(r"[\s|:\-]+", r)]
            width = max(len(r) for r in body)
            t = d.add_table(rows=len(body), cols=width)
            try:
                t.style = "Table Grid"
            except Exception as _e:                                  # noqa: BLE001 - template without that style
                swallowed(_e, "engines.research.library._to_docx")
            for ri, r in enumerate(body):
                for ci in range(width):
                    cell = t.cell(ri, ci)
                    cell.text = ""
                    _runs(cell.paragraphs[0], r[ci] if ci < len(r) else "")
                    if ri == 0:
                        for run in cell.paragraphs[0].runs:
                            run.bold = True
            continue
        m = re.match(r"^(#{1,4})\s+(.*)", line)
        if m:
            d.add_heading(m.group(2).replace("**", ""), level=len(m.group(1)))
        elif re.match(r"^\s*[-*]\s+", line):
            _runs(d.add_paragraph(style="List Bullet"), re.sub(r"^\s*[-*]\s+", "", line))
        elif re.match(r"^\s*\d+\.\s+", line):
            _runs(d.add_paragraph(style="List Number"), re.sub(r"^\s*\d+\.\s+", "", line))
        else:
            _runs(d.add_paragraph(), line)
    d.save(str(path))
    return str(path)


# ------------------------------------------------------------------------------------------------ helpers
def _cached_fetch(url: str) -> dict:
    """web.fetch with the shared page cache (a page read within 14 days is not fetched again)."""
    from engines.research import cache as _C
    hit = _C.get("page", url, _C.PAGE_TTL)
    if hit:
        return hit
    page = _web().fetch(url)
    if isinstance(page, dict) and len(page.get("text") or "") >= 200:
        _C.put("page", url, {k: page.get(k) for k in ("url", "title", "date", "text", "links") if k in page})
    return page


def read_known(self, urls: list[str], max_new: int = 8) -> list:
    """Read known primary pages directly (no search); returns the new sources."""
    return self._read_rows([[{"url": u} for u in urls]], max_new, 4)


Corpus.read_known = read_known


ALL = 10 ** 9                              # characters or rows: a whole file
_CUT = re.compile(r"(?m)^\[(?:\.\.\. cut at|first \d+(?: of \d+)? rows|only the first|No text read from|OCR of) ?[^\n]*")      # what docread writes where it stops


def _whole(p: Path, unread: list) -> str:
    """The text of a file to its last page or row. What could not be read goes into `unread`, in words."""
    from meshpool_harness import docread as DR
    if p.suffix.lower() == ".pdf":
        return _whole_pdf(p, unread)
    text = DR.extract(str(p), ALL)
    rows = {".xlsx": DR._xlsx, ".xlsm": DR._xlsx, ".xltx": DR._xlsx, ".xls": DR._xls, ".csv": DR._csv, ".tsv": DR._csv}.get(p.suffix.lower())
    if rows and not isinstance(text, DR.Unread) and not text.startswith(DR._NOT_CACHED):
        text = rows(p, rows=ALL)                                 # a workbook read in one go stops at 200 rows a sheet
    if text.startswith(DR._NOT_CACHED):
        raise ValueError(text)
    unread += [m[0].strip("[]") for m in _CUT.finditer(text)]
    return text


_FAILED_SCAN = r"(?ms)^## Page (\d+) \(scanned, could not be read\).*?(?=^## Page |\Z)"


def _whole_pdf(p: Path, unread: list) -> str:
    from meshpool_harness import docread as DR, pdfium_lock as PL, pdfpages as PP
    from engines.research.tables import in_reading_order
    try:
        with PL.reader(p) as r:
            n = 0 if r.is_encrypted and not int(r.decrypt("")) else len(r.pages)
    except Exception as e:                                       # noqa: BLE001
        raise ValueError(f"it could not be opened as a PDF, so it may be damaged ({e})") from e
    if not n:
        raise ValueError(f"{p.name} is password-protected or has no pages.")
    torn: list[tuple] = []                                       # (page, why)

    def read(a: int, b: int) -> str:
        try:
            text = DR.extract(str(p), ALL, pages=f"{a}-{b}")
            if "## Page " not in text:
                raise ValueError(text)
            return text
        except Exception as e:                                   # noqa: BLE001 - one torn page costs itself, not the pages beside it
            if a == b:
                torn.append((a, str(e)))
                return ""
            m = (a + b) // 2
            return read(a, m) + "\n\n" + read(m + 1, b)
    text = in_reading_order(p, "\n\n".join(read(a, min(n, a + DR.PDF_PAGES - 1)) for a in range(1, n + 1, DR.PDF_PAGES)))
    for m in re.finditer(_FAILED_SCAN, text):                    # the reason stands where the page's text would: no word of the document
        torn.append((int(m[1]), "a scan, and its text could not be read"))
    text = re.sub(_FAILED_SCAN, "", text)
    if n and len(torn) == n:
        raise ValueError(torn[0][1])
    bare = [int(m[1]) for m in re.finditer(r"(?m)^## Page (\d+)[^\n]*\n*(?=^## Page |^\[[^\n]*\Z|\Z)", text)]
    if bare:                                                     # no text: an empty page, or a scan that nothing here can read
        torn += [(i.index + 1, "a scan, and its text could not be read") for i in PP.classify(p, [b - 1 for b in bare]) if i.kind != "blank"]
    spans: list[list] = []
    for page, why in sorted(torn):
        if spans and spans[-1][1] == page - 1 and spans[-1][2] == why:
            spans[-1][1] = page
        else:
            spans.append([page, page, why])
    unread += [f"page {a}: {why}" if a == b else f"pages {a} to {b}: {why}" for a, b, why in spans]
    return text


def _web():
    from meshpool_harness import web
    return web


def _skip_hosts():
    try:
        return _web().SKIP_HOSTS
    except Exception:                                           # noqa: BLE001
        return ("facebook.com", "instagram.com", "pinterest.", "tiktok.com")


_PRIMARY = re.compile(r"(?i)\.(gov|edu|int)(\.[a-z]{2})?(/|$)|sec\.gov|usgs\.|ipcc\.|nasa\.|noaa\.|who\.int|worldbank\.|imf\.org|oecd\.|"
                      r"un\.org|europa\.eu|nature\.com|science\.org|arxiv\.org|doi\.org|investor\.|ir\.|annualreport")
_SECONDARY = re.compile(r"(?i)wikipedia|wikimedia|quora|reddit|medium\.com|blogspot|substack|investopedia")


def _primary_score(url: str) -> int:
    """Primary sources (agencies, filings, papers, the company's own site) rank above news and wiki pages."""
    host = re.sub(r"^https?://", "", url or "").split("/")[0] + "/" + "/".join(url.split("/")[3:4])
    return 2 if _PRIMARY.search(host) else (-2 if _SECONDARY.search(url or "") else 0)


def _norm(u: str) -> str:
    p = urllib.parse.urlparse(u)
    return (p.netloc.lower().removeprefix("www.") + p.path.rstrip("/")).lower()


def _publisher(url: str) -> str:
    host = urllib.parse.urlparse(url).netloc.lower().removeprefix("www.")
    return host


def _age_years(date: str, now: str) -> float | None:
    m, n = re.match(r"(\d{4})(?:-(\d{2}))?", date or ""), re.match(r"(\d{4})(?:-(\d{2}))?", now or "")
    if not m or not n:
        return None
    return (int(n.group(1)) - int(m.group(1))) + (int(n.group(2) or 6) - int(m.group(2) or 6)) / 12
