"""Units, periods and numbers as finance people write them in a workbook, a memo or a slide: English, French and Arabic. No model.

    parse_unit("($m)") -> "$m"       parse_unit("en millions d'euros", loose=True) -> "€m"
    period("31/03/2026") -> "Mar 2026"       year_of("FY2026/27") -> 2027
    parts("€m") -> ("€", 1e6)"""
from __future__ import annotations

import re
from datetime import date, datetime
from functools import lru_cache

from engines.sheets.vocab import Words, brackets, cut, digits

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
_LANDS = Words({"us; u.s.; american; am\u00e9ricain(s); أمريكي(ة); أميركي(ة); امريكي(ة)": "us", "british; sterling; britannique(s); إسترليني(ة); استرليني(ة); بريطاني(ة)": "gb", "egyptian; \u00e9gyptien(ne)(s); مصري(ة)": "eg", "lebanese; libanaise(s); لبناني(ة)": "lb",
       "syrian; syrienne(s); سوري(ة)": "sy", "sudanese; soudanaise(s); سوداني(ة)": "sd", "canadian; canadien(s); كندي(ة)": "ca", "australian; australien(s); أسترالي(ة); استرالي(ة)": "au", "new zealand; n\u00e9o-z\u00e9landais": "nz", "hong kong": "hk", "singapore": "sg",
       "taiwan": "tw", "swiss; suisse(s); سويسري(ة)": "ch", "cfa": "xo", "swedish; su\u00e9doise(s)": "se", "norwegian; norv\u00e9gienne(s)": "no", "danish; danoise(s)": "dk", "icelandic; islandaise(s)": "is", "saudi; saoudien(s); سعودي(ة)": "sa",
       "qatari; qatarien(s); قطري(ة)": "qa", "omani; omanais; عماني(ة)": "om", "yemeni; y\u00e9m\u00e9nite(s); يمني(ة)": "ye", "iranian; iranien(s); إيراني(ة); ايراني(ة)": "ir", "uae; emirati; \u00e9mirati(s); إماراتي(ة); اماراتي(ة)": "ae", "moroccan; marocain(s); مغربي(ة)": "ma",
       "kuwaiti; kowe\u00eftien(s); كويتي(ة)": "kw", "bahraini; bahre\u00efnien(s); بحريني(ة)": "bh", "jordanian; jordanien(s); أردني(ة); اردني(ة)": "jo", "iraqi; irakien(s); عراقي(ة)": "iq", "tunisian; tunisien(s); تونسي(ة)": "tn", "algerian; alg\u00e9rien(s); جزائري(ة)": "dz",
       "libyan; libyen(s); ليبي(ة)": "ly", "serbian; serbe(s)": "rs", "mexican; mexicain(s)": "mx", "philippine; philippin(s)": "ph", "argentine; argentin(s)": "ar", "chilean; chilien(s)": "cl", "colombian; colombien(s)": "co", "uruguayan; uruguayen(s)": "uy",
       "indian; indienne(s); هندي(ة)": "in", "pakistani; pakistanaise(s); باكستاني(ة)": "pk", "sri lankan": "lk", "nepalese; n\u00e9palaise(s)": "np", "mauritian; mauricienne(s)": "mu", "turkish; turque(s); تركي(ة)": "tr", "kenyan; k\u00e9nyan(s); كيني(ة)": "ke",
       "tanzanian; tanzanien(s)": "tz", "ugandan; ougandais": "ug", "brazilian; br\u00e9silien(s)": "br", "south african; sud-africain(s)": "za", "korean; south korean; cor\u00e9en(s)": "kr", "romanian; roumain(s)": "ro", "bulgarian; bulgare(s)": "bg"})
# (its name, the currency when nobody says whose, the currency of each country that has one of that name). "" : known to be money, not which
_NAMES = Words({
    "dollar(s); دولارات; دولار": ("$", {"us": "$", "ca": "CAD", "au": "AUD", "nz": "NZD", "hk": "HKD", "sg": "SGD", "tw": "TWD"}), "euro(s); يورو(هات)": ("\u20ac", {}),
    "pound(s); sterling; livre(s)": ("\u00a3", {"gb": "\u00a3", "eg": "EGP", "lb": "LBP", "sy": "SYP", "sd": "SDG"}),
    "جنيهات; جنيه": ("EGP", {"gb": "\u00a3", "eg": "EGP", "sd": "SDG"}),
    "riyal(s); riyaux; rial(s); ريالات; ريال": ("SAR", {"sa": "SAR", "qa": "QAR", "om": "OMR", "ye": "YER", "ir": "IRR"}),
    "dirham(s); dhs; درهم; دراهم": ("AED", {"ae": "AED", "ma": "MAD"}),
    "dinar(s); دينار; دنانير": ("", {"kw": "KWD", "bh": "BHD", "jo": "JOD", "iq": "IQD", "tn": "TND", "dz": "DZD", "ly": "LYD", "rs": "RSD"}),
    "franc(s); فرنك(ات)": ("", {"ch": "CHF", "xo": "XOF"}), "krone; kroner; kronen; kronor; krona(s); couronne(s)": ("", {"se": "SEK", "no": "NOK", "dk": "DKK", "is": "ISK"}),
    "peso(s)": ("", {"mx": "MXN", "ph": "PHP", "ar": "ARS", "cl": "CLP", "co": "COP", "uy": "UYU"}),
    "rupee(s); roupie(s); روبيات; روبية": ("", {"in": "INR", "pk": "PKR", "lk": "LKR", "np": "NPR", "mu": "MUR"}),
    "lira(s); ليرات; ليرة": ("", {"tr": "TRY", "lb": "LBP", "sy": "SYP"}), "shilling(s); شلن(ات)": ("", {"ke": "KES", "tz": "TZS", "ug": "UGX"}), "yen(s)": ("JPY", {}),
    "yuan(s); renminbi; rmb": ("CNY", {}), "won": ("KRW", {"kr": "KRW"}), "rand(s)": ("ZAR", {"za": "ZAR"}), "reais; real; r\u00e9aux": ("BRL", {"br": "BRL"}),
    "naira(s)": ("NGN", {}), "cedi(s)": ("GHS", {}), "baht(s)": ("THB", {}), "ringgit(s)": ("MYR", {}), "rupiah(s)": ("IDR", {}), "dong": ("VND", {}),
    "shekel(s); شيكل": ("ILS", {}), "zloty; zlotys; zlotych; zlote": ("PLN", {}), "forint(s)": ("HUF", {}), "korun; koruna; koruny": ("CZK", {}),
    "leu; lei": ("RON", {"ro": "RON"}), "lev; leva": ("BGN", {"bg": "BGN"}), "hryvnia(s)": ("UAH", {}), "rouble(s); ruble(s)": ("RUB", {}), "tenge(s)": ("KZT", {}),
    "taka(s)": ("BDT", {}), "birr(s)": ("ETB", {})})
_WORDLIKE = {"won", "real", "rand", "rands", "dong", "lev", "leu", "livre", "livres"}      # words of their own: a currency only beside a scale or a country
_SCALE = {"k": 1e3, "'000": 1e3, "'000s": 1e3, "000": 1e3, "000s": 1e3, "thousand": 1e3, "thousands": 1e3, "milliers": 1e3, "millier": 1e3, "\u0623\u0644\u0641": 1e3, "\u0627\u0644\u0641": 1e3, "آلاف": 1e3, "الاف": 1e3,
          "m": 1e6, "mn": 1e6, "mm": 1e6, "mio": 1e6, "million": 1e6, "millions": 1e6, "\u0645\u0644\u064a\u0648\u0646": 1e6, "\u0645\u0644\u0627\u064a\u064a\u0646": 1e6,
          "bn": 1e9, "b": 1e9, "billion": 1e9, "billions": 1e9, "milliard": 1e9, "milliards": 1e9, "md": 1e9, "mds": 1e9, "\u0645\u0644\u064a\u0627\u0631": 1e9, "مليارات": 1e9,
          "tn": 1e12, "trn": 1e12, "trillion": 1e12, "trillions": 1e12, "تريليون": 1e12, "lakh": 1e5, "lakhs": 1e5, "crore": 1e7, "crores": 1e7, "cr": 1e7}
# the same in German, Spanish, Portuguese, Italian and Dutch. "Miles" alone is a distance: _coded
_ABROAD = {**dict.fromkeys(("tsd", "tsd.", "tausend", "milhares", "migliaia", "duizend", "duizenden"), 1e3),
           **dict.fromkeys(("mio.", "millionen", "millones", "mill\u00f3n", "milh\u00f5es", "milh\u00e3o", "milioni", "milione", "miljoen"), 1e6),
           **dict.fromkeys(("mrd", "mrd.", "milliarden", "miliardi", "miliardo", "miljard", "mil millones"), 1e9)}
_SCALE.update(_ABROAD)
SUFFIX = {1.0: "", 1e3: "k", 1e5: "lakh", 1e6: "m", 1e7: "cr", 1e9: "bn", 1e12: "tn"}
_LONG = {1e3: "thousand", 1e5: "lakh", 1e6: "million", 1e7: "crore", 1e9: "billion", 1e12: "trillion"}
_words = lambda xs: "|".join(sorted((re.escape(x) for x in xs), key=len, reverse=True))  # noqa: E731
_C = rf"(?i:{_words([*_SIGNS, 'usd', 'eur', 'gbp', *(c.lower() for c in _ANY_CASE)])})|(?-i:{_words(_CODES)})"
_S = _words(_SCALE)
_OFS = r"(?:of\s+|d[ei]\s+|d['\u2019]\s*)?"
_CS = re.compile(rf"(?i)(?<![\w$])(?:(?P<c>{_C})[\s,]*(?P<s>{_S})?|(?P<s2>{_S})\s*{_OFS}(?P<c2>{_C})?)(?![\w])")
_FILL = Words("all; figures; amounts; values; in; en; of; de; unless; otherwise; stated; shown; expressed; exprim*; chiffres; montants; d'; d\u2019")
_PLAIN = Words({"%; per cent; percent; pct; pour cent; pourcent; \u066a; percentage": "%", "x; \u00d7; times; fois; multiple": "x", "bp(s); basis points; pdb": "bps"})
_MEASURE = "day(s); jours; \u064a\u0648\u0645; month(s); mois; year(s); yr(s); ans; shares; units; rooms; keys; fte(s)"
_SIZE = "sq ft; sq. ft; sqft; sq m; sq. m; sqm; m2; m\u00b2; km; km2; km\u00b2; square metre(s); square meter(s); square feet; hectare(s); acre(s); kw; mw; gw; kwh; mwh; gwh; kg; tonne(s); litre(s); barrel(s)"
_SIZES = Words(_SIZE)                                                                       # an area, a weight, a power: never the name of a line
_MEASURE += "; " + _SIZE
_MEASURES = Words(_MEASURE)
TIME = Words("day(s); week(s); month(s); quarter(s); year(s); yr(s); annum; an(s); jour(s); semaine(s); mois; trimestre(s); ann\u00e9e(s); يوم; شهر; سنة; عام; ليوم; لشهر; لسنة; لعام")
_THINGS = Words("share; action; unit; room; key; " + _MEASURE)                                # after a stroke: "rent/sq ft", not "USD/EUR"
AMOUNT = Words("cost(s); revenue(s); sales; value; price(s); pay; paid; payment(s); payroll; wage(s); salary; salaries; fee(s); expense(s); charge(s); tax(es); income; profit(s); spend; spending; "
                "bonus(es); capex; opex; rent(s); capital; proceeds; benefits; loan(s); debt; co\u00fbt(s); charges; ventes; chiffre")
_EACH = Words({"/; per; par; for each; each; لكل": "each", "لل*": "glued", "per cent": None, "a; an; في": "a"})


def western(t) -> str:
    return str(t).translate(_DIGITS)


def make(cur: str, scale: float) -> str:
    s = SUFFIX.get(scale, "")
    return (cur + (" " if len(cur) > 1 and s else "") + s) if cur else s


@lru_cache(maxsize=4096)
def _split(unit: str) -> tuple[str, float] | None:
    """("$", 1e6) of "$m", ("EGP", 1e6) of "EGP m", None of "days"."""
    cur = unit[:1] if unit[:1] in ("$", "\u20ac", "\u00a3") else unit[:3] if len(unit) > 2 and unit[:3].isalpha() and unit[:3].isascii() and unit[:3].isupper() else ""
    rest = unit[len(cur):].removeprefix(" ")
    return (cur, next(s for s, w in SUFFIX.items() if w == rest)) if rest in SUFFIX.values() else None


def parts(unit: str) -> tuple[str, float]:
    """("$", 1e6) of "$m"; ("", 1.0) of "x", "%", "days"."""
    return _split(unit or "") or ("", 1.0)


def money(unit: str) -> bool:
    return bool(unit) and _split(unit) is not None


def size(unit: str) -> float:
    """What one of it is worth: 1e6 of "$m", 1000 of "thousand cases", 1 of "days"."""
    first, _, rest = (unit or "").partition(" ")
    return parts(unit)[1] if money(unit) else _SCALE.get(first.lower(), 1.0) if rest.strip() else 1.0


def per(t: str, a: bool = False) -> list[tuple[int, int, str]]:
    """[(where "per" stands, where what follows it begins, its kind)] for "per", "each", "/" and, with `a`, "a" and "an"."""
    out = []
    for h in _EACH.all(t):
        at = h.start + 2 if h.value == "glued" else h.end
        at += len(t[at:]) - len(t[at:].lstrip())
        if (a or h.value != "a") and t[:h.start].strip() and at < len(t):
            out.append((h.start, at, "/" if t[h.start] == "/" else h.value))
    return out


def rate(name) -> bool:
    """A price or an amount for one of something ("cost per case", "rent/sq ft"): the scale of the sheet is not its scale. An amount per year is
    no rate: a sheet in thousands gives it in thousands too."""
    t = western(name)
    return any(t[y].isalnum() and t[:a].rstrip()[-1].isalnum() and not (h := TIME.starts(t[y:])) and "each" not in t[a:y].lower() and (how != "/" or _THINGS.starts(t[y:]) is not None)
               for a, y, how in per(t))


def _named_in(t: str) -> list[tuple[int, int, str, dict, str]]:
    """[(start, end, the currency it is when nobody says whose, {land: currency}, the land)] of the currencies a text gives by name."""
    out: list = []
    whose = _LANDS.all(t)
    for h in _NAMES.all(t):
        if out and h.start < out[-1][1]:                   # "pounds sterling" is one name
            continue
        a = next((x for x in whose if x.end < h.start and not t[x.end:h.start].strip(" -")), None)
        b = next((x for x in whose if x.start > h.end and not t[h.end:x.start].strip(" -")), None)
        land = next((x.value for x in (a, b) if x and x.value in h.value[1]), "")
        if land or not t[h.start:h.end].lower().startswith("livre"):      # a livre is a book
            out.append((a.start if a else h.start, b.end if b else h.end, *h.value, land))
    return out


@lru_cache(maxsize=4096)
def currency(name: str) -> tuple[str, frozenset, bool]:
    """(the currency a name, a sign or a code gives, every currency it may be, whether it is one without a scale beside it):
    "pounds" -> ("\u00a3", {"\u00a3", "EGP", "LBP", ...}, True), "Egyptian pounds" -> ("EGP", {"EGP"}, True), "won" -> ("KRW", {"KRW"}, False)."""
    t = " ".join(str(name).split())
    if t.lower() in _CUR:
        return _CUR[t.lower()], frozenset({_CUR[t.lower()]} - {""}), t.upper() not in _ACRONYMS
    for _, _, default, lands, land in _named_in(t)[:1]:
        of = lands.get(land, "")
        return of or default, frozenset({of} if of else {default, *lands.values()} - {""}), bool(of) or t.lower() not in _WORDLIKE
    return "", frozenset(), False


def name_after(t: str, at: int) -> tuple[int, int] | None:
    """(start, end) of the name of a currency right after a place in a text: "Egyptian pounds" of "12 million Egyptian pounds". 200 pounds of flour is a weight."""
    x = t[at:at + 60]
    got = next(iter(_named_in(x)), None)
    if not got or x[:got[0]].strip().lower() not in ("", "d'", "d\u2019", "de", "of") or x[got[0]:got[1]].lower() in ("pound", "pounds") and x[got[1]:].split()[:1] == ["of"]:
        return None
    return at + got[0], at + got[1]


def _arabic(w: str) -> str:
    """A word without "the" and "in": \u0628\u0627\u0644\u0645\u0644\u064a\u0648\u0646 -> \u0645\u0644\u064a\u0648\u0646. \u0627\u0644\u0641 is a thousand and has no article."""
    for pre in ("\u0628\u0627\u0644", "\u0627\u0644"):
        if w.startswith(pre) and w[len(pre):] not in ("", "\u0641", "\u0627\u0641"):
            return w[len(pre):]
    return w[1:] if w[:1] == "\u0628" and w[1:] in _SCALE else w


def _coded(t: str) -> str:
    """The text with every currency name as its sign or code: "thousands of Egyptian pounds" -> "thousands of EGP"."""
    for w, a, b in reversed(cut(t)):                       # "miles de euros" are thousands, "TEUR" and "T\u20ac" too
        if w == "miles" and t[b:b + 4].lower() == " de ":
            t = t[:a] + "milliers" + t[b:]
        elif w == "teur" or w == "t" and t[b:b + 1] == "\u20ac" and t[a] == "T":
            t = t[:a] + "k\u20ac" + t[b + (w == "t"):]
    scaled = any(w in _SCALE for w, _, _ in cut(t))
    for a, b, *_ in reversed(_named_in(t)):
        code, _, alone = currency(t[a:b])
        t = t[:a] + (code or "\u00a4") + t[b:] if alone or scaled else t
    for w, a, b in reversed(cut(t)):
        if w[0] in "\u0628\u0627" and w[0].isalpha():
            t = t[:a] + _arabic(w) + t[b:]
    return t


@lru_cache(maxsize=20000)
def parse_unit(text, loose: bool = False) -> str:
    """The unit a cell, a bracket or (loose) a title gives, "" when it gives none. A unit is a scale with a currency or a counted thing."""
    raw = western(text).strip()
    t = raw.strip("()[]").strip()
    if not t or len(t) > (160 if loose else 48):
        return ""
    if (h := _PLAIN.starts(t)) and h.start == 0 and (h.value == "%" and not t[h.end:h.end + 1].isalnum() or h.end == len(t)):
        return h.value
    if _MEASURES.whole(t) and not t.startswith("\u0627\u0644"):
        return t.lower()
    t = _coded(t)
    one = next(iter(per(t, a=True)), None)
    lead = t[:one[0]].strip() if one else t
    if one and _CS.fullmatch(t[one[1]:].strip()):          # an exchange rate has no scale. "EUR/USD" is the name of one
        return "" if "/" in t[one[0]:] or not _CS.fullmatch(lead) else " ".join(raw.strip("()[] ").lower().split())
    bare = " ".join(_FILL.without(lead).split()).strip(" .,:;-")
    if m := _CS.fullmatch(bare):
        c, s = m.group("c") or m.group("c2") or "", (m.group("s") or m.group("s2") or "").lower()
        return make(_CUR.get(c.lower(), ""), _SCALE.get(s, 1.0)) if (c or s != "cr" and not one) and (s or c.upper() not in _ACRONYMS) else ""
    if u := _count_unit(lead, raw != t and raw[:1] in "(["):
        return u if not loose or len(t) < 32 else SUFFIX[size(u)]
    if not loose:
        return ""
    for a, y, _ in reversed(per(t)):                      # "$m, rent per sq ft": the unit of the rest
        if t[y:y + 1].isalpha():
            t = t[:a].rstrip() + t[next((k for k in range(y, len(t)) if not (t[k].isalnum() or t[k] in "_.")), len(t)):]
    found = [x for x in _CS.finditer(t) if (x.group("c") or x.group("c2")) and (x.group("s") or x.group("s2"))]
    if found:
        m = found[-1]
        return make(_CUR.get((m.group("c") or m.group("c2")).lower(), ""), _SCALE[(m.group("s") or m.group("s2")).lower()])
    if inner := [u for a, b, x in brackets(t) if x and len(x) <= 24 and (u := parse_unit(x))]:
        return inner[-1]
    ps = cut(t)
    for i, (w, _, b) in enumerate(ps[1:], 1):              # "in thousands"
        if w in _SCALE and len(w) > 6 and w.isascii() and ps[i - 1][0] in ("in", "en", ",", ":") and t[ps[i - 1][2]:ps[i][1]].isspace() and not (t[b:b + 1].isspace() and t[b:].lstrip()[:1].isupper()):
            return SUFFIX[_SCALE[w]]
    return ""


def _count_unit(t: str, inside: bool) -> str:
    """"thousand cases" of "'000 cases" or "thousands of cases": a scale and whatever is counted. "Thousand Oaks" and "K Factor" are names."""
    t = t.strip(" .,:;-")
    size_, _, n = t.partition(" ")
    n = n.strip()
    for of in ("of ", "de ", "d'", "d\u2019"):
        n = n[len(of):].strip() if n.lower().startswith(of) else n
    if size_.lower() not in _SCALE or size_.lower() in ("b", "cr") or not n or len(n.split()) > 3 or not all(w[0].isalpha() for w in n.split()) or _CS.search(n) \
            or len(size_) == 1 and not (size_ + n).islower():
        return ""
    if not inside and size_[:1].isupper() and not t.isupper() and n[:1].isupper():
        return ""
    # a scale in another language stays in the words of the sheet
    return t.lower() if not size_.isascii() or size_.lower() in _ABROAD or size_.lower().startswith("milli") and size_.lower() not in ("million", "millions") else f"{_LONG[_SCALE[size_.lower()]]} {n.lower()}"


def _own_unit(t: str) -> str:
    """The unit in a bracket or after a comma of a label: there "tonnes per hectare" is one too."""
    if u := parse_unit(f"({t.strip()})"):
        return u
    x = western(t)
    return " ".join(t.lower().split()) if any(x[:a].strip().isalpha() and x[y].isalpha() and all(c.isalnum() or c in "_. " for c in x[y:]) for a, y, _ in per(x)[:1]) else ""


def _last(t: str) -> int:
    """Where the unit at the end of a label begins: "Revenue $m", "Price \u00a3 per case"; 0 when there is none."""
    ws = t.split(" ")
    for k in range(min(3, len(ws) - 1), 0, -1):
        tail = " ".join(ws[-k:])
        sign = next((c for c in sorted(_SIGNS, key=len, reverse=True) if tail.startswith(c.upper())), "")
        rest = tail[len(sign):].strip()
        one = rest.removeprefix("/").removeprefix("per ").strip()
        if tail == "%" or _SIZES.whole(tail) and ws[-k - 1][-1:].isalnum() and ws[-k - 1].lower() not in ("per", "a", "each", "par", "of", "de") or sign and (rest.lower() in ("k", "m", "bn", "tn") or one != rest and one and all(c.isalnum() or c == "_" for c in one)):
            return len(t) - len(tail)
    return 0


@lru_cache(maxsize=20000)
def told_last(t: str) -> str:
    """The money that the last words of a heading name: "Value USD", "Umsatz in Mio. EUR", "in thousands of dollars", "Ageing (USD)". Weaker than a unit of its own."""
    if money(u := label_unit(t)[1]):
        return u
    ws = _coded(western(" ".join(str(t).split()))).split(" ")
    return next((u for k in (4, 3, 2, 1) if len(ws) > k and money(u := parse_unit(" ".join(ws[-k:])))), "")


@lru_cache(maxsize=20000)
def label_unit(label) -> tuple[str, str]:
    """(the label without its unit, the unit): "Start revenue ($K)" -> ("Start revenue", "$k"); "Fees, % of price" keeps its words."""
    t = " ".join(str(label).split()).strip(" :")
    for a, b, x in reversed(brackets(t, "()[]")):
        if x and len(x) <= 48 and (u := _own_unit(x)):
            return ((t[:a].rstrip() + t[b:]).strip(" :,") or t), u
    at = max(t.rfind(","), t.rfind("\u060c"))
    x = t[at + 1:].strip() if at >= 0 else ""
    if x and len(x) <= 36 and (u := _own_unit(x)):
        return (t[:at].strip() if u != "%" or not any(len(w) > 2 for w, _, _ in cut(x)) else t), u
    if at := _last(t):
        return t[:at].strip(), parse_unit(t[at:])
    return t, ""


_SIGN = re.compile(rf"(?i:{_words(_SIGNS)})|\b(?:{_words(['USD', 'EUR', 'GBP', *_CODES])})(?![A-Z])")
_FORMAT = re.compile(r'"(?P<text>[^"]*)"|\\(?P<char>.)|(?P<gap>[_*].)|\[\$(?P<cur>[^\]-]*)[^\]]*\]|\[[^\]]*\]|(?P<n>[0#?.,]+)|(?P<other>.)')      # the pieces of a number format


@lru_cache(maxsize=20000)
def format_thing(fmt: str) -> str:
    """What a number format says it counts: "people" of '#,##0 "people"', "m\u00b2" of '0 "m\u00b2"', "" of '$0"m"' and '0.0"x"'."""
    code = str(fmt or "").split(";")[0]
    ms = list(_FORMAT.finditer(code))
    last = max((i for i, m in enumerate(ms) if m.lastgroup == "n" and any(c in m.group("n") for c in "0#?")), default=-1)
    t = "".join(m.group("text") or m.group("char") or (m.group("other") or "").replace(" ", "\0") for m in ms[last + 1:] if m.lastgroup).replace("\0", " ").strip() if last >= 0 else ""
    if not t or any(m.group("cur") for m in ms) or _SIGN.search(code) or "%" in code:
        return ""
    if _MEASURES.whole(t):
        return t
    ws = t.lower().split()
    return t if len(ws) <= 2 and all(w.isalpha() and len(w) > 2 and w not in _SCALE for w in ws) and not _PLAIN.find(t) and not _EACH.find(t) else ""


@lru_cache(maxsize=20000)
def format_unit(fmt: str) -> tuple[str, int, float]:
    """(unit, places, divisor) a number format shows: '0.0%' -> ("%", 1, 1), '$#,##0.0,,"m"' -> ("$m", 1, 1e6)."""
    got: dict = {k: [] for k in _FORMAT.groupindex}
    if (thing := format_thing(fmt)) and _MEASURES.whole(thing):
        return thing.lower(), max((len(x.partition(".")[2]) for x in _FORMAT.sub(lambda m: m.group("n") or " ", str(fmt).split(";")[0]).split()), default=0), 1.0
    for m in _FORMAT.finditer(str(fmt or "").split(";")[0]):
        if m.lastgroup:
            got[m.lastgroup].append(m.group(m.lastgroup))
    words, code = "".join(got["text"]) + " " + "".join(got["char"]), "".join(got["other"])
    cur = next((c for c in got["cur"] if c), "") or next((m.group(0) for m in [_SIGN.search(code) or _SIGN.search(words)] if m), "")
    cur = _CUR.get(cur.strip().lower(), cur.strip() if len(cur.strip()) == 3 and cur.strip().isalpha() and cur.strip().isupper() else "")
    places = next((len(x.partition(".")[2].rstrip(",")) for x in got["n"] if "." in x), 0)
    last = next((x for x in reversed(got["n"])), "")
    div = 1000.0 ** (len(last) - len(last.rstrip(","))) if any(c in x for x in got["n"] for c in "0#?") else 1.0
    if "%" in code:
        return "%", places, 1.0
    w = words.strip().lower()
    if w in ("x", "\u00d7", "bps", "bp"):
        return "bps" if w[0] == "b" else "x", places, 1.0
    s = next((k for k, _, _ in cut(w) if k in _SCALE and k.isascii() and k.isalpha() and k != "cr"), "")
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
    if not t or len(t) > 34 or not digits(t) and "\u0627\u0644\u0631\u0628\u0639" not in t and "half" not in t:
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
    n = int(digits(s))
    return n if n > 99 else 2000 + n if n < 80 else 1900 + n


_DAY = r"\d{1,2}(?:st|nd|rd|th|er)?"
# whatever has digits in a text and is no figure: a date, a span of years, a clock, a link, a file name, the mark of a source
_IN_TEXT = re.compile(rf"""(?ix)(?P<name>(?:https?://|data:\w+/)\S+|(?<!\S)\S+@\S+|\[\d+(?:,\s?\d+)*\]|(?<!\w)\w+\.(?:xlsx|docx|pptx|pdf)\b)
    |(?P<day>\b{_DAY}\s+(?:of\s+)?(?:{_M})\b\.?(?:,?\s+{_Y})?|\b(?:{_M})\.?\s+{_DAY}\b(?!\d)(?:,?\s+{_Y})?
        |\b\d{{1,2}}[/.-]\d{{1,2}}[/.-](?:19|20)?\d\d\b|\b{_Y}-(?:0\d|1[0-2])(?:-\d\d)?\b)
    |(?P<clock>\b\d{{1,2}}:\d\d\b|\b\d{{1,2}}\s?(?:am|pm)\b)
    |(?P<month>\b(?:{_M})\.?\s+{_Y}\b)
    |(?P<span>(?<!\d){_Y}\s?[/\u2013-]\s?(?:19|20)?\d\d\b(?!\s?%))
    |(?P<year>\b(?:(?:Q[1-4]|H[12]|[1-4]Q)[\s,.]*)?(?:(?:FYE?|CY)\s?)?{_Y}(?:[AEFBP]\b)?(?!\d|\s?%)|\b(?:Q[1-4]|H[12]|FY)\s?['\u2019]?\d\d\b)
    |(?P<nth>\byear\ \d{{1,2}}\b)""")


@lru_cache(maxsize=20000)
def dates(text: str) -> tuple:
    """((start, end, kind, the words), ...) of the dates and periods in a text, and of its links and file names: digits that are no figures."""
    return tuple((m.start(), m.end(), m.lastgroup, m.group(0)) for m in _IN_TEXT.finditer(western(text)))


def periods(text: str) -> list[str]:
    """Every period a text speaks of: ["Q1 2026", "FY27"]."""
    out: list = []
    for _, _, kind, t in dates(str(text)):
        two = [x.strip() for x in t.replace("\u2013", "-").split("-")] if kind == "span" else []
        if kind == "day" and (mon := next((w for w, _, _ in cut(t) if w in _MONTHS), "")):
            out += [f"{mon.capitalize()} {t[-4:]}"] if t[-4:].isdigit() else []
        elif kind == "day":
            out += [t] if t[:4].isdigit() or t[-4:].isdigit() else []
        elif kind not in ("name", "clock"):
            out += two if len(two) == 2 and len(two[1]) == 4 else [t]
    return [p for x in out if (p := period(x.strip()))]


def undated(text: str) -> str:
    """The text without its periods."""
    t = western(text)
    for a, b, kind, _ in reversed(dates(t)):
        if kind in ("span", "year"):
            t = t[:a] + " " + t[b:]
    return t


_AR_Q = {"\u0627\u0644\u0623\u0648\u0644": "q1", "\u0627\u0644\u062b\u0627\u0646\u064a": "q2", "\u0627\u0644\u062b\u0627\u0644\u062b": "q3", "\u0627\u0644\u0631\u0627\u0628\u0639": "q4"}


@lru_cache(maxsize=20000)
def key(p: str) -> tuple:
    """(year, part) to compare two ways of writing one period: "FY26", "2026E" and "2026" are one; so are "1Q26" and "Q1 2026"."""
    m = _PERIOD.match(" ".join(western(p).split()))
    if not m:
        return (0, str(p).strip().lower())
    g = m.groupdict()
    if g["rel"]:
        return (0, " ".join(g["rel"].lower().replace("yr", "year").split()))
    ltm = "ltm" if (g["pre"] or "").lower() in ("ltm", "ntm", "ttm") else ""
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
