"""What a range over the periods, or a figure some periods back, means once one more period comes.

    lengths("Sales, last 3 months")     [(3, 1)]      how many, and of how many months each (0: periods)
    spans_named("Year to date")         {12}          a unit without a number: the year, the quarter
    named("Second quarter so far")      [When("cal", 3, 6)]
    of_range(ln, a, z, ...)             ("end", "")   it grows; ("on", "") it keeps its length and moves along; the second: what to ask when it could be either

One rule for every range, wherever it stands (a cell, a name, a chart): it keeps its length when its words or its own arithmetic give one, or when it starts
somewhere inside; it keeps its start when that is the first period, the first forecast, the first figure of its row or the first month of the year or quarter
that is still running. Where both can be meant it does the likelier and is put to the person as a question."""
from __future__ import annotations

import re

from engines.sheets import words as W
from meshpool_harness import xl_periods as P

_COUNT = {W.norm(w).strip(): n for n, ws in enumerate((
    "one un une ein eine uno una واحد واحدة", "two deux zwei dos due اثنين اثنان", "three trois drei tres tre ثلاثة ثلاث", "four quatre vier cuatro quattro أربعة أربع",
    "five cinq fünf cinco cinque خمسة خمس", "six sechs seis sei ستة ست", "seven sept sieben siete sette سبعة سبع", "eight huit acht ocho otto ثمانية ثماني",
    "nine neuf neun nueve nove تسعة تسع", "ten dix zehn diez dieci عشرة عشر", "eleven onze elf once undici", "twelve douze zwölf doce dodici"), 1) for w in ws.split()}
_NTH = {W.norm(w).strip(): n for n, ws in enumerate((
    "first 1st premier première erstes الأول", "second 2nd deuxième zweites الثاني", "third 3rd troisième drittes الثالث", "fourth 4th quatrième viertes الرابع"), 1) for w in ws.split()}
_MONTHS = {"Y": 12, "Q": 3, "M": 1, "N": 0}
_UNIT = {**{w: _MONTHS[k] for w, k in W._STEP.items() if k in _MONTHS}, **{W.norm(w).strip(): n for w, n in (
    ("سنوات", 12), ("السنة", 12), ("العام", 12), ("أشهر", 1), ("شهور", 1), ("الشهر", 1), ("أرباع", 3), ("الربع", 3), ("annual", 12), ("annuel", 12), ("jahr", 12), ("jahre", 12),
    ("monat", 1), ("monate", 1), ("quartal", 3), ("quartale", 3), ("ytd", 12), ("qtd", 3), ("mtd", 1))}}
_PAIR = {W.norm(w).strip(): n for w, n in (("شهرين", 1), ("سنتين", 12), ("عامين", 12), ("ربعين", 3))}
_SHORT = re.compile(r"(?<![^\W_])(?:[lLnN])?(\d{1,2})\s?([mMqQyY])(?:rs?|ths?|trs?)?(?![^\W_])")
_TWELVE = re.compile(r"(?<![^\W_])[LTNltn]TM(?![^\W_])")
# 28, '28, CY28, 28E: a year in two digits, when the timeline has that year
_TWO = re.compile(r"(?<![\w.,/%\u2013-])(?:[CcFf][Yy]|['\u2018\u2019])?(\d\d)[AEFBPaefbp]?(?![\w%/\u2013-]|[.,]\d)")
SO_FAR = re.compile(r"(?i)so far|to[ -]date|\b[yqm]td\b|cumul|\bbisher|aufgelaufen|kumul|à ce jour|a ce jour|hasta la fecha|ad oggi|حتى الآن|حتى الان|حتى تاريخه|منذ بداية")
LATEST = re.compile(r"(?i)\b(?:latest|last|closing|ending|at the end|year[ -]end|end of|balance)\b|fin de|dernier|\bletzte|\bEnde\b|نهاية|آخر|اخر")
_HALF = re.compile(r"(?i)half[ -]?year|halbjahr|semest|نصف (?:ال)?(?:سنة|سنوي|عام)|(?:النصف|نصف السنة)")
_HALVES = re.compile(r"(?i)\b(?:(?P<a>[12])\.?\s?(?:halbjahr|half\b|h\b|semestre)|(?:h|semestre )(?P<b>[12])\b|(?P<c>first|second|premier|erstes|zweites|primer|segundo) (?:half|semestre|halbjahr)|النصف (?P<d>الأول|الاول|الثاني))")
_BOTH = re.compile(r"(?<![\d./-])(\d\d)[AEFBPaefbp]?\s*[-/\u2013]\s*(\d\d)[AEFBPaefbp]?(?![\w./-])")


def _words(text) -> list:
    return W.norm(re.sub(r"[-_]", " ", str(text))).split()


def lengths(text) -> list[tuple[int, int]]:
    """Every length the words give: [(how many, months of each)]. "Three-year sales", "last six months", "L3M", "LTM", "3 derniers mois"."""
    out = [(int(m[1]), _MONTHS[m[2].upper()]) for m in _SHORT.finditer(str(text))] + [(12, 1) for _ in _TWELVE.finditer(str(text))]
    ws = _words(text)
    for k, w in enumerate(ws):
        if w in _PAIR:
            out.append((2, _PAIR[w]))
        n = _COUNT.get(w) or (int(w) if w.isdigit() and len(w) <= 2 else 0)
        if not n or k and ws[k - 1] in _UNIT and w.isdigit():       # Year 3, month 12: a place and no length
            continue
        for x in ws[k + 1:k + 4]:
            if x in _UNIT:
                out.append((n, _UNIT[x]))
                break
            if x in _COUNT or x[:1].isdigit():
                break
    return list(dict.fromkeys(out))


def spans_named(text) -> set[int]:
    """The units a text names without a number: {12} for "Orders, year to date", {3} for "This quarter"."""
    ws = _words(text)
    half = {6} if _HALF.search(str(text)) and not _HALVES.search(str(text)) and not any(n for n, u in lengths(text) if u == 12) else set()
    with_number = {k for k, w in enumerate(ws) for j in range(max(0, k - 3), k) if w in _UNIT and (ws[j] in _COUNT or ws[j].isdigit())}
    return {_UNIT[w] for k, w in enumerate(ws) if w in _UNIT and k not in with_number and not (half and _UNIT[w] == 12)} - {0} | half


def named(text) -> list:
    """The periods a text names, "Second quarter" among them."""
    out, ws = P.named_in(text), _words(text)
    m = _HALVES.search(str(text))
    if m and not any(w.kind == "cal" and w.span == 6 for w in out):                 # H2 so far, 2. Halbjahr 2027
        years = [w.year for w in out if w.kind == "cal" and w.span == 12]
        n = int(m["a"] or m["b"] or 0) or (1 if (m["c"] or m["d"]).casefold() in ("first", "premier", "erstes", "primer", "الأول", "الاول") else 2)
        out = [w for w in out if w.kind != "cal" or w.span != 12] + [P.When("cal", 6, (years[0] * 12 if years else 0) + 6 * n)]
    if not any(w.kind == "cal" and w.end <= 12 for w in out):
        years = [w.year for w in out if w.kind == "cal" and w.span == 12]
        for a, b in zip(ws, ws[1:]):
            n, span = _NTH.get(a) or _NTH.get(b), _UNIT.get(b if a in _NTH else a)
            if n and span == 3:
                out.append(P.When("cal", 3, (years[0] * 12 if years else 0) + 3 * n))
    return out


def short_years(text, years) -> set[int]:
    """The years of a timeline that a text names in two digits: "Sales '28", "28E sales", "CAGR 25A-29E"."""
    t = str(text)
    got = {2000 + int(x) for m in _BOTH.finditer(t) if int(m[1]) < int(m[2]) and 2000 + int(m[1]) in years for x in m.groups()}
    return got | {2000 + int(m[1]) for m in _TWO.finditer(t) if 2000 + int(m[1]) in years}


def says(texts, n: int, span: int, unit_too: bool = True) -> str:
    """The text that gives a length of n periods of `span` months (0: no calendar), or "". unit_too: "last quarter" gives one, too."""
    for t in texts:
        if any(c * unit == n * span if unit and span else c == n and not (unit and span) for c, unit in lengths(t)) or unit_too and n > 1 and span and n * span in spans_named(t):
            return str(t)
    return ""


def year_end(ln) -> int:
    """The month a year of this timeline ends with, 0 for December."""
    return next((c.end % 12 for c in (*ln.cols, *ln.running) if c.at.kind == "cal" and c.at.span == 12), 0)


def begins(ln, lines, same: list, k: int, actual) -> bool:
    """A range starts where the forecast does, by the headings, or where the figures of its own row do."""
    if k < 1:
        return True
    if actual(same[k - 1]) and not actual(same[k]):
        return True

    def raw(line, c):
        v = getattr(ln.cell(line, c.pos), "value", None)
        return getattr(v, "text", v)
    rows = [(raw(line, same[k - 1]), raw(line, same[k])) for line in lines]
    return bool(rows) and all(isinstance(now, str) and now.startswith("=") and (was in (None, "") or isinstance(was, (int, float)) and not isinstance(was, bool)) for was, now in rows)


def of_range(ln, a: int, z: int, texts=(), lines=(), actual=lambda c: False, flows: bool = False, times: float = 0, column: int | None = None) -> tuple[str, str]:
    """What becomes of a range that ends on the last period. flows: it is the cash flows of NPV, IRR and the like. times: what the result is multiplied with.
    column: where the formula stands, when it stands beside the periods."""
    x, y = ln.hit(a), ln.hit(z)
    if column in ln.so_far or x is None or y is None or x[0].key != y[0].key or x[0] is y[0]:
        return "end", ""
    same = ln.of(x[0].key)
    k, n, span = same.index(x[0]), same.index(y[0]) - same.index(x[0]) + 1, x[0].at.span if ln.kind == "cal" else 0
    says_so, first = says(texts, n, span, k > 0), ln.shown(x[0])
    if flows:
        return "end", f"is named {says_so!r}, and it takes in one period more now" if says_so else ""
    if span and n > 1 and times and abs(n * span * times - 12) < 1e-9:             # three months times four: a yearly rate
        return "on", ""
    if says_so:
        whole = k == 0 or begins(ln, lines, same, k, actual)
        return "on", f"keeps its length, as {says_so!r} says, so it doesn't start with {first} any more" if whole else ""
    if k == 0:
        return "end", ""
    if n * span == 12:
        return "on", ""
    if begins(ln, lines, same, k, actual):
        return "end", ""
    either = f"started with {first} and ended on the last period"
    if span and span < 12:
        start, off = x[0].end - span, year_end(ln)
        for whole in (12, 3):
            if whole <= span or (start - (off if whole == 12 else 0)) % whole or n * span > whole:
                continue
            if n * span == whole:                     # the quarter is complete: the last three months, or the quarter so far that starts again
                return "on", f"{either}, a whole {'quarter' if whole == 3 else 'year'}. It still covers as many periods: if it is the total of a running one, let it start with the new period"
            unit = "year" if whole == 12 else "quarter"
            sure = any(whole in spans_named(t) for t in texts) or any(w.kind == "cal" and w.span == whole and ((w.end - 1) // 12 == 0 and w.end % 12 == (start + whole) % 12 or w.end == start + whole)
                                                                      for t in texts for w in named(t)) or any(v == whole for v in ln.so_far.values())
            return "end", "" if sure else f"{either}. It is taken for the {unit} so far and takes the new period in: if it is the last {n} periods, let it start one later"
        return "on", ""
    if n == 2:
        return "on", ""
    if any(w.kind == x[0].at.kind and w.end == x[0].at.end for t in texts for w in named(t)):
        return "end", ""
    return "end", f"{either}. It is taken for everything since {first}: if it is the last {n} periods, let it start one later"
