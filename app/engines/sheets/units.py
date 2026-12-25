"""Units, periods and numbers as finance people write them in a workbook, a memo or a slide: English, French and Arabic. No model.

    parse_unit("($m)") -> "$m"       parse_unit("en millions d'euros", loose=True) -> "€m"
    period("31/03/2026") -> "Mar 2026"       year_of("FY2026/27") -> 2027
    parts("€m") -> ("€", 1e6)"""
from __future__ import annotations

import re
from datetime import date, datetime
from functools import lru_cache

_DIGITS = str.maketrans("\u0660\u0661\u0662\u0663\u0664\u0665\u0666\u0667\u0668\u0669\u06f0\u06f1\u06f2\u06f3\u06f4\u06f5\u06f6\u06f7\u06f8\u06f9\u066b", "01234567890123456789.", "\u066c")
_CODES = ("EGP SAR AED QAR KWD BHD OMR JOD LBP MAD TND DZD CHF CAD AUD NZD JPY CNY INR TRY ZAR NGN KES SEK NOK DKK PLN SGD HKD BRL MXN "
          "AFN ALL AMD AOA ARS AWG AZN BAM BBD BDT BGN BIF BMD BND BOB BSD BTN BWP BYN BZD CDF CLP COP CRC CUP CVE CZK DJF DOP ERN ETB FJD GEL GHS GMD GNF GTQ GYD HNL HTG HUF "
          "IDR ILS IQD IRR ISK JMD KGS KHR KMF KRW KYD KZT LAK LKR LRD LSL LYD MDL MGA MKD MMK MNT MOP MRU MUR MVR MWK MYR MZN NAD NIO NPR PAB PEN PGK PHP PKR PYG RON RSD "
          "RUB RWF SBD SCR SDG SLE SOS SRD SSP SYP SZL THB TJS TMT TOP TTD TWD TZS UAH UGX UYU UZS VND VUV WST XAF XCD XOF XPF YER ZMW").split()      # ISO 4217
_ANY_CASE = _CODES[:_CODES.index("TRY")] + "ZAR NGN KES SEK NOK DKK PLN SGD HKD BRL MXN".split()                 # the others count in capitals only: "cup", "try" and "pen" are words
# more often something else in a workbook or a memo: an internal rate of return, a capital requirement, a goal, a conference. Money only beside a scale or a large number
_ACRONYMS = set("ALL AMD BOB CDF COP CUP DOP GEL IRR MGA MOP PEN SCR SDG SOS SSP TOP TRY".split())
_SIGNS = {"us$": "$", "$": "$", "\u20ac": "\u20ac", "\u00a3": "\u00a3", "\u00a5": "JPY", "ca$": "CAD", "c$": "CAD", "au$": "AUD", "a$": "AUD", "nz$": "NZD", "hk$": "HKD", "s$": "SGD", "nt$": "TWD", "r$": "BRL",
          "e\u00a3": "EGP", "\u20b9": "INR", "\u20a9": "KRW", "\u20a6": "NGN", "\u20ba": "TRY", "\u20bd": "RUB", "\u20aa": "ILS", "\u20ab": "VND", "\u0e3f": "THB", "\u20b1": "PHP", "\u20b4": "UAH", "\u20b5": "GHS",
          "\u20b8": "KZT", "\u20a1": "CRC", "\u20b2": "PYG", "\u20bc": "AZN", "\u20be": "GEL", "\u09f3": "BDT", "z\u0142": "PLN", "\u00a4": ""}
_CUR = {**_SIGNS, "usd": "$", "eur": "\u20ac", "gbp": "\u00a3", **{c.lower(): c for c in _CODES}}
# whose currency it is, as an adjective in English, French and Arabic
_OF = {"us": r"us|u\.s\.|american|am\u00e9ricains?|أمريكي|أميركي|امريكي", "gb": r"british|sterling|britanniques?|[إا]سترليني|بريطاني", "eg": r"egyptian|\u00e9gyptien(?:ne)?s?|مصري", "lb": r"lebanese|libanaises?|لبناني",
       "sy": r"syrian|syriennes?|سوري", "sd": r"sudanese|soudanaises?|سوداني", "ca": r"canadian|canadiens?|كندي", "au": r"australian|australiens?|[أا]سترالي", "nz": r"new zealand|n\u00e9o-z\u00e9landais", "hk": r"hong kong", "sg": r"singapore",
       "tw": r"taiwan", "ch": r"swiss|suisses?|سويسري", "xo": r"cfa", "se": r"swedish|su\u00e9doises?", "no": r"norwegian|norv\u00e9giennes?", "dk": r"danish|danoises?", "is": r"icelandic|islandaises?", "sa": r"saudi|saoudiens?|سعودي",
       "qa": r"qatari|qatariens?|قطري", "om": r"omani|omanais|عماني", "ye": r"yemeni|y\u00e9m\u00e9nites?|يمني", "ir": r"iranian|iraniens?|[إا]يراني", "ae": r"uae|emirati|\u00e9miratis?|[إا]ماراتي", "ma": r"moroccan|marocains?|مغربي",
       "kw": r"kuwaiti|kowe\u00eftiens?|كويتي", "bh": r"bahraini|bahre\u00efniens?|بحريني", "jo": r"jordanian|jordaniens?|[أا]ردني", "iq": r"iraqi|irakiens?|عراقي", "tn": r"tunisian|tunisiens?|تونسي", "dz": r"algerian|alg\u00e9riens?|جزائري",
       "ly": r"libyan|libyens?|ليبي", "rs": r"serbian|serbes?", "mx": r"mexican|mexicains?", "ph": r"philippine|philippins?", "ar": r"argentine|argentins?", "cl": r"chilean|chiliens?", "co": r"colombian|colombiens?", "uy": r"uruguayan|uruguayens?",
       "in": r"indian|indiennes?|هندي", "pk": r"pakistani|pakistanaises?|باكستاني", "lk": r"sri lankan", "np": r"nepalese|n\u00e9palaises?", "mu": r"mauritian|mauriciennes?", "tr": r"turkish|turques?|تركي", "ke": r"kenyan|k\u00e9nyans?|كيني",
       "tz": r"tanzanian|tanzaniens?", "ug": r"ugandan|ougandais", "br": r"brazilian|br\u00e9siliens?", "za": r"south african|sud-africains?", "kr": r"korean|south korean|cor\u00e9ens?", "ro": r"romanian|roumains?", "bg": r"bulgarian|bulgares?"}
# (its name, the currency when nobody says whose, the currency of each country that has one of that name). "" : known to be money, not which
_NAMES = (
    (r"dollars?|دولارات|دولار", "$", {"us": "$", "ca": "CAD", "au": "AUD", "nz": "NZD", "hk": "HKD", "sg": "SGD", "tw": "TWD"}), (r"euros?|يورو(?:هات)?", "\u20ac", {}),
    (r"pounds?|sterling|livres?(?=\s+(?:sterling|\u00e9gyp|liban|syr|soud))", "\u00a3", {"gb": "\u00a3", "eg": "EGP", "lb": "LBP", "sy": "SYP", "sd": "SDG"}), (r"جنيهات|جنيه", "EGP", {"gb": "\u00a3", "eg": "EGP", "sd": "SDG"}),
    (r"riyals?|riyaux|rials?|ريالات|ريال", "SAR", {"sa": "SAR", "qa": "QAR", "om": "OMR", "ye": "YER", "ir": "IRR"}), (r"dirhams?|dhs|درهم|دراهم", "AED", {"ae": "AED", "ma": "MAD"}),
    (r"dinars?|دينار|دنانير", "", {"kw": "KWD", "bh": "BHD", "jo": "JOD", "iq": "IQD", "tn": "TND", "dz": "DZD", "ly": "LYD", "rs": "RSD"}), (r"francs?|فرنك(?:ات)?", "", {"ch": "CHF", "xo": "XOF"}),
    (r"krone[rn]?|kronor|kronas?|couronnes?", "", {"se": "SEK", "no": "NOK", "dk": "DKK", "is": "ISK"}), (r"pesos?", "", {"mx": "MXN", "ph": "PHP", "ar": "ARS", "cl": "CLP", "co": "COP", "uy": "UYU"}),
    (r"rupees?|roupies?|روبيات|روبية", "", {"in": "INR", "pk": "PKR", "lk": "LKR", "np": "NPR", "mu": "MUR"}), (r"liras?|ليرات|ليرة", "", {"tr": "TRY", "lb": "LBP", "sy": "SYP"}), (r"shillings?|شلن(?:ات)?", "", {"ke": "KES", "tz": "TZS", "ug": "UGX"}),
    (r"yens?", "JPY", {}), (r"yuans?|renminbi|rmb", "CNY", {}), (r"won", "KRW", {"kr": "KRW"}), (r"rands?", "ZAR", {"za": "ZAR"}), (r"reais|real|r\u00e9aux", "BRL", {"br": "BRL"}), (r"nairas?", "NGN", {}), (r"cedis?", "GHS", {}), (r"bahts?", "THB", {}),
    (r"ringgits?", "MYR", {}), (r"rupiahs?", "IDR", {}), (r"dong", "VND", {}), (r"shekels?|شيكل", "ILS", {}), (r"zlot(?:y|ys|ych|e)", "PLN", {}), (r"forints?", "HUF", {}), (r"korun[ay]?", "CZK", {}), (r"leu|lei", "RON", {"ro": "RON"}), (r"lev|leva", "BGN", {"bg": "BGN"}),
    (r"hryvnias?", "UAH", {}), (r"rou?bles?", "RUB", {}), (r"tenges?", "KZT", {}), (r"takas?", "BDT", {}), (r"birrs?", "ETB", {}))
_WORDLIKE = {"won", "real", "rand", "rands", "dong", "lev", "leu", "livre", "livres"}      # words of their own: a currency only beside a scale or a country
_ADJ = rf"(?:ال)?(?:{'|'.join(_OF.values())})(?:ة)?"
NAME = rf"(?:(?:{_ADJ})\s+)?(?<!\w)(?:ال)?(?:{'|'.join(n for n, _, _ in _NAMES)})(?!\w)(?:\s+(?:{_ADJ})(?!\w))?"        # one currency by its name, for (?i)
_NAME = re.compile(rf"(?i)(?<!\w){NAME}")
_SCALE = {"k": 1e3, "'000": 1e3, "'000s": 1e3, "000": 1e3, "000s": 1e3, "thousand": 1e3, "thousands": 1e3, "milliers": 1e3, "millier": 1e3, "\u0623\u0644\u0641": 1e3, "\u0627\u0644\u0641": 1e3, "آلاف": 1e3, "الاف": 1e3,
          "m": 1e6, "mn": 1e6, "mm": 1e6, "mio": 1e6, "million": 1e6, "millions": 1e6, "\u0645\u0644\u064a\u0648\u0646": 1e6, "\u0645\u0644\u0627\u064a\u064a\u0646": 1e6,
          "bn": 1e9, "b": 1e9, "billion": 1e9, "billions": 1e9, "milliard": 1e9, "milliards": 1e9, "md": 1e9, "mds": 1e9, "\u0645\u0644\u064a\u0627\u0631": 1e9, "مليارات": 1e9,
          "tn": 1e12, "trn": 1e12, "trillion": 1e12, "trillions": 1e12, "تريليون": 1e12, "lakh": 1e5, "lakhs": 1e5, "crore": 1e7, "crores": 1e7, "cr": 1e7}
SUFFIX = {1.0: "", 1e3: "k", 1e5: "lakh", 1e6: "m", 1e7: "cr", 1e9: "bn", 1e12: "tn"}
_LONG = {1e3: "thousand", 1e5: "lakh", 1e6: "million", 1e7: "crore", 1e9: "billion", 1e12: "trillion"}
_KEPT = re.compile(r"(?i)milli(?:er|ard)s?|[\u0600-\u06ff]+")                        # a scale in another language stays in the words of the sheet
_words = lambda xs: "|".join(sorted((re.escape(x) for x in xs), key=len, reverse=True))  # noqa: E731
_C = rf"(?i:{_words([*_SIGNS, 'usd', 'eur', 'gbp', *(c.lower() for c in _ANY_CASE)])})|(?-i:{_words(_CODES)})"
_S = _words(_SCALE)
_OFS = r"(?:of\s+|de\s+|d['\u2019]\s*)?"
_CS = re.compile(rf"(?i)(?<![\w$])(?:(?P<c>{_C})[\s,]*(?P<s>{_S})?|(?P<s2>{_S})\s*{_OFS}(?P<c2>{_C})?)(?![\w])")
_COUNTED = re.compile(rf"(?i)(?P<s>(?!b\b|cr\b)(?:{_S}))\s+(?:of\s+|de\s+|d['\u2019]\s*)?(?P<n>[^\W\d_]\S*(?:\s+[^\W\d_]\S*){{0,2}})")
_FILL = re.compile(r"(?i)\b(?:all|figures|amounts|values|in|en|of|de|unless|otherwise|stated|shown|expressed|exprim\w+|chiffres|montants)\b|\bd['\u2019]")
_PCT = re.compile(r"(?i)^(?:%|per ?cent|pct|pour ?cent|\u066a|percentage)(?=\W|$)")
_EACH = r"/|\bper\b(?!\s?cent)|\bpar\b|\bfor each\b|\beach\b|(?<!\w)لكل\b|(?<!\w)لل(?=\w)"
_PER = re.compile(rf"(?i)(?<=\S)\s*(?:{_EACH}|\ban?\b|(?<!\w)في\b)\s*(?P<y>\S.*)$")
_PER_ONE = re.compile(rf"(?i)(?<=\S)\s*(?:{_EACH})\s*[^\W\d_][\w.]*")
_MEASURE = r"days?|jours|\u064a\u0648\u0645|months?|mois|years?|yrs?|ans|shares|units|sq ?ft|sqm|m2|m\u00b2|mw|mwh|tonnes?|rooms|keys"
_TIME = r"(?:day|week|month|quarter|year|yr|annum|an|jour|semaine|mois|trimestre|ann\u00e9e|يوم|شهر|سنة|عام|ليوم|لشهر|لسنة|لعام)s?\b"
_RATE = re.compile(rf"(?i)\w\s*(?:(?:\bper\b(?!\s?cent)|\bpar\b|(?<!\w)لكل\b|(?<!\w)لل(?=\w))\s*(?!{_TIME})\w|/\s*(?:share|action|unit|room|key|(?:{_MEASURE})(?!\w))(?!\w)(?<!day)(?<!days)(?<!month)(?<!months)(?<!year)(?<!years)(?<!yr)(?<!yrs)(?<!mois)(?<!jours)(?<!ans))")


def western(t) -> str:
    return str(t).translate(_DIGITS)


def make(cur: str, scale: float) -> str:
    s = SUFFIX.get(scale, "")
    return (cur + (" " if len(cur) > 1 and s else "") + s) if cur else s


_MONEY = re.compile(r"(\$|\u20ac|\u00a3|[A-Z]{3})? ?(k|lakh|m|cr|bn|tn)?")


def parts(unit: str) -> tuple[str, float]:
    """("$", 1e6) of "$m"; ("", 1.0) of "x", "%", "days"."""
    m = _MONEY.fullmatch(unit or "")
    return (m.group(1) or "", next(s for s, w in SUFFIX.items() if w == (m.group(2) or ""))) if m else ("", 1.0)


def money(unit: str) -> bool:
    return bool(unit) and _MONEY.fullmatch(unit) is not None


def size(unit: str) -> float:
    """What one of it is worth: 1e6 of "$m", 1000 of "thousand cases", 1 of "days"."""
    m = re.match(r"(\S+)\s+\S", unit or "")
    return parts(unit)[1] if money(unit) else _SCALE.get(m.group(1).lower(), 1.0) if m else 1.0


def rate(name) -> bool:
    """A price or an amount for one of something ("cost per case", "rent/sq ft"): the scale of the sheet is not its scale. An amount per year is
    no rate: a sheet in thousands gives it in thousands too."""
    return _RATE.search(western(name)) is not None


@lru_cache(maxsize=4096)
def currency(name: str) -> tuple[str, frozenset, bool]:
    """(the currency a name, a sign or a code gives, every currency it may be, whether it is one without a scale beside it):
    "pounds" -> ("\u00a3", {"\u00a3", "EGP", "LBP", ...}, True), "Egyptian pounds" -> ("EGP", {"EGP"}, True), "won" -> ("KRW", {"KRW"}, False)."""
    t = " ".join(str(name).split())
    if t.lower() in _CUR:
        return _CUR[t.lower()], frozenset({_CUR[t.lower()]} - {""}), t.upper() not in _ACRONYMS
    for base_, default, lands in _NAMES:
        if re.search(rf"(?i)(?<!\w)(?:ال)?(?:{base_})(?!\w)", t):
            of = next((code for land, code in lands.items() if re.search(rf"(?i)(?<!\w)(?:ال)?(?:{_OF[land]})ة?(?!\w)", t)), "")
            return of or default, frozenset({of} if of else {default, *lands.values()} - {""}), bool(of) or t.lower() not in _WORDLIKE
    return "", frozenset(), False


def _coded(t: str) -> str:
    """The text with every currency name as its sign or code: "thousands of Egyptian pounds" -> "thousands of EGP"."""
    scaled = re.search(rf"(?i)(?<!\w)(?:{_S})(?!\w)", t)

    def put(m):
        code, _, alone = currency(m.group(0))
        return (code or "\u00a4") if alone or scaled else m.group(0)
    t = _NAME.sub(put, t)
    t = re.sub(r"(?<!\w)ب?ال(?=\w)(?!ف\b|اف\b)", "", t)                 # "\u0628\u0627\u0644\u0645\u0644\u064a\u0648\u0646" -> "\u0645\u0644\u064a\u0648\u0646"
    return re.sub(rf"(?<!\w)ب(?=(?:{_S})(?!\w))", "", t)


@lru_cache(maxsize=20000)
def parse_unit(text, loose: bool = False) -> str:
    """The unit a cell, a bracket or (loose) a title gives, "" when it gives none. A unit is a scale with a currency or a counted thing."""
    raw = western(text).strip()
    t = raw.strip("()[]").strip()
    if not t or len(t) > (160 if loose else 48):
        return ""
    if _PCT.match(t):
        return "%"
    if re.fullmatch(r"(?i)x|\u00d7|times|fois|multiple", t):
        return "x"
    if re.fullmatch(r"(?i)bps?|basis points|pdb", t):
        return "bps"
    if re.fullmatch(rf"(?i){_MEASURE}", t):
        return t.lower()
    t = _coded(t)
    per = _PER.search(t)
    if per and _CS.fullmatch(per.group("y").strip()):                      # an exchange rate has no scale. "EUR/USD" is the name of one
        return "" if "/" in per.group(0) or not _CS.fullmatch(t[:per.start()].strip()) else " ".join(raw.strip("()[] ").lower().split())
    else:
        bare = re.sub(r"\s+", " ", _FILL.sub(" ", t[:per.start()] if per else t)).strip(" .,:;-")
        if m := _CS.fullmatch(bare):
            c, s = m.group("c") or m.group("c2") or "", (m.group("s") or m.group("s2") or "").lower()
            return make(_CUR.get(c.lower(), ""), _SCALE.get(s, 1.0)) if (c or s != "cr" and not per) and (s or c.upper() not in _ACRONYMS) else ""
        if u := _count_unit(t[:per.start()] if per else t, raw != t and raw[:1] in "(["):
            return u if not loose or len(t) < 32 else SUFFIX[size(u)]
    if not loose:
        return ""
    t = _PER_ONE.sub("", t)
    found = [x for x in _CS.finditer(t) if (x.group("c") or x.group("c2")) and (x.group("s") or x.group("s2"))]
    if found:
        m = found[-1]
        return make(_CUR.get((m.group("c") or m.group("c2")).lower(), ""), _SCALE[(m.group("s") or m.group("s2")).lower()])
    if inner := [u for x in re.findall(r"\(([^()]{1,24})\)", t) if (u := parse_unit(x))]:
        return inner[-1]
    m = re.search(rf"(?i)(?:\b(?:in|en)|[,:])\s+(thousands?|millions?|billions?|trillions?|milliers|milliards)\b(?-i:(?!\s+[A-Z]))", t)
    return SUFFIX[_SCALE[m.group(1).lower()]] if m else ""


def _count_unit(t: str, inside: bool) -> str:
    """"thousand cases" of "'000 cases" or "thousands of cases": a scale and whatever is counted. "Thousand Oaks" and "K Factor" are names."""
    m = _COUNTED.fullmatch(t.strip(" .,:;-"))
    if not m or _CS.search(m.group("n")) or len(m.group("s")) == 1 and not (m.group("s") + m.group("n")).islower():
        return ""
    if not inside and m.group("s")[:1].isupper() and not t.isupper() and m.group("n")[:1].isupper():
        return ""
    return t.strip(" .,:;-").lower() if _KEPT.fullmatch(m.group("s")) else f"{_LONG[_SCALE[m.group('s').lower()]]} {m.group('n').lower()}"


def _own_unit(t: str) -> str:
    """The unit in a bracket or after a comma of a label: there "tonnes per hectare" is one too."""
    return parse_unit(f"({t.strip()})") or (" ".join(t.lower().split()) if re.fullmatch(rf"(?i)\s*[^\W\d_]+\u00b2?\s*(?:{_EACH})\s*[^\W\d_][\w. ]*", western(t)) else "")


_LAST = re.compile(rf"\s(%|(?:{_words(c.upper() for c in _SIGNS)})\s?(?i:k|m|bn|tn)|(?:{_words(c.upper() for c in _SIGNS)})\s?(?:/|per )\s?\w+)$")       # "Revenue $m", "Price \u00a3 per case"


@lru_cache(maxsize=20000)
def label_unit(label) -> tuple[str, str]:
    """(the label without its unit, the unit): "Start revenue ($K)" -> ("Start revenue", "$k"); "Fees, % of price" keeps its words."""
    t = " ".join(str(label).split()).strip(" :")
    for m in reversed(list(re.finditer(r"\s*[(\[]([^()\[\]]{1,48})[)\]]", t))):
        if u := _own_unit(m.group(1)):
            return ((t[:m.start()] + t[m.end():]).strip(" :,") or t), u
    if m := re.search(r"[,\u060c]\s*([^,\u060c]{1,36})$", t):
        if u := _own_unit(m.group(1)):
            return (t[:m.start()].strip() if not re.search(r"\w{3,}", m.group(1)) or u != "%" else t), u
    if m := _LAST.search(t):
        return t[:m.start()].strip(), parse_unit(m.group(1))
    return t, ""


_SIGN = re.compile(rf"(?i:{_words(_SIGNS)})|\b(?:{_words(['USD', 'EUR', 'GBP', *_CODES])})(?![A-Z])")


@lru_cache(maxsize=20000)
def format_unit(fmt: str) -> tuple[str, int, float]:
    """(unit, places, divisor) a number format shows: '0.0%' -> ("%", 1, 1), '$#,##0.0,,"m"' -> ("$m", 1, 1e6)."""
    f = str(fmt or "").split(";")[0]
    f = re.sub(r"\[(?!\$)[^\]]*\]", "", f)
    words = "".join(re.findall(r'"([^"]*)"', f)) + " " + "".join(re.findall(r"\\(.)", f))
    code = re.sub(r'"[^"]*"|\\.|_.|\*.', "", f)
    cur = next(iter(re.findall(r"\[\$([^\]-]*)", f)), "") or next((m.group(0) for m in [_SIGN.search(code) or _SIGN.search(words)] if m), "")
    cur = _CUR.get(cur.strip().lower(), cur.strip() if re.fullmatch(r"[A-Z]{3}", cur.strip()) else "")
    m = re.search(r"\.([0#?]+)", code)
    places = len(m.group(1)) if m else 0
    div = 1000.0 ** len(re.search(r"(,*)[^,0#?.]*$", code).group(1)) if re.search(r"[0#?]", code) else 1.0
    if "%" in code:
        return "%", places, 1.0
    w = words.strip().lower()
    if re.fullmatch(r"x|\u00d7", w):
        return "x", places, 1.0
    if w in ("bps", "bp"):
        return "bps", places, 1.0
    s = next((k for k in re.findall(r"[a-z]+", w) if k in _SCALE and k != "cr"), "")
    return make(cur, div if div > 1 else 1.0) if not s else make(cur, _SCALE[s]), places, div


# ---- periods ---------------------------------------------------------------------------------------------------------------
_MONTHS = {}
for _i, _names in enumerate((("january", "janvier", "janv", "\u064a\u0646\u0627\u064a\u0631"), ("february", "f\u00e9vrier", "f\u00e9vr", "fevrier", "\u0641\u0628\u0631\u0627\u064a\u0631"), ("march", "mars", "\u0645\u0627\u0631\u0633"),
                             ("april", "avril", "avr", "\u0623\u0628\u0631\u064a\u0644", "\u0627\u0628\u0631\u064a\u0644"), ("may", "mai", "\u0645\u0627\u064a\u0648"), ("june", "juin", "\u064a\u0648\u0646\u064a\u0648"), ("july", "juillet", "juil", "\u064a\u0648\u0644\u064a\u0648"),
                             ("august", "ao\u00fbt", "aout", "\u0623\u063a\u0633\u0637\u0633"), ("september", "septembre", "sept", "\u0633\u0628\u062a\u0645\u0628\u0631"), ("october", "octobre", "\u0623\u0643\u062a\u0648\u0628\u0631"),
                             ("november", "novembre", "\u0646\u0648\u0641\u0645\u0628\u0631"), ("december", "d\u00e9cembre", "decembre", "d\u00e9c", "\u062f\u064a\u0633\u0645\u0628\u0631")), 1):
    for _n in _names:
        _MONTHS[_n] = _i
        if _n.isascii() and _i != 5 and len(_n) > 3 and _n not in ("mars", "juin", "janv", "sept"):
            _MONTHS.setdefault(_n[:3], _i)
_EN = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
_M = "|".join(sorted(_MONTHS, key=len, reverse=True))
_Y = r"(?:19|20)\d\d"
_YY = rf"(?:{_Y}|['\u2019]?\d\d)"
_TAIL = r"(?:\s*[-(]?\s*(?:[AEFBPR]|actual|audited|unaudited|forecast|budget|estimate[ds]?|projected|r\u00e9el|pr\u00e9vision|\u0645)\)?)?"
_PERIOD = re.compile(rf"""(?ix)^\W*(?:
    (?:(?P<pre>fy|cy|f\.?y\.?e|ye|ltm|ntm|ttm|year\ ending|year\ ended|fiscal|exercice|ann\u00e9e|\u0627\u0644\u0633\u0646\u0629|\u0633\u0646\u0629|\u0639\u0627\u0645|\u0627\u0644\u0633\u0646\u0629\ \u0627\u0644\u0645\u0627\u0644\u064a\u0629)[\s-]*)?
    (?: (?P<d>\d{{1,2}}(?:st|nd|rd|th|er)?)?[\s./-]*(?P<mon>{_M})\.?[\s,./-]*(?P<my>{_YY})
      | (?P<mon2>{_M})\.?\s+(?P<d2>\d{{1,2}}),?\s+(?P<my2>{_Y})
      | (?P<nd>\d{{1,2}})[/.-](?P<nm>\d{{1,2}})[/.-](?P<ny>{_YY})
      | (?P<iy>{_Y})-(?P<im>\d\d)(?:-(?P<id>\d\d))?(?:[ T][\d:.]+)?
      | (?P<sy>{_Y})\s*[/\u2013-]\s*(?P<sy2>{_YY})
      | (?P<sub>[qhst][1-4]|[1-4][qh]|first\ half|second\ half|\u0627\u0644\u0631\u0628\u0639\ \u0627\u0644(?:\u0623\u0648\u0644|\u062b\u0627\u0646\u064a|\u062b\u0627\u0644\u062b|\u0631\u0627\u0628\u0639))(?:[\s,./'-]*(?:fy|cy)?\s*(?P<qy>{_YY}))?
      | (?P<y2>{_Y})[\s-]*(?P<sub2>[qhst][1-4])
      | (?P<y>{_Y})
      | (?P<yy>(?<=[a-z\s-])\d\d)
    ){_TAIL}
    | (?P<rel>(?:year|yr|ann\u00e9e|month|quarter|period|\u0627\u0644\u0633\u0646\u0629|y)\s*[+-]?\d{{1,3}})
    )\W*$""")


@lru_cache(maxsize=20000)
def period(v) -> str:
    """The period a header gives, as it is written, or as "Mar 2026" for a date; "" when it gives none."""
    if isinstance(v, (datetime, date)):
        return f"{_EN[v.month - 1]} {v.year}" if v.day == 1 or (v.month in (1, 3, 5, 7, 8, 10, 12) and v.day == 31) or v.day in (28, 29, 30) and v.month in (2, 4, 6, 9, 11) else f"{v.day} {_EN[v.month - 1]} {v.year}"
    t = " ".join(western(v).split())
    if not t or len(t) > 34 or not re.search(r"\d", t) and not re.search(r"\u0627\u0644\u0631\u0628\u0639|half", t):
        return ""
    m = _PERIOD.match(t)
    if not m or m.group("yy") and not m.group("pre"):
        return ""
    if m.group("nm") and not (1 <= int(m.group("nm")) <= 12 or 1 <= int(m.group("nd")) <= 12):
        return ""
    if m.group("iy") and m.group("im"):
        if not 1 <= int(m.group("im")) <= 12:
            return t
        return f"{_EN[int(m.group('im')) - 1]} {m.group('iy')}"
    if m.group("ny"):
        mo = int(m.group("nm")) if int(m.group("nm")) <= 12 else int(m.group("nd"))
        return f"{_EN[mo - 1]} {_year(m.group('ny'))}"
    return t.strip(" .:")


def _year(s: str) -> int:
    n = int(re.sub(r"\D", "", s))
    return n if n > 99 else 2000 + n if n < 80 else 1900 + n


_AR_Q = {"\u0627\u0644\u0623\u0648\u0644": "q1", "\u0627\u0644\u062b\u0627\u0646\u064a": "q2", "\u0627\u0644\u062b\u0627\u0644\u062b": "q3", "\u0627\u0644\u0631\u0627\u0628\u0639": "q4"}


@lru_cache(maxsize=20000)
def key(p: str) -> tuple:
    """(year, part) to compare two ways of writing one period: "FY26", "2026E" and "2026" are one; so are "1Q26" and "Q1 2026"."""
    m = _PERIOD.match(" ".join(western(p).split()))
    if not m:
        return (0, str(p).strip().lower())
    g = m.groupdict()
    if g["rel"]:
        return (0, re.sub(r"\s+", " ", g["rel"].lower().replace("yr", "year")))
    ltm = "ltm" if re.match(r"(?i)[ln]tm|ttm", g["pre"] or "") else ""
    if g["mon"] or g["mon2"]:
        mo = _MONTHS[(g["mon"] or g["mon2"]).lower()]
        return (_year(g["my"] or g["my2"]), f"{ltm}m{mo}")
    if g["ny"]:
        return (_year(g["ny"]), f"m{int(g['nm'])}")
    if g["iy"] and 1 <= int(g["im"]) <= 12:
        return (int(g["iy"]), f"m{int(g['im'])}")
    if g["sy"] or g["iy"]:
        return (_year(g["sy2"] or g["im"]), ltm)
    if g["sub"] or g["sub2"]:
        s = (g["sub"] or g["sub2"]).lower()
        s = "h1" if s == "first half" else "h2" if s == "second half" else next((v for k, v in _AR_Q.items() if s.endswith(k)), s)
        s = s[::-1] if s[0].isdigit() else s
        s = "q" + s[1] if s[0] == "t" else "h" + s[1] if s[0] == "s" else s
        y = g["qy"] or g["y2"]
        return (_year(y) if y else 0, s)
    return (_year(g["y"] or g["yy"]), ltm)


def year_of(p: str) -> int:
    return key(p)[0] if p else 0


def same_period(a: str, b: str) -> bool:
    """One period, or a year and a date in it ("2026" and "Mar 2026")."""
    x, y = key(a), key(b)
    return x == y or bool(x[0]) and x[0] == y[0] and (not x[1] or not y[1])
