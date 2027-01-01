"""A model goes on by a month, a quarter or a year: the step roll_forward of edit_office_file.

    roll(wb, step, cells)  -> [sentences]        Refused, before anything is saved, when it can't be done right

The timeline is read from the workbook's own headings, across or down, and every sheet that has it gets the new period in the same place. One period is
added at a time, so two at once are as right as one after the other. For each period:

1. `_reader` decides, for every formula outside the periods and every name, what a reference to the last period means: a range that ended there ends on the
   new one; a single cell moves on when it stands for the end (terminal value, closing cash), and stays when its label names the period (Net 2027).
2. the new column (or row) goes in after the last period, by `xl_refs.shift`.
3. `_carry` writes the last period's formulas one period on. What two periods in a row show is followed: a reference that didn't move stays. A typed figure
   is carried and named, never extrapolated.

Then the workbook is worked out before and after: a new error, or a check that held and holds no more, refuses the whole roll. `_actuals` puts real figures
in the place of a forecast period, each where this workbook types it."""
from __future__ import annotations

import copy
import datetime as _dt
import re
from dataclasses import dataclass, field

from openpyxl.workbook.defined_name import DefinedName

from engines.sheets import words as W
from engines.sheets.graph import Book, is_check, is_error, ties, verdict, walk
from meshpool_harness import xl_habits
from meshpool_harness import xl_periods as P
from meshpool_harness import xl_refs as R
from meshpool_harness import xl_spans as S
from meshpool_harness.xl_refs import Refused

MOST = 120                                            # periods one step may add
_WORDS = {1: ("month", "months"), 3: ("quarter", "quarters"), 6: ("half year", "half years"), 12: ("year", "years")}


# ------------------------------------------------------------------------------------------------ formulas in pieces
class Ref:
    """One reference of a formula: a cell, a range, whole columns or whole rows."""
    __slots__ = ("c", "pre", "r", "sheet")

    def __init__(self, m, host):
        self.pre, self.sheet = m.group("sheet") or "", R._sheet_of(m) or host or ""
        self.c, self.r = [], []                       # [[$ or "", number], ...]: one for a cell, two for a range, none for whole rows (columns)
        if m.group("cols"):
            self.c = [["$" * ("$" in x), R._number(x)] for x in m.group("cols").split(":")]
        elif m.group("w1"):
            self.r = [[m.group("b1"), int(m.group("w1"))], [m.group("b2"), int(m.group("w2"))]]
        else:
            for c, a, r in (("c1", "a1", "r1"), ("c2", "a2", "r2")):
                if m.group(r):
                    self.c.append(["$" * m.group(c).startswith("$"), R._number(m.group(c))])
                    self.r.append([m.group(a), int(m.group(r))])

    def ends(self, axis: str) -> list:
        return self.c if axis == "col" else self.r

    def copy(self) -> Ref:
        new = object.__new__(Ref)
        new.pre, new.sheet, new.c, new.r = self.pre, self.sheet, [list(x) for x in self.c], [list(x) for x in self.r]
        return new

    def __str__(self) -> str:
        n = max(len(self.c), len(self.r))
        return self.pre + ":".join((f"{self.c[k][0]}{R.name_of('col', self.c[k][1])}" if self.c else "") + (f"{self.r[k][0]}{self.r[k][1]}" if self.r else "") for k in range(n))


def pieces(text: str, host) -> list:
    """The formula as texts and Refs, in order."""
    out, at = [], 0
    for m in R._REFS.finditer(text):
        if m.group("skip"):
            continue
        ref = Ref(m, host)
        if any(c > R.LAST["col"] for _, c in ref.c) or any(r > R.LAST["row"] for _, r in ref.r):
            continue
        out += [text[at:m.start()], ref]
        at = m.end()
    return [*out, text[at:]]


def text_of(ps) -> str:
    return "".join(map(str, ps))


_TOKENS = re.compile(r'("(?:[^"]|"")*"|\[[^\[\]]*\]|(?<![\w.$])\d+(?:\.\d+)?(?![\w.]))')


# A name with a number in it, growth_2027: a workbook that names its inputs has one for each year. Not a function (LOG10) and not a cell.
_NAME = re.compile(r"(?<![\w.\\$!])[^\W\d][\w.]*\d[\w.]*(?![\w.(!])")


def _fixed(s: str) -> str:
    return "#".join(_NAME.sub(lambda m: re.sub(r"\d+", "0", m[0]), x) for x in _TOKENS.split(s)[::2])


def _pair_of_names(was: str, now: str) -> list:
    """[(where it stands, the name before, the name now)] of names in two texts built the same way that aren't the same name."""
    x, y = (list(_NAME.finditer(re.sub(r'"[^"]*"', lambda m: '"' + " " * (len(m[0]) - 2) + '"', t))) for t in (was, now))
    return [(b.span(), a[0], b[0]) for a, b in zip(x, y) if a[0].casefold() != b[0].casefold()] if len(x) == len(y) else []


def paired(p: list | None, s: list) -> bool:
    """Two formulas are built the same way: only places, numbers and texts in quotes may differ."""
    return p is not None and len(p) == len(s) and all(
        isinstance(a, Ref) and isinstance(b, Ref) and a.sheet.casefold() == b.sheet.casefold() and (len(a.c), len(a.r)) == (len(b.c), len(b.r))
        if isinstance(a, Ref) or isinstance(b, Ref) else _fixed(a) == _fixed(b) for a, b in zip(p, s))


# ------------------------------------------------------------------------------------------------ timelines
@dataclass
class Col:
    """One period: where it stands, what its heading reads, and the month (or number) it ends with on this timeline."""
    pos: int
    at: P.When
    end: int
    cell: object = None                               # its heading, a graph.Cell; None for one that was added

    @property
    def key(self):
        return self.at.kind, self.at.span


@dataclass
class Line:
    """The periods of one block of a sheet. axis "col": they go across, and `lines` are rows; "row": down, and `lines` are columns."""
    ws: object
    axis: str
    heads: list                                       # the rows (columns) with its headings, the main one first
    cols: list
    offs: range = range(1)                            # the columns of one period, counted from its heading: 0, 0..1 or -1..0
    lines: list = field(default_factory=list)         # the rows (columns) that belong to it
    kinds: dict = field(default_factory=dict)         # row -> "tied", "last", "loose"
    steps: dict = field(default_factory=dict)
    plan: dict = field(default_factory=dict)          # unit -> the Col that comes next
    here: bool = False                                # the new period is written into free cells, nothing moves
    yearless: bool = False
    running: list = field(default_factory=list)       # quarters and years so far (2027 after its second quarter): results beside the timeline, until they are full
    twins: int = 1                                    # how many columns in a row have the same period: 2026 Actual, 2026 Budget
    beside: set = field(default_factory=set)          # the rows over the headings (columns before them) that hold a figure for each period: No 1, 2, 3
    so_far: dict = field(default_factory=dict)        # column behind the last period -> how many months it will add up when it is full: 2027 to date
    front: bool = False                               # the total of a year stands before its months: FY26, Jan-26, Feb-26
    mixed: str = ""                                   # why it isn't clear which column comes after which

    @property
    def title(self) -> str:
        return self.ws.title

    @property
    def kind(self) -> str:
        return self.cols[0].at.kind

    @property
    def end(self) -> int:
        return max(c.end for c in self.cols)

    @property
    def last(self) -> Col:
        return max(self.cols, key=lambda c: c.pos)

    def of(self, key) -> list:
        return [c for c in self.cols if c.key == key]

    def hit(self, pos: int):
        """(the period a column belongs to, how far from its heading), or None."""
        return next(((c, pos - c.pos) for c in self.cols if pos - c.pos in self.offs), None)

    def find(self, key, end: int) -> Col | None:
        return next((c for c in self.cols if c.key == key and c.end == end), None)

    def on(self, pos: int, d: int = 1) -> int | None:
        """The same column d periods on."""
        got = self.hit(pos)
        if got is None:
            return None
        same = self.of(got[0].key)
        k = same.index(got[0]) + d
        return same[k].pos + got[1] if 0 <= k < len(same) else None

    def is_last(self, pos: int) -> bool:
        """The column belongs to the last period of its kind, and one more of that kind comes."""
        got = self.hit(pos)
        return got is not None and got[0].key in self.plan and got[0] is self.of(got[0].key)[-1]

    def at_end(self, pos: int) -> bool:
        return pos in (self.last.pos, self.last.pos + self.offs[-1])

    @property
    def fine(self) -> tuple:
        """The kind of its shortest periods: the months among months, quarters and years."""
        return min((c.key for c in self.cols), key=lambda k: k[1])

    def between(self, a: int, z: int) -> list:
        return [c for c in self.cols if a <= c.pos <= z]

    def cell(self, line: int, pos: int):
        return self.ws._cells.get((line, pos) if self.axis == "col" else (pos, line))

    def make(self, line: int, pos: int):
        return self.ws.cell(line, pos) if self.axis == "col" else self.ws.cell(pos, line)

    def where(self, line: int, pos: int) -> str:
        return f"{R.name_of('col', pos)}{line}" if self.axis == "col" else f"{R.name_of('col', line)}{pos}"

    def moved(self, axis: str, at: int, n: int) -> None:
        """n columns (rows) went in before `at` on this sheet."""
        def to(k):
            return k + n if k >= at else k
        if axis == self.axis:
            for c in [*self.cols, *self.running]:
                c.pos = to(c.pos)
            self.so_far = {to(k): v for k, v in self.so_far.items()}
        else:
            self.heads, self.lines, self.kinds = [to(k) for k in self.heads], [to(k) for k in self.lines], {to(k): v for k, v in self.kinds.items()}
            self.beside = {to(k) for k in self.beside}

    def shown(self, col: Col) -> str:
        c = self.cell(self.heads[0], col.pos)
        v = getattr(c, "value", None)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return _seen(c)
        text = _shown(col, v)
        return f"{text} {col.at.year}" if col.at.kind == "cal" and col.at.year and not re.search(r"\d\d", text) else text      # Q1 under a year of its own


_WORDS_IN_FORMAT = re.compile(r'"([^"]*)"|\\(.)|[0#?.,]+')


def _seen(cell) -> str:
    """A number as the cell shows it with the words of its format: 2026 in 0"E" is 2026E."""
    v, fmt = getattr(cell, "value", None), str(getattr(cell, "number_format", "") or "").partition(";")[0]
    text = f"{v:g}" if isinstance(v, float) else str(v)
    parts = list(_WORDS_IN_FORMAT.finditer(fmt))
    spot = next((k for k, m in enumerate(parts) if m[0][0] not in '"\\'), None)
    if spot is None or not any(m[1] or m[2] for m in parts):
        return text
    return "".join(text if k == spot else m[1] or m[2] or "" for k, m in enumerate(parts)).strip()


def _marks(ln: Line, col: Col) -> str:
    """The heading of a period with what stands right over and under it: 2025, Actual."""
    first, out = min(ln.heads), []
    for line in sorted(k for k in ln.kinds if k <= first + 1):
        c = ln.cell(line, col.pos)
        v = getattr(c, "value", None)
        if type(c).__name__ == "MergedCell":
            m = next((m for m in ln.ws.merged_cells.ranges if c.coordinate in m), None)
            v = ln.ws._cells[m.min_row, m.min_col].value if m else None
        if isinstance(v, str) and not v.startswith("="):
            out.append(v)
        elif line in ln.heads and isinstance(v, (int, float)) and not isinstance(v, bool):
            out.append(_seen(c))
    return " ".join(out)


def _shown(col: Col, v=None) -> str:
    """A period in words, for a sentence."""
    if isinstance(v, str) and not v.startswith("="):
        return v.strip()
    w = col.at
    if w.kind == "day":
        return _dt.date.fromordinal(w.end).isoformat()
    if w.kind != "cal":
        return str(v) if v is not None and not R._is_formula(v) else f"period {w.end}"
    y = str(w.year) if w.year else ""
    return {12: y, 6: f"H{2 - w.month // 7 % 2 if w.month < 7 else 2} {y}", 3: f"Q{(w.month + 2) // 3} {y}"}.get(w.span) or f"{_dt.date(2000, w.month, 1):%b} {y}".strip()


def _raw(v):
    """The formula or the value of a cell, an array formula as its text."""
    return getattr(v, "text", v)


def _across(b: Book, sh: str, axis: str) -> dict:
    """{row: {column: Cell}} of a sheet, or the same with rows and columns changed over; a merged heading only where it is written."""
    out: dict = {}
    for r, xs in b.by_sheet.get(sh, {}).items():
        for c, x in xs.items():
            if (x.r, x.c) == (r, c):
                out.setdefault(r if axis == "col" else c, {})[c if axis == "col" else r] = x
    return out


def _year_over(rows: dict, line: int, pos: int) -> int:
    """The year that stands over a heading without one: the nearest to its left in the rows above."""
    for up in range(line - 1, max(0, line - 4), -1):
        for c in sorted((c for c in rows.get(up, {}) if c <= pos), reverse=True):
            w = P.read(rows[up][c].v)
            if w and w.span == 12 and w.kind == "cal":
                return w.year
    return 0


def _by_month(items: list) -> list:
    """Dates a month apart beside the totals of years are months, and not days that go on by 31: FY26 | 1 Oct 2026 | 1 Nov 2026 | FY27."""
    days = [_dt.date.fromordinal(w.end) for _, w, _ in items if w.kind == "day"]
    months = [d.year * 12 + d.month for d in days]
    if len(days) < 2 or any(z - a != 1 for a, z in zip(months, months[1:])) or len({d.day for d in days}) > 1 and any((d + _dt.timedelta(1)).day > 1 for d in days):
        return items
    return [(pos, P.When("cal", 1, d.year * 12 + d.month) if w.kind == "day" else w, x) for pos, w, x in items for d in [_dt.date.fromordinal(w.end) if w.kind == "day" else None]]


def _dated(items: list) -> None:
    """Gives the headings without a year beside others that have one the year that fits: Jan ... Dec, FY 2026, or Oct 2027, Nov 2027, Q4 so far. items is changed."""
    bare = [k for k, (_, w, _) in enumerate(items) if w.kind == "cal" and w.end <= 12]
    if not bare or len(bare) == len(items) or any(w.kind != "cal" for _, w, _ in items):
        return
    first = min(k for k in range(len(items)) if k not in bare)
    for k in [*range(first - 1, -1, -1), *range(first + 1, len(items))]:
        if k not in bare:
            continue
        pos, w, x = items[k]
        near = items[k + 1 if k < first else k - 1][1].end
        end = near - (near - w.end) % 12 if k < first else near + (w.end - near) % 12            # the nearest before the one after it, or after the one before it
        items[k] = (pos, w._replace(end=end), x)


def _alternating(items: list) -> tuple[int, str]:
    """(how many columns in a row share each period, or 1; why that can't be told). 2025 Actual, 2025 Budget, 2026 Actual, 2026 Budget share it by twos."""
    groups: list = []
    for pos, w, _ in items:
        if groups and groups[-1][0] == w and pos == groups[-1][1][-1] + 1:
            groups[-1][1].append(pos)
        else:
            groups.append((w, [pos]))
    sizes = [len(ps) for _, ps in groups]
    if len(groups) < 2 or sum(s > 1 for s in sizes) < 2:
        return 1, ""
    if len(set(sizes)) == 1 and all(b[1][0] == a[1][-1] + 1 for a, b in zip(groups, groups[1:])) and all(b[0].end > a[0].end for a, b in zip(groups, groups[1:])):
        return sizes[0], ""
    again = next(w for (w, _), s in zip(groups, sizes) if s > 1)
    return 1, f"{_shown(Col(0, again, again.end))} stands over more than one column, and other periods over another number of them"


def _runs(items: list) -> list:
    """[(position, When, Cell)] cut where a period of the same kind doesn't come after the one before it."""
    out, last = [[]], {}
    for pos, w, x in items:
        key = w.kind, w.span
        if out[-1] and (w.kind != out[-1][-1][1].kind or w.end <= last.get(key, -1)):
            out.append([])
            last = {}
        out[-1].append((pos, w, x))
        last[key] = w.end
    return [r for r in out if len(r) >= 2]


def timelines(b: Book) -> list[Line]:
    """Every row or column of period headings in the workbook, those of one block of a sheet as one."""
    out: list[Line] = []
    for sh in b.sheets:
        for axis, groups in (("col", list(b.head_rows.get(sh, {}).items())), ("row", [(c, hs) for (_, c), hs in b.head_cols.get(sh, {}).items()])):
            rows = _across(b, sh, axis) if groups else {}
            for line, hs in groups:
                items, bare = [], False
                for pos, h in sorted(hs.items()):
                    x = h.cell
                    if x is None or (x.r, x.c) != ((line, pos) if axis == "col" else (pos, line)):
                        continue
                    w = P.when(h.period, h.text, not isinstance(x.v, (str, int, float)))
                    if w is not None and w.kind == "cal" and w.end <= 12:
                        w = w._replace(end=w.end + 12 * _year_over(rows, line, pos))
                    if w is not None:
                        items.append((pos, w, x))
                items = _with_totals(rows, axis, line, _by_month(items))
                small, without = min((w.span for _, w, _ in items), default=0), {pos for pos, w, _ in items if w.kind == "cal" and w.end <= 12}
                bare = any(pos in without and w.span == small for pos, w, _ in items)
                _dated(items)
                if items and len(without) == len(items):           # Jan ... Dec, Jan ...: the year goes up where the months start again
                    year, seen, new = 0, 0, []
                    for pos, w, x in items:
                        year += w.end <= seen
                        seen = w.end
                        new.append((pos, w._replace(end=w.end + 12 * year), x))
                    items = new
                twins, mixed = _alternating(items)
                for run in _runs(items[::twins]):
                    cols = [Col(pos, w, w.end, x) for pos, w, x in run]
                    front = _in_front(rows, axis, line, cols)
                    _aligned(cols, front)
                    _join(out, Line(b.wb[sh], axis, [line], cols, yearless=bare, twins=twins, mixed=mixed, front=front))
    out = [ln for ln in out if not any(_stands_over(ln, x) for x in out)]
    for ln in out + _linked(b, out):
        if ln not in out:
            out.append(ln)
        _so_far(ln)
        ln.steps = _steps(ln)
        ln.offs = range(ln.twins) if ln.twins > 1 else _block(b, ln)
    return out


def _with_totals(rows: dict, axis: str, line: int, items: list) -> list:
    """The headings and the longer periods among them that carry no year or another unit: H1 26 behind Q1 and Q2, FY between the quarters of two years."""
    small = min((w.span for _, w, _ in items if w.kind == "cal"), default=12)
    if small >= 12 or len(items) < 2:
        return items
    have, out = {pos: w for pos, w, _ in items}, list(items)
    for pos, x in sorted(rows.get(line, {}).items()):
        before = [q for q in have if q < pos and have[q].kind == "cal" and have[q].span == small]
        if pos in have or not before or not isinstance(x.v, str) or not x.v.strip():
            continue
        w = P.read(x.v) or _year_named(x.v)
        if w is None and max(have) > pos:             # what it adds up says what it is, when a later period shows that it is closed
            over = set()
            for y in (xs[pos] for k, xs in rows.items() if k > line and pos in xs and xs[pos].f):
                n = y.refs[0] if len(y.refs) == 1 and y.f.upper().startswith("=SUM(") and y.refs[0][0] == "r" and y.refs[0][7] else None
                lo, hi = (n[3], n[5]) if n and axis == "col" else (n[2], n[4]) if n else (0, 0)
                over |= {(lo, hi)} if n else set()         # =E3, the cash at the end, says nothing of what the column adds up
            lo, hi = over.pop() if len(over) == 1 else (0, 0)
            n = len([q for q in before if lo <= q <= hi])
            if lo and hi == max(before) and n * small in (3, 6, 12) and n > 1:
                w = P.When("cal", n * small, have[hi].end)
        elif w is not None and w.kind == "cal" and w.end <= 12 and have[before[-1]].end > 12:
            w = w._replace(end=w.end + 12 * have[before[-1]].year)
        if w is not None and w.kind == "cal" and w.span > small:
            out.append((pos, w, x))
    return sorted(out, key=lambda i: i[0])


_YEAR_WORDS = frozenset(W.norm("gj wj geschäftsjahr wirtschaftsjahr jahr summe gesamt gesamtjahr total full year année annee exercice ejercicio año ano anno esercizio totale "
                               "السنة المالية سنة عام إجمالي الإجمالي مجموع المجموع").split())


def _year_named(text) -> P.When | None:
    """GJ 2027, Total 2026, Summe 2026: a year with the words that stand before a total. `words.period` reads FY27 and 2027 only."""
    m = re.fullmatch(r"\s*([^\d]+?)[\s.:]*((?:19|20)\d\d)\s*", str(text))
    ws = W.norm(m[1]).split() if m else []
    return P.When("cal", 12, int(m[2]) * 12 + 12) if ws and set(ws) <= _YEAR_WORDS else None


def _in_front(rows: dict, axis: str, line: int, cols: list) -> bool:
    """Whether the totals stand before what they add up: =SUM(C2:D2) under FY26 in column B. Typed totals do where the months behind them lie in their year."""
    if cols[0].at.kind != "cal":
        return False
    small, seen = min(c.at.span for c in cols), []
    for k, c in enumerate(cols):
        if c.at.span == small:
            continue
        for xs in (rows[r] for r in rows if r > line and c.pos in rows[r]):
            n = xs[c.pos].refs[0] if xs[c.pos].f and len(xs[c.pos].refs) == 1 and xs[c.pos].f.upper().startswith("=SUM(") and xs[c.pos].refs[0][0] == "r" else None
            if n is not None:
                seen.append((n[3] if axis == "col" else n[2]) == c.pos + 1)
    if seen:
        return all(seen)
    for k, c in enumerate(cols[:-1] if cols[-1].at.span == small else []):
        def inside(x, c=c):
            return x.at.span < c.at.span and c.at.end - c.at.span < x.at.end <= c.at.end
        if c.at.span > small and inside(cols[k + 1]) and not (k and inside(cols[k - 1])):
            return True
    return False


def _stands_over(ln: Line, x: Line) -> bool:
    """A year written once over its quarters is a heading of theirs and no timeline of its own."""
    if ln is x or ln.ws is not x.ws or ln.axis != x.axis or len(x.cols) <= len(ln.cols) or not 0 < min(x.heads) - max(ln.heads) <= 3 or ln.kind != "cal" or x.kind != "cal":
        return False
    return all(any(c.pos == f.pos and f.at.span < c.at.span and c.at.end - c.at.span < f.at.end <= c.at.end for f in x.cols) for c in ln.cols)


def _so_far(ln: Line) -> None:
    """A quarter or a year at the end that isn't full yet, FY 2027 behind Q1 and Q2 2027, is a result over what is there, not the last period."""
    if ln.kind != "cal":
        return
    small = min(c.at.span for c in ln.cols)
    fine = [c for c in ln.cols if c.at.span == small]
    end = max(c.end for c in fine)
    ln.running = [c for c in ln.cols if c.at.span > small and c.end > end and c.end - c.at.span < end and (c.pos > fine[-1].pos or ln.front)]
    if ln.running and len(ln.cols) - len(ln.running) >= 2:
        ln.cols = [c for c in ln.cols if c not in ln.running]
    else:
        ln.running = []


def _linked(b: Book, lines: list) -> list:
    """Rows (columns) whose cells each read one heading of a timeline, one after the other, over figures of their own: the years over the cash flows to the owners."""
    heads = {}
    for ln in lines:
        for h in ln.heads:
            for c in ln.cols:
                heads[(ln.title, h, c.pos) if ln.axis == "col" else (ln.title, c.pos, h)] = c
    out = []
    for sh in b.sheets if heads else ():
        for axis in ("col", "row"):
            own = [x for x in lines if x.title == sh and x.axis == axis]
            for line, xs in sorted(_across(b, sh, axis).items()):
                if any(line in x.heads for x in own):
                    continue
                run: list = []
                for pos, x in [*sorted(xs.items()), (None, None)]:
                    n = x.link if x is not None else None
                    c = heads.get(tuple(n[1:4])) if n is not None else None
                    if c is not None and (not run or pos == run[-1].pos + 1 and c.at.span == run[-1].at.span and c.end > run[-1].end):
                        run.append(Col(pos, c.at, c.end, x))
                        continue
                    if len(run) >= 3:
                        out.append(Line(b.wb[sh], axis, [line], run))
                    run = [Col(pos, c.at, c.end, x)] if c is not None else []
    return out


def _aligned(cols: list, front: bool = False) -> None:
    """A business year that ends in June: FY26 behind the months to June 2026 ends with them. A full one proves it, or two that stand behind the same month of their
    years; otherwise the year is the one that holds the months in front of it and none of those behind it: FY26, Apr-26, May-26, FY27 ends in March."""
    if cols[0].at.kind != "cal":
        return
    small = min(c.at.span for c in cols)
    for span in {c.at.span for c in cols} - {small}:
        full, pairs, most, least = set(), [], 0, -11
        for k, c in enumerate(cols):
            if c.at.span != span:
                continue
            own, rest = [], next((x for x in cols[k + 1:] if x.at.span == small), None)
            for x in cols[k + 1:] if front else reversed(cols[:k]):
                if x.at.span >= span:
                    break
                own += [x] if x.at.span == small else []
            own = own[::-1] if front else own
            if rest is not None and not front:
                most = min(most, rest.end - small - c.end)
            if own:
                pairs.append(own[0].end - c.end)
                most, least = min(most, own[-1].end - small - c.end + span), max(least, own[0].end - c.end)
                if len(own) * small >= span and own[0].end - own[-1].end + small == span:
                    full.add(own[0].end - c.end)
        by = full.pop() if len(full) == 1 else 0 if full else pairs[0] if len(pairs) > 1 and len(set(pairs)) == 1 else most if least <= most else 0
        if 0 < -by < 12:
            for c in cols:
                c.end += by if c.at.span == span else 0


def _join(out: list, new: Line) -> None:
    """The same headings again further down the sheet belong to the same timeline."""
    for k, ln in enumerate(out):
        if ln.ws is new.ws and ln.axis == new.axis and ln.last.pos == new.last.pos:
            a, z = {c.pos: c.end for c in ln.cols}, {c.pos: c.end for c in new.cols}
            if len(a.keys() & z.keys()) >= 2 and all(a[p] == z[p] for p in a.keys() & z.keys()):
                big, small = (ln, new) if len(a) >= len(z) else (new, ln)
                big.heads += small.heads
                out[k] = big
                return
    out.append(new)


def _steps(ln: Line) -> dict:
    """{unit: how far apart its periods are}, 0 where they aren't evenly spaced."""
    out = {}
    for key in {c.key for c in ln.cols}:
        at = [c.end for c in ln.of(key)]
        gaps = {y - x for x, y in zip(at, at[1:])}
        out[key] = (gaps.pop() if len(gaps) == 1 else 0) if gaps else key[1]
    return out


def _block(b: Book, ln: Line) -> range:
    """The columns that one period takes: its own, or with a second one (the share of sales, a narrow empty one) before or after it."""
    at = sorted(c.pos for c in ln.cols)
    w = at[1] - at[0]
    if w == 1 or w > 6 or len(at) < 2 or any(y - x != w for x, y in zip(at, at[1:])):
        return range(1)
    rows = _across(b, ln.title, ln.axis)
    head = rows.get(ln.heads[0], {})

    def filled(pos):
        return {r for r, xs in rows.items() if r > ln.heads[0] and pos in xs}
    after, before = [filled(p) for p in range(at[-1] + 1, at[-1] + w)], [filled(p) for p in range(at[-2] + 1, at[-1])]
    if any(after) and all(_of_it(ln, head, c, p) for c in ln.cols for p in range(c.pos + 1, c.pos + w)):
        return range(w)                               # May-27 | May-27 so far
    if any(before) and any(after) and not any(p in head for p in range(at[-1] + 1, at[-1] + w)):
        return range(w)
    return range(1 - w, 1)


def _of_it(ln: Line, head: dict, col: Col, pos: int) -> bool:
    """The heading beside a period is its own with something more: May-27 cumulative."""
    x, own = head.get(pos), ln.shown(col).casefold()
    return x is not None and isinstance(x.v, str) and len(own) < len(x.v.strip()) and x.v.strip().casefold().startswith(own)


# ------------------------------------------------------------------------------------------------ which rows belong to it
def _own(b: Book, ln: Line) -> None:
    """The rows that go on with the periods, and how: "tied" (a figure for each), "last" (only the last one has it), "loose" (results that stand there)."""
    rows, spots = _across(b, ln.title, ln.axis), [c.pos for c in ln.cols]
    first, order = min(ln.heads), sorted(_across(b, ln.title, ln.axis))
    ln.lines, ln.kinds = [], {}

    def at(line):
        return {p: x for p, x in rows.get(line, {}).items() if p in spots}
    up = first - 1
    while up in rows and at(up):                      # the year over the quarters, Actual and Plan
        if any(x.f and not is_error(x.v) and x.num for x in at(up).values()):
            if len(at(up)) < len(spots):
                break
            ln.beside.add(up)                         # No 1, 2, 3 before the dates of a loan
        ln.lines.insert(0, up)
        up -= 1
    foreign = False
    blocks: list = []
    for line in (k for k in order if k >= first):
        if not blocks or line != blocks[-1][-1] + 1:
            blocks.append([])
        blocks[-1].append(line)
    near = {h + d for h in ln.heads for d in (-2, -1, 0, 1, 2)}
    other = {r for r, hs in b.head_rows.get(ln.title, {}).items()} if ln.axis == "col" else set()
    ln.beside &= set(ln.lines)
    for block in blocks:
        foreign = foreign and not set(block) & set(ln.heads)
        grid = _grid(rows, block, ln)
        for line in block:
            if line in ln.heads:
                foreign = False
            xs = at(line)
            texts = [x.v for x in xs.values() if isinstance(x.v, str) and not x.f]
            if line not in near and len(texts) >= 2 and len(texts) == len(xs) and len(set(texts)) == len(texts) and not any(P.read(t) for t in texts):
                foreign = True                        # the headings of another table
            elif line in other and line not in ln.heads and line not in near and any(P.read(x.v) for x in xs.values()):
                foreign = True
            elif foreign and any(_reads_own(b, x, ln) for x in xs.values() if x.f):
                foreign = False
            if not foreign and line not in grid and xs:
                ln.lines.append(line)
    for line in ln.lines:
        ln.kinds[line] = "tied" if line in ln.heads or line < first else _kind(b, ln, at(line), spots)
    for line, kind in ln.kinds.items():               # a row for each year of purchase: that of the last year has one figure, and it goes on like the others
        if kind in ("last", "loose") and ln.kinds.get(line - 1) == "tied" and _steps_down(b, ln, at(line - 1), at(line), spots):
            ln.kinds[line] = "tied"
    ln.so_far = _to_date(ln, rows)


def _to_date(ln: Line, rows: dict) -> dict:
    """{column behind the last period: months it has when it is full} of the totals over the year, or the quarter, so far: =SUM(G4:H4) under "2027 to date",
    where G is the first quarter of 2027 and H the last there is."""
    out = {c.pos: c.at.span for c in ln.running}
    if ln.kind != "cal" or len(ln.cols) < 2:
        return out
    small = min(c.at.span for c in ln.cols)
    fine, longer = [c for c in ln.cols if c.at.span == small], sorted({c.at.span for c in ln.cols} - {small})
    if fine[-1] is not ln.last:
        return out
    seen: dict = {}
    for line, kind in ln.kinds.items():
        for p, x in rows.get(line, {}).items() if line not in ln.heads and kind != "last" else ():
            if p > ln.last.pos + ln.offs[-1] and p not in out and x.tree is not None:
                t = x.tree
                n = t[2][0] if t[0] == "f" and t[1] == "SUM" and len(t[2]) == 1 else None
                if n is not None and n[0] == "r" and n[1] == ln.title:
                    a, z = (n[3], n[5]) if ln.axis == "col" else (n[2], n[4])
                    first = ln.hit(a)
                    if first and ln.hit(z) and ln.hit(z)[0] is ln.last and first[0] in fine:
                        seen.setdefault(p, set()).add((first[0].end, ln.end - first[0].end + small))
    for p, got in seen.items():
        end, had = next(iter(got))
        begins = [s for s in (longer or (3, 12)) if s >= had and (end - small) % s == 0]
        if len(got) != 1 or not begins:
            continue
        head = next((w for h in ln.heads for c in [ln.cell(h, p)] if c is not None for w in P.named_in(str(c.value)) if w.kind == "cal" and w.span in (3, 6, 12)), None)
        if head is not None and head.span in begins:
            out[p] = head.span
        elif longer and (p == ln.last.pos + ln.offs[-1] + 1 and any(_same_sum(ln, rows, line, c) for c in ln.cols if c.at.span == begins[0] for line in ln.kinds)):
            out[p] = begins[0]                        # the closed ones of its kind are sums over their own periods, too
    return out


def _same_sum(ln: Line, rows: dict, line: int, col: Col) -> bool:
    """A closed quarter or year that adds up its own months: =SUM(B4:D4) under Q3 2027."""
    x = rows.get(line, {}).get(col.pos)
    t = x.tree if x is not None else None
    n = t[2][0] if t is not None and t[0] == "f" and t[1] == "SUM" and len(t[2]) == 1 else None
    if n is None or n[0] != "r" or n[1] != ln.title:
        return False
    a, z = (ln.hit(k) for k in ((n[3], n[5]) if ln.axis == "col" else (n[2], n[4])))
    return bool(a and z and z[0].end == col.end and a[0].end - a[0].at.span == col.end - col.at.span)


def _steps_down(b: Book, ln: Line, above: dict, xs: dict, spots: list) -> bool:
    """The only figure of a row stands in the last period and is built like the row above it, each from a period of its own: =$E$2/4 under =$D$2/4."""
    last = spots[-1] if spots else 0
    if list(xs) != [last] or last not in above or not xs[last].f or not above[last].f:
        return False
    a, z = pieces(above[last].f, ln.title), pieces(xs[last].f, ln.title)
    if not paired(a, z):
        return False
    moved = [(u.ends(ln.axis), v.ends(ln.axis)) for u, v in zip(a[1::2], z[1::2]) if u.ends(ln.axis) != v.ends(ln.axis)]
    return bool(moved) and all(len(v) == 1 and v[0][1] == last and u[0][1] == spots[-2] for u, v in moved)


def _reads_own(b, x, ln: Line) -> bool:
    return any(n[1] == ln.title and (n[2] if ln.axis == "col" else n[3]) in ln.lines for n in x.refs)


def _grid(rows: dict, block: list, ln: Line) -> set:
    """The rows of what-if grids under the periods: three or more with figures down their side and no word in them, and the figures over them."""
    out, run, first = set(), [], min(c.pos for c in ln.cols)

    def bare(k):
        return k not in ln.heads and not any(isinstance(x.v, str) and not x.f for x in rows[k].values())
    for k in [*block, None]:
        p, x = min(rows[k].items(), key=lambda i: i[0]) if k is not None else (0, None)
        if k is not None and bare(k) and p < ln.last.pos and p != first and x.num and not P.read(x.v) and len(rows[k]) >= 3:
            run.append(k)
            continue
        if len(run) >= 3:
            over = run[0] - 1                             # the figures over it, with or without a word in the corner
            if over in block and over not in ln.heads and set(rows[over]) >= set(rows[run[0]]) - {min(rows[run[0]])} and sum(1 for x in rows[over].values() if isinstance(x.v, str) and not x.f) <= 1:
                out.add(over)
            out |= set(run)
        run = []
    return out


def _kind(b: Book, ln: Line, xs: dict, spots: list) -> str:
    full = [p for p in spots if p in xs]
    if not full:
        return "tied" if xs else ""
    last = xs.get(ln.last.pos)
    zero = [p for p in full if not xs[p].f and xs[p].v == 0]
    if len(ln.cols) >= 3 and last is not None and full[-1] == ln.last.pos:
        if len(full) == 1 or last.f and len(zero) == len(full) - 1:
            return "last"
        if last.num and last.v and len(zero) >= 2 and (not last.f and len(zero) == len(full) - 1 or last.f and set(full[1:-1]) == set(zero)):
            return "last"                             # 0, 0, 0, 1 for the year of the sale; -500, 0, 0 and then the money from it
    if len(full) * 2 > len(spots) or len(ln.cols) == 2 and len(full) > 1:
        return "tied"
    if len(ln.cols) == 2 and last is not None and last.f:                              # growth, which the first of two years can't have
        reads = {ends[0][1] for r in pieces(last.f, ln.title)[1::2] if r.sheet.casefold() == ln.title.casefold() for ends in [r.ends(ln.axis)] if len(ends) == 1 and not ends[0][0]}
        if set(spots) <= reads:
            return "tied"
    fs = [(p, pieces(xs[p].f, ln.title)) for p in full if xs[p].f]
    alike = any(paired(a, z) and text_of(a) != text_of(z) or text_of(a) == text_of(z) for (_, a), (_, z) in zip(fs, fs[1:]))
    typed = sum(1 for p in full if not xs[p].f and xs[p].num)
    return "tied" if alike or typed >= 2 else "loose"


# ------------------------------------------------------------------------------------------------ choosing the timeline and the periods to add
def _heavy(b: Book, ln: Line) -> int:
    spots = {c.pos for c in ln.cols}
    k = 1 if ln.axis == "col" else 0
    return sum((10 if x.f else 1) for (sh, r, c), x in b.cells.items() if sh == ln.title and (r, c)[k] in spots and (r, c)[1 - k] in ln.kinds and x.num)


def _says(ln: Line) -> str:
    cols = sorted(ln.cols, key=lambda c: c.pos)
    return f"{ln.title} goes from {ln.shown(cols[0])} to {ln.shown(cols[-1])}"


def _gap(ln: Line) -> str:
    """The first place where the periods jump, in words."""
    for key in ln.steps:
        at = ln.of(key)
        gaps = [y.end - x.end for x, y in zip(at, at[1:])]
        if len(set(gaps)) > 1:
            k = next((k for k, g in enumerate(gaps) if g != min(gaps)), 0)
            return f"{ln.shown(at[k])} is followed by {ln.shown(at[k + 1])}"
    return ""


def _in_days(b: Book) -> dict:
    """{(sheet, axis, line): "M!B1 to N1 go on by 7 days each"} of the dates that step by less than a month."""
    out = {}
    for sh in b.sheets:
        for axis in ("col", "row"):
            for line, xs in _across(b, sh, axis).items():
                at = [(p, d) for p, x in sorted(xs.items()) for d in [_day_of(x)] if d]
                steps = {y - x for (_, x), (_, y) in zip(at, at[1:])}
                if len(at) >= 4 and len(steps) == 1 and 0 < (n := steps.pop()) < 28 and n == int(n):
                    a, z = (xs[p] for p in (at[0][0], at[-1][0]))
                    out[sh, axis, line] = f"{sh}!{R.name_of('col', a.c)}{a.r} to {R.name_of('col', z.c)}{z.r} go on by {int(n)} day{'' if n == 1 else 's'} each"
    return out


def _day_of(x) -> float:
    """The serial number of a date, typed or worked out; 0 for what is none."""
    v = x.v
    if isinstance(v, (_dt.datetime, _dt.date)):
        return (_dt.datetime(v.year, v.month, v.day) - _dt.datetime(1899, 12, 30)).days
    return float(v) if x.f and isinstance(v, (int, float)) and not isinstance(v, bool) and 36000 < v < 73000 and re.search(r"[A-Z]+\$?\d+\s*\+\s*\d+$|TODAY|DATE", str(x.f).upper()) else 0


def choose(b: Book, lines: list, sheet: str | None, to) -> tuple[list, list]:
    """(the timelines that go on together, the others)."""
    def days(says: str):
        raise Refused(f"{says}, and only months, quarters, half years and years can be rolled forward. Put in the new columns or rows with insert_columns or insert_rows, and fill them from the last one")
    short = _in_days(b)
    if not lines:
        for (sh, *_), says in short.items():
            if not sheet or sh == sheet:
                days(says)
        raise Refused("no row or column of month, quarter or year headings was found that goes on from one to the next, so there is no timeline to roll forward")
    for ln in lines:
        _own(b, ln)
    pool = [ln for ln in lines if ln.title == sheet] if sheet else lines
    if not pool:
        raise Refused(f"{sheet} has no month, quarter or year headings that go on from one to the next. They are on {', '.join(sorted({ln.title for ln in lines}))}")
    want = P.read(to) if to not in (None, "") else None
    fits = [ln for ln in pool if want is None or want.kind == ln.kind and want.span >= min(c.at.span for c in ln.cols)] or pool
    main = max(fits, key=lambda ln: (_heavy(b, ln), len(ln.cols)))
    for k in main.lines:
        if (main.title, main.axis, k) in short:
            days(short[main.title, main.axis, k])
    if _heavy(b, main) == 0:
        raise Refused(f"there are no figures under the headings of {main.title}, so there is nothing to roll forward")
    if main.mixed:
        raise Refused(f"on {main.title} {main.mixed}, so it isn't clear what comes next. Put each of them in a block of its own, or the same ones in every period")
    if _gap(main):
        raise Refused(f"the periods on {main.title} have a gap: {_gap(main)}. Put in what is missing first")
    group = [ln for ln in lines if ln.kind == main.kind and ln.end == main.end and (not sheet or ln.title == sheet) and not _gap(ln)]
    if not sheet:
        group += _numbered(b, group)
    return group, [ln for ln in lines if ln not in group]


def _count(xs: dict, spots) -> int:
    """n where the cells at these places are formulas that show 1, 2 ... n, otherwise 0."""
    vs = [xs[p].v if p in xs and xs[p].f else None for p in spots]
    return len(vs) if len(vs) >= 3 and all(isinstance(v, (int, float)) and not isinstance(v, bool) and v == k for k, v in enumerate(vs, 1)) else 0


def _numbered(b: Book, group: list) -> list:
    """Sheets without headings that number the same periods by formula, 1 to n, as a row of the timeline does: a shadow of the forecast goes on with it."""
    counts = {}
    for ln in group:
        rows = _across(b, ln.title, ln.axis)
        same = [c for c in ln.of(ln.last.key)]
        for k in ln.lines:
            for i in range(len(same) - 2):
                if _count(rows.get(k, {}), [c.pos for c in same[i:]]):
                    counts.setdefault(len(same) - i, same[i:])
    out = []
    for sh in b.sheets if counts else ():
        if any(ln.title == sh for ln in group):
            continue
        for line, xs in sorted(_across(b, sh, "col").items()):
            at = sorted(p for p, x in xs.items() if isinstance(x.v, (int, float)) and not isinstance(x.v, bool))
            n = _count(xs, at)
            if n in counts and at[-1] - at[0] == n - 1:
                new = Line(b.wb[sh], "col", [line], [Col(p, c.at, c.end, xs[p]) for p, c in zip(at, counts[n], strict=True)])
                new.steps = _steps(new)
                _own(b, new)
                out.append(new)
                break
    return out


def _unit(group: list) -> int:
    """How far one step of this timeline goes: the finest period that stands at its end."""
    return min(s for ln in group for key, s in ln.steps.items() if ln.of(key)[-1].end + s > ln.end)


def _target(group: list, periods, to) -> int:
    ln, step = group[0], _unit(group)
    end = ln.end
    if to in (None, ""):
        n = 1 if periods is None else periods
        if n > MOST:
            raise Refused(f"{n} periods at once is more than the {MOST} one step adds")
        return end + n * step
    want = P.read(to)
    each = _WORDS.get(step, ("period", "periods"))[1] if ln.kind == "cal" else "periods"
    if want is not None and want.kind == "cal" and ln.kind == "day":
        want = want._replace(kind="day", end=_dt.date(want.year + want.month // 12, want.month % 12 + 1, 1).toordinal() - 1)
        goal = end + (want.end - end) // step * step
    elif want is None or want.kind != ln.kind:
        raise Refused(f"`to` is {str(to)[:40]!r}, and {_says(ln)}: give the last period to add as the headings write it")
    else:
        goal = want.end
        if want.kind == "cal":
            if want.end <= 12:                        # "Q3": the next one
                goal = end + (want.end - end - 1) % 12 + 1
            same = [c for x in group for c in x.cols if c.at.span == want.span]
            goal += same[-1].end - same[-1].at.end if same and want.end > 12 else 0
            if want.span < step:
                raise Refused(f"the periods of {ln.title} are {each}, so it can't be rolled forward to {to}. {_says(ln)}")
    if goal <= end:
        raise Refused(f"{to} is not after the last period: {_says(ln)}")
    if (goal - end) % step:
        raise Refused(f"{to} is not one of the {each} that come next: {_says(ln)}")
    if (goal - end) // step > MOST:
        raise Refused(f"{to} is {(goal - end) // step} periods away, more than the {MOST} one step adds")
    return goal


def _plan(b: Book, ln: Line, goal: int) -> None:
    """What this timeline gets when everything up to `goal` is there: the next month, and the quarter it closes."""
    ln.plan, ln.here = {}, False
    tops = [c for c in (*ln.cols, *ln.running) if c.at.span > ln.fine[1]] if ln.front and ln.kind == "cal" else []
    if tops and goal > max(c.end for c in tops):
        raise Refused(f"on {ln.title} each total stands before the periods it adds up, and the one after {ln.shown(max(tops, key=lambda c: c.end))} has no column yet. Put that in first with "
                      "insert_columns or insert_rows, and then roll forward")
    for key, step in ln.steps.items():
        old = ln.of(key)[-1]
        small = min(c.at.span for c in ln.cols)
        if key[1] > small and key[1] in ln.so_far.values() and ln.end % key[1]:
            continue                                  # the total of this quarter so far stands there already
        if step and old.end + step > ln.end and old.end + step <= goal:
            ln.plan[key] = Col(0, old.at._replace(end=old.at.end + step), old.end + step)
    heads = [getattr(ln.cell(ln.heads[0], c.pos), "value", None) for c in ln.cols]
    if ln.yearless and len(set(map(str, heads))) == len(heads) and any((c.at.end - 1) // 12 > (ln.of(k)[-1].at.end - 1) // 12 or P.text_on(str(ln.cell(ln.heads[0], ln.of(k)[-1].pos).value), ln.of(k)[-1].at, c.at, heads) in heads
                                                                       for k, c in ln.plan.items()):
        raise Refused(f"the headings on {ln.title} don't say which year they are in, so what comes after {ln.shown(ln.last)} can't be written. Put the year in them first")


# ------------------------------------------------------------------------------------------------ what reads the last period
_PLAIN_SUM = re.compile(r"=\+?(?:R|SUM\(R(?:[,;]R)*\))(?:\+(?:R|SUM\(R(?:[,;]R)*\)))*", re.I)


def _bare(text: str) -> str:
    return "".join("R" if isinstance(p, Ref) else re.sub(r"\s", "", p) for p in pieces(text, ""))


def _adds_up(ps: list, ln_of: dict):
    """(timeline, the last months of the periods it takes in, one after the other, the kinds of columns it reads) of a formula that only adds up figures of one
    row, each period once, up to the last there is: =E2+F2, the closed quarter and the month after it, or =SUM(B2:D2)+SUM(F2:G2). Otherwise None."""
    ln = next(iter(ln_of.values()), None)
    if ln is None or len(ln_of) != len(ps) // 2 or any(x is not ln for x in ln_of.values()) or ln.kind != "cal" or ln.fine not in ln.plan or len(ln.offs) > 1 or ln.twins > 1:
        return None
    if not _PLAIN_SUM.fullmatch("".join("R" if isinstance(p, Ref) else re.sub(r"\s", "", p) for p in ps)):
        return None
    small, o, got, kinds = ln.fine[1], "row" if ln.axis == "col" else "col", [], set()
    if len({e[1] for i in ln_of for e in ps[i].ends(o)}) != 1:
        return None
    for i in ln_of:
        along = ps[i].ends(ln.axis)
        cols = ln.between(along[0][1], along[-1][1])
        if len(cols) != along[-1][1] - along[0][1] + 1:
            return None
        kinds |= {c.key for c in cols}
        got += [m for c in cols for m in range(c.end - c.at.span + small, c.end + 1, small)]
    got.sort()
    return (ln, got, kinds) if got and got == list(range(got[0], ln.end + 1, small)) else None


def _holds(ln: Line, line: int) -> str:
    """What the totals of a row are: "sum" of their periods, as sales are, or "end", the figure of the last one, as cash is. "" where no formula shows it."""
    for c in ln.cols:
        ps = pieces(text, ln.title) if c.key != ln.fine and R._is_formula(text := _raw(getattr(ln.cell(line, c.pos), "value", None))) else []
        over = [ln.between(p.ends(ln.axis)[0][1], p.ends(ln.axis)[-1][1]) for p in ps[1::2] if p.ends(ln.axis) and p.sheet.casefold() == ln.title.casefold()]
        if not over or len(over) != len(ps) // 2 or not _PLAIN_SUM.fullmatch("".join("R" if isinstance(p, Ref) else re.sub(r"\s", "", p) for p in ps)):
            continue
        cols = [x for xs in over for x in xs]
        if len(cols) == 1 and cols[0].end == c.end and cols[0].at.span < c.at.span:
            return "end"
        if sum(x.at.span for x in cols) == c.at.span and max(x.end for x in cols) == c.end:
            return "sum"
    return ""


def _so_far_on(ps: list, ln_of: dict, texts: list, column: int | None):
    """(what its references do, what to ask) of a plain sum up to the last period that the one rule for ranges can't see whole: it reads a closed quarter and the
    months after it, or a total stands between its last month and the new one. None: that rule is enough."""
    got = _adds_up(ps, ln_of)
    if got is None:
        return None
    ln, ends, kinds = got
    small, i, off = ln.fine[1], max(ln_of), S.year_end(ln)
    fine, along = ln.of(ln.fine), ps[i].ends(ln.axis)
    line, n, new = ps[i].ends("row" if ln.axis == "col" else "col")[0][1], len(ends) * small, ln.end + small
    lone, whole = len(ln_of) == 1 and len(along) == 1, ends[0] == fine[0].end
    spots = [p for k in ln_of for e in [ps[k].ends(ln.axis)] for p in range(e[0][1], e[-1][1] + 1)]
    apart = len(kinds) > 1 or sorted(spots) != list(range(min(spots), max(spots) + 1)) or ln.last.key != ln.fine
    if not apart and len(ln_of) == 1 and len(along) == 2 and along[0][1] < along[1][1] or _names_it(texts, ln, fine[-1]):
        return None
    units = {u for t in texts for u in S.spans_named(t) if u > small} | {ln.so_far[column] for _ in (1,) if column in ln.so_far}
    begun = [u for u in (3, 6, 12) if u > small and (ends[0] - small - off) % u == 0]
    by_name = False
    for w in (w for t in texts for w in S.named(t) if w.kind == "cal" and w.span > small):
        by = next((c.end - c.at.end for c in (*ln.running, *ln.cols) if c.at.span == w.span), 0)
        end = w.end + by if w.end > 12 else w.end + by + 12 * -((w.end + by - ends[0]) // 12)            # "H2 so far": the one that holds its first month
        by_name |= end >= new and end - w.span < ends[0] and (ends[0] == end - w.span + small or whole)
    sure = by_name or any(u in units and (u in begun or whole) and n < u for u in (3, 6, 12))
    if lone:
        what, far, shown = _holds(ln, line), column in ln.so_far or any(S.SO_FAR.search(t) for t in texts), ln.shown(ln.hit(along[0][1])[0])
        sure = sure or far and len(along) == 2 and bool(begun)
        if not sure or not ln.is_last(along[0][1]) and ln.hit(along[0][1])[0] is not ln.of(next(iter(kinds)))[-1]:
            return None
        if not far and len(along) == 1 and (what == "end" or S.LATEST.search(" ".join(texts))):
            return None
        if what == "end" and len(along) == 1:
            return {i: "fresh"}, ""
        if what != "sum" and len(along) == 1 and (kinds != {ln.fine} or not far):
            return {}, f"reads {shown} alone, and it isn't clear whether the new period is added to it or takes its place: change it by hand if it should go on"
    act = {i: "end" if len(along) == 2 and along[1][1] == ln.last.pos and ln.last.key == ln.fine else "plus"}
    if sure:
        return act, ""
    if not apart:
        return None
    says, first, last = S.says(texts, len(ends), small, False), ln.shown(next((c for c in fine if c.end == ends[0]), fine[0])), ln.shown(fine[-1])
    if says or n in units or any(u == n for u in begun) and not whole:
        return {}, f"adds up {len(ends)} periods up to {last}" + (f", as {says!r} says" if says else "") + ", and a total stands among them, so it still does and doesn't take the new one in: change it by hand if it should"
    if whole:
        return act, f"added up everything up to {last} and takes the new period in: take that out again if it should end there" if kinds == {ln.fine} and n in begun else ""
    if begun:
        return act, f"started with {first} and ended on the last period. It is taken for the total so far and takes the new period in: if it should have a fixed length, let it start one later"
    return {}, f"adds up {len(ends)} periods up to {last}, and a total stands among them, so it doesn't take the new one in: change it by hand if it should"


def _names_it(texts: list, ln: Line, col: Col) -> bool:
    """Words that name this period, or a longer one that ends with it: "Net 2027", "Sales 2025-2027", "Sales '27", "Q2 to date" over April to June."""
    nxt = ln.plan[col.key].end if col.key in ln.plan else col.end + 1
    off = col.end - col.at.end
    years = {c.at.year for c in ln.cols} if ln.kind == "cal" else ()
    for t in texts:
        if years and col.at.end % 12 == 0 and col.at.year in S.short_years(t, years):
            return True
        for w in S.named(t):
            if w.kind != col.at.kind:
                continue
            if w.kind == "cal" and w.end <= 12:       # "Q4 net"
                if w.span >= col.at.span and w.month == col.at.month:
                    return True
            elif w.end - w.span < col.at.end <= w.end and nxt - off > w.end:
                return True
    return False


def _context(b: Book, x, home: Line | None, group: list) -> list[str]:
    """The words that say what a cell is: its row's name, the heading over it. Not those that are worked out from a heading that moves on."""
    out = []
    rows = b.by_sheet.get(x.sheet, {})
    name, h = b.name(x), None if home is not None else b.header(x.sheet, x.r, x.c)
    side = [y for c, y in rows.get(x.r, {}).items() if c < x.c and y.r == x.r] if home is None or home.axis == "col" else []
    top = [h.cell] if h is not None and h.cell is not None else []
    if top and any(ln.title == x.sheet and (x.r if ln.axis == "col" else x.c) not in ln.kinds and (top[0].r if ln.axis == "col" else top[0].c) in ln.heads for ln in group):
        top = []                                      # another table that happens to stand under the periods
    for y in [*side, *top]:
        if y.f and any(_heading_of(n, group) for n in y.refs) or y.f and y.num and not P.read(y.v):
            continue
        t = y.v if isinstance(y.v, str) else str(int(y.v)) if y.num and P.read(y.v) else f"{y.v:%b %Y}" if isinstance(y.v, _dt.date) else ""
        if t and not is_error(t):
            out.append(t)
    if name and not any(name == y.v for y in [*side, *top]):
        out.append(name)
    return out


def _heading_of(n, group: list) -> bool:
    for ln in group:
        if n[1] == ln.title:
            line, pos = (n[2], n[3]) if ln.axis == "col" else (n[3], n[2])
            if line in ln.heads and ln.is_last(pos):
                return True
    return False


def _finds(ref: Ref, group: list) -> Line | None:
    """The timeline whose periods a reference reads."""
    for ln in group:
        if ref.sheet.casefold() != ln.title.casefold():
            continue
        along, over = ref.ends(ln.axis), ref.ends("row" if ln.axis == "col" else "col")
        if not along or over and not any(over[0][1] <= k <= over[-1][1] for k in (*ln.lines, *ln.heads)):
            continue
        a, z = along[0][1], along[-1][1]
        if any(a <= c.pos + d <= z for c in ln.cols for d in ln.offs):
            return ln
    return None


def _chains(ps: list, ln_of: dict) -> list:
    """Runs of single cells of one row, one period after the other, with the same sign between them: =B7+C7+D7, SUM(B7,C7,D7)."""
    out, run = [], []

    def fits(i, k):
        a, z, ln = ps[i], ps[k], ln_of.get(k)
        if ln is None or ln_of.get(i) is not ln or ps[i + 1].strip() not in ("+", ",", ";"):
            return False
        x, y = a.ends(ln.axis), z.ends(ln.axis)
        o = "row" if ln.axis == "col" else "col"
        return len(x) == len(y) == 1 and [v for _, v in a.ends(o)] == [v for _, v in z.ends(o)] and ln.on(x[0][1]) == y[0][1]
    for k in range(1, len(ps), 2):
        if run and k == run[-1] + 2 and fits(run[-1], k) and (len(run) < 2 or ps[run[-1] + 1].strip() == ps[run[-2] + 1].strip()):
            run.append(k)
        else:
            if len(run) >= 2:
                out.append(run)
            run = [k]
    return [*out, run] if len(run) >= 2 else out


_FLOWS = re.compile(r"(?:X?NPV|X?IRR|MIRR)\s*\([^()]*$", re.I)
_AFTER = re.compile(r"[\s)]*\*\s*(\d+(?:\.\d+)?)(?:\s*/\s*(\d+(?:\.\d+)?))?(?![\d.^])|[\s)]*/\s*(\d+)\s*\*\s*(\d+)(?![\d.^])")
_BEFORE = re.compile(r"(?<![\w.$])(\d+(?:\.\d+)?)\s*\*\s*(?:SUM|AVERAGE)\s*\($", re.I)


def _stands(ps: list, i: int, n: int) -> tuple[bool, float]:
    """(whether a range is the cash flows of NPV or IRR, what the sum over it is multiplied with: 4 in =SUM(I5:K5)*4)."""
    before, after = "".join(str(p) if isinstance(p, str) else "0" for p in ps[:i]), ps[i + 1] if i + 1 < len(ps) else ""
    m, k = _AFTER.match(after), _BEFORE.search(before)
    times = float(m[1]) / float(m[2] or 1) if m and m[1] else float(m[4]) / float(m[3]) if m else float(k[1]) if k else 0
    return bool(_FLOWS.search(before)), times / n if re.search(r"AVERAGE\s*\($", before, re.I) else times


_LOOKS = frozenset("SUMIF SUMIFS COUNTIF COUNTIFS AVERAGEIF AVERAGEIFS MAXIFS MINIFS MATCH XMATCH LOOKUP HLOOKUP VLOOKUP XLOOKUP INDEX FILTER".split())


_COMPARED, _COMPARES = re.compile(r"\s*(?:<=|>=|<>|=|<|>)"), re.compile(r"[\w)\"]\s*(?:<=|>=|<>|=|<|>)\s*$")


def _looked_up(ps: list, ln_of: dict) -> set:
    """The pieces of a formula that are searched for a period, with the headings or beside them: they hold every period there is, whatever the words around it name."""
    found, heads, compared, plain = {}, set(), set(), set()
    for i, ln in ln_of.items():
        along = ps[i].ends(ln.axis)
        if len(along) != 2:
            continue
        depth, name = 0, ""
        for ch in reversed(list(re.finditer(r"([A-Za-z_.][\w.]*)?\(|\)", "".join(str(p) if isinstance(p, str) else "0" for p in ps[:i])))):
            depth += 1 if ch[0] == ")" else -1
            if depth < 0:
                name = (ch[1] or "").upper().rpartition(".")[2]
                break
        a, z = along[0][1], along[1][1]
        by = _COMPARED.match(str(ps[i + 1]) if i + 1 < len(ps) else "") or _COMPARES.search(str(ps[i - 1]) if i else "")
        if by:                                        # SUMPRODUCT((years=C$4)*sales) says the same as SUMIF(years,C$4,sales)
            compared.add((id(ln), a, z))
        if name in _LOOKS or by or name == "SUMPRODUCT":
            over = [e[1] for e in ps[i].ends("row" if ln.axis == "col" else "col")]
            found[i] = id(ln), a, z
            if over and (any(over[0] <= h <= over[-1] for h in ln.heads) or over[0] < min(k for k in (*ln.kinds, 10 ** 7)) or ln.hit(a) is not None and ln.hit(a)[0] is ln.of(ln.hit(a)[0].key)[0]):
                heads.add(found[i])
        if name == "SUMPRODUCT" and not by:
            plain.add(i)
    return {i for i, k in found.items() if k in heads and (i not in plain or k in compared)}


def _range(ln: Line, ps: list, i: int, a: int, z: int, texts: list, column: int | None) -> tuple[str, str]:
    """`xl_spans.of_range` for the range (or the chain of cells that ends) at piece i of a formula, a name or a chart."""
    x, y = ln.hit(a), ln.hit(z)
    n = ln.of(x[0].key).index(y[0]) - ln.of(x[0].key).index(x[0]) + 1 if x and y and x[0].key == y[0].key else 1
    flows, times = _stands(ps, i, n)
    over = ps[i].ends("row" if ln.axis == "col" else "col")
    lines = range(over[0][1], over[-1][1] + 1) if over and over[-1][1] - over[0][1] < 30 else ()
    return S.of_range(ln, a, z, texts, [k for k in lines if k in ln.kinds and k not in ln.heads], lambda c: W.actual(_marks(ln, c)), flows, times, column)


_TEXTS = re.compile(r'"((?:[^"]|"")*)"')


def _sentence(ps: list) -> list[str]:
    """The words a formula puts around its figures: ="Sales reach "&TEXT(E2,"0")&" in 2028"."""
    own = "".join(p for p in ps if isinstance(p, str))
    return [t for t in _TEXTS.findall(own) if " " in t or P.read(t)] if "&" in own else []


def _count_powers(text: str) -> set[int]:
    """The typed numbers a formula takes a root of, or gives RATE as the number of periods: 5 in ^(1/5)."""
    return {int(next(g for g in m.groups() if g)) for m in _ROOT.finditer(text)}


_ROOT = re.compile(r"\^\s*\(\s*\d+(?:\.\d+)?\s*/\s*(\d+)\s*\)|\b(?:RATE|RRI)\s*\(\s*(\d+)\s*,", re.I)


def reader(ps: list, texts: list, group: list, x=None) -> tuple[dict, bool, int, list]:
    """What becomes of a formula outside the periods: ({piece: what it does}, whether a reference stays because a label names the period, how many periods a
    range over them had, what to ask about it). "end": the range ends one period later. "next": the same for one that ends a
    period before the last. "on": it reads the next period. "add": the next period is added behind it."""
    do, stays, n, asks = {}, False, 0, []
    texts = [*texts, *_sentence(ps)]
    ln_of = {i: ln for i in range(1, len(ps), 2) for ln in [_finds(ps[i], group)] if ln is not None and ln.plan}
    here = {id(ln): x.c if ln.axis == "col" else x.r for ln in group if x is not None and x.sheet == ln.title and (x.r if ln.axis == "col" else x.c) in ln.kinds}
    if any(ln.so_far and ps[i].ends(ln.axis) and ps[i].ends(ln.axis)[0][1] in ln.so_far for ln in group if id(ln) in here for i in range(1, len(ps), 2) if ps[i].sheet.casefold() == ln.title.casefold()):
        return {}, any(ln.is_last(ps[i].ends(ln.axis)[0][1]) for i, ln in ln_of.items()), 0, []    # the half year so far: the closed quarter and the one that runs
    looked = _looked_up(ps, ln_of)
    if (own := _so_far_on(ps, ln_of, texts, next(iter(here.values()), None))) is not None:
        return own[0], False, 0, [own[1]] if own[1] else []
    if len(ps) == 3 and len(along := ps[1].ends("col") if 1 in ln_of and ln_of[1].axis == "col" else ps[1].ends("row")) == 2 and along[0][1] == along[1][1] and (m := re.fullmatch(r"\s*(\))\s*[/*]\s*[\d.]+\s*", ps[2])):
        own = _so_far_on([*ps[:2], m[1]], ln_of, texts, next(iter(here.values()), None))             # =SUM(C2:C2)/1, the average so far with one period in it
        if own is not None and "end" in own[0].values():
            return own[0], False, 1, [own[1]] if own[1] else []
    in_chain = {}
    for run in _chains(ps, ln_of):
        ln = ln_of[run[0]]
        a, z = (ps[k].ends(ln.axis)[0][1] for k in (run[0], run[-1]))
        if ln.is_last(z) and (ln.hit(a)[0] is ln.of(ln.hit(a)[0].key)[0] or len(run) > 2):
            in_chain.update(dict.fromkeys(run, ""))
            act, ask = _range(ln, ps, run[-1], a, z, texts, here.get(id(ln)))
            in_chain[run[-1]] = "on" if act == "on" else "add" if act else ""
            if act == "on":
                in_chain.update(dict.fromkeys(run, "on"))
            asks += [ask] if ask and not _names_it(texts, ln, ln.hit(z)[0]) else []
            n = len(run)
    moved, listed = set(), {}
    for i, ln in ln_of.items():                       # =AND(B22=0.5,C22=1.5,D22=2.5): each period by hand, none stands for the end
        along = ps[i].ends(ln.axis)
        if len(along) == 1:
            listed.setdefault((id(ln), str(ps[i].ends("row" if ln.axis == "col" else "col"))), set()).add(along[0][1])
    for i, ln in ln_of.items():
        along = ps[i].ends(ln.axis)
        a, z = along[0][1], along[-1][1]
        ask = ""
        if i in in_chain:
            act = in_chain[i]
        elif i in looked:
            if ln.at_end(z):
                do[i] = "end"
            continue
        elif len(along) == 1 and ln.is_last(a) and len(listed[id(ln), str(ps[i].ends("row" if ln.axis == "col" else "col"))]) >= 3:
            act, stays = "", True
        elif a == z and (len(along) == 1 or here.get(id(ln)) not in ln.so_far):
            act = "on" if ln.is_last(a) else ""
            if not act and ln.hit(a) and ln.hit(a)[0] is ln.last and ln.kind == "cal" and ln.last.key != ln.fine and ln.fine in ln.plan and id(ln) not in here:
                stays = stays or not any(ln.last.at.span in S.spans_named(t) for t in texts)                     # Cash now, and it reads the quarter that is closed
        else:
            act, ask = _range(ln, ps, i, a, z, texts, here.get(id(ln))) if ln.at_end(z) else ("", "")
            inside = ln.between(a, z)
            if not act and ln.hit(z) and ln.is_last(z) and ln.fine == ln.hit(z)[0].key and ln.kind == "cal" and not _names_it(texts, ln, ln.hit(z)[0]):
                asks.append(f"ends with {ln.shown(ln.hit(z)[0])} and doesn't take the new period in, because a total stands between them: change it by hand if it should")
            elif act == "end" and any(c.key not in {k.key for k in inside} or c.key != ln.fine for c in ln.plan.values()) and _twice(inside) and not ask:
                ask = "runs over periods and their totals, and takes the new ones of both in: look whether anything is counted twice"
            if act == "end" and ln.hit(a):
                n = ln.of(ln.hit(z)[0].key).index(ln.hit(z)[0]) + 1 - (ln.of(ln.hit(a)[0].key).index(ln.hit(a)[0])) if ln.hit(z)[0].key == ln.hit(a)[0].key else 0
        if act and _names_it(texts, ln, ln.hit(z)[0]):
            act, stays = "", True
        elif ask:
            asks.append(ask)
        if act:
            do[i] = act
            if act == "on":
                moved.add(id(ln))
    for i, ln in ln_of.items():                       # =SUM(G2:I2)/F2: this year so far against the last full one, which it still is when this one is full, too
        col = ln.hit(ps[i].ends(ln.axis)[0][1])
        if do.get(i) == "on" and col and col[0].key != ln.fine and any(act in ("end", "add") and ln_of[k] is ln and (h := ln.hit(ps[k].ends(ln.axis)[0][1] if k not in in_chain else ps[min(in_chain)].ends(ln.axis)[0][1]))
                                                                       and h[0].end - h[0].at.span == col[0].end for k, act in do.items()):
            del do[i]
            moved = {id(ln_of[k]) for k, act in do.items() if act == "on"}
    counts, by_hand = _count_powers("".join(p if isinstance(p, str) else "A1" for p in ps)), set()
    for i, ln in ln_of.items() if moved else ():      # B14+B15+C14+C15+...: each period of two lines by hand, and another reference of the formula goes on
        at = listed.get((id(ln), str(ps[i].ends("row" if ln.axis == "col" else "col"))), ()) if len(ps[i].ends(ln.axis)) == 1 else ()
        if len(at) >= 3 and i not in in_chain and i not in do and id(ln) in moved and (h := ln.hit(max(at))) and (ln.is_last(max(at)) or len(at) > 3 and ln.of(h[0].key)[0].pos in at):
            by_hand.add(i)
    if by_hand:
        k = min(by_hand)
        ln, up = ln_of[k], ps[k].ends("row" if ln_of[k].axis == "col" else "col")
        asks.append(f"takes the periods up to {ln.shown(ln.hit(max(listed[id(ln), str(up)]))[0])} one by one in one place and goes on to the new end in another, so what comes after it is missing there: add it by hand")
        stays = False
    for i, ln in ln_of.items():                       # =D7/C7-1 is still the last one against the one before it
        along = ps[i].ends(ln.axis)
        a, z = along[0][1], along[-1][1]
        if i in do or id(ln) not in moved or i in in_chain or ln.on(z) is None or i in by_hand:
            continue
        power = "^" in "".join(ps[::2]) or len(ln.of(ln.hit(z)[0].key)) > 2
        o = "row" if ln.axis == "col" else "col"
        pair = next((k for k, v in do.items() if v == "on" and ln_of[k] is ln and ps[k].ends(ln.axis)[0][1] == ps[k].ends(ln.axis)[-1][1] and ln.hit(ps[k].ends(ln.axis)[0][1])[0].key == ln.hit(z)[0].key
                     and [e[1] for e in ps[k].ends(o)] == [e[1] for e in ps[i].ends(o)]), None)
        if a == z and pair is not None:
            same = ln.of(ln.hit(z)[0].key)
            far = len(same) - 1 - same.index(ln.hit(z)[0])
            if S.says(texts, far, ln.last.at.span if ln.kind == "cal" else 0):             # "3-year growth", "on three months ago": the words give the distance
                do[i] = "on"
                continue
            if far in counts:                         # (I5/E5)^(1/4): four years from a fixed start, five when one comes
                continue
        if not ln.is_last(ln.on(z)):                  # =E7/C7-1 is two years' growth, and still is, where C isn't the first one or named
            if a != z or pair is None or not _goes_along(ln, ln.hit(z)[0], texts):
                continue
            do[i] = "on"
            continue
        if ln.on(z, -1) is None and power:            # the first period stays the first
            continue
        if a != z and len({c.key for c in ln.between(a, ln.on(z))}) > len({c.key for c in ln.between(a, z)}):
            asks.append(f"still ends with {ln.shown(ln.hit(z)[0])} in one of its ranges, because a total stands behind it: change it by hand if that should go on, too")
            continue
        do[i] = "on" if a == z or ln.on(a, -1) is not None else "next"
    long = {ps[k].ends(ln_of[k].axis)[1][1] - ps[k].ends(ln_of[k].axis)[0][1] for k, act in do.items() if act == "end" and k not in in_chain}
    for i, ln in ln_of.items():                       # D6:H6-C6:G6: each period less the one before it, as many of both
        along = ps[i].ends(ln.axis)
        if i not in do and len(along) == 2 and along[1][1] - along[0][1] in long and ln.on(along[1][1]) is not None and ln.at_end(ln.on(along[1][1])):
            do[i] = "next"
    return do, stays, n, asks


def _twice(cols: list) -> bool:
    """A month and the quarter that holds it are among them."""
    return any(a.end - a.at.span < b.end <= a.end for a in cols for b in cols if a.at.span > b.at.span)


def _goes_along(ln: Line, col: Col, texts: list) -> bool:
    """A period that the last one is compared with moves when the last one does: not the first one, not the one the plan starts from, and none its words name."""
    return col is not ln.of(col.key)[0] and not _edge(ln, col) and not any(_names_it([t], ln, col) for t in texts)


def _edge(ln: Line, col: Col) -> bool:
    """The last actual period before the forecast: what the plan starts from."""
    same = ln.of(col.key)
    k = same.index(col)
    return k + 1 < len(same) and bool(W.actual(_marks(ln, col))) and not W.actual(_marks(ln, same[k + 1]))


def act_on(ps: list, do: dict, group: list) -> list:
    """The pieces with what `reader` decided done, now that the new period is there."""
    out = [p.copy() if isinstance(p, Ref) else p for p in ps]
    extra = {}
    for i, what in do.items():
        ref = out[i]
        ln = next(x for x in group if x.title.casefold() == ref.sheet.casefold() and any(x.hit(e[1]) or x.at_end(e[1]) for e in ref.ends(x.axis)) and x.plan)
        ends = ref.ends(ln.axis)
        newest = ln.of(ln.fine)[-1].pos
        if what == "add":
            new = ref.copy()
            for e in new.ends(ln.axis):
                e[1] = ln.on(e[1])
            extra[i] = [out[i - 1], new]
            continue
        if what == "fresh":
            ends[0][1] = newest
            continue
        if what == "plus":                            # =E2, the first quarter, and the month after it
            new = ref.copy()
            new.c, new.r = new.c[-1:], new.r[-1:]
            new.ends(ln.axis)[0][1] = newest
            out[-1] += "+"
            out += [new, ""]
            continue
        for k, e in enumerate(ends):
            if what in ("on", "next") and (what == "on" or k == len(ends) - 1):
                e[1] = ln.on(e[1])
            elif k == len(ends) - 1:                  # a range of months ends on the new month, not on the quarter that it completes; one that holds both takes both in
                hit, inside = ln.hit(e[1]), ln.between(ends[0][1], e[1])
                to = ln.last if hit is None or _twice(inside) else ln.of(hit[0].key if {c.key for c in inside} == {hit[0].key} else ln.fine)[-1]
                e[1] = to.pos + (hit[1] if hit else 0)
    for i in sorted(extra, reverse=True):
        out[i + 1:i + 1] = extra[i]
    return out


# ------------------------------------------------------------------------------------------------ results
class _Sheet:
    def __init__(self):
        self._cells = {}


class _Values:
    """The results of a workbook in memory, in the shape graph.Book reads them."""

    def __init__(self, got: dict, wb):
        from openpyxl.styles.numbers import is_date_format
        from openpyxl.utils.datetime import from_excel
        titles = wb.sheetnames
        self._by = {t: _Sheet() for t in titles}
        self.sheetnames = list(titles)
        self.worksheets = list(self._by.values())
        for (t, r, c), v in got.items():
            if type(v) in (int, float) and v >= 1 and is_date_format(wb[t]._cells[r, c].number_format):      # =EOMONTH(B1,1) shows a date
                try:
                    v = from_excel(v)           # the small calculator counts days from 1900, whatever the workbook does
                except (ValueError, OverflowError):
                    pass
            self._by[t]._cells[r, c] = _Value(v)

    def __getitem__(self, title):
        return self._by[title]


@dataclass
class _Value:
    value: object


_OPEN = re.compile(r"\b(?:OFFSET|INDIRECT|NOW|TODAY|RAND|RANDBETWEEN|RANDARRAY)\s*\(", re.I)
_BY_COUNT = re.compile(r"\b(?:OFFSET|INDIRECT)\s*\(", re.I)


def worked_out(wb) -> tuple[dict, list]:
    """({(sheet, row, column): result} of every formula, the cells that can't be worked out here). By the small calculator; what it doesn't know, by LibreOffice."""
    from meshpool_harness import xl_eval
    need, had = [], {ws.title: set(ws._cells) for ws in wb.worksheets}
    for ws in wb.worksheets:
        need += [(ws.title, r, c) for (r, c), x in ws._cells.items() if R._is_formula(_raw(getattr(x, "value", None)))]

    def run():
        got, left, calc = {}, [], xl_eval.Calc(wb, wb, fresh=True)
        for t, r, c in need:
            try:
                v = calc.cell(t, f"{R.name_of('col', c)}{r}")
            except xl_eval.XlError as e:
                v = e
            except Exception:  # noqa: BLE001 - a formula this calculator doesn't know
                left.append((t, r, c))
                continue
            got[t, r, c] = v.code if isinstance(v, xl_eval.XlError) else v
        return got, left
    got, left = xl_eval.deep(run)
    for ws in wb.worksheets:                          # cells that were only looked at
        for key in [k for k in ws._cells if k not in had[ws.title]]:
            if getattr(ws._cells[key], "value", None) is None:
                del ws._cells[key]
    if left:
        more = _by_office(wb)
        for key in left:
            if key in more:
                got[key] = more[key]
        left = [k for k in left if k not in more]
    return got, left


def _by_office(wb) -> dict:
    """{(sheet, row, column): value} of the workbook as LibreOffice works it out, {} without one. Pictures and macros stay out of the copy: writing them
    once closes them."""
    import shutil
    import tempfile
    from pathlib import Path

    from meshpool_harness import office_runtime, xl_values
    if not office_runtime.find_soffice():
        return {}
    keep = [(ws, ws._images, ws._charts, getattr(ws, "_pivots", []), ws.legacy_drawing) for ws in wb.worksheets]
    vba, folder = wb.vba_archive, tempfile.mkdtemp(prefix="meshpool-roll-")
    try:
        for ws, *_ in keep:
            ws._images, ws._charts, ws._pivots, ws.legacy_drawing = [], [], [], None
        wb.vba_archive = None
        path = Path(folder) / "roll.xlsx"
        wb.save(path)
        got = xl_values._recalculated(path, 60)
        if got is None:
            return {}
        done, tmp = got
        try:
            return {(ws.title, r, c): x.value for ws, home in zip(done.worksheets, wb.worksheets) if ws.title == home.title for (r, c), x in ws._cells.items() if x.value is not None}
        finally:
            done.close()
            shutil.rmtree(tmp, ignore_errors=True)
    except Exception:  # noqa: BLE001 - no second opinion then; the cells are named as not worked out
        return {}
    finally:
        for ws, images, charts, pivots, legacy in keep:
            ws._images, ws._charts, ws._pivots, ws.legacy_drawing = images, charts, pivots, legacy
        wb.vba_archive = vba
        shutil.rmtree(folder, ignore_errors=True)


# ------------------------------------------------------------------------------------------------ one roll
class Roll:
    def __init__(self, wb):
        self.wb = wb
        self.carried, self.reads, self.stays, self.ranges, self.told = {}, {}, {}, {}, []
        self.counted: dict = {}                       # typed rows that went up by one each period and go on so
        self.titled: dict = {}                        # the words over a block that name the old end -> (what they say, sheet, the new end)
        self.ended: list = []                         # cells that went on to the new end: what only the last period has
        self.asked_of: set = set()                    # what was put to the person already
        self.waiting: list = []                       # and what still has to be, when the cells stand where they will
        self.names: dict = {}
        self.grown: set = set()                       # the powers the last period had, 1.1^3, which are one more in the new one
        self.rows: list = []                          # the rows put in because each period has one
        self.spans: dict = {}                         # id of a cell with a range over the periods -> how many it had at first, before the last step, and has now
        self.values, self.unknown = worked_out(wb)
        self.before = {id(ws._cells[r, c]): v for ws in wb.worksheets for (t, r, c), v in self.values.items() if t == ws.title and (r, c) in ws._cells}
        self.twin: dict = {}                          # id of a new cell -> the cell it goes on from
        self.held: list = []                          # keeps what `before` and `twin` name alive
        self.book()

    def book(self) -> Book:
        self.b = Book(self.wb, _Values(self.values, self.wb))
        if self.b.too_big:
            raise Refused("the workbook has more cells than can be followed one by one, so it can't be told what reads the last period")
        return self.b

    def refresh(self) -> None:
        self.values, self.unknown = worked_out(self.wb)
        self.book()

    def label(self, cell) -> str:
        """The name of a cell's row (or column), as the book read it."""
        x = self.b.cells.get((cell.parent.title, cell.row, cell.column))
        name = self.b.name(x)[:60] if x is not None else ""
        if name and not re.search(r"[^\W\d_]", name):                                # a figure kept as text, "11.900,00", is nobody's name
            row = self.b.by_sheet[x.sheet].get(x.r, {})
            name = next((y.v.strip()[:60] for _, y in sorted(row.items()) if y.c < x.c and isinstance(y.v, str) and re.search(r"[^\W\d_]", y.v)), name)
        return name

    def say(self, cell, name: str = "") -> str:
        return f"{cell.parent.title}!{cell.coordinate}" + (f" ({name})" if name else "")

    # ---------------------------------------------------------------- what reads the last period
    def home(self, x, group):
        """(timeline, row, period) of a cell that stands under a period, or None."""
        for ln in group:
            if ln.title == x.sheet:
                line, pos = (x.r, x.c) if ln.axis == "col" else (x.c, x.r)
                got = ln.hit(pos) if line in ln.kinds else None
                if got and ln.kinds[line] != "loose":
                    return ln, line, got[0], pos
        return None

    def decide(self, group: list) -> list:
        """[(cell, what its references do, stays, periods in a range, label, tied)] of every formula that reads the last period and has to be looked at."""
        out, b, rest = [], self.b, []
        titles = {ln.title.casefold() for ln in group}
        for x in b.formulas:
            if x.sheet.casefold() not in titles and not any(t in x.f.casefold() for t in titles) and not any(n[1].casefold() in titles for n in x.refs):
                continue
            cell = b.wb[x.sheet]._cells.get((x.r, x.c))
            if cell is None or not R._is_formula(_raw(cell.value)):
                continue
            ps = pieces(x.f, x.sheet)
            home = self.home(x, group)
            if home and home[0].kinds[home[1]] == "tied":
                do, stays = self.tied(x, ps, home, group)
                n = 0
            else:
                texts = _context(b, x, home[0] if home else None, group)
                do, stays, n, asks = reader(ps, texts, group, x)
                self._ask((cell, b.name(x)), asks)
                if home is None:
                    rest.append((x, cell, ps, texts, do, stays))
                    self._titled(x, ps, do, group)
            if do or stays:
                out.append((cell, do, stays, n, b.name(x), bool(home and home[0].kinds[home[1]] == "tied")))
        return self._beside_it(rest, out, group)

    def _titled(self, x, ps: list, do: dict, group: list) -> None:
        """The words over a block of figures name the period that the figures leave: Valuation at 31 December 2028."""
        rows, up, gap = self.b.by_sheet.get(x.sheet, {}), x.r - 1, 0
        while do and up > 0 and gap < 2:
            own = {y.key: y for y in rows.get(up, {}).values()}
            y = next(iter(own.values())) if len(own) == 1 else None
            if y is not None and isinstance(y.v, str) and not y.f:
                for i in do:
                    ln = _finds(ps[i], group)
                    h = ln.hit(ps[i].ends(ln.axis)[-1][1])
                    if h and _names_it([y.v], ln, h[0]) and h[0].key in ln.plan:
                        self.titled[y.key] = y.v[:60], ln.title, _shown(ln.plan[h[0].key])
                return
            gap = 0 if own else gap + 1
            up -= 1

    def _ask(self, what, asks: list) -> None:
        """what: a name or a chart in words, or (cell, what it is called), which is named where it stands once the new periods are in."""
        key = what if isinstance(what, str) else id(what[0])
        for t in dict.fromkeys(asks):
            if (key, *t.split()[:2]) not in self.asked_of:           # once, however many periods go in
                self.asked_of.add((key, *t.split()[:2]))
                self.waiting.append((what, t))

    def _asked(self) -> None:
        self.told += [f"{what if isinstance(what, str) else self.say(*what)} {t}" for what, t in self.waiting]
        self.waiting.clear()

    def _beside_it(self, rest: list, out: list, group: list) -> list:
        """What the end is compared with goes along with it, in a cell of its own as in one formula: the month three months before the latest, the three months before
        the last three, the same months of last year. The first period, the one the plan starts from and one that a name gives stay. Where every period has a
        cell, they are a list, and none of them stands for the end."""
        listed = self._listed(rest, group)
        for v in rest:
            if id(v[1]) in listed and v[4]:
                out[:] = [o for o in out if o[0] is not v[1]] + [(v[1], {}, True, 0, self.b.name(v[0]), False)]
        rest = [v for v in rest if id(v[1]) not in listed]
        self._last_full(rest, out, group)
        slides, begun, ends = set(), set(), {}
        for x, _, ps, _, do, _ in rest:
            for i, act in do.items():
                ln, at = _finds(ps[i], group), ps[i].ends(_finds(ps[i], group).axis)
                h = [ln.hit(e[1]) for e in (at[0], at[-1])]
                if None in h or h[0][0].key != h[1][0].key:
                    continue
                same = ln.of(h[0][0].key)
                k, n = same.index(h[0][0]), same.index(h[1][0]) - same.index(h[0][0]) + 1
                if act == "on" and n == 1:
                    ends[x.key] = ln
                elif act == "on":
                    slides.add((id(ln), h[0][0].key, n))
                elif act == "end" and k:
                    begun.add((id(ln), h[0][0].key, k, n))
        more = {}
        for x, cell, ps, texts, do, stays in rest:
            new = dict(do)
            gaps = {}
            for i in range(1, len(ps), 2):
                ln = _finds(ps[i], group) if i not in do else None
                along = ps[i].ends(ln.axis) if ln is not None and ln.plan else []
                h = [ln.hit(e[1]) for e in along]
                if not h or None in h or h[0][0].key != h[-1][0].key or h[0][0].key not in ln.plan:
                    continue
                same = ln.of(h[0][0].key)
                k, n, span = same.index(h[0][0]), same.index(h[-1][0]) - same.index(h[0][0]) + 1, h[0][0].at.span if ln.kind == "cal" else 0
                gap, year = len(same) - 1 - same.index(h[-1][0]), 12 // span if 0 < span < 12 else 0
                if gap < 1 or _names_it(texts, ln, h[-1][0]):
                    continue
                if n == 1:
                    gaps[i] = ln, h[-1][0], gap, year, span
                elif (id(ln), h[0][0].key, n) in slides and gap in (1, n, year):
                    new[i] = "on"
                elif any(s[:2] == (id(ln), h[0][0].key) and s[3] == n and s[2] - k in (year, 3 // span if 0 < span < 3 else year) for s in begun):
                    new[i] = "next"
            if gaps and not do and not stays:
                self._single(x, cell, ps, texts, gaps, ends, group, new)
            if new != do:
                more[id(cell)] = (cell, new, stays, 0, self.b.name(x), False)
        was = {id(o[0]): o for o in out}
        for k, v in more.items():
            if k in was:
                was[k][1].update(v[1])
        return out + [v for k, v in more.items() if k not in was]

    def _last_full(self, rest: list, out: list, group: list) -> None:
        """The last full year, in a cell of its own, stays what it is where a result sets it against the year so far, though that is full now, too."""
        begun = {}
        for x, _, ps, _, do, _ in rest:
            ln = next((_finds(ps[i], group) for i, act in do.items() if act in ("end", "add", "plus")), None)
            first = min((c.end - c.at.span for p in ps[1::2] if ln is not None and _finds(p, group) is ln for c in ln.between(p.ends(ln.axis)[0][1], p.ends(ln.axis)[-1][1])), default=None)
            if first is not None:
                begun[x.key] = id(ln), first
        for x, cell, ps, _, do, _ in rest:
            ln = _finds(ps[1], group) if len(ps) == 3 and do.get(1) == "on" else None
            col = ln.hit(ps[1].ends(ln.axis)[0][1]) if ln is not None else None
            if col and col[0].key != ln.fine and len(ps[1].ends(ln.axis)) == 1 and any(begun.get(w.key) == (id(ln), col[0].end) for y in self._users(x.key) for r in self.b.reads(y) for w in self._behind(r)):
                do.clear()
                out[:] = [o for o in out if o[0] is not cell]
                self._ask((cell, self.b.name(x)), [f"still reads {ln.shown(col[0])}, because a result sets it against the periods after it"])

    def _behind(self, x) -> list:
        """A cell and those it only points on to."""
        out = [x]
        while x is not None and x.link is not None and len(out) < 5:
            x = self.b.cells.get(x.link[1:4])
            out += [x] if x is not None else []
        return out

    def _single(self, x, cell, ps: list, texts: list, gaps: dict, ends: dict, group: list, new: dict) -> None:
        """A cell that reads one period before the end: whether it goes along (then `new` says so), or is named as still reading it."""
        ln, col, gap, year, span = next(iter(gaps.values()))
        if len({g[2] for g in gaps.values()}) != 1 or len({id(g[0]) for g in gaps.values()}) != 1:
            return
        go = bool(S.says(texts, gap, span))
        if not go and not _goes_along(ln, col, texts):
            if gap in (1, year) and ends and any(self._shape(ps, group) == self._shape(pieces(self.b.cells[k].f, k[0]), group) for k in ends) and gap < len(ln.of(col.key)) - 1:
                self._ask((cell, self.b.name(x)), [f"still reads {ln.shown(col)}: point it on if it should stand for the period before the end"])
            return
        if not go and gap in (1, year):               # built like the one that stands for the end
            go = any(self._shape(ps, group) == self._shape(pieces(self.b.cells[k].f, k[0]), group) for k in ends)
        for y in [] if go else self.b.readers(x.key):
            if gap in _count_powers(y.f or ""):       # the start of a yearly growth over so many years
                return
            go = go or not is_check(y) and any(w.key in ends or w.key != x.key and self._finds_end(w, ln, ps[next(iter(gaps))], group) for w in self.b.reads(y))
        if go:
            new.update(dict.fromkeys(gaps, "on"))
        elif ends:
            self._ask((cell, self.b.name(x)), [f"still reads {ln.shown(col)}, {gap} before the last period there was: point it on if it goes with the end"])

    def _finds_end(self, w, ln: Line, ref: Ref, group: list) -> bool:
        """A cell outside the periods that looks the last one up, =INDEX(P!D2:D16,MATCH(B5,P!A2:A16,0)): it shows that row's figure of the last period."""
        if w.f is None or self.home(w, group) or not any(n[7] if n[0] == "r" else False for n in w.refs):
            return False
        o = ref.ends("row" if ln.axis == "col" else "col")
        end = self.b.cells.get((ln.title, o[0][1], ln.last.pos) if ln.axis == "col" else (ln.title, ln.last.pos, o[0][1])) if len(o) == 1 else None
        return end is not None and end.num and w.v == end.v and any(_finds(p, [ln]) is not None for p in pieces(w.f, w.sheet)[1::2])

    def _shape(self, ps: list, group: list) -> tuple:
        """A formula without the periods it reads."""
        out = []
        for p in ps:
            ln = _finds(p, group) if isinstance(p, Ref) else None
            out.append(str(p) if ln is None else (p.sheet.casefold(), ln.axis, str([e[1] for e in p.ends("row" if ln.axis == "col" else "col")]), len(p.ends(ln.axis))))
        return tuple(out)

    def _listed(self, rest: list, group: list) -> set:
        """The cells of lists with one line for each period: built alike, over every period up to the last, in lines or columns of their own."""
        like: dict = {}
        for x, cell, ps, *_ in rest:
            at, ln = set(), None
            for p in ps[1::2]:
                to = _finds(p, group)
                if to is not None and to.plan:
                    h = [to.hit(e[1]) for e in p.ends(to.axis)]
                    ln = to
                    at |= {None if g is None else (g[0].key, to.of(g[0].key).index(g[0])) for g in h}
            if ln is not None and len(at) == 1 and None not in at:
                like.setdefault((x.sheet, self._shape(ps, group), id(ln), next(iter(at))[0]), []).append((next(iter(at))[1], x, cell, ln))
        out = set()
        for (_, _, _, key), xs in like.items():
            n = len(xs[0][3].of(key))
            at = {k: x for k, x, *_ in xs}
            run = next((d for d in range(n) if n - 1 - d not in at), n)
            if run >= 3 and run == n and len({at[k].r for k in range(n)}) in (1, n):
                out |= {id(c) for *_, c, _ in xs}
        return out

    def beside(self, ln: Line, line: int, col: Col, pos: int, d: int):
        """The cell of the same row d periods away."""
        at = ln.on(pos, d)
        return ln.cell(line, at) if at is not None else None

    def tied(self, x, ps, home, group) -> tuple[dict, bool]:
        """A figure of one period stays with its period. What it reads in the same place as its neighbours do, and that is the last period, is the end of them
        all: a range goes on, a heading (is this the last year?) moves on; any other single cell stays and is named."""
        ln, line, col, pos = home
        last = {i: to for i in range(1, len(ps), 2) if (to := _finds(ps[i], group)) is not None and to.plan and any(to.at_end(e[1]) or to.is_last(e[1]) for e in ps[i].ends(to.axis))}
        if not last or self._row_of(ln, line, col, d=pos - col.pos):             # most formulas read nothing of the last period
            return {}, False
        near = next((pieces(_raw(c.value), x.sheet) for d in (-1, 1) for c in [self.beside(ln, line, col, pos, d)]
                     if c is not None and R._is_formula(_raw(c.value)) and paired(pieces(_raw(c.value), x.sheet), ps)), None)
        do, stays = {}, False
        for i, to in last.items():
            ends, other = ps[i].ends(to.axis), near[i].ends(to.axis) if near else None

            def same(k, ends=ends, other=other):
                return other[k][1] == ends[k][1] if other else bool(ends[k][0])
            a, z = ends[0][1], ends[-1][1]
            if a != z or len(ends) == 2 and ends[-1][0] and not ends[0][0]:                  # =SUM(E2:$E2), what is left until the end
                if to.at_end(z) and same(-1):
                    do[i] = "end"
            elif to.is_last(a) and same(0) and (len(ends) == 1 or same(-1)):
                over = ps[i].ends("row" if to.axis == "col" else "col")
                if over and all(over[k][1] in to.heads for k in (0, -1)):
                    do[i] = "on"
                elif not _names_it([self.b.name(x)], to, to.hit(a)[0]) and over and not self._called(to, over[0][1], a):
                    stays = True
        return do, stays

    def _called(self, ln: Line, line: int, pos: int) -> bool:
        """A row that is named after this period: "Depreciation of 2030E additions"."""
        c = ln.cell(line, pos)
        x = self.b.cells.get((ln.title, c.row, c.column)) if c is not None else None
        return x is not None and _names_it([self.b.name(x)], ln, ln.hit(pos)[0])

    # ---------------------------------------------------------------- the new column
    def place(self, ln: Line, lines: list) -> None:
        """Room for the new periods after the last one: columns that go in, or the free cells there when a column would cut another table in two."""
        rows, at, k = _across(self.b, ln.title, ln.axis), ln.last.pos + ln.offs[-1] + 1, len(ln.plan) * len(ln.offs)
        ws, what = ln.ws, "column" if ln.axis == "col" else "row"
        rows = {}
        for (r, c), x in ws._cells.items():
            if _raw(getattr(x, "value", None)) not in (None, ""):
                rows.setdefault(r if ln.axis == "col" else c, set()).add(c if ln.axis == "col" else r)
        cut = [r for r, ps in rows.items() if r not in ln.kinds and at - 1 in ps and at in ps]
        for other in lines:
            if other is not ln and other.ws is ws and other.axis == ln.axis and min(c.pos for c in other.cols) < at <= max(c.pos for c in other.cols):
                cut += other.heads
        free = not any(p in rows.get(r, ()) for r in ln.kinds for p in range(at, at + k)) and not any(
            lo <= p <= hi and any(x <= r <= y for r in ln.kinds) for m in ws.merged_cells.ranges
            for (lo, hi), (x, y) in [((m.min_col, m.max_col), (m.min_row, m.max_row)) if ln.axis == "col" else ((m.min_row, m.max_row), (m.min_col, m.max_col))] for p in range(at, at + k))
        refused = None
        if not cut:
            try:
                changed, said = R.shift(self.wb, ws, ln.axis, at, k)
                R.look_like_before(ws, ln.axis, at, k)
                self.told += [s for s in said if s not in self.told]
                for other in lines:
                    if other.ws is ws:
                        other.moved(ln.axis, at, k)
            except Refused as e:
                refused = str(e)
        if cut or refused:
            if not free:
                span = f"{'row' if ln.axis == 'col' else 'column'} {R.name_of('row' if ln.axis == 'col' else 'col', min(cut))}" if cut else ""
                raise Refused(refused or f"the new period on {ln.title} would go in as {what} {R.name_of(ln.axis, at)}, and that would cut the other table there ({span}) in two. "
                              "Move that table to a place of its own first")
            ln.here = True
        new = sorted(ln.plan.values(), key=lambda c: (c.end, c.at.span))
        for i, col in enumerate(new):
            col.pos = at + i * len(ln.offs) - ln.offs[0]
            if ln.here:
                self._widths(ln, col)
        ln.cols += new

    def _widths(self, ln: Line, col: Col) -> None:
        if ln.axis != "col":
            return
        was = ln.of(col.key)[-1].pos
        for d in ln.offs:
            dims = R._columns(ln.ws)
            old = next((x for a, z, x in dims if a <= was + d <= z), None)
            if old is not None and not any(a <= col.pos + d <= z for a, z, _ in dims):
                R._set_columns(ln.ws, [*dims, (col.pos + d, col.pos + d, R._column_like(ln.ws, old, col.pos + d, col.pos + d, hidden=False, collapsed=False))])

    # ---------------------------------------------------------------- one period more
    def on(self, group: list, goal: int) -> bool:
        """Every timeline of the group up to `goal`, one step further than it was."""
        for ln in group:
            _plan(self.b, ln, goal)
        self.grown = set()
        active = [ln for ln in group if ln.plan]
        if not active:
            return False
        olds = {id(ln): (ln.last.pos + ln.offs[-1], ln.last) for ln in active}
        found = self.decide(active)
        labels = {id(c): name for c, _, _, _, name, _ in found}
        named = [(d, k, reader(pieces(d.attr_text, None), [k.replace("_", " ")], active)) for w in (self.wb, *self.wb.worksheets) for k, d in w.defined_names.items() if isinstance(d.attr_text, str)]
        for _, k, (*_, asks) in named:
            self._ask(f"the name {k}", asks)
        charts = self._chart_plans(active)
        for ln in active:
            self.place(ln, self.lines)
        self._asked()
        for ln in active:
            olds[id(ln)] = (max(c.pos for c in ln.cols if c not in ln.plan.values()) + ln.offs[-1], olds[id(ln)][1])
        for cell, do, stays, n, name, tied in found:
            text = _raw(cell.value)
            new = text_of(act_on(pieces(text, cell.parent.title), do, active)) if do else text
            if n and "end" in do.values() or "add" in do.values():
                new = self._counted(new, n, self.say(cell, name))
            if new != text:
                _put(cell, new)
            if n and not tied and ("end" in do.values() or "add" in do.values()):
                self.spans[id(cell)] = (self.spans.get(id(cell), (n, n))[0], n, n + 1)
            if not tied:
                if any(v == "on" for v in do.values()):
                    self.reads[id(cell)] = (cell, name)
                elif do:
                    self.ranges[id(cell)] = (cell, name)
            if stays:
                self.stays.setdefault(id(cell) if not tied else (cell.parent.title, cell.row if active[0].axis == "col" else cell.column), (cell, name))
        self._names(named, active)
        for ln in active:
            self._over(ln, olds[id(ln)][0])
        self._charts(charts, active)
        self._lists(active)
        for ln in active:
            for col in sorted(ln.plan.values(), key=lambda c: c.pos):
                self._fill(ln, col, labels)
            self._tables(ln, olds[id(ln)][0])
        for to in self.ended:                         # the terminal value, back over as many years as the last figure beside it
            text = _raw(to.value)
            new = _POWER.sub(lambda m: m[1] + f"{float(m[2]) + 1:g}" if {float(m[2]), float(m[2]) - .5, float(m[2]) + .5} & self.grown else m[0], text)
            if new != text:
                _put(to, new)
                self.counts[id(to)] = to
        self.ended = []
        for ln in active:
            for line in sorted((k for k, v in ln.kinds.items() if v == "tied" and k not in ln.heads), reverse=True):
                self._one_more_row(ln, line)
        for ln in active:
            ln.plan = {}
        return True

    # ---------------------------------------------------------------- a row for each period
    def _row_of(self, ln: Line, line: int, col: Col, d: int = 0) -> list | None:
        """The row belongs to the last period, as the one above it does to the period before: depreciation of the 2030 additions under that of the 2029 ones.
        [(piece, axis, which end, how far it moved)] from the row above to this one."""
        last = [c for c in ln.of(col.key) if c not in ln.plan.values()]
        if len(last) < 3:
            return None
        s, p = last[-1], last[-2]
        x, y = (ln.cell(k, s.pos + d) for k in (line, line - 1))
        f, g = (_raw(getattr(c, "value", None)) for c in (x, y))
        if line - 1 not in ln.kinds or not R._is_formula(f) or not R._is_formula(g) or f == g:
            return None
        a, z, out, own = pieces(g, ln.title), pieces(f, ln.title), [], False
        if not paired(a, z) or any(m != n for m, n in zip(a[::2], z[::2])):
            return None
        for i in range(1, len(z), 2):
            home = next((o for o in self.lines if o.title.casefold() == z[i].sheet.casefold() and o.axis == ln.axis), None)
            for axis in ("col", "row"):
                for n, (u, v) in enumerate(zip(a[i].ends(axis), z[i].ends(axis))):
                    if u[1] == v[1]:
                        continue
                    if axis == ln.axis and home is not None and home.hit(u[1]) and home.hit(v[1]):
                        if (home.hit(u[1])[0].end, home.hit(v[1])[0].end) != (p.end, s.end):
                            return None
                        own = True
                        out.append((i, axis, n, None))
                    elif v[1] - u[1] == 1:
                        out.append((i, axis, n, 1))
                    else:
                        return None
        return out if own else None

    def _one_more_row(self, ln: Line, line: int) -> None:
        """Where each period has a row of its own, the new one gets one, too, and the total takes it in."""
        new = max(ln.plan.values(), key=lambda c: c.end, default=None)
        moves = self._row_of(ln, line, ln.of(new.key)[-2]) if new else None
        if not moves:
            return
        o, ws = "row" if ln.axis == "col" else "col", ln.ws
        cells = [(p, c) for p in range(1, max(c.pos for c in ln.cols) + ln.offs[-1] + 1) for c in [ln.cell(line, p)] if getattr(c, "value", None) is not None]
        first = min((p for p, _ in cells if ln.hit(p)), default=0)
        up = min((c.pos for c in ln.cols if getattr(ln.cell(line - 1, c.pos), "value", None) is not None), default=first)
        s = ln.of(new.key)[-2]
        texts = {}
        for p, c in cells:
            if p < min(k.pos for k in ln.cols) and isinstance(c.value, str) and not R._is_formula(c.value) and _names_it([c.value], ln, s):
                texts[p] = P.text_on(c.value, s.at, new.at)
        label = self.label(ln.cell(line, s.pos))
        if not any(texts.values()):
            self.told.append(f"{ws.title}!{ln.where(line, s.pos)} ({label}) and the ones before it have a {'row' if o == 'row' else 'column'} for each period: check whether {_shown(new)} needs one")
            return
        try:
            _, said = R.shift(self.wb, ws, o, line + 1, 1)
        except Refused as e:
            self.told.append(f"{ws.title} has a line for each period up to {label}, and none could be put in for {_shown(new)}: {e}")
            return
        R.look_like_before(ws, o, line + 1, 1)
        self.told += [t for t in said if t not in self.told]
        for other in self.lines:
            if other.ws is ws:
                other.moved(o, line + 1, 1)
        ln.kinds[line + 1] = "tied"
        for p, c in cells:
            if first > up and first <= p <= first and ln.hit(p):
                continue                              # a staircase: each row begins a period later
            to = ln.make(line + 1, p)
            R.copy_style(c, to)
            text = _raw(c.value)
            if p in texts:
                to.value = texts[p] or c.value
            elif not R._is_formula(text):
                to.value = c.value
            elif isinstance(c.value, str):
                ps = pieces(text, ln.title)
                mv = moves if ln.hit(p) else []
                for i, axis, n, by in mv:
                    e = ps[i].ends(axis)[n]
                    home = next((x for x in self.lines if x.title.casefold() == ps[i].sheet.casefold() and x.axis == ln.axis), None)
                    e[1] = e[1] + by if by else (home.on(e[1]) if home else None) or e[1]
                to.value = text_of(ps)
            self.twin[id(to)] = c
            self.held.append(to)
        for w in self.wb.worksheets:                  # the total: SUM(C48:C52), C48+C49+...+C52
            for c in list(w._cells.values()):
                f = _raw(getattr(c, "value", None))
                if not R._is_formula(f) or id(c) in self.twin and w is ws and (c.row if o == "row" else c.column) == line + 1:
                    continue
                ps, done = pieces(f, w.title), False
                for i in range(len(ps) - 2, 0, -2):
                    r = ps[i]
                    if r.sheet.casefold() != ws.title.casefold():
                        continue
                    ends = r.ends(o)
                    if len(ends) == 2 and ends[1][1] == line and ends[0][1] < line:
                        ends[1][1] += 1
                        done = True
                    elif len(ends) == 1 and ends[0][1] == line and i >= 3 and ps[i - 1].strip() in ("+", ",") and ps[i - 2].sheet.casefold() == r.sheet.casefold() and \
                            [v for _, v in ps[i - 2].ends(o)] == [line - 1] and [v for _, v in ps[i - 2].ends(ln.axis)] == [v for _, v in r.ends(ln.axis)]:
                        more = r.copy()
                        more.ends(o)[0][1] += 1
                        ps[i + 1:i + 1] = [ps[i - 1], more]
                        done = True
                if done:
                    _put(c, text_of(ps))
        self.rows.append((ln.make(line + 1, cells[0][0]), o, next(iter(texts.values()))))

    def _lists(self, active: list) -> None:
        """Assumptions listed one under the other, a row for each year (Growth 2026, Growth 2027), that a row of the model reads one after the other: the list gets
        the new period, its typed figure carried."""
        seen, named = {}, {}
        for ln in active:
            for new in ln.plan.values():
                same = ln.of(new.key)
                k = same.index(new)
                if k < 2 or same[k - 1] in ln.plan.values():
                    continue
                for line, kind in ln.kinds.items():
                    if kind != "tied" or line in ln.heads:
                        continue
                    for d in ln.offs:
                        f, g = (_raw(getattr(ln.cell(line, c.pos + d), "value", None)) for c in (same[k - 2], same[k - 1]))
                        if not R._is_formula(f) or not R._is_formula(g) or f == g:
                            continue
                        a, z = pieces(f, ln.title), pieces(g, ln.title)
                        if not paired(a, z):
                            continue
                        for u, v in zip(a[::2], z[::2]):
                            for _, m, n in _pair_of_names(u, v):
                                to, x, y = _next_name(m, n), self._named_cell(m), self._named_cell(n)
                                if to and x and y and not self._named_cell(to) and x[0] == y[0]:
                                    for axis, i in (("row", 1), ("col", 2)):
                                        if y[i] - x[i] == 1 and x[3 - i] == y[3 - i] and not any(t.axis == axis and t.title == y[0] and t.hit(y[i]) for t in active):
                                            seen.setdefault((y[0].casefold(), axis, y[i]), self.label(ln.cell(line, same[k - 1].pos + d)))
                                            named.setdefault((y[0].casefold(), axis, y[i]), {})[to] = n
                        for u, v in zip(a[1::2], z[1::2]):
                            for axis in ("col", "row"):
                                x, y = u.ends(axis), v.ends(axis)
                                if len(x) == len(y) == 1 and y[0][1] - x[0][1] == 1 and u.sheet.casefold() == v.sheet.casefold() and [e[1] for e in u.ends(_OTHER[axis])] == [e[1] for e in v.ends(_OTHER[axis])]:
                                    if not any(t.axis == axis and t.title.casefold() == v.sheet.casefold() and t.hit(y[0][1]) for t in active):
                                        seen.setdefault((v.sheet.casefold(), axis, y[0][1]), self.label(ln.cell(line, same[k - 1].pos + d)))
        for (sheet, axis, at), reader_name in sorted(seen.items(), reverse=True):
            ws = next((w for w in self.wb.worksheets if w.title.casefold() == sheet), None)
            name = _next_name(_named(ws, axis, at - 1), _named(ws, axis, at)) if ws is not None else None
            if name and (_named(ws, axis, at + 1) == name or self._list_line(ws, axis, at, name, reader_name)):
                for to, like in named.get((sheet, axis, at), {}).items():
                    ps = pieces(next(d.attr_text for k, d in self.wb.defined_names.items() if k.casefold() == like.casefold()), None)
                    ps[1].ends(axis)[0][1] = at + 1
                    self.wb.defined_names[to] = DefinedName(to, attr_text=text_of(ps))
                    self.names[to] = f"{to} (new, {text_of(ps)})"

    def _named_cell(self, name: str) -> tuple | None:
        """(sheet, row, column) of a name of the workbook that stands for one cell."""
        d = next((d for k, d in self.wb.defined_names.items() if k.casefold() == name.casefold()), None)
        ps = pieces(d.attr_text, None) if d is not None and isinstance(d.attr_text, str) else []
        if len(ps) != 3 or ps[0].strip("=") or ps[2] or len(ps[1].r) != 1 or len(ps[1].c) != 1:
            return None
        ws = next((w for w in self.wb.worksheets if w.title.casefold() == ps[1].sheet.casefold()), None)
        return (ws.title, ps[1].r[0][1], ps[1].c[0][1]) if ws is not None else None

    def _list_line(self, ws, axis: str, at: int, name: str, reader_name: str) -> bool:
        def cell(line, p):
            return ws._cells.get((line, p) if axis == "row" else (p, line))
        spots = sorted({c.column if axis == "row" else c.row for c in ws._cells.values() if (c.row if axis == "row" else c.column) == at and c.value is not None})
        try:
            _, said = R.shift(self.wb, ws, axis, at + 1, 1)
        except Refused as e:
            self.told.append(f"{ws.title} lists a figure for each period up to {_named(ws, axis, at)}, and none could be put in for {name}: {e}")
            return False
        R.look_like_before(ws, axis, at + 1, 1)
        self.told += [t for t in said if t not in self.told]
        for other in self.lines:
            if other.ws is ws:
                other.moved(axis, at + 1, 1)
                h = other.hit(at) if other.axis == axis else None
                if h and other.on(at) is None and other.steps.get(h[0].key):              # Year 1, Year 2: a timeline of its own that ends here
                    by = other.steps[h[0].key]
                    other.cols.append(Col(at + 1, h[0].at._replace(end=h[0].at.end + by), h[0].end + by))
        first = True
        for p in spots:
            c, before = cell(at, p), cell(at - 1, p)
            to = ws.cell(at + 1, p) if axis == "row" else ws.cell(p, at + 1)
            R.copy_style(c, to)
            v = _raw(c.value)
            if isinstance(v, str) and not R._is_formula(v):
                to.value = name if first else v if v == getattr(before, "value", None) else None      # a source for one year is none for the next
                first = False
                continue
            if R._is_formula(v):
                ps = pieces(v, ws.title)
                for r in ps[1::2]:
                    if r.sheet.casefold() == ws.title.casefold():
                        for e in r.ends(axis):
                            e[1] += e[1] == at or e[1] == at - 1 and not e[0]
                to.value = text_of(ps)
            else:
                to.value = v
                self.carried[ws.title, axis, at + 1, p] = (name, v, [to])
            self.twin[id(to)] = c
            self.held.append(to)
        self._longer(ws, axis, at)
        self.rows.append((next(iter(c for c in ws._cells.values() if (c.row if axis == "row" else c.column) == at + 1)), axis, f"{name}, read by {reader_name}" if reader_name else name))
        return True

    def _longer(self, ws, axis: str, at: int) -> None:
        """Ranges that ran over the lines of a list to its last one take in the new one."""
        for w in self.wb.worksheets:
            for c in list(w._cells.values()):
                f = _raw(getattr(c, "value", None))
                if not R._is_formula(f):
                    continue
                ps, done = pieces(f, w.title), False
                for r in ps[1::2]:
                    ends = r.ends(axis)
                    if r.sheet.casefold() == ws.title.casefold() and len(ends) == 2 and ends[1][1] == at and ends[0][1] < at and _alike(_named(ws, axis, ends[0][1]), _named(ws, axis, at)):
                        ends[1][1] += 1
                        done = True
                if done:
                    _put(c, text_of(ps))
                    self.ranges[id(c)] = (c, self.label(c))

    def _counted(self, text: str, n: int, where: str) -> str:
        """=SUM(B7:D7)/3 divides by the number of periods it adds up."""
        new = re.sub(rf"(?<=\))(\s*/\s*){n}(?![\d.])", rf"\g<1>{n + 1}", text)
        if new != text:
            self.told.append(f"{where} divided a sum over the periods by {n}, typed, and divides it by {n + 1} now")
        return new

    def _names(self, named: list, active: list) -> None:
        for d, k, (do, stays, *_) in named:
            if do:
                d.attr_text = text_of(act_on(pieces(d.attr_text, None), do, active))
                self.names[k] = f"{k} ({d.attr_text})"
            elif stays:
                self.names[k] = f"{k} still means {d.attr_text}, because its name says the period"

    def _chart_plans(self, active: list) -> list:
        """[(reference of a chart, what it does)]: its series and headings go on with the periods, or show as many of them as before, by the rule of every other range."""
        out = []
        for ws, _, part in R._all_charts(self.wb):
            title, plans, acts = _chart_title(part), [], {}
            for ref in R._chart_refs(part):
                ps = pieces(ref.f, None)
                for i in range(1, len(ps), 2):
                    ln = _finds(ps[i], active)
                    along = ps[i].ends(ln.axis) if ln is not None else []
                    h = ln.hit(along[1][1]) if len(along) == 2 else None
                    if h and along[0][1] < along[1][1] and ln.kind == "cal" and h[0].key == ln.fine and ln.is_last(along[1][1]) and h[0] is not ln.last and not (title and _names_it([title], ln, h[0])):
                        self._ask(f"the chart {title!r} on {ws.title}" if title else f"a chart on {ws.title}", [f"ends with {ln.shown(h[0])} and doesn't show the new period, because a total stands between them"])
                    if len(along) == 2 and along[0][1] < along[1][1] and ln.at_end(along[1][1]):
                        plans.append((ref, i, (id(ln), along[0][1], along[1][1])))
                        over = ps[i].ends("row" if ln.axis == "col" else "col")
                        if over[0][1] not in ln.heads:
                            acts.setdefault(plans[-1][2], _range(ln, ps, i, along[0][1], along[1][1], [title] if title else [], None))
                            if acts[plans[-1][2]][1] and ln.kind != "cal" or ln.last.at.span == 12 and acts[plans[-1][2]][1]:
                                acts[plans[-1][2]] = "end", ""        # a chart of years shows one more
            for key in {k for *_, k in plans}:
                act, ask = acts.get(key, ("end", ""))
                if ask and act:
                    self._ask(f"the chart {title!r} on {ws.title}" if title else f"a chart on {ws.title}", [ask])
            byref: dict = {}
            for ref, i, key in plans:
                act = acts.get(key, ("end", ""))[0]
                if act:
                    byref.setdefault(id(ref), (ref, {}))[1][i] = act
            out += byref.values()
        return out

    def _charts(self, plans: list, active: list) -> None:
        for ref, do in plans:
            ref.f = text_of(act_on(pieces(ref.f, None), do, active))

    def _over(self, ln: Line, old: int) -> None:
        """Colour rules, drop-downs, the filter, the print area and merged headings that ended on the last period end on the new one."""
        from openpyxl.cell.cell import MergedCell
        from openpyxl.worksheet.cell_range import MultiCellRange
        ws, to = ln.ws, ln.last.pos + ln.offs[-1]
        o = "row" if ln.axis == "col" else "col"

        def longer(ref, anywhere=False):
            out = []
            for piece in str(ref).replace("$", "").split():
                box = list(R._box(piece))
                a, z = R._side(piece, ln.axis)
                x, y = R._side(piece, o)
                if z == old and (anywhere or any(x <= k <= y for k in ln.kinds)):
                    box[2 if ln.axis == "col" else 3] = to
                    piece = f"{R.name_of('col', box[0])}{box[1]}:{R.name_of('col', box[2])}{box[3]}"
                out.append(piece)
            return " ".join(out)

        def fixed(text, host):
            """A range with a $ on both ends that ends there."""
            ps = pieces(text, host)
            do = {}
            for i in range(1, len(ps), 2):
                if _finds(ps[i], [ln]) is not None:
                    ends = ps[i].ends(ln.axis)
                    if len(ends) == 2 and ends[0][0] and ends[1][0] and ends[1][1] == old and ends[0][1] < old:
                        ends[1][1] = to
                        do[i] = 1
            return text_of(ps) if do else text
        for w in self.wb.worksheets:
            for cf in w.conditional_formatting:
                for rule in cf.rules:
                    rule.formula = [fixed(f, w.title) if isinstance(f, str) else f for f in rule.formula or []]
            for dv in w.data_validations.dataValidation:
                for k in ("formula1", "formula2"):
                    if isinstance(getattr(dv, k), str) and "!" in getattr(dv, k) + ("" if w is not ws else "!"):
                        setattr(dv, k, fixed(getattr(dv, k), w.title))
        R._set_colours(ws, [(longer(cf.sqref), r) for cf in ws.conditional_formatting for r in cf.rules])
        for dv in ws.data_validations.dataValidation:
            dv.sqref = MultiCellRange(longer(dv.sqref))
        if ws.auto_filter.ref:
            ws.auto_filter.ref = longer(ws.auto_filter.ref)
        if ws.print_area:
            parts = [p.rpartition("!")[2] for p in re.split(r",(?=(?:[^']*'[^']*')*[^']*$)", str(ws.print_area))]
            ws.print_area = [longer(p, True) for p in parts]
        for m in list(ws.merged_cells.ranges):
            lo, hi, x = (m.min_col, m.max_col, m.min_row) if ln.axis == "col" else (m.min_row, m.max_row, m.min_col)
            if hi != old or lo == hi or x > max(ln.kinds):
                continue
            if len(ln.offs) > 1 and lo >= old - ln.offs[-1] + ln.offs[0]:
                for c in ln.plan.values():            # May over its own actual, budget and variance: the new period gets a heading of its own, as wide
                    a, z = lo - old + ln.offs[-1] + c.pos, c.pos + ln.offs[-1]
                    box = (m.min_row, a, m.max_row, z) if ln.axis == "col" else (a, m.min_col, z, m.max_col)
                    inside = [ws._cells.get((i, j)) for i in range(box[0], box[2] + 1) for j in range(box[1], box[3] + 1)]
                    if all(getattr(y, "value", None) is None and type(y).__name__ != "MergedCell" for y in inside[1:]):
                        ws.merge_cells(start_row=box[0], start_column=box[1], end_row=box[2], end_column=box[3])
                continue
            head = P.read(getattr(ws._cells.get((m.min_row, m.min_col)), "value", None))
            if head is not None and x < min(ln.heads) and any(c.at.end > head.end for c in ln.plan.values()):
                continue                              # 2026 over its quarters: the first one of 2027 is not under it
            if any(getattr(ln.cell(k, p), "value", None) is not None for k in range(x, (m.max_row if ln.axis == "col" else m.max_col) + 1) for p in range(old + 1, to + 1)):
                continue
            ws.merged_cells.ranges.discard(m)             # a set that knows its ranges by their corners
            if ln.axis == "col":
                m.max_col = to
            else:
                m.max_row = to
            ws.merged_cells.ranges.add(m)
            for r in range(m.min_row, m.max_row + 1):
                for c in range(m.min_col, m.max_col + 1):
                    if (r, c) != (m.min_row, m.min_col) and type(ws._cells.get((r, c))).__name__ != "MergedCell":
                        ws._cells[r, c] = MergedCell(ws, r, c)

    def _tables(self, ln: Line, old: int) -> None:
        """An Excel table that ended with the last period takes the new one in."""
        from openpyxl.worksheet.table import TableColumn
        to = ln.last.pos + ln.offs[-1]
        for tab in ln.ws.tables.values():
            c0, r0, c1, r1 = R._box(tab.ref)
            if (c1 if ln.axis == "col" else r1) != old or not any((r0 <= k <= r1) if ln.axis == "col" else (c0 <= k <= c1) for k in ln.kinds):
                continue
            if ln.axis == "col":
                for c in range(old + 1, to + 1):
                    head = ln.ws.cell(r0, c)
                    if tab.headerRowCount != 0 and not isinstance(head.value, str):
                        head.value = str(head.value) if head.value is not None else f"Column{c - c0 + 1}"
                    tab.tableColumns.append(TableColumn(id=max(x.id for x in tab.tableColumns) + 1, name=str(head.value)))
                c1 = to
            elif not tab.totalsRowCount:
                r1 = to
            tab.ref = f"{R.name_of('col', c0)}{r0}:{R.name_of('col', c1)}{r1}"
            if tab.autoFilter is not None:
                tab.autoFilter.ref = tab.ref

    # ---------------------------------------------------------------- the figures of the new period
    def _fill(self, ln: Line, new: Col, labels: dict) -> None:
        same = ln.of(new.key)
        s = same[-2]
        for line, kind in list(ln.kinds.items()):
            for d in ln.offs:
                src = ln.cell(line, s.pos + d)
                if src is None or type(src).__name__ == "MergedCell" and line not in ln.heads:
                    if line < min(ln.heads):
                        self._banner(ln, line, s, new, d)
                    elif src is None and kind == "tied" and len(same) > 3:
                        self._still_to_come(ln, line, same, new, d)
                    continue
                to = ln.make(line, new.pos + d)
                if type(to).__name__ == "MergedCell":
                    continue
                R.copy_style(src, to)
                self.held.append(to)
                self.twin[id(to)] = src
                if line in ln.heads and d == 0:
                    to.value = self._heading(ln, line, s, new, src)
                elif line in ln.heads and isinstance(src.value, str) and not R._is_formula(src.value) and P.named_in(src.value):
                    around = [x.value for c in ln.cols if (x := ln.cell(line, c.pos + d)) is not None and isinstance(x.value, str)]
                    to.value = P.text_on(src.value, s.at, new.at, around) or src.value
                elif line < min(ln.heads) and line not in ln.beside:
                    self._banner(ln, line, s, new, d)
                elif kind == "last":
                    self._last_only(ln, line, s, new, d, src, to)
                elif kind == "tied":
                    self._figure(ln, line, same, new, d, to)

    def _heading(self, ln: Line, line: int, s: Col, new: Col, src):
        v, step = src.value, new.at.end - s.at.end
        if R._is_formula(_raw(v)):
            return self.carry(ln, line, ln.of(new.key), new, 0)
        if isinstance(v, (_dt.date, _dt.datetime)):
            return P.date_on(v, days=step) if new.at.kind == "day" else P.date_on(v, months=step)
        if isinstance(v, (int, float)):
            return v + (step // 12 if new.at.kind == "cal" else step)
        around = [x.value for c in ln.cols if (x := ln.cell(line, c.pos)) is not None and isinstance(x.value, str)]
        got = P.text_on(v, s.at, new.at, around) if isinstance(v, str) else None
        if got is None and isinstance(v, str) and new.at.kind == "cal" and new.at.year == s.at.year + 1 and s.at.end == 12:
            got = P.text_on(v, s.at._replace(end=12), new.at._replace(end=new.at.month), around)
        if got is None:
            raise Refused(f"it isn't clear how the heading {str(v)[:40]!r} in {src.coordinate} on {ln.title} goes on")
        return got

    def _banner(self, ln: Line, line: int, s: Col, new: Col, d: int) -> None:
        """A row over the headings: the year over its quarters, Actual and Forecast."""
        if d or ln.cell(line, new.pos) is not None and type(ln.cell(line, new.pos)).__name__ == "MergedCell":
            return
        src = next((c for p in range(s.pos, min(c.pos for c in ln.cols) - 1, -1) for c in [ln.cell(line, p)] if c is not None and getattr(c, "value", None) is not None), None)
        if src is None:
            return
        v, w = src.value, P.read(src.value)
        each = ln.on(s.pos, -1) is not None and getattr(ln.cell(line, ln.on(s.pos, -1)), "value", None) == getattr(ln.cell(line, s.pos), "value", None) == v
        goes = w is not None and w.kind == new.at.kind == "cal" and new.at.end > w.end and new.at.end - w.end <= w.span
        if goes:
            nxt = w._replace(end=w.end + w.span)
            v = v + w.span // 12 if isinstance(v, int) else P.date_on(v, months=w.span) if isinstance(v, _dt.date) else P.text_on(v, w, nxt)
        if (goes or each) and v is not None:
            to = ln.make(line, new.pos)
            R.copy_style(src, to)
            to.value = v

    def _last_only(self, ln: Line, line: int, s: Col, new: Col, d: int, src, to) -> None:
        """A figure only the last period has: a terminal value goes along with the end; a typed one stays and is named."""
        name = self.label(src) or ""
        v = _raw(src.value)
        year_end = ln.kind == "cal" and new.at.span < 12 and s.at.month == 12
        before = self.beside(ln, line, s, s.pos + d, -1)
        zero = before is not None and before.value == 0
        if not R._is_formula(v) and zero and not year_end and id(src) not in self.stays and v == 1:          # the flag of the year of the sale
            to.value, src.value = 1, 0
            self.meant.add(id(src))
            self.reads[id(to)] = (to, name or "the end")
            self.before[id(to)] = self.before.get(id(src))
            return
        if zero and not R._is_formula(v) and isinstance(v, (int, float)):
            to.value = 0
        if not R._is_formula(v) or id(src) in self.stays or year_end:
            if v is not None and d == 0:
                self.stays.setdefault(id(src), (src, name))
            return
        to.value = src.value
        if not isinstance(to.value, str):
            to.value.ref = to.coordinate
        src.value = 0 if zero else None
        self.meant.add(id(src))
        self.ended.append(to)
        self.reads.pop(id(src), None)
        self.reads[id(to)] = (to, name or "the end")
        self.before[id(to)] = self.before.get(id(src))

    def _signs(self, ln: Line, line: int, cols: list, d: int) -> list:
        """What each period of a row holds, so far as its pattern goes: "" for nothing, "typed", or its formula counted from where it stands."""
        out = []
        for c in cols:
            cell = ln.cell(line, c.pos + d)
            v = _raw(getattr(cell, "value", None))
            if v is None:
                out.append("")
            elif not R._is_formula(v):
                out.append("typed")
            else:
                ps = pieces(v, ln.title)
                for p in ps[1::2]:
                    for axis, here in (("col", cell.column), ("row", cell.row)):
                        for e in p.ends(axis):
                            e[1] = e[1] if e[0] else 500 + e[1] - here
                out.append(repr([p if isinstance(p, str) else (p.sheet, p.c, p.r) for p in ps]))
        return out

    def _lag(self, ln: Line, line: int, same: list, d: int) -> int:
        """How many periods back the new one takes after: 1, or the length of a season the row shows twice (a dividend every fourth quarter)."""
        if ln.kind != "cal" or same[0].at.span >= 12 or len({c.key for c in ln.cols}) > 1:
            return 1
        old = self._signs(ln, line, same[:-1], d)
        n = len(old)
        if n < 4 or len(set(old[1:])) == 1:
            return 1
        for lag in (2, 3, 4, 6, 12):
            if n >= 2 * lag - (lag > 6) and n - lag >= 2 and all(old[k] == old[k - lag] for k in range(lag + 1, n)) and len(set(old[-lag:])) > 1 and (old[lag] == old[0] or lag + 1 < n - 1):
                return lag
        return 1

    def _figure(self, ln: Line, line: int, same: list, new: Col, d: int, to) -> None:
        lag = self._lag(ln, line, same, d)
        s, p = same[-1 - lag], same[-1 - 2 * lag] if len(same) > 2 * lag else None
        src, prev = ln.cell(line, s.pos + d), ln.cell(line, p.pos + d) if p is not None else None
        v, was = _raw(getattr(src, "value", None)), _raw(getattr(prev, "value", None))
        if v in (None, 0) and not isinstance(v, bool) and self._still_to_come(ln, line, same, new, d):
            to.value = v
            return
        if v is None:
            return
        if R._is_formula(v):
            to.value = self.carry(ln, line, same, new, d, lag)
            return
        if isinstance(v, bool):
            to.value = v
        elif isinstance(v, (_dt.date, _dt.datetime)):
            months = (v.year - was.year) * 12 + v.month - was.month if isinstance(was, _dt.date) else 0
            step = new.at.end - s.at.end if ln.kind == "cal" else 0
            to.value = P.date_on(v, months=months) if months and months == step else v
        elif isinstance(v, str):
            w = P.read(v)
            if w is not None and w.kind == s.at.kind and w.end == s.at.end and w.span == s.at.span:
                to.value = P.text_on(v, s.at, new.at)
            elif v == was or len(same) == 2:
                to.value = v
        else:
            seen = [_raw(getattr(ln.cell(line, c.pos + d), "value", None)) for c in same[:-1]]
            nums = [x for x in seen if isinstance(x, (int, float)) and not isinstance(x, bool)]
            part = _part_of(ln, same[:-1], seen, new)
            if part is not None:                      # the year, the quarter or the month of its heading, typed
                to.value = part
                return
            counts = len(nums) >= 3 and all(z - a == 1 for a, z in zip(nums, nums[1:])) and (nums[0] in (0, .5, 1) or s.at.kind == "cal" and v == s.at.year)
            to.value = v + 1 if counts else v
            if counts and not W.step(self.label(src)):
                self.counted.setdefault((ln.title, ln.axis, line, d), (self.label(src), []))[1].append(to)
            if not counts:
                self.carried.setdefault((ln.title, ln.axis, line, d), (self.label(src), v, []))[2].append(to)
                self.carried[ln.title, ln.axis, line, d] = (self.label(src) or self.carried[ln.title, ln.axis, line, d][0], v, self.carried[ln.title, ln.axis, line, d][2])

    def _still_to_come(self, ln: Line, line: int, same: list, new: Col, d: int) -> bool:
        """What each period says of those after it, =SUM(D2:$F2) for the repayments still due: the last one had none after it, so it held 0 or nothing, and the one
        before perhaps only =E2. They take the formula of the others now."""
        old = same[:-1]
        cells = [ln.cell(line, c.pos + d) for c in old]
        fs = [_raw(getattr(c, "value", None)) for c in cells]
        first = next((k for k in range(len(fs) - 2) if R._is_formula(fs[k]) and R._is_formula(fs[k + 1]) and paired(pieces(fs[k], ln.title), pieces(fs[k + 1], ln.title))), None)
        if first is None:
            return False
        a, z, todo = pieces(fs[first], ln.title), pieces(fs[first + 1], ln.title), []
        ahead = [i for i in range(1, len(z), 2) if z[i].sheet.casefold() == ln.title.casefold() and len(z[i].ends(ln.axis)) == 2 and z[i].ends(ln.axis)[0][1] > old[first + 1].pos + ln.offs[-1]
                 and z[i].ends(ln.axis)[1][1] in (new.pos + ln.offs[-1], new.pos)]
        if not ahead:
            return False
        for k in range(first + 2, len(old)):
            went = self._forward(ln, a, z, old[k - 2], old[k - 1], old[k])
            text, last = text_of(went), k == len(old) - 1
            if fs[k] != text:
                own = pieces(fs[k], ln.title) if R._is_formula(fs[k]) else None
                if not last and not (own is not None and len(own) == 3 and len(went) == 3 and own[1].ends(ln.axis) == went[1].ends(ln.axis)[:1]):
                    return False
                todo.append((k, text))
            a, z = z, went
        for k, text in todo:
            to = ln.make(line, old[k].pos + d)
            if cells[k] is None:
                R.copy_style(cells[k - 1], to)
            to.value = text
            self.held.append(to)
        return bool(todo)

    # ---------------------------------------------------------------- a formula one period on
    def carry(self, ln: Line, line: int, same: list, new: Col, d: int, lag: int = 1):
        k = same.index(new)
        s, p = same[k - lag], same[k - 2 * lag] if k >= 2 * lag else None
        src, prev = ln.cell(line, s.pos + d), ln.cell(line, p.pos + d) if p is not None else None
        v = src.value
        text, was = _raw(v), _raw(getattr(prev, "value", None))
        ps = pieces(text, ln.title)
        ws_ = pieces(was, ln.title) if R._is_formula(was) else None
        good = paired(ws_, ps)
        if ws_ is not None and lag == 1:
            o = same[k - 3] if k >= 3 else None
            first = _raw(getattr(ln.cell(line, o.pos + d), "value", None)) if o is not None else None
            before = pieces(first, ln.title) if R._is_formula(first) else None
            went = self._forward(ln, before if paired(before, ws_) else None, ws_, o, p, s)
            there, to = text_of(went), ln.make(line, new.pos + d)
            signs = self._signs(ln, line, same[:-1], d)
            if there != text and paired(before, ws_) and (self._ahead(went, new) or not good and len(text) > len(there) and _inside(there, text)):
                _put(src, there)                      # the last one was written as the end: the pattern goes on, and the end moves
                self.reads[id(to)] = (to, self.label(src))
                good = False
            elif there == text or before is None:
                pass
            elif signs[-1] in signs[:-1]:             # built like others: it is the one before it that isn't
                good = False
            elif good and signs[-2] in signs[:-2]:    # the last one reads something else than all the others
                self.told.append(f"{self.say(src, self.label(src))} doesn't read what the periods before it read, and the new one goes on from those: check which is right")
                ps, s, good = ws_, p, False
            elif not good:
                self.told.append(f"{self.say(src, self.label(src))} isn't built like the periods before it, and the new one goes on from it: check that it should")
        new_text = text_of(self._forward(ln, ws_ if good else None, ps, p, s, new, src))
        if isinstance(v, str):
            return new_text
        w = copy.copy(v)
        w.text, w.ref = new_text, f"{R.name_of('col', new.pos + d)}{line}" if ln.axis == "col" else f"{R.name_of('col', line)}{new.pos + d}"
        return w

    def _ahead(self, ps: list, new: Col) -> bool:
        return any(any(new.pos == e[1] and x.title.casefold() == r.sheet.casefold() for x in self.group for e in r.ends(x.axis) if x.last.end == new.end and x.hit(e[1])) for r in ps[1::2])

    def _forward(self, ln: Line, ws_: list | None, ps: list, p: Col | None, s: Col, new: Col, src=None) -> list:
        """The pieces of the formula of period s for period `new`. ws_: those of period p, built the same way: what didn't move between the two stays."""
        out = [x.copy() if isinstance(x, Ref) else x for x in ps]
        step = ln.of(s.key).index(new) - ln.of(s.key).index(s)
        for i, ref in enumerate(out):
            was = ws_[i] if ws_ is not None else None
            if isinstance(ref, str):
                if was is not None:
                    names, text = {str(k).casefold() for w in (self.wb, *self.wb.worksheets) for k in w.defined_names} if _pair_of_names(was, ref) else (), ref
                    for (x, y), a, b in reversed(_pair_of_names(was, ref)):
                        to = _next_name(a, b)
                        if to and to.casefold() in names:
                            text = text[:x] + to + text[y:]
                        elif src is not None:
                            self.told.append(f"{b} is the last there is for {self.say(src, self.label(src))}, so the new period reads it, too")
                    out[i] = _counts_on(was, text, s, new, self.grown if src is not None else None)
                continue
            for axis in ("col", "row"):
                for n, e in enumerate(ref.ends(axis)):
                    old = was.ends(axis)[n][1] if was is not None else None
                    if old == e[1] or old is None and (e[0] or axis != ln.axis):
                        continue
                    e[1] = self._place(ln, ref, axis, e[1], old, s, new, step, src)
        return out

    def _place(self, ln: Line, ref: Ref, axis: str, at: int, old: int | None, s: Col, new: Col, step: int, src) -> int:
        """Where one end of a reference points one period on."""
        o = "row" if axis == "col" else "col"
        for x in self.lines:
            if x.axis != axis or x.title.casefold() != ref.sheet.casefold() or not x.hit(at):
                continue
            over = ref.ends(o)
            if over and not any(over[0][1] <= k <= over[-1][1] for k in x.kinds):
                continue
            col, d = x.hit(at)
            was = x.hit(old) if old is not None else None
            if x.kind == ln.kind:
                go = col.end - was[0].end if was and was[0].key == col.key else new.end - s.end
                to = x.find(col.key, col.end + go)
                if to is not None:
                    return to.pos + d
            else:
                go = x.of(col.key).index(col) - x.of(col.key).index(was[0]) if was and was[0].key == col.key else step
                to = x.on(at, go)
                if to is not None:
                    return to
            if src is not None:
                self.told.append(f"{ref.sheet}!{str(ref).rpartition('!')[2].replace('$', '')} is the last there is for {self.say(src, self.label(src))}, so the new period reads it, too")
            return at
        if old is not None:
            to = at + at - old
        elif ref.sheet.casefold() == ln.title.casefold() and at < min(c.pos for c in ln.cols):
            return at
        else:
            to = at + new.pos - s.pos
        ws = next((w for w in self.wb.worksheets if w.title.casefold() == ref.sheet.casefold()), None)
        over = ref.ends(o)
        if ws is not None and old is not None and to > 0:
            want = _next_name(_named(ws, axis, old), _named(ws, axis, at))
            if want is None and _named(ws, axis, at) and _named(ws, axis, to) or want and _named(ws, axis, to) != want:
                if src is not None:
                    self.told.append(f"{ref.sheet}!{str(ref).rpartition('!')[2].replace('$', '')} is the last there is for {self.say(src, self.label(src))}, so the new period reads it, too")
                return at
        if ws is not None and over and src is not None and ref.sheet.casefold() != ln.title.casefold():
            k = over[0][1]
            there = ws._cells.get((k, to) if axis == "col" else (to, k))
            if getattr(there, "value", None) is None and to > 0:
                self.told.append(f"{ref.sheet}!{str(ref).rpartition('!')[2].replace('$', '')} is the last there is for {self.say(src, self.label(src))}, so the new period reads it, too")
                return at
        return max(1, to)


_OTHER = {"col": "row", "row": "col"}


def _chart_title(part) -> str:
    """The words typed over a chart."""
    rich = getattr(getattr(getattr(part, "title", None), "tx", None), "rich", None)
    return "".join(str(getattr(r, "t", "") or "") for p in getattr(rich, "p", None) or [] for r in getattr(p, "r", None) or []).strip()


def _named(ws, axis: str, line: int) -> str:
    """What the first cell with words calls a row (column) of a list."""
    if line < 1:
        return ""
    got = sorted((c.column if axis == "row" else c.row, c.value) for c in ws._cells.values()
                 if (c.row if axis == "row" else c.column) == line and isinstance(c.value, str) and not R._is_formula(c.value) and c.value.strip())
    return got[0][1].strip() if got else ""


def _alike(a: str, z: str) -> bool:
    """Two names that differ only in their numbers."""
    return bool(a and z) and re.sub(r"\d+", "0", a) == re.sub(r"\d+", "0", z)


def _next_name(a, z) -> str | None:
    """What comes after two names in a list: Growth 2026, Growth 2027, then Growth 2028. None where they aren't one after the other."""
    if not isinstance(a, str) or not isinstance(z, str) or a == z:
        return None
    x, y = P.named_in(a), P.named_in(z)
    if len(x) == len(y) == 1 and x[0].kind == y[0].kind == "cal" and x[0].span == y[0].span == y[0].end - x[0].end:
        new = P.text_on(z, y[0], y[0]._replace(end=2 * y[0].end - x[0].end), [a])
        if new and P.text_on(a, x[0], y[0], [z]) == z:
            return new
    if not _alike(a, z):
        return None
    m, n = list(re.finditer(r"\d+", a)), list(re.finditer(r"\d+", z))
    out, at = [], 0
    for i, k in zip(m, n):
        if int(k[0]) - int(i[0]) not in (0, 1):
            return None
        out += [z[at:k.start()], P._digits(2 * int(k[0]) - int(i[0]), k[0])]
        at = k.end()
    return "".join(out) + z[at:]


def _part_of(ln: Line, cols: list, seen: list, new: Col):
    """A typed row that says the year, the quarter or the month of each heading: what it says of the new one, or None."""
    if ln.kind != "cal" or len(cols) < 2 or any(isinstance(x, bool) or not isinstance(x, (int, float)) for x in seen):
        return None
    off = S.year_end(ln)
    for part in (lambda c: (c.at.end - 1) // 12, lambda c: (c.at.end - 1 - off) // 12 + 1, lambda c: (c.at.end - 1) % 12 // 3 + 1, lambda c: (c.at.end - 1) % 12 + 1):
        if [part(c) for c in cols] == seen and (seen[0] > 1900 or len(set(seen)) > 2):
            return part(new)
    return None


def _put(cell, text: str) -> None:
    if isinstance(cell.value, str):
        cell.value = text
    else:
        cell.value.text = text


def _inside(less: str, more: str) -> bool:
    """The usual formula, with something more for the end: =E20 in =E20+Returns!B5."""
    a = less.lstrip("=")
    return bool(re.search(rf"(?<![\w$!.:]){re.escape(a)}(?![\w$:(.])", more))


def _counts_on(was: str, now: str, s: Col, new: Col, grown: set | None = None) -> str:
    """Numbers and texts between the references: ^1, ^2 goes on to ^3, and "2026", "2027" to "2028"; anything else stays."""
    a, z = _TOKENS.split(was), _TOKENS.split(now)
    for i in range(1, len(z), 2):
        if a[i] == z[i]:
            continue
        x, y = a[i].strip('"[]'), z[i].strip('"[]')
        if re.fullmatch(r"\d+(\.\d+)?", x) and re.fullmatch(r"\d+(\.\d+)?", y) and z[i][0] not in '"[':
            if float(y) - float(x) == 1:
                z[i] = f"{float(y) + 1:g}"
                if grown is not None and z[i - 1].rstrip(" (-").endswith("^"):
                    grown.add(float(y))
        elif (w := P.read(y)) is not None and w.kind == s.at.kind and w.end == s.at.end and (got := P.text_on(y, w, w._replace(end=w.end + new.at.end - s.at.end))):
            z[i] = z[i].replace(y, got)
    return "".join(z)


# ------------------------------------------------------------------------------------------------ checks, and numbers that count the periods
def _verdicts(b: Book, values: dict) -> dict:
    """{id of the cell: whether the check holds} of every check that asks whether two figures tie."""
    from engines.sheets import shake
    out = {}

    def flag(x) -> bool:
        """=IF(E1=MAX(B1:E1),1,0), the year of the sale: the cells beside it ask the same and the answer is no, so a yes is no check that holds."""
        for step in ((0, -1), (0, 1), (-1, 0), (1, 0)):
            r, c = x.r + step[0], x.c + step[1]
            while (y := b.cells.get((x.sheet, r, c))) is not None and y.f and _same_build(x, y):
                w = values.get(y.key)
                if w in (0, False) and not is_error(w):
                    return True
                r, c = r + step[0], c + step[1]
        return False
    for x in b.formulas:
        cell = b.wb[x.sheet]._cells.get((x.r, x.c))
        if cell is None or x.key not in values:
            continue
        v = values[x.key]
        if is_error(v):
            continue
        if shake.is_gap(b, x):
            out[id(cell)] = isinstance(v, (int, float)) and abs(v) < max(.005, 1e-7 * max((abs(y.v) for y in b.reads(x) if y.num), default=0))
        elif is_check(x) or shake._one_zero(x):
            says = verdict(v) if not isinstance(v, (int, float)) or isinstance(v, bool) else bool(v)
            named = W._has(b.name(x), W.CHECK) or W._has(x.sheet, W.CHECK)
            if says is not None and (named or ties(b.wb, x.f, x.sheet)) and (named or isinstance(v, str) or not flag(x)):
                out[id(cell)] = says
    return out


def _same_build(x, y) -> bool:
    """Two formulas are one, copied."""
    a, z = pieces(x.f, x.sheet), pieces(y.f, y.sheet)
    return paired(a, z) and all(p == q if isinstance(p, str) else [e[1] - (0 if e[0] else x.c) for e in p.c] == [e[1] - (0 if e[0] else y.c) for e in q.c]
                                and [e[1] - (0 if e[0] else x.r) for e in p.r] == [e[1] - (0 if e[0] else y.r) for e in q.r] for p, q in zip(a, z))


_NTH = {"POWER": (1,), "PV": (1,), "FV": (1,), "PMT": (1,), "RRI": (0,), "RATE": (0,), "IPMT": (2,), "PPMT": (2,), "CUMIPMT": (1,), "CUMPRINC": (1,), "SLN": (2,), "PDURATION": ()}


def _count_spots(t: tuple, role: str = "") -> list:
    """[(what it does, node)] of the typed numbers and single cells that can count periods: a power or the term of a loan ("power"), what something is divided by
    ("under"), what it is multiplied with ("times")."""
    if t[0] in "nr":
        return [(role, t)] if role else []
    if role == "power" and t[0] == "o" and t[1] in "+-" and t[2][0] == t[3][0] == "n":             # 2028-2025
        return [(role, ("n", t[2][1] + (t[3][1] if t[1] == "+" else -t[3][1])))]
    if t[0] == "u":
        return _count_spots(t[2], role)
    if t[0] == "o":
        if t[1] == "^":
            return _count_spots(t[2]) + _count_spots(t[3], "power")
        if t[1] in "*/":
            return _count_spots(t[2], role or "times") + _count_spots(t[3], role if role == "power" else "under" if t[1] == "/" else "times")
        return _count_spots(t[2], role if role == "power" else "") + _count_spots(t[3], role if role == "power" else "")
    if t[0] == "f":
        return [s for k, a in enumerate(t[2]) for s in _count_spots(a, "power" if k in _NTH.get(t[1], ()) else "")]
    return []


_POWER = re.compile(r"(\^\s*\(?\s*-?\s*)(\d+(?:\.\d+)?)(?=\s*(?:[-+*/),;&<>=]|$))")


def _raise_counts(text: str, counts: set, only_power: bool) -> str:
    """The formula with a typed number of periods raised by one: ^(1/5), )/5 or, where only_power is off, any number that stands alone."""
    if only_power:
        return re.sub(r"(\^\s*\(\s*1\s*/\s*)(\d+)(?=\s*\))", lambda m: m[1] + str(int(m[2]) + (int(m[2]) in counts)), text)
    parts = _TOKENS.split(text)
    for i in range(1, len(parts), 2):
        if parts[i].isdigit() and int(parts[i]) in counts:
            parts[i] = str(int(parts[i]) + 1)
    return "".join(parts)


class _More:
    """The parts of a Roll that come after the new periods are in."""

    def gaps(self) -> dict:
        """{id of a cell: how many periods lie between the two figures of one row that it takes a yearly growth of}, where the number is typed: 4 for (I5/E5)^(1/4)."""
        out = {}
        for x in self.b.formulas:
            if not _count_powers(x.f) or self.home(x, self.group):
                continue
            rows: dict = {}
            for n in x.refs:
                y = self.b.cells.get(n[1:4]) if n[0] == "r" and not n[7] else None
                for _ in range(4):
                    if y is None or y.link is None or self.home(y, self.group):
                        break
                    y = self.b.cells.get(y.link[1:4])
                h = self.home(y, self.group) if y is not None else None
                if h:
                    rows.setdefault((id(h[0]), h[1], h[2].key), set()).add(h[0].of(h[2].key).index(h[2]))
            far = {max(v) - min(v) for v in rows.values() if len(v) == 2}
            if len(far) == 1:
                out[id(self.wb[x.sheet]._cells[x.r, x.c])] = far.pop()
        return out

    def rooted(self, before: dict) -> bool:
        """A typed number of years that was the distance between the two figures is the distance still."""
        done, now = False, self.gaps()
        self.paired = set(now)
        for key, far in before.items():
            cell, to = self.cells.get(key), now.get(key)
            text = _raw(getattr(cell, "value", None))
            if to is None or to == far or not R._is_formula(text):
                continue

            def up(m, far=far, to=to):
                g = 1 if m[1] else 2
                return m[0][:m.start(g) - m.start()] + str(to) + m[0][m.end(g) - m.start():] if int(m[g]) == far else m[0]
            new = _ROOT.sub(up, text)
            if new != text:
                _put(cell, new)
                self.counts[id(cell)], done = cell, True
        return done

    def powers(self, n: int) -> bool:
        """A yearly growth over all the periods, =(B9/B10)^(1/5)-1, is over one more now that what it reads has moved to the end; and a terminal value brought
        back by 1.1^5 is brought back by one more, where the periods count to 5 the same way or 5 of them are forecast."""
        from openpyxl.worksheet.formula import ArrayFormula
        seen, todo, done = set(), [self._key(c) for c, _ in self.reads.values()], False
        after = {*todo, *self.b.after([k for k in todo if k in self.b.cells])} if todo else set()
        after_keys = {getattr(k, "key", k) for k in after}
        spans = [self._key(c) for c, _ in self.ranges.values() if id(c) in self.spans]
        after |= {y.key for y in self.b.after([k for k in spans if k in self.b.cells])} - after_keys
        far = set(self.grown)
        for ln in self.group:
            same = ln.of(ln.last.key)[:-1]
            plan = [c for c in same if not W.actual(_marks(ln, c))]
            far |= {k for k in ({len(plan)} if len(plan) < len(same) else {n, n - 1}) if k >= 3 and k * ln.last.at.span != 12}        # not (1+r)^12, a year of months
        for key in after:
            key = getattr(key, "key", key)
            cell = self.wb[key[0]]._cells.get(key[1:])
            text = _raw(getattr(cell, "value", None))
            if id(cell) in seen or not R._is_formula(text) or "^" not in text and "/" not in text or key not in self.b.cells or self.home(self.b.cells[key], self.group):
                continue
            seen.add(id(cell))
            if id(cell) in self.paired and "^" in text:       # the distance between its two figures has been looked at
                continue
            new = _POWER.sub(lambda m: m[1] + f"{float(m[2]) + (float(m[2]) in far):g}", _raise_counts(text, {n, n - 1} - {1, 0}, True)) if "^" in text and key in after_keys else text
            new = self._shared(new, cell)
            if new != text:
                if isinstance(cell.value, ArrayFormula):
                    cell.value.text = new
                else:
                    cell.value = new
                self.counts[id(cell)], done = cell, True
            for role, t in _count_spots(self.b.cells[key].tree or ("x",)):       # =B18^(1/B19)-1, where B19 is typed: the years until the sale
                y = self._typed_at(t) if role == "power" and t[0] == "r" and not t[7] else None
                if y is not None and y.v in far and id(y) not in seen and all(u.key in after_keys and not self.home(u, self.group) and any(
                        r == "power" and s[0] == "r" and not s[7] and self._typed_at(s) is y for r, s in _count_spots(u.tree or ("x",))) for u in self._users(y.key)):
                    seen.add(id(y))
                    at = self.wb[y.sheet]._cells[y.r, y.c]
                    at.value += 1
                    self.counts[id(at)], done = at, True
        return done

    def _amount(self, y) -> bool:
        """A typed figure that a formula adds to others or takes with a minus is an amount, such as a price, whatever else it divides."""
        def adds(t) -> bool:
            if t[0] == "u":
                return t[1] == "-" and t[2][0] == "r" and t[2][1:4] == y.key
            if t[0] == "o" and t[1] in "+-" and any(k[0] == "r" and k[1:4] == y.key and o[0] != "n" for k, o in ((t[2], t[3]), (t[3], t[2]))):
                return True
            return False
        return any(adds(t) for x in self.b.readers(y.key) if x.tree is not None for t in walk(x.tree))

    def _typed_at(self, t):
        """The cell with a typed whole number a reference leads to, by way of cells that only point on."""
        x = self.b.cells.get(t[1:4])
        for _ in range(4):
            if x is None or x.f is None:
                break
            x = self.b.cells.get(x.link[1:4]) if x.link is not None else None
        return x if x is not None and x.f is None and type(x.v) in (int, float) and float(x.v).is_integer() and not any(
            g.title == x.sheet and (x.r if g.axis == "col" else x.c) in g.lines and g.hit(x.c if g.axis == "col" else x.r) for g in self.group) else None

    def _users(self, key) -> list:
        """What reads a cell, those that only point to it looked through."""
        out, todo, seen = [], [key], set()
        while todo:
            for y in self.b.readers(todo.pop()):
                if y.key not in seen:
                    seen.add(y.key)
                    todo += [y.key] if y.link is not None else []
                    out += [y] if y.link is None else []
        return out

    def _readers_of(self, x) -> list:
        """The formulas that read a cell, or a plain link to it."""
        out, todo = {}, [x]
        for y in todo:
            for z in self.b.readers(y.key):
                if z.key not in out:
                    out[z.key] = z
                    todo += [z] if z.link is not None else []
        return list(out.values())

    def _shared(self, text: str, cell) -> str:
        """=E2/3 beside =SUM(B2:D2): a total over three periods, shared out among three, is shared among four when it covers four."""
        x = self.b.cells.get(self._key(cell))
        if x is None or "/" not in text or not self.spans:
            return text
        for n in walk(x.tree) if x.tree is not None else ():
            if n[0] != "r" or n[7]:
                continue
            y = self.b.cells.get(n[1:4])
            for _ in range(4):
                if y is None or y.link is None:
                    break
                y = self.b.cells.get(y.link[1:4])
            at = self.wb[y.sheet]._cells.get((y.r, y.c)) if y is not None else None
            first, was, now = self.spans.get(id(at), (0, 0, 0))
            if was < 2 or not (y.tree[0] == "f" and y.tree[1] == "SUM" and len(y.tree[2]) == 1):
                continue
            text = re.sub(rf"(?<![A-Z0-9$:])(\$?{R.name_of('col', n[3])}\$?{n[2]}(?![0-9:(])(?:\s*\*\s*[\d.]+)?\s*/\s*){was}(?![\d.^%])", lambda m, now=now: m[1] + str(now), text)
        return text

    def left_out(self) -> None:
        """The year to date as the first quarter and the quarter to date: when that quarter is full and the next month comes, no part of it holds the month."""
        for k, (cell, _) in self.stays.items():
            ln = next((g for g in self.group if cell.parent is g.ws and (cell.column if g.axis == "col" else cell.row) > g.last.pos), None)
            x = self.b.cells.get(self._key(cell)) if ln is not None else None
            for y in self.b.readers(x.key) if x is not None else ():
                line, pos = (y.r, y.c) if ln.axis == "col" else (y.c, y.r)
                head = _raw(getattr(ln.cell(ln.heads[0], pos), "value", None))
                if y.sheet != ln.title or line not in ln.kinds or pos <= ln.last.pos or id(self.wb[y.sheet]._cells[y.r, y.c]) in {**self.reads, **self.ranges} or not isinstance(head, str):
                    continue
                if S.spans_named(head) and not _names_it([head], ln, ln.last) and not S.named(head):
                    own = _raw(getattr(ln.cell(ln.heads[0], cell.column if ln.axis == "col" else cell.row), "value", None))
                    raise Refused(f"{head!r} on {ln.title} adds up {own!r}, which is complete, so {ln.shown(ln.last)} would be in neither of them. Add a total for the quarter that begins first, and let {head!r} read it")

    def counted_off(self) -> bool:
        """=6-SUM(C7:H7) over ones and noughts: the periods that aren't flagged, out of as many as there are now."""
        done = False
        for k, (cell, name) in self.ranges.items():
            first, _, now = self.spans.get(k, (0, 0, 0))
            x = self.b.cells.get(self._key(cell)) if not isinstance(k, tuple) else None
            text = _raw(getattr(cell, "value", None))
            if first < 2 or now <= first or x is None or x.tree is None or k in self.counts or not isinstance(text, str):
                continue
            for n in walk(x.tree):
                if n[0] != "o" or n[1] != "-" or n[2] != ("n", float(first)) and n[2] != ("n", first) or n[3][0] != "f" or n[3][1] not in ("SUM", "COUNT", "COUNTIF", "COUNTIFS", "SUMPRODUCT"):
                    continue
                flags = n[3][1] != "SUM" or all(y.v in (0, 1) for y in self.b.reads(x) if y.num)
                new = re.sub(rf"(?<![\w.$]){first}(?=\s*-\s*{n[3][1]}\()", str(now), text, count=1)
                if flags and new != text:
                    _put(cell, new)
                    self.counts[k], done = cell, True
                else:
                    self.told.append(f"{self.say(cell, name)} takes its sum from {first}, the number of periods there were, typed: make it {now} if it counts them")
                break
        return done

    def exits(self, was: Col, now: Col) -> bool:
        """The year or the date of the sale, typed: it goes along where a result brings it together with figures that went on to the new end; otherwise it is named."""
        if was.at.kind != "cal" or now.end <= was.end:
            return False
        onward = {k for k in (self._key(c) for c, _ in (*self.reads.values(), *self.ranges.values())) if k in self.b.cells}
        onward |= {y.key for y in self.b.after(list(onward))}
        first, done = [], False
        for x in list(self.b.cells.values()):
            cell = self.wb[x.sheet]._cells.get((x.r, x.c))
            v = _raw(getattr(cell, "value", None))
            if x.f or isinstance(v, bool) or not isinstance(v, (int, float, _dt.date)) or self.home(x, self.group) or any(g.title == x.sheet and (x.r if g.axis == "col" else x.c) in g.heads for g in self.group):
                continue
            year = isinstance(v, (int, float)) and v == was.at.year and was.at.span == 12 and (now.end - was.end) % 12 == 0
            if not year and not (isinstance(v, _dt.date) and v.year * 12 + v.month == was.end):
                continue
            to = v + (now.end - was.end) // 12 if year else P.date_on(v, now.end - was.end)
            readers, shows = self.b.readers(x.key), v.strftime("%Y-%m-%d") if isinstance(v, _dt.date) else v
            goes = to.strftime("%Y-%m-%d") if isinstance(to, _dt.date) else to
            if not readers:                           # a year that stands over results as a word does
                if any(k[0] == x.sheet and k[2] == x.c and abs(k[1] - x.r) <= 3 and not self.home(self.b.cells[k], self.group) for k in onward):
                    self.told.append(f"{self.say(cell, self.label(cell))} still says {shows}, and nothing reads it: set it to {goes} if it stands for the end")
                continue
            own = {y.key for y in self.b.after([x.key])}
            inside = [y for y in readers if self.home(y, self.group)]
            meets = [y for k in own & onward for y in [self.b.cells[k]] for got in [{w.key for w in self.b.reads(y)}] if got & ((own | {x.key}) - onward) and got & (onward - own)]
            (first if meets and not inside else []).append((cell, shows, goes, to))
            if not (meets and not inside):
                self.told.append(f"{self.say(cell, self.label(cell))} still says {shows}, so what it picks hasn't changed: set it to {goes} if it should be the new last period")
        for cell, shows, goes, to in first:
            cell.value, done = to, True
            self.meant.add(id(cell))
            self.told.append(f"{self.say(cell, self.label(cell))} said {shows}, the old end, and says {goes} now, because results bring it together with figures of the new end")
        return done

    def zeros(self) -> None:
        """A difference that was nothing and isn't any more."""
        for x in self.b.formulas:
            cell = self.wb[x.sheet]._cells.get((x.r, x.c))
            was, now = self.first.get(self.origin(cell)) if cell is not None else None, self.values.get(x.key)
            if x.tree is None or x.tree[0] != "o" or x.tree[1] != "-" or self.home(x, self.group) or any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in (was, now)):
                continue
            size = max((abs(y.v) for y in self.b.reads(x) if y.num), default=0)
            if abs(was) <= 1e-7 * max(size, 1) and abs(now) > max(.005, 1e-7 * size):
                self.told.append(f"{self.say(cell, self.label(cell))} was 0 and is {_plainly(now, cell)} now, so check what it compares")

    def unsure(self, counts: set, year: set) -> list[str]:
        """Typed numbers beside what moved that can count the periods, and nothing proves it: how many there were, one less, or how many were forecast, half a period
        more or less, or one divided by it. Each is named with its cell and left as it is."""
        start = {self._key(c) for c, _ in (*self.reads.values(), *self.ranges.values()) if self._key(c) in self.b.cells}
        start |= {x.key for x in self.b.formulas if "[" in x.f and not self.home(x, self.group) and any(self.home(y, self.group) for y in self.b.reads(x))}      # Sales[Amount], a table that grew
        keys, out = {*start, *(y.key for y in self.b.after(list(start)))}, []
        whole = max(counts, default=0)

        def fits(role, v):
            if v in year or v in (0, 1) or v < 0:
                return False
            if role == "power":
                return v in counts or v + .5 in counts or v - .5 in counts
            return role == "under" and v in counts and v >= max(2, whole - 1) and v > 2 - (whole == 2) or role == "times" and 0 < v < 1 and any(abs(v - 1 / k) < 1e-9 for k in counts if k > 2)
        for key in keys:
            x = self.b.cells[key]
            cell = self.wb[x.sheet]._cells[x.r, x.c]
            home = self.home(x, self.group)
            if x.tree is None or home and home[0].kinds[home[1]] == "tied" or id(cell) in self.counts:
                continue
            for role, t in _count_spots(x.tree):
                y = self._typed_at(t) if t[0] == "r" and not t[7] and role != "times" else None
                v = t[1] if t[0] == "n" else y.v if y is not None else None
                if v is None or not fits(role, v) or y is not None and (id(self.wb[y.sheet]._cells[y.r, y.c]) in self.counts or self._amount(y)) or role == "under" and v == self.spans.get(id(cell), (0, 0, 0))[2]:
                    continue                                 # raised with the range already, and said
                out.append((cell, f"{v:g}" + (f" in {y.where}" if y is not None else "")))
                break
        nth = []
        for k, (cell, name) in self.ranges.items():
            x, had = self.b.cells.get(self._key(cell)), self.spans.get(k, (0,))[0]
            had1 = k in self.stood and x is not None and len(self._read(self.book0.cells.get(self.stood[k][:3]), True)) == 1
            for y in self._readers_of(x) if had1 else ():                          # =Model!O2/1, the average of a year that has one month
                if y.tree is not None and ("under", ("n", 1.0)) in _count_spots(y.tree):
                    nth.append(f"{self.say(at := self.wb[y.sheet]._cells[y.r, y.c], self.label(at))} divides {self.say(cell, name)} by a typed 1, and that adds up {len(self._read(x))} periods now: "
                               f"make it {len(self._read(x))} if it counts them")
            for t in walk(x.tree) if x is not None and x.tree is not None and had > 1 else ():
                if t[0] == "f" and t[1] == "INDEX" and len(t[2]) >= 2 and t[2][0][0] == "r" and t[2][0][7] and ("n", float(had)) in t[2][1:]:
                    nth.append(f"{self.say(cell, name)} still picks number {had} of the periods, which was the last one")
                    break
        for ln in self.group:                         # =D2+($B$1-$B$2)/3, a change shared out over the periods of the forecast
            for line, kind in ln.kinds.items():
                x = self.b.cells.get((ln.title, line, ln.last.pos) if ln.axis == "col" else (ln.title, ln.last.pos, line)) if kind == "tied" else None
                for t in walk(x.tree) if x is not None and x.tree is not None else ():
                    refs = [n for n in walk(t[2]) if n[0] == "r"] if t[0] == "o" and t[1] == "/" else []
                    y = self._typed_at(t[3]) if refs and t[3][0] == "r" and not t[3][7] else None
                    v = t[3][1] if refs and t[3][0] == "n" else y.v if y is not None else None
                    if v is not None and v > 1 and v in counts and v not in year and not any(n[7] or self.b.cells.get(n[1:4]) is None or self.home(self.b.cells[n[1:4]], self.group) for n in refs):
                        cell = self.wb[x.sheet]._cells[x.r, x.c]
                        nth.append(f"{self.say(cell, self.label(cell))} shares an amount out over {v:g} periods{f' ({y.where})' if y is not None else ''}, and there is one more now, so it goes on past its end: "
                                   "raise the number if it counts the periods")
                        break
        out.sort(key=lambda o: (self.wb.sheetnames.index(o[0].parent.title), o[0].row, o[0].column))
        if not out:
            return nth
        return [*nth, "a typed number there may count the periods, and there are more of them now, so raise it if it does: "
                + ", ".join(f"{self.say(c, self.label(c))} has {v}" for c, v in out[:10]) + (f" and {len(out) - 10} more" if len(out) > 10 else "")]

    @staticmethod
    def _key(cell):
        return cell.parent.title, cell.row, cell.column

    def mend(self, held: dict, n: int) -> None:
        """A check that held and breaks because it counts the periods by hand (6*repayment) counts one more, if it holds then."""
        now = _verdicts(self.b, self.values)
        for key, was in held.items():
            if not was or now.get(key) is not False:
                continue
            cell = self.cells[key]
            text = _raw(cell.value)
            for only in ({n}, {n - 1}):
                new = _raise_counts(text, only - {1, 0}, False)
                if new == text or isinstance(cell.value, str) is False:
                    continue
                was_so = self.values, self.unknown, self.b
                cell.value = new
                self.refresh()
                if _verdicts(self.b, self.values).get(key):
                    self.counts[key] = cell
                    break
                cell.value = text
                self.values, self.unknown, self.b = was_so
        now = _verdicts(self.b, self.values)
        broken = [k for k, was in held.items() if was and now.get(k) is False]
        for cell, by in self._typed_counts(n):        # "Forecast years: 5", an input the periods read
            if not broken:
                self.told.append(f"{self.say(cell, self.label(cell))} is typed as {cell.value}, the number of periods before this one, and {self.say(by)} reads it with the number of its own period: "
                                 f"make it {cell.value + 1} if it counts the periods")
                continue
            was_so = self.values, self.unknown, self.b
            cell.value += 1
            self.refresh()
            now = _verdicts(self.b, self.values)
            if all(now.get(k) for k in broken) and not any(was and now.get(k) is False for k, was in held.items()):
                self.counts[id(cell)] = cell
                broken = []
            else:
                cell.value -= 1
                self.values, self.unknown, self.b = was_so

    def _typed_counts(self, n: int) -> list:
        """[(cell, a formula of the new period)]: typed cells away from the periods that hold how many there were, read by a formula that reads the number of its own period, too."""
        out = {}
        for ln in self.group:
            c = ln.last
            for line in ln.lines:
                x = self.b.cells.get((ln.title, line, c.pos) if ln.axis == "col" else (ln.title, c.pos, line))
                if x is None or not x.f:
                    continue
                reads = [y for y in self.b.reads(x) if isinstance(y.v, (int, float)) and not isinstance(y.v, bool)]
                own = [y for y in reads if y.sheet == ln.title and (y.c if ln.axis == "col" else y.r) == c.pos and y.f]
                for y in reads:
                    if not y.f and y.v >= 3 and y.v in (n, n - 1) and not any(g.title == y.sheet and (y.r if g.axis == "col" else y.c) in g.lines for g in self.group) and any(z.v == y.v + 1 for z in own):
                        out.setdefault(y.key, (self.wb[y.sheet]._cells[y.r, y.c], self.wb[x.sheet]._cells[x.r, x.c]))
        return [v for v in out.values() if type(v[0].value) is int]

    def origin(self, cell):
        while id(cell) not in self.first and id(cell) in self.twin:
            cell = self.twin[id(cell)]
        return id(cell)

    def gate(self, held: dict) -> None:
        """Refuse a roll that brings an error or breaks a check."""
        bad = []
        for (t, r, c), v in self.values.items():
            if is_error(v):
                cell = self.wb[t]._cells[r, c]
                if not is_error(self.first.get(self.origin(cell))):
                    bad.append((cell, v))
        if bad:
            errors = {self._key(c) for c, _ in bad}     # the first one: what it reads is no error
            first = [x for x in bad if self._key(x[0]) not in self.b.cells or not any(y.key in errors for y in self.b.reads(self.b.cells[self._key(x[0])]))]
            cell, v = (first or bad)[0]
            raise Refused(f"rolled forward, {self.say(cell, self.label(cell))} would show {v}" + (f", and {len(bad) - 1} more with it" if len(bad) > 1 else "")
                          + f". Its formula there is {str(_raw(cell.value))[:120]}")
        now = _verdicts(self.b, self.values)
        broken = {self._key(self.cells[key]): key for key, was in held.items() if was and now.get(key) is False}
        for at, key in broken.items():                # the check itself, not the line that sums the checks up
            if not any(y.key in broken and y.key != at for y in self.b.reads(self.b.cells[at])):
                cell = self.cells[key]
                raise Refused(f"the check {self.say(cell, self.label(cell))} holds now and wouldn't after the roll. Its formula is {str(_raw(cell.value))[:120]}: "
                              "see whether it counts the periods with a typed number, or a typed figure has to change with them")
        for key, ok in now.items():                   # the check of the new period itself
            if ok is False and key not in held:
                cell = next((c for ws in self.wb.worksheets for c in ws._cells.values() if id(c) == key), None)
                if cell is not None and held.get(self.origin(cell)):
                    raise Refused(f"the check {self.say(cell, self.label(cell))} wouldn't hold in the new period, and it holds in the one before. "
                                  "A typed figure of that period probably has to change with it")

    # ---------------------------------------------------------------- the proof
    def note(self) -> None:
        """What stood where before anything moved: `prove` holds the result against it."""
        self.book0, self.stood = self.b, {id(c): (ws.title, c.row, c.column, _raw(c.value)) for ws in self.wb.worksheets for c in ws._cells.values() if getattr(c, "value", None) is not None}
        self.stood_at = {v[:3]: k for k, v in self.stood.items()}

    def prove(self) -> None:
        """Nothing that was there says something else now, but for what follows the new end, and that says what it should. Otherwise nothing is changed."""
        wrong = self._lost() or self._misplaced() or self._slid() or self._unlike()
        if wrong:
            raise Refused(f"rolled forward, it wouldn't be right: {wrong}. Put the new period in with insert_columns or insert_rows here")
        for ln in self.group:
            self.told += self.no_total(ln)

    def no_total(self, ln: Line) -> list[str]:
        """A year (or a quarter) that is full now and has no total behind it, where each one before it has: its column wasn't put in."""
        heads = _across(self.b, ln.title, ln.axis).get(ln.heads[0], {})
        fine = sorted(c.pos for c in ln.of(ln.fine))
        new = {p for p in fine if id(ln.cell(ln.heads[0], p)) not in self.stood}
        gaps = [(k, [p for p in range(a + ln.offs[-1] + 1, z + ln.offs[0]) if p in heads]) for k, (a, z) in enumerate(zip(fine, fine[1:]), 1)]
        gaps = [(k, ps) for k, ps in gaps if ps]
        if not new or not gaps or ln.front or ln.so_far or any(p > fine[-1] + ln.offs[-1] for p in (*(c.pos for c in ln.cols), *(c.pos for c in ln.running))):
            return []
        runs, left = {y[0] - x[0] for x, y in zip(gaps, gaps[1:])} or {gaps[0][0]}, len(fine) - gaps[-1][0]
        n = min(runs)
        if len(runs) > 1 or n < 2 or left < n or left - len(new) >= n:
            return []
        at = ln.cell(ln.heads[0], gaps[-1][1][-1])
        word = "column" if ln.axis == "col" else "row"
        return [f"{ln.title} has a {word} like {self._seen_at(ln, ln.heads[0], gaps[-1][1][-1])!r} in {at.coordinate} behind every {n} periods, and none was put in behind {ln.shown(ln.last)}, "
                f"which is the last of {n} now: add it with insert_{word}s if it should have one"]

    def _shows(self, cell):
        """What a cell shows now, or its typed value."""
        return self.values.get(self._key(cell), _raw(cell.value))

    def _lost(self) -> str:
        """A cell that was there and is gone, or a typed one that says something else."""
        for k, (*_, was) in self.stood.items():
            cell = self.cells[k]
            now = _raw(cell.value)
            if cell.parent._cells.get((cell.row, cell.column)) is not cell or k not in self.meant and k not in self.counts and not R._is_formula(was) and now != was:
                return f"{self.say(cell)} would no longer say {_plainly(was, cell)!r}"
            if R._is_formula(was) and not R._is_formula(now) and k not in self.meant:
                return f"{self.say(cell, self.label(cell))} would lose its formula {str(was)[:120]}"
        return ""

    def _misplaced(self) -> str:
        """A new heading that is missing, or doesn't stand right behind the period before it: a later one in front of it, or the same one again behind it."""
        for ln in self.group:
            rows = _across(self.b, ln.title, ln.axis)
            for h in ln.heads:
                row = []
                for pos, x in sorted(rows.get(h, {}).items()):
                    w = P.when(W.period(x.v), x.v if isinstance(x.v, str) else "", not isinstance(x.v, (str, int, float)))
                    if w is not None:
                        row.append((w, id(ln.cell(h, pos)), pos))
                for c in ln.cols:
                    to = ln.cell(h, c.pos)
                    if id(to) in self.stood:
                        continue
                    if getattr(to, "value", None) is None:
                        if h == ln.heads[0]:
                            return f"{ln.title}!{ln.where(h, c.pos)} would be a new period without a heading"
                        continue
                    k = next((k for k, (_, i, _) in enumerate(row) if i == id(to)), None)
                    if k is None:
                        continue
                    w, _, pos = row[k]
                    own = [(x, i, p) for x, i, p in row if (x.kind, x.span) == (w.kind, w.span) and (i in self.stood or p == pos)]
                    n = [p for *_, p in own].index(pos)
                    before, after = own[n - 1][0] if n else None, own[n + 1] if n + 1 < len(own) else None
                    bare = w.kind == "cal" and w.end <= 12                     # Jan, Feb, Mar without a year begin again
                    if before is not None and not bare and before.end >= w.end:
                        return f"{ln.shown(c)} in {ln.title}!{ln.where(h, pos)} would stand behind {self._shows(ln.cell(h, own[n - 1][2]))}"
                    if after is not None and (after[0].end == w.end if bare else after[0].end >= w.end and (before is None or after[0].end > before.end)):
                        return self.parted(ln) or f"{ln.shown(c)} in {ln.title}!{ln.where(h, pos)} would stand before {self._seen_at(ln, h, after[2])}, which is there already in {self._stood(ln.cell(h, after[2]))}"
        return ""

    def parted(self, ln: Line) -> str:
        """What stands among the headings of a timeline and ends it too early: a total down the page, with more periods behind it."""
        last = max((c.pos for c in ln.of(ln.fine) if id(ln.cell(ln.heads[0], c.pos)) in self.stood), default=0)
        row = [(p, x) for p, x in sorted(_across(self.b, ln.title, ln.axis).get(ln.heads[0], {}).items()) if p >= last and id(ln.cell(ln.heads[0], p)) in self.stood]
        ws = [P.when(W.period(x.v), x.v if isinstance(x.v, str) else "", not isinstance(x.v, (str, int, float))) for _, x in row]
        k = next((k for k in range(2, len(row)) if ws[k] is not None and ws[0] is not None and ws[k][:2] == ws[0][:2] and ws[k].end > ws[0].end), None)
        if k is None:
            return ""
        at = [f"{self._seen_at(ln, ln.heads[0], p)!r} in {self._stood(ln.cell(ln.heads[0], p))}" for p, _ in (row[0], row[1], row[k])]
        return f"{at[1]} stands between {at[0]} and {at[2]}, and the periods can't be followed past it"

    def _stood(self, cell) -> str:
        """Where a cell stands in the file, before the roll."""
        t, r, c, _ = self.stood[id(cell)]
        return f"{t}!{R.name_of('col', c)}{r}"

    def _seen_at(self, ln: Line, h: int, pos: int) -> str:
        cell = ln.cell(h, pos)
        v = self._shows(cell)
        return v.strip() if isinstance(v, str) else str(v)

    def _read(self, x, old: bool = False) -> dict:
        """{id of a cell: what it shows} of what a formula reads, as it was before or is now."""
        if x is None:
            return {}
        if old:
            return {self.stood_at[y.key]: y.v for y in self.book0.reads(x) if y.key in self.stood_at}
        return {id(self.wb[y.sheet]._cells[y.r, y.c]): y.v for y in self.b.reads(x)}

    def _slid(self) -> str:
        """A figure that was there and is another now. It may be: where it reads the new period as its name and its place say, and behind such a one."""
        moved = {k for k, c in self.cells.items() if k in self.stood and self.first.get(k) is not None and self._changed(k, c)} - self.meant
        for key in self.unknown:
            cell = self.wb[key[0]]._cells[key[1:]]
            if id(cell) in self.stood and self.first.get(id(cell)) is not None and R._is_formula(self.stood[id(cell)][3]) and id(cell) not in self.meant:
                return f"{self.say(cell, self.label(cell))} could be worked out before, and with {str(_raw(cell.value))[:120]} it can't"
        follows = {id(c): c for c, _ in (*self.reads.values(), *self.ranges.values())}
        for k in sorted(moved | (follows.keys() & self.stood.keys()), key=lambda k: self.stood[k][:3]):
            cell = self.cells[k]
            now, was = self.b.cells.get(self._key(cell)), self.book0.cells.get(self.stood[k][:3])
            if now is None or was is None or now.f is None:
                continue
            a, z = self._read(was, True), self._read(now)
            more, less = z.keys() - a.keys(), a.keys() - z.keys()
            called = self.say(cell, self.label(cell))
            turns = f"{called} would show {_plainly(self._shows(cell), cell)} for {_plainly(self.first[k], cell)}" if k in moved else called
            if not more and not less:
                if k in moved and k not in self.counts and not any(i in moved or i in self.meant or i in self.counts for i in z) and not _OPEN.search(now.f) and not self._in_doubt(now):
                    return f"{turns}, though it reads the same figures as before"
                continue
            if k in self.counts and k not in follows:
                continue
            new = {i for i in more if i not in self.stood}
            for i in more:
                y = self._cell_of(i, now)
                if i in new:
                    if i in self.twin and not any(j in a or any(self._same_line(y, self.cells[k]) for k in a) for j in self._line_of(i)):
                        return f"{turns}, because it would read {self.say(y)}, and it read nothing of that line before"
                elif not any(self._same_line(y, self.cells[j]) for j in less):
                    return f"{turns}, because it would read {self.say(y)}, which it didn't before"
            for i in less:
                if not any(self._same_line(self.cells[i], self._cell_of(j, now)) for j in more) or not self.home(now, self.group) and (
                        k not in follows and not self._by_name(now) or k in follows and k not in self.reads and a.keys() & z.keys()):
                    return f"{turns}, because it would no longer read {self.say(self.cells[i])}"
            axis = {id(ln.ws): "row" if ln.axis == "col" else "column" for ln in self.group}
            for i in less if not self.home(now, self.group) else ():         # E14+F14 that read F14 twice
                old, at = self.cells[i], axis.get(id(self.cells[i].parent))
                mine = [sum(y.parent is old.parent and getattr(y, at) == getattr(old, at) for j in js for y in [self.cells.get(j) or self._cell_of(j, now)]) for js in (a, z, a.keys() & z.keys())] if at else [0, 0, 0]
                if mine[2] and mine[1] < mine[0]:
                    return f"{turns}, because it would no longer read {self.say(old)}, and another period of its line in its place twice"
            ahead = {i for i in new for y in [self._cell_of(i, now)] if self._is_new(y)}
            if ahead and (k in moved or now.link is not None or _PLAIN_SUM.fullmatch(_bare(now.f))) and (closed := self._closed(now, ahead)):        # not =SUMIF(years,2026,sales)
                return f"{turns}, and {closed}"
            if k in moved and not self._adds_right(now, a, z, more, less):
                return f"{turns}, and that isn't what it was with the new period in it"
            if k not in follows and not self.home(now, self.group):
                self.along[k] = (cell, self.label(cell))
        return ""

    def _in_doubt(self, x) -> bool:
        """It reads something that couldn't be worked out, or a name or a table whose cells aren't known here."""
        return any(y.key in self.unknown for y in self.b.reads(x)) or self._by_name(x)

    def _by_name(self, x) -> bool:
        return "[" in x.f or any(str(k).casefold() in x.f.casefold() for w in (self.wb, *self.wb.worksheets) for k in w.defined_names)

    def _cell_of(self, i: int, x):
        return self.cells.get(i) or next(c for y in self.b.reads(x) for c in [self.wb[y.sheet]._cells[y.r, y.c]] if id(c) == i)

    def _line_of(self, i: int):
        """A new cell's model, that one's model, and so on to one that was there."""
        while i in self.twin:
            i = id(self.twin[i])
            yield i

    @staticmethod
    def _same_line(x, y) -> bool:
        return x.parent is y.parent and (x.row == y.row or x.column == y.column)

    def _is_new(self, cell) -> bool:
        """It stands in a period that wasn't there."""
        for ln in self.group:
            at = ln.hit(cell.column if ln.axis == "col" else cell.row) if cell.parent is ln.ws else None
            if at is not None and id(ln.cell(ln.heads[0], at[0].pos)) not in self.stood:
                return True
        return False

    def _closed(self, x, ahead: set) -> str:
        """Why a cell can't read the new period: it stands under a year that was over before, or under a total between the periods. Not where its whole row looks ahead."""
        for ln in self.group:
            line, pos = (x.r, x.c) if ln.axis == "col" else (x.c, x.r)
            if ln.title != x.sheet or ln.kinds.get(line) != "tied" or line in ln.heads:
                continue
            new = [c for c in ln.cols if id(ln.cell(ln.heads[0], c.pos)) not in self.stood]
            if not new or pos > max(c.pos for c in new) and not any(c.pos == pos for c in ln.running):
                text = self._shows(h) if (h := ln.cell(ln.heads[0], pos)) is not None else None
                w = P.read(text) or _year_named(text) if new and isinstance(text, (str, int)) and not isinstance(text, bool) else None
                if w is None or w.kind != "cal" or ln.kind != "cal" or w.end <= 12 or w.end >= min(c.end for c in new):
                    continue
            at = next((c for c in (*ln.cols, *ln.running) if pos - c.pos in ln.offs), None)
            if at is not None and at.end >= min(c.end for c in new):
                continue
            if pos < min(c.pos for c in ln.cols):
                continue
            for c in ln.cols:                         # =SUM(D2:$F2), what is still to come, and =B2/SUM($B2:$F2): the whole row looks ahead
                y = self.b.cells.get((ln.title, line, c.pos) if ln.axis == "col" else (ln.title, c.pos, line))
                if c not in new and c.pos != pos and y is not None and y.f and (ahead & self._read(y).keys() or any(
                        z.sheet == ln.title and (z.c if ln.axis == "col" else z.r) > c.pos + ln.offs[-1] for z in self.b.reads(y))):
                    return ""
            head = self._seen_at(ln, ln.heads[0], at.pos if at is not None else pos) if ln.cell(ln.heads[0], at.pos if at is not None else pos) is not None else "a column between the periods"
            return f"{head!r}, where it stands, was over before {ln.shown(min(new, key=lambda c: c.end))}"
        return ""

    def _adds_right(self, x, a: dict, z: dict, more: set, less: set) -> bool:
        """A plain sum is the old one and what came in, a plain link the figure of the new period."""
        def n(v):
            return v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0
        t, key = x.tree, self.stood[id(self.wb[x.sheet]._cells[x.r, x.c])][:3]
        now, was = self.values.get(x.key), self.first[id(self.wb[x.sheet]._cells[x.r, x.c])]
        if t is None or not isinstance(now, (int, float)) or not isinstance(was, (int, float)) or self.book0.cells[key].tree is None or self.book0.cells[key].tree[0] != t[0]:
            return True
        if x.link is not None and len(z) == 1:
            want = n(next(iter(z.values())))
        elif t[0] == "f" and t[1] == "SUM" and len(t[2]) == 1 and t[2][0][0] == "r" and self.book0.cells[key].tree[1:2] == ("SUM",) and len(self.book0.cells[key].tree[2]) == 1:
            want = was + sum(n(z[i]) for i in more) - sum(n(a[i]) for i in less) + sum(n(z[i]) - n(a[i]) for i in z.keys() & a.keys())
        else:
            return True
        return abs(now - want) <= 1e-6 * max(1, abs(now), abs(want), *(abs(n(v)) for v in z.values()))

    def _unlike(self) -> str:
        """A formula of the new period that doesn't read, seen from its own place, what those of the periods before it read from theirs."""
        for ln in self.group:
            for line in ln.kinds:
                for key in {c.key for c in ln.cols}:
                    same = ln.of(key)
                    for d in ln.offs:
                        at = [(c, x) for c in same for x in [ln.cell(line, c.pos + d)] if x is not None and R._is_formula(_raw(x.value))]
                        for k, (c, x) in enumerate(at):
                            if id(x) in self.stood or id(x) not in self.twin or k == 0 or id(x) in self.reads:
                                continue
                            ps = pieces(_raw(x.value), ln.title)
                            olds = [(o, pieces(_raw(y.value), ln.title)) for o, y in reversed(at[:k])]
                            if not any(self._like(ln, c, ps, o, qs, olds[j + 1:]) for j, (o, qs) in enumerate(olds)):
                                o, y = at[k - 1]
                                return (f"{self.say(x, self.label(x))} would be {str(_raw(x.value))[:120]}, and that doesn't read for {ln.shown(c)} what "
                                        f"{self.say(y)} reads for {ln.shown(o)}, {str(_raw(y.value))[:120]}")
        return ""

    def _like(self, ln: Line, c: Col, ps: list, o: Col, qs: list, rest: list) -> bool:
        if not paired(qs, ps):
            return False
        for i in range(1, len(ps), 2):
            for axis in ("col", "row"):
                for n, ((_, z), (mark, a)) in enumerate(zip(ps[i].ends(axis), qs[i].ends(axis))):
                    there = next((g for g in self.group if g.axis == axis and g.title.casefold() == ps[i].sheet.casefold() and g.hit(z) and g.hit(a)), None)
                    if there is not None:
                        (p, e), (q, f) = there.hit(z), there.hit(a)
                        if e == f and p.key == q.key and (p.end - c.end == q.end - o.end or there.of(p.key).index(p) - ln.of(c.key).index(c) == there.of(q.key).index(q) - ln.of(o.key).index(o)):
                            continue
                    olds = [(r, w[i].ends(axis)[n][1]) for r, w in rest if paired(w, ps)]
                    if z == a and (mark or there is None or not olds or any(v == a for _, v in olds)):
                        continue
                    if olds and there is None and (z - a) * (ln.of(o.key).index(o) - ln.of(o.key).index(olds[0][0])) == (a - olds[0][1]) * (ln.of(c.key).index(c) - ln.of(o.key).index(o)):
                        continue
                    if not olds and there is None and axis == ln.axis and z - a == c.pos - o.pos:
                        continue
                    return False
        return True

    # ---------------------------------------------------------------- figures that are now known
    def asked(self, step: dict, group: list):
        """(the period that becomes an actual, [(cell, value, source)]) by what the step says, before anything moves."""
        given, col = [], None
        name, items = step.get("actual"), step.get("actuals") or []
        pool = [ln for ln in self.lines if ln.kind == group[0].kind]
        if name not in (None, ""):
            want = P.read(name)
            for ln in [*group, *pool]:
                col = next((c for c in ln.cols if ln.shown(c).casefold() == str(name).strip().casefold()), None) or next((c for c in ln.cols if want is not None and c.at == want), None)
                if col is None:                       # Q3, with the year in the row above: taken when there is one Q3 alone
                    same = [c for c in ln.cols if str(getattr(ln.cell(ln.heads[0], c.pos), "value", None)).strip().casefold() == str(name).strip().casefold()]
                    col = same[0] if len(same) == 1 else None
                if col:
                    break
            if col is None:
                raise Refused(f"there is no period {str(name)[:40]!r} to put actuals in: {_says(group[0])}")
        for k, it in enumerate(items, 1):
            if not isinstance(it, dict) or not it.get("cell"):
                raise Refused(f"actuals[{k}] needs `cell` and `value`, e.g. {{\"sheet\":\"{group[0].title}\",\"cell\":\"C2\",\"value\":43}}")
            sheet, _, ref = str(it["cell"]).rpartition("!")
            sheet = sheet.strip("'").replace("''", "'") or it.get("sheet") or step.get("sheet") or group[0].title
            ws = next((w for w in self.wb.worksheets if w.title.casefold() == str(sheet).casefold()), None)
            ref = ref.replace("$", "").upper().strip()
            if ws is None or not re.fullmatch(r"[A-Z]{1,3}[1-9]\d*", ref):
                raise Refused(f"actuals[{k}] names {str(it['cell'])[:40]!r} on {str(sheet)[:40]!r}, and there is no such cell")
            v, notes = self.given(ws, ref, it.get("value"))
            if v is None:
                raise Refused(f"the actual for {ws.title}!{ref} is {str(it.get('value'))[:40]!r}, not a number")
            letters = re.match(r"[A-Z]+", ref)[0]
            r, c = int(ref[len(letters):]), R._number(letters)
            hit = next((h for ln in pool if ln.ws is ws for line, pos in [(r, c) if ln.axis == "col" else (c, r)] if line in ln.kinds and line not in ln.heads
                        for h in [ln.hit(pos)] if h), None)
            if hit is None:
                raise Refused(f"{ws.title}!{ref} is not a figure of a period, so no actual can go there")
            if col is None:
                col = hit[0]
            if (hit[0].key, hit[0].end) != (col.key, col.end):
                raise Refused(f"{ws.title}!{ref} is in the period {_shown(hit[0])}, and the actuals are for {name or _shown(col)}. Give the cells of that period")
            self.told += xl_habits.sentences(notes)
            given.append((ws.cell(r, c), v, str(it.get("source") or "").strip()))
        return (col.key, col.end) if col else None, given

    def given(self, ws, ref: str, value) -> tuple:
        """(the figure as this place keeps it, what to say of it): 8 in a row of percentages is 8%, 1.5m on a sheet in thousands is 1,500. (None, []) when it is no figure."""
        n, cell = _number(value), ws[ref]
        try:
            v, _, notes = xl_habits.read(ws, cell, value if n is None else n if not str(value).strip().endswith("%") else str(value), None)
        except xl_habits.Unclear as e:
            raise Refused(f"the actual for {ws.title}!{ref}: {e}") from None
        return (v, notes) if isinstance(v, (int, float)) and not isinstance(v, bool) else (n, [])

    def actuals(self, period, given: list) -> tuple[list, list]:
        """The figures go where this workbook types those of its last actual period. ([sentences], [(cell, figure given for a result)])."""
        key, end = period
        said, compare, left, typed = [], [], [], []
        lines = [ln for ln in self.lines if ln.kind == key[0] and ln.find(key, end)]
        by = {id(c): (c, v, src) for c, v, src in given}
        gaps, rows = [], []
        said_as = next((ln.shown(ln.find(key, end)) for ln in lines), "")
        known = bool(lines) and all(W.actual(_marks(ln, ln.find(key, end))) for ln in lines)      # 2025A gets a better figure: the rows that none is given for are no forecast
        for ln in lines:
            col, same = ln.find(key, end), ln.of(key)
            before = same[:same.index(col)]
            real = next((c for c in reversed(before) if W.actual(_marks(ln, c))), None)
            last = real or (before[-1] if before else None)
            if real is not None and before[-1] is not real and not gaps:
                gaps = [ln.shown(c) for c in before[before.index(real) + 1:]]
            if last is not None:
                self._mark(ln, last, col)
            rows += [(ln, line, col, last, d, real is not None) for line, kind in ln.kinds.items() if line not in ln.heads and line >= min(ln.heads) and kind == "tied" for d in ln.offs]
        for with_figure in (True, False):             # every figure first, then the rows that are worked out from them, whichever stands on top
            for ln, line, col, last, d, real in rows:
                x, y = ln.cell(line, col.pos + d), ln.cell(line, last.pos + d) if last else None
                if (id(x) in by) is with_figure and (with_figure or not known) or not with_figure and not known and id(x) not in self.done:
                    self._one(ln, line, col, last, d, x, y, by.get(id(x)), real, typed, compare, left)
                    self.done.add(id(x))
        for k, (cell, v, src) in by.items():
            if k not in self.done:
                self._type(cell, v, src, None, typed)
        name = next((ln.shown(ln.find(key, end)) for ln in lines), "")
        if not typed:
            raise Refused(f"no figure is given for {said_as or 'this period'}" + (", only for cells that work themselves out" if compare else "")
                          + ", so it is still a forecast. Give its figures in `actuals`, one for each row that is typed in the actual periods")
        if typed:
            said.append(f"actuals for {name}: " + ", ".join(typed))
        if gaps:
            said.append(f"{', '.join(gaps)} {'are' if len(gaps) > 1 else 'is'} still a forecast and stand{'' if len(gaps) > 1 else 's'} between the actual periods now")
        if self.emptied:
            said.append("emptied, because the actual periods have nothing there and nothing reads it any more: " + ", ".join(self.emptied))
        if left:
            said.append(f"no figure was given for these rows of {name}, so they still hold the forecast: {self._list(left)}")
        return said, compare



    def _mark(self, ln: Line, last: Col, col: Col) -> None:
        """The heading of the period says what those of the actual ones say: 2026E becomes 2026A."""
        first = min(ln.heads)
        for line in [k for k in ln.kinds if k <= first + 1]:
            y, x = ln.cell(line, last.pos), ln.cell(line, col.pos)
            if line in ln.heads:
                if x is None or not isinstance(x.value, str) or not isinstance(getattr(y, "value", None), str) or x.value.startswith("=") or y.value.startswith("="):
                    if x is not None and y is not None and W.actual(_marks(ln, last)):
                        R.copy_style(y, x)
                    continue
                new = P.text_on(y.value, last.at, col.at, [getattr(ln.cell(line, c.pos), "value", None) for c in ln.cols])
                if new and new != x.value:
                    x.value = new
                    R.copy_style(y, x)
            elif isinstance(getattr(y, "value", None), str) and not R._is_formula(y.value) and W.actual(y.value) and isinstance(getattr(x, "value", None), str) and not R._is_formula(x.value) and x.value != y.value and P.read(x.value) is None:
                if not any(x.coordinate in m for m in ln.ws.merged_cells.ranges):
                    x.value = y.value
                    R.copy_style(y, x)
            if line < first and ln.axis == "col":
                self._border(ln, line, last, col)

    def _border(self, ln: Line, line: int, last: Col, col: Col) -> None:
        """Actual over the first periods and Forecast over the others, each merged: the line between them moves by one period."""
        ws, w = ln.ws, len(ln.offs)
        a = next((m for m in ws.merged_cells.ranges if m.min_row == m.max_row == line and m.min_col <= last.pos <= m.max_col), None)
        z = next((m for m in ws.merged_cells.ranges if m.min_row == m.max_row == line and m.min_col <= col.pos <= m.max_col), None)
        if a is None or z is None or a is z or a.max_col + 1 != z.min_col or not W.actual(str(ws.cell(line, a.min_col).value)):
            return
        head, look = ws.cell(line, z.min_col).value, ws.cell(line, z.min_col)
        lo, mid, hi = a.min_col, a.max_col + w, z.max_col
        ws.unmerge_cells(str(z))
        ws.unmerge_cells(str(a))
        if mid < hi:
            to = ws.cell(line, mid + 1)
            R.copy_style(look, to)
            to.value = head
            if hi > mid + 1:
                ws.merge_cells(start_row=line, end_row=line, start_column=mid + 1, end_column=hi)
        ws.cell(line, a.max_col + 1).value = None
        ws.merge_cells(start_row=line, end_row=line, start_column=lo, end_column=mid)

    def _link(self, text):
        """The one cell a formula takes its figure from, as a Ref, or None."""
        if not R._is_formula(text):
            return None
        ps = pieces(text, "")
        return ps[1] if len(ps) == 3 and ps[0] == "=" and not ps[2] and len(ps[1].c) == len(ps[1].r) == 1 else None

    def _target(self, cell, text):
        """Where the workbook types what a cell only links to."""
        for _ in range(4):
            ref = self._link(text)
            if ref is None:
                return cell if not R._is_formula(text) else None
            ws = next((w for w in self.wb.worksheets if w.title.casefold() == (ref.sheet or cell.parent.title).casefold()), None)
            if ws is None:
                return None
            cell = ws.cell(ref.r[0][1], ref.c[0][1])
            text = _raw(cell.value)
        return None

    def _type(self, cell, v, src: str, like, typed: list) -> None:
        from openpyxl.comments import Comment
        was = cell.value
        self._unread(cell)
        cell.value = v
        if like is not None:
            R.copy_style(like, cell)
        elif R._is_formula(was):
            xl_habits.recolour(cell.parent, cell, "link" if "!" in was else "formula", "input")
        if src:
            cell.comment = Comment(f"{cell.comment.text}\n{src}" if cell.comment else f"Source: {src}", "meshpool")
        typed.append(f"{self.say(cell, self.label(cell))} {_plainly(v, cell)}" + (f" instead of {_plainly(self.values.get(self._key(cell), was), cell)}" if was is not None else ""))
        old = getattr(like, "value", None) if like is not None else None
        old = self.values.get(self._key(like), old) if like is not None else None
        if isinstance(old, (int, float)) and old and v and (old * v < 0 or not 1 / 300 < abs(v / old) < 300):
            self.told.append(f"{self.say(cell, self.label(cell))} is {_plainly(v, cell)}, and the last actual is {_plainly(old, cell)}: check the sign and the unit of the figure given")

    def _unread(self, cell) -> None:
        """Notes what a formula read that is about to go: an input nothing else reads is named."""
        x = self.b.cells.get(self._key(cell))
        if x is not None and x.f:
            self.once |= {y.key for y in self.b.reads(x) if y.f is None and y.num}

    def idle(self) -> list[str]:
        """Typed inputs that only the formulas read that gave way to the actual figures."""
        out = [self.wb[k[0]]._cells[k[1:]] for k in sorted(self.once, key=lambda k: (self.wb.sheetnames.index(k[0]), *k[1:]))
               if k in self.b.cells and self.b.cells[k].f is None and self.b.cells[k].num and not self.b.is_read(k)]
        return [f"nothing reads {'these' if len(out) > 1 else 'this'} any more, now that the period has its actual figures: {self._list(out)}"] if out else []

    def _as_actuals(self, ln, line, col, d, x, y, new: str) -> None:
        """A forecast row takes the formula of the actual periods: the margin that was carried on is profit over sales. What reads on from it is said."""
        was = self.values.get(self._key(x), _raw(x.value))
        self._unread(x)
        x.value = new
        R.copy_style(y, x)
        at = ln.on(col.pos + d)
        nxt = ln.cell(line, at) if at is not None else None
        f = _raw(getattr(nxt, "value", None))
        if self._link(f) is not None and self._target(nxt, f) is None and any(self.wb[p.sheet]._cells.get((p.r[0][1], p.c[0][1])) is x for p in pieces(f, ln.title)[1::2]):
            self.onward.append((x, was, nxt))

    def _one(self, ln, line, col, last, d, x, y, got, real, typed, compare, left) -> None:
        xv, yv = _raw(getattr(x, "value", None)), _raw(getattr(y, "value", None))
        if self._link(yv) is not None and text_of(self._forward(ln, None, pieces(yv, ln.title), None, last, col)) == text_of(pieces(yv, ln.title)):
            if got is None and R._is_formula(xv) and not self._adds_up(pieces(xv, ln.title), ln, col):
                left.append(x)                        # =Inputs!$B$5, the figure the plan starts from: it is of that period alone
            if got is None:
                return
            y = yv = None
        if got is not None:
            cell, v, src = got
            if self._link(yv) is not None:
                text = text_of(self._forward(ln, None, pieces(yv, ln.title), None, last, col))
                at = self._target(cell, text)
                if at is None:
                    compare.append((cell, v))
                    return
                if at is not cell:
                    _put(cell, text) if R._is_formula(xv) else setattr(cell, "value", text)
                    R.copy_style(y, cell)
                    self._type(at, v, src, self._target(y, yv), typed)
                    return
            if R._is_formula(yv) and (real or self._adds_up(pieces(xv, ln.title) if R._is_formula(xv) else [], ln, col)) or R._is_formula(xv) and self._adds_up(pieces(xv, ln.title), ln, col):
                if not R._is_formula(xv):
                    new = text_of(self._forward(ln, None, pieces(yv, ln.title), None, last, col))
                    if not self._circle(cell, new):
                        cell.value = new
                        R.copy_style(y, cell)
                compare.append((cell, v))
                return
            self._type(cell, v, src, y if y is not None and not R._is_formula(yv) and yv is not None else None, typed)
            return
        if x is None or xv is None or last is None or isinstance(xv, str) and not R._is_formula(xv):
            return
        if yv is None and real and isinstance(xv, (int, float)) and not isinstance(xv, bool) and not any(
                _raw(getattr(ln.cell(line, c.pos + d), "value", None)) not in (None, "") for c in ln.cols if c.pos < col.pos and W.actual(_marks(ln, c))):        # the growth a forecast is made with: the actual periods have none
            if self._still_read(x):
                left.append(x)
            else:
                self.emptied.append(f"{self.say(x, self.label(x))} {_plainly(xv, x)}")
                x.value = None
            return
        if R._is_formula(yv):
            new = text_of(self._forward(ln, None, pieces(yv, ln.title), None, last, col))
            if new == xv:
                return
            if real and self._link(yv) is not None:
                at = self._target(x, new)
                if at is not None and at is not x and isinstance(at.value, (int, float)):       # the figure is there already
                    x.value = new
                    R.copy_style(y, x)
                    typed.append(f"{self.say(x, self.label(x))} reads {self.say(at)}")
                else:
                    left.append(x)
                return
            if not real:
                return
            if self._adds_up(pieces(yv, ln.title), ln, last) or not R._is_formula(xv):
                if not self._circle(x, new):
                    self._as_actuals(ln, line, col, d, x, y, new)
                    return
            if R._is_formula(xv) and self._adds_up(pieces(xv, ln.title), ln, col):
                return
            if self._of_the_period(new, ln, col) and not self._circle(x, new):
                self._as_actuals(ln, line, col, d, x, y, new)
                return
            left.append(x)
        elif isinstance(yv, (int, float)) and not (R._is_formula(xv) and (self._adds_up(pieces(xv, ln.title), ln, col) or self._opens(xv, ln, line, col))):
            left.append(x)

    def _opens(self, text: str, ln: Line, line: int, col: Col) -> bool:
        """=B8 for the opening cash: what another row ended the period before with. A row that goes on as it was (=B5 in row 5) is a forecast."""
        ref = pieces(text, ln.title)[1] if self._link(text) is not None else None
        home = _finds(ref, self.lines) if ref is not None else None
        hit = home.hit(ref.ends(home.axis)[0][1]) if home is not None else None
        at = ref.ends("row" if home.axis == "col" else "col")[0][1] if hit is not None else line
        return hit is not None and hit[0].end < col.end and (home.ws is not ln.ws or at != line)

    def _still_read(self, x) -> bool:
        """A formula as it stands now reads the cell."""
        for y in self._users(self._key(x)):
            f = _raw(getattr(self.wb[y.sheet]._cells.get((y.r, y.c)), "value", None))
            if R._is_formula(f) and f == y.f:
                return True
        return any(y.link is not None and not self.b.readers(y.key) and not self.home(y, self.group) for y in self.b.after([self._key(x)]))      # shown somewhere else as it is

    def _of_the_period(self, text: str, ln: Line, col: Col) -> bool:
        """A share of two figures of this period, both on this sheet: =G10/G7."""
        ps = pieces(text, ln.title)
        return len(ps) == 5 and ps[0].strip("( ") == "=" and ps[2].strip() == "/" and all(
            r.sheet.casefold() == ln.title.casefold() and len(r.r) == len(r.c) == 1 and (h := ln.hit(r.ends(ln.axis)[0][1])) is not None and h[0] is col for r in ps[1::2])

    def _adds_up(self, ps: list, ln: Line, col: Col) -> bool:
        """A sum of other figures of the period: =C2+C3, =SUM(C2:C5), =B9+C8."""
        refs = ps[1::2]
        if not refs or re.sub(r"SUM|[\s()+\-,;=0]", "", "".join(ps[::2]).upper()):
            return False
        same = 0
        for r in refs:
            home = _finds(r, self.lines)
            if home is None:
                return False
            hit = home.hit(r.ends(home.axis)[-1][1])
            same += hit is not None and hit[0].end == col.end
        return same >= 1 and (len(refs) > 1 or any(len(r.c) > 1 for r in refs))

    def _circle(self, cell, text: str) -> bool:
        """The formula would read, by way of others, the cell it stands in."""
        start, seen, todo = self._key(cell), set(), [(cell.parent.title, text)]
        while todo and len(seen) < 20000:
            sheet, f = todo.pop()
            for r in pieces(f, sheet)[1::2]:
                ws = next((w for w in self.wb.worksheets if w.title.casefold() == r.sheet.casefold()), None)
                if ws is None:
                    continue
                a = (r.r[0][1], r.r[-1][1]) if r.r else (1, ws.max_row)
                c = (r.c[0][1], r.c[-1][1]) if r.c else (1, ws.max_column)
                if (a[1] - a[0] + 1) * (c[1] - c[0] + 1) > 5000:
                    a = a[0], min(a[1], a[0] + 5000 // (c[1] - c[0] + 1))
                for i in range(a[0], a[1] + 1):
                    for j in range(c[0], c[1] + 1):
                        k = ws.title, i, j
                        if k == start:
                            return True
                        if k not in seen:
                            seen.add(k)
                            t = _raw(getattr(ws._cells.get((i, j)), "value", None))
                            if R._is_formula(t):
                                todo.append((ws.title, t))
        return False

    # ---------------------------------------------------------------- words
    def _list(self, cells: list, most: int = 12) -> str:
        """Model!E4, F4 (Depreciation) -5; Model!E9 (Tax) 3."""
        out = []
        for c in cells[:most]:
            v = self.values.get(self._key(c), _raw(c.value))
            out.append(self.say(c, self.label(c)) + (f" {_plainly(v, c)}" if isinstance(v, (int, float)) else ""))
        return ", ".join(out) + (f" and {len(cells) - most} more" if len(cells) > most else "")

    def _changed(self, key: int, cell) -> bool:
        a, z = self.first[key], self.values.get(self._key(cell))
        if isinstance(a, (int, float)) and isinstance(z, (int, float)):
            return abs(a - z) > 1e-7 * max(1, abs(a), abs(z))
        return a is not None and z is not None and a != z

    def tell(self, rolled: dict, out: list) -> list[str]:
        """What was done, in sentences."""
        said, then, last = [], [], []
        part = {k: self.stays.pop(k) for k in [k for k in self.stays if k in self.ranges or k in self.reads]}
        for k in part:                                # over several periods: it went on as far as its name says
            self.ranges.pop(k, None)
            self.reads.pop(k, None)
        if part:
            then.append("went on to the end of the period they are named after, and no further: " + self._pairs(part))
        if rolled:
            said.append("rolled the model forward: " + ", ".join(f"{t} now ends with {name}" for t, name in rolled.items()))
        if self.renamed:
            said.append("named after the old end and part of one result with others that went on to the new one, so they went along and their names say so: "
                        + ", ".join(f"{c.parent.title}!{c.coordinate} {was!r} is {now!r} now" for c, was, now in self.renamed))
        for (t, r, c), (text, _, end) in self.titled.items():
            said.append(f"{t}!{R.name_of('col', c)}{r} says {text!r}, and figures under it go to {end} now: change one or the other")
        if self.carried:
            rows = [f"{t}!{', '.join(c.coordinate for c in cells)}" + (f" ({name})" if name else "") + f" {_plainly(v, cells[0])}" for (t, *_), (name, v, cells) in self.carried.items()]
            last.append("typed figures carried over from the last period, not worked out, so check them: " + ", ".join(rows[:40]) + (f" and {len(rows) - 40} more rows" if len(rows) > 40 else ""))
        if self.counted:
            last.append("typed figures that went up by one each period and go on so, which nobody gave, so check them: " + ", ".join(
                f"{t}!{', '.join(c.coordinate for c in cells)}" + (f" ({name})" if name else "") + f" {_plainly(cells[-1].value, cells[-1])}" for (t, *_), (name, cells) in self.counted.items()))
        if self.reads:
            then.append("moved on to the new end, because they stand for the end of the model: " + self._pairs(self.reads))
        if self.stays:
            then.append("still read the period they read before, because they are named after it or are set by hand: " + self._pairs(self.stays))
        if self.ranges:
            by: dict = {}
            for k, v in self.ranges.items():
                first, _, now = self.spans.get(k, (0, 0, 0))
                by.setdefault((first, now), {})[k] = v
            for (first, now), xs in by.items():
                then.append(f"{len(xs)} formula{'s that end' if len(xs) > 1 else ' that ends'} on the last period now end{'' if len(xs) > 1 else 's'} on the new one"
                            + (f", over {now} periods instead of {first}" if now else "") + ": " + self._pairs(xs, 6))
        if self.rows:
            said.append("each period has a row of its own here, so the new one has, too, and what adds them up reads it: "
                        + ", ".join(f"{c.parent.title}!{'row' if o == 'row' else 'column'} {R.name_of(o, c.row if o == 'row' else c.column)} ({name})" for c, o, name in self.rows))
        mixed = self._mixed()
        if mixed:
            said.append("rest on the new end and on the period before it at once, through the cells above, so change what is named after the old period or point it on: " + self._pairs(mixed, 8))
        if self.names:
            then.append("names that read the last period or are new: " + ", ".join(self.names.values()))
        if self.counts:
            said.append("a typed number of periods was raised with them in " + self._pairs({k: (c, self.label(c)) for k, c in self.counts.items()}))
        moved = [(c, self.label(c)) for k, c in self.cells.items() if k in self.first and k in self.old and self._changed(k, c)]
        if moved:
            said.append("figures of periods that were there before changed, because their formulas count or read the last period: " + ", ".join(_spans(moved)[:12])
                        + (" and more" if len(_spans(moved)) > 12 else ""))
        if out:
            said.append("not rolled: " + ", ".join(out))
        far = [(c, self.label(c)) for k, c in self.cells.items() for v in [_raw(c.value)] if R._is_formula(v) and _BY_COUNT.search(v) and self._reads_group(c) and self.origin(c) not in self.old]
        if far:
            said.append("count their way to a cell with OFFSET or INDIRECT, which a roll can't follow, so check that they read what they should: " + self._pairs({id(c): (c, n) for c, n in far}, 6))
        if self.along:
            then.append("read the new period now, because what they read got longer: " + self._pairs(self.along, 6))
        if self.unknown:
            ends = [c for c, _ in (*self.reads.values(), *self.ranges.values(), *self.along.values())]
            said.append(f"{len(self.unknown)} formula{'s' if len(self.unknown) > 1 else ''} could not be worked out here, so look at them in Excel: "
                        + ", ".join(f"{t}!{R.name_of('col', c)}{r}" for t, r, c in self.unknown[:6]) + (" and more" if len(self.unknown) > 6 else "")
                        + ". For them and what reads them it isn't proved that the roll changed nothing else" + (", so compare what follows the new end: " + ", ".join(_spans([(c, "") for c in ends])[:12]) if ends else ""))
        return [*said, *dict.fromkeys(self.told), *then, *last]

    def _mixed(self) -> dict:
        """The first formulas that bring together what moved on to the new end and what stayed: a terminal value of 2030 with the discount factor of 2031."""
        def onward(cells):
            keys = [k for c in cells for k in [self._key(c)] if k in self.b.cells]
            return {*keys, *(getattr(y, "key", y) for y in self.b.after(keys))}
        old = [c for c, _ in self.stays.values() if self._key(c) in self.b.cells and not self.home(self.b.cells[self._key(c)], self.group)]
        if not old or not self.reads:
            return {}
        a, z, out = onward(old), onward([c for c, _ in (*self.reads.values(), *self.ranges.values())]), {}
        for key in a & z:
            x = self.b.cells[key]
            reads = {y.key for y in self.b.reads(x)}
            if reads & (a - z) and reads & (z - a) and not is_check(x):
                cell = self.wb[x.sheet]._cells[x.r, x.c]
                out[id(cell)] = (cell, self.label(cell))
        return out

    def follow(self) -> None:
        """Results that are named after the old end and meet others that moved on to the new one, "Exit EBITDA 2029E" times a multiple less the debt at the end: they
        are one answer, so they go along and their name says the new period. Where the name can't be changed, nothing is."""
        reads = [c for c, _ in self.reads.values() if self._key(c) in self.b.cells]
        if not reads:
            return
        z = {self._key(c) for c in reads}
        z |= {y.key for y in self.b.after(list(z))}
        for k, (cell, name) in list(self.stays.items()):
            x = self.b.cells.get(self._key(cell)) if not isinstance(k, tuple) else None
            if x is None or x.f is None or self.home(x, self.group):
                continue
            own = {x.key, *(y.key for y in self.b.after([x.key]))}
            meets = [y for key in own & z for y in [self.b.cells[key]] if not is_check(y)
                     for got in [{w.key for w in self.b.reads(y)}] if got & (own - z) and got & (z - own)]
            if not meets:
                continue
            ps, moves = pieces(x.f, x.sheet), []
            for i in range(1, len(ps), 2):
                ln = _finds(ps[i], self.group)
                if ln is None or not ps[i].ends(ln.axis):
                    continue
                ends = ps[i].ends(ln.axis)
                hit = ln.hit(ends[-1][1])
                old = [c for c in ln.of(hit[0].key) if id(ln.cell(ln.heads[0], c.pos)) not in self.twin] if hit else []
                if old and hit[0] is old[-1] and ln.of(hit[0].key)[-1] is not hit[0]:
                    moves.append((ends, ln, hit, ln.of(hit[0].key)[-1]))
            if not moves:
                continue
            _, ln, (was, _), new = moves[0]
            label = next((c for p in range(cell.column - 1, 0, -1) for c in [cell.parent._cells.get((cell.row, p))] if c is not None and isinstance(c.value, str) and not R._is_formula(c.value)
                          and any(w.kind == "cal" and w.end == was.at.end and w.span == was.at.span for w in P.named_in(c.value))), None)
            text = P.text_on(label.value, was.at, new.at) if label is not None else None
            if not text or text == label.value:
                y = self.wb[meets[0].sheet]._cells[meets[0].r, meets[0].c]
                raise Refused(f"{self.say(cell, name)} is named after {ln.shown(was)}, and {self.say(y, self.label(y))} brings it together with results that go on to {ln.shown(new)}. "
                              f"Say which period they should all stand for, and change the name of {cell.parent.title}!{cell.coordinate} or leave the period out of it first")
            for ends, _, (c, d), to in moves:
                if len(ends) > 1 and ends[0][1] == ends[-1][1]:
                    ends[0][1] = to.pos + d
                ends[-1][1] = to.pos + d
            _put(cell, text_of(ps))
            self.renamed.append((label, label.value, text))
            label.value = text
            self.meant.add(id(label))
            del self.stays[k]
            self.reads[id(cell)] = (cell, text if name == self.renamed[-1][1] else name)
        if self.renamed:
            self.refresh()

    def _reads_group(self, cell) -> bool:
        ps = pieces(_raw(cell.value), cell.parent.title)
        return any(ln.title.casefold() == (ps[i].sheet or "").casefold() for i in range(1, len(ps), 2) for ln in self.group) or bool(re.search(r"\bINDIRECT\s*\(", _raw(cell.value), re.I))

    def _pairs(self, xs: dict, most: int = 20) -> str:
        """Returns!B4 (Exit EBITDA), Returns!C22:G26: cells next to each other as one."""
        ps = _spans([(c, name) for c, name in xs.values()])
        return ", ".join(ps[:most]) + (f" and {len(ps) - most} more" if len(ps) > most else "")


def _spans(cells: list) -> list[str]:
    """[(cell, name)] as "Sheet!B4 (name)"; cells side by side or one under the other that have the same name, as a range."""
    left: dict = {}
    for c, name in cells:
        left.setdefault((c.parent.title, name), set()).add((c.row, c.column))
    out = []
    for (title, name), at in left.items():
        todo = set(at)
        for r, c in sorted(at):
            if (r, c) not in todo:
                continue
            right, down = c, r
            while (r, right + 1) in todo:
                right += 1
            while all((down + 1, k) in todo for k in range(c, right + 1)):
                down += 1
            todo -= {(i, k) for i in range(r, down + 1) for k in range(c, right + 1)}
            a, z = f"{R.name_of('col', c)}{r}", f"{R.name_of('col', right)}{down}"
            out.append(f"{title}!{a}" + (f":{z}" if a != z else "") + (f" ({name})" if name else ""))
    return out


def _plainly(v, cell=None) -> str:
    """A figure the way its cell shows it: 39.8%, 2.33x. A rounding that would hide the figure gets more digits."""
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        return str(v)
    fmt = str(getattr(cell, "number_format", "") or "").partition(";")[0]
    bare = re.sub(r'"[^"]*"|\\.|\[[^\]]*\]|[_*].', "", fmt)
    form = re.search(r"[0#?][0#?,]*(?:\.([0#?]+))?", bare)
    if form is None or re.search(r"[a-zA-Z/]", bare):
        return f"{v:.10g}"
    k, tail = (100, "%") if "%" in bare else (1, "".join(m[1] or m[2] or "" for m in _WORDS_IN_FORMAT.finditer(fmt) if m[0][0] in '"\\' and m.start() > fmt.find("0")).rstrip())
    n = len(form[1] or "")
    while n < 10 and abs(round(v * k, n) - v * k) > 5e-4 * abs(v * k):
        n += 1
    return f"{v * k:{',' if ',' in form[0] else ''}.{n}f}{tail}"


def _number(v):
    """43, "43", "1,250.5", "(65)" as a number, None when it is none."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return v if v == v and abs(v) != float("inf") else None
    t = str(v).strip().replace("\u2212", "-").replace(" ", "").replace("\u00a0", "")
    neg = t.startswith("(") and t.endswith(")")
    t = t.strip("()")
    if not re.fullmatch(r"[-+]?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?%?", t):
        return None
    n = float(t.rstrip("%").replace(",", "")) / (100 if t.endswith("%") else 1)
    n = -n if neg else n
    return int(n) if n == int(n) and "." not in t and not t.endswith("%") else n


class _Run(_More, Roll):
    def __init__(self, wb):
        self.counts, self.group, self.lines, self.old = {}, [], [], set()
        self.paired: set = set()
        self.renamed: list = []                       # (cell, what it said, what it says): results that were named after the old end and go along
        self.meant: set = set()                       # cells that were there and say something else on purpose: a name, the year of the sale, a terminal value that went on
        self.along: dict = {}                         # results that read the new period because what they read got longer: a name, a table, whole rows
        self.done, self.once, self.emptied, self.onward = set(), set(), [], []         # of the actuals: rows seen, what formulas that went had read, ...
        super().__init__(wb)
        self.cells = {id(c): c for ws in wb.worksheets for c in ws._cells.values()}
        self.first = {**dict.fromkeys(self.cells, None), **self.before}
        self.note()

    def look(self, keys: set | None, step: dict) -> list:
        """The timelines as they stand now; the group is the one the first look chose."""
        self.lines = timelines(self.b)
        if keys is None:
            self.group, out = choose(self.b, self.lines, step.get("sheet"), step.get("to"))
            return out
        for ln in self.lines:
            _own(self.b, ln)
        self.group = [ln for ln in self.lines if self._sign(ln) & keys]
        if not step.get("sheet"):
            self.group += _numbered(self.b, self.group)
        return []

    def _sign(self, ln: Line) -> set:
        return {id(ln.cell(h, c.pos)) for h in ln.heads for c in ln.cols[:2]}


def roll(wb, step: dict) -> list[str]:
    """Roll the workbook (as openpyxl holds it) forward and put in the actuals given. Sentences that say what was done; Refused when it can't be."""
    periods, to = step.get("periods"), step.get("to")
    if periods is not None and (isinstance(periods, bool) or not isinstance(periods, int) or periods < 0):
        raise Refused(f"`periods` is how many to add, 1 or more, but it was {str(periods)[:20]!r}")
    if step.get("actuals") is not None and not isinstance(step["actuals"], list):
        raise Refused("`actuals` is a list of {sheet, cell, value}")
    wants = step.get("actual") not in (None, "") or step.get("actuals")
    if periods == 0 and to in (None, "") and not wants:
        raise Refused("`periods` is 0 and no actuals are given, so there is nothing to do")
    run = _Run(wb)
    left = run.look(None, step)
    out = [ln.title + (f", {'row' if ln.axis == 'col' else 'column'} {R.name_of(_OTHER[ln.axis], ln.heads[0])}" if any(g.title == ln.title for g in run.group) else "") + f" ({_says(ln).partition(' goes ')[2]})"
           for ln in left if _heavy(run.b, ln)]
    goal = _target(run.group, None if periods == 0 and to else periods, to)
    run.old = {id(x) for ln in run.group for k, v in ln.kinds.items() if v == "tied" for c in ln.cols for d in ln.offs for x in [ln.cell(k, c.pos + d)] if x is not None}
    for ln in run.group if goal > run.group[0].end else ():
        x = next((x for x in run.group if x.ws is ln.ws and x.axis != ln.axis and ln.axis == "col" and len({c.pos for c in x.cols} & {k for k, v in ln.kinds.items() if v == "tied"}) > 2
                  and len({c.pos for c in ln.cols} & {k for k, v in x.kinds.items() if v == "tied"}) > 2), None)
        if x is not None:
            raise Refused(f"on {ln.title} the same periods stand over the columns and beside the rows, a table of cohorts, and each new period would need a row and a column of its own. "
                          "That isn't supported, so add them with insert_rows and insert_columns")
    period, given = run.asked(step, run.group) if wants else (None, [])
    held = _verdicts(run.b, run.values)
    keys = {k for ln in run.group for k in run._sign(ln)}
    end, unit = run.group[0].end, _unit(run.group)
    main = run.group[0]
    titles, before = {ln.title: ln.shown(ln.last) for ln in run.group}, {ln.axis + ln.title: ln.last for ln in run.group}
    typed, year = set(), set()                        # what a typed number that counts the periods would say, and what counts the quarters of a year
    for ln in run.group:
        fine = ln.of(min(ln.steps, key=lambda k: ln.steps[k] or 99))
        typed |= {len(fine), len(fine) - 1, sum(not W.actual(_marks(ln, c)) for c in fine)}
        year |= {12 // fine[0].at.span} if ln.kind == "cal" and fine[0].at.span < 12 else set()
    while end < goal:
        end += unit
        n = max(len(ln.of(min(ln.steps, key=lambda k: ln.steps[k] or 99))) for ln in run.group)
        gaps, groups = run.gaps(), run.group
        run.on(run.group, end)
        run.refresh()
        run.look(keys, step)
        main = max(run.group, key=lambda ln: len(ln.cols), default=main)
        if not run.group or max(ln.end for ln in run.group) != end:
            if any(len(ln.offs) > 1 or ln.twins > 1 for ln in (main, *run.group)):
                raise Refused(f"{main.title} has several columns for each period, such as actual, budget and variance, and a new period can't be told from what stands behind the last one. "
                              "Put in the new columns with insert_columns and fill them from the period before")
            raise Refused(next((t for ln in groups for t in [run.parted(ln)] if t), f"the headings of {main.title} don't read as one timeline any more with the new period in it") + ", so nothing was changed")
        if run.rooted(gaps) | run.powers(n):
            run.refresh()
        run.mend(held, n)
    run.look(keys, step)
    if run.counted_off():
        run.refresh()
        run.look(keys, step)
    run.left_out()
    run.follow()
    if run.exits(list(before.values())[0], main.last):
        run.refresh()
        run.look(keys, step)
    run.gate(held)
    run.prove()
    run.told += run.unsure(typed, year)
    rolled = {ln.title: ln.shown(ln.last) for ln in run.group if any(id(ln.cell(ln.heads[0], c.pos)) in run.twin for c in ln.cols)}
    for t, was in titles.items() if rolled else ():
        if t not in rolled:
            run.told.append(f"{t} still ends with {was}, so {main.shown(main.last)} isn't in it")
    run.zeros()
    said = run.tell(rolled, out if rolled else [])
    if period:
        said_before = len(run.told)
        run.look(keys, step)
        more, compare = run.actuals(period, given)
        run.refresh()
        now = _verdicts(run.b, run.values)
        run.look(keys, step)
        for (t, r, c), v in run.values.items():
            cell = wb[t]._cells[r, c]
            if is_error(v) and not is_error(run.first.get(run.origin(cell))):
                raise Refused(f"with these actuals {run.say(cell, run.label(cell))} would show {v}")
        for cell, v in compare:
            got = run.values.get(run._key(cell), _raw(cell.value))
            digits = len(repr(v).partition(".")[2]) if isinstance(v, float) else 0
            if isinstance(got, (int, float)) and abs(got - v) > max(.5 * 10 ** -digits, 1e-9 * abs(v)) + 1e-9:
                more.append(f"{run.say(cell, run.label(cell))} works out to {_plainly(got, cell)} and the figure given for it is {_plainly(v, cell)}, {_plainly(abs(got - v), cell)} apart: its formula was kept, "
                            "so one of the figures it reads is missing or different")
        for key, was in held.items():
            if was and now.get(key) is False:
                more.append(f"the check {run.say(run.cells[key], run.label(run.cells[key]))} held with the forecast and doesn't with these actuals")
        for x, was, nxt in run.onward:
            z = run.values.get(run._key(x), x.value)
            if isinstance(was, (int, float)) and isinstance(z, (int, float)) and abs(was - z) > 1e-9:
                more.append(f"{run.say(x, run.label(x))} is worked out from the actual figures now, {_plainly(z, x)} instead of {_plainly(was, x)}, and the periods after it read on from it, "
                            f"from {nxt.coordinate}: type the forecast there if it should stay")
        more += run.idle()
        said += more + [s for s in dict.fromkeys(run.told[said_before:])]
    return said
