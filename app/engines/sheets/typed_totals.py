"""Typed totals that are not the sum of the lines above them, and whose figures don't say why. A typed figure doesn't show what was meant: an average price and
people counted once were told as wrong totals (1 Jan 2027). So each is a question to the person and never a fault, and there is none where the figures
explain it: another way to work it out from the lines or the columns beside them gives the same."""
from __future__ import annotations

import re
from math import prod
from statistics import median

from engines.review.asked_for import _TOTAL_ROW, _twice
from engines.sheets import words as W

_SUB = re.compile(r"\b(?:sub-? ?total|total)\b|المجموع|الإجمالي|الاجمالي", re.I)
_NET = re.compile(r"\b(?:net|gross)\b|الصافي", re.I)
_TAKEN_OFF = re.compile(r"\b(?:discount|less|minus|deduct\w*|refund|deposit|paid|credit)\b|خصم", re.I)
_PART = re.compile(r"\s*(?:-\s*)?(?:of which|thereof|davon|dont|منها)\b", re.I)
_NO_SUM = re.compile(r"\b(?:avg|average|mean|median|rate|unit|each|per|age|year|score|rank|no|number|id|share|ratio|margin)\b|%|متوسط|سعر الوحدة", re.I)
_DASH = re.compile(r"[\W_]*|n/?a", re.I)
MOST_ROWS, MOST_COLUMNS = 2000, 60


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
    near = lambda a, b: abs(a - b) <= 0.5 * 10 ** -max(_places(a), _places(b)) * 1.01  # noqa: E731
    while k < len(v):
        x, name = v[k], names[k]
        if run and (_SUB.search(name) or net and _NET.search(name)) or not by_name and n > 1 and x and near(x, part):
            subs.append(x)
            part, n = 0.0, 0
        elif not _PART.match(name):
            run, part, n = run + x, part + x, n + 1
            under, m = 0.0, k + 1
            while x and not by_name and m < min(len(v), k + 40):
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
    out = [sum(v), *(sum(v[:k]) - sum(v[k:]) for k in range(1, len(v)))]
    out += [v[k] - sum(v[k + 1:]) for k in range(2, len(v) - 1) if abs(v[k] - v[0] + sum(v[1:k])) <= 0.5 * 10 ** -_places(v[k])]
    for w in (v, _signed(names, v)):
        for net in (False, True):
            run, subs, part = _runs(names, w, net)
            out += [run, sum(w), *([part] if part else [])]
            if subs:
                out += [sum(subs), subs[0] - sum(subs[1:]), subs[0] - part, subs[-1] - part, subs[0] - sum(subs[1:]) - part, subs[-1] + part]
    return out


def _signed(names: list, v: list) -> list:
    return [-abs(x) if _TAKEN_OFF.search(n) else x for n, x in zip(names, v)]


_BESIDE = (lambda a, b: a / b if b else None, lambda a, b: 100 * a / b if b else None, lambda a, b: a * b, lambda a, b: a - b, lambda a, b: a + b)


def _explained(names: list, v: list, total: float, beside: list) -> bool:
    """beside: (the cells of another column in these lines, its cell in the row of the total)."""
    room = 0.5 * 10 ** -max(map(_places, v)) * len(v) + 0.5 * 10 ** -_places(total) + 1e-9 * abs(total)              # each line may be rounded, and the total
    if any(abs(x - total) <= room for x in _readings(names, v)):
        return True
    there = [x for x in v if x]
    others = [sum(v) / len(v), median(v), max(v), min(v), v[-1], len(v), len(there), *([sum(there) / len(there)] if there else []), *([prod(v)] if len(v) < 7 else [])]
    full = [(col, at) for col, at in beside if len(col) == len(v) and all(_num(c) for c in col)]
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
        if ws.max_row > MOST_ROWS or ws.max_column > MOST_COLUMNS:
            continue
        rows: dict[int, dict] = {}
        for (r, c), cell in sorted(ws._cells.items()):
            if cell.value not in (None, ""):
                rows.setdefault(r, {})[c] = cell
        names = {r: str(next(iter(row.values())).value) for r, row in rows.items()}
        for i, row in rows.items():
            if _TOTAL_ROW.fullmatch(names[i]):
                for c, cell in row.items():
                    if _num(cell) and (run := _off(rows, names, i, c)) is not None:
                        out.setdefault(ws.title, []).append((i, c, names[i].strip(), cell.value, run))
    return out


def _off(rows: dict, names: dict, i: int, c: int) -> float | None:
    at = lambda r, k=c: rows.get(r, {}).get(k)  # noqa: E731
    k = top = i
    while _num(at(k - 1)) or _nil(at(k - 1), rows.get(k - 1, {})):           # a line without a figure is a line too
        k -= 1
        top = k if _num(at(k)) else top
    k, head = top, at(top - 1)
    if head is not None and str(head.value).startswith("="):                  # a formula among the lines: not typed, other rules look at it
        return None
    if head is not None and _NO_SUM.search(str(head.value)):
        return None
    heads = _counts(list(rows[k].values())) if k < i else 0
    first = k + 1 if heads == 2 or heads and (head is None or not isinstance(head.value, str) or W.unit(names[k]) or _num(next(iter(rows[k].values())))) else k
    if len(own := [r for r in range(first, i) if _num(at(r))]) < 2:
        return None
    gaps = [r for r in range(1, k) if _num(at(r)) and not _num(at(r - 1))]            # where a block of figures begins higher up in the column
    for start in {k, k + bool(heads), *gaps[:1], *gaps[-3:], *(r + 1 for r in gaps[:1])}:
        lines = [r for r in range(start, i) if _num(at(r))]
        if len(lines) > 2 and (run := _twice([names[r] for r in lines], [at(r).value for r in lines], at(i).value)) is not None:
            return run
        if len(lines) > 1 and _explained([names[r] for r in lines], [at(r).value for r in lines], at(i).value, [([at(r, q) for r in lines], at(i, q)) for q in rows[i].keys() | rows[lines[-1]].keys() if q != c]):
            return None
    here = [names[r] for r in own]
    return _runs(here, _signed(here, [at(r).value for r in own]), by_name=True)[0]
