"""Typed totals that are not the sum of the lines above them, and whose figures don't say why. A typed figure doesn't show what was meant: an average price and
people counted once were told as wrong totals (1 Jan 2027). So each is a question to the person and never a fault, and there is none where the figures
explain it: another way to work it out from the lines or the columns beside them gives the same.

The lines of a total start behind the total of the same name before it. What stands above those is read in running sums alone, so that a ledger with a total for
every week takes time by its rows and not by rows times totals, and a week is not held against the lines of a year (1 Jan 2027)."""
from __future__ import annotations

import re
from itertools import accumulate
from math import prod, sqrt
from statistics import median

from engines.review.asked_for import _TOTAL_ROW, _twice
from engines.sheets import words as W

_SUB = re.compile(r"\b(?:sub-? ?total|total)\b|المجموع|الإجمالي|الاجمالي", re.I)
_NET = re.compile(r"\b(?:net|gross)\b|الصافي", re.I)
_BEFORE_TAX = re.compile(r"\b(?:net|netto|gross|sum|summe|zwischensumme|somme|sous-total|ht|before (?:tax|vat))\b|الصافي", re.I)
_TAKEN_OFF = re.compile(r"\b(?:discount|less|minus|deduct\w*|refund|deposit|paid|credit)\b|خصم", re.I)
_PART = re.compile(r"\s*(?:-\s*)?(?:of which|thereof|davon|dont|منها)\b", re.I)
_NO_SUM = re.compile(r"\b(?:avg|average|mean|median|rate|unit|each|per|age|year|score|rank|no|number|id|share|ratio|margin)\b|%|متوسط|سعر الوحدة", re.I)
_SPAN = re.compile(r"(?:(?:no\.?|number|nr\.?) (?:of )?|working |عدد )?(?:(days?|tage?|jours?|(?:ال)?(?:أيام|ايام|يوم))|(weeks?|wochen?|semaines?|kw|(?:ال)?(?:أسبوع|اسبوع|أسابيع))|"
                   r"(months?|monate?|mois|(?:ال)?(?:شهر|أشهر|اشهر|شهور))|(?:quarters?|years?|periods?))", re.I)
_PLACE = re.compile(r"(?:no\.? |number |رقم )?(?:shop|store|branch|outlet|site|(?:gl )?account|acct|code|cost cent(?:er|re)|filiale?|konto|kostenstelle|magasin|compte|(?:ال)?(?:فرع|حساب))"
                    r"(?:e?s)?(?:[ -]?(?:no|nr|number|nummer|code|id))?\.?", re.I)
_DASH = re.compile(r"[\W_]*|n/?a", re.I)
MOST_CELLS, MOST_COLUMNS = 120_000, 60
MOST_READ = 2_000_000                 # figures read on a sheet to explain its totals; the totals after that are passed over, never guessed at


def _num(c) -> bool:
    return c is not None and isinstance(c.value, (int, float)) and not isinstance(c.value, bool) and "%" not in str(c.number_format)


def _nil(c, row: dict) -> bool:
    """A dash or nothing in a row that has figures in other columns."""
    return bool(row) and (_DASH.fullmatch(str(c.value)) is not None if c is not None else any(_num(x) for x in row.values()))


def _places(v: float) -> int:
    return len(f"{abs(v):.6f}".rstrip("0").partition(".")[2])


def figure(v: float) -> str:
    return f"{v:,.{min(4, _places(v))}f}"


def _runs(names: list, v: list, net: bool = False, by_name: bool = False) -> tuple[float, list, float]:
    """(sum of the lines without the subtotals between them, the subtotals, sum of the lines since the last one). A line is a subtotal by its name, or when it is
    the sum of two lines or more before it; of a line that is the sum of the lines under it, those are left out. by_name: by its name alone, because 1, 2, 3 are
    three lines too."""
    run, part, subs, n, k = 0.0, 0.0, [], 0, 0
    near = lambda a, b: abs(a - b) < 0.6 and abs(a - b) <= 0.5 * 10 ** -max(_places(a), _places(b)) * 1.01  # noqa: E731
    up = min(v, default=0) >= 0                                                   # then the lines under a figure soon add up to more than it
    while k < len(v):
        x, name = v[k], names[k]
        if run and (_SUB.search(name) or net and _NET.search(name)) or not by_name and n > 1 and x and near(x, part):
            subs.append(x)
            part, n = 0.0, 0
        elif not _PART.match(name):
            run, part, n = run + x, part + x, n + 1
            under, m = 0.0, k + 1
            while x and not by_name and m < min(len(v), k + 40) and not (up and under > x + 1):
                under += v[m]
                if m > k + 1 and near(under, x) and not _SUB.search(names[m]):
                    k = m
                    break
                m += 1
        k += 1
    return run, subs, part


def _readings(names: list, v: list) -> list:
    """What the lines may come to as a sum, with and without subtotals and with what is taken off: the last lines (opening, drawn, repaid), also from a line on that
    is such a difference itself (sales, costs, gross profit, wages, rent)."""
    upto = [0, *accumulate(v)]
    al, signed = upto[-1], _signed(names, v)
    out = [al, *(2 * x - al for x in upto[1:-1])]
    out += [v[k] - (al - upto[k + 1]) for k in range(2, len(v) - 1) if abs(v[k] - 2 * v[0] + upto[k]) <= 0.5 * 10 ** -_places(v[k])]
    if len(v) > 5:                                                                # every part closed by its sum, whatever those lines are called
        out += [al / 2, sum(signed) / 2]
    for w in (v, signed) if signed != v else (v,):
        for net in (False, True):
            run, subs, part = _runs(names, w, net)
            out += [run, sum(w), _runs(names, w, net, by_name=True)[0], *([part] if part else [])]
            if subs:
                out += [sum(subs), subs[0] - sum(subs[1:]), subs[0] - part, subs[-1] - part, subs[0] - sum(subs[1:]) - part, subs[-1] + part]
    return out


def _signed(names: list, v: list) -> list:
    return [-abs(x) if _TAKEN_OFF.search(n) else x for n, x in zip(names, v)]


_BESIDE = (lambda a, b: a / b if b else None, lambda a, b: 100 * a / b if b else None, lambda a, b: a * b, lambda a, b: a - b, lambda a, b: a + b)


def _room(places: int, lines: int, total: float) -> float:
    """Each line may be rounded, and the total. In a long list that evens out."""
    return 0.5 * 10 ** -places * min(lines, 4 * sqrt(lines)) + 0.5 * 10 ** -_places(total) + 1e-9 * abs(total)


def _among(readings: list, v: list, total: float) -> bool:
    room = _room(max(map(_places, v)), len(v), total)
    return any(abs(a - total) <= room for a in readings)


def _otherwise(v: list, total: float, beside: list) -> bool:
    """The total is no sum: an average, the largest, a product. beside: (the cells of another column in these lines, its cell in the row of the total)."""
    there = [x for x in v if x]
    others = [sum(v) / len(v), median(v), max(v), min(v), v[-1], len(v), len(there), *([sum(there) / len(there)] if there else []), *([prod(v)] if len(v) < 7 else [])]
    full = [(col, at) for col, at in beside if all(_num(c) for c in col)]
    for col, _ in full:
        w = [c.value for c in col]
        both = sum(a * b for a, b in zip(v, w))
        others += [both, both / 100, *([both / sum(w)] if sum(w) else [])]
    close = lambda a, b: a is not None and abs(a - b) <= max(0.51 * 10 ** -_places(b), 0.001 * abs(b))  # noqa: E731
    if any(close(x, total) for x in others):
        return True
    ends = [([c.value for c in col], at.value) for col, at in full if _num(at)]
    return any(close(f(s, t), total) and all(close(f(a, b), x) for a, b, x in zip(p, q, v)) for p, s in ends for q, t in ends if p is not q for f in _BESIDE)


def _counts(cells: list) -> int:
    """2 for a row of 2026, 2027 or of 1, 2, 3, which is the heading over the lines, 1 for one year, which may be a line too, else 0."""
    v = [c.value for c in cells if _num(c)]
    if not v or any(x != int(x) for x in v) or any("," in str(c.number_format) for c in cells if _num(c)):
        return 0
    return 2 if len(v) > 1 and {b - a for a, b in zip(v, v[1:])} in ({1}, {-1}) else int(all(1900 <= x <= 2100 for x in v))


def unexplained(wb) -> dict[str, list]:
    """{sheet: [(row, column, name of the row, the total, what its lines add up to)]}"""
    out: dict[str, list] = {}
    for ws in wb.worksheets:
        if len(ws._cells) > MOST_CELLS or ws.max_column > MOST_COLUMNS:
            continue
        rows: dict[int, dict] = {}
        for (r, c), cell in sorted(ws._cells.items()):
            if cell.value not in (None, ""):
                rows.setdefault(r, {})[c] = cell
        names = {r: str(next(iter(row.values())).value) for r, row in rows.items()}
        kinds = {r: re.sub(r"\([^)]*\)|[\s:]+", " ", n).strip().lower() for r, n in names.items() if _TOTAL_ROW.fullmatch(n)}
        left = [MOST_READ]
        found = [x for c in sorted({c for r in kinds for c, cell in rows[r].items() if _num(cell)}) for x in _column(rows, names, kinds, c, left)]
        if found:
            out[ws.title] = sorted(found)
    return out


def _labels(row: dict, name: str) -> int:
    """Whether a line in whole numbers only says what each column is: 2 by its name and its figures (Months 12 12 12), 1 by its name alone (Store 101 102 105:
    a shop may also sell for 101), else 0."""
    cells, name = [c for c in row.values() if _num(c)], name.strip(" :#")
    if not cells or any(c.value != int(c.value) or "," in str(c.number_format) for c in cells):
        return 0
    if _num(next(iter(row.values()))):
        return 2 * (_counts(cells) == 2)
    if m := _SPAN.fullmatch(name):
        days, weeks, months = m.groups()
        usual = days and {*range(28, 32), *range(89, 93), *range(181, 185), *range(360, 367)} or weeks and {4, 5, 13, 26, 52, 53} or months and range(1, 13) or ()
        v = [c.value for c in cells]
        return 1 + (all(x in usual for x in v) or len(v) > 2 and max(v) < 54 and len({b - a for a, b in zip(v, v[1:])} | {0}) == 2)      # weeks 10, 20, 30
    return int(len(cells) > 1 and _PLACE.fullmatch(name) is not None)


class _Lines:
    """The figures of a column from the top down, with the sums of them that are kept and not added up again for each total."""

    def __init__(self):
        self.rows, self.names, self.v = [], [], []
        self.breaks = [0]                       # the lines that stand under something else than a figure: where a block begins
        self.over = None                        # the cell over the last of these blocks
        self.heads: set = set()                 # lines that are a heading: 2026, 2027
        self.parts: list = []                   # lines that are a total or a subtotal by their name
        self.places = 0                         # of the finest figure
        self.run, self.all = 0.0, 0.0                                     # the sum of the other lines, and the same with the headings
        self.starts = set(), set()                                       # each of the two where a block begins, behind a total and where a sum is carried on
        # name of a total: [their sum, that sum as it grew, their sum since a total of these totals, how many, the last one was a balance carried on]
        self.totals: dict = {}

    def add(self, row: dict, r: int, name: str, v: float, part: bool) -> None:
        n = len(self.v)
        self.rows.append(r)
        self.names.append(name)
        self.v.append(v)
        self.places = max(self.places, _places(v))
        if part:
            self.parts.append(n)
        else:
            if n == self.breaks[-1] or self.parts and self.parts[-1] == n - 1 or self.v[-2:-1] == [v]:
                self.starts[0].add(round(self.run, 4))
                self.starts[1].add(round(self.all, 4))
            self.all += v
            if n == self.breaks[-1] and _heading(row, name, self.over):
                self.heads.add(n)
            else:
                self.run += v

    def block(self, over) -> None:
        self.over = over
        if self.breaks[-1] != len(self.v):
            self.breaks.append(len(self.v))


def _heading(row: dict, name: str, over) -> bool:
    n = _counts(list(row.values()))
    return n == 2 or n == 1 and (over is None or not isinstance(over.value, str) or bool(W.unit(name)) or _num(next(iter(row.values()))))


def _column(rows: dict, names: dict, kinds: dict, c: int, left: list) -> list:
    """The totals of a column that nothing explains. Where that is most of them, the column holds something else than sums."""
    x, found, seen = _Lines(), [], 0
    last: dict = {}                              # name of a total: (its row, its place among the lines)
    words, before, formula = "", 0, 0            # the last words in the column, the row before this one, the last row with a formula
    for r, row in rows.items():
        cell, next_to, before = row.get(c), before, r
        if r != next_to + 1:
            x.block(None)
        if not _num(cell):
            if not _nil(cell, row):
                x.block(cell)
                words = str(cell.value) if cell is not None else words
            if cell is not None and str(cell.value).startswith("="):
                formula = r
                if r in kinds:
                    last[kinds[r]] = (r, None)
            continue
        if k := kinds.get(r):
            at, j = last.get(k, (0, -1))
            last[k] = (r, len(x.v))
            if not (formula > at or j is None or x.over is not None and str(x.over.value).startswith("=") or _NO_SUM.search(words)):
                seen += 1
                if (run := _off(x, rows, c, row, cell.value, k, j, at == next_to, left)) is not None:
                    found.append((r, c, names[r].strip(), cell.value, run))
        x.add(row, r, names[r], cell.value, bool(k or _SUB.search(names[r])))
    return found if seen < 4 or 2 * len(found) <= seen else []


def _off(x: _Lines, rows: dict, c: int, row: dict, total: float, kind: str, j: int, straight: bool, left: list) -> float | None:
    """What the lines of this total add up to, when it is not that and nothing explains it. j: the place of the total of this name before it, straight: with
    nothing between the two, so that it is a total of those totals."""
    n, s = len(x.v), j + 1
    sums = x.totals.setdefault(kind, [0.0, {0.0}, 0.0, 0, False])
    al, had, since, many, carried = sums
    of_totals = straight and s == n
    if of_totals:
        sums[2:] = 0.0, 0, False
    else:
        sums[:] = al + total, had, since + total, many + 1, False
        had.add(round(al + total, 4))
    if s == n and not of_totals:                                                  # no line of its own
        return None
    if j >= 0 and min(abs(x.run - total), abs(x.all - total)) <= _room(x.places, n, total):                       # all lines: a balance carried on
        sums[4] = not of_totals
        return None
    if total and any(round(a - total, 4) in starts for a, starts in zip((x.run, x.all), x.starts)):              # the lines of several blocks or weeks
        return None
    if of_totals:
        if many < 2 or _among([since, x.v[-1]], x.v[-many:], total) or round(al - total, 4) in had and total:
            return None
        return min(since, x.run, key=lambda a: abs(a - total))
    k = max(s, x.breaks[-1])
    under = k + (k in x.heads)
    if n - (under if j < 0 else s) < (1 if many > 1 else 2):                       # one line may be a rate or a deposit, but not in a ledger with totals all along
        return None
    may_head = k == x.breaks[-1] < n and _counts(list(rows[x.rows[k]].values())) > 0
    sure = lead = k                                                               # the lines at the top that only say what each column is, for sure and perhaps
    while k == x.breaks[-1] and lead < min(k + 3, n - 1) and (what := 2 if lead in x.heads else _labels(rows[x.rows[lead]], x.names[lead])):
        sure += what == 2 and sure == lead
        lead += 1
    starts = [b for b in dict.fromkeys((*range(k, lead + 1), k + may_head, s, j, *x.breaks[:2], *x.breaks[-3:])) if max(j, 0) <= b < n]
    parts = [(x.names[b:], x.v[b:]) for b in starts]
    for names, v in parts:
        left[0] -= 10 * len(v)
        if left[0] < 0:
            return None
        if len(v) > 2 and (run := _twice(names, v, total)) is not None:
            return run
        if _among(_readings(names, v), v, total):
            return None
    if some := x.parts[-12:]:                                                     # the totals above, and the lines after the last
        some = [*some, *range(some[-1] + 1, n)]
        v = [x.v[q] for q in some]
        if len(v) > 1 and _among(_readings([x.names[q] for q in some], v), v, total):
            return None
    for b, (_, v) in zip(starts, parts):
        beside = [([rows[r].get(q) for r in x.rows[b:]], row.get(q)) for q in row.keys() | rows[x.rows[-1]].keys() if q != c]
        left[0] -= len(beside) * (len(v) + 5 * len(beside))
        if left[0] < 0 or _otherwise(v, total, beside):
            return None
    if carried:
        return x.run
    told = [sure, *([s] if s != k and (j >= 0 or x.over is None) else [])]
    return min((a for b in told if (a := _plain(x, b)) is not None), key=lambda a: abs(a - total), default=None)


def _plain(x: _Lines, b: int) -> float | None:
    """The sum of the lines from one on, to be said to the person."""
    lines = [q for q in range(b, len(x.v)) if q not in x.heads]
    names, v = [x.names[q] for q in lines], [x.v[q] for q in lines]
    if not v:
        return None
    run, subs, part = _runs(names, v)
    if len(subs) > 2 and abs(run - sum(subs)) < 0.01:                             # every part closed by its sum, whatever those lines are called
        return run
    if 1 < len(subs) <= sum(a == b for a, b in zip(v, v[1:])):                    # carried to the next page: the sum stands there twice
        return part
    v, sum_so_far = _signed(names, v), 0.0
    for q, a in enumerate(v):                                                     # "Net" before the tax: by its name and its figure. Food 500 under rent 400 and power 100 is a line
        if 1 < q < len(v) - 1 and _BEFORE_TAX.search(names[q]) and abs(a - sum_so_far) < 0.005:
            names[q] = "Subtotal"
        elif not _SUB.search(names[q]) and not _PART.match(names[q]):
            sum_so_far += a
    return _runs(names, v, by_name=True)[0]
