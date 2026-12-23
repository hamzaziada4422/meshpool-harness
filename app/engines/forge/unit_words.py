"""What a unit means, however it is written: "$M" is "USD million", "kt" is "thousand tonnes", "£k" is "thousands of pounds".

names(text, unit): does the text say the unit, in any of these ways, and as a unit? A word that only looks like one does
not count: "t" in "site", "second half" for seconds, "by month" for months, "point of sale" for points, "a million users"
for a scale.
glued(text): the places in a text where a line must not end: inside a range, a hyphenated word, or a number and its unit."""
from __future__ import annotations

import re
from functools import lru_cache
from itertools import product

# what each thing may be called. A word before "#" is sure to be the unit wherever it stands; one after it is also a plain
# word ("second", "min", "day"), and counts only on its own between commas or brackets, or beside its scale.
_SCALE = {"hundred": "hundreds#hundred", "thousand": "thousands|ths|'000|’000|000s|1,000s|ألف|آلاف|الاف#k|thousand|000|1,000",
          "lakh": "lakhs#lakh", "million": "mn|mio|millions|مليون|ملايين#million", "crore": "crores|cr#crore",
          "billion": "bn|billions|مليار|مليارات|بليون#billion", "trillion": "tn|trn|trillions|تريليون#trillion"}
_MONEY = {"usd": r"usd|us\$|\$|dollar|dollars|دولار|دولارات|دولارا", "eur": "eur|€|euro|euros|يورو",
          "gbp": "gbp|£|pound sterling|pounds sterling|sterling", "jpy": "jpy|yen", "cny": "cny|rmb|yuan",
          "sar": "sar|sr|saudi riyals|riyal|riyals|ريال|ريالات|ريالا", "aed": "aed|dhs|dirham|dirhams|درهم|دراهم|درهما",
          "egp": "egp|le|e£|egyptian pounds|جنيه|جنيهات|جنيها", "chf": "chf|franc|francs", "inr": "inr|₹|rupee|rupees", "qar": "qar",
          "kwd": "kwd", "omr": "omr", "bhd": "bhd", "jod": "jod", "mad": "mad", "try": "try", "cad": "cad", "aud": "aud",
          "cent": "cents|¢|us cents|us¢"}
_MEASURE = {"tonne": "tonnes|tons|metric tons|metric tonnes|أطنان|طن#tonne|ton|metric ton", "gram": "grams|جرام|غرام#gram",
            "kg": "kg|kgs|kilogram|kilograms|كجم|كيلوغرام|كيلوجرام", "lb": "lb|lbs", "litre": "litres|liters|لتر#litre|liter",
            "metre": "metres|meters|متر#metre|meter", "km": "km|kilometre|kilometres|kilometer|kilometers|كم|كيلومتر|كيلومترات",
            "cm": "cm|centimetres|centimeters", "millimetre": "millimetres|millimeters", "mile": "miles#mile",
            "sqm": "m²|m2|sqm|sq m|sq. m|square metre|square metres|square meter|square meters|متر مربع",
            "sqkm": "km²|km2|sq km|square kilometres|square kilometers", "ha": "ha|hectare|hectares|هكتار",
            "cum": "m³|m3|cubic metre|cubic metres|cubic meter|cubic meters|متر مكعب", "sqft": "sq ft|sq. ft|sqft|ft²|square feet|square foot",
            "barrel": "bbl|bbls|barrels|برميل|براميل#barrel", "tonne-km": "tkm|tonne-km|tonne-kilometres",
            "second": "secs|seconds|ثواني#sec|s|second|ثانية", "minute": "mins|minutes|دقائق#min|minute|دقيقة",
            "hour": "hrs|hours|ساعات#h|hr|hour|ساعة", "day": "days|أيام|ايام#d|day|يوم", "week": "wks|weeks|أسابيع#wk|week|أسبوع",
            "month": "months|أشهر|شهور#mo|month|شهر", "year": "yrs|years|سنوات|أعوام#yr|year|سنة|عام",
            "percent": "%|percent|per cent|percentage|pct|مئة|مائة|نسبة", "point": "pts|points|نقاط#pt|point|نقطة",
            "pp": "pp|ppt|ppts|percentage point|percentage points", "bps": "bp|bps|basis point|basis points",
            "person": "persons|people|pax|أشخاص#person|شخص", "employee": "headcount|employees|موظفين|موظف#employee",
            "fte": "fte|ftes|full-time equivalent|full-time equivalents|full time equivalent|full time equivalents",
            "degree": "°c|degrees celsius", "co2": "co2|co₂|co2e|co₂e|co2eq|carbon dioxide", "times": "#times|مرة|مرات"}
_TIME = {"second", "minute", "hour", "day", "week", "month", "year"}

_IS: dict[str, tuple[str, ...]] = {}                       # every way to write it, in lower case: what it means
_PLAIN: set[str] = set()                                   # the ways that are plain words too
for _group in (_SCALE, _MONEY, _MEASURE):
    for _k, _ways in _group.items():
        for _i, _part in enumerate(_ways.split("#")):
            for _w in (w.replace("\\", "") for w in _part.split("|") if w):
                _IS[_w] = (_k,)
                _PLAIN |= {_w} if _i else set()
_CARBON = ("", "co2", "co2e", "co₂", "co₂e", "co2eq")
for _p, _n in (("", None), ("k", "thousand"), ("m", "million"), ("g", "billion"), ("kilo", "thousand"), ("mega", "million")):
    for _c in _CARBON:                                     # kt, Mt, MtCO2e, tCO2: a scale, tonnes, and of what
        for _w in (("tonnes", "tons") if len(_p) > 1 else ("t",)):
            if _p + _c:
                _IS[_p + _w + _c] = tuple(x for x in (_n, "tonne", "co2" if _c else None) if x)
_IS |= {w + c: (g, "co2") for w, g in (("kg", "kg"), ("g", "gram")) for c in _CARBON[1:]}
for _p, _long in (("", ""), ("k", "kilo"), ("m", "mega"), ("g", "giga"), ("t", "tera")):       # kW and kilowatt, MWh and megawatt-hour
    for _base, _ends in (("wh", ("wh", "watt-hour", "watt-hours", "watt hour", "watt hours", "watthours")), ("w", ("watt", "watts", "w"))):
        for _w in _ends:
            if _p or _w != "w":
                _IS[(_p if len(_w) < 3 else _long) + _w] = (_p + _base,)
_IS |= {"ميغاواط": ("mw",), "ميجاواط": ("mw",), "bcm": ("billion", "cum"), "mcm": ("million", "cum"), "ms": ("ms",), "milliseconds": ("ms",),
        "mph": ("mile", "/hour"), "kph": ("km", "/hour"), "bpd": ("barrel", "/day"), "b/d": ("barrel", "/day"),
        "kbpd": ("thousand", "barrel", "/day"), "kb/d": ("thousand", "barrel", "/day"), "mb/d": ("million", "barrel", "/day"),
        "mbpd": ("million", "barrel", "/day"), "mmbpd": ("million", "barrel", "/day")}
_EITHER = {"m": (("million",), ("metre",)), "t": (("tonne",), ("trillion",)), "b": (("billion",),), "g": (("gram",),), "l": (("litre",),),
           "w": (("w",),), "x": (("times",),), "mm": (("million",), ("millimetre",)), "mt": (("million", "tonne"), ("tonne",)),
           "pounds": (("gbp",), ("lb",)), "pound": (("gbp",), ("lb",)), "¥": (("jpy",), ("cny",))}         # what a short or a double word may stand for
_PLAIN |= set(_EITHER) - {"mt", "pounds", "¥"}
_LETTERS = {"mm", "mt", "m", "t", "b"}
_NAME = {"mad", "try", "le", "sr", "cr"}                   # a currency or a scale only in capitals: "Mad about bread"
_SMALL = {"of", "the", "and", "out", "number", "equivalent", "us", "metric", "saudi", "egyptian", "sterling", "total", "co2"}
_UNDER = {"per", "/", "a", "an", "each", "every", "لكل", "p.a."}
_BY = {"by", "over", "across", "during", "after", "before", "within", "through", "between", "since", "until", "last", "next", "حسب",
       "خلال", "بعد", "قبل", "بحسب"}                       # "by days of delay": what it is split by, not what it is in
_SIGN = r"US\$|US¢|E£|[$€£¥₹¢]"
_CODE = "|".join(k.upper() for k in _MONEY if k != "cent") + "|RMB|SR"
_PHRASES = sorted((k for k in _IS if re.search(r"[\s\-/.]", k)), key=len, reverse=True)
_TOKEN = re.compile(rf"(?i)(?<!\w)(?:{'|'.join(re.escape(p) for p in _PHRASES)})(?![\w])|(?<!\w)p\.a\.|{_SIGN}|%|°C|['’]000|"
                    r"(?<![\d.,])1,000s?(?![\w,])|\d[\d.,]*(?=[^\W\d_]*(?:\W|$))(?<=\d)(?!\w)|/|[,،;؛:()\[\]|]|(?<=\s)[-\u2013\u2014](?=\s)|"
                    r"[^\W_]+(?:[-'’][^\W_]+)*")
_STOP = re.compile(r"[,،;؛:()\[\]|\-\u2013\u2014]|in|في", re.I)
_MARKS = dict.fromkeys(range(0x64B, 0x653))                # the vowel marks of Arabic


def _arabic(word: str) -> tuple[str, bool]:
    """(the word without the article and the "in" that Arabic writes on to it, had it that "in"): "بالمليون" is "in millions"."""
    word = word.translate(_MARKS)
    for lead in ("بال", "ال", "ب"):
        if word.startswith(lead) and word[len(lead):] in _IS:
            return word[len(lead):], lead[0] == "ب"
    return word, False


class _T:
    """One word of a text: what it may mean, whether it is a plain word too, is it under a "per", and its place."""
    __slots__ = ("raw", "ways", "plain", "per", "stop", "num", "small", "at")

    def __init__(self, raw, at=(0, 0), ways=(), plain=False, per=False, stop=False, num=False, small=False):
        self.raw, self.ways, self.plain, self.per, self.stop, self.num, self.small, self.at = raw, ways, plain, per, stop, num, small, at


@lru_cache(maxsize=4096)
def _read(text: str) -> tuple:
    out, per = [], False
    for m in _TOKEN.finditer(re.sub(r"[\u2010\u2011]", "-", text.replace("\u00a0", " "))):
        raw = m.group(0)
        w, within = _arabic(raw.lower())
        before = out[-1].raw if out else ""
        money = bool(re.fullmatch(_SIGN, before)) or before.upper() in _CODE.split("|")
        if w in _UNDER and not (w in ("a", "an") and re.match(r"(?i)\W+(?:hundred|thousand|million|billion)", text[m.end():])):
            out.append(_T(w, m.span(), small=True))
            per = w != "p.a."
            if not per:
                out.append(_T(w, m.span(), (("/year",),), per=True))
            continue
        if _STOP.fullmatch(w):
            out.append(_T(w, m.span(), stop=True))
            per = False
            continue
        if within:
            out.append(_T("in", stop=True))
        ways: tuple = ()
        if w in _EITHER:
            ways = (("million",),) if w in ("m", "mm") and money else (("trillion",),) if w == "t" and money else \
                (("million", "tonne"),) if raw == "Mt" else _EITHER[w]
            if w == "pounds" and re.match(r"\s+of\b", text[m.end():]) and not (out and out[-1].small):
                ways = (("lb",),)                          # "Pounds of cargo"
        elif w in _IS and not (w in _NAME and raw != raw.upper()):
            ways = (_IS[w],)
        if per and ways:
            ways = tuple(tuple(a if a[0] == "/" else "/" + a for a in way) for way in ways)
        out.append(_T(w, m.span(), ways, w in _PLAIN, per, num=not ways and w[0].isdigit(), small=not ways and w in _SMALL))
        if not (per and ways and all(a.lstrip("/") in _SCALE for a in ways[0])):
            per = False                                    # "per thousand tonnes": both are under the line
    return tuple(out)


def _next(toks, i: int, step: int):
    """The word before or after, "of" and "the" stepped over; None at a comma, a bracket, "in" or the end."""
    i += step
    while 0 <= i < len(toks) and toks[i].small and toks[i].raw not in _UNDER:
        i += step
    return None if not 0 <= i < len(toks) or toks[i].stop else toks[i]


def _as_unit(toks, i: int) -> bool:
    """Is this word used as a unit, where it stands?"""
    t = toks[i]
    if t.per:
        return True
    left, right = _next(toks, i, -1), _next(toks, i, 1)
    kinds = {a for way in t.ways for a in way}
    if kinds & _TIME and (left is not None and left.num or right is not None and right.num):
        return False                                       # "the last 12 months", "months 1 to 6"
    if t.plain:
        scale = kinds <= set(_SCALE) or t.raw in _LETTERS
        if any(n is not None and n.ways and not n.per and not n.num and (scale or {a for w in n.ways for a in w} & set(_SCALE)) and
               not (n.plain and scale and {a for w in n.ways for a in w} & _TIME) for n in ((left, right) if scale else (left,))):
            return True                                    # "USD million", "thousand tonne"
        return left is None and i > 0 and (right is None or right.raw in _UNDER)       # ", min" and "(m)", "min per call"
    if kinds & set(_MEASURE) and re.fullmatch(r"[^\W\d_]{4,}", t.raw):
        for x in reversed(toks[:i]):                       # "Sales by days of delay"
            if x.stop:
                break
            if x.raw in _BY:
                return False
    return True


def names(text: str, unit: str) -> bool:
    """Does the text say this unit, as a unit, in the same or in other words?"""
    want = [t for t in _read(unit.strip()) if not t.small and not t.stop]
    if not want or not text:
        return bool(unit.strip()) and unit.strip().lower() in text.lower()
    toks = _read(text)
    said: dict[str, list[int]] = {}
    for i, t in enumerate(toks):
        if t.ways and _as_unit(toks, i):
            for a in {a for way in t.ways for a in way}:
                said.setdefault(a, []).append(i)
    words = {t.raw for t in toks if not t.per} | ({t.raw for t in toks} if any(t.per for t in want) else set())
    if not all(t.raw in words or t.raw + "s" in words for t in want if not t.ways):
        return False                                       # "customers": the word itself; "customer growth" does not say it
    for way in product(*(t.ways for t in want if t.ways)):
        atoms = [a for w in way for a in w if a.lstrip("/") not in _SMALL]
        if not all(a in said for a in atoms):
            continue
        money, scale = next((a for a in atoms if a in _MONEY), None), next((a for a in atoms if a in _SCALE), None)
        if not (money and scale) or min(abs(i - j) for i in said[money] for j in said[scale]) <= 4:
            return True                                    # "USD million", not "millions of users in all regions, USD"
    return False


def completed(text: str, unit: str) -> str | None:
    """The heading with the whole unit where it names a part of it: "Revenue, USD" is "Revenue, $M" for "$M", and not
    "Revenue, USD, $M". None when no part of it stands there on its own between commas or brackets, or after "in"."""
    want = [set(a for w in way for a in w) for way in product(*(t.ways for t in _read(unit.strip()) if t.ways))]
    toks = _read(text)
    ends = [i for i, t in enumerate(toks) if t.stop and t.at[1]] + [len(toks)]
    for a, b in zip(ends, ends[1:]):
        part = toks[a + 1:b]
        if part and all(t.ways or t.small for t in part) and not any(t.per for t in part) and any(t.ways for t in part):
            has = [set(x for w in way for x in w) for way in product(*(t.ways for t in part if t.ways))]
            if any(h < w for h in has for w in want):
                return text[:part[0].at[0]] + unit + text[part[-1].at[1]:]
    return None


def other_ways(unit: str) -> list[str]:
    """Patterns for the other ways to write a currency ("$": "US dollars", "USD"), the longest first; [] for other units."""
    got = [t for t in _read(unit.strip()) if not t.small and not t.stop]
    key = got[0].ways[0][0] if len(got) == 1 and got[0].ways else ""
    if key not in _MONEY:
        return []
    ways = sorted(_MONEY[key].split("|") + (["pounds"] if key == "gbp" else []), key=len, reverse=True)
    return [rf"(?:US )?{w}" if w.startswith("dollar") else w for w in ways if w not in _NAME]


# ------------------------------------------------------------------ where a line must not end
_NUM = r"(?:\d[\d.,]*\d|\d)"
_WORDS = "|".join(sorted((re.escape(w) for w in _IS if w[0].isalpha() and len(w) > 1 and w not in _NAME or w in "kmtbxh°%"), key=len, reverse=True))
_AFTER = re.compile(rf"(?i)(?<![\w.]){_NUM}\+?([ ])(?=(?:[^\W\d_]+-)?(?:{_WORDS}|{_SIGN}|%|°C|m²|m³)(?![\w]))")        # "1.4 points", "1,000 bed-days"
_BEFORE = re.compile(rf"(?:(?<![\w])(?:{_CODE})|{_SIGN})([ ])(?=\d)")                                                    # "USD 45"
_SCALE_WORDS = "|".join(sorted((w for ways in _SCALE.values() for w in re.split(r"[|#]", ways) if len(w) > 1 and w not in _NAME), key=len, reverse=True))
_THEN = re.compile(rf"(?i)\d[ \u00a0](?:{_SCALE_WORDS})([ ])(?=(?:{_WORDS})(?![\w]))")                                   # "19 thousand tonnes"
_PER = re.compile(rf"(?i)(?<!\w)per([ ])(?=(?:\d|(?:{_WORDS})(?![\w])))")                                                # "per MWh", "per 1,000"
_LABEL = re.compile(r"(?i)(?<!\w)(?:day|week|month|year|quarter|phase|stage|step|wave|tier|level|page|class|grade|term|part)s?([ ])(?=\d)")
_RANGE = re.compile(rf"(?<!from )(?<![\w.]){_NUM}%?([ ])(?:to|–|-)([ ])(?={_NUM})")                                       # "20 to 25"
_HYPHEN = re.compile(r"(?<=[^\W_])[-\u2013\u2010](?=[^\W_]|[$€£¥+])|(?<=%)[-\u2013\u2010](?=\d)")


@lru_cache(maxsize=16384)
def glued(text: str) -> frozenset:
    """Positions of the spaces and hyphens in a text at which a line must not end."""
    out = {m.start() for m in _HYPHEN.finditer(text)}
    if re.search(r"\d", text):
        for rx in (_AFTER, _BEFORE, _THEN, _LABEL, _RANGE):
            out |= {m.start(g) for m in rx.finditer(text) for g in range(1, rx.groups + 1)}
    return frozenset(out | {m.start(1) for m in _PER.finditer(text)})
