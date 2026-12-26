"""Where each figure of a text stands, and what it can be worked out from. It states this and judges nothing. No model.

    facts("Cover falls to 0.92x.", B.build("Model.xlsx")) -> [{"text": "0.92x", "value": .92, "at": [{"sheet": "Scenarios", "cell": "C6", ...}], ...}]

A figure stands at a place when it is worth the same there, at the rounding it is written with. `digits` has the places with the same digits and another
unit or scale, `worked` the plain sums, differences, shares, changes, ratios and averages of figures that stand somewhere."""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import defaultdict
from functools import lru_cache

from engines.sheets import said as S
from engines.sheets import units as U

MOST_AT, MOST_WORKED = 12, 4
_TENS = (2, 3, 6, 9, 12)                                   # a share as a percentage, thousands, millions, ...


def _own(fig: dict) -> float:
    """The number a reader sees in the cell, without its unit: 8.5 of 8.5%."""
    return abs(S.cell(fig)[0])


@lru_cache(maxsize=64)
def _of_text(name: str, text: str) -> tuple:
    """The figures a text gives, as rows of a book. Those of a CSV have a row, a column and a cell."""
    out: list[dict] = []

    def add(s, line="", **more):
        v = (-s.n if s.neg else s.n) / (100 if s.kind == "%" else 1)
        out.append({"id": "", "file": name, "sheet": "", "cell": "", "name": "", "case": "", "date": "", "value": v, "unit": s.unit, "format": "0" + ("." + "0" * s.places if s.places else ""),
                    "said": s.text, "line": " ".join(line.split()), **more})

    if name.lower().endswith((".csv", ".tsv")):
        import csv
        import io
        rows = list(csv.reader(io.StringIO(text, newline=""), delimiter="\t" if name.lower().endswith(".tsv") or text.partition("\n")[0].count("\t") > 1 else ";" if text.partition("\n")[0].count(";") > 1 else ","))
        head: list[str] = []
        for r, row in enumerate(rows, 1):
            nums = {c: s for c, x in enumerate(row) if (s := _whole(x))}
            if not nums:
                head = [x.strip() for x in row] if len(row) > 1 else head
                continue
            label = next((x.strip() for c, x in enumerate(row) if x.strip() and c not in nums), "")
            for c, s in nums.items():
                over = head[c] if c < len(head) else ""
                col, unit = U.label_unit(over)
                own = s.unit or unit or U.label_unit(label)[1]
                add(s, " | ".join(x.strip() for x in row), name=label, case="" if U.period(over) or U.period(col) else col, date=U.period(over) or U.period(col), cell=f"{_letter(c + 1)}{r}", said="", unit=own)
        return tuple(out)
    for part in text.split("\n"):
        for a, b in S._sentences(part) if S.digits(U.western(part)) else ():
            for s in S.mentions(part[a:b]):
                add(s, part[a:b])
    return tuple(out)


def _whole(t: str):
    """The figure that a cell of a table is, with its own unit when it has one: "8%", "$1,250", "(300)". None for a cell with other words in it."""
    t = t.strip()
    got = S.mentions(t)
    if len(got) == 1 and t in (got[0].text, f"-{got[0].text}", f"\u2212{got[0].text}", f"({got[0].text})"):
        return got[0]
    v = S.value(t)                                         # a year or a one-digit number of a table is a number there too
    return None if v is None else S.Said(0, len(t), t, abs(v), len(t.partition(".")[2].rstrip(")")), "num", 1.0, neg=v < 0)


def _letter(c: int) -> str:
    from engines.sheets.book import _col
    return _col(c)


class _Table:
    """The figures sorted by what they are worth and by the number that is seen, so that one is found without going through all."""

    def __init__(self, figs):
        self.figs = [f for f in figs if isinstance(f.get("value"), (int, float))]
        got = [S.base(f) for f in self.figs]
        self.kind, self.worth, self.cur = [g[0] for g in got], [abs(g[1]) for g in got], [g[2] for g in got]
        self.own = [_own(f) for f in self.figs]
        self.by_worth, self.by_own = (sorted(range(len(self.figs)), key=v.__getitem__) for v in (self.worth, self.own))
        self.worths, self.owns = [self.worth[i] for i in self.by_worth], [self.own[i] for i in self.by_own]
        self.words = [_words(f["name"]) for f in self.figs]
        self.cell: dict = {}
        self.rows, self.cols = defaultdict(list), defaultdict(list)
        self.at: list = []
        for i, f in enumerate(self.figs):
            col = f["cell"].rstrip("0123456789") if f.get("cell") else ""
            r = int(f["cell"][len(col):]) if col else 0
            self.at.append((f["file"], f["sheet"], col, r) if col else None)
            if col and not f.get("axis"):
                self.rows[f["file"], f["sheet"], r].append(i)
                self.cols[f["file"], f["sheet"], col].append(i)
        for v in self.rows.values():
            v.sort(key=lambda i: (len(self.at[i][2]), self.at[i][2]))
        for v in self.cols.values():
            v.sort(key=lambda i: self.at[i][3])

    def near(self, x: float, tol: float, own: bool) -> list[int]:
        vals, at = (self.owns, self.by_own) if own else (self.worths, self.by_worth)
        tol += 1e-9 * max(abs(x), 1e-6)
        return at[bisect_left(vals, x - tol):bisect_right(vals, x + tol)]

    def like(self, i: int, j: int) -> bool:
        """Two figures that can be added."""
        return self.kind[i] == self.kind[j] and (self.cur[i] == self.cur[j] or not self.cur[i] or not self.cur[j])


@lru_cache(maxsize=20000)
def _words(t: str) -> frozenset:
    return frozenset(S._set(U.label_unit(t)[0]))


def _step(f: dict) -> float:
    return S._step(f)


def _stands(t: _Table, s) -> tuple[list[int], list[int]]:
    """(the places where the figure is worth the same, those with its digits and another unit or scale)"""
    same: dict = {}
    zeros = .5 * s.round_to if s.kind in ("num", "money") else 0.0
    for i in t.near(s.value, max(s.half, zeros), False):
        k, gap = t.kind[i], abs(t.worth[i] - s.value)
        if gap > max(s.half, min(zeros, .5 * _step(t.figs[i]))) + 1e-9 * s.value or s.other_money(t.cur[i]) or s.kind == "num" and s.scale == 1 and t.figs[i].get("loose") and t.worth[i] != t.own[i]:
            continue                                       # "640,000 people" is not the 640 under a heading of thousands, which may not mean that line
        if k == (s.kind if s.kind != "bps" else "%") or s.kind == "num" or k == "num" and not t.figs[i].get("unit") and not (s.kind == "money" and t.figs[i].get("counted")):
            same[i] = True
    if s.kind == "num":                                    # a number without a unit is the one that is seen in the cell
        for i in t.near(s.n, .505 * 10 ** -s.places, True):
            same[i] = True
    elif s.kind != "money":                                # "21.4%" for a cell that shows 0.214 under a heading of $m, which does not mean this line
        for i in t.near(s.value, s.half, True):
            if t.figs[i].get("loose"):
                same[i] = True
    other: dict = {}
    if s.n:
        for i in (*t.near(s.n, .505 * 10 ** -s.places, True), *t.near(s.value, s.half, False)):
            other[i] = True
        for p in _TENS:
            for x in (10.0 ** p, 10.0 ** -p):
                for i in t.near(s.value * x, s.half * x, False):
                    other[i] = True
    return list(same), [i for i in other if i not in same]


def _named(t: _Table, have: set) -> list[int]:
    """The figures whose name stands in these words, the best first."""
    got = [(S._cover(w, have), len(w), -i) for i, w in enumerate(t.words) if w and w & have]
    return [-i for c, _, i in sorted(got, reverse=True) if c >= .5]


def _place(t: _Table, i: int, show) -> dict:
    f = t.figs[i]
    return {"file": f["file"], "sheet": f["sheet"], "cell": f["cell"], "row": f["name"], "period": f["date"], "case": f["case"], "shown": f.get("said") or show(f), "line": f.get("line", "")}


def _first(t: _Table, ids: list[int], have: set, when: list[str]) -> list[int]:
    """The places whose names stand in the sentence come first; the order of the files after that."""
    def key(i):
        f = t.figs[i]
        w = t.words[i] or _words(f.get("line", ""))
        on = bool(f["date"]) and any(U.same_period(f["date"], p) for p in when)
        return -S._cover(w, have), -on, -S._cover(_words(f["case"]), have) if f["case"] else 0, bool(f.get("hidden")), bool(f.get("link")), i
    return sorted(ids, key=key)


class _Work:
    """What a figure can be worked out from. One figure is given, the other follows from the result, so it is looked up and not searched for."""

    def __init__(self, t: _Table, show):
        self.t, self.show = t, show

    def _name(self, i: int, home) -> str:
        at = self.t.at[i]
        if not at:
            return self.t.figs[i].get("said") or self.show(self.t.figs[i])
        file, sheet, col, r = at
        return ("" if home[:2] == at[:2] else f"[{file}]{sheet}!" if home[0] != file else f"{sheet}!") + f"{col}{r}"

    def _pair(self, i: int, j: int, pool: set) -> bool:
        a, b = self.t.at[i], self.t.at[j]
        return i in pool and j in pool or bool(a and b) and a[:2] == b[:2] and (a[2] == b[2] or a[3] == b[3])

    def of(self, s, pool: list[int], named: set) -> list[dict]:
        t, out = self.t, {}
        inside = set(pool)
        share = s.kind in ("%", "x", "num", "bps")
        v, h = s.value, s.half

        def put(how: str, ids: tuple, value: float, unit: str, rank: int):
            of = [t.figs[i] for i in ids]
            if len({f["value"] for f in of}) == 1 and rank != 1 and "+" not in how:       # a figure by itself
                return
            key = tuple(sorted((f["name"], f["case"], f["date"], f["value"]) for f in of)), rank
            here = sum(i in named for i in ids)
            home = next((t.at[i] for i in ids if t.at[i]), ("", ""))
            text = how
            for n, i in enumerate(ids):
                text = text.replace(f"<{n}>", self._name(i, home))
            places = max(S.digits(f.get("format") or "0") and len(f["format"].partition(".")[2]) for f in of)
            fig = {"name": "", "value": value, "unit": unit, "format": "0." + "0" * (places if unit not in ("%", "x") else max(1, s.places) if unit == "%" else 2)}
            row = {"how": text, "of": [_place(t, i, self.show) for i in ids[:12]], "shown": self.show(fig), "named": min(here, len(ids))}
            back = rank == 0 and U.year_of(of[0]["date"] or "") < U.year_of(of[1]["date"] or "")            # a change is counted from the earlier year
            order = (-here / len(ids), -(here > 0), len(ids) > 2, rank, back, not all(self._pair(ids[0], i, set()) for i in ids[1:]), text)
            if key not in out or order < out[key][0]:
                out[key] = (order, row)

        for own in (False, True) if s.kind == "num" else (False,):
            vals = t.own if own else t.worth
            x, hx = (s.n, .505 * 10 ** -s.places) if own else (v, h)
            for i in pool:
                a, f = vals[i], t.figs[i]
                u = f.get("unit") or ""
                same = s.kind == "num" or t.kind[i] == ("%" if s.kind == "bps" else s.kind) and not s.other_money(t.cur[i])
                size = lambda y: y / (100 if u == "%" and own else 1 if own else U.size(u) if u not in ("%", "x", "bps") else 1e-4 if u == "bps" else 1)  # noqa: B023,E731 - a result in the unit of its cells
                if same and x:
                    for j in t.near(a + x, hx, own):                    # b - a, and a sum where a is the total less b
                        if j != i and t.like(i, j) and self._pair(i, j, inside):
                            put("<0> - <1>", (j, i), size(vals[j] - a), u, 1)
                    if a > x:
                        for j in t.near(a - x, hx, own):
                            if j != i and t.like(i, j) and self._pair(i, j, inside):
                                put("<0> - <1>", (i, j), size(a - vals[j]), u, 1)
                        continue
                    for j in t.near(x - a, hx, own):
                        if j != i and t.like(i, j) and self._pair(i, j, inside):
                            put("<0> + <1>", (min(i, j), max(i, j)), size(a + vals[j]), u, 2)
            if own or not share or not v:
                continue
            for i in pool:
                a, f = t.worth[i], t.figs[i]
                if not a or t.kind[i] in ("%", "x"):
                    continue
                pct = "%" if s.kind != "x" else "x"
                if v > h:
                    for lo, hi, top in ((a * (v - h), a * (v + h), False), (a / (v + h), a / (v - h), True)):         # b / a, and a / b
                        for j in t.near((lo + hi) / 2, (hi - lo) / 2, False):
                            if j != i and t.kind[j] == t.kind[i] and t.like(i, j) and self._pair(i, j, inside):
                                n, d = (i, j) if top else (j, i)
                                put("<0> / <1>", (n, d), t.worth[n] / t.worth[d], pct, 0 if s.kind == "x" else 3)
                if s.kind == "x":
                    continue
                for sign in (1, -1):                                    # (b - a) / a, and (a - b) / b
                    if 1 + sign * v - h > 0:
                        for base, x_, r in ((i, a * (1 + sign * v), a * h), (None, a / (1 + sign * v), a * h / (1 + sign * v) ** 2)):
                            for j in t.near(x_, r, False):
                                new, old = (j, i) if base is not None else (i, j)
                                if j != i and t.like(i, j) and self._pair(i, j, inside) and t.worth[old]:
                                    put("(<0> - <1>) / <1>", (new, old), t.worth[new] / t.worth[old] - 1, "%", 0)
        seen: set = set()
        for i in pool:
            self._runs(s, i, put, seen)
        rows = sorted(out.values(), key=lambda x: x[0])
        return [r for _, r in rows[:MOST_WORKED]]

    def _runs(self, s, i: int, put, seen: set) -> None:
        """The sum and the average of the cells beside a figure without a gap, and the growth a year along its row."""
        t = self.t
        if not t.at[i]:
            return
        file, sheet, col, r = t.at[i]
        for ids, pos in ((t.cols[file, sheet, col], lambda k: t.at[k][3]), (t.rows[file, sheet, r], lambda k: _number_of(t.at[k][2]))):
            if i not in ids:
                continue
            a = b = ids.index(i)
            while a and pos(ids[a]) - pos(ids[a - 1]) == 1 and t.like(i, ids[a - 1]):
                a -= 1
            while b + 1 < len(ids) and pos(ids[b + 1]) - pos(ids[b]) == 1 and t.like(i, ids[b + 1]):
                b += 1
            for run in (ids[a:b + 1], ids[a:b], ids[a + 1:b + 1]):
                if len(run) < 3 or i not in run or (run[0], run[-1]) in seen:
                    continue
                seen.add((run[0], run[-1]))
                for own in (False, True) if s.kind == "num" else (False,):
                    x, h = (s.n, .505 * 10 ** -s.places) if own else (s.value, s.half)
                    if s.kind not in ("num", t.kind[i], "bps") or s.other_money(t.cur[i]):
                        continue
                    f = t.figs[i]
                    signed = [float(t.figs[k]["value"]) for k in run]
                    one = (t.own[i] if own else t.worth[i]) / abs(signed[run.index(i)]) if signed[run.index(i)] else 0
                    where = f"{t.at[run[0]][2]}{t.at[run[0]][3]}:{t.at[run[-1]][2]}{t.at[run[-1]][3]}"
                    for how, y, rank in (("SUM", sum(signed), 1), ("AVERAGE", sum(signed) / len(signed), 4)):
                        if one and abs(abs(y) * one - x) <= h + 1e-9 * x and len({t.figs[k].get("unit") for k in run}) == 1:
                            put(f"{how}({where})", tuple(run), y, f.get("unit") or "", rank)
        if s.kind not in ("%", "num") or not t.worth[i] or not U.year_of(t.figs[i]["date"]):
            return
        for j in t.rows[file, sheet, r]:
            n = U.year_of(t.figs[j]["date"]) - U.year_of(t.figs[i]["date"]) if t.figs[j]["date"] and t.figs[j]["case"] == t.figs[i]["case"] else 0
            if n > 1 and t.worth[j] and t.like(i, j):
                g = (t.worth[j] / t.worth[i]) ** (1 / n) - 1
                if abs(abs(g) - s.value) <= s.half:
                    put(f"(<0> / <1>)^(1/{n}) - 1", (j, i), g, "%", 1)


def _number_of(col: str) -> int:
    from openpyxl.utils import column_index_from_string
    return column_index_from_string(col)


def facts(text: str, figs: list, texts, show) -> list[dict]:
    t = _Table([*figs, *(f for name, x in texts for f in _of_text(str(name), str(x or "")))])
    text = str(text or "")
    out, stands = [], []
    lines = [(a, b) for a, b in S._sentences(text)]
    said = S.mentions(text)
    for s in said:
        a, b = next(((a, b) for a, b in lines if a <= s.start < b), (0, len(text)))
        both = [s, S.other(s)] if s.other else [s]
        same: dict = {}
        other: dict = {}
        for x in both:
            one, two = _stands(t, x)
            same.update(dict.fromkeys(one)), other.update(dict.fromkeys(two))
        stands.append((s, both, list(same), [i for i in other if i not in same], text[a:b]))
    work = _Work(t, show)
    named: dict = {}
    for s, both, same, other, sent in stands:
        have, when = S._set(sent), U.periods(sent)
        if sent not in named:
            named[sent] = _named(t, have)[:60]
        at, digits = _first(t, same, have, when), _first(t, other, have, when)
        mine = set(named[sent])
        # the figures of the same sentence are what this one is worked out from more often than any other
        beside = [i for x, _, ids, _, there in stands if x is not s and there == sent for i in _first(t, ids, have, when)[:3]]
        pool = list(dict.fromkeys([*beside, *named[sent]]))
        worked = next((w for x in both if (w := work.of(x, pool, mine | set(beside)))), [])
        if not worked and not at and s.fine:
            worked = work.of(s, list(range(len(t.figs)))[:4000], set())
        row = {"text": s.text, "start": s.start, "end": s.end, "value": s.value, "n": s.n, "kind": s.kind, "unit": s.unit, "scale": s.scale, "places": s.places, "neg": s.neg, "about": s.about,
               "at": [_place(t, i, show) for i in at[:MOST_AT]], "more": max(0, len(at) - MOST_AT), "digits": [_place(t, i, show) for i in digits[:MOST_AT]], "worked": worked}
        if s.other:
            row["other"] = s.other
        out.append(row)
    return out
