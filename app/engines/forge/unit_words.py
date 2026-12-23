"""What a unit means, however it is written: "$M" is "USD million", "kt" is "thousand tonnes", "MWh" is "megawatt-hours".

names(text, unit): does the text say the unit, in any of these ways? The letters of a short unit inside another word do
not count ("t" in "site", "min" in "Admin"), nor does a scale that belongs to something else ("Million-user apps").
glued(text): the places in a text where a line must not end: inside a range, a hyphenated word, or a number and its unit."""
from __future__ import annotations

import re
from functools import lru_cache

_SCALE = {"hundred": "hundred|hundreds", "thousand": "k|thousand|thousands|ths|'000|000s|ألف|آلاف|الاف",
          "million": "mn|mm|mio|million|millions|مليون|ملايين", "billion": "bn|billion|billions|مليار|مليارات",
          "trillion": "tn|trn|trillion|trillions|تريليون"}
_MONEY = {"usd": r"usd|us\$|\$|dollar|dollars|دولار", "eur": "eur|€|euro|euros|يورو", "gbp": "gbp|£|pound sterling|pounds sterling",
          "yen": "jpy|cny|rmb|¥|yen|yuan", "sar": "sar|riyal|riyals|ريال", "aed": "aed|dirham|dirhams|درهم",
          "egp": "egp|جنيه", "chf": "chf|franc|francs", "inr": "inr|₹|rupee|rupees", "qar": "qar", "kwd": "kwd", "omr": "omr",
          "bhd": "bhd", "jod": "jod", "mad": "mad", "try": "try"}
_MEASURE = {"tonne": "tonne|tonnes|ton|tons|metric tons|طن|أطنان", "gram": "gram|grams", "litre": "litre|litres|liter|liters|لتر",
            "watt": "watt|watts", "watt-hour": "wh|watt-hour|watt-hours|watt hour|watt hours", "metre": "metre|metres|meter|meters|متر",
            "sqm": "m²|m2|sqm|sq m|square metre|square metres|square meter|square meters", "ha": "ha|hectare|hectares|هكتار",
            "cum": "m³|m3|cubic metre|cubic metres|cubic meter|cubic meters", "sqft": "sq ft|sqft|square feet|square foot",
            "barrel": "bbl|barrel|barrels|برميل", "mile": "mile|miles", "tonne-km": "tkm|tonne-km",
            "second": "sec|secs|second|seconds|ثانية", "minute": "min|mins|minute|minutes|دقيقة|دقائق",
            "hour": "h|hr|hrs|hour|hours|ساعة|ساعات", "day": "day|days|يوم|أيام", "week": "wk|wks|week|weeks|أسبوع|أسابيع",
            "month": "mo|month|months|شهر|أشهر|شهور", "year": "yr|yrs|year|years|سنة|سنوات|عام|أعوام",
            "percent": "%|percent|per cent|pct|بالمئة|بالمائة|نسبة", "point": "pt|pts|point|points|نقطة|نقاط",
            "pp": "pp|ppt|percentage point|percentage points", "bps": "bp|bps|basis point|basis points",
            "person": "person|persons|people|pax|شخص|أشخاص", "employee": "fte|ftes|employee|employees|موظف|موظفين",
            "degree": "°c|degrees celsius", "co2": "co2|co₂|co2e|co₂e", "times": "times|مرة|مرات"}
_PREFIX = {"k": ("kilo", "thousand"), "m": ("mega", "million"), "g": ("giga", "billion"), "t": ("tera", "trillion")}

_IS: dict[str, tuple[str, ...]] = {}
for _group in (_SCALE, _MONEY, _MEASURE):
    for _k, _ways in _group.items():
        for _w in _ways.split("|"):
            _IS[_w.replace("\\", "")] = (_k,)
for _p, (_long, _n) in _PREFIX.items():                    # kW, kilowatt, MWh, megawatt-hour, GW: one thing each
    for _base, _ways in (("watt", ("w", "watt", "watts")), ("watt-hour", ("wh", "watt-hour", "watt-hours", "watt hour", "watt hours"))):
        for _w in _ways:
            _IS[(_p if len(_w) < 3 else _long) + _w] = (_n, _base)
_IS |= {"kt": ("thousand", "tonne"), "mt": ("million", "tonne"), "kilotonnes": ("thousand", "tonne"), "megatonnes": ("million", "tonne"),
        "kg": ("thousand", "gram"), "kilogram": ("thousand", "gram"), "kilograms": ("thousand", "gram"), "كجم": ("thousand", "gram"),
        "km": ("thousand", "metre"), "kilometre": ("thousand", "metre"), "kilometres": ("thousand", "metre"), "kilometer": ("thousand", "metre"),
        "kilometers": ("thousand", "metre"), "كم": ("thousand", "metre"), "cm": ("cm",), "centimetres": ("cm",), "centimeters": ("cm",),
        "mm": ("million",), "ms": ("ms",), "milliseconds": ("ms",), "bcm": ("billion", "cum"), "mcm": ("million", "cum")}
_ONE = {"m": ({"million"}, {"metre"}), "t": ({"tonne"}, {"trillion"}), "b": ({"billion"},), "g": ({"gram"},), "l": ({"litre"},),
        "w": ({"watt"},), "x": ({"times"},), "h": ({"hour"},)}     # one letter: what it may stand for
_SMALL = {"per", "a", "an", "of", "in", "the", "each", "and", "out", "number", "/"}
_SIGN = r"US\$|[$€£¥₹]"
_CODE = "|".join(k.upper() for k in _MONEY if k != "yen") + "|JPY|CNY|RMB"
_PHRASES = sorted((k for k in _IS if re.search(r"[\s\-]", k)), key=len, reverse=True)
_TOKEN = re.compile(rf"(?i)(?<!\w)(?:{'|'.join(re.escape(p) for p in _PHRASES)})(?![\w])|{_SIGN}|%|°C|'000|/|[^\W_]+(?:[-'’][^\W_]+)*")


def _arabic(word: str) -> str:
    """The word without the article and the "in" that Arabic writes on to it: "بالمليون" is "مليون"."""
    for lead in ("بال", "ال", "ب"):
        if word.startswith(lead) and word[len(lead):] in _IS:
            return word[len(lead):]
    return word


@lru_cache(maxsize=4096)
def _atoms(text: str) -> tuple:
    """The words of a text, each as what it means: ("usd", "million") for "$M"; a plain word in lower case, no plural."""
    out, after_sign = [], False
    for m in _TOKEN.finditer(text):
        raw = m.group(0)
        w = _arabic(raw.lower())
        if w in _IS and not (w in ("try", "mad") and raw != raw.upper()):      # "Mad about bread" names no currency
            got = _IS[w]
        elif w in _ONE:
            got = ("million",) if w == "m" and after_sign else ("trillion",) if w == "t" and after_sign else (w,)
        else:
            got = (w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w,)
        out.append((got, after_sign))
        after_sign = bool(re.fullmatch(_SIGN, raw)) or raw.upper() in _CODE.split("|")
    return tuple(a for got, _s in out for a in got)


def names(text: str, unit: str) -> bool:
    """Does the text say this unit, in the same or in other words?"""
    want = [a for a in _atoms(unit.strip()) if a not in _SMALL]
    said = _atoms(text)
    if not want:
        return unit.strip().lower() in text.lower()

    def has(a: str) -> bool:
        return a in said or any(ways <= set(said) for ways in _ONE.get(a, ())) or any(
            {a} == ways and one in said for one, all_ in _ONE.items() for ways in all_)
    if not all(has(a) for a in want):
        return False
    money = next((a for a in want if a in _MONEY), None)
    scale = next((a for a in want if a in _SCALE), None)
    if money and scale and money in said and scale in said:            # "USD million", not "a million users, in USD"
        return min(abs(i - j) for i, a in enumerate(said) for j, b in enumerate(said) if a == money and b == scale) <= 3
    return True


def other_ways(unit: str) -> list[str]:
    """Patterns for the other ways to write a currency ("$": "US dollars", "USD"), the longest first; [] for other units."""
    key = _atoms(unit.strip())
    if len(key) != 1 or key[0] not in _MONEY:
        return []
    ways = sorted(_MONEY[key[0]].split("|"), key=len, reverse=True)
    return [rf"(?:US )?{w}" if w.startswith("dollar") else w for w in ways]


# ------------------------------------------------------------------ where a line must not end
_NUM = r"(?:\d[\d.,]*\d|\d)"
_WORDS = "|".join(sorted((re.escape(w) for w in _IS if w[0].isalpha() and len(w) > 1 or w in "kmtbxh°%"), key=len, reverse=True))
_AFTER = re.compile(rf"(?i)(?<![\w.]){_NUM}\+?([ ])(?=(?:[^\W\d_]+-)?(?:{_WORDS}|{_SIGN}|%|°C|m²|m³)(?![\w]))")        # "1.4 points", "1,000 bed-days"
_BEFORE = re.compile(rf"(?:(?<![\w])(?:{_CODE})|{_SIGN})([ ])(?=\d)")                                                    # "USD 45"
_SCALE_WORDS = "|".join(sorted((w for ways in _SCALE.values() for w in ways.split("|") if len(w) > 1), key=len, reverse=True))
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
