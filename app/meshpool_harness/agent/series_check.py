"""Does a deck brief's number series match the workbook it says it comes from?

Edita/Ferrari, 0.0.29: the brief for a Ferrari and Pirelli deck gave Pirelli the revenue row of Ferrari's sheet, Ferrari the
net income of Pirelli's, and an EBITDA series that is in no cell. The workbook was read correctly (a whole-workbook read
was cut at 200k characters, so the model grepped one sheet, and kept the wrong company's label). This reads the workbook's own rows
(openpyxl, values) and checks each line of the request that holds a series of four or more amounts. It compares figures and never decides
what a line means, so all it returns are questions, each with the brief's figures and the workbook's, and the deck is built all the same:
  * some figures of a run differ from those that stand at their place in the row or column it follows;
  * a run is in no row or column, not in another unit and not worked out from the rows either;
  * the numbers are one row's, on sheets that name another company than the line does.
"8 110", "8.110" and "8,110" are all tried, and the one the workbook knows is meant. A brief may count in pounds what the workbook counts
in thousands: the figure book gives the unit of each cell, the words before the first figure the unit of the line. MH_FIGURE_AUDIT=0 off."""
from __future__ import annotations

import math
import re
from bisect import bisect_left, bisect_right
from pathlib import Path

from openpyxl.utils import get_column_letter

from engines.sheets import book as B, units as U

MIN_SERIES = 4
MAX_ROWS = 20000
FEW_CELLS = 500                                      # in more cells than this, any figure is near some cell
FEW_ROWS = 200                                       # rows that are tried three at a time ("sales less metal less wages")
# a number whose thousands are parted by a comma, by a full stop, by a space or an apostrophe
_WRITTEN = [re.compile(rf"(?<![\w.,])-?\(?(\d{{1,3}}(?:[{sep}]\d{{3}})+(?!\d)(?:[{dot}]\d+)?|\d+(?:[{dot}]\d+)?)\)?(?!\w)") for sep, dot in ((",", "."), (".", ","), (" \u00a0\u202f'\u2019", ","))]


def _readings(line: str) -> list[list[tuple[int, int, float]]]:
    """[(start, end, amount)] of a line, once for each way it can be read. A year and a figure under 100 are left out."""
    out: list = []
    for i, rx in enumerate(_WRITTEN):
        spans = []
        for m in rx.finditer(line):
            whole, _, rest = m.group(1).rpartition(".,,"[i]) if re.search(rf"[{'.,,'[i]}]\d+$", m.group(1)) else (m.group(1), "", "0")
            v = float(re.sub(r"\D", "", whole) + "." + rest)
            if v >= 100 and not (1900 <= v <= 2100 and v.is_integer()):
                spans.append((m.start(), m.end(), v))
        if len(spans) >= MIN_SERIES and spans not in out:
            out.append(spans)
    return out


def _runs(line: str, spans: list) -> list[tuple[str | None, list[float]]]:
    """The figures of a line as lists, each with the words before it: a new one begins where a name comes between two figures. "8,110 in 2027,
    9,020 in 2028" is one list. One figure to a name makes no list, and all of them are one entry without words (None)."""
    gaps = [{w.lower() for w in re.findall(r"[^\W\d_]+", line[a[1]:b[0]])} for a, b in zip(spans, spans[1:])]
    every = [g for g in gaps if g]
    same = set.intersection(*every[:-1]) if len(every) > 2 else set()
    cuts = [0] + [i for i, g in enumerate(gaps, 1) if g - same - {"and", "et", "\u0648"} - set(U._MONTHS)] + [len(spans)]
    out = [(line[spans[a - 1][1] if a else 0:spans[a][0]], [v for _, _, v in spans[a:b]]) for a, b in zip(cuts, cuts[1:])]
    long = [x for x in out if len(x[1]) >= MIN_SERIES]
    return long or [(None, [v for _, _, v in spans])]


def _is(v: float, unit: str, cell: tuple, strict: bool = False) -> bool:
    """Is a figure of the line this cell? In its unit when both give one, else as written; a line without a scale ("in dollars") may count like the sheet or write a sum out in full."""
    w, fig = cell
    near = lambda a, b, step: abs(abs(a) - abs(b)) <= max(0.5 * step, 0 if strict else abs(b) * 0.005)  # noqa: E731
    if fig and U.money(fig["unit"]):
        size = U.size(unit)
        return near(v * size, w * U.size(fig["unit"]), size) or size == 1 and near(v, w, 1)
    return bool(w) and near(v, w, 1)


def _close(a: float, b: float, step: float = 1.0) -> bool:
    return abs(a - b) <= max(1.01 * step, abs(b) * 2e-4)


def _in_the_line(vals: list[float]) -> set[int]:
    """The places of the figures that are the sum of, or the difference between, the two before them: "8,110 - 5,230 = 2,880"."""
    return {i for i in range(2, len(vals)) if _close(vals[i], abs(vals[i - 2] - vals[i - 1])) or _close(vals[i], vals[i - 2] + vals[i - 1])}


def _worked_out(vals: list[float], unit: str, rows: list[dict]) -> bool:
    """Is the list worked out from the rows of one sheet: the sum of two or three or the difference between them, a running total, a part of one
    row (a rate, another currency)? A list that is a thousand times a row is in the wrong unit, and that is no working out."""
    n = len(vals)
    sheets: dict = {}
    for r in rows:
        if len(r["nums"]) >= n and not r.get("cells"):
            sheets.setdefault((r["sheet"], bool(r.get("down"))), []).append(r["nums"])
    for own in sheets.values():
        cell = next((f for nums in own for _, f in nums if f and U.money(f["unit"])), None)
        by = {1.0} if not cell else {U.size(unit) / U.size(cell["unit"])} | ({1.0} if U.size(unit) == 1 else set())
        every = [[w for w, _ in nums[o:o + n]] for nums in own for o in range(len(nums) - n + 1)]

        def there(t, k):
            """Is this list, all of it with one sign, some row? k: what a step of 1 in the brief is worth."""
            v = abs(t[0])
            near = lists[bisect_left(first, v * .9997 - 1.01 * k):bisect_right(first, v * 1.0003 + 1.01 * k)]
            return any(all(_close(abs(a), abs(b), k) for a, b in zip(t, x)) and len({(a > 0) == (b > 0) for a, b in zip(t, x) if round(a) and round(b)}) <= 1 for x in near)
        for k in by:
            t = [v * k for v in vals]
            lists = [x for x in every if max(map(abs, x)) * 2e-4 <= min(t) * .02]          # beside a row of far larger figures the list would be nothing
            lists.sort(key=lambda x: abs(x[0]))
            first = [abs(x[0]) for x in lists]
            if there([t[0], *(b - a for a, b in zip(t, t[1:]))], k) or any(there([a - b for a, b in zip(t, x)], k) for x in lists):
                return True
            if len(lists) <= FEW_ROWS and any(there([a - b - c for a, b, c in zip(t, x, y)], k) or there([a - b + c for a, b, c in zip(t, x, y)], k) for x in lists for y in lists if x is not y and x != y):
                return True
            for x in lists:
                rates = [a / b for a, b in zip(t, x) if b]
                if len(rates) == n and max(rates) - min(rates) <= max(2e-3 * abs(rates[0]), 1.1 * k / min(map(abs, x))) and not any(abs(abs(rates[0]) / 10 ** e - 1) < .02 for e in range(-9, 10)):
                    return True
    return False


def _year(v: float) -> bool:
    return 1900 <= v <= 2100 and float(v).is_integer()


def rows_of(path: Path) -> list[dict]:
    """The rows of a workbook with 4 or more numbers, the runs of 4 or more numbers below each other in a column ("down"), and the figures that
    have one name on a sheet: {sheet, label, nums, names, beside}. nums: (the number of a cell, its figure in the figure book or None); label: the first words
    of the row, or the heading over the run; beside: the first words of each row of a run; names: the words of the sheet's first 40 rows, lowercase, for telling which company a sheet is about."""
    try:
        from meshpool_harness import xl_open
        wb = xl_open.open_rows(path, data_only=True, sized=False)
    except Exception:  # noqa: BLE001 - an unreadable file is simply not audited
        return []
    out, seen, cells = [], 0, []
    figs = {f["id"]: f for f in B.build(path, recalc=False)}
    lines: dict = {}
    for f in figs.values():
        lines.setdefault((f["sheet"], f["name"]), []).append((f["value"], f))
    for ws in wb.worksheets:
        words: set = set()
        rows, runs, heads, beside = [], {}, {}, {}

        def close(col):
            nums, left = runs.pop(col, []), beside.pop(col, [])
            top = str(heads.get(col, ""))
            if len(nums) > 1 and _year(nums[0][0]) and not _year(nums[1][0]):          # a year over the figures is their heading
                top, nums, left = f"{nums[0][0]:.0f}", nums[1:], left[1:]
            if len(nums) >= MIN_SERIES:
                rows.append({"sheet": ws.title, "label": top, "nums": nums, "down": True, "beside": left})
        for r, row in enumerate(ws.iter_rows(values_only=True)):
            seen += 1
            if seen > MAX_ROWS * 4:
                break
            nums = []
            label = next((str(c).strip() for c in row if isinstance(c, str) and c.strip()), "")
            for col, c in enumerate(row):
                if isinstance(c, (int, float)) and not isinstance(c, bool):
                    cell = float(c), figs.get(f"{ws.title}!{get_column_letter(col + 1)}{r + 1}")
                    nums.append(cell)
                    cells.append(cell)
                    runs.setdefault(col, []).append(cell)
                    beside.setdefault(col, []).append(label)
                    continue
                close(col)
                if isinstance(c, str) and c.strip():
                    heads[col] = c.strip()
                    if r < 40:
                        words.update(re.findall(r"[a-z]{4,}", c.lower()))
            for col in [k for k in runs if k >= len(row)]:
                close(col)
            if len(nums) >= MIN_SERIES:
                rows.append({"sheet": ws.title, "label": label, "nums": nums})
        for col in list(runs):
            close(col)
        rows += [{"sheet": t, "label": name, "nums": nums} for (t, name), nums in lines.items() if t == ws.title and len(nums) >= MIN_SERIES]
        for x in rows:
            x["names"] = words | set(re.findall(r"[a-z]{4,}", ws.title.lower()))
        out += rows
        if len(out) > MAX_ROWS:
            break
    if len(cells) <= FEW_CELLS:                      # figures named one by one, each from its own place
        out.append({"sheet": "", "label": "", "nums": cells, "names": set(), "cells": True})
    return out


def _named(label: str, words: str) -> bool:
    """Are all the words of a label among these?"""
    want = set(re.findall(r"[^\W\d_]{3,}", label.lower()))
    return bool(want) and want <= set(re.findall(r"[^\W\d_]{3,}", words.lower()))


def _figs(vals) -> str:
    return ", ".join(f"{v:,.10g}" for v in vals)


def _place(r: dict) -> str:
    return f"{'the column' if r.get('down') else 'the row'} \"{r['label'][:40]}\" on sheet \"{r['sheet']}\""


def _one(line: str, words: str | None, vals: list[float], unit: str, rows: list[dict]) -> tuple[int, str, dict | None]:
    """(how far it is from the workbook: 0, 1, 2; the question; the row it is) of one list of figures. words: what stands before it, None when the
    figures each have a name of their own."""
    if words is not None:                                              # a column of revenue, costs and staff is no list of one name: one year's, or a row of it is named
        own = [r for r in rows if not r.get("cells") and not (r.get("down") and (re.search(r"(?<!\d)(?:19|20)\d\d(?!\d)", r["label"]) or any(_named(x, words) for x in r["beside"])))]
    else:
        own = rows
    in_line = _in_the_line(vals)
    if in_line and all(i in in_line or any(_is(v, unit, c) for r in own for c in r["nums"]) for i, v in enumerate(vals)):
        return 0, "", None
    best: tuple = (0, 0, None, 0)                          # (figures at their place, figures anywhere, row, where the list begins in it)
    for r in own:
        hits = [[k for k, c in enumerate(r["nums"]) if _is(v, unit, c, strict=bool(r.get("cells")))] for v in vals]
        found = sum(map(bool, hits))
        if found == len(vals):
            return 0, "", None if r.get("cells") else r
        if r.get("cells") or not found:
            continue
        starts = [k - i for i, ks in enumerate(hits) for k in ks]
        at = max(set(starts), key=lambda o: (starts.count(o), -abs(o)))
        best = max(best, (starts.count(at), found, r, at), key=lambda x: x[:2])
    if words is not None and _worked_out(vals, unit, own):
        return 0, "", None
    placed, found, r, at = best
    if r and found * 2 >= len(vals) and (placed > 1 or words is None):
        if words is None:                                      # each figure has a name of its own: one that is somewhere else is right too
            known = [any(_is(v, unit, c) for x in rows for c in x["nums"]) for v in vals]
        odd = [(v, r["nums"][i + at][0]) for i, v in enumerate(vals) if 0 <= i + at < len(r["nums"]) and not _is(v, unit, r["nums"][i + at]) and (words is not None or not known[i])]
        if not odd:                                        # what is left stands beyond the end of the row
            return 0, "", r
        return 1, f"\"{line[:110]}\": the brief says {_figs(v for v, _ in odd)} where {_place(r)} has {_figs(w for _, w in odd)}. Which is right?", r
    long = [x for x in own if words is not None and not x.get("cells") and len(x["nums"]) >= len(vals)]
    same = lambda x: len({round(math.log10(abs(v / w)), 2) if v and w else None for v, (w, _) in zip(vals, x["nums"])} - {None}) == 1  # noqa: E731
    like = next((x for x in long if same(x)), None) or next((x for x in long if _named(x["label"], words)), None)
    if like:
        return 2, (f"\"{line[:110]}\": the brief says {_figs(vals)}, and these figures are not in any row or column of the workbook; {_place(like)} has "
                   f"{_figs(w for w, _ in like['nums'][:len(vals)])}. Which is right, and in which unit?"), None
    return 2, f"\"{line[:110]}\": the brief says {_figs(vals)}, and these figures are not in any row or column of the workbook. Where do they come from?", None


def audit(request: str, paths: list) -> list[str]:
    """Questions about the request's series against the workbooks among paths (empty: fine, or nothing to check)."""
    xl = [Path(p) for p in paths or [] if str(p).lower().endswith((".xlsx", ".xlsm"))]
    if not xl:
        return []
    rows = [r for p in xl for r in rows_of(p)]
    if not rows:
        return []
    caps = {w.lower() for w in re.findall(r"\b[A-Z][a-z]{3,}\b", request or "")}
    problems = _equal_series(request or "", caps)
    for raw in (request or "").splitlines():
        line, told = raw.strip(), []
        for spans in _readings(line):
            first = line[:spans[0][0]]
            got = []
            for words, vals in _runs(line, spans):
                unit = next((u for t in (words or "", first) if (u := U.label_unit(t.strip(" :-"))[1] or U.parse_unit(t, loose=True))), "")
                got.append((*_one(line, words, vals, unit, rows), vals))
            told.append(got)
        if not told:
            continue
        for far, question, best, _vals in min(told, key=lambda got: (sum(x[0] for x in got), sum(len(x[3]) for x in got))):      # the way of writing that the workbook knows
            if far:
                problems.append(question)
            if far > 1 or best is None:
                continue
            mentioned = {w for w in caps if w in line.lower()}
            if mentioned and not mentioned & best["names"]:
                other = sorted(w for w in caps if w in best["names"])
                if other:
                    problems.append(f"\"{line[:110]}\": these figures are {_place(best)}, which is about {', '.join(other)}, not "
                                    f"{', '.join(sorted(mentioned))}. Which company is meant?")
    return problems[:6]


_ANY = re.compile(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?%?(?![\w])")


def _equal_series(request: str, caps: set) -> list[str]:
    """Two companies given the same series of three or more numbers of any size, as a margin of 26.3% 26.7% 27.2%
    for both (the Ferrari/Pirelli brief): one of them is copied from the other."""
    seen: dict = {}
    out = []
    for raw in request.splitlines():
        line = raw.strip()
        who = sorted(w for w in caps if w in line.lower())
        vals = tuple(m.group(0).replace(",", "") for m in _ANY.finditer(line))
        vals = tuple(v for v in vals if not re.fullmatch(r"(?:19|20)\d\d", v))
        if len(vals) < 3 or len(who) != 1:
            continue
        prior = seen.get(vals)
        if prior and prior != who[0]:
            out.append(f"\"{line[:110]}\": the same figures as {prior}'s line; one of the two is copied from the other. Which one is right?")
        seen.setdefault(vals, who[0])
    return out
