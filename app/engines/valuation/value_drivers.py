"""What moves the needle: the company's value drivers, each with its source, established before the forecast.

An analyst does not grow last year's revenue at one rate. They first find what the business sells and why it grows
(volume and price, segments, export share, capacity, customers and revenue per customer, pricing power against
inflation), what its costs turn on (the key inputs such as wheat, sugar, cotton or energy, the share of costs paid in
foreign currency, labour), and what it must invest (the capex cycle, working capital). This module keeps that as one
record:

    rec = record(fin, answers, revenue_build=None, texts=[("Q4 2025 earnings release", text)], industry="Food Processing")
    rec.drivers                  # [Driver(group, kind, name, value, history, share, source, quote)]
    rec.missing                  # what an analyst would want and was not found, in plain words
    spec, why = revenue_build(rec, fin, infl_long=0.054)  # volume x price from the drivers, or (None, what is missing)
    fallback_note(rec)           # the Cover line when revenue falls back to one fading rate

Sources, in order: the drivers the agent researched and passed as answers["value_drivers"] (each with a source), the
revenue_build it passed, sentences read word for word from the documents the build has (results releases, the
research pack's quotes, the user's own words), and the statements themselves (cost of sales, SG&A, capex, D&A and
working capital by year). Nothing is invented: a driver either has a source and a quote or a statement line, or it is
listed as missing.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

GROUPS = ("revenue", "cost", "capital")
REVENUE_KINDS = ("volume", "price", "segment", "export", "geography", "capacity", "utilisation", "customers", "arpu",
                 "stores", "pricing_power", "total")
COST_KINDS = ("input", "fx", "labour", "energy", "cost_ratio")
CAPITAL_KINDS = ("capex", "nwc", "capacity_add", "intensity")
MIN_SOURCE = 12                       # a source says where: a document and a date, not "research"

# the volume and the price each industry reports (research_pack.method_for gives the sentence; these are the words)
VOLUME_WORDS = (r"volumes?|units? sold|packs? sold|packs|tonnes?|tons|kg|litres?|liters?|cases|pieces|square met(?:er|re)s"
                r"|sqm|m2|subscribers?|customers?|users?|orders?|stores?|branches|deliveries|passengers|beds|rooms"
                r"|shipments|carpets?|rugs?")
PRICE_WORDS = (r"rais\w* (?:its |our )?prices?|prices? (?:rose|were raised|increased|went up)|average (?:selling )?price|price per|selling price|asp\b|price increases?|price hikes?|pricing|"
               r"arpu|revenue per|average ticket|basket size|tariffs?")
INPUT_WORDS = (r"wheat|flour|sugar|cocoa|palm oil|edible oil|vegetable oil|oils?|dairy|milk powder|milk|packaging|cotton|"
               r"polypropylene|yarn|polyester|nylon|jute|steel|aluminium|aluminum|copper|resin|paper|pulp|grain|corn|maize"
               r"|coffee|tea|cement clinker|clinker|fertili[sz]er|ammonia|natural gas|electricity|energy|fuel|diesel")
FX_WORDS = r"devaluation|exchange rate|foreign currency|fx\b|dollar[- ]denominated|hard currency|imported|imports"
LABOUR_WORDS = r"labou?r costs?|wages?|salar(?:y|ies)|headcount|minimum wage"
EXPORT_WORDS = r"exports?|export sales|international sales|outside (?:egypt|the country|the kingdom)|overseas|foreign markets?"
CAPACITY_WORDS = r"capacity|utili[sz]ation|production lines?|new lines?|plants?|factor(?:y|ies)"
_PCT = r"(-?\d{1,3}(?:\.\d+)?)\s?(?:%|percent|per cent)"
_NUM = r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"


@dataclass
class Driver:
    group: str                        # revenue | cost | capital
    kind: str                         # volume, price, export, input, fx, capex ...
    name: str
    value: float | None = None        # the latest figure (a rate, a share or an amount, see unit)
    unit: str = ""                    # "pct" | "share" | "m" (currency millions) | "x" | a unit word (m packs, EGP)
    history: dict = field(default_factory=dict)   # {year: value}
    share: float | None = None        # share of revenue (export) or of cost of sales (an input)
    growth: float | None = None       # a forward growth the source gives (volume or price), a rate
    fx_linked: bool | None = None     # an input priced in foreign currency
    source: str = ""
    quote: str = ""
    note: str = ""

    def to_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if v not in (None, "", {}, [])}


@dataclass
class DriverRecord:
    drivers: list = field(default_factory=list)
    missing: list = field(default_factory=list)
    method: str = ""                  # the build an analyst uses for this kind of business, in words
    build: str = ""                   # how revenue is built in this model, in words (set by the build)
    revenue_build: dict | None = None

    def of(self, group: str, kind: str | tuple | None = None) -> list:
        kinds = (kind,) if isinstance(kind, str) else kind
        return [d for d in self.drivers if d.group == group and (kinds is None or d.kind in kinds)]

    def to_dict(self) -> dict:
        return {"drivers": [d.to_dict() for d in self.drivers], "missing": list(self.missing), "method": self.method,
                "build": self.build, "revenue_build": self.revenue_build}


# ------------------------------------------------------------------------------------------------ the agent's record
def _f(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(float(v)) else None
    s = str(v).strip().replace(",", "")
    m = re.fullmatch(r"(-?\d+(?:\.\d+)?)\s*(%)?", s)
    if not m:
        return None
    x = float(m.group(1))
    return x / 100 if m.group(2) else x


def _rate(v):
    """A rate given as 0.06, "6%" or 6 (a whole number above 1 read as a percent)."""
    x = _f(v)
    if x is None:
        return None
    return x / 100 if abs(x) > 1.5 and not (isinstance(v, str) and "%" in v) else x


def _history(v) -> dict:
    out = {}
    if isinstance(v, dict):
        for y, x in v.items():
            m = re.search(r"(19|20)\d\d", str(y))
            fx = _f(x)
            if m and fx is not None:
                out[int(m.group(0))] = fx
    return dict(sorted(out.items()))


_COST_HINT = r"costs?|wheat|flour|sugar|cocoa|oil|dairy|milk|packaging|labou?r|wages?|salar|input|raw material|cogs|opex|expense"
_CAPITAL_HINT = r"capex|capital|plant|capacity|lines?|factor(?:y|ies)|working capital|inventory|receivable|payable|d&a|depreciation"


def _coerce(v):
    """0.0.33: the shapes a model actually sends, made into {"revenue": [...], "cost": [...], "capital": [...]}: a
    JSON string, a flat list of drivers (each placed by its "group" / "type" / "category", else by its name), or the
    groups under a wrapper key. Anything else is returned as it came, for clean() to explain."""
    import json
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            return v
    if isinstance(v, dict) and not any(g in v for g in GROUPS):
        inner = [x for x in v.values() if isinstance(x, (dict, list))]
        if len(inner) == 1:
            return _coerce(inner[0])
    if isinstance(v, list):
        out: dict = {}
        for it in v:
            if not isinstance(it, dict):
                continue
            g = str(it.get("group") or it.get("type") or it.get("category") or "").strip().lower()
            if g not in GROUPS:
                g = next((x for x in GROUPS if x in g), "")
            if not g:
                n = str(it.get("name") or "").lower()
                g = "cost" if re.search(_COST_HINT, n) else "capital" if re.search(_CAPITAL_HINT, n) else "revenue"
            out.setdefault(g, []).append(it)
        return out
    return v


def clean(v) -> tuple[dict | None, str]:
    """answers["value_drivers"] checked: ({"revenue": [...], "cost": [...], "capital": [...]}, "") or (None, why).
    Each item: {"name", "kind", "value" | "history" | "share" | "growth", "unit", "source"}; an item without a source
    of at least a document and a date is set aside, and the reason says which."""
    v = _coerce(v)
    if not isinstance(v, dict):
        return None, "value_drivers must be an object: {\"revenue\": [...], \"cost\": [...], \"capital\": [...]}"
    out, bad = {}, []
    for g in GROUPS:
        items = v.get(g) or []
        if isinstance(items, dict):
            items = [items]
        if not isinstance(items, list):
            bad.append(f"{g} must be a list")
            continue
        keep = []
        for it in items:
            if not isinstance(it, dict):
                continue
            name = str(it.get("name") or "").strip()
            src = str(it.get("source") or "").strip()
            if not name:
                bad.append(f"a {g} driver has no name")
                continue
            if len(src) < MIN_SOURCE:
                bad.append(f"{g} driver {name!r} needs a source (document, page or link, date)")
                continue
            hist = _history(it.get("history"))
            val, share, gr = _f(it.get("value")), _rate(it.get("share")), _rate(it.get("growth"))
            if val is None and not hist and share is None and gr is None:
                bad.append(f"{g} driver {name!r} needs a figure: value, history by year, share or growth")
                continue
            if share is not None and not 0 <= share <= 1:
                bad.append(f"{g} driver {name!r}: share {share} is not between 0 and 1")
                continue
            if gr is not None and not -0.5 < gr < 1.0:
                bad.append(f"{g} driver {name!r}: growth {gr} is not a rate between -50% and 100%")
                continue
            kind = str(it.get("kind") or "").strip().lower() or _kind_of(g, name)
            keep.append({"name": name[:80], "kind": kind, "value": val, "history": hist, "share": share,
                         "growth": gr, "unit": str(it.get("unit") or "")[:30], "source": src[:300],
                         "fx_linked": it.get("fx_linked") if isinstance(it.get("fx_linked"), bool) else None,
                         "quote": str(it.get("quote") or "")[:400]})
        if keep:
            out[g] = keep
    if not out:
        return None, "; ".join(bad) or "value_drivers holds no driver"
    if bad:
        out["_set_aside"] = bad
    return out, ""


def _kind_of(group: str, name: str) -> str:
    n = name.lower()
    if group == "revenue":
        for k, rx in (("price", PRICE_WORDS), ("export", EXPORT_WORDS), ("capacity", CAPACITY_WORDS),
                      ("volume", VOLUME_WORDS)):
            if re.search(rx, n):
                return k
        return "segment"
    if group == "cost":
        for k, rx in (("fx", FX_WORDS), ("labour", LABOUR_WORDS), ("energy", r"energy|electricity|gas|fuel|diesel")):
            if re.search(rx, n):
                return k
        return "input"
    return "capex" if re.search(r"capex|capital expenditure|lines?|plant|capacity", n) else "nwc" \
        if re.search(r"working capital|inventory|receivable|payable", n) else "intensity"


# ------------------------------------------------------------------------------------------------ reading documents
def _sentences(text: str):
    for s in re.split(r"(?<=[.!?])\s+|\n{2,}|•", text or ""):
        s = " ".join(s.split())
        if 20 <= len(s) <= 600:
            yield s


def read_text(text: str, source: str) -> list:
    """Driver sentences read word for word from a document: volume, price and pricing power, export share, capacity,
    input costs, currency exposure and labour. Each keeps the sentence as its quote and the first figure it carries."""
    out, seen = [], set()
    for s in _sentences(text):
        low = s.lower()
        hits = []
        if re.search(r"\b(" + PRICE_WORDS + r")", low) and re.search(_PCT + "|" + _NUM, low):
            hits.append(("revenue", "price", "Price and pricing power"))
        if re.search(r"\b(" + VOLUME_WORDS + r")\b", low) and re.search(r"\b(grew|rose|increased|declined|fell|up|down|sold|"
                                                                          r"volumes?)\b", low) and re.search(_PCT + "|" + _NUM, low):
            hits.append(("revenue", "volume", "Volume"))
        m_exp = re.search(r"\b(" + EXPORT_WORDS + r")\b[^.%]{0,80}?" + _PCT, low)
        if m_exp:
            hits.append(("revenue", "export", "Export share of revenue"))
        if re.search(r"\b(" + CAPACITY_WORDS + r")\b", low) and re.search(_PCT + "|" + _NUM, low):
            hits.append(("capital" if re.search(r"new|add|expan|invest|capex|commission", low) else "revenue",
                         "capacity_add" if re.search(r"new|add|expan|invest|capex|commission", low) else "capacity",
                         "Capacity"))
        m_in = re.search(r"\b(" + INPUT_WORDS + r")\b", low)
        if m_in and re.search(r"cost|price|prices|inflation|input|raw material|commodit", low):
            hits.append(("cost", "energy" if re.search(r"energy|electricity|gas|fuel|diesel", m_in.group(1)) else "input",
                         m_in.group(1).capitalize()))
        if re.search(r"\b(" + FX_WORDS + r")", low) and re.search(r"cost|margin|import|raw|input|price", low):
            hits.append(("cost", "fx", "Foreign currency exposure of costs"))
        if re.search(r"\b(" + LABOUR_WORDS + r")\b", low):
            hits.append(("cost", "labour", "Labour cost"))
        words = {"price": PRICE_WORDS, "volume": VOLUME_WORDS, "export": EXPORT_WORDS, "capacity": CAPACITY_WORDS,
                 "capacity_add": CAPACITY_WORDS, "input": INPUT_WORDS, "energy": INPUT_WORDS, "fx": FX_WORDS,
                 "labour": LABOUR_WORDS}
        pcts = [(m.start(), float(m.group(1)) / 100, m.end()) for m in re.finditer(_PCT, low)]
        for g, k, name in hits:
            key = (g, k, name, s[:80])
            if key in seen:
                continue
            seen.add(key)
            kw = re.search(r"\b(" + words[k] + r")", low)
            at = kw.start() if kw else 0
            near = min(pcts, key=lambda x: abs(x[0] - at)) if pcts else None   # the figure nearest the driver's word
            val = near[1] if near else None
            share = growth = None
            tail = low[near[2]:near[2] + 40] if near else ""
            if k == "export" and m_exp:
                share = val = float(m_exp.group(2)) / 100
            elif k in ("input", "energy", "fx", "labour") and near and re.match(
                    r"\s*of\s+(?:the\s+)?(?:cost|cogs|raw|input|material|total cost|spend|purchas)", tail):
                share = val
            elif k == "volume" and near and (pk := re.search(r"\b(" + PRICE_WORDS + r")", low)) and \
                    abs(pk.start() - near[0]) < abs(at - near[0]):
                val = None                                  # that figure is the price's, not the volume's
            elif k in ("price", "volume") and near and re.search(r"rais|increas|grew|rose|up|declin|fell|down|cut|by",
                                                                low[max(0, near[0] - 40):near[0]]):
                growth = -val if re.search(r"declin|fell|down|cut", low[max(0, near[0] - 40):near[0]]) else val
            unit = "pct" if val is not None else ""
            if k == "volume" and growth is None:            # a volume itself: "3.8 billion packs"
                mv = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*(billion|bn|million|mn|m|thousand|k)\b\s+([a-z]+)", low)
                if mv:
                    mult = {"billion": 1e3, "bn": 1e3, "million": 1, "mn": 1, "m": 1, "thousand": 1e-3, "k": 1e-3}
                    val, unit = float(mv.group(1).replace(",", "")) * mult[mv.group(2)], f"m {mv.group(3)}"
            out.append(Driver(g, k, name, value=val, unit=unit, share=share, growth=growth, source=source[:300],
                              quote=s[:400]))
    return out


# ------------------------------------------------------------------------------------------------ the statements
def _m(fin, key, y):
    v = fin.value(key, y)
    return None if v is None else abs(v) * fin.scale / 1e6


def from_statements(fin) -> list:
    """Cost and capital drivers the statements themselves show, year by year: cost of sales and SG&A as shares of
    revenue (with the gross margin they leave), capex against revenue and against D&A, and trade working capital."""
    out = []
    yrs = list(fin.years)
    src = "Statements (Historicals tab), FY" + (f"{yrs[0]}-FY{yrs[-1]}" if len(yrs) > 1 else str(yrs[0]) if yrs else "")

    def series(num, den=("revenue",), fn=None):
        h = {}
        for y in yrs:
            rv = sum(_m(fin, k, y) or 0 for k in den)
            if num == "nwc":
                parts = [_m(fin, k, y) for k in ("receivables", "inventory", "payables")]
                if None in parts:
                    continue
                n = parts[0] + parts[1] - parts[2]
            else:
                n = _m(fin, num, y)
            if n is None or not rv:
                continue
            h[y] = (fn(n, rv) if fn else n / rv)
        return h
    for key, name, kind, group in (("cogs", "Cost of sales / revenue", "cost_ratio", "cost"),
                                   ("sga", "SG&A / revenue", "cost_ratio", "cost"),
                                   ("capex", "Capex / revenue", "capex", "capital"),
                                   ("nwc", "Trade working capital / revenue", "nwc", "capital")):
        h = series(key)
        if h:
            out.append(Driver(group, kind, name, value=h[max(h)], unit="share", history=h, source=src))
    h = series("capex", ("da",))
    if h:
        out.append(Driver("capital", "intensity", "Capex / D&A (above 1: building capacity)", value=h[max(h)], unit="x",
                          history=h, source=src))
    if "revenue" in fin.cells and len(yrs) > 1:
        g = {}
        for a, b in zip(yrs, yrs[1:]):
            r0, r1 = _m(fin, "revenue", a), _m(fin, "revenue", b)
            if r0 and r1:
                g[b] = r1 / r0 - 1
        if g:
            out.append(Driver("revenue", "total", "Reported revenue growth (inflation included)", value=g[max(g)],
                              unit="pct", history=g, source=src))
    return out


# ------------------------------------------------------------------------------------------------ the record
def record(fin, answers: dict | None = None, revenue_build: dict | None = None, texts=(), industry: str = "",
           company: str = "") -> DriverRecord:
    """Every driver the build can source, and the gaps an analyst would chase."""
    from engines.valuation import research_pack as RP          # read only: the method sentence per industry
    rec = DriverRecord(method=RP.method_for(industry or "", company or ""))
    vd = (answers or {}).get("value_drivers")
    if isinstance(vd, dict):
        for g in GROUPS:
            for it in vd.get(g) or []:
                if isinstance(it, dict):
                    rec.drivers.append(Driver(g, it.get("kind") or _kind_of(g, it.get("name", "")), it.get("name", ""),
                                              value=it.get("value"), unit=it.get("unit") or "",
                                              history=dict(it.get("history") or {}), share=it.get("share"),
                                              growth=it.get("growth"), fx_linked=it.get("fx_linked"),
                                              source=it.get("source") or "", quote=it.get("quote") or ""))
    if isinstance(revenue_build, dict) and (revenue_build.get("volume") or revenue_build.get("segments")):
        for s in revenue_build.get("segments") or []:
            rec.drivers.append(Driver("revenue", "segment", str(s.get("name")), value=s.get("revenue_m"), unit="m",
                                      growth=(1 + float(s.get("volume_growth") or 0)) * (1 + float(s.get("price_growth") or 0)) - 1,
                                      source=str(s.get("source") or "")))
        if revenue_build.get("volume") and not revenue_build.get("segments"):
            rec.drivers.append(Driver("revenue", "volume", str(revenue_build.get("volume_label") or "Volume"),
                                      value=_f(revenue_build.get("volume")), growth=_rate(revenue_build.get("volume_growth")),
                                      source=str(revenue_build.get("volume_source") or revenue_build.get("source") or "")))
            rec.drivers.append(Driver("revenue", "price", str(revenue_build.get("price_label") or "Revenue per unit"),
                                      growth=_rate(revenue_build.get("price_growth")),
                                      source=str(revenue_build.get("price_source") or revenue_build.get("source") or "")))
    for src, text in texts or ():
        for d in read_text(text or "", src):
            if not any(x.group == d.group and x.kind == d.kind and x.quote == d.quote for x in rec.drivers):
                rec.drivers.append(d)
    rec.drivers += from_statements(fin)
    has = lambda g, k: any(d.group == g and d.kind in ((k,) if isinstance(k, str) else k)  # noqa: E731
                           and (d.history or d.value is not None or d.growth is not None or d.share is not None)
                           for d in rec.drivers if d.source)
    sourced_rev = [d for d in rec.of("revenue") if d.kind != "total"]
    if not (has("revenue", "volume") and has("revenue", ("price", "pricing_power"))) and not has("revenue", "segment"):
        rec.missing.append("the revenue drivers: volume and price per unit (or each reported segment's revenue) by year, "
                           f"with their source ({rec.method})")
    if not has("revenue", ("export", "geography")) and not sourced_rev:
        rec.missing.append("where revenue is earned (export or foreign share), which sets the currency exposure")
    if not has("cost", ("input", "energy")):
        rec.missing.append("the key input costs and their share of cost of sales (for example wheat, sugar, cotton, "
                           "energy)")
    if not has("cost", "fx"):
        rec.missing.append("the share of costs paid in foreign currency or imported")
    if not has("capital", ("capex", "capacity_add")):
        rec.missing.append("the capex plan (new capacity, maintenance)")
    return rec


def _volume_price(rec: DriverRecord, fin):
    """(volume driver, price driver or None) with a history that reaches the statements' years."""
    vols = [d for d in rec.of("revenue", ("volume", "customers", "stores")) if d.source and (d.history or d.value)]
    prices = [d for d in rec.of("revenue", ("price", "arpu", "pricing_power")) if d.source]
    vols.sort(key=lambda d: (-len(d.history), d.history and -max(d.history) or 0))
    return (vols[0] if vols else None), (prices[0] if prices else None)


def _last_at(h: dict, year: int):
    ys = [y for y in h if y <= year]
    return (max(ys), h[max(ys)]) if ys else (None, None)


def _growths(h: dict) -> dict:
    ys = sorted(h)
    return {b: h[b] / h[a] - 1 for a, b in zip(ys, ys[1:]) if h[a] and b - a == 1}


def revenue_build(rec: DriverRecord, fin, infl_long: float | None = None) -> tuple[dict | None, str]:
    """A volume x price build from the sourced drivers: the last actual year's volume (the price is revenue / volume,
    so it ties to the reported revenue), volume growth from the source or the median of the last three years, and
    price growth from the source or last year's price per unit (revenue / volume), fading to long-run inflation by the
    last forecast year. (None, what is missing) when the drivers do not allow it."""
    vol, price = _volume_price(rec, fin)
    if vol is None:
        return None, "no volume driver with a source was found"
    last = fin.years[-1]
    yv, v_last = _last_at(vol.history, last) if vol.history else (last, _f(vol.value))
    if not v_last or v_last <= 0:
        return None, f"{vol.name}: no volume for FY{last} or before"
    if yv is not None and yv < last - 1:
        return None, f"{vol.name}: the latest volume is FY{yv}, more than a year before the statements' FY{last}"
    rev_hist = {y: _m(fin, "revenue", y) for y in fin.years if _m(fin, "revenue", y)}
    vg_hist = _growths(vol.history)
    if vol.growth is not None:
        vg, vsrc = vol.growth, vol.source
    elif vg_hist:
        last3 = [vg_hist[y] for y in sorted(vg_hist)[-3:]]
        vg = sorted(last3)[len(last3) // 2]
        vsrc = f"{vol.source}: median of the last {len(last3)} years' volume growth ({', '.join(f'{x:.1%}' for x in last3)})"
    else:
        return None, f"{vol.name}: one year of volume and no growth from the source"
    vg = max(-0.10, min(0.20, vg))
    carried = ""
    if yv is not None and yv < last:                # the volume a year behind the statements: carried at its growth
        v_last *= 1 + vg
        carried = f" FY{last} volume carried from FY{yv} at {vg:.1%}."
    # price per unit, year by year: revenue / volume (ties to the statements), else the price driver's own history
    p_hist = {y: rev_hist[y] / vol.history[y] for y in vol.history if y in rev_hist and vol.history[y]}
    pg_hist = _growths(p_hist) or (_growths(price.history) if price and price.history else {})
    if price is not None and price.growth is not None:
        pg, psrc = price.growth, price.source
    elif pg_hist:
        y_ = max(pg_hist)
        pg = pg_hist[y_]
        psrc = (f"Revenue / {vol.name.lower()}, FY{y_} against FY{y_ - 1} ({pg:.1%}), "
                + (f"cross-checked with {price.name} ({price.source})" if price else f"from {vol.source}"))
    else:
        return None, f"{vol.name}: no price per unit growth could be read (give the price driver with its growth)"
    pg = max(-0.25, min(0.45, pg))
    spec = {"volume": round(v_last, 6), "volume_growth": round(vg, 6), "price_growth": round(pg, 6),
            "volume_label": (vol.name + (f" ({vol.unit})" if vol.unit and vol.unit not in vol.name else ""))[:60],
            "price_label": ((price.name if price else "Revenue per unit") + " (revenue / volume)")[:60],
            "volume_source": vsrc[:400], "price_source": psrc[:400],
            "rationale": ("Built from the value drivers: volume x price per unit. "
                          + (f"Price growth fades to long-run inflation ({infl_long:.1%}) and volume to the real "
                             "growth left in terminal growth, so the two reach terminal growth together. "
                             if infl_long is not None else "")
                          + f"Volume FY{yv}: {vol.history.get(yv, v_last):,.1f}" + (f" ({vol.unit})" if vol.unit else "")
                          + "." + carried)[:400],
            "_from": "value_drivers"}
    if infl_long is not None:
        spec["price_growth_end"] = round(float(infl_long), 6)
    rec.revenue_build = spec
    return spec, ""


def fallback_note(rec: DriverRecord) -> str:
    """The Cover line when revenue is one fading rate: what was missing, and what would replace it."""
    miss = [m for m in rec.missing if m.startswith("the revenue drivers")] or rec.missing[:1]
    return ("Revenue is last year's grown at one rate that fades to terminal growth, not built from its drivers: "
            + ("; ".join(miss) if miss else "no driver could be sourced") + " was not found. Research them and pass "
            "them as answers value_drivers (revenue: volume and price by year, or segments; cost: the key inputs and "
            "their share of cost of sales; each with its source) or as revenue_build, and the forecast is rebuilt "
            "from them.")


# ------------------------------------------------------------------------------------------------ the workbook tab
def write_sheet(wb, rec: DriverRecord, cur: str = "", top: list | None = None) -> None:
    """The Value drivers tab: how revenue is built and why, each driver with its figure, history and source, what was
    not found, and (when the tornado ran) the drivers that move the value most."""
    from openpyxl.styles import Alignment, Font
    from engines.sheets import builder as B
    if "Value drivers" in wb.sheetnames:
        return
    idx = wb.sheetnames.index("Inputs") + 1 if "Inputs" in wb.sheetnames else len(wb.sheetnames)
    ws = wb.create_sheet("Value drivers", idx)
    B.title(ws, "Value drivers: what moves the needle, each with its source", 1)
    ws["A2"] = ("Established before the forecast. Revenue: " + (rec.build or "see the Inputs tab") + ". Analyst's method "
                "for this kind of business: " + (rec.method or "volume x price") + ".")
    ws["A2"].alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "B4"
    r = 4
    if top:
        B.section(ws, r, "The drivers that move the value most (Driver tornado tab: value per share at each end of its range)", 6)
        r += 1
        B.header(ws, r, ["Driver", "Range tried", "Value per share, low", "Value per share, high", "Swing", "Rank"])
        r += 1
        for i, t in enumerate(top, 1):
            ws.cell(row=r, column=1, value=t["label"])
            ws.cell(row=r, column=2, value=t["range_text"])
            for col, key, fmt in ((3, "low_ref", "usd2"), (4, "high_ref", "usd2"), (5, "swing_ref", "usd2")):
                if t.get(key):
                    B._f(ws, f"{'ABCDEF'[col - 1]}{r}", f"={t[key]}", fmt)
            ws.cell(row=r, column=6, value=f"Rank {i}")
            r += 1
        r += 1
    for g, title_ in (("revenue", "Revenue drivers"), ("cost", "Cost drivers"), ("capital", "Capital drivers")):
        ds = rec.of(g)
        B.section(ws, r, title_, 6)
        r += 1
        B.header(ws, r, ["Driver", "Latest", "History (by year)", "Share / growth", "Source", "Quote"])
        r += 1
        if not ds:
            ws.cell(row=r, column=1, value="None found")
            r += 1
        for d in ds:
            ws.cell(row=r, column=1, value=d.name)
            if isinstance(d.value, (int, float)):
                B.input_cell(ws, f"B{r}", float(d.value),            # a researched figure: an input, its source beside
                             "pct" if d.unit in ("pct", "share") else "x" if d.unit == "x" else "num")
            hist = ", ".join(f"FY{y}: " + (f"{v:.1%}" if d.unit in ("pct", "share") else f"{v:,.2f}")
                             for y, v in sorted(d.history.items()))
            ws.cell(row=r, column=3, value=hist or None)
            sg = []
            if d.share is not None:
                sg.append(f"share {d.share:.0%}")
            if d.growth is not None:
                sg.append(f"growth {d.growth:.1%}")
            if d.fx_linked:
                sg.append("priced in foreign currency")
            ws.cell(row=r, column=4, value=", ".join(sg) or None)
            ws.cell(row=r, column=5, value=d.source or None)
            ws.cell(row=r, column=6, value=d.quote or None)
            for col in (3, 5, 6):
                ws.cell(row=r, column=col).alignment = Alignment(wrap_text=True, vertical="top")
            r += 1
        r += 1
    if rec.missing:
        B.section(ws, r, "Not found: what an analyst would want and the sources did not give", 6)
        r += 1
        for m in rec.missing:
            ws.cell(row=r, column=1, value=m).font = Font(name=B.FONT, color="B54708")
            r += 1
    for col, w in zip("ABCDEF", (46, 14, 40, 22, 44, 70)):
        ws.column_dimensions[col].width = w
    _ = cur
