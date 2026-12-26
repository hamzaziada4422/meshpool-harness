"""The figures of an exhibit: what each is worth and counts in, and how a page in its language writes it.

    read(v, lang)              -> Amount, from a JSON number, a figure of the workbook ({"n", "unit", "places"}) or words
    one_scale(amounts, said)   -> all of them in one unit and one scale, or why that cannot be
    say(v, places, unit, lang) -> "8.9%", "8,9 %", "€1,200m", "1 200 M€"
    number_format(...)         -> the same for a native chart

Words are read by the figure book's one reader (engines/sheets/said.py). What it cannot read for certain is no figure: `why` says what
to ask the writer, and nothing is drawn. "1,250" is a thousand in English and one and a quarter in French."""
from __future__ import annotations

import contextlib
import contextvars
import math
import re
from typing import NamedTuple

from engines.sheets import said as S, units as U

LANG: contextvars.ContextVar = contextvars.ContextVar("page_language", default="en")       # two letters; "" when nobody knows
_NB, _THIN = "\u00a0", "\u202f"
# between thousands, before decimals, before a percent sign, the language number Office knows it by
_WRITES = {"en": (",", ".", "", ""), "ar": (",", ".", "", ""), "fr": (_THIN, ",", _NB, "40C"), "de": (".", ",", _NB, "407"), "es": (".", ",", _NB, "C0A"),
           "xx": (_THIN, ",", _NB, "40C"),                 # a language nobody named, whose figures have a decimal comma
           "it": (".", ",", "", "410"), "pt": (".", ",", "", "416"), "nl": (".", ",", "", "413")}
_SCALES = {"fr": {1e3: "k", 1e6: "M", 1e9: "Md"}, "de": {1e3: "Tsd. ", 1e6: "Mio. ", 1e9: "Mrd. "}, "es": {1e3: "k", 1e6: "M", 1e9: "mil M"},
           "it": {1e3: "k", 1e6: "mln ", 1e9: "mld "}, "pt": {1e3: "k", 1e6: "M", 1e9: "mil M"}, "nl": {1e3: "k", 1e6: "mln ", 1e9: "mld "},
           "ar": {1e3: "\u0623\u0644\u0641 ", 1e6: "\u0645\u0644\u064a\u0648\u0646 ", 1e9: "\u0645\u0644\u064a\u0627\u0631 "}}
_AR_MONEY = {"SAR": "\u0631\u064a\u0627\u0644", "AED": "\u062f\u0631\u0647\u0645", "EGP": "\u062c\u0646\u064a\u0647", "KWD": "\u062f\u064a\u0646\u0627\u0631", "$": "\u062f\u0648\u0644\u0627\u0631",
             "\u20ac": "\u064a\u0648\u0631\u0648", "\u00a3": "\u062c\u0646\u064a\u0647 \u0625\u0633\u062a\u0631\u0644\u064a\u0646\u064a"}


# the few words this code writes itself on a page, a memo or a summary tab, by language. One that is not here gets no English word: see word()
WORDS = {
    "en": {"rounded": "Rounded: shown figures can differ from their sum by the last digit.", "zero": "axis does not start at zero", "below": "shaded: below {}", "above": "shaded: above {}", "source": "Source: ", "from": "From", "to": "To", "paid": "What is paid", "case": "Case", "item": "Item", "value": "Value", "until": "{} to {}"},
    "fr": {"rounded": "Arrondi\u00a0: les chiffres affich\u00e9s peuvent diff\u00e9rer de leur somme au dernier chiffre.", "zero": "l'axe ne part pas de z\u00e9ro", "below": "gris\u00e9\u00a0: moins de {}", "above": "gris\u00e9\u00a0: plus de {}", "source": "Source\u00a0: ", "from": "De", "to": "\u00c0", "paid": "Ce qui est vers\u00e9", "case": "Cas", "item": "\u00c9l\u00e9ment", "value": "Valeur", "until": "{} \u00e0 {}"},
    "de": {"rounded": "Gerundet: Die gezeigten Zahlen k\u00f6nnen in der letzten Stelle von ihrer Summe abweichen.", "zero": "Achse beginnt nicht bei null", "below": "schattiert: unter {}", "above": "schattiert: \u00fcber {}", "source": "Quelle: ", "from": "Von", "to": "An", "paid": "Was gezahlt wird", "case": "Fall", "item": "Posten", "value": "Wert", "until": "{} bis {}"},
    "es": {"rounded": "Redondeado: las cifras mostradas pueden diferir de su suma en el \u00faltimo d\u00edgito.", "zero": "el eje no empieza en cero", "below": "sombreado: menos de {}", "above": "sombreado: m\u00e1s de {}", "source": "Fuente: ", "from": "De", "to": "A", "paid": "Qu\u00e9 se paga", "case": "Caso", "item": "Concepto", "value": "Valor", "until": "{} a {}"},
    "it": {"rounded": "Arrotondato: le cifre mostrate possono differire dalla loro somma nell'ultima cifra.", "zero": "l'asse non parte da zero", "below": "ombreggiato: sotto {}", "above": "ombreggiato: sopra {}", "source": "Fonte: ", "from": "Da", "to": "A", "paid": "Che cosa si paga", "case": "Caso", "item": "Voce", "value": "Valore", "until": "da {} a {}"},
    "pt": {"rounded": "Arredondado: os valores mostrados podem diferir da sua soma no \u00faltimo d\u00edgito.", "zero": "o eixo n\u00e3o come\u00e7a em zero", "below": "sombreado: abaixo de {}", "above": "sombreado: acima de {}", "source": "Fonte: ", "from": "De", "to": "Para", "paid": "O que se paga", "case": "Caso", "item": "Item", "value": "Valor", "until": "{} a {}"},
    "nl": {"rounded": "Afgerond: de getoonde cijfers kunnen in het laatste cijfer van hun som afwijken.", "zero": "as begint niet bij nul", "below": "gearceerd: onder {}", "above": "gearceerd: boven {}", "source": "Bron: ", "from": "Van", "to": "Aan", "paid": "Wat wordt betaald", "case": "Geval", "item": "Post", "value": "Waarde", "until": "{} tot {}"},
    "ar": {"rounded": "\u0627\u0644\u0623\u0631\u0642\u0627\u0645 \u0645\u0642\u0631\u0628\u0629\u060c \u0648\u0642\u062f \u062a\u062e\u062a\u0644\u0641 \u0639\u0646 \u0645\u062c\u0645\u0648\u0639\u0647\u0627 \u0641\u064a \u0627\u0644\u062e\u0627\u0646\u0629 \u0627\u0644\u0623\u062e\u064a\u0631\u0629.", "zero": "\u0627\u0644\u0645\u062d\u0648\u0631 \u0645\u0642\u0637\u0648\u0639", "below": "\u0627\u0644\u0645\u0638\u0644\u0644: \u0623\u0642\u0644 \u0645\u0646 {}", "above": "\u0627\u0644\u0645\u0638\u0644\u0644: \u0623\u0639\u0644\u0649 \u0645\u0646 {}", "source": "\u0627\u0644\u0645\u0635\u062f\u0631: ",
           "from": "\u0645\u0646", "to": "\u0625\u0644\u0649", "paid": "\u0645\u0627 \u064a\u062f\u0641\u0639", "case": "\u0627\u0644\u062d\u0627\u0644\u0629", "item": "\u0627\u0644\u0628\u0646\u062f", "value": "\u0627\u0644\u0642\u064a\u0645\u0629", "until": "\u0645\u0646 {} \u0625\u0644\u0649 {}"},
    "": {"zero": "\u2260 0", "below": "< {}", "above": "> {}", "until": "{}\u2013{}"}}


def word(k: str, tongue: str | None = None, *a) -> str:
    """A word of ours in the page's language; a sign, or nothing, for a language that is not in WORDS."""
    tongue = LANG.get() if tongue is None else tongue
    return WORDS.get(tongue or "en", WORDS[""]).get(k, "").format(*a)


class Amount(NamedTuple):
    n: float | None
    unit: str = ""                  # "%", "x", "bps", "\u20acm", "days" (engines/sheets/units.py)
    places: int = 0
    why: str = ""                   # words that are no certain figure: what to ask


def lang() -> str:
    return LANG.get()


@contextlib.contextmanager
def speaks(tongue: str):
    """The language the page is written in, while its figures are read and written."""
    was = LANG.set(str(tongue or "").lower()[:2])
    try:
        yield
    finally:
        LANG.reset(was)


def _places(v: float) -> int:
    """The decimals somebody wrote. A figure with more than three was worked out by a machine: two are enough."""
    t = f"{v:.6f}".rstrip("0").partition(".")[2]
    return len(t) if len(t) <= 3 else 2


def unit_of(words) -> str:
    """The unit a line such as "Loss, \u20ac million" or "Return, % a year" gives."""
    t = " ".join(str(words or "").split())
    return U.parse_unit(t) or U.label_unit(t)[1] or U.parse_unit(t, loose=True) or next((u for part in re.split(r"[,;\u060c(]", t) if (u := U.parse_unit(part))), "")


def read(v, in_: str | None = None) -> Amount:
    if v is None or isinstance(v, bool) or v == "":
        return Amount(None)
    if isinstance(v, dict):
        got = read(v.get("n") if "n" in v else v.get("value"), in_)
        return got._replace(unit=str(v.get("unit") or v.get("in") or got.unit), places=v["places"] if isinstance(v.get("places"), int) else got.places)
    if isinstance(v, (int, float)):
        return Amount(float(v), "", _places(float(v))) if math.isfinite(v) else Amount(None)
    t = " ".join(U.western(str(v)).replace("\u200e", "").replace("\u200f", "").split())
    if t.startswith("(") and t.endswith("%") and t[-2:-1] == ")":              # (4.2)%
        t = f"({t[1:-2]}%)"
    got = S.mentions(t)
    if not got and (n := S.value(t)) is not None and t.lstrip("-\u2212").isdigit():     # 2026 on its own is a year to the reader, and a figure in an exhibit
        return Amount(n)
    if not got:
        return Amount(None)
    ask = f"\"{t[:40]}\" is no figure that can be read for certain: write the number alone with a decimal point (1250 or 1.25), and its unit in \"in\""
    m = got[0]
    rest = (t[:m.start].strip(" +-\u2212("), t[m.end:].strip(" )."))
    more = rest[1] and U.parse_unit(rest[1])
    if len(got) > 1 or any(ch.isdigit() for r in rest for ch in r) or rest[0] or rest[1] and not (more and m.kind == "num"):
        return Amount(None, why=ask)
    core = re.search(r"\d[\d.,\u00a0\u202f ]*", m.text).group(0).strip(" .,\u00a0\u202f")
    if re.fullmatch(r"\d{1,3}[.,]\d{3}", core) and not (core[0] == "0" and core[1] == ".") and (lang() not in ("en", "ar") or core[1:].startswith(",") and core[0] == "0"):
        return Amount(None, why=ask)
    unit = m.kind if m.kind in ("%", "x", "bps") else U.make(m.cur, m.scale) if m.kind == "money" else more or ""
    return Amount(-m.n if m.neg else m.n, unit, min(3, m.places))


def _base(unit: str) -> tuple[str, float]:
    """(what is counted, how much of it one is): ("\u20ac", 1e6) of "\u20acm", ("%", .01) of "bps", ("cases", 1000) of "thousand cases"."""
    if unit in ("%", "bps"):
        return "%", 1.0 if unit == "%" else 0.01
    if unit == "x" or not unit:
        return unit, 1.0
    if U.money(unit):
        cur, scale = U.parts(unit)
        return "money " + cur, scale
    return (unit.partition(" ")[2] if U.size(unit) > 1 else unit), U.size(unit)


def one_scale(amounts: list[Amount], said: str = "") -> tuple[str, int, list[float | None], str]:
    """(the unit, its decimals, the figures in it, why not). said: the unit the exhibit gives for all of them ("" for none); a figure
    that brings its own is changed into the one unit of the chart."""
    got = [a for a in amounts if a.n is not None]
    own = [a.unit for a in got if a.unit]
    if not got:
        return said, 0, [None] * len(amounts), ""
    whats = {_base(u)[0] for u in own}
    if any(w not in ("money ", "") for w in whats):
        whats -= {"money "} if any(w.startswith("money ") and w != "money " for w in whats) else set()
    bare = [a for a in got if not a.unit]
    if said and (not whats or bare):
        w = _base(said)[0]
        whats |= {w} if not (w == "money " and any(x.startswith("money ") for x in whats)) else set()
    if len(whats) > 1:
        names = sorted({u for u in [*own, *([said] if bare and said else [])]})
        return "", 0, [], f"its figures are in different units ({', '.join(names)}): one exhibit, one measure; draw the others in an exhibit of their own"
    if not whats:
        return "", max([a.places for a in got] or [0]), [a.n for a in amounts], ""
    what = whats.pop()
    scales = {_base(u)[1] for u in own}
    if bare and not said and max(scales) > 1:
        return "", 0, [], (f"some of its figures say what they are in ({', '.join(sorted(set(own)))}) and some do not: give \"in\" for the exhibit, and every figure in it")
    asked = _base(said)[1] if said and _base(said)[0] in (what, "money ") else 0
    vals = [None if a.n is None else a.n * (_base(a.unit)[1] if a.unit else asked or 1.0) for a in amounts]
    most = max(abs(v) for v in vals if v is not None)
    if what == "%":
        to = 0.01 if own and set(own) == {"bps"} and said in ("", "bps") or said == "bps" and not own else 1.0
    elif asked > 1 or not what.startswith("money"):
        to = asked or min(scales or {1.0})
    elif not scales or max(scales) == 1.0:                 # whole euros: in millions once there are millions of them
        to = 1.0 if most < 1e6 or bare else 1e6 if most < 1e9 else 1e9
    else:
        big = sorted(s for s in scales if s > 1)
        to = next((s for s in big if most / s < 1e5), big[-1])
    places = []
    for a in got:
        f = (_base(a.unit)[1] if a.unit else asked or 1.0) / to
        places.append(a.places if f == 1 else max(0, a.places - round(math.log10(f))) if f > 1 else min(2, a.places + 1 if a.n % 1 or f > 1e-4 else 1))
    cur = what[6:] or (U.parts(said)[0] if said and U.money(said) else "") if what.startswith("money") else ""
    unit = (U.make(cur, to) if what.startswith("money") else "bps" if what == "%" and to == 0.01 else what if to == 1 or what in ("%", "x") else
            next((u for u in [said, *own] if u and _base(u)[1] == to), what))
    return unit, min(3, max(places)), [None if v is None else v / to for v in vals], ""


def parts(unit: str, tongue: str | None = None) -> tuple[str, str]:
    """What stands before and after a figure in this unit."""
    tongue = lang() if tongue is None else tongue
    space = _WRITES.get(tongue, _WRITES["en"])[2]
    if unit in ("", "x"):
        return "", unit
    if unit == "%":
        return "", space + "%"
    if unit == "bps":
        return "", _NB + "bps"
    if not U.money(unit):
        return "", _NB + unit
    cur, scale = U.parts(unit)
    if tongue not in _SCALES:
        return cur + (_NB if len(cur) > 1 else ""), U.SUFFIX.get(scale, "")
    cur = _AR_MONEY.get(cur, cur) if tongue == "ar" else cur
    big = _SCALES[tongue].get(scale, "").replace(" ", _NB)
    return "", _NB + big + (_NB if len(cur) > 1 and big and not big.endswith(_NB) else "") + cur


def say(v: float, places: int = 0, unit: str = "", tongue: str | None = None, plus: bool = False) -> str:
    """A figure as a page in this language writes it. In Arabic a sign and a percent stay on their side of the figure."""
    tongue = lang() if tongue is None else tongue
    thousand, point, *_ = _WRITES.get(tongue, _WRITES["en"])
    t = f"{abs(v):,.{places}f}"
    zero = not float(t.replace(",", ""))
    if zero:
        t = "0"
    t = t.replace(",", "\x00").replace(".", point).replace("\x00", thousand)
    before, after = parts(unit, tongue)
    sign = "" if zero else "\u2212" if v < 0 else "+" if plus else ""
    out = sign + before + t + after
    return f"\u200e{out}\u200e" if tongue == "ar" and (sign or after) else out


def number_format(places: int, unit: str, tongue: str | None = None) -> str:
    """For a chart: its figures follow the data when somebody changes it. The language number puts a comma for the decimals where the page
    is made into a PDF; Office uses what the computer is set to."""
    tongue = lang() if tongue is None else tongue
    before, after = (f'"{t}"' if t else "" for t in parts(unit, tongue))
    code = _WRITES.get(tongue, _WRITES["en"])[3]
    f = before + "#,##0" + ("." + "0" * places if places else "") + after
    at = f"[$-{code}]" if code else ""
    return f"{at}{f};{at}\u2212{f};{at}{before}0{after}"
