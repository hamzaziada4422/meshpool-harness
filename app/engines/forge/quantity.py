"""Figures as people write them, in any language: "$4.2m", "37,5 %", "115 Mio. €", "(8)", "٣٠٠ مليون ريال". Only units are known here,
never what a sentence means.

    read(text)  -> [Figure]                  every figure of a text, with where it stands
    unit(text)  -> (kind, scale or None)     what "$m", "% of loans" or '"€"#,##0"m"' measures: "money", "%", "pp", "bp", "x", "scale" or "" """
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

_SCALE = {1e3: "k thousand thousands tsd tausend milliers ألف آلاف", 1e6: "m mm mn mio million millions millionen millones milioni milhões مليون ملايين",
          1e9: "b bn mrd md mds billion billions milliard milliards milliarden miliardi مليار مليارات", 1e12: "tn trn trillion trillions"}
_MONEY = ("usd eur gbp jpy chf cad aud nzd sek nok dkk sgd hkd cny inr egp sar aed kwd qar bhd omr jod mad tnd ngn kes zar try ils brl mxn clp cop pen pln czk huf ron "
          "krw twd thb idr myr php vnd pkr rub uah kzt dollar dollars euro euros pound pounds ريال درهم جنيه دولار دينار يورو ليرة")
WORDS = {w: ("scale", k) for k, ws in _SCALE.items() for w in ws.split()} | {w: ("money", None) for w in _MONEY.split()} | {
    "x": ("x", None), "times": ("x", None), "pp": ("pp", None), "pts": ("pp", None), "bp": ("bp", None), "bps": ("bp", None), "percent": ("%", None), "pct": ("%", None)}
_PLAIN = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬٪−×", "01234567890123456789.,%-x")      # one sign for one sign: places in the text stay
_SPACES = str.maketrans("", "", " \u00a0\u202f'’")
_NUMBER = re.compile(r"(?<![\d.,])(?:\d{1,3}(?:[ \u00a0\u202f'’]\d{3})+(?!\d)(?:[.,]\d+)?|\d+(?:[.,]\d+)*)")
_WORD = re.compile(r"[^\W\d_]+")


@dataclass(frozen=True)
class Figure:
    raw: str                 # as written, with its unit
    values: tuple            # what the digits may mean: "1.234" is 1234 or 1.234
    kind: str                # "money", "%", "pp", "bp", "x", "scale" ("1.2 million") or "" (a bare number)
    scale: float | None      # 1e6 in "$4m"; None when nothing says
    halves: tuple            # for each meaning, half of its last written digit
    sign: int                # -1 with a minus, 1 with a plus, 0 when it carries none
    bracket: bool            # "(8)"
    start: int
    end: int

    def year(self) -> bool:
        return not self.kind and len(self.raw) == 4 and self.raw.isdigit() and 1900 <= self.values[0] < 2100


def _money(ch: str) -> bool:
    return unicodedata.category(ch) == "Sc"


def _word(w: str):
    return WORDS.get(w.lower()) or (WORDS.get(w.lower()[1:]) if w[:1] == "و" else None)


def unit(*texts) -> tuple[str, float | None]:
    kind, scale = "", None
    for t in texts:
        t = str(t or "").translate(_PLAIN).partition("/")[0]           # "€/m²" is money, and not in millions
        found = [_word(m.group(0)) for m in _WORD.finditer(t) if t[m.end():m.end() + 1] not in ("²", "³")]
        got = {f[0] for f in found if f} | {"%" for c in t if c == "%"} | {"money" for c in t if _money(c)}
        kind = kind or next((k for k in ("%", "pp", "bp", "x", "money", "scale") if k in got), "")
        scale = scale or next((f[1] for f in found if f and f[1]), None)
    return kind, scale


def _meanings(digits: str) -> list[tuple[float, int]]:
    """What the digits may mean: [(value, how many of them stand after the decimal sign)]."""
    d = digits.translate(_SPACES)
    signs = [c for c in d if c in ".,"]
    if not signs:
        return [(float(d), 0)]
    if len(set(signs)) == 2 or len(signs) > 1:             # "1.234,5", "1,234,567"
        dec = signs[-1] if signs.count(signs[-1]) == 1 else ""
        whole, _s, part = d.rpartition(dec) if dec else (d, "", "")
        return [(float(whole.replace(".", "").replace(",", "") + ("." + part if part else "")), len(part))]
    whole, _s, part = d.partition(signs[0])
    if len(part) == 3 and whole != "0":
        both = [(float(whole + part), 0), (float(f"{whole}.{part}"), 3)]
        return both if signs[0] == "," else both[::-1]
    return [(float(f"{whole}.{part}"), len(part))]


def read(text) -> list[Figure]:
    said = str(text or "")
    t, out = said.translate(_PLAIN), []
    for m in _NUMBER.finditer(t):
        a, b = m.span()
        kind = scale = None
        before = re.search(r"([^\W\d_]*)([^\w\s()+-]?)([ \u00a0\u202f]?)$", t[:a])
        word, mark, gap = before.groups()
        if mark and _money(mark):
            kind, a = "money", before.start(2) - (len(word) if word.isupper() and len(word) <= 3 else 0)
        elif word and not mark and (_word(word) or ("",))[0] == "money":
            kind, a = "money", before.start(1)
        elif word and not mark and not gap:
            continue                                       # "Q3", "FY22", "CO2"
        while True:                                        # "115 Mio. €", "400 مليون ريال", "19bps"
            n = re.match(r"[ \u00a0\u202f]?(?:([^\W\d_]+)(\.(?=\s?[^\w\s]))?|(\S))", t[b:])
            if not n:
                break
            got = _word(n.group(1)) if n.group(1) else ("%", None) if n.group(3) == "%" else ("money", None) if _money(n.group(3)) else None
            if not got or got[0] == "scale" and (scale or t[b + n.end():b + n.end() + 1] in ("²", "³")) or got[0] != "scale" and kind:
                break
            kind, scale, b = got[0] if got[0] != "scale" else kind, got[1] or scale, b + n.end()
        if kind is None and _WORD.match(t[b:]):
            continue                                       # "2nd", "3D"
        means = _meanings(m.group(0))
        minus = t[a - 1:a] == "-" and (t[a - 2:a - 1] in ("", "(") or t[a - 2].isspace())
        bracket = t[a - 1:a] == "(" and t[b:b + 1] == ")"
        zeros = len(m.group(0)) - len(m.group(0).rstrip("0")) if means[0][0] >= 100 else 0         # "1,200" is a round figure
        out.append(Figure(said[a:b].strip(), tuple(v for v, _d in means), kind or ("scale" if scale else ""), scale, tuple(0.5 * 10.0 ** (-d or zeros) for _v, d in means),
                          -1 if minus else 1 if t[a - 1:a] == "+" else 0, bracket, a, b))
    for i in range(len(out) - 2, -1, -1):                  # "10-12%": the first end takes the unit of the second
        p, q = out[i], out[i + 1]
        if not p.kind and q.kind and t[p.end:q.start].strip() in ("-", "–", "—"):
            out[i] = Figure(p.raw, p.values, q.kind, q.scale, p.halves, p.sign, p.bracket, p.start, p.end)
    return out
