"""Units, periods and numbers as finance people write them in a workbook, a memo or a slide: English, French and Arabic. No model.

    parse_unit("($m)") -> "$m"       parse_unit("en millions d'euros", loose=True) -> "€m"
    period("31/03/2026") -> "Mar 2026"       year_of("FY2026/27") -> 2027
    parts("€m") -> ("€", 1e6)"""
from __future__ import annotations

import re
from datetime import date, datetime
from functools import lru_cache

_DIGITS = str.maketrans("\u0660\u0661\u0662\u0663\u0664\u0665\u0666\u0667\u0668\u0669\u06f0\u06f1\u06f2\u06f3\u06f4\u06f5\u06f6\u06f7\u06f8\u06f9\u066b", "01234567890123456789.", "\u066c")
_CODES = "EGP SAR AED QAR KWD BHD OMR JOD LBP MAD TND DZD CHF CAD AUD NZD JPY CNY INR TRY ZAR NGN KES SEK NOK DKK PLN SGD HKD BRL MXN".split()
_CUR = {"us$": "$", "usd": "$", "$": "$", "dollars": "$", "dollar": "$", "eur": "\u20ac", "\u20ac": "\u20ac", "euros": "\u20ac", "euro": "\u20ac", "gbp": "\u00a3", "\u00a3": "\u00a3", "\u00a5": "JPY",
        "\u062f\u0648\u0644\u0627\u0631": "$", "\u064a\u0648\u0631\u0648": "\u20ac", "\u062c\u0646\u064a\u0647": "EGP", "\u0631\u064a\u0627\u0644": "SAR", "\u062f\u0631\u0647\u0645": "AED", **{c.lower(): c for c in _CODES}}
_SCALE = {"k": 1e3, "'000": 1e3, "'000s": 1e3, "000": 1e3, "000s": 1e3, "thousand": 1e3, "thousands": 1e3, "milliers": 1e3, "\u0623\u0644\u0641": 1e3, "\u0627\u0644\u0641": 1e3,
          "m": 1e6, "mn": 1e6, "mm": 1e6, "mio": 1e6, "million": 1e6, "millions": 1e6, "\u0645\u0644\u064a\u0648\u0646": 1e6, "\u0645\u0644\u0627\u064a\u064a\u0646": 1e6,
          "bn": 1e9, "b": 1e9, "billion": 1e9, "billions": 1e9, "milliard": 1e9, "milliards": 1e9, "md": 1e9, "mds": 1e9, "\u0645\u0644\u064a\u0627\u0631": 1e9}
SUFFIX = {1.0: "", 1e3: "k", 1e6: "m", 1e9: "bn"}
_C = "|".join(sorted((re.escape(c) for c in _CUR), key=len, reverse=True))
_S = "|".join(sorted((re.escape(s) for s in _SCALE), key=len, reverse=True))
_CS = re.compile(rf"(?i)(?<![\w$])(?:(?P<c>{_C})\s*(?P<s>{_S})?|(?P<s2>{_S})\s*(?:of\s+|de\s+|d['\u2019]\s*)?(?P<c2>{_C})?)(?![\w])")
_FILL = re.compile(r"(?i)\b(?:all|figures|amounts|values|in|en|of|de|unless|otherwise|stated|shown|expressed|exprim\w+|chiffres|montants)\b|\u0628|\bd['\u2019]")
_PCT = re.compile(r"(?i)^(?:%|per ?cent|pct|pour ?cent|\u066a|percentage)(?=\W|$)")
_PER = re.compile(r"(?i)\s*(?:/|\bper\b|\bpar\b|\u0644\u0644|\u0644\u0643\u0644)\s*(?:share|action|unit|\u0633\u0647\u0645).*$")


def western(t) -> str:
    return str(t).translate(_DIGITS)


def make(cur: str, scale: float) -> str:
    s = SUFFIX.get(scale, "")
    return (cur + (" " if len(cur) > 1 and s else "") + s) if cur else s


def parts(unit: str) -> tuple[str, float]:
    """("$", 1e6) of "$m"; ("", 1.0) of "x", "%", "days"."""
    m = re.fullmatch(r"(\$|\u20ac|\u00a3|[A-Z]{3})? ?(k|m|bn)?", unit or "")
    return (m.group(1) or "", {"k": 1e3, "m": 1e6, "bn": 1e9}.get(m.group(2) or "", 1.0)) if m else ("", 1.0)


def money(unit: str) -> bool:
    return bool(unit) and re.fullmatch(r"(?:\$|\u20ac|\u00a3|[A-Z]{3})? ?(?:k|m|bn)?", unit) is not None


@lru_cache(maxsize=20000)
def parse_unit(text, loose: bool = False) -> str:
    """The unit a cell, a bracket or (loose) a title gives, "" when it gives none."""
    t = western(text).strip().strip("()[]").strip()
    if not t or len(t) > (160 if loose else 32):
        return ""
    if _PCT.match(t):
        return "%"
    if re.fullmatch(r"(?i)x|\u00d7|times|fois|multiple", t):
        return "x"
    if re.fullmatch(r"(?i)bps?|basis points|pdb", t):
        return "bps"
    if m := re.fullmatch(r"(?i)(days?|jours|\u064a\u0648\u0645|months?|mois|years?|yrs?|ans|shares|units|sq ?ft|sqm|m2|m\u00b2|mw|mwh|tonnes?|rooms|keys)", t):
        return m.group(1).lower()
    t = re.sub("^\u0628?\u0627\u0644(?=\\w)", "", t)                        # "\u0628\u0627\u0644\u0645\u0644\u064a\u0648\u0646" -> "\u0645\u0644\u064a\u0648\u0646"
    bare = re.sub(r"\s+", " ", _FILL.sub(" ", _PER.sub("", t))).strip(" .,:;-")
    m = _CS.fullmatch(bare)
    if not m and re.search(r"[\u0600-\u06ff]", bare):                     # "\u0645\u0644\u064a\u0648\u0646 \u0631\u064a\u0627\u0644 \u0633\u0639\u0648\u062f\u064a"
        m = _CS.match(bare)
    if not m and loose:
        found = [x for x in _CS.finditer(_PER.sub("", t)) if (x.group("c") or x.group("c2")) and (x.group("s") or x.group("s2"))]
        found = found or [x for x in re.finditer(r"\(([^()]{1,24})\)", t) if parse_unit(x.group(1))]
        if not found:
            m = re.search(r"(?i)\b(?:in|en)\s+(thousands|millions|billions|milliers|milliards)\b", t)
            return SUFFIX[_SCALE[m.group(1).lower()]] if m else ""
        m = found[-1]
        if m.re is not _CS:
            return parse_unit(m.group(1))
    if not m:
        return ""
    c, s = m.group("c") or m.group("c2") or "", m.group("s") or m.group("s2") or ""
    return make(_CUR.get(c.lower(), ""), _SCALE.get(s.lower(), 1.0))


@lru_cache(maxsize=20000)
def label_unit(label) -> tuple[str, str]:
    """(the label without its unit, the unit): "Start revenue ($K)" -> ("Start revenue", "$k"); "Fees, % of price" keeps its words."""
    t = " ".join(str(label).split()).strip(" :")
    for m in reversed(list(re.finditer(r"\s*[(\[]([^()\[\]]{1,28})[)\]]", t))):
        if u := parse_unit(m.group(1)):
            return ((t[:m.start()] + t[m.end():]).strip(" :,") or t), u
    if m := re.search(r"[,\u060c]\s*([^,\u060c]{1,24})$", t):
        if u := parse_unit(m.group(1)):
            return (t[:m.start()].strip() if not re.search(r"\w{3,}", m.group(1)) or u != "%" else t), u
    if m := re.search(r"\s(%|\$m|\u20acm|\u00a3m|\$k|\$bn)$", t):
        return t[:m.start()].strip(), parse_unit(m.group(1))
    return t, ""


@lru_cache(maxsize=20000)
def format_unit(fmt: str) -> tuple[str, int, float]:
    """(unit, places, divisor) a number format shows: '0.0%' -> ("%", 1, 1), '$#,##0.0,,"m"' -> ("$m", 1, 1e6)."""
    f = str(fmt or "").split(";")[0]
    f = re.sub(r"\[(?!\$)[^\]]*\]", "", f)
    words = "".join(re.findall(r'"([^"]*)"', f)) + " " + "".join(re.findall(r"\\(.)", f))
    code = re.sub(r'"[^"]*"|\\.|_.|\*.', "", f)
    cur = next(iter(re.findall(r"\[\$([^\]-]*)", f)), "") or next((c for c in ("$", "\u20ac", "\u00a3") if c in code or c in words), "") or next((c for c in _CODES if c in words or c in code), "")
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
    s = next((k for k in re.findall(r"[a-z]+", w) if k in _SCALE), "")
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
