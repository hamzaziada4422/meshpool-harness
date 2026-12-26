"""P14: does the text of a chart page misquote its chart?

Code judges only what needs no words, so it holds in every language: a figure that neither the chart nor any known fact gives, a
figure in the wrong scale or unit, a figure beside one bar's name that the chart gives to another bar, and a sign that is the
opposite of the bar's. What a sentence means (rose, doubled, a third, the highest, three of the four) is judged by the reader of
the finished files, who gets each slide's text and its charts as tables from slide_tables()."""
from __future__ import annotations

import itertools
import re
from bisect import bisect_left, bisect_right
from collections import Counter
from pathlib import Path
from statistics import median

from . import quantity as Q
from .common import ARABIC, label_year

_UNITS = ("money", "%", "x")                               # units that exclude each other
_STEPS = (1e-9, 1e-6, 1e-3, 1.0, 1e3, 1e6, 1e9)
_REL = 0.006


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _near(a: float, b: float, half: float, rel: float = 1e-9) -> bool:
    a, b = abs(a), abs(b)
    return abs(a - b) <= max(half, rel * max(a, b)) + 1e-9 * max(a, b)


def _steps(rows: list) -> list | None:
    """The steps of a bridge that is drawn as stacked columns: an invisible base, the part above zero, the part below it. None when each
    bar does not start where the one before ended."""
    if len(rows) not in (2, 3) or max(map(len, rows)) < 3 or not any(rows[0]):
        return None
    out, run = [], None
    for j in range(max(map(len, rows))):
        base, up, down = ((r[j] if j < len(r) else None) or 0.0 for r in (rows + [[]])[:3])
        lo, hi = (down, up) if up and down else (base + down, base + up)
        ends = [(lo, hi), (hi, lo)]                        # from where to where: up, or down
        whole = next((b for a, b in ends if not a and (run is None or abs(b - run) < 1e-6 * max(abs(b), 1))), None)
        step = whole if whole is not None or run is None else next((b - a for a, b in ends if abs(a - run) < 1e-6 * max(abs(a), 1)), None)
        if step is None:
            return None
        run = step if whole is not None else run + step
        out.append(step)
    return out


class Cell(str):
    """A value in the rows of a chart; drawn: as the slide shows it, "$11m"."""
    drawn = ""


def _mark(fmt: str) -> str:
    """What a number format writes beside the number: "$m", "%", "t"."""
    from meshpool_harness.ui.previews import _number
    return "".join(c for c in _number(1, fmt) if c.isalpha() or c == "%" or Q._money(c))


def _unit_in(text: str) -> str:
    """The unit that a heading or an axis names: "$m" of "Net sales, $m", "Mio. \u20ac" of "Umsatz in Mio. \u20ac". "" for a sentence."""
    from engines.sheets import units as U
    for piece in re.split(r"[,\u060c()|]", str(text or "")):
        words = list(itertools.dropwhile(lambda w: not Q.unit(w)[0], piece.split()))
        if words and not any(c.isdigit() for c in piece):
            t = " ".join(words)
            if len(words) > 1 and Q.unit(t)[0] == "money" and Q.unit(t)[1] and Q.unit(words[-1])[0] == "money":
                return t                                   # "Mio. \u20ac" stands after its number
            if got := U.parse_unit(t):
                return got
    return ""


def _drawn(chart: dict, se: dict, about: str, values: list, scaled: bool) -> list[str]:
    """The values of a series as the slide shows them: in the format of its labels or its data, else with the unit that the axis, the
    title or the heading names. Two values that the format would draw alike get a place more."""
    from engines.sheets import book as B
    from engines.sheets import units as U
    from meshpool_harness.ui.previews import _number
    own = [f for f in (se.get("label_format"), se.get("format")) if f and f != "General"]
    others = {_mark(f): f for f in chart.get("formats") or [] if _mark(f)}
    fmt = next((f for f in own if _mark(f)), "") or (next(iter(others.values())) if len(others) == 1 else "")
    axes = chart.get("axis_titles") or []
    unit = "" if fmt else next((u for t in (chart.get("unit"), *(axes if len(axes) == 1 else ()), chart.get("title"), se.get("name"), about) if (u := _unit_in(t))), "") or str(chart.get("unit") or "")
    first = fmt or next(iter(own), "")
    div = U.format_unit(first)[2] if first else 1.0
    have = [v for v in values if v is not None]
    for more in range(4):
        if fmt and not more:
            quoted = "%" in _mark(fmt) and "%" not in "".join(fmt.split('"')[::2])
            say = lambda v: _number(v / 100 if scaled or quoted else v, fmt)  # noqa: E731
        else:
            places = U.format_unit(first)[1] + more if first else None                         # no format: as many as the value has
            u = U.format_unit(fmt)[0] if fmt else unit
            say = lambda v, u=u, places=places: B.show({"value": v / (100 if u == "%" else div), "unit": u, "name": "", "format": "0." + "0" * (places if places is not None else len(f"{v:.6g}".partition(".")[2]))})  # noqa: E731
        out = {v: say(v) for v in have}
        if len(set(out.values())) == len(out) and all(any(c.isdigit() for c in t) for t in out.values()):
            break
    return ["" if v is None else out[v].strip() for v in values]


class Plot:
    """What one chart gives a reader: the value of each bar, and all that follows from its values alone."""

    def __init__(self, chart: dict, about: str = ""):
        self.cats = [str(c).strip() for c in chart.get("categories") or []]
        self.rows = []
        for se in chart.get("series") or []:
            at = se.get("points") or dict(enumerate(se.get("values") or []))                        # a blank keeps its place
            self.rows.append((str(se.get("name") or ""), [at[j] if _num(at.get(j)) else None for j in range(max(at, default=-1) + 1)]))
        self.stacked = bool(chart.get("stacked")) or str(chart.get("kind") or "").startswith("stacked")
        series = chart.get("series") or []
        if self.stacked and (steps := _steps([r for _n, r in self.rows])):
            series = series[1:2]
            self.rows, self.stacked = [(self.rows[1][0], steps)], False
        formats = [str(f) for f in chart.get("formats") or [] if f]
        plain = " ".join(formats)
        self.kind, self.scale = Q.unit(chart.get("unit"), plain)
        if not self.kind:                                  # "Closing cash balance, €m"
            self.kind, self.scale = next((u for u in map(Q.unit, re.split(r"[,،()|]", str(about or ""))) if u[0] in ("money", "%")), ("", None))
        self.unit = str(chart.get("unit") or "") or {"scale": ""}.get(self.kind, self.kind) + (f" x {self.scale:,.0f}" if self.scale else "")
        flat, scaled = [v for _n, r in self.rows for v in r if v is not None], False
        if not chart.get("unit") and any("%" in "".join(f.split('"')[::2]) for f in formats) and flat and max(map(abs, flat)) <= 1.5:
            self.rows = [(n, [v if v is None else v * 100 for v in r]) for n, r in self.rows]      # 0.46 under a percent format is drawn as 46%
            flat, scaled = [v * 100 for v in flat], True
        self.flat, self.drawn = flat, lambda: [_drawn(chart, se, about, r, scaled) for se, (_n, r) in zip(series, self.rows)]
        self.minus = any(f.partition(";")[2].lstrip().startswith("(") for f in formats)                                  # losses are drawn in brackets
        self.dated = any(d.isdigit() for c in self.cats for d in c)                                  # periods, so a run of bars has an average
        self.own, self.pct, self.times = self._gives()

    def _gives(self) -> tuple[set, set, set]:
        own, pct, times = set(self.flat), set(), set()
        rows = [r for _n, r in self.rows if r and None not in r]
        level = len({len(r) for r in rows}) == 1
        cols = [list(c) for c in zip(*rows)] if level and len(rows) > 1 else []
        lines = rows + cols + ([[sum(c) for c in cols]] if cols else []) + ([[sum(r) for r in rows]] if cols else [])
        for r in lines:
            n = len(r)
            parts = [sum(c) for k in range(2, n + 1) for c in itertools.combinations(r, k)] if n <= 8 else \
                [sum(r[i:j]) for i in range(n) for j in range(i + 2, n + 1)]
            total = sum(r)
            own |= set(parts) | {total - v for v in r} | {median(r)} | {total / n} | ({sum(r[i:j]) / (j - i) for i in range(n) for j in range(i + 1, n + 1)} if self.dated else set())
            if total:
                pct |= {v / total * 100 for v in (*r, *parts)}
        ends = self.flat + [sum(x) for x in (*rows, *cols)] if len(self.flat) <= 60 else self.flat[:60]
        for a, b in itertools.permutations(ends, 2):
            own.add(a - b)
            if b:
                pct |= {(a - b) / b * 100, a / b * 100}
                times.add(a / b)
        for r in lines:
            for i, j in itertools.combinations(range(min(len(r), 40)), 2):
                if r[i] > 0 and r[j] > 0:
                    pct.add(((r[j] / r[i]) ** (1 / self._years(i, j)) - 1) * 100)
        if len(rows) == 2 and level:                       # a range chart: a low end and a high end, or a low end and a width
            own |= {(a + b) / 2 for a, b in zip(*rows)} | {a + b / 2 for a, b in zip(*rows)}
        return own, pct, times

    def _years(self, i: int, j: int) -> float:
        a, b = (label_year(self.cats[k]) if k < len(self.cats) else None for k in (i, j))
        return float(b - a) if a and b and b > a else float(j - i)

    def ways(self, f: Q.Figure) -> list[tuple[float, float]]:
        """The figure in the chart's own unit: [(value, half of its last digit)]. Unknown scales leave thousands open."""
        if f.kind in ("%", "x", "pp", "bp"):
            return list(zip(f.values, f.halves))
        ks = {f.scale / self.scale} if f.scale and self.scale else {1.0, f.scale, f.scale / 1e3, f.scale / 1e6} if f.scale else {1.0, 1 / (self.scale or 1.0)}
        return [(v * k, h * k) for v, h in zip(f.values, f.halves) for k in ks]

    def gives(self, f: Q.Figure) -> bool:
        sets = {"%": [self.pct] + [self.own] * (self.kind in ("%", "")), "pp": [self.own, self.pct], "x": [self.times] + [self.own] * (self.kind in ("x", ""))}.get(f.kind)
        if f.kind == "bp":
            return any(_near(v, d * (1 if self.kind == "bp" else 100), h, _REL) for v, h in self.ways(f) for d in self.own)
        if sets is None:
            sets = [self.own] + ([self.pct, self.times] if not f.kind else [])
        return any(_near(v, d, h, _REL) for v, h in self.ways(f) for s in sets for d in s) or \
            f.kind in ("", self.kind) and any(lo <= v <= hi for lo, hi in self._spans() for v, _h in self.ways(f))

    def _spans(self) -> list[tuple[float, float]]:
        """From where to where the second of two stacked series runs: a football field draws its ranges this way."""
        if len(self.rows) != 2 or not self.stacked:
            return []
        return [(a, a + b) for a, b in zip(self.rows[0][1], self.rows[1][1]) if a is not None and b is not None]

    def cells(self):
        """(series, bar, value) of every bar."""
        return [(i, j, v) for i, (_n, r) in enumerate(self.rows) for j, v in enumerate(r) if v is not None]

    def named(self, sentence: str, loose: bool = False) -> tuple[dict, dict]:
        """The series and the bars a sentence names in full: {index: (start, end)}, the longer name first."""
        out, taken = [], []
        for names in ([n for n, _r in self.rows] if len(self.rows) > 1 else [], self.cats):
            got: dict = {}
            for i, name in sorted(enumerate(names), key=lambda x: -len(x[1])):
                if len(name) < 2 and not name.isdigit() or names.count(name) > 1:
                    continue
                year = label_year(name)
                want = re.escape(name) if year is None else rf"{re.escape(name)}|(?:FY\s?)?{year}" if sum(label_year(n) == year for n in names) == 1 else re.escape(name)
                lead = r"(?<!\w)(?:[وفبلك]?ال|[وفبلك])?" if ARABIC.match(name) else r"(?<!\w)"
                for m in re.finditer(rf"{lead}(?:{want})(?!\w)", sentence, re.I if loose else 0):
                    if not any(a < m.end() and m.start() < b for a, b in taken):
                        got.setdefault(i, m.span())
                        taken.append(m.span())
            out.append(got)
        return out[0], out[1]


class Known:
    """The figures of the person's files and of the facts: as written, and what two of them give together. A run knows hundreds of
    figures, and two of a hundred give almost any number: only the facts a page cites (ids) and its chart count for that."""

    def __init__(self, entries, plots: list, ids=None):
        rows = [(e, None, None, None) if _num(e) else (*e, None)[:4] for e in entries or ()]
        self.said = [r[:3] for r in rows]
        self.any = bool(self.said)
        near = [r[:3] for r in rows if not ids or r[3] is None or r[3] in ids]
        base = {(abs(float(v)), k) for v, k, _s in near} | {(abs(v), p.kind) for p in plots for r in (p.flat, [sum(v for v in r if v is not None) for _n, r in p.rows]) for v in r}
        scale = next((p.scale for p in plots if p.scale), None)
        if scale:
            base |= {(abs(v) * s / scale, k) for v, k, s in near if s}
        self.base = sorted({v for v, _k in base})
        self.amounts, self.others = sorted({v for v, k in base if k in ("money", "scale", "", None)}), sorted({v for v, k in base if k != "money"})

    def writes(self, f: Q.Figure, exact: bool = False) -> bool:
        """Stated in a file. exact: in the same unit and scale."""
        if exact:
            return any(k == f.kind and (s or 1.0) == (f.scale or 1.0) and _near(v, w, 0) for v, k, s in self.said if k is not None for w in f.values)
        means = list(zip(f.values, f.halves))
        return any(_near(v * k, w, h if f.scale else 0) for v, _k, _s in self.said for w, h in means for k in _STEPS) or \
            f.kind == "%" and any(_near(v * 100, w, h) for v, _k, _s in self.said for w, h in means)

    def times(self, f: Q.Figure) -> int:
        return sum(_near(v, w, 0) for v, _k, _s in self.said for w in f.values)

    def gives(self, f: Q.Figure, plots: list) -> bool:
        """Is it the sum, difference, product, ratio or change of two of them? An amount of money is a sum of amounts, or an amount
        times or by something else; a share or a number of things counted is no sum with money in it."""
        money, counts = f.kind == "money", not f.kind and all(p.unit and not p.kind for p in plots)
        add, by = self.amounts if money else self.others if counts or f.kind else self.base, self.others if money else self.base

        def has(B: list, lo: float, hi: float) -> bool:
            i = bisect_left(B, max(lo, 0.0) - 1e-9)
            return hi >= 0 and i < len(B) and B[i] <= hi + 1e-9
        for t, h in dict.fromkeys(w for p in plots for w in p.ways(f)):
            if any(has(add, t - b - h, t - b + h) or has(add, b + t - h, b + t + h) or has(add, b - t - h, b - t + h) for b in add):
                return True
            for b in by:
                if b and any(has(self.base, (t - h) * k, (t + h) * k) for k in (b, 1 / b, 100 / b, *([] if money or counts else [b / 100]))):
                    return True
            # a change runs between two figures of one sort
            if f.kind == "%" and any(has(S, b * (1 + (t - h) / 100), b * (1 + (t + h) / 100)) or has(S, b * (1 - (t + h) / 100), b * (1 - (t - h) / 100))
                                     for S in (self.amounts, self.others) for b in S) or f.kind == "bp" and any(has(self.others, b + (t - h) / 100, b + (t + h) / 100) for b in self.others):
                return True
        return False


def _sentences(text: str) -> list[str]:
    figs = [(f.start, f.end) for f in Q.read(text)]
    cut = [0] + [m.end() for m in re.finditer(r"[.;:!?؛؟\n](?=\s|$)|\n", text) if not any(a <= m.start() < b for a, b in figs)] + [len(text)]
    return [text[a:b] for a, b in zip(cut, cut[1:]) if text[a:b].strip()]


def _digits(f: Q.Figure) -> int:
    return len("".join(c for c in f.raw if c.isdigit()).translate(Q._PLAIN).strip("0"))


def judge(plots: list[Plot], text: str, known: Known) -> list[tuple]:
    """[(figure, what the chart shows, sure)] for one text. Not sure: a true sentence can look the same, so only the reader is told."""
    out = []
    for said in _sentences(text.replace("**", "")):
        figs = [f for f in Q.read(said) if not f.year()]
        spans = [s for p in plots for part in p.named(said) for s in part.values()]
        figs = [f for f in figs if not any(a <= f.start < b for a, b in spans)]                    # a figure inside a bar's own name
        for f in figs:
            got = next((w for p in plots for w in [_sign(p, said, f) or _unit(p, plots, said, f, known) or _other_bar(p, said, f, figs, known) or _sum(p, said, f)] if w), None)
            if got is None and (f.kind or f.values[0] >= 100) and not any(p.gives(f) for p in plots) and not known.writes(f):
                grew = _change(plots) if f.kind == "%" else ""
                got = (f"not on the chart{grew}", False) if not known.any else (f"neither the chart nor the files give it{grew}", bool(f.kind) or _digits(f) >= 3) if not known.gives(f, plots) else \
                    (f"neither on the chart nor in a file as written, though two figures of the files can give it{grew}", False)
            if got:
                out.append((f, *got))
    return out


def _change(plots: list) -> str:
    """The change a chart of one series shows from its first period to its last, to stand beside a per cent it does not give."""
    p = plots[0]
    ends = [r for _n, r in p.rows][0]
    if len(plots) > 1 or len(p.rows) > 1 or p.kind == "%" or not p.dated or len(ends) != len(p.cats) or len(ends) < 2 or not ends[0] or ends[0] < 0 or ends[-1] is None:
        return ""
    return f"; from {p.cats[0]} to {p.cats[-1]} it changes by {(ends[-1] / ends[0] - 1) * 100:+.1f}%"


def _one(p: Plot, said: str, loose: bool = False):
    """The bars a sentence speaks of, when it names one: (series or None, bar or None, where the name stands)."""
    s, c = p.named(said, loose)
    if len(s) > 1 or len(c) > 1 or not (s or c):
        return None
    return next(iter(s), None), next(iter(c), None), list(c.values()) + list(s.values())


def _of(p: Plot, who) -> list[float]:
    return [v for i, j, v in p.cells() if who[0] in (None, i) and who[1] in (None, j)]


def _name(p: Plot, i, j) -> str:
    return ", ".join(x for x in ((p.rows[i][0] if i is not None and len(p.rows) > 1 else ""), p.cats[j] if j is not None and j < len(p.cats) else "") if x)


def _sign(p: Plot, said: str, f: Q.Figure):
    who = _one(p, said)
    if not who or not (f.sign or f.bracket and p.minus and not f.kind) or f.kind not in ("", p.kind):
        return None
    sign = -1 if f.bracket else f.sign
    mine = _of(p, who)
    if any(_near(v, w, h) and v * sign < 0 for w, h in p.ways(f) for v in mine) and not any(_near(v, w, h) and v * sign > 0 for w, h in p.ways(f) for v in p.own):
        return f"{_name(p, *who[:2])} is {'above' if sign < 0 else 'below'} zero on the chart", not f.bracket       # "Price (22)" can be an aside
    return None


def _unit(p: Plot, plots: list, said: str, f: Q.Figure, known: Known):
    who = _one(p, said, True)
    mine = _of(p, who) if who else []
    if known.writes(f, exact=True):
        return None
    if f.kind in _UNITS and p.kind in _UNITS and f.kind != p.kind and _digits(f) >= 2 and len(mine) == 1 and any(_near(mine[0], w, 0) for w in f.values):
        whole = [v for v in p.flat + [sum(r) for _n, r in p.rows if None not in r] if v]
        near = {"%": [x for v in whole for x in (mine[0] / v * 100, (mine[0] - v) / v * 100, v / mine[0] * 100, (v - mine[0]) / mine[0] * 100)],
                "x": [x for v in whole for x in (mine[0] / v, v / mine[0])]}.get(f.kind, []) if mine[0] else []
        if not any(_near(v, w, h) for v in near for w, h in zip(f.values, f.halves)):
            return f"{_name(p, *who[:2])} is {_figure(p, mine[0])} on the chart", True
    if f.scale and p.scale and f.kind in ("money", "scale") and not any(q.gives(f) for q in plots):
        bars = p.flat if _digits(f) >= 3 else mine
        hit = next((v for v in bars for w in f.values for k in _STEPS if k != 1.0 and _near(v, w * f.scale / p.scale * k, 0)), None)
        if hit is not None:
            return f"the chart shows {_figure(p, hit)}", True
    return None


def _other_bar(p: Plot, said: str, f: Q.Figure, figs: list, known: Known):
    """The value of another bar beside the name of this one. A true sentence can set a bar against the highest, the last or the one
    before it without naming that one ("Lyon trails the 610 of the dearest city", "up on 2024 at 115"), so those only go to the reader."""
    who = _one(p, said)
    if not who or not _one(p, said, True) or f.kind not in ("", p.kind) or not f.kind and p.kind in ("%", "x") or f.kind == "money" and f.scale != p.scale:
        return None
    mine = _of(p, who)

    def told(g, vals) -> bool:
        return any(_near(v, w, h) for w, h in p.ways(g) for v in vals)
    total = [sum(v for v in r if v is not None) for _n, r in p.rows]
    hits = [(i, j) for i, j, v in p.cells() if told(f, [v]) and not (who[0] in (None, i) and who[1] in (None, j)) and
            (who[0] is None or who[1] is None or (i == who[0]) != (j == who[1]))]
    if not mine or not hits or told(f, [*mine, sum(mine), *total] + [a - b for a in mine for b in p.flat + total]):
        return None
    row = [v for i, _j, v in p.cells() if i == hits[0][0]]
    far = p.rows[hits[0][0]][1][hits[0][1]] not in (max(row), min(row))
    if p.dated and who[1] is not None:
        far = far and hits[0][1] != len(p.cats) - 1 and hits[0][1] != who[1] - 1
    if who[0] is not None:
        far = far and hits[0][0] == who[0]                 # another series of the same year is what a line compares with
    words = min(len((said[b:f.start] if b <= f.start else said[f.end:a]).split()) for a, b in who[2])
    alone = not any(g is not f and p.gives(g) for g in figs) and known.times(f) <= sum(told(f, [v]) for v in p.flat)      # a file that says it once more may mean something else
    return f"the chart gives {f.raw} to {_name(p, *hits[0])}, not to {_name(p, *who[:2])}", far and alone and words <= 4 and known.any


def _sum(p: Plot, said: str, f: Q.Figure):
    """A figure in the chart's own unit beside the name of one bar that is not its value, but follows from several bars: "The depot
    causes 73%" is 58 and 15 together. Often right ("North is 110 ahead"), so only the reader is told."""
    who = _one(p, said, True)
    mine = _of(p, who) if who else []
    if len(mine) != 1 or f.kind != p.kind or any(_near(v, w, h, _REL) for w, h in p.ways(f) for v in p.flat) or not any(_near(v, w, h, _REL) for w, h in p.ways(f) for v in p.own):
        return None
    return f"{_name(p, *who[:2])} is {_figure(p, mine[0])} on the chart", False


def _figure(p: Plot, v: float) -> str:
    unit = {"%": "%", "x": "x", "pp": " pp", "bp": " bp"}.get(p.kind, "")
    return f"{v:,.10g}{unit}"


def _plots(charts: list, about: str) -> list[Plot]:
    return [p for p in (Plot(c, about) for c in charts) if p.flat]


def misquotes(charts: list, texts: list, agreement: dict | None = None, about: str = "", ids=None) -> list[tuple]:
    """[(figure as written, value, unit)]: the figures code is sure of. charts: as measure() reads them, with "unit" when the plan
    gives it. texts: each a string. agreement["known"]: the figures of the facts (validate_pptx.know). about: the chart's heading. ids: the facts the page cites."""
    plots = _plots(charts, about)
    if not plots:
        return []
    known = Known((agreement or {}).get("known"), plots, ids)
    return list(dict.fromkeys((f.raw, f.values[0] * (-1 if f.sign < 0 else 1), f.kind) for t in texts for f, _why, sure in judge(plots, str(t or ""), known) if sure))


def wrong_rates(charts: list, labels: list) -> list[tuple]:
    """[(label, the right one)]: a yearly growth rate written on a chart whose columns are years, when no two of its
    columns give it. "CAGR -16.6%" from 842 in 2023 to 488 in "2030 target" counts three columns as three years; over the
    seven years it is -7.5%. A chart without years is not judged."""
    out = []
    for text in labels:
        got = next((f for f in Q.read(text) if f.kind == "%"), None)
        rates, whole = [], None
        for p in (Plot(c) for c in charts) if got else ():
            years, rows = [label_year(x) for x in p.cats], [[v or 0 for v in r] for _n, r in p.rows if len(r) == len(p.cats)]      # a gap is no end
            if len(years) < 2 or None in years or not rows:
                continue
            for r in rows + ([[sum(x) for x in zip(*rows)]] if len(rows) > 1 else []):
                for i, j in itertools.combinations(range(len(r)), 2):
                    if r[i] > 0 and r[j] > 0 and years[j] > years[i]:
                        rates.append(((r[j] / r[i]) ** (1 / (years[j] - years[i])) - 1) * 100)
                        whole = rates[-1] if whole is None and (i, j) == (0, len(r) - 1) else whole
        if rates and not any(abs(got.values[0] * (got.sign or 1) - g) <= got.halves[0] + 0.051 for g in rates):
            out.append((str(text).strip(), whole))
    return out


def when(label) -> str:
    """What a period's own sign says of it: "2025A" is actual, "FY26E", "2027F", "2026B" and "2026P" are not yet."""
    t = str(label).replace(" ", "").upper()
    return "" if not t[-3:-1].isdigit() or label_year(label) is None else {"A": "actual"}.get(t[-1], "forecast" if t[-1] in "EFBP" else "")


def tables(charts: list, texts: list, about: str = "", agreement: dict | None = None, ids=None) -> list[list]:
    """Each chart of a page as rows of cells: its unit and labels, whether a period is actual or forecast, then each series. Under the
    last one, the figures of the page's words that need a reader, each with what the chart shows and the words around it."""
    plots, out = _plots(charts, about), []
    for p in plots:
        marks = [when(c) for c in p.cats]
        unit = f"in {p.unit}" if p.unit else ""
        rows = [[unit, *(p.cats or map(str, range(1, max(len(r) for _n, r in p.rows) + 1)))]] + ([["", *marks]] if any(marks) else [])
        out.append(rows + [[name, *(Cell("" if v is None else f"{v:,.0f}" if abs(v) >= 1e6 else f"{v:.6g}") for v in r)] for name, r in p.rows])
        for row, forms in zip(out[-1][len(rows):], p.drawn()):
            for cell, form in zip(row[1:], forms):
                cell.drawn = form
    known = Known((agreement or {}).get("known"), plots, ids)
    look = [["look at", f"{f.raw}: {why}", said.strip()] for t in texts for said in str(t or "").splitlines() for f, why, _sure in judge(plots, said, known)] if plots else []
    if out:
        out[-1] += [r for i, r in enumerate(look) if r not in look[:i]]
    return out


def files_say(texts: list, facts: list | None, plots: list = ()) -> list[list]:
    """["the files say", a line of the files, the words of the page] for each sentence with a figure that such a line gives and that
    shares a word with it: "Services employ 190 people" beside a bar of 190 is right when the files count 190 people there. The
    line a chart was drawn from says what the chart says: it is left out."""
    drawn = [{v for v in p.flat if v is not None} for p in plots]
    rows, words = [], lambda t: {w for w in re.findall(r"[^\W\d_]{3,}", str(t).lower())}
    lines = [(str(f.get("text")), words(f.get("text")), {v for q in Q.read(str(f.get("text"))) if not q.year() for v in q.values})
             for f in facts or [] if isinstance(f, dict) and f.get("text") and not f.get("agent_asserted")]
    lines = [x for x in lines if not any(len(p & x[2]) > max(1, len(p) / 2) for p in drawn)]
    for said in dict.fromkeys(x.strip() for t in texts for x in _sentences(str(t or ""))):
        figs, own = [f for f in Q.read(said) if not f.year()], words(said)
        found = [(sum(bool(set(f.values) & vals) for f in figs), len(own & ws), t) for t, ws, vals in lines if own & ws]
        best = sorted((x for x in found if x[0]), key=lambda x: -x[1] - x[0])[:2]
        rows += [["the files say", t if len(t) <= 240 else t[:240] + " ...", said] for _n, _same, t in best]
    return rows


def slide_tables(path, facts: list | None = None) -> list[tuple[str, str, list]]:
    """[(where, what the chart is called, rows)] of a finished deck, for the reader of the finished files: tables() of every slide."""
    from . import measure_pptx as M
    from .sourced import Sources
    from .tools import _sidecar
    from .validate_pptx import know
    known, sources, out = know({}, facts or [])["pptx"]["agreement"], Sources(_sidecar(Path(path), "provenance")), []
    for s in M.measure(str(path))["slides"]:
        words = [(sh["text"], str(sh.get("name") or "")) for sh in s["shapes"] if sh.get("text") and sh["role"] in ("title", "title_inferred", "subtitle", "body")]
        about = " ".join(t for t, name in words if "subtitle" in name.lower())
        said = [t for t, name in words if not name.startswith("ov_") or "Label" not in name and len(re.findall(r"[^\W\d_]{2,}", t)) > 2]      # no label of the chart
        found = tables(sources.named(s["n"], s["charts"]), said, about, known, sources.ids.get(str(s["n"])))
        if found:
            found[-1] += files_say(said, facts, _plots(sources.named(s["n"], s["charts"]), about))
        out += [(f"slide {s['n']}", about, rows) for rows in found]
    return out


# ---- the part of the one reading of the finished files that is about charts (engines/review/together.py, PARTS)
KINDS = ("chart",)                                         # the kinds this part asks for and owns
NOTES = ("look at", "the files say")                      # rows under a chart that say something of the page's words
ASK = ("a sentence goes against the CHART or TABLE on its own page, or a memo's sentence against the model's rows. Go through every sentence that says something "
       "about them, in whatever language it is written, and work it out from the values: the direction (rose, fell, every year, without a break); the size of a "
       'change (doubled, by half, by 12%); a share of the whole; the highest, the lowest, the order; an average; a count ("three of the four"); whether a figure '
       "belongs to the period, place or case it is given for; percent against percentage points; a threshold met or missed. What the chart does not show is no "
       'fault: a cause, a plan, a figure of something else, even when a bar has the same value. A row "look at" under a chart names a figure code could not place in '
       'it, which may be right. A row "the files say" gives the line of the person\'s files with that figure: words that agree with it are right. When a sentence '
       'can be read in a way that fits the values, it is no fault. "quote" is the sentence.')


def for_reader(job):
    """The question about the words beside charts and tables, and its proof. The charts themselves stand under their page's words."""
    from engines.review import together as T
    own = {f.path.name: [(w, "chart", rows) for w, _name, rows in T._charts(f, notes=False)] + [(w, "table", rows) for w, rows in f.tables if rows] for f in job.files}
    model = [(f.path.name, r) for f in job.files for r in f.rows]
    if not model and not any(own.values()):
        return None
    cells = [(abs(v), None) for tables in own.values() for _w, _k, rows in tables for c in _bars(rows) for q in Q.read(c[2]) for v in q.values]
    cells = sorted(cells + [(abs(v), i) for i, (_n, r) in enumerate(model) for v in r[2].values() if _num(v)], key=lambda x: x[0])
    return T.Part(name="the words beside the charts", asks={"chart": ASK}, holds=lambda problem, job: _holds(problem, job, own, model, cells))


def _bars(rows: list) -> list[tuple[str, str, str]]:
    """(name of its row, label of its column, what stands there) of every cell with a figure; a last word on actual or forecast is none."""
    return [(str(r[0]), str(h), c if isinstance(c, str) else str(c)) for r in rows[1:] for h, c in zip(rows[0][1:], r[1:]) if any(x.isdigit() for x in str(c))]


def _spans(names, text: str) -> list[tuple[int, int, str]]:
    """Where a text names one of these in full, the longer name first."""
    out: list = []
    for n in sorted({n for n in names if n.strip()}, key=len, reverse=True):
        for m in re.finditer(rf"(?<![^\W_]){re.escape(n)}(?![^\W_])", text, re.I):
            if not any(a < m.end() and m.start() < b for a, b, _n in out):
                out.append((*m.span(), n))
    return sorted(out)


def _quoted(rows: list, values) -> tuple[list, int]:
    """(the cells of a table that these values quote, how many figures were given). A figure beside a label has to be that label's own."""
    from engines.review.together import _line
    cells, found, figs, before = _bars(rows), [], 0, ""
    given = values if isinstance(values, (list, tuple)) else [f"{k}: {_line(v)}" for k, v in values.items()] if isinstance(values, dict) else str("" if values is None else values).split(";")
    for item in map(_line, given):
        cols, lines = _spans([h for _r, h, _c in cells], item), _spans([r for r, _h, _c in cells], item)
        bare = "".join(" " if any(a <= i < b for a, b, _n in cols + lines) else x for i, x in enumerate(item))
        read = Q.read(bare)
        if not read:                                       # "2025", and the figure in the next field
            before = cols[-1][2] if cols else before
            continue
        for f in read:
            col = next((n for a, _b, n in reversed(cols) if a < f.start), "") or (cols[0][2] if cols else before)
            line = next((n for a, _b, n in reversed(lines) if a < f.start), "") or (lines[0][2] if lines else "")
            hit = [c for c in cells if (not col or c[1].lower() == col.lower()) and (not line or c[0].lower() == line.lower())
                   and any(_near(v * k, w, h * k) for v, h in zip(f.values, f.halves) for q in Q.read(c[2]) for w in q.values for k in _STEPS)]
            same = [c for c in hit if any(_near(v * k, w, 0) for v in f.values for q in Q.read(c[2]) for w in q.values for k in _STEPS)] or hit
            figs += 1
            found += [c for c in (same if len(same) < 3 else [("", "", same[0][2])]) if c not in found]
        before = ""
    return sorted(found, key=lambda c: cells.index(c) if c in cells else len(cells)), figs


def _say(cells: list, many: bool) -> str:
    """"2024: $14m, 2025: $11m"; with several rows "Sales 2024: $14m; Costs 2024: $9m". Each value as the slide shows it."""
    rows = dict.fromkeys(r for r, _h, _c in cells)
    return "; ".join((f"{n} " if many and n else "") + ", ".join((f"{h}: " if h else "") + (getattr(c, "drawn", "") or c) for r, h, c in cells if r == n) for n in rows)


def proved(rows: list, values) -> str:
    """The values a reader gave that this table (rows of cells, the labels first) really shows, each with its own label; "" for none."""
    return _say(_quoted(rows, values)[0], len(rows) > 2)


def in_words(rows: list, row: str = "") -> str:
    """A table, or the one of its rows that is quoted as "Net sales | 10 | 12", as a person reads it: "2024 14, 2025 11". "" when it is
    no row of the table."""
    flat = lambda t: re.sub(r"[\s|]+", " ", str(t)).strip().lower()  # noqa: E731
    lines = [r for r in rows[1:] if str(r[0]).strip() and _bars([rows[0], r]) and (not row or flat(" ".join(map(str, r))) in flat(row) or len(flat(row)) > 5 and flat(row) in flat(" ".join(map(str, r))))]
    return "; ".join(_say(_bars([rows[0], r]), bool(row) or len(rows) > 2) for r in lines)


def _holds(problem: dict, job, tables: dict, model: list, cells: list) -> bool | dict:
    """Does an objection rest on what the files show? Its figures, wherever the form has them, have to be there: one that names only
    figures nobody shows falls. It is held against each page that has the quoted words, then against the model and the other pages and files, and told with what the chart, table or row
    shows that it quotes; when nobody can say which one that is, without a value. cells: (size of a figure, the row of `model` it is in)."""
    from engines.review import together as T
    quote, f = T._line(problem.get("quote")), next((x for x in job.files if x.path.name == problem["file"]), None)
    if not quote or f is None:
        return False
    fields = [problem.get(k) for k in ("values", "against", "fix")]
    named = [q for x in fields for q in Q.read(T._line(x)) if not q.year()]
    there = [{i for v, h in zip(q.values, q.halves) for k in _STEPS for _v, i in _between(cells, abs(v * k), h * k)} for q in named]
    if named and not any(there):
        return False
    pages = problem.get("places") or [T._where(f, quote)]
    first = next((x for x in fields if T._line(x).strip()), None)
    quoted = lambda ts: any(_quoted(t[2], x)[0] for t in ts for x in fields)  # noqa: E731
    where, best = _which([t for t in tables[f.path.name] if t[0] in pages], fields, quote)
    on = ", ".join(w for w in where or pages if w)
    spot = f" on {on}" if on else ""
    if not quoted(best):                                   # it goes against a row of the model, or a chart or a table elsewhere
        fit, text = Counter(i for hit in there for i in hit if i is not None), T._line([quote, *fields]).lower()
        rank = {i: (str(model[i][1][1]).lower() in text, n) for i, n in fit.items()}
        rows = [model[i] for i, x in rank.items() if x == max(rank.values())][:2]
        best = [(n, "row", [["", *map(str, r[2])], [r[1], *(f"{v:.6g}" if _num(v) else str(v) for v in r[2].values())]]) for n, r in rows] if len(rows) == 1 else best
        far = [(f" on {w} of {n}" if w else f" in {n}", kind, rows) for n, ts in tables.items() for w, kind, rows in ts if n != f.path.name or w not in pages]
        if not quoted(best) and quoted(got := _which(far, fields, quote)[1]):
            best, spot = got, got[0][0]
    if not best or len({in_words(t[2]) for t in best}) > 1:
        return {"where": on, "why": "", "shown": ""}
    name, kind, rows = best[0]
    whole, cells, figs = in_words(rows, " ".join(map(str, rows[1])) if kind == "row" else ""), *_quoted(rows, first)
    part, size = _say(cells, len(rows) > 2), len(_bars(rows))
    tell = whole if size <= 24 else part
    at = f"{name} has" if kind == "row" else f"The {kind}{spot} shows"
    return {"where": on, "why": f"{at} {tell}." if tell else "", "shown": whole if size <= 8 and (not cells or len(cells) == 1 < figs) else part}


def _between(cells: list, v: float, half: float) -> list:
    """The figures that this one can be, written with half a last digit to spare."""
    half = max(half, 1e-9 * v)
    return cells[bisect_left(cells, v - half, key=lambda x: x[0]):bisect_right(cells, v + half, key=lambda x: x[0])]


def _which(tables: list, fields: list, quote: str) -> tuple[list, list]:
    """(the pages an objection is about, the table on each of them). The pages where the most of its values stand, all when it gives none;
    on a page the table with the most of them, else the one whose rows or labels the sentence names. No table when one page leaves it open."""
    fit = [len(set().union(*(_quoted(t[2], x)[0] for x in fields))) for t in tables]
    pages, out = list(dict.fromkeys(t[0] for t, n in zip(tables, fit) if n == max(fit))), []
    for page in pages:
        got = [((n, len(_spans([str(r[0]) for r in t[2][1:]], quote)), len(_spans(map(str, t[2][0][1:]), quote))), t) for t, n in zip(tables, fit) if t[0] == page]
        top = [t for g, t in got if g == max(x for x, _t in got)]
        if len(top) > 1:
            return pages, []
        out += top
    return pages, out
