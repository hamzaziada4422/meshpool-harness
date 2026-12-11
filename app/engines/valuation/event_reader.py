"""Corporate events and value drivers read from one sentence of a release or a news page, for any company and market.

General patterns only: no company, country or source names. What a sentence can carry:

- acquisitions and stakes ("agreed to acquire up to 60% of X", "completed the acquisition of 100% of X for GBP 3.3 bn"),
  disposals and demergers ("completed the sale of X to Y", "demerger of its X business into Y"), holdings ("owns 51%
  of X"), minority buyouts (corporate_events.read_text), new debt in any currency ("issued EUR 2.5 billion of bonds",
  "$10 billion of senior notes", "a $25M loan from IFC"), equity raises and buybacks, new plants and countries;
- value drivers the generic driver reader misses: like-for-like and organic sales, volume growth, price and price/mix,
  named input costs, a lender's margin and loan growth, indirect-tax and regulated-price changes, currency effects.

Each event is a dict corporate_events.clean takes ({type, entity, stake_after, amount_m, currency, counterparty,
note}); each driver a dict value_drivers.clean takes ({group, kind, name, value | growth, unit, quote}).
"""
from __future__ import annotations

import re
import unicodedata

FIRM_WORDS = {"the", "inc", "corp", "corporation", "co", "company", "plc", "ltd", "limited", "llc", "group", "holding",
              "holdings", "sa", "ag", "nv", "se", "spa", "as", "a/s", "sae", "s.a.e", "pjsc", "psc", "bhd", "tbk", "ab",
              "asa", "oyj", "kk", "pt", "of", "and", "&", "for", "private", "pvt", "pte", "gmbh", "bv", "srl", "sarl"}
SECTOR_WORDS = {"industries", "industry", "international", "food", "foods", "bank", "banking", "financial", "energy",
                "telecom", "communications", "services", "products", "systems", "technologies", "technology",
                "resources", "properties", "real", "estate", "insurance", "capital", "investments", "global"}
_SYM = {"$": "USD", "us$": "USD", "€": "EUR", "£": "GBP", "₹": "INR", "rs": "INR", "rs.": "INR", "¥": "JPY"}
_SCALE = {"billion": 1000.0, "bn": 1000.0, "b": 1000.0, "million": 1.0, "mn": 1.0, "m": 1.0, "crore": 10.0, "cr": 10.0,
          "lakh": 0.1, "thousand": 0.001, "k": 0.001}
AMOUNT = re.compile(r"(?P<cur>US\$|[$€£₹¥]|Rs\.?|\b[A-Z]{3}\b)\s?(?P<num>\d[\d,]*(?:\.\d+)?)\s?"
                    r"(?P<scale>billion|bn|million|mn|crore|cr|lakh|thousand|[mbk])?\b")
PCT = r"(\d{1,3}(?:\.\d+)?)\s?%"
_ENT = r"(?P<ent>(?-i:[A-Z])[^,;()]*?)"
_ENT_END = r"(?=\s+(?:for|from|through|via|in a|in an|at|to|by|which|who|based|as|on|under|with|into)\b|[,;.(]|$)"
_CUT = re.compile(r"\s+(?:and|while|with|which|who|based|for|from|through|via|into|to)\s.*$")


def fold(s: str) -> str:
    """Accents off and lower case: "Nestlé" and "Nestle" are the same name on a page."""
    return "".join(c for c in unicodedata.normalize("NFKD", s or "") if not unicodedata.combining(c)).lower()


def name_words(company: str) -> list:
    return [w for w in re.findall(r"[a-z0-9][a-z0-9'-]*", fold(company)) if w not in FIRM_WORDS]


def name_tokens(company: str) -> list:
    """The words that tell this company from others: its name without legal forms and generic sector words (both
    kept when nothing else is left)."""
    words = name_words(company)
    strong = [w for w in words if w not in SECTOR_WORDS and len(w) >= 3]
    return (strong or [w for w in words if len(w) >= 3] or words)[:3]


def acronyms(company: str) -> set:
    """Short forms a company goes by: initials of its name, with and without a legal form's letter ("HUL")."""
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z'-]*", company or "") if w.lower() not in ("the", "of", "and", "&")]
    core = "".join(w[0] for w in words if w.lower() not in FIRM_WORDS).lower()
    out = set()
    if len(core) >= 2:
        out |= {core + x for x in ("", "l", "c", "plc", "g")} if len(core) >= 2 else set()
    return {a for a in out if len(a) >= 3}


def mentions(text: str, company: str, ticker_forms: list = (), short: tuple = ()) -> bool:
    """The text names the company: every distinctive word of its name, a short form of it (its initials, or the name
    its own web site goes by, learnt per run: "Aramco" for "Saudi Aramco"), or its ticker."""
    t = fold(text)
    if any(re.search(rf"\b{re.escape(w)}\b", t) for w in short):
        return True
    toks = name_tokens(company)
    if toks and all(re.search(rf"\b{re.escape(w)}", t) for w in toks[:2]):
        return True
    if any(re.search(rf"\b{re.escape(a)}\b", t) for a in acronyms(company)):
        return True
    return any(f and fold(f) in t for f in ticker_forms)


def namesake(text: str, company: str) -> str:
    """Another firm sharing the company's first word, when the page is about it: most mentions of the word are that
    other name ("Vodafone Idea raised ... Vodafone Idea issued"). A subsidiary named once beside the company is not."""
    toks = name_tokens(company)
    if not toks:
        return ""
    first = toks[0]
    own = set(name_words(company))
    hits = [m for m in re.finditer(rf"\b{re.escape(first)}\b", fold(text))]
    if not hits:
        return ""
    others: dict = {}
    raw = unicodedata.normalize("NFKD", text or "")
    for m in re.finditer(rf"(?i)\b{re.escape(first)}\b(?:'s)?\s+((?-i:[A-Z])[\w'-]+)", raw):
        w = m.group(1)
        if fold(w) in own or fold(w) in FIRM_WORDS or w.isupper() and len(w) <= 3:
            continue
        others[w] = others.get(w, 0) + 1
    if not others:
        return ""
    w, n = max(others.items(), key=lambda kv: kv[1])
    return f"{first.title()} {w}" if n * 2 > len(hits) else ""


def amount(s: str):
    """(amount in millions, currency) of the first money figure in a sentence, or (None, "")."""
    for m in AMOUNT.finditer(s or ""):
        cur = m.group("cur")
        code = _SYM.get(cur.lower(), cur.upper() if re.fullmatch(r"[A-Z]{3}", cur) else "")
        if not code or code in ("THE", "AND", "FOR", "CEO", "CFO", "IPO", "EPS", "GDP", "NIM"):
            continue
        v = float(m.group("num").replace(",", ""))
        sc = (m.group("scale") or "").lower()
        if sc:
            v *= _SCALE.get(sc, 1.0)
        elif v >= 1e5:
            v /= 1e6
        else:
            continue                                     # a bare small number with a currency: a price, not a deal
        return round(v, 3), code
    return None, ""


def _clean_entity(e: str) -> str:
    e = re.sub(r"^(?:the|its|a|an)\s+", "", (e or "").strip(" ,.;:'\""), flags=re.I)
    e2 = _CUT.sub("", e)
    return (e2 if len(e2) >= 3 else e).strip(" ,.;:")[:120]


def _pct(m, k="pct"):
    try:
        return float(m.group(k)) / 100 if m and m.group(k) else None
    except (IndexError, TypeError):
        return None


_ACQ = re.compile(r"(?i)\b(?:acqui(?:r\w*|sitions?)|buy(?:s|ing)?|bought|purchas\w*|takeover)\s+(?:of\s+)?"
                  r"(?:(?:a|an|the|its|up to|approximately|about|an additional)\s+)*"
                  r"(?:(?P<pct>\d{1,3}(?:\.\d+)?)\s?%\s+(?:equity\s+|economic\s+)?(?:stake\s+|interest\s+|shareholding\s+)?(?:in|of)\s+)?"
                  + _ENT + _ENT_END)
_TAKE = re.compile(r"(?i)\b(?:tak\w*|tak(?:es|en)\s+up|subscrib\w*\s+(?:for|to))\s+(?:a|an)\s+(?:additional\s+)?(?P<pct>\d{1,3}"
                   r"(?:\.\d+)?)\s?%\s+(?:equity\s+)?(?:stake|interest|shareholding)\s+in\s+" + _ENT + _ENT_END)
_SALE = re.compile(r"(?i)\b(?:sale|disposal|divestment|divestiture)\s+of\s+(?:(?:its|a|the)\s+)?"
                   r"(?:(?P<pct>\d{1,3}(?:\.\d+)?)\s?%\s+(?:stake\s+)?(?:in|of)\s+)?" + _ENT + r"(?:\s+to\s+(?P<cp>(?-i:[A-Z])[^,;.]*?))?" + _ENT_END)
_SOLD = re.compile(r"(?i)\b(?:sold|sells|divested)\s+(?:its\s+)?(?:(?P<pct>\d{1,3}(?:\.\d+)?)\s?%\s+(?:stake\s+)?(?:in|of)\s+)?"
                   + _ENT + r"\s+to\s+(?P<cp>(?-i:[A-Z])[^,;.]*?)" + _ENT_END)
_DEMERGE = re.compile(r"(?i)\b(?:demerger|spin-?off|separation|carve-?out)\s+of\s+(?:its\s+|the\s+)?(?P<ent>[^,;.]+?)"
                      r"(?:\s+(?:business|unit|division|segment))?(?:\s+into\s+(?:a\s+)?(?:separate\s+)?(?:listed\s+)?"
                      r"(?:company|entity)?,?\s*(?P<cp>(?-i:[A-Z])[^,;.]*?))?(?=[,;.]|$)")
_OWNS = re.compile(r"(?i)\b(?:owns?|holds?|will own|will hold)\s+(?:a\s+)?(?P<pct>\d{1,3}(?:\.\d+)?)\s?%\s+(?:stake\s+)?(?:in|of)\s+" + _ENT + _ENT_END)
_DEBT = re.compile(r"(?i)\b(senior notes|notes|bonds?|eurobonds?|sukuk|term loan|loan|credit facility|facility|debentures?|"
                   r"commercial paper)\b")
_DEBT_VERB = re.compile(r"(?i)\b(issu\w*|pric\w*|rais\w*|took|takes?|taking|sign\w*|secur\w*|obtain\w*|borrow\w*|fund\w*|"
                        r"placed|arranged|refinanc\w*)\b")
_LENDER = re.compile(r"\bfrom\s+(?:the\s+)?([A-Z][\w&.-]*(?:\s+[A-Z][\w&.-]*){0,4})")
_BUYBACK = re.compile(r"(?i)\b(?:share\s+)?(?:buy-?backs?|repurchas\w+)\b")
_EQUITY = re.compile(r"(?i)\b(rights issue|follow-on (?:public )?offer\w*|share offering|share placement|placing of new shares|"
                     r"capital increase|issued new shares|initial public offering)\b")
_PLANT = re.compile(r"(?i)\b(?:production (?:started|began|commenced)|inaugurat\w+|opened|commission\w+|new (?:plant|factory|"
                    r"production line|facility|warehouse|distribution cent(?:er|re))|enter\w* (?:the )?[A-Z]\w+ market)")


def read_events(sentence: str, company: str = "", source: str = "", date: str = "") -> list:
    """The corporate events one sentence states, each with the sentence as its note."""
    from . import corporate_events as CE
    s = " ".join((sentence or "").split())
    if not s:
        return []
    out = [dict(e) for e in CE.read_text(s, source, date)]
    have = {e["type"] for e in out}
    own = set(name_words(company))

    def add(typ, ent, **kw):
        at = s.find(ent)
        aka = re.match(r"\s*\(([^)]{2,40})\)", s[at + len(ent):]) if at >= 0 else None
        if aka and not re.search(r"\d|%", aka.group(1)):
            kw.setdefault("aka", aka.group(1).strip())
        ent = _clean_entity(ent)
        if not ent or set(name_words(ent)) <= own and own:
            return                                       # the company itself, not one of its holdings
        out.append({"type": typ, "entity": ent, "note": s[:300], "date": date, "source": source,
                    **{k: v for k, v in kw.items() if v not in (None, "")}})
    amt, cur = amount(s)
    if "minority_buyout" not in have:
        m = _SALE.search(s) or _SOLD.search(s)
        if m:
            add("disposal", m.group("ent"), stake_sold=_pct(m), counterparty=(m.group("cp") or "").strip(),
                consideration_m=amt, currency=cur)
        m = _DEMERGE.search(s)
        if m and not any(e["type"] == "disposal" for e in out):
            add("disposal", m.group("ent"), counterparty=(m.group("cp") or "").strip(), note_kind="demerger")
        m = _ACQ.search(s) or _TAKE.search(s)
        if m and not re.search(r"(?i)'s\s+\d", s[m.start():m.end() + 4]) and not any(e["type"] == "disposal" for e in out):
            p = _pct(m)
            typ = "associate" if p is not None and p < 0.5 else "acquisition"
            add(typ, m.group("ent"), stake_after=p, consideration_m=amt, currency=cur)
        if "associate" not in have and "subsidiary" not in have:
            m = _OWNS.search(s)
            if m:
                p = _pct(m)
                add("associate" if p < 0.5 else "subsidiary", m.group("ent"), stake_after=p)
    if _BUYBACK.search(s) and amt:
        add("other", "Share buyback", amount_m=amt, currency=cur, kind="buyback")
    elif _EQUITY.search(s) and amt:
        add("other", "Equity raise: " + _EQUITY.search(s).group(1), amount_m=amt, currency=cur, kind="equity_raise")
    elif "financing" not in have and _DEBT.search(s) and _DEBT_VERB.search(s) and amt:
        lender = _LENDER.search(s[_DEBT.search(s).start():])
        add("financing", lender.group(1) if lender else _DEBT.search(s).group(1), amount_m=amt, currency=cur)
    if "facility" not in have and _PLANT.search(s):
        add("facility", s[:80])
    for e in out:                                        # entities cut at the first clause
        e["entity"] = _clean_entity(e["entity"])
        if e.get("stake_after") is not None and e["type"] == "acquisition" and e["stake_after"] < 0.5:
            e["type"] = "associate"
    seen, uniq = set(), []
    for e in out:
        k = (e["type"], fold(e["entity"])[:40])
        if k not in seen:
            seen.add(k)
            uniq.append(e)
    return uniq


# ------------------------------------------------------------------------------------------------------ drivers
_DIR_DOWN = re.compile(r"(?i)\b(declin\w*|decreas\w*|fell|fall\w*|down|lower|reduc\w*|cut\w*|contract\w*|drop\w*)\b")
_DIR = r"(?:grew|grow\w*|rose|ris\w*|increas\w*|up|declin\w*|decreas\w*|fell|fall\w*|down|reduc\w*|drop\w*|raised|was|of|by)"


def _signed(s: str, at: int, v: float) -> float:
    return -v if _DIR_DOWN.search(s[max(0, at - 50):at]) else v


def read_drivers(sentence: str) -> list:
    """Value-driver figures in one sentence: like-for-like or organic sales, volume, price or price/mix, a named
    input cost, a lender's margin and loan or deposit growth, an indirect-tax or regulated-price change, a currency
    effect. Each: {group, kind, name, growth | value, unit, quote}."""
    s = " ".join((sentence or "").split())
    low = s.lower()
    out = []

    def add(group, kind, name, **kw):
        out.append({"group": group, "kind": kind, "name": name, "unit": "pct", "quote": s[:400],
                    **{k: (round(v, 6) if isinstance(v, float) else v) for k, v in kw.items() if v is not None}})
    lfl = PCT.replace("(", "(?P<p>", 1)
    m = re.search(r"(?i)\b(?:comparable|like-for-like|same-store|organic|underlying)\b[^.%]{0,60}?\b(?:sales|revenue)\b"
                  r"[^.%]{0,40}?" + _DIR + r"[^.%]{0,20}?" + lfl, s) or \
        re.search(r"(?i)\b(?:sales|revenue)\b[^.%]{0,30}?" + _DIR + r"[^.%]{0,20}?" + lfl
                  + r"[^.]{0,30}\b(?:organic|like-for-like|comparable)", s)
    if m:
        add("revenue", "like_for_like", "Like-for-like sales growth",
            growth=_signed(s, m.start("p"), float(m.group("p")) / 100))
    m = re.search(r"(?i)\bvolumes?\b(?:\s+growth)?[^.%]{0,40}?" + _DIR + r"\s+(?:by\s+)?" + PCT, s)
    if m:
        add("revenue", "volume", "Volume growth", growth=_signed(s, m.start(1), float(m.group(1)) / 100))
    m = re.search(r"(?i)\b(price/mix|price mix|pricing|price growth|prices?|revenue per \w+)\b[^.%]{0,40}?" + PCT, s)
    if m and not re.search(r"(?i)\b(tax|gst|vat|duty|tariff)\b", s):
        add("revenue", "price", "Price and mix", growth=_signed(s, m.start(2), float(m.group(2)) / 100))
    m = re.search(r"(?i)\b(?:average\s+)?(?:realized|realised|selling|average)\s+(?:[a-z]+\s+){0,3}prices?\s+(?:was|were|of|at)\s+"
                  r"(?P<cur>US\$|[$€£₹¥]|[A-Z]{3}\s?)?(?P<v>\d[\d,]*(?:\.\d+)?)\s+per\s+(?P<u>[a-z]+)", s)
    if m:
        cur = _SYM.get((m.group("cur") or "").strip().lower(), (m.group("cur") or "").strip())
        add("revenue", "price", "Realised price", value=float(m.group("v").replace(",", "")),
            unit=f"{cur}/{m.group('u')}".strip("/"))
    m = re.search(r"(?i)\b(production|output|shipments|deliveries|volumes? sold|sales volumes?)\b[^.%]{0,40}?\b(?:was|were|of|"
                  r"averaged|reached|totalled|totaled)\s+(?P<v>\d[\d,]*(?:\.\d+)?)\s*(?P<sc>billion|million|thousand|bn|mn)?\s+"
                  r"(?P<u>[a-z]+(?:\s+(?:of\s+)?[a-z]+){0,4}?(?:\s+per\s+(?:day|year|month))?)\b", s)
    if m and not re.match(r"(?i)(?:percent|per cent|%)", m.group("u")):
        add("revenue", "volume", "Production / volume", value=float(m.group("v").replace(",", "")),
            unit=f"{(m.group('sc') or '').lower()} {m.group('u')}".strip())
    m = re.search(r"(?i)\bnet interest margin\b[^.%]{0,40}?" + PCT, s)
    if m:
        add("revenue", "price", "Net interest margin", value=float(m.group(1)) / 100)
    m = re.search(r"(?i)\b(loans|advances|lending|deposits|financing receivables)\b[^.%]{0,30}?" + _DIR + r"[^.%]{0,20}?" + PCT, s)
    if m:
        add("revenue", "volume", f"{m.group(1).capitalize()} growth", growth=_signed(s, m.start(2), float(m.group(2)) / 100))
    m = re.search(r"(?i)\b([a-z]+(?:\s+[a-z]+)?)\s+(?:costs?|prices?)\b[^.%]{0,40}?(?:raised|rose|increased|up|fell|declined|"
                  r"lowered|added)[^.%]{0,30}?" + PCT, s)
    if m and m.group(1).lower() not in ("the", "input", "our", "its", "selling", "average", "share", "product"):
        add("cost", "input", f"{m.group(1).capitalize()} cost", growth=_signed(s, m.start(2), float(m.group(2)) / 100))
    elif re.search(r"(?i)\binput costs?\b", s) and re.search(PCT, s):
        mm = re.search(PCT, s)
        add("cost", "input", "Input cost", growth=_signed(s, mm.start(), float(mm.group(1)) / 100))
    m = re.search(r"(?i)\b(GST|VAT|sales tax|excise|duty|duties|tariffs?|levy|price caps?|price controls?|regulated prices?)\b", s)
    if m:
        pcts = [float(x) / 100 for x in re.findall(PCT, s)]
        if pcts:
            add("revenue", "price", f"Regulation: {m.group(1)}", value=pcts[-1],
                note=f"{m.group(1)} rate {', '.join(f'{p:.0%}' for p in pcts)}")
    m = re.search(r"(?i)\b(devaluation|depreciation|hyperinflation|exchange rates?|currency|translation)\b", s)
    if m and re.search(PCT, s) and re.search(r"(?i)\b(revenue|sales|cost|margin|import|earnings|profit|debt)\b", low):
        mm = re.search(PCT, s)
        grp = "revenue" if re.search(r"(?i)\b(revenue|sales)\b", s) else "cost"
        add(grp, "fx", "Currency effect", value=_signed(s, mm.start(), float(mm.group(1)) / 100))
    return out


def same_entity(a: dict, b: dict) -> bool:
    """Two reports of one event: the same type and the same name once legal forms are dropped, one name inside the
    other ("SRS Distribution" and "SRS Distribution Inc."), or a name given in brackets ("Uprising Science (Minimalist)")."""
    if a.get("type") != b.get("type"):
        return False

    def names(e):
        out = {" ".join(name_words(e.get("entity", "")))}
        if e.get("aka"):
            out.add(" ".join(name_words(e["aka"])))
        return {n for n in out if n}
    for x in names(a):
        for y in names(b):
            if x == y or re.search(rf"\b{re.escape(x)}\b", y) or re.search(rf"\b{re.escape(y)}\b", x):
                return True
    return False
