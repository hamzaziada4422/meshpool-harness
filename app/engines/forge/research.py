"""Focused research for the deck loop: a few questions the reviewers asked, answered from sourced passages.

    res = investigate(["CoreWeave 2025 revenue backlog"], facts, client=client, out_dir=out)
    facts += res["facts"]        # new F ids, each text carrying its source and URL so the slide cites it

This is not the research engine's agent loop (engines/research/engine.py, dozens of turns per report): it uses the
same library (engines/research/library.py: web search, page reading, tiered sources, BM25 passages) in-process, one
search per question, a few pages each, under a question cap and a wall-clock budget. Facts come only from passages:
a model may pick and trim the sentences (a strong text model, when one answers), but every number in a fact must
appear in the passage it cites, or the fact is dropped. Without a model the sentences are picked deterministically.
A question that finds nothing is recorded as "nothing found"; nothing is ever invented.

Research is allowed only when the build allows it (allowed()): off with MH_RESEARCH=0, rules review.research.enabled
false, a brief that says not to research, stub clients (tests), or no network.
"""
from __future__ import annotations

import json
import os
import re
import socket
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from meshpool_harness.core.swallowed import swallowed

NO_RESEARCH_RE = re.compile(r"(?i)\b(no|without|skip|don'?t|do not)\s+(?:any\s+|web\s+|external\s+|outside\s+)?"
                            r"(research|web search|searching|browsing)\b|\b(?:use |using )?only the (?:facts|data|"
                            r"documents?|files?)(?: (?:provided|given|attached))?\b(?![^.]*\b(?:and|or|plus)\b[^.]*"
                            r"\b(?:research|sourced|sources?)\b)")       # "only the facts given and any sourced research" allows it

DEFAULTS = {"enabled": True, "max_questions": 6, "max_sources_per_question": 3, "time_budget_s": 0,
            "facts_per_question": 3, "max_research_steps": 3}

_NET: dict = {}
NET_HOSTS = ("html.duckduckgo.com", "www.sec.gov", "query1.finance.yahoo.com", "www.bing.com", "www.google.com")


def caps(rules: dict | None) -> dict:
    return dict(DEFAULTS, **((rules or {}).get("review") or {}).get("research") or {})


def network_ok(timeout: float = 3.0) -> bool:
    """Can this machine reach the web? Through the HTTPS proxy when one is set (the proxy resolves names), else a
    direct connection to any of the hosts research uses. One host is not enough: DuckDuckGo alone was unreachable from
    a Mac whose SEC, Yahoo and search calls all worked, and every cold deck there was built with no research at all
    ("no network", deck bench Dec 2026). Cached for the process."""
    if "ok" in _NET:
        return _NET["ok"]
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or ""
    if proxy:
        u = urllib.parse.urlparse(proxy if "://" in proxy else "http://" + proxy)
        targets = [(u.hostname, u.port or 80)]
    else:
        targets = [(h, 443) for h in NET_HOSTS]
    _NET["ok"] = False
    for host, port in targets:
        try:
            socket.create_connection((host, port), timeout=timeout).close()
            _NET["ok"] = True
            break
        except OSError:
            continue
    return _NET["ok"]


def allowed(client, rules: dict | None, brief: str = "", option: bool | None = None) -> tuple[bool, str]:
    """(allowed, why). An explicit option (True/False) wins over the defaults, never over MH_RESEARCH=0, the rules or
    the network."""
    if os.environ.get("MH_RESEARCH", "1") == "0":
        return False, "research off (MH_RESEARCH=0)"
    from meshpool_harness import offline as _OFF
    if _OFF.blocked():
        return False, "the internet is off"
    if not caps(rules).get("enabled", True):
        return False, "research off in rules.yaml"
    if option is False:
        return False, "research off for this request"
    if option is None and NO_RESEARCH_RE.search(brief or ""):
        return False, "the brief asks for no outside research"
    if option is None:
        try:
            from meshpool_harness.core.client import LiveClient
        except Exception:  # noqa: BLE001
            return False, "no live client"
        if not isinstance(client, LiveClient):
            return False, "research off for offline (stub) clients"
    if not network_ok():
        return False, "no network"
    return True, ""


def user_choice(why: str) -> bool:
    """The reason research is off is the user's own (a setting, the request, the rules) or a test stub: the reply does
    not repeat it. Anything else (no network, the internet off, no live client) is said in the reply."""
    return bool(re.search(r"(?i)MH_RESEARCH=0|for this request|asks for no outside research|rules\.yaml|stub", why or ""))


def next_fact_no(facts: list[dict]) -> int:
    nums = [int(m.group(1)) for f in facts for m in [re.match(r"^F(\d+)$", str(f.get("id") or ""))] if m]
    return max(nums, default=0) + 1


def questions_from(panel: dict, limit: int = 6) -> list[dict]:
    """The reviewers' research requests, then their issues of scope "research" turned into questions; duplicates
    (same words) kept once, capped."""
    out, seen = [], set()

    def add(q: str, why: str, who: str, where: str = ""):
        q = re.sub(r"\s+", " ", (q or "").strip())
        key = re.sub(r"\W+", " ", q.lower()).strip()[:80]
        if q and key not in seen:
            seen.add(key)
            out.append({"question": q[:300], "why": (why or "")[:300], "persona": who, "where": where})
    for r in panel.get("reviews") or []:
        for rq in r.get("research_requests") or []:
            add(str(rq.get("question") or ""), str(rq.get("why") or ""), r.get("persona", ""))
    for it in panel.get("issues") or []:
        if it.get("scope") == "research":
            add(it.get("fix") or it.get("issue"), it.get("issue", ""), it.get("persona", ""), it.get("where", ""))
    return out[:limit]


_STOP = set("""what which how much many is are does do did find get source confirm verify the a an please exactly latest
available of to in on for and or with by from at as that this these those its it be been was were will would should
could can current resulting correct including deal deck slide headline figure number value""".split())


def _keywords(q: str, n: int = 8) -> str:
    """A web query a search engine can use: the question's names, figures and key terms (<= n words), not its
    sentence. 'What is NVIDIA's exact current ownership of CoreWeave, including the 22.9M shares ...' ->
    'NVIDIA ownership CoreWeave 22.9M shares'."""
    words = re.findall(r"[A-Za-z][\w.&'-]*|\$?\d[\d.,]*[%MBK]?", q)
    keep = []
    for w in words:
        lw = w.lower().strip("'")
        if lw in _STOP or len(lw) < 3 and not w[0].isdigit():
            continue
        w = re.sub(r"'s$", "", w)
        if w.lower() not in (k.lower() for k in keep):
            keep.append(w)
    names = [w for w in keep if w[0].isupper() or w[0].isdigit() or w[0] == "$"]
    rest = [w for w in keep if w not in names]
    return " ".join((names + rest)[:n])


def _queries_model(questions: list[str], client, models, task_id, dead) -> list[list[str]] | None:
    """Two or three short web queries per question, in one call for the whole step (cheap)."""
    if client is None or not models:
        return None
    sys_ = ("Turn each research question into 2-3 short web search queries (3-8 words each: company names, the "
            "metric, the period, the source type such as 10-K, investor relations, press release). Return ONLY JSON: "
            '{"queries": [["q1", "q2"], ...]} with one list per question, in order.')
    user = "\n".join(f"{i + 1}. {q}" for i, q in enumerate(questions))
    for m in models:
        try:
            r = client.chat(model=m, messages=[{"role": "system", "content": sys_}, {"role": "user", "content": user}],
                            max_tokens=800, task_id=f"{task_id}-queries")
            txt = (((r or {}).get("choices") or [{}])[0].get("message") or {}).get("content") or ""
            js = json.loads(txt[txt.find("{"): txt.rfind("}") + 1])
            qs = js.get("queries") or []
            if len(qs) == len(questions):
                return [[str(x) for x in (q or [])][:3] for q in qs]
        except Exception as e:  # noqa: BLE001
            if re.search(r"HTTP 40[13]\b|invalid or missing api key", str(e), re.I):
                dead.add("models")
                return None
            continue
    return None


def _sources_model(questions: list[str], client, models, task_id) -> dict | None:
    """The topic's domain and the publishers that hold its figures, from one call: the same step for water, EV batteries,
    a sales deck or a bank. {"domain": "...", "publishers": [{"name", "domain", "urls": [pages that exist]}]}."""
    if client is None or not models or not questions:
        return None
    sys_ = ("You know where figures come from. Classify the research topic's domain (for example hydrology, energy and "
            "transport, listed-company finance, labour markets, marketing and sales benchmarks, health, trade) and name up to 6 "
            "authoritative PUBLISHERS of its figures, best first: national statistics or science agencies, intergovernmental "
            "bodies, regulators, the issuer's own investor pages and filings, standards bodies, peer-reviewed or industry-body "
            "sources. For each give its web domain and up to 2 page URLs you are sure exist (omit if unsure). Never Wikipedia, "
            'blogs or news aggregators. ONLY JSON: {"domain":"...","publishers":[{"name":"...","domain":"example.org","urls":[]}]}.')
    user = "\n".join(f"- {q}" for q in questions[:30])
    for m in models:
        try:
            r = client.chat(model=m, messages=[{"role": "system", "content": sys_}, {"role": "user", "content": user}],
                            max_tokens=900, task_id=f"{task_id}-sources")
            txt = (((r or {}).get("choices") or [{}])[0].get("message") or {}).get("content") or ""
            js = json.loads(txt[txt.find("{"): txt.rfind("}") + 1])
            pubs = [p for p in js.get("publishers") or [] if isinstance(p, dict) and p.get("domain")]
            if pubs:
                return {"domain": str(js.get("domain") or ""), "publishers": pubs[:6]}
        except Exception:  # noqa: BLE001
            continue
    return None


def resolve_ir(corpus, name: str, reg_path=None) -> list[str]:
    """A listed company's own investor pages and annual report: one search, then remembered per company."""
    from engines.research import cache as _C, known_sources as _KS
    reg = Path(reg_path) if reg_path else _C.folder() / "ir_registry.json"
    got = _KS.ir_registry(reg).get(name.lower())
    if got:
        return got
    tok = [t for t in re.findall(r"[a-z0-9]{3,}", name.lower())][:2]
    urls = []
    for q in (f"{name} investor relations annual report", f"{name} investors financial results presentation"):
        for r in corpus.search(q, 8):
            u = r.get("url") or ""
            host = re.sub(r"^https?://(www\.)?", "", u).split("/")[0].lower()
            if tok and any(t in host for t in tok) and re.search(r"(?i)invest|ir\.|annual|results|financ|report|\.pdf", u):
                urls.append(u)
        if len(urls) >= 3:
            break
    urls = list(dict.fromkeys(urls))[:4]
    if urls:
        _KS.remember_ir(reg, name, urls)
    return urls


def _query(q: str) -> str:
    """A search query from a reviewer's question: the question without filler, at most 14 words."""
    q = re.sub(r"(?i)^(what|which|how much|how many|is|are|does|do|find|get|source|confirm|verify)\b\s*", "", q)
    q = re.sub(r"(?i)\b(the|a|an|please|exactly|latest available)\b", " ", q)
    return " ".join(re.sub(r"[?\"']", " ", q).split()[:14])


_JUNK_LINE = re.compile(r"(?i)^\s*(retrieved|archived|- ?↑|↑|view more|see also|cite|edit)\b")


def _sentences(text: str) -> list[str]:
    """Readable sentences only: page furniture (widgets, menus, tables flattened to one value per line, reference
    lists) is dropped, citation markers like [43] are removed."""
    out = []
    for line in re.split(r"\n+", text or ""):
        line = re.sub(r"\[\d+\]", "", line).strip(" -•\t")
        if len(line.split()) < 6 or _JUNK_LINE.search(line):
            continue
        for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9$])", line):
            s = s.strip()
            words = s.split()
            letters = sum(c.isalpha() for c in s)
            if 30 <= len(s) <= 400 and len(words) >= 6 and letters >= 0.55 * len(s.replace(" ", "")):
                out.append(s)
    return out


def _holds(fact: str, passage: str) -> bool:
    """The fact is in the passage: every number in it is a number in the passage (the same value, any formatting the
    library accepts), and its words are the passage's (at least 80% of them)."""
    from engines.research.library import parse_numbers, same_number, tokens
    have = parse_numbers(passage, keep_years=True)
    want = parse_numbers(fact, keep_years=True)
    if not all(any(same_number(w, h) for h in have) for w in want):
        return False
    ft, pt = set(tokens(fact)), set(tokens(passage))
    return bool(ft) and len(ft & pt) / len(ft) >= 0.8


def _source_line(p) -> str:
    s = p.source
    bits = [s.publisher or "", (s.title or "")[:90], (s.date or "")[:10]]
    label = ", ".join(b for b in bits if b)
    return f"(Source: {label}{'; ' + s.url if s.url else ''})"


def _pick_plain(q: str, passages: list, k: int) -> list[tuple[str, object]]:
    """Deterministic: sentences with a number from the best passages, ranked by the question's words they share."""
    from engines.research.library import parse_numbers, tokens
    qt = {t for t in tokens(q) if not t.isdigit()}
    need = max(2, round(0.4 * len(qt)))
    cands = []
    for rank, p in enumerate(passages):
        for s in _sentences(p.text):
            if not parse_numbers(s):
                continue
            overlap = len(qt & set(tokens(s)))
            if overlap >= need:
                cands.append((overlap - 0.3 * rank, s, p))
    cands.sort(key=lambda x: -x[0])
    out, seen = [], set()
    for _, s, p in cands:
        if s not in seen:
            seen.add(s)
            out.append((s, p))
        if len(out) >= k:
            break
    return out


def _pick_model(q: str, passages: list, k: int, client, models: list[str], task_id: str, dead: set
                ) -> list[tuple[str, object]] | None:
    """A text model picks up to k sentences that answer the question, each quoted from one passage. None when no
    model answered (the caller falls back to the deterministic pick); a refused key marks `dead` so the remaining
    questions do not try again."""
    by_id = {p.id: p for p in passages}
    text = "\n\n".join(f"[{p.id}] {p.source.label if p.source else ''}\n{' '.join(_sentences(p.text))[:1500]}"
                         for p in passages)
    system = ("You extract sourced facts for a board deck. From the passages ONLY, return up to "
              f"{k} facts that answer the question. Each fact is one sentence copied from a passage (you may trim "
              "words, never change or add a number) and names that passage. If the passages do not answer it, return "
              'an empty list. Return ONLY JSON: {"facts": [{"passage": "S1.p3", "text": "..."}]}')
    for m in models:
        try:
            r = client.chat(model=m, messages=[{"role": "system", "content": system},
                                               {"role": "user", "content": f"Question: {q}\n\nPassages:\n{text}"}],
                            max_tokens=1500, temperature=0.0, task_id=task_id, role="worker",
                            extra={"response_format": {"type": "json_object"}})
            txt = ((r.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
            d = json.loads(txt[txt.find("{"): txt.rfind("}") + 1])
            out = []
            for f in d.get("facts") or []:
                p = by_id.get(str(f.get("passage") or "").strip("[]"))
                t = str(f.get("text") or "").strip()
                if p is not None and t:
                    out.append((t, p))
            return out[:k]
        except Exception as e:  # noqa: BLE001 - next model, then the deterministic pick
            if re.search(r"HTTP 40[13]\b|invalid or missing api key", str(e), re.I):
                dead.add("models")                     # the gateway refuses the key: no model for the rest
                break
            continue
    return None


# SEC XBRL company facts: reported figures (latest filing) for the companies a question names, no search engine needed
XBRL_LINES = [("dei", "EntityCommonStockSharesOutstanding", "shares", "shares outstanding"),
              ("us-gaap", "LongTermDebt", "USD", "long-term debt"),
              ("us-gaap", "DebtCurrent", "USD", "current debt"),
              ("us-gaap", "Revenues", "USD", "revenue"),
              ("us-gaap", "RevenueFromContractWithCustomerExcludingAssessedTax", "USD", "revenue"),
              ("us-gaap", "NetIncomeLoss", "USD", "net income (loss)"),
              ("us-gaap", "PaymentsToAcquirePropertyPlantAndEquipment", "USD", "capital expenditure"),
              ("us-gaap", "CashAndCashEquivalentsAtCarryingValue", "USD", "cash and cash equivalents"),
              ("us-gaap", "InterestExpense", "USD", "interest expense"),
              ("us-gaap", "NetCashProvidedByUsedInOperatingActivities", "USD", "operating cash flow"),
              ("us-gaap", "PaymentsOfDividends", "USD", "dividends paid"),
              ("us-gaap", "PaymentsOfDividendsCommonStock", "USD", "dividends paid"),
              ("us-gaap", "PaymentsForRepurchaseOfCommonStock", "USD", "share repurchases"),
              ("us-gaap", "LongTermDebtNoncurrent", "USD", "long-term debt (non-current)"),
              ("us-gaap", "OperatingLeaseLiability", "USD", "operating lease liabilities"),
              ("us-gaap", "CommonStockDividendsPerShareDeclared", "USD/shares", "dividends declared per share"),
              ("us-gaap", "EarningsPerShareDiluted", "USD/shares", "diluted EPS"),
              ("us-gaap", "OperatingIncomeLoss", "USD", "operating income"),       # return on capital: operating
              ("us-gaap", "StockholdersEquity", "USD", "shareholders' equity"),    # income against equity + debt
              ("us-gaap", "PropertyPlantAndEquipmentNet", "USD", "net property and equipment"),
              ("us-gaap", "IncomeTaxExpenseBenefit", "USD", "income tax expense")]


def _money(v: float, unit: str) -> str:
    if unit == "USD/shares":
        return f"${v:,.2f} per share"
    if unit == "shares":
        return f"{v / 1e6:,.1f}M shares"
    a = abs(v)
    s = f"${a / 1e9:,.2f}B" if a >= 1e9 else f"${a / 1e6:,.1f}M"
    return ("-" if v < 0 else "") + s


def _days_between(a: str, b: str) -> int:
    import datetime as _dt
    try:
        return abs((_dt.date.fromisoformat(b) - _dt.date.fromisoformat(a)).days)
    except ValueError:
        return 0


GROWTH_LINES = {"revenue", "operating cash flow", "capital expenditure"}


def xbrl_facts(names: list[str], no: int, ticker_map: dict | None = None, fetch=None) -> list[dict]:
    """Latest reported values for each named company that files with the SEC, as sourced facts (F ids from no).
    Each fact names the form, period end, filing date and the filing's URL."""
    from engines.sheets import spreading as SP
    out: list[dict] = []
    if not any(str(n or "").strip() for n in names or []):
        return out
    try:
        tick = ticker_map or json.loads(SP._get(SP.TICKERS, SP.default_user_agent()))
    except Exception:  # noqa: BLE001
        return out
    rows = list(tick.values()) if isinstance(tick, dict) else tick
    for name in dict.fromkeys(n.strip() for n in names if n.strip()):
        low = name.lower()
        # a ticker exactly, or a name that starts the company's name as whole words ("Costco" -> COSTCO WHOLESALE
        # CORP); a prefix of a word is not a name ("TAM" was Tamboran Resources in a live market-sizing deck)
        hit = next((r for r in rows if str(r.get("ticker", "")).lower() == low), None) or next(
            (r for r in rows if re.match(re.escape(low) + r"(?![\w])", str(r.get("title", "")).lower())), None)
        if not hit:
            continue
        cik = str(hit["cik_str"]).zfill(10)
        try:
            facts = fetch(cik) if fetch else SP.fetch_companyfacts(cik)
        except Exception:  # noqa: BLE001
            continue
        seen = set()
        growth: list[dict] = []
        ends = [u.get("end", "") for ns, tag, unit, _ in XBRL_LINES for u in
                ((facts.get("facts", {}).get(ns, {}).get(tag) or {}).get("units") or {}).get(unit) or []
                if u.get("form") in ("10-K", "10-Q")]
        latest = max(ends) if ends else ""
        for ns, tag, unit, label in XBRL_LINES:
            if label in seen:
                continue
            units = ((facts.get("facts", {}).get(ns, {}).get(tag) or {}).get("units") or {}).get(unit) or []
            pts = [u for u in units if u.get("form") in ("10-K", "10-Q", "10-K/A", "10-Q/A") and "val" in u]
            if not pts:
                continue
            u = max(pts, key=lambda x: (x.get("end", ""), x.get("filed", "")))
            if latest and _days_between(u.get("end", ""), latest) > 200:
                continue                                 # a tag the company stopped using: stale, not current
            if u.get("start") and unit != "shares":
                per = f"for the period {u['start']} to {u['end']}"
            else:
                per = f"at {u['end']}"
            url = SP._filing_url(cik, u.get("accn", ""))
            if label in GROWTH_LINES and u.get("start") and _days_between(u["start"], u["end"]) > 330:
                past = [x for x in pts if x.get("start") and _days_between(x["start"], x["end"]) > 330
                        and 1050 <= _days_between(x["end"], u["end"]) <= 1140 and float(x.get("val") or 0) > 0]
                if past and float(u["val"]) > 0:      # the company's own 3-year growth: what a forecast is anchored on
                    x = max(past, key=lambda z: z.get("filed", ""))
                    cagr = (float(u["val"]) / float(x["val"])) ** (1 / 3) - 1
                    growth.append({"label": f"{label} 3-year growth", "value": cagr, "text":
                                   f"{hit['title']} {label} grew {cagr:.1%} a year over three years, from "
                                   f"{_money(float(x['val']), unit)} (year to {x['end']}) to "
                                   f"{_money(float(u['val']), unit)} (year to {u['end']}) (computed from SEC XBRL {tag}; "
                                   f"{url})", "company": hit["title"], "source": url})
            out.append({"id": f"F{no + len(out)}", "text": f"{hit['title']} {label} {_money(float(u['val']), unit)} "
                        f"{per} ({u.get('form')} filed {u.get('filed')}; SEC XBRL {tag}; {url})",
                        "source": url, "research": True, "company": hit["title"], "label": label,
                        "value": float(u["val"]), "annual": not u.get("start") or
                        _days_between(u["start"], u["end"]) > 330, "end": u.get("end", "")})
            seen.add(label)
        for g in growth:
            out.append(dict(g, id=f"F{no + len(out)}", research=True, derived=True, annual=True))
        if fetch is None and os.environ.get("MH_RESEARCH_GUIDANCE", "1") != "0":   # the primary source for plans:
            try:                                          # the earnings release and announcements (8-K), 10-Q, 10-K
                from engines.research.guidance import guidance_facts
                out += guidance_facts(cik, hit["title"], no + len(out))
            except Exception as _swx:  # noqa: BLE001
                swallowed(_swx, "forge.research.xbrl_facts")
    return out


YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range={rng}&interval={iv}"


def _yahoo(sym: str, rng: str = "2y", iv: str = "1wk") -> dict:
    """Yahoo's chart data for a symbol, cached for 15 minutes in this process (the comps and the deck ask for the same
    peer more than once) and held to the build's fetch deadline; never kept on disk (prices move)."""
    from meshpool_harness import offline as _OFF
    _OFF.require()                                   # the internet is off: nothing is sent
    import urllib.request
    from engines.valuation import netcache
    url = YAHOO.format(sym=urllib.parse.quote(sym), rng=rng, iv=iv)

    def read(t: float) -> str:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=t) as r:
            return r.read().decode("utf-8", "replace")
    return json.loads(netcache.fetch(url, read, ttl=900, disk=False, label="The quote feed", timeout=20))["chart"]["result"][0]


def _beta(stock: list, index: list) -> float | None:
    """Weekly-return beta: cov(stock, index) / var(index), on the weeks both closed."""
    pairs = [(a, b) for a, b in zip(stock, index) if a and b]
    rs = [(pairs[i][0] / pairs[i - 1][0] - 1, pairs[i][1] / pairs[i - 1][1] - 1) for i in range(1, len(pairs))]
    if len(rs) < 30:
        return None
    ms, mi = sum(r[0] for r in rs) / len(rs), sum(r[1] for r in rs) / len(rs)
    var = sum((r[1] - mi) ** 2 for r in rs)
    return sum((r[0] - ms) * (r[1] - mi) for r in rs) / var if var else None


def market_facts(tickers: list[tuple[str, str]], no: int, fetch=None, rates: bool = True) -> list[dict]:
    """Market data a valuation needs and a 10-K does not carry, as sourced facts (F ids from no): for each
    (company name, ticker) the last close, its 52-week range and a 2-year weekly beta against the S&P 500; and the
    US 10-year Treasury yield (the risk-free rate). fetch(symbol, range, interval) -> Yahoo chart result (tests)."""
    import datetime as _dt
    get = fetch or _yahoo
    out: list[dict] = []
    day = lambda t: _dt.datetime.fromtimestamp(int(t), _dt.timezone.utc).date().isoformat()   # noqa: E731

    def add(text, url, **kw):
        out.append({"id": f"F{no + len(out)}", "text": text, "source": url, "research": True, **kw})
    try:
        idx = get("^GSPC", "2y", "1wk")
    except Exception:  # noqa: BLE001
        idx = None
    for name, tic in dict.fromkeys(tickers):
        url = f"https://finance.yahoo.com/quote/{tic}"
        try:
            wk = get(tic, "2y", "1wk")
            dy = get(tic, "1y", "1d")
        except Exception:  # noqa: BLE001
            continue
        closes = [(t, c) for t, c in zip(dy.get("timestamp") or [], (dy["indicators"]["quote"][0].get("close") or []))
                  if c]
        if not closes:
            continue
        t, last = closes[-1]
        add(f"{name} ({tic}) share price ${last:,.2f} at close on {day(t)} (Yahoo Finance daily close; {url})", url,
            company=name, label="share price", value=float(last))
        hi, lo = max(c for _, c in closes), min(c for _, c in closes)
        add(f"{name} ({tic}) 52-week closing range ${lo:,.2f} to ${hi:,.2f} to {day(t)} (Yahoo Finance; {url})", url)
        if idx:
            sw = dict(zip(wk.get("timestamp") or [], wk["indicators"]["quote"][0].get("close") or []))
            iw = dict(zip(idx.get("timestamp") or [], idx["indicators"]["quote"][0].get("close") or []))
            common = sorted(set(sw) & set(iw))
            b = _beta([sw[k] for k in common], [iw[k] for k in common])
            if b is not None:
                add(f"{name} ({tic}) beta {b:.2f} against the S&P 500, from 2 years of weekly returns to {day(common[-1])} "
                    f"(computed from Yahoo Finance weekly closes; {url})", url, company=name, label="beta", value=b)
    if rates and out:
        try:                                             # the short rate: what cash on the balance sheet earns
            tb = get("^IRX", "5d", "1d")
            cl = [(t, c) for t, c in zip(tb.get("timestamp") or [], tb["indicators"]["quote"][0].get("close") or []) if c]
            if cl:
                add(f"US 13-week Treasury bill yield {cl[-1][1]:.2f}% at close on {day(cl[-1][0])} (Yahoo Finance, "
                    "13-week T-bill index; https://finance.yahoo.com/quote/%5EIRX)", "https://finance.yahoo.com/quote/%5EIRX",
                    label="treasury bill yield", value=float(cl[-1][1]))
        except Exception:  # noqa: BLE001, S110 - best-effort, safe to skip
            pass
        try:
            tn = get("^TNX", "5d", "1d")
            cl = [(t, c) for t, c in zip(tn.get("timestamp") or [], tn["indicators"]["quote"][0].get("close") or []) if c]
            if cl:
                add(f"US 10-year Treasury yield {cl[-1][1]:.2f}% at close on {day(cl[-1][0])} (Yahoo Finance, US 10-year Treasury yield index; "
                    "https://finance.yahoo.com/quote/%5ETNX)", "https://finance.yahoo.com/quote/%5ETNX",
                    label="treasury yield", value=float(cl[-1][1]))
        except Exception:  # noqa: BLE001, S110 - best-effort, safe to skip
            pass
    return out


def _tickers(names: list[str], ticker_map: dict | None = None) -> list[tuple[str, str]]:
    """(SEC company title, ticker) for each name that matches a ticker or the start of a filer's title."""
    from engines.sheets import spreading as SP
    try:
        tick = ticker_map or json.loads(SP._get(SP.TICKERS, SP.default_user_agent()))
    except Exception:  # noqa: BLE001
        return []
    rows = list(tick.values()) if isinstance(tick, dict) else tick
    out = []
    for name in dict.fromkeys(n.strip() for n in names if n.strip()):
        low = name.lower()
        # a ticker exactly, or a name that starts the company's name as whole words ("Costco" -> COSTCO WHOLESALE
        # CORP); a prefix of a word is not a name ("TAM" was Tamboran Resources in a live market-sizing deck)
        hit = next((r for r in rows if str(r.get("ticker", "")).lower() == low), None) or next(
            (r for r in rows if re.match(re.escape(low) + r"(?![\w])", str(r.get("title", "")).lower())), None)
        if hit:
            out.append((str(hit["title"]), str(hit["ticker"])))
    return out


ERP = 0.05            # equity risk premium for the CAPM cost of equity: an assumption, said so wherever it is used


def economics_facts(facts: list[dict], no: int) -> list[dict]:
    """The capital-allocation arithmetic a banker checks first, computed here from filed and market facts (never by a
    model): free cash flow, market cap, earnings yield, after-tax return on capital, cash cover of capex, and what
    each $1B returned does (shares retired at the price, dividend per share, EPS after a buyback). Each fact states
    its formula and the F ids it uses. Only annual flows are used; a missing input skips that line."""
    out: list[dict] = []
    by: dict[str, dict] = {}
    for f in facts:
        if f.get("company") and f.get("label") and isinstance(f.get("value"), (int, float)) and f.get("annual", True):
            by.setdefault(f["company"], {}).setdefault(f["label"], f)
    def v(c, k):
        return c[k]["value"] if k in c else None
    def add(company, label, text, used):
        out.append({"id": f"F{no + len(out)}", "research": True, "company": company, "label": label,
                    "text": f"{company} {label} {text} (computed: " + "; ".join(f"{c[k]['label']} {c[k]['id']}" for c, k in used)
                    + ")", "derived": True})
    for co, c in by.items():
        ocf, capex, cash = v(c, "operating cash flow"), v(c, "capital expenditure"), v(c, "cash and cash equivalents")
        price, shares, eps = v(c, "share price"), v(c, "shares outstanding"), v(c, "diluted EPS")
        oi, tax, ni = v(c, "operating income"), v(c, "income tax expense"), v(c, "net income (loss)")
        eq = v(c, "shareholders' equity")
        debt = v(c, "long-term debt (non-current)") or v(c, "long-term debt")
        if ocf is not None and capex is not None:
            add(co, "free cash flow", f"{_money(ocf - capex, 'USD')} = operating cash flow {_money(ocf, 'USD')} less "
                f"capital expenditure {_money(capex, 'USD')}", [(c, "operating cash flow"), (c, "capital expenditure")])
        if cash is not None and capex:
            add(co, "cash cover of capex", f"{cash / capex:.1f}x = cash {_money(cash, 'USD')} / capital expenditure "
                f"{_money(capex, 'USD')}", [(c, "cash and cash equivalents"), (c, "capital expenditure")])
        if price and shares:
            add(co, "market capitalisation", f"{_money(price * shares, 'USD')} = share price ${price:,.2f} x "
                f"{shares / 1e6:,.1f}M shares", [(c, "share price"), (c, "shares outstanding")])
            add(co, "scaling rule for any amount returned", "(a rate to multiply, not a proposed amount): every $1B "
                f"spent on a buyback retires {1e9 / price / 1e6:,.2f}M shares ({1e9 / price / shares:.2%} of "
                f"{shares / 1e6:,.1f}M) at ${price:,.2f}, and every $1B paid as a special dividend is "
                f"${1e9 / shares:,.2f} per share; for $X billion multiply both by X (shares retired = amount / price, "
                "dividend per share = amount / shares)", [(c, "share price"), (c, "shares outstanding")])
        if price and eps:
            add(co, "earnings yield", f"{eps / price:.2%} = diluted EPS ${eps:,.2f} / share price ${price:,.2f} (an "
                "EPS-accretion test only: it ignores growth, so it is not the return a buyback earns and is never "
                "compared with a cash yield)", [(c, "diluted EPS"), (c, "share price")])
            rf = next((f for f in facts if f.get("label") == "treasury yield" and isinstance(f.get("value"), (int, float))),
                      None)
            beta = v(c, "beta")
            if rf is not None and beta is not None:      # what a shareholder's dollar must earn: the buyback's hurdle
                ke = rf["value"] / 100 + beta * ERP
                add(co, "cost of equity (CAPM)", f"{ke:.1%} = 10-year Treasury {rf['value']:.2f}% ({rf['id']}) + beta "
                    f"{beta:.2f} x {ERP:.1%} equity risk premium (the premium is an assumption, a common long-run "
                    "estimate; state it as one)", [(c, "beta")])
            g_key = next((k for k in ("operating cash flow 3-year growth", "revenue 3-year growth") if k in c), None)
            if g_key:                                  # the valuation test an MD accepts: earnings yield plus growth
                g = c[g_key]["value"]
                add(co, "implied return of buying shares at today's price",
                    f"{eps / price + g:.1%} a year = earnings yield {eps / price:.2%} + {g_key.replace(' 3-year growth', '')} "
                    f"growth {g:.1%} a year over three years (a growing-perpetuity estimate: the return a buyback "
                    "earns if that growth holds; compare it with the cost of equity, and show it at lower growth)",
                    [(c, "diluted EPS"), (c, "share price"), (c, g_key)])
        if price and eps and shares and ni:
            left = shares - 1e9 / price
            add(co, "diluted EPS after a $1B buyback", f"${eps * shares / left:,.2f} "
                f"= EPS ${eps:,.2f} x {shares / 1e6:,.1f}M / {left / 1e6:,.1f}M shares (before lost interest on the cash)",
                [(c, "diluted EPS"), (c, "shares outstanding"), (c, "share price")])
        if oi and tax is not None and ni and eq is not None:
            rate = tax / (ni + tax) if ni + tax else 0
            cap = eq + (debt or 0)
            if cap > 0:
                add(co, "after-tax return on capital", f"{oi * (1 - rate) / cap:.1%} = operating income {_money(oi, 'USD')} "
                    f"x (1 - {rate:.1%} effective tax rate) / (equity {_money(eq, 'USD')} + long-term debt "
                    f"{_money(debt or 0, 'USD')})", [(c, "operating income"), (c, "income tax expense"),
                                                     (c, "net income (loss)"), (c, "shareholders' equity")]
                    + ([(c, "long-term debt (non-current)")] if "long-term debt (non-current)" in c else []))
    return out


_ASK = {"what", "how", "which", "does", "do", "is", "are", "why", "when", "who", "will", "can", "should", "has",
        "have", "the", "a", "an", "if", "at", "in", "on", "for", "of", "and", "or", "board", "management", "company"}


def _about_subject(question: str, subj: list[str]) -> bool:
    """True when the question names no company other than the subject (it is about the subject even if unnamed)."""
    if not subj:
        return False
    low = {n.lower() for n in subj}
    words = re.findall(r"\b[A-Z][a-zA-Z&'.-]{2,}\b", question)
    others = [w for w in words if w.lower() not in _ASK and w.lower().rstrip("'s") not in low and not w.isupper()
              and not re.match(r"^(FY|Q)\d", w) and w.lower() not in ("treasury", "fed", "federal", "sec", "gaap",
                                                                     "january", "february", "march", "april", "may",
                                                                     "june", "july", "august", "september",
                                                                     "october", "november", "december")]
    return not others


def _mentions(p, subj: list[str]) -> bool:
    hay = " ".join(str(x or "") for x in (p.text, p.source.label if p.source else "", p.source.url if p.source else ""))
    return any(re.search(r"(?i)\b" + re.escape(n), hay) for n in subj)


_FIRM_WORDS = {"inc", "corp", "corporation", "co", "company", "plc", "ltd", "limited", "llc", "group", "holdings", "sa",
               "ag", "nv", "the"}


def _namesake(text: str, names: list[str]) -> str | None:
    """Another firm that shares the subject's first word: "Meridian Bank" or "Meridian Corporation (Nasdaq: MRBK)" on a
    page found for "Meridian Asset Management". None when the page names the subject itself (in full or by its
    initials) or names no such firm."""
    full = [n.strip() for n in names or [] if len(re.findall(r"[A-Za-z]+", n or "")) >= 2]
    own = {w.lower() for n in names or [] for w in re.findall(r"[A-Za-z]+", n or "")}
    for n in full:
        words = [w for w in re.findall(r"[A-Za-z][\w&'-]*", n) if w.lower() not in _FIRM_WORDS]
        if len(words) < 2:
            continue
        initials = "".join(w[0] for w in words).upper()
        if re.search(r"(?i)\b" + r"\W+".join(map(re.escape, words[:2])), text) or \
                (len(initials) >= 3 and re.search(rf"\b{initials}\b", text)):
            continue                                    # the page names the subject: a namesake beside it is context
        for m in re.finditer(rf"\b{re.escape(words[0])}\s+([A-Z][\w&'-]+)", text):
            w = m.group(1)
            if w.lower() in _FIRM_WORDS and w.lower() not in own and w.istitle():
                return f"{words[0]} {w}"                # "Meridian Corporation": a firm word none of the brief's names has
            if w.lower() != words[1].lower() and w.isalpha() and not w.isupper() and w.lower() not in _FIRM_WORDS \
                    and w.lower() not in _ASK:
                return f"{words[0]} {m.group(1)}"
    return None


AUTHORITY_HINT = "official data USGS NOAA NASA IPCC World Bank OECD UN report"   # nudges any engine toward issuers, not wiki mirrors


def investigate(questions: list[dict | str], facts: list[dict], *, client=None, models: list[str] | None = None,
                out_dir: str | None = None, rules: dict | None = None, task_id: str = "forge-research",
                search_fn=None, fetch_fn=None, names: list[str] | None = None) -> dict:
    """Answer each question from the web (capped and timed). Returns {"facts": [new facts], "questions": [{question,
    why, status, facts, sources}], "seconds", "budget"}. New fact ids continue after the highest F id in `facts`."""
    from engines.research.library import Corpus
    cp = caps(rules)
    t0 = time.time()
    qs = [q if isinstance(q, dict) else {"question": str(q), "why": ""} for q in questions][:int(cp["max_questions"])]
    folder = Path(out_dir or ".") / ".research"
    corpus = Corpus(str(folder), search_fn=search_fn, fetch_fn=fetch_fn)
    corpus.qbudget = int(os.environ.get("MH_DECK_SEARCH_BUDGET") or corpus.qbudget or 0)   # free engines block a computer after ~50
    budget = float(cp["time_budget_s"] or 0) or float("inf")   # 0: no clock; max_questions and the search budget cap it
    corpus.deadline = (t0 + budget) if budget != float("inf") else None   # None: every search and read is waited for
    k = int(cp["facts_per_question"])
    n_src = int(cp["max_sources_per_question"])

    edgar_ok = search_fn is None and os.environ.get("MH_RESEARCH_EDGAR", "1") != "0"   # tests stub the web
    dead0: set = set()
    need = [q for q in qs if not q.get("queries")]       # a caller (the dossier) may bring its own queries
    mq = _queries_model([q["question"] for q in need], client, models, task_id, dead0) if need else None
    for i, q in enumerate(need):                         # short queries a search engine can use, not the sentence
        q["queries"] = [x for x in ((mq[i] if mq else []) + [_keywords(q["question"])]) if x.strip()][:3]

    for q in qs if not names else []:                   # a market or a science topic: one query aimed at the issuers
        kw = _keywords(q["question"], 8)
        if kw and not any(AUTHORITY_HINT in x for x in q["queries"]):
            q["queries"] = (q["queries"] + [f"{kw} {AUTHORITY_HINT}"])[:4]

    subj = [w for w in (re.sub(r"[^\w ]", " ", str(n or "")).split()[:1] for n in (names or [])) if w]
    subj = [w[0] for w in subj if len(w[0]) >= 3]       # "Costco Wholesale" -> "Costco": the name people search
    for q in qs:                                        # a reviewer's question rarely names the company: a search
        q["_subject"] = _about_subject(q["question"], subj)  # for "the FY2027 capex plan" finds someone else's
        if q["_subject"]:
            q["queries"] = [x if any(n.lower() in x.lower() for n in subj) else f'"{subj[0]}" {x}'
                            for x in q["queries"]]

    no_company = names is not None and not names        # the caller found no company: a market, not a firm
    if search_fn is None and fetch_fn is None:          # known primary pages first, read directly: no search to be limited
        try:
            from engines.research import known_sources as _KS
            _urls = _KS.urls_for(" ".join(q["question"] for q in qs))            # a seed list, not the method
            _pub = _sources_model([q["question"] for q in qs], client, models, task_id)
            for p_ in (_pub or {}).get("publishers") or []:                      # the model's publishers for any topic
                _urls += [u for u in p_.get("urls") or [] if str(u).startswith("https://") and u not in _urls]
            for n_ in (names or [])[:3]:                                         # a listed company: its own investor pages
                _urls += [u for u in resolve_ir(corpus, n_) if u not in _urls]
            if _urls:
                corpus.read_known(_urls[:14], max_new=14)
            if _pub:
                (Path(out_dir or ".") / ".research").mkdir(parents=True, exist_ok=True)
                (Path(out_dir or ".") / ".research" / "publishers.json").write_text(json.dumps(
                    {"domain": _pub.get("domain"), "publishers": _pub.get("publishers"), "read": _urls[:14]}, indent=1))
                for q in qs:                                                     # bias searches toward the issuers' domains
                    doms = [p_["domain"] for p_ in _pub["publishers"][:2]]
                    q["queries"] = (q["queries"] + [f"{_keywords(q['question'], 6)} {d_}" for d_ in doms[:1]])[:4]
        except Exception as _e:  # noqa: BLE001 - search is still the fallback
            swallowed(_e, "forge.research.publishers")
    def gather(q):                                     # search + read in parallel across questions
        if time.time() - t0 > budget:
            return q, None, "skipped: time budget used"
        try:
            got = corpus.search_and_read(q["queries"], per_query=max(4, n_src + 2), max_new=n_src,
                                         workers=n_src, recency=q.get("recency") or "")
            if edgar_ok and not no_company:             # primary filings: the place a banker checks first
                nm = [w for w in _keywords(q["question"], 6).split() if w[:1].isupper() and len(w) > 2
                      and not w.isupper()][:2]          # "SME", "TAM": terms, not company names
                if nm:
                    hits = corpus.edgar_search(" ".join(f'"{w}"' for w in nm) + " " + " ".join(
                        w for w in _keywords(q["question"], 8).split() if w not in nm)[:80],
                        forms="10-K,10-Q,8-K,S-1,DEF 14A", start=time.strftime("%Y-01-01", time.gmtime(
                            time.time() - 2 * 365 * 86400)), n=3)
                    for h in hits[:1]:
                        s_ = corpus.add_edgar(h)
                        if s_:
                            got = list(got or []) + [s_]
            return q, got, ""
        except Exception as e:  # noqa: BLE001
            return q, None, f"search failed: {str(e)[:120]}"
    with ThreadPoolExecutor(max(1, min(4, len(qs)))) as ex:
        gathered = list(ex.map(gather, qs))
    new_facts: list[dict] = []
    if edgar_ok:                                     # reported figures for every company the questions name
        given = names is not None                    # the caller named the companies ([] = none: a market, not a firm)
        names = list(names or [])
        for q in qs if not names and not given else []:
            # capitalised names from the question; never an acronym in capitals: TAM, SAM, SOM, SME and EGP were
            # read as tickers and filled a market-sizing deck with Tamboran, Boston Beer and EastGroup filings
            names += [w for w in _keywords(q["question"], 8).split() if w[:1].isupper() and len(w) > 2
                      and not w.isupper() and not re.match(r"^(FY\d*|Q\d)$", w)][:3]
        known0 = {re.sub(r"\W+", "", f.get("text", "").lower())[:200]: f for f in facts}
        for f in xbrl_facts(names, next_fact_no(facts)):
            same = known0.get(re.sub(r"\W+", "", f["text"].lower())[:200])
            if same is None:
                new_facts.append(f)
            else:                                        # already a fact: give it the value so it can be computed on
                same.update({k: f[k] for k in ("company", "label", "value", "annual", "end") if k in f})
        if os.environ.get("MH_RESEARCH_MARKET", "1") != "0":   # price, range, beta, risk-free: what a valuation needs
            have = " ".join(f.get("text", "") for f in facts)
            tics = [t for t in _tickers(names) if f"({t[1]}) share price" not in have]
            for f in market_facts(tics, next_fact_no(facts + new_facts), rates="Treasury yield" not in have):
                new_facts.append(f)
        for i, f in enumerate(new_facts):              # one F sequence across both sources
            f["id"] = f"F{next_fact_no(facts) + i}"
        if os.environ.get("MH_RESEARCH_ECONOMICS", "1") != "0":   # after numbering: the texts cite the inputs' ids
            have = {(f.get("company"), f.get("label")) for f in facts if f.get("derived")}
            new_facts += [f for f in economics_facts(facts + new_facts, next_fact_no(facts + new_facts))
                          if (f["company"], f["label"]) not in have]
    dead: set = set()
    log = []
    no = next_fact_no(facts + new_facts)                # web facts continue after the filed and market ones
    known = {re.sub(r"\W+", "", f.get("text", "").split(" (Source:")[0].lower())[:200] for f in facts}
    # a fact's stored text carries its source line; an earlier research step's sentence is matched without it
    for q, got, why in gathered:
        entry = {"question": q["question"], "why": q.get("why", ""), "persona": q.get("persona", ""),
                 "where": q.get("where", ""), "facts": [], "sources": []}
        if got is None:
            entry["status"] = why
            log.append(entry)
            continue
        passages = corpus.find(q["question"], k=8, per_source=4, min_tier=3)   # 2 per source missed key 10-K facts
        picked = None
        if client is not None and models and passages and time.time() - t0 <= budget and "models" not in dead:
            picked = _pick_model(q["question"], passages, k, client, models, task_id, dead)
        if picked is None:
            picked = _pick_plain(q["question"], passages, k)
        for text, p in picked:
            if not _holds(text, p.text):                # a number or words the passage does not state: dropped
                continue
            if q.get("_subject") and not _mentions(p, subj):   # about the subject, but the page is about
                continue                                         # another company (a Microsoft call for Costco)
            if _namesake(f"{text} {p.text}", names or []):     # same first word, another firm ("Meridian Bank"
                continue                                         # for "Meridian Asset Management"): not the subject
            key = re.sub(r"\W+", "", text.lower())[:200]
            if key in known:
                continue
            known.add(key)
            f = {"id": f"F{no}", "text": f"{text} {_source_line(p)}", "passage": p.id,
                 "source": p.source.label if p.source else "", "url": p.source.url if p.source else None,
                 "tier": p.source.tier if p.source else None, "research": True, "question": q["question"]}
            no += 1
            new_facts.append(f)
            entry["facts"].append(f["id"])
            if f["url"] and f["url"] not in entry["sources"]:
                entry["sources"].append(f["url"])
        entry["status"] = "found" if entry["facts"] else "nothing found"
        log.append(entry)
    if os.environ.get("MH_HARVEST", "1") != "0":       # every figure a primary page states, not only the ones a question asked for
        try:
            more = harvest_figures(corpus, known, next_fact_no(facts + new_facts))
            new_facts += more
            log.append({"question": "(harvest) every figure stated on the primary pages read", "why": "extraction", "persona": "",
                        "where": "", "facts": [f["id"] for f in more], "sources": [], "status": "found" if more else "nothing found"})
        except Exception as _hx:  # noqa: BLE001
            swallowed(_hx, "forge.research.harvest")
    try:
        corpus.save()
    except Exception as _swx:  # noqa: BLE001
        swallowed(_swx, "forge.research.investigate")
    return {"facts": new_facts, "questions": log, "seconds": round(time.time() - t0, 1),
            "budget": {"max_questions": cp["max_questions"], "time_budget_s": cp["time_budget_s"],
                       "dropped_questions": max(0, len(questions) - len(qs))},
            "failures": corpus.failures[-10:], "searches": corpus.qcount, "search_budget": corpus.qbudget}


_QTY = re.compile(r"(?i)(\d[\d,.]*\s*(?:%|percent|per cent|km3|km\u00b3|gwh|twh|mwh|kwh|gw|mw|mt|kt|tonnes?|tons?|million|billion|trillion|"
                  r"bn|m\b|eur|usd|\$|\u20ac|\u00a3|\u00b0c|mm|cm|km|years?|days?|x\b)|[$\u20ac\u00a3]\s?\d)")


def harvest_figures(corpus, known: set, start: int, per_source: int = 14, total: int = 90) -> list[dict]:
    """Facts from the primary pages (agencies, filings, issuers) as they state them: each sentence with a quantity and a
    unit, cited to its page. water17 read 26 agency pages and kept 18 figures because only the question-matched passages were
    used. Wiki and forum pages are never harvested."""
    from engines.research.library import _primary_score
    out: list[dict] = []
    seen_src: dict = {}
    for p in list(corpus.passages.values()):
        src = p.source
        if src is None or _primary_score(src.url or "") <= 0 or _SECONDARY.search(src.url or ""):
            continue
        if seen_src.get(src.id, 0) >= per_source or len(out) >= total:
            continue
        for sent in re.split(r"(?<=[.!?])\s+|\n+", p.text):
            sent = sent.strip()
            if not (40 <= len(sent) <= 320) or not _QTY.search(sent) or seen_src.get(src.id, 0) >= per_source \
                    or re.search(r"(?i)\b(photo|image|credit|caption|click|download|subscribe|cookie|copyright)\b", sent):
                continue
            key = re.sub(r"\W+", "", sent.lower())[:200]
            if key in known:
                continue
            known.add(key)
            seen_src[src.id] = seen_src.get(src.id, 0) + 1
            out.append({"id": f"F{start + len(out)}", "text": f"{sent} {_source_line(p)}", "passage": p.id,
                        "source": src.label, "url": src.url, "tier": src.tier, "research": True, "harvested": True,
                        "question": "(harvest)"})
            if len(out) >= total:
                break
    return out


class NeedFacts(RuntimeError):
    """A deck about facts cannot be written without sourced figures (owner, Dec 2026: three decks scored 4/10 because the
    bench build did no research and the writer had two figures to work with)."""


_FIG = re.compile(r"\d")


def figures(facts: list[dict]) -> int:
    """Facts that carry a number and name where it came from: the figures a deck can stand on."""
    n = 0
    for f in facts or []:
        if not isinstance(f, dict):
            continue
        if _FIG.search(str(f.get("text") or "")) and str(f.get("source") or f.get("src") or "").strip():
            n += 1
    return n


def min_figures(kind: str = "", slides: int = 0) -> int:
    """Sourced figures a deck needs: the kind's floor, or about 8.5 per page (60 for 7 pages) when that is more (the deck that scored 8.0
    stood on 205 facts, the 4-5 runs on 9 to 18)."""
    try:
        return int(os.environ["MH_DECK_MIN_FIGURES"])
    except (KeyError, ValueError):
        base = 8 if kind in ("decision", "diagnosis", "update", "results") else 5
        return max(base, int(round(slides * 8.5)))


def require(facts: list[dict], kind: str = "", slides: int = 0) -> tuple[bool, int, int]:
    """(enough, have, need)."""
    have, need = figures(facts), min_figures(kind, slides)
    return have >= need, have, need


def gate(client, facts: list[dict], kind: str = "", slides: int = 0) -> tuple[bool, int, int]:
    """require() for a live client only: a stub client (tests, offline replay) has no research to run."""
    try:
        from meshpool_harness.core.client import LiveClient
    except Exception:  # noqa: BLE001
        return True, 0, 0
    if not isinstance(client, LiveClient):
        return True, 0, 0
    return require(facts, kind, slides)


DEEP_ASK = """You are the research lead for a deck that must score 10/10 with a managing director. List the research questions
whose PRIMARY-SOURCE answers (figures with unit, date and source) the deck needs: for every requirement the request names,
for every exhibit a strong page would carry (trend over time, size, split, benchmark or comparable, cause and effect,
precedent, risk with a number), and for the subject's own mechanism (the quantities that explain how it works). Prefer
agency datasets, filings, central banks, standards bodies and the studies themselves. ONE quantity per question, at most 20
words, naming the entity, the quantity, the unit and the period (for example: Pirelli FY2025 net financial position, EUR m); never a
list of several quantities, because a search finds one thing at a time; no yes/no questions; no duplicates. Return ONLY JSON
{"questions": [{"question": "...", "why": "the page it feeds"}]}."""


def deep_questions(call, brief: str, kind: str = "", have: list[dict] | None = None, n: int = 20) -> list[dict]:
    """call(system, user, max_tokens) -> dict. The research the deck needs, planned from what a 10 contains (first-principles
    note, 8 Dec 2026: the deck that scored 8.0 had 205 sourced facts, ours 9 to 18). [] when it cannot be planned."""
    try:
        from engines.forge import md_playbook as MP
        known = "\n".join(f"- {str(f.get('text'))[:110]}" for f in (have or [])[:40])
        got = call(DEEP_ASK + f"\nAt most {n} questions.", f"REQUEST:\n{brief[:3000]}\nDECK KIND: {kind}\n\nWHAT THE MD ALWAYS DEMANDS:\n"
                   f"{MP.load()[:2500]}\n\nALREADY KNOWN (do not repeat):\n{known}", 3000) or {}
        qs = [q for q in got.get("questions") or [] if isinstance(q, dict) and q.get("question")]
        return [{"question": str(q["question"])[:300], "why": str(q.get("why") or "")[:200]} for q in qs][:n]
    except Exception:  # noqa: BLE001
        return []


PAGE_ASK = ('You plan research for a consulting deck. For EACH page below (its title and what it must prove) write 3 to 4 questions '
            'whose answers are the figures that page needs. ONE quantity per question, at most 20 words, naming the entity, the '
            'quantity, the unit and the period (for example: "Pirelli FY2025 revenue, EUR m"); for a listed company ask for its annual '
            'report or investor-relations figure; never a list of quantities. Reply JSON {"pages":[{"n":1,"questions":["..."]}]}.')


def page_questions(call, pages: list[dict], brief: str, per_page: int = 4) -> list[dict]:
    """Atomic research questions for the pages the plan has no figures for. pages: [{n, title, needs}]. [] when it cannot be
    planned (the caller then asks one broad question per page)."""
    try:
        lines = "\n".join(f"{p['n']}. {str(p.get('title'))[:160]} | must prove: {str(p.get('needs') or '')[:200]}" for p in pages)
        got = call(PAGE_ASK, f"REQUEST:\n{brief[:2000]}\n\nPAGES:\n{lines}", 2500) or {}
        out = []
        for pg in got.get("pages") or []:
            for q in (pg.get("questions") or [])[:per_page]:
                if str(q).strip():
                    out.append({"question": str(q)[:200], "why": f"page {pg.get('n')}"})
        return out
    except Exception:  # noqa: BLE001
        return []


ANSWER_ASK = ("You are the managing director who will sign this deck. BEFORE any research, write the answer you expect and what it must rest on. "
              "Reply JSON {\"governing_thought\":\"the one-sentence answer you expect\",\"conclusions\":[{\"claim\":\"a conclusion a slide "
              "will state\",\"numbers\":[\"ONE research question per number the claim needs, at most 20 words, naming entity, quantity, unit "
              "and period\"]}]}. 3 to 5 conclusions, 2 to 4 numbers each. Every claim must be provable by a specific number, never a vague "
              "statement. If the answer depends on a figure nobody publishes (a walk-away price, a value), name the inputs it is computed from.")


def answer_plan(call, brief: str, kind: str = "") -> dict:
    """The answer first: the governing thought and the numbers each conclusion needs, written before any research so that the
    research fetches exactly those numbers. call(system, user, max_tokens) -> dict. {} when it cannot be planned."""
    for attempt in (1, 2):                              # broken JSON is asked again once, then said loudly: never a silent empty plan
        try:
            got = call(ANSWER_ASK, f"REQUEST:\n{brief[:3000]}\nDECK KIND: {kind}", 2500) or {}
            cs = [c for c in got.get("conclusions") or [] if isinstance(c, dict) and c.get("claim")]
            if cs:
                return {"governing_thought": str(got.get("governing_thought") or "")[:300], "conclusions": [
                    {"claim": str(c["claim"])[:200], "numbers": [str(n)[:200] for n in (c.get("numbers") or [])][:4]} for c in cs[:5]]}
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "forge.research.plan_json")
    import sys
    print("answer plan: the model returned no usable plan twice; the build goes on without it", file=sys.stderr)
    return {}


def answer_questions(plan: dict) -> list:
    return [{"question": n, "why": c["claim"][:160]} for c in (plan or {}).get("conclusions") or [] for n in c["numbers"] if n.strip()]


def answer_text(plan: dict) -> str:
    if not plan or not plan.get("conclusions"):
        return ""
    return ("EXPECTED ANSWER (written before the research: a hypothesis to test against the facts, then refine or reverse):\n"
            f"Governing thought: {plan.get('governing_thought')}\n" + "\n".join(f"- {c['claim']}" for c in plan["conclusions"]))


def deep_rules(rules: dict | None, n: int = 24) -> dict:
    """The rules with research widened for a deep pass: more questions, more facts and sources each, more time."""
    r = dict(rules or {})
    rv = dict(r.get("review") or {})
    rv["research"] = dict(((rules or {}).get("review") or {}).get("research") or {}, max_questions=n, facts_per_question=8,
                          max_sources_per_question=5, time_budget_s=int(os.environ.get("MH_DEEP_RESEARCH_S") or 180), enabled=True)
    r["review"] = rv
    return r


_SECONDARY = re.compile(r"(?i)wiki|safekipedia|britannica|encyclopedia|quora|reddit|medium\.com|blogspot|substack|investopedia|"
                        r"answers\.com|study\.com|brainly|chegg|slideshare|scribd")


def drop_secondary(new: list[dict], keep_min: int = 0) -> list[dict]:
    """Facts from wiki mirrors, encyclopedias and forums are dropped when enough primary ones remain (blind MD: defensibility
    3/10, the core claims rested on Safekipedia and Wikipedia). Never below keep_min facts: a thin deck is flagged, not emptied."""
    primary = [f for f in new if not _SECONDARY.search(str(f.get("source") or f.get("src") or ""))]
    return primary if len(primary) >= keep_min else new
