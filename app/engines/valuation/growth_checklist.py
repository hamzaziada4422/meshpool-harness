"""The growth-driver checklist: the same eleven questions answered for every company before a DCF is built.

The Edita real-model run (Dec 2026) found Morocco only as a segment revenue line and missed the buyout of the Moroccan
minority, the Iraqi associate and the IFC loan; the model then forecast one revenue line and moved WACC and terminal
growth by hand until the value looked sensible. A banker asks the same questions of every company first:

    ownership      acquisitions, disposals, minority buyouts and ownership changes in subsidiaries
    ventures       joint ventures, associates and entry into new countries
    capacity       new plants, lines and capacity
    capex          the capex programme
    guidance       management guidance and targets
    segments       revenue by segment and geography, with growth
    price_volume   price versus volume
    exports        exports
    financing      debt and equity raises (with currency), buybacks
    fx             FX exposure
    regulatory     material regulatory events

Each item gets dated, sourced findings or "searched, not found" with the queries tried. The sources are the pages the
research already read (the company's releases and filings, its newsroom, call transcripts, the press), the facts the
other collectors kept, and searches made for each item in English and in the languages the market's press writes in
(markets.py), by the company's name, its exchange-qualified ticker and, once found, the names of its subsidiaries and
partners. Nothing here names a company, a country or a source.

    queries = plan(pack)                       # [(item, query, lang)]
    raw = search(pack, src, queries)           # search and news results, tagged with their item
    ck = build(pack, raw, today)               # {"items": [{key, label, status, findings, queries}], "entities": [...]}
"""
from __future__ import annotations

import datetime as dt
import re

WINDOW_DAYS = 1100                      # three years: a programme announced in 2024 still drives 2027's numbers
MAX_FINDINGS = 6

ITEMS = {
    "ownership": ("Acquisitions, disposals, minority buyouts and ownership changes",
                  ['"{c}" acquisition OR acquires OR stake OR buyout', '"{c}" sale OR divests OR disposal OR "increases ownership"'],
                  r"\b(acqui\w+|buy-?outs?|bought|stake|ownership|shareholding|divest\w*|dispos\w+|sale of|"
                  r"sold (?:its |a |the |our )?[^.]{0,30}\b(?:stake|business|subsidiary|unit|division|interest)|"
                  r"merger|takeover|minorit\w+|non-controlling|spin-?off|demerger|separat\w+ into)\b"),
    "ventures": ("Joint ventures, associates and new countries",
                 ['"{c}" "joint venture" OR associate OR partnership', '"{c}" enters OR expansion OR "new market" OR subsidiary'],
                 r"\b(joint venture|associate|partnership|partner\w*|enter\w* (?:the )?(?-i:[A-Z])\w+ market|new markets?|"
                 r"expan\w+ into|subsidiar\w+ in|establish\w* [^.]{0,30}(?:company|subsidiary)|local production|"
                 r"overseas|abroad|international expansion)\b"),
    "capacity": ("New plants, lines and capacity",
                 ['"{c}" new factory OR plant OR "production line" OR capacity'],
                 r"\b(new (?:plant|factory|production lines?|lines?|facility|facilities|warehouse|stores?|sites?)|"
                 r"production lines?|capacity|commission\w+|inaugurat\w+|plants?|factor(?:y|ies)|ramp-?up|5G|towers?|"
                 r"rollout|roll-out|production (?:started|began|commenced)|local production)\b"),
    "capex": ("The capex programme",
              ['"{c}" capex OR "capital expenditure" OR "investment plan"'],
              r"\b(capex|capital expenditures?|capital spending|investment (?:plan|programme|program)|invest\w* "
              r"(?:over|of|up to|around|about|nearly|more than)?\s?(?:[A-Z]{3}|US\$|\$|€|£|SAR|EGP)\s?\d)"),
    "guidance": ("Management guidance and targets",
                 ['"{c}" guidance OR outlook OR targets'],
                 r"\b(guidance|outlook|expects?|expected to|targets?|targeting|forecasts?|aims? to|on track|"
                 r"medium-term|mid-term|ambition)\b"),
    "segments": ("Revenue by segment and geography, with growth",
                 ['"{c}" revenue by segment OR region OR division growth'],
                 r"(?:\b(segment|division|category|region|business unit|geograph\w*|market|country|international|"
                 r"domestic|local)\b(?:[^.]|\.(?=\d)){0,90}\b(revenue|revenues|sales|turnover)\b|\b(revenue|revenues|sales|turnover)\b"
                 r"(?:[^.]|\.(?=\d)){0,60}\b(segment|division|region|(?-i:in [A-Z]\w+))\b|(?-i:\b[A-Z]\w+\b)(?:[^.]|\.(?=\d)){0,40}\b(revenues?|sales)\b"
                 r"(?:[^.]|\.(?=\d)){0,30}\b(grew|rose|increased|declined|fell|up|down|surged)\b|(?-i:\b[Ii]n [A-Z]\w+)(?:[^.]|\.(?=\d)){0,25}\b(revenues?|sales)\b|"
                 r"\b(generated|recorded|posted|contributed)\b(?:[^.]|\.(?=\d)){0,20}\b(revenues?|sales)\b)"),
    "price_volume": ("Price versus volume",
                     ['"{c}" volume price increase OR pricing'],
                     r"(?:\bvolumes?\b(?:[^.]|\.(?=\d)){0,120}\b(price|prices|pricing|mix|tariff|ARPU)\b|\b(price|prices|pricing|"
                     r"tariff|ARPU)\b(?:[^.]|\.(?=\d)){0,120}\bvolumes?\b|\bsubscribers?\b(?:[^.]|\.(?=\d)){0,120}\b(ARPU|tariff|price)|"
                     r"\b(?:units?|packs?|tonnes?|litres?|cases?|items?)\s+sold\b(?:[^.]|\.(?=\d)){0,120}\bprices?\b)"),
    "exports": ("Exports", ['"{c}" exports OR "export sales"'], r"\bexport\w*\b"),
    "financing": ("Debt and equity raises, buybacks",
                  ['"{c}" loan OR bond OR sukuk OR notes OR financing', '"{c}" "rights issue" OR buyback OR repurchase OR "capital increase"'],
                  r"\b(loans?|bonds?|notes due|senior notes|sukuk|credit facilit\w+|financing|borrow\w+|debt|"
                  r"commercial paper|rights issue|capital increase|share issue|buy-?backs?|repurchas\w+|treasury shares|"
                  r"negative (?:shareholders'? )?equity|eurobond)\b"),
    "fx": ("FX exposure", ['"{c}" currency OR devaluation OR "exchange rate" impact'],
           r"\b(currenc\w+|devaluat\w+|exchange rates?|FX|foreign exchange|float\w*|depreciat\w+ of the|hyperinflation|"
           r"translation)\b"),
    "regulatory": ("Material regulatory events", ['"{c}" regulator OR regulation OR tax OR "price control" OR tariff'],
                   r"\b(regulator\w*|regulation|regulatory approval|tariff (?:increase|review|adjustment|hike)|"
                   r"(?:new|higher|minimum|top-up|windfall|excise|sugar) tax\w*|tax (?:increase|hike|reform|law|change)|VAT|"
                   r"excise|licen[cs]e\w*|price (?:control|cap)\w*|ban(?:s|ned)? on|banned|ministry|commission "
                   r"(?:approv\w+|decision)|fined|antitrust|competition authority|labell?ing rules?)\b"),
}
ORDER = tuple(ITEMS)
# a gap inside a sentence may cross the point of a decimal ("rose 18.5% while the price ...")
_RX = {k: re.compile("(?i)" + v[2]) for k, v in ITEMS.items()}
# items whose finding must carry a figure (a segment line without its revenue or growth answers nothing)
_FIGURE = {"segments", "capex"}
# a sentence that reports a decision or an event, ranked before a recurring statement line ("total loans stood at")
_EVENT = re.compile(r"(?i)\b(announc\w+|sign\w+|secur\w+|acquir\w+|issu\w+|launch\w+|complet\w+|agree\w*|enter\w*|"
                    r"obtain\w+|took|takes|raise[sd]?|start\w*|commenc\w+|inaugurat\w+|establish\w+|approv\w+|"
                    r"plans? to|will invest|to invest|partner\w*)\b")
# boilerplate and table rows: never a finding
_NOISE = re.compile(r"(?i)forward-looking|statements containing information on future|this (?:press )?release (?:contains|may)|"
                    r"cautionary|disclaimer|cookies?|subscribe|all rights reserved")
# what a fact the other collectors kept already answers: section and kind -> item
_EVENT_ITEM = {"minority_buyout": "ownership", "acquisition": "ownership", "disposal": "ownership", "subsidiary": "ownership",
               "associate": "ventures", "joint_venture": "ventures", "financing": "financing", "facility": "capacity"}
_DRIVER_ITEM = {"volume": "price_volume", "price": "price_volume", "like_for_like": "price_volume", "export": "exports",
                "fx": "fx", "capacity": "capacity", "capacity_add": "capacity", "input": "price_volume"}


def label(key: str) -> str:
    return ITEMS[key][0]


def _local_rx(lang: str, key: str):
    from . import markets as MK
    alts = [a.strip().strip('"') for a in MK.words(lang, key).split(" OR ") if a.strip()]
    return re.compile("|".join(re.escape(a) for a in alts), re.I) if alts else None


def items_of(text: str, lang: str = "en") -> list:
    """The checklist items a sentence or headline speaks to."""
    if not text or _NOISE.search(text) or len(re.findall(r"\d[\d,.]*", text)) > 9:
        return []
    out = [k for k in ORDER if _RX[k].search(text) and (k not in _FIGURE or re.search(r"\d", text))]
    if lang != "en":
        out += [k for k in ORDER if k not in out and (rx := _local_rx(lang, k)) and rx.search(text or "")]
    return out


# ------------------------------------------------------------------------------------------------ the searches
def plan(pack, local_names: dict | None = None, entities: list | None = None) -> list:
    """(item, query, lang) for every item: English by name, the market's languages by name (and by the local-script
    name when one is known), the exchange-qualified ticker for the corporate items, and the subsidiaries and partners
    found by name."""
    from . import markets as MK
    from . import research_pack as RP
    name = pack.search_name
    forms = RP.listing(pack.ticker, pack.country)[2]
    out = []
    for k in ORDER:
        for q in ITEMS[k][1]:
            out.append((k, q.format(c=name), "en"))
    for lang in MK.market(pack.country)["langs"]:
        local = (local_names or {}).get(lang) or ""
        for k in ORDER:
            w = MK.words(lang, k)
            if w:
                out.append((k, f'"{local or name}" {w}', lang))
    for f in forms[:1]:                                  # searched on the web only: the news feed reads it as words
        out.append(("ownership", f'"{f}" acquisition OR stake OR subsidiary', "ticker"))
        out.append(("financing", f'"{f}" loan OR bond OR buyback', "ticker"))
    short = name.split()[0] if name else ""
    for e in (entities or [])[:4]:
        out.append(("ownership", f'"{e}" {short} stake OR acquisition OR ownership', "en"))
        out.append(("ventures", f'"{e}" production OR plant OR revenue', "en"))
    return out


def search(pack, src, queries: list, workers: int = 3) -> list:
    """Run the queries (web search, and the news feed for the English ones) side by side; each result tagged with the
    item and the query that found it. Three at a time: six at once beside the other collectors tripped the search
    providers' rate limits in the live bench (Almarai, Dec 2026), and every later company then searched nothing."""
    from concurrent.futures import ThreadPoolExecutor

    from . import research_pack as RP

    def one(t):
        k, q, lang = t
        rows = [dict(r, _via="search") for r in (RP._try(pack, f"checklist:{k}:{q[:30]}", src.search, q, 8) or [])
                if isinstance(r, dict)]
        if lang == "en":
            rows += [dict(r, _via="news") for r in (RP._try(pack, f"checklist:news:{k}", src.news, q.replace('"', ""), 8) or [])
                     if isinstance(r, dict)]
        return [dict(r, _item=k, _query=q, _lang=lang) for r in rows]
    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(queries)))) as ex:
        return [r for rows in ex.map(one, queries) for r in rows]


# ------------------------------------------------------------------------------------------------ the findings
def _when(*xs) -> str:
    from . import research_pack as RP
    for x in xs:
        d = RP._date_in(str(x or "")) or RP._iso_date(str(x or ""))
        if d:
            return d
    return ""


def _lang_of(text: str) -> str:
    return "ar" if re.search(r"[؀-ۿ]", text or "") else ""


class _Book:
    """Findings per item, one per (item, sentence), best first."""

    def __init__(self, today: dt.date, window_days: int):
        self.lo = (today - dt.timedelta(days=window_days)).isoformat()
        self.hi = (today + dt.timedelta(days=1)).isoformat()
        self.rows: dict = {k: [] for k in ORDER}
        self.seen: set = set()

    def add(self, key: str, text: str, date: str, url: str, publisher: str, tier: int, via: str, lang: str = "en",
            **extra) -> bool:
        text = " ".join(str(text or "").split())[:400]
        if not text or not url or not date or not self.lo <= date <= self.hi:
            return False
        sig = (key, re.sub(r"\W+", "", text.lower())[:90])
        if sig in self.seen:
            return False
        self.seen.add(sig)
        self.rows[key].append({"text": text, "date": date, "url": url, "publisher": publisher, "tier": tier, "via": via,
                               "lang": lang, "event": bool(_EVENT.search(text)) or via == "corporate events",
                               **{k: v for k, v in extra.items() if v not in (None, "")}})
        return True


def build(pack, raw: list, today: dt.date, window_days: int = WINDOW_DAYS, pages: dict | None = None,
          queries: list | None = None, entities: list | None = None, local_names: dict | None = None) -> dict:
    """The checklist from what the research read and found: the facts the other collectors kept, the sentences of the
    pages read (`pages`: url -> {text, date, title, tier}), and the search and news results of the checklist's own
    queries (`raw`). A finding names the company (or sits on its own site), is dated inside the window and carries its
    page; the best five per item are kept, the company's own pages and the newest first."""
    from . import event_reader as ER
    from . import research_pack as RP
    name = pack.search_name
    forms = RP.listing(pack.ticker, pack.country)[2]
    known = RP._known_issuer_hosts(pack) | set(getattr(pack, "issuer_hosts", set()) or set())
    locals_ = tuple(v for v in (local_names or {}).values() if v)
    book = _Book(today, window_days)

    def names_it(text: str, url: str = "") -> bool:
        return (ER.mentions(text, name, forms, tuple(getattr(pack, "short_names", ()) or ()))
                or any(n in (text or "") for n in locals_) or RP._issuer_host(url, name, known))

    # 1. the facts the other collectors kept, by what they are
    for f in pack.get("corporate_events"):
        k = _EVENT_ITEM.get(f.kind) or ("financing" if f.kind == "other" and re.search(r"(?i)buy-?back|repurchas|rights issue|"
                                                                                       r"capital increase", f.quote or "") else "")
        if k and f.kind != "filing_note":
            book.add(k, f.quote or f.text, f.date, f.url, f.publisher, f.tier, "corporate events", country=f.country)
            if f.country and k == "ownership" and re.search(r"(?i)\b(stake|associate|joint venture|partner)", f.quote or ""):
                book.add("ventures", f.quote or f.text, f.date, f.url, f.publisher, f.tier, "corporate events", country=f.country)
    for f in pack.get("value_drivers"):
        k = _DRIVER_ITEM.get((f.kind or "::").split(":")[1])
        if k:
            book.add(k, f.quote or f.text, f.date, f.url, f.publisher, f.tier, "value drivers")
    for f in pack.get("guidance"):
        k = "capex" if f.kind == "capex" else "guidance"
        book.add(k, f.quote or f.text, f.date or _period_date(f.period, pack), f.url, f.publisher, f.tier, "guidance")
    for f in pack.get("transcripts") + pack.get("news") + pack.get("events") + pack.get("risks"):
        text = f.quote or f.text
        if f.section != "transcripts" and not names_it(text, f.url):
            continue
        for k in items_of(text):
            book.add(k, text, f.date, f.url, f.publisher, f.tier, f.section)
    # 2. the sentences of every page read (releases, filings, newsroom, press), near a mention of the company
    for u, pg in (pages or {}).items():
        text = str(pg.get("text") or "")
        if not text:
            continue
        own = RP._issuer_host(u, name, known) or pg.get("tier") == 1
        when = ER.page_date(text, pg.get("date") or "")    # an old annual report: the year it reports
        pub = pg.get("publisher") or RP._host(u)
        near = -9
        for i, s in enumerate(RP._sentences(text[:200_000])):
            if names_it(s) or re.search(r"(?i)\b(the company|the group|we|our)\b", s):
                near = i
            if not own and i - near > 2:
                continue
            ks = items_of(s, _lang_of(s) or "en")
            if not ks:
                continue
            # the page's own date (a release undated on its face is dated by the period it reports); a press page
            # with no date of its own is dated by the first date its sentence writes
            d = ER.event_date(s, when) if when else ("" if own else _when(s))
            for k in ks:
                book.add(k, s, d, u, pub, pg.get("tier") or (1 if own else 3), pg.get("via") or "page read",
                         _lang_of(s) or "en", period=pg.get("period"))
    # 3. the checklist's own search and news results: the headline and snippet
    hosts: dict = {}
    for r in raw or []:
        t = RP.fold_title(str(r.get("title") or ""))[:60]
        hosts.setdefault(t, set()).add(RP._host(str(r.get("url") or "")))
    for r in raw or []:
        u = str(r.get("url") or "")
        title, desc = str(r.get("title") or ""), str(r.get("description") or r.get("snippet") or "")
        blob = f"{title}. {desc}".strip(". ")
        if not u or RP.crowd_page(u) or RP.other_listing(u, pack.ticker, pack.country) or not names_it(blob, u):
            continue
        lang = r.get("_lang") or "en"
        when = _when(r.get("date"), desc, title) or RP._url_date(u)
        ks = items_of(blob, lang if lang not in ("en", "ticker") else (_lang_of(blob) or "en"))
        if r.get("_item") and r["_item"] not in ks and lang not in ("en", "ticker"):
            ks.append(r["_item"])                         # a local-language result: its query said what it is about
        heard = len(hosts.get(RP.fold_title(title)[:60], ()))
        tier = RP._corp_tier(u, name, known, heard)
        for k in ks:
            book.add(k, blob, when, u, RP._host(u), tier, r.get("_via") or "search", _lang_of(blob) or "en")
    by_q: dict = {}
    for k, q, lang in queries or []:
        by_q.setdefault(k, []).append(q if lang in ("en", "ticker") else f"{q} ({lang})")
    items = []
    for k in ORDER:
        # an announced event first (a deal, a loan signed, a line commissioned), then the company's own words, the newest
        rows = sorted(book.rows[k], key=lambda x: (not x["event"], x["tier"], -_ord(x["date"])))[:MAX_FINDINGS]
        items.append({"key": k, "label": label(k), "status": "found" if rows else "searched, not found",
                      "findings": rows, "queries": by_q.get(k, [])[:8]})
    return {"window_days": window_days, "as_of": today.isoformat(), "items": items, "entities": list(entities or []),
            "local_names": dict(local_names or {})}


def _ord(d: str) -> int:
    try:
        return dt.date.fromisoformat(d[:10]).toordinal()
    except (TypeError, ValueError):
        return 0


def _period_date(period: str, pack) -> str:
    m = re.search(r"20\d\d", period or "")
    return f"{m.group(0)}-12-31" if m and int(m.group(0)) <= int((pack.built or "2100")[:4]) else ""


# ------------------------------------------------------------------------------------------------ the names found
_NAMED = re.compile(r"(?:subsidiar(?:y|ies)|associate|joint venture|partner|stake in|acquire[sd]?|acquisition of|"
                    r"buyout of|from)\s+(?:its\s+|the\s+|a\s+|an\s+)?(?:\d{1,3}(?:\.\d+)?\s?%\s+(?:stake\s+)?(?:in|of)\s+)?"
                    r"((?:[A-Z][\w&'.-]+)(?:\s+(?:[A-Z][\w&'.-]+|de|al|el|of|and|&)){0,4})")


def entities(pack, ck_rows: list | None = None, limit: int = 4) -> list:
    """The subsidiaries, associates and partners the research named (an event's entity and counterparty, or the name
    after "subsidiary", "partner", "stake in"), most cited first, never the company itself."""
    from . import event_reader as ER
    from . import markets as MK
    own = set(ER.name_words(pack.company))
    count: dict = {}

    def add(n: str, w: int = 1):
        n = re.split(r"['’]s\b", n or "")[0]               # "Dislog Group's 20.35% stake": the name is "Dislog Group"
        n = re.sub(r"\s+", " ", n.strip(" .,;:'\"")).strip()
        n = re.sub(r"(?i)\s+(?:group|company|and|of|the)$", "", n) if len(n.split()) > 1 else n
        words = set(ER.name_words(n))
        if len(n) < 4 or not words or (own and words <= own) or MK.country_in(n) == n \
                or re.fullmatch(r"(?i)(?:the |its )?(?:company|group|board|bank|government|ministry|board of directors)", n):
            return
        count[n] = count.get(n, 0) + w
    for f in pack.get("corporate_events"):
        for e in ER.read_events(f.quote or f.text, pack.company, f.url, f.date):
            if e["type"] in ("facility",):
                continue
            add(e.get("entity", ""), 2)
            add(e.get("counterparty", ""), 2)
    for r in ck_rows or []:
        for m in _NAMED.finditer(r.get("text") or ""):
            add(m.group(1))
    out = sorted(count, key=lambda n: -count[n])
    keep = []
    for n in out:                                      # one name per entity ("Dislog" and "Dislog Group")
        if not any(n.lower() in k.lower() or k.lower() in n.lower() for k in keep):
            keep.append(n)
    return keep[:limit]


# ------------------------------------------------------------------------------------------------ the names abroad
def local_names(pack, client, models, langs: list) -> dict:
    """The company's name as the local press writes it, one per language, from the research model (one short call),
    kept only when a search for it returns a page that also carries the company's ticker or Latin name. Without a
    model or a confirming page: none, and the local searches use the Latin name."""
    if not client or not langs:
        return {}
    out = {}
    model = (models or [None])[0] if isinstance(models, (list, tuple)) else models
    for lang in langs[:2]:
        try:
            r = client.chat(model=model, messages=[{"role": "user", "content": (
                f"How does the {lang} financial press write the name of the listed company {pack.search_name} "
                f"({pack.ticker}, {pack.country})? Reply with the name only, in that language's script, or NONE.")}],
                max_tokens=40, role="research")
            txt = (((r or {}).get("choices") or [{}])[0].get("message") or {}).get("content") or ""
        except Exception:  # noqa: BLE001 - the local name is a nicety: the Latin name still searches
            continue
        txt = txt.strip().strip('"\'.').split("\n")[0][:60]
        if txt and txt.upper() != "NONE" and txt.lower() != pack.search_name.lower():
            out[lang] = txt
    return out


def confirm_local(pack, src, names: dict) -> dict:
    from . import research_pack as RP
    forms = [pack.search_name.split()[0].lower()] + [f.lower() for f in RP.listing(pack.ticker, pack.country)[2]] \
        + [RP.listing(pack.ticker, pack.country)[0].lower()]
    ok = {}
    for lang, n in names.items():
        rows = RP._try(pack, f"checklist:local-name:{lang}", src.search, f'"{n}"', 8) or []
        if any(n in f"{r.get('title', '')} {r.get('description', '')}" and any(
                x and x in f"{r.get('title', '')} {r.get('description', '')} {r.get('url', '')}".lower() for x in forms)
               for r in rows if isinstance(r, dict)):
            ok[lang] = n
        else:
            pack.tried.append(("checklist:local-name", n, "not confirmed by a page that also names the company"))
    return ok


def gloss(pack, ck: dict, client, models, limit: int = 24) -> int:
    """English for the local-language findings, from the research model in one call; the finding keeps its own words
    and the gloss is labelled as a translation. Returns how many were glossed."""
    rows = [f for it in ck.get("items", []) for f in it["findings"] if f.get("lang") not in ("en", "") and not f.get("en")]
    if not client or not rows:
        return 0
    rows = rows[:limit]
    model = (models or [None])[0] if isinstance(models, (list, tuple)) else models
    ask = "\n".join(f"{i + 1}. {f['text'][:300]}" for i, f in enumerate(rows))
    try:
        r = client.chat(model=model, messages=[{"role": "user", "content": (
            "Translate each numbered line into one plain English sentence, keeping every figure, date, name and "
            "currency exactly. Answer as the same numbered list, nothing else.\n" + ask)}], max_tokens=1600, role="research")
        txt = (((r or {}).get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    except Exception:  # noqa: BLE001 - untranslated findings stay in their language
        return 0
    n = 0
    for m in re.finditer(r"(?m)^\s*(\d{1,2})[.)]\s+(.+)$", txt):
        i = int(m.group(1)) - 1
        if 0 <= i < len(rows):
            rows[i]["en"] = m.group(2).strip()[:400]
            n += 1
    return n


# ------------------------------------------------------------------------------------------------ the read-outs
def markdown(ck: dict, limit: int = 4) -> list:
    if not ck or not ck.get("items"):
        return []
    L = ["", "## Growth-driver checklist (each item: dated, sourced findings, or searched and not found)"]
    if ck.get("entities"):
        L.append("- Subsidiaries and partners named, searched by name too: " + ", ".join(ck["entities"]))
    for it in ck["items"]:
        L.append(f"### {it['label']}: {it['status']}")
        for f in it["findings"][:limit]:
            en = f" [English: {f['en']}]" if f.get("en") else ""
            L.append(f"- {f['date']} {f['text'][:260]}{en} ({f['publisher']}) {f['url']}")
        if not it["findings"]:
            L.append("- queries tried: " + "; ".join(it["queries"][:6]))
    return L


def brief(ck: dict, limit: int = 3) -> str:
    """The checklist as the model reads it in the research reply: per item its best findings or what was searched."""
    if not ck or not ck.get("items"):
        return ""
    L = ["GROWTH-DRIVER CHECKLIST (feed each into the model: a segment or country line with its own growth, an "
         "ownership change from its date, a venture as a revenue line or an associate, capex at the stated programme, a "
         "loan in net debt at the FX rate of its date, a buyback or issue in the share count; whatever is not modelled "
         "goes on the Cover and in the memo as a named open point):"]
    for it in ck["items"]:
        if it["findings"]:
            L.append(f"- {it['label']}:")
            for f in it["findings"][:limit]:
                L.append(f"    {f['date']} {(f.get('en') or f['text'])[:240]} ({f['publisher']}, {f['url']})")
        else:
            L.append(f"- {it['label']}: searched, not found (" + "; ".join(it["queries"][:3]) + ")")
    return "\n".join(L)


def open_points(ck: dict) -> list:
    """The checklist items that need a decision in the model, as named open points: the corporate items found (each
    must be modelled or named), and every item searched without a finding."""
    out = []
    for it in (ck or {}).get("items", []):
        if not it["findings"]:
            out.append({"item": it["key"], "label": it["label"], "text": f"{it['label']}: searched, not found "
                        f"({'; '.join(it['queries'][:2])}); the forecast carries no researched view of it."})
    return out



# ------------------------------------------------------------------------------------------------ into the model
def compact(ck: dict, limit: int = 3) -> dict:
    """The checklist as the build takes it (answers.growth_checklist): per item its status, best findings and queries."""
    items = []
    for it in (ck or {}).get("items", []):
        items.append({"key": it["key"], "status": it["status"], "queries": list(it.get("queries") or [])[:3],
                      "findings": [{k: f.get(k) for k in ("date", "text", "en", "url", "publisher") if f.get(k)}
                                   for f in it.get("findings", [])[:limit]]})
    return {"as_of": (ck or {}).get("as_of", ""), "items": items}


def clean(v) -> tuple[dict | None, str]:
    """answers.growth_checklist checked: known items only, each finding with a date and its page."""
    if not isinstance(v, dict) or not isinstance(v.get("items"), list):
        return None, "growth_checklist must be {\"items\": [{\"key\", \"status\", \"findings\": [...]}]}"
    out, bad = [], []
    for it in v["items"]:
        if not isinstance(it, dict) or it.get("key") not in ITEMS:
            bad.append(f"unknown checklist item {it.get('key') if isinstance(it, dict) else it!r}")
            continue
        fs = [f for f in it.get("findings") or [] if isinstance(f, dict) and f.get("text") and f.get("url")]
        out.append({"key": it["key"], "status": "found" if fs else "searched, not found", "findings": fs[:6],
                    "queries": [str(q) for q in it.get("queries") or []][:6]})
    return ({"as_of": str(v.get("as_of") or ""), "items": out} if out else None), "; ".join(bad)


# what in the build carries each item: corporate-event lines by type, value drivers by kind, answers by key
_MODEL_EVENTS = {"ownership": ("minority_buyout", "acquisition", "disposal", "subsidiary"),
                 "ventures": ("associate", "joint_venture"), "capacity": ("facility",),
                 "financing": ("financing", "buyback", "share_issue")}
_MODEL_DRIVERS = {"ventures": ("geography", "segment"), "capacity": ("capacity", "utilisation", "capacity_add"),
                  "capex": ("capex", "capacity_add", "intensity"), "guidance": ("total",),
                  "segments": ("segment", "geography"), "price_volume": ("volume", "price", "arpu"),
                  "exports": ("export",), "fx": ("fx",)}
_MODEL_ANSWERS = {"capex": ("capex_end",), "guidance": ("year1_revenue_m",), "segments": ("revenue_mix", "segments")}


def in_model(ck: dict, answers: dict | None, lines: list | None) -> list:
    """Each checklist item beside what the build did with it: {key, label, status, findings, modelled, open}. An item
    found and carried by an event line, a value driver or an answer is modelled there; one found and carried by
    nothing, and one searched without a finding, is a named open point."""
    answers = answers or {}
    vd = answers.get("value_drivers") if isinstance(answers.get("value_drivers"), dict) else {}
    kinds = {str(d.get("kind") or "").lower() for g in ("revenue", "cost", "capital")
             for d in (vd.get(g) or []) if isinstance(d, dict)}
    if any(isinstance(d, dict) and d.get("fx_linked") for g in ("revenue", "cost") for d in (vd.get(g) or [])):
        kinds.add("fx")
    rows = []
    for it in (ck or {}).get("items", []):
        k = it["key"]
        evs = [ln for ln in lines or [] if ln.get("type") in _MODEL_EVENTS.get(k, ())]
        where = []
        if evs:
            q = sum(1 for ln in evs if ln.get("quantified") and not ln.get("open"))
            where.append(f"Corporate events tab: {len(evs)} line(s), {q} quantified")
        hit = sorted(kinds & set(_MODEL_DRIVERS.get(k, ())))
        if hit:
            where.append("value drivers: " + ", ".join(hit))
        given = [a for a in _MODEL_ANSWERS.get(k, ()) if answers.get(a) not in (None, "", [], {})]
        if given:
            where.append("answers: " + ", ".join(given))
        f0 = (it.get("findings") or [{}])[0]
        if not it.get("findings"):
            op = (f"{label(k)}: searched, not found ({'; '.join((it.get('queries') or [])[:2])}); the forecast carries "
                  "no researched view of it.")
        elif not where or (evs and not any(ln.get("quantified") for ln in evs) and not hit and not given):
            op = (f"{label(k)}: found but not in the value: {f0.get('date', '')} "
                  f"{(f0.get('en') or f0.get('text') or '')[:160]} ({f0.get('publisher') or f0.get('url', '')}).")
        else:
            op = ""
        rows.append({"key": k, "label": label(k), "status": it["status"], "findings": it.get("findings") or [],
                     "queries": list(it.get("queries") or []), "modelled": "; ".join(where), "open": op})
    return rows


def cover_point(rows: list) -> str:
    """One Cover line naming every checklist item the value does not carry (the Growth drivers tab has each)."""
    found = [r["label"] for r in rows if r["open"] and r["findings"]]
    none = [r["label"] for r in rows if r["open"] and not r["findings"]]
    if not (found or none):
        return ""
    parts = []
    if found:
        parts.append("found but not in the value: " + "; ".join(found))
    if none:
        parts.append("searched, not found: " + "; ".join(none))
    return "Growth-driver checklist (Growth drivers tab): " + ". ".join(parts) + "."


def memo(rows: list) -> str:
    opens = [r["open"] for r in rows if r["open"] and r["findings"]]
    miss = [r["label"] for r in rows if r["open"] and not r["findings"]]
    if not (opens or miss):
        return ""
    out = "Growth-driver checklist, named open points: " + " ".join(opens)
    if miss:
        out += (" " if opens else "") + "Searched and not found: " + "; ".join(miss) + "."
    return out.strip()


def write_sheet(wb, rows: list) -> None:
    """The Growth drivers tab: every checklist item, its dated and sourced findings, and where the model carries it."""
    from openpyxl.styles import Alignment
    from engines.sheets import builder as B
    if "Growth drivers" in wb.sheetnames or not rows:
        return
    idx = wb.sheetnames.index("Inputs") + 1 if "Inputs" in wb.sheetnames else len(wb.sheetnames)
    ws = wb.create_sheet("Growth drivers", idx)
    B.title(ws, "Growth-driver checklist: what the research found, and where the model carries it", 6)
    ws["A2"] = ("The same items for every company. A finding is dated and sourced; an item with none was searched and "
                "the queries are listed. An item the value does not carry is a named open point on the Cover.")
    r = 4
    B.header(ws, r, ["Item", "Date", "Finding", "Source", "In the model", "Open point"])
    r += 1
    for row in rows:
        fs = row["findings"] or [{}]
        for i, f in enumerate(fs):
            ws.cell(row=r, column=1, value=row["label"] if i == 0 else "")
            ws.cell(row=r, column=2, value=f.get("date") or "")
            ws.cell(row=r, column=3, value=((f.get("en") or f.get("text") or "") if f else
                                            "searched, not found: " + "; ".join(row.get("queries", []) or []))[:400])
            ws.cell(row=r, column=4, value=f.get("url") or "")
            if i == 0:
                ws.cell(row=r, column=5, value=row["modelled"] or "not in the model")
                ws.cell(row=r, column=6, value=row["open"])
            for c in range(1, 7):
                ws.cell(row=r, column=c).alignment = Alignment(wrap_text=True, vertical="top")
            r += 1
    for col, w in zip("ABCDEF", (34, 12, 70, 40, 36, 60)):
        ws.column_dimensions[col].width = w
