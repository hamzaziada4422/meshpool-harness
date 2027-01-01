"""What an edit of a workbook did, for the end of the tool's reply: the cells changed with what stood there, the main results before and after, the results that rest
on a changed cell and stand where they stood, with the reason, the checks that held and fail now, and the errors that are new.

    report(before, after, moves, changed)       before: the file's bytes as it was; after: the changed file, its results stored in it; moves: what xl_refs.moves(wb)
                                                noted, or the saver's Steps; changed: {(sheet, "B2")} as xl_carry found them, None when that isn't known

A result is said to stand still only when it rests on a changed cell by the workbook's own formulas, and the reason is read from the workbook as well: the formula where
the change stops, with the figures it reads there, or a typed figure in a row of formulas that moved. Nothing is guessed: what can't be known isn't said.

modelmap.py (excel_whatif, excel_diff) compares two versions of a workbook with the same functions."""
from __future__ import annotations

import math
import re
import warnings
from collections import Counter, defaultdict
from html import unescape

from engines.sheets import effect
from engines.sheets import words as W
from engines.sheets.graph import Book, Cell, is_check, letters, verdict
from engines.sheets.shake import Machine, _flag, is_gap, passes
from engines.sheets.trace import Tracer, figure, place
from meshpool_harness import xl_cells as XC
from meshpool_harness import xl_package as PK
from meshpool_harness import xl_refs as XR
from meshpool_harness import xl_replay as RP
from meshpool_harness.xl_cut import _REF, Sheet, _at

LARGE, MANY = 200_000, 50_000            # cells and formulas; above either the workbook isn't taken apart for this (0.1 ms a formula), and that is said
LINES, RESULTS, NAMED = 8, 6, 6          # lines of changed cells, of main results, and cells named in one line
CHANCE = re.compile(r"(?i)\b(RAND|RANDBETWEEN|RANDARRAY|NOW)\s*\(")
_BY_TEXT = re.compile(r"(?i)\b(INDIRECT|OFFSET|ADDRESS|EVALUATE)\s*\(")
_SCALES = {1e3: "k", 1e5: "lakh", 1e6: "m", 1e7: "crore", 1e9: "bn"}


# ------------------------------------------------------------------------------------------------ two values of one cell (modelmap.py uses these, too)
def number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def alike(x, y) -> bool:
    """The same value: 10 and 10.0 are, 10 and the text "10", or TRUE and 1, are not; the last digits of a calculation don't count."""
    if number(x) and number(y):
        return math.isclose(x, y, rel_tol=1e-9, abs_tol=1e-9)
    if number(x) or number(y) or isinstance(x, bool) or isinstance(y, bool):
        return x is y
    return x == y


def points_of(d) -> str:
    d = round(100 * d, 1 if abs(d) >= 0.001 else 3)
    return f"{d:+g} point{'' if abs(d) == 1 else 's'}"


def moved_by(d) -> str:
    """How far a result moves, in words."""
    return "from nothing" if math.isinf(d) else f"{d:+.1%}" if abs(d) < 10 else f"{1 + d:,.0f} times" if d > 0 else f"{d:+,.0%}"


def change(x, y, fmt="") -> str:
    """" +4.2%", or the difference where a share says nothing. A result that is itself a percentage moves by points: 15.3% to 13.1% is -2.2 points."""
    if number(x) and number(y) and "%" in str(fmt or ""):
        return points_of(y - x)
    if not number(x) or not number(y) or not x:
        return ""
    return moved_by((y - x) / abs(x))


def check_cells(b: Book) -> list:
    """The cells of a workbook that are called a check and answer yes or no."""
    on = {s for s in b.sheets if W._has(s, W.CHECK)}
    return [x for x in b.formulas if is_check(x) and (x.sheet in on or W._has(b.name(x), W.CHECK)) and verdict(x.v) is not None]


# ------------------------------------------------------------------------------------------------ the cells as they stand in the file
class _Value:
    __slots__ = ("value",)

    def __init__(self, value):
        self.value = value


class _Sheet:
    def __init__(self, title: str):
        self.title, self._cells = title, {}


class _File:
    """What each cell of a file holds or shows, from its XML: openpyxl would have to open it once for the formulas and once more for the results."""

    def __init__(self, data: bytes):
        k = PK.Package(data)
        from meshpool_harness.xl_light import _shared
        self.texts = None
        self._texts = lambda: _shared(k)
        self.sheets = {s["name"]: Sheet(s["name"], s["part"], k.text(s["part"])) for s in k.sheets() if s["kind"] == "worksheet"}
        self.titles = [s["name"] for s in k.sheets()]
        self.k = k

    def large(self) -> str:
        """How much it holds, in words, when that is too much."""
        cells, formulas = (sum(s.xml.count(f"<{s.p}{tag}") for s in self.sheets.values()) for tag in ("c ", "f"))
        return f"{cells:,} cells" if cells > LARGE else f"{formulas:,} formulas" if formulas > MANY else ""

    def grids(self) -> list:
        """(sheet, range, first row, first column, last row, last column) of the what-if tables."""
        out = []
        for t, s in self.sheets.items():
            for m in re.finditer(rf"<{re.escape(s.p)}f\s[^<>]*dataTable[^<>]*>", s.xml) if "dataTable" in s.xml else ():
                if ":" in (ref := PK.attrs(m[0]).get("ref", "")):
                    out.append((t, ref, *_at(ref.partition(":")[0]), *_at(ref.partition(":")[2])))
        return out

    def cells(self, title: str, want: set | None = None) -> dict:
        """{(row, column): (is it a formula, what it holds or shows)} of a sheet, or of these cells of it."""
        s, out = self.sheets[title], {}
        value = re.compile(rf"<{re.escape(s.p)}v(?:\s[^<>]*)?(?:/>|>([^<]*)</)")
        refs = None if want is None else {f"{letters(c)}{r}" for r, c in want}
        data = s.xml
        if refs is not None and len(refs) <= 50 and (few := s.few(refs)) is not None:
            data = "".join(data[a:b] for a, b in few.values())
        for m in s.cell.finditer(data):
            r = _REF.search(m[1] or "")
            if r and m[2] and (refs is None or r[1] in refs):
                out[_at(r[1])] = f"<{s.p}f" in m[2], self._value(s, PK.attrs(m[1]).get("t", "n") if " t=" in m[1] else "n", m[2], value)
        return out

    def _value(self, s, kind: str, inner: str, value):
        if kind == "inlineStr":
            return unescape("".join(re.findall(rf"<{re.escape(s.p)}t(?:\s[^<>]*)?>([^<]*)<", inner))) or None
        m = value.search(inner)
        text = m[1] if m else None
        if text is None or text == "" and kind != "str":
            return None
        if kind == "s":
            if self.texts is None:
                self.texts = self._texts()
            return self.texts[int(text)]
        if kind == "b":
            return text.strip() in ("1", "true")
        if kind in ("str", "e", "d"):
            return unescape(text)
        v = float(text)
        return int(v) if v.is_integer() and abs(v) < 1e15 else v


def _dated(v, fmt: str, epoch):
    """The day behind a number that is shown as one."""
    from openpyxl.styles.numbers import is_date_format
    from openpyxl.utils.datetime import from_excel
    if not number(v) or not is_date_format(str(fmt or "")):
        return v
    try:
        return from_excel(v, epoch)
    except (ValueError, OverflowError):
        return v


# ------------------------------------------------------------------------------------------------ the report
class _Edit:
    """Both versions of the workbook, each cell of the old one at the place it has now."""

    def __init__(self, before: bytes, after: bytes, moves, changed, steps=()):
        self.old, self.new, self.steps = _File(before), _File(after), list(steps)
        self.went = moves if isinstance(moves, RP.Steps) else RP.Steps(list(moves or ()), self.old.titles)
        self.name_of = {self.went.places[t].title: t for t in self.old.sheets if t in self.went.places and t not in self.went.gone}      # {title now: title then}
        self.changed = None if changed is None else {(t, *_at(ref)) for t, ref in changed}
        self.was: dict = {}                    # {(sheet, row, column): (is it a formula, what it held or showed)}, by the place now
        self.now: dict = {}
        self.home: dict = {}                   # {place now: place then} where the two differ

    # ---- reading
    def read(self) -> None:
        for title in self.new.sheets:
            self.now.update({(title, *at): x for at, x in self.new.cells(title).items()})
            then = self.name_of.get(title)
            if then is None:
                continue
            move = self.went.places[then]
            for at, x in self.old.cells(then).items():
                to = move.cell(*at)
                if to is not None:
                    self.was[(title, *to)] = x
                    if to != at or then != title:
                        self.home[(title, *to)] = then, *at
        if self.changed is None:
            self.changed = self._differ()

    def read_few(self, keys) -> None:
        """Only these cells, named by the place they have now."""
        by = defaultdict(set)
        for t, r, c in keys:
            by[t].add((r, c))
        for title, want in by.items():
            if title not in self.new.sheets:
                continue
            self.now.update({(title, *at): x for at, x in self.new.cells(title, want).items()})
            then = self.name_of.get(title)
            if then is None:
                continue
            maps = self.went.places[then].maps
            back = {at: _back(maps, *at) for at in want}
            held = self.old.cells(then, {x for x in back.values() if x})
            for at, x in back.items():
                if x in held:
                    self.was[(title, *at)] = held[x]
                    if x != at or then != title:
                        self.home[(title, *at)] = then, *x

    def _differ(self) -> set:
        """The cells that hold something else now, where the saver doesn't say."""
        out, both = set(), set()
        for k in self.was.keys() | self.now.keys():
            (fx, x), (fy, y) = self.was.get(k, (False, None)), self.now.get(k, (False, None))
            if fx and fy:
                both.add(k)
            elif fx or fy or not alike(x, y):
                out.add(k)
        old, new = self._texts_of(both, True), self._texts_of(both, False)
        return out | {k for k in both if old.get(k) != new.get(k)}

    def _texts_of(self, keys, old: bool) -> dict:
        """{place now: the formula there}, an old one with its references where those cells are now, so that it can be written back."""
        by, out = defaultdict(dict), {}
        for k in keys:
            t, r, c = self.home.get(k, k) if old else k
            by[t][r, c] = k
        for t, at in by.items():
            f = self.old if old else self.new
            for spot, x in f.sheets[t].formulas(set(at)).items():
                text = f"{{{x.text}}}" if x.kind == "array" else x.text or "=TABLE(...)"
                out[at[spot]] = self.went.text(text, t) if old else text
        return out

    def formulas(self) -> None:
        self.f_was = self._texts_of([k for k in self.changed if self.was.get(k, (False,))[0]], True)
        self.f_now = self._texts_of([k for k in self.changed if self.now.get(k, (False,))[0]], False)

    # ---- the cells changed
    def lines(self, b: Book | None) -> list[str]:
        """What stood in each changed cell and what stands there now, step by step; neighbours that changed the same way in one line."""
        nth = self._steps()
        keys = sorted(self.changed, key=lambda k: (nth.get(k, len(self.steps)), self._order(k)))
        keys = [k for k in keys if k in self.was or k in self.now]
        heads, tell = (b.headings(), Tracer(b).name) if b is not None else ({}, None)
        name = lambda k: [] if tell is None or k not in b.cells or k in heads or isinstance(b.cells[k].v, str) and not number(self.was.get(k, (0, None))[1]) else tell(b.cells[k]).split(" / ")     # a heading has no name but itself
        runs = self._runs(keys, nth, self._shape)
        if len(runs) > LINES:                                          # too many for that: what lies together, whatever it holds
            wide = self._blocks([k for k in keys if k not in nth], lambda k: tuple(side.get(k, (False, None))[0] or side.get(k, (0, None))[1] is not None and 2 for side in (self.was, self.now)))
            runs = [run for run in runs if run[0] in nth] + wide
        out = []
        for run in runs[:LINES]:
            first, last = run[0], run[-1]
            at = place(*first) if len(run) == 1 else f"{place(*first)}:{letters(last[2])}{last[1]}"
            words = [name(k) for k in (first, last)]
            called = " / ".join(w for w in words[0] if w and w in words[1])
            step = f"step {nth[first] + 1}: " if len(self.steps) > 1 and first in nth else ""
            out.append(f"  {step}{at}{f' [{called}]' if called else ''}: {self._told(run, b)}")
        left = [k for run in runs[LINES:] for k in run]
        if left:
            per = Counter(k[0] for k in left)
            out.append(f"  and {len(left):,} more: {', '.join(f'{s} {n:,}' for s, n in per.most_common(6))}")
        return out

    def _order(self, k) -> tuple:
        return list(self.new.sheets).index(k[0]) if k[0] in self.new.sheets else -1, k[1], k[2]

    def _steps(self) -> dict:
        """{changed cell: the number of the step that names it}. Only where no row or column moved: after that a step's own words don't tell its cell any more."""
        out: dict = {}
        moved = {t for t in self.new.sheets if (p := self.went.places.get(self.name_of.get(t))) is not None and p.maps}
        for i, (sheet, area) in enumerate(self.steps):
            if sheet in moved or not area:
                continue
            for k in self.changed:
                if k[0] == sheet and area[0] <= k[1] <= area[2] and area[1] <= k[2] <= area[3]:
                    out[k] = i
        return out

    def _shape(self, k) -> tuple:
        def one(side, texts):
            held, v = side.get(k, (False, None))
            return _relative(texts.get(k, ""), k[1], k[2]) if held else "" if v is None else "typed"
        return one(self.was, self.f_was), one(self.now, self.f_now)

    def _runs(self, keys: list, nth: dict, kind) -> list[list]:
        """Neighbours in a row, else in a column, that changed the same way."""
        left, out = dict.fromkeys(keys), []
        for k in keys:
            if k not in left:
                continue
            best = [k]
            for d in ((0, 1), (1, 0)):
                run, at = [k], k
                while (n := (at[0], at[1] + d[0], at[2] + d[1])) in left and nth.get(n) == nth.get(k) and kind(n) == kind(k):
                    run.append(n)
                    at = n
                best = run if len(run) > len(best) else best
            for x in best:
                del left[x]
            out.append(best)
        return out

    @staticmethod
    def _blocks(keys: list, kind) -> list[list]:
        """Columns of cells that lie together, and side by side with others of the same height: formulas, typed cells and empty ones apart."""
        left, tall = set(keys), []
        for k in keys:
            if k not in left:
                continue
            run = [k]
            while (n := (k[0], run[-1][1] + 1, k[2])) in left and kind(n) == kind(k):
                run.append(n)
            left.difference_update(run)
            tall.append(run)
        by = {(r[0], len(r), kind(r[0])): r for r in tall}
        out = []
        for r in tall:
            block, how = [], kind(r[0])
            while (r := by.pop((r[0], len(r), how), None)) is not None:
                block += r
                r = [(k[0], k[1], k[2] + 1) for k in r]
            out += [block] if block else []
        return out

    def _told(self, run: list, b: Book | None) -> str:
        fmt = lambda k: b.cells[k].fmt if b is not None and k in b.cells else ""
        if len(run) == 1:
            k = run[0]
            old, new = self._held(k, self.was, self.f_was, fmt(k), ", which gave "), self._held(k, self.now, self.f_now, fmt(k), ", which gives ")
            stops = self.was.get(k, (False,))[0] and not self.now.get(k, (False,))[0]
            return f"{old} -> {new}" + (" (the formula is gone, so it no longer follows what it read)" if stops else "")
        out = []
        for side, texts in ((self.was, self.f_was), (self.now, self.f_now)):
            held = [side.get(k, (False, None)) for k in run]
            fs = [k for k, (f, _) in zip(run, held) if f]
            if len(fs) == len(run) and len({self._shape(k)[side is self.now] for k in run}) == 1:
                out.append(f"{_cut(texts.get(run[0], ''), 160)} and so on")
            elif fs:
                out.append(f"{len(fs):,} formulas, the first {_cut(texts.get(fs[0], ''), 160)}")
            elif all(v is None for _, v in held):
                out.append("empty")
            else:
                vs = [_exact(_dated(v, fmt(k), self.epoch), fmt(k)) for k, (_, v) in zip(run, held)]
                out.append(", ".join(vs[:12]) + (f" and {len(vs) - 12:,} more" if len(vs) > 12 else ""))
        return " -> ".join(out)

    def _held(self, k, side: dict, texts: dict, fmt: str, gave: str) -> str:
        f, v = side.get(k, (False, None))
        if not f:
            return "empty" if v is None else _exact(_dated(v, fmt, self.epoch), fmt)
        return _cut(texts.get(k, "a formula"), 240) + ("" if v is None or _not_worked_out(texts.get(k), v) else f"{gave}{figure(_dated(v, fmt, self.epoch), fmt)}")

    epoch = None


def _back(maps: list, r: int, c: int):
    """Where a cell stood before the rows and columns moved; None for one that is new."""
    at = {"row": r, "col": c}
    for m in reversed(maps):
        i = at[m.axis]
        if i >= m.at:
            if m.n > 0 and i < m.at + m.n:
                return None
            at[m.axis] = i - m.n
    return at["row"], at["col"]


def _not_worked_out(f, v) -> bool:
    """An error of LibreOffice, which doesn't know a function of the formula: it says nothing about the workbook, and the reply names such cells already."""
    return bool(f and XC.is_error(v) and XC._not_known_here(f, v))


def _cut(s: str, n: int) -> str:
    return s if len(s) <= n else s[:n].rstrip() + "..."


def _exact(v, fmt: str = "") -> str:
    """A typed value so that it can be written back: every digit of it."""
    if number(v):
        share = "%" in re.sub(r'"[^"]*"|\\.|\[[^\]]*\]', "", str(fmt or ""))
        return f"{float(f'{v * 100:.12g}'):.12g}%" if share else f"{v:,.15g}" if abs(v) >= 10_000 else f"{v:.15g}"       # a year stays 2028
    if isinstance(v, str) and not v.startswith("#"):
        return f'"{_cut(" ".join(v.split()), 160)}"'
    return figure(v)


def _relative(text: str, r: int, c: int) -> str:
    """A formula by the distance of the cells it reads: the same for a formula and its copy."""
    def sub(m):
        if m.group("skip") or not m.group("r1"):
            return m.group(0)
        out = m.group("sheet") or ""
        for col, mark, row in (("c1", "a1", "r1"), ("c2", "a2", "r2")):
            if m.group(row):
                fixed = m.group(col).startswith("$")
                out += f"[{m.group(col) if fixed else XR._number(m.group(col)) - c},{m.group(mark)}{m.group(row) if m.group(mark) else int(m.group(row)) - r}]"
        return out
    return XR._REFS.sub(sub, text)


def asked(operations: list, titles: list, active: str) -> list:
    """(sheet, (first row, first column, last row, last column) or None) of what each step writes, for `steps`."""
    out = []
    for o in operations:
        ref, sheet = str(o.get("cell") or o.get("start") or o.get("range") or ""), o.get("sheet") or active
        if "!" in ref:
            sheet, ref = ref.rsplit("!", 1)
            sheet = sheet.strip().strip("'").replace("''", "'")
        got = next(iter(XR.refs(ref.replace("$", "").strip().upper())), None)
        if got is None or sheet not in titles:
            out.append((sheet, False if o.get("op") in ("add_like", "roll_forward") else None))           # False: a step that puts in cells of its own
            continue
        _, c1, r1, c2, r2, _ = got
        r1, c1, r2, c2 = r1, XR._number(c1), r2 or r1, XR._number(c2 or c1)
        rows = o.get("values")
        if isinstance(rows, list) and rows:
            r2, c2 = max(r2, r1 + len(rows) - 1), max(c2, c1 + max(len(x) if isinstance(x, list) else 1 for x in rows) - 1)
        out.append((sheet, (r1, c1, r2, c2)))
    return out


def report(before: bytes, after, moves, changed, steps=(), closure=None) -> str:
    """See above. steps: what asked() gives, so that the cells are told in the order of the steps. closure: {(sheet, "B2")} of the formulas that could rest on the
    change, as the saver found them, for a workbook that is too large to be taken apart here."""
    data = after if isinstance(after, bytes) else open(after, "rb").read()
    e = _Edit(before, data, moves, changed, steps)
    if size := e.new.large():
        return _large(e, size, closure)
    e.read()
    if not e.changed and all(k in e.now and e.now[k][0] == f and (alike(v, e.now[k][1]) or f and v is None) for k, (f, v) in e.was.items()):
        return ""                                        # rows or columns moved, and every figure is what it was
    e.formulas()
    b = _book(e, data)
    out = []
    cells = e.lines(b)
    if cells:
        out += ["Cells changed, with what stood there:", *cells]
    if b.formulas:
        out += _results(e, b, {c for x in cells if "which gives" in x for c in [x.strip().partition(" ")[0].rstrip(":")]})
    return "\n".join(out)


def _book(e: _Edit, data: bytes) -> Book:
    import io

    from openpyxl import load_workbook
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = load_workbook(io.BytesIO(data), keep_links=False)
    e.epoch = wb.epoch

    class Values:
        sheetnames = [ws.title for ws in wb.worksheets]
        worksheets = [_Sheet(t) for t in sheetnames]
        by = dict(zip(sheetnames, worksheets))

        def __getitem__(self, title):
            return self.by[title]
    for ws in wb.worksheets:
        cells = ws._cells
        Values.by[ws.title]._cells = {(r, c): _Value(_dated(v, cells[r, c].number_format if (r, c) in cells else "", wb.epoch))
                                      for (t, r, c), (f, v) in ((k, x) for k, x in e.now.items() if k[0] == ws.title) if v is not None}
    return Book(wb, Values(), limit=10 ** 9)


def _results(e: _Edit, b: Book, shown: set = frozenset()) -> list[str]:
    """shown: the changed cells whose result is told with them already."""
    now = lambda k: e.now.get(k, (False, None))[1]
    was = {k: v for k, (_, v) in e.was.items()}
    rest = {x.key for x in b.after(e.changed)}
    if any(now(k) is None and k in b.cells and b.cells[k].f for k in rest):         # left out, and the reply says so already: nothing can be compared
        return []
    m = Machine(b, work=False)
    luck = {x.key for x in b.formulas if CHANCE.search(re.sub(r'"[^"]*"', '""', x.f))}
    grids = {(t, ref): {(t, r, c) for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)} for t, ref, r0, c0, r1, c1 in e.new.grids()}
    luck |= {k for ks in grids.values() for k in ks}                # told as a table, below
    luck |= (strange := {x.key for x in b.formulas if _not_worked_out(x.f, now(x.key))})
    unsure = strange | {x.key for x in b.after(strange)}
    luck |= {x.key for x in b.after(luck)}
    _never_calculated(e, b, was, rest)
    known = lambda k: k in was and (was[k] is not None or not e.was[k][0])
    moved = {x.key for x in b.formulas if known(x.key) and not alike(was[x.key], now(x.key)) and x.key not in luck}
    every = [x for x in effect.outputs(b, m) if x.key not in luck]
    main = [x for x in every if x.key not in e.changed]
    # a result whose own formula went on to the new period is a result all the same: what it was and what it is
    again = {x.key for x in every if x.key in e.changed and x.key in moved and x.f and e.was[x.key][0] and place(*x.key) not in shown}
    out, told = [], [x for x in every if x.key in again or x.key not in e.changed and (x.key in moved or x.key not in was and x.key in rest)]
    if told:
        out += ["Main results:", *(_line(b, x, was.get(x.key), now(x.key), x.key in was) for x in told[:RESULTS])]
        if len(told) > RESULTS:
            out.append(f"  and {len(told) - RESULTS} more")
    others = moved - e.changed - {x.key for x in told}
    if others:
        ends = [] if told else sorted((b.cells[k] for k in others if not b.is_read(k)), key=lambda x: e._order(x.key))[:3]
        out += [f"Moved with it: {'; '.join(_line(b, x, was[x.key], now(x.key)).strip() for x in ends)}"] if ends else []
        per = Counter(sorted((k[0] for k in others - {x.key for x in ends} if now(k) is not None), key=list(b.sheets).index))
        out += [f"Other figures that moved: {', '.join(f'{n:,} on {s}' for s, n in per.most_common(5))}{f' and {len(per) - 5} more sheets' if len(per) > 5 else ''}"] if per else []
    for (t, ref), ks in grids.items():
        both = [k for k in ks if was.get(k) is not None and now(k) is not None]
        if n := sum(not alike(was[k], now(k)) for k in both):
            out.append(f"What-if table {place(t, *_at(ref.partition(':')[0]))}:{ref.partition(':')[2]}: {n} of its {len(ks)} figures moved")
    out += _still(e, b, m, [x for x in main if known(x.key) and x.key not in moved and was[x.key] is not None], moved, was, now)
    out += _nothing_reads(e, b, m, was, now)
    out += _fails_now(e, b, was, lambda k: known(k) and k not in unsure)
    same = {now(k) for k in strange}
    strange |= {k for k in unsure if now(k) in same}
    errors = [x for x in b.formulas if XC.is_error(now(x.key)) and x.key not in strange and not (x.key in was and (XC.is_error(was[x.key]) or not known(x.key)))]
    if errors:
        bad = {x.key for x in errors}
        first = [x for x in errors if not any(y.key in bad and y.key != x.key for y in b.reads(x))] or errors
        rest_ = len(errors) - len(first[:NAMED])
        out.append("New errors: " + ", ".join(f"{place(*x.key)} {now(x.key)}" for x in first[:NAMED]) + (f" and {rest_:,} more" if rest_ else ""))
    return out


def _named(b: Book, x: Cell) -> str:
    at, label = place(*x.key), effect._label(b, x)
    return at if label == at else f"{at} [{label}]"


def _line(b: Book, x: Cell, old, new, there: bool = True) -> str:
    own, cur = b.unit(x)
    held = b.scale(x) if own not in ("pct", "x", "days", "count", "bps") else None
    if held and held[1] == 1:                            # "USD in millions" over the sheet
        from meshpool_harness.xl_habits import _says
        held = next((u for t in (b.section(*x.key), b._corner_of(x), b._notes[x.sheet]) for u in [_says(t) if t else None] if u and u[0] == held[0] and u[1] > 1), held)
    unit = " ".join(t for t in (held[0], _SCALES.get(held[1], "")) if t) if held else {"x": "x", "days": "days"}.get(own, "")
    epoch = b.wb.epoch
    text = f"  {_named(b, x)}: "
    if not there:
        return text + f"{figure(_dated(new, x.fmt, epoch), x.fmt)}{f' {unit}' if unit else ''} (new)"
    if unit and (new is None or figure(new, x.fmt) == figure(None, x.fmt)):
        unit = ""
    text += f"{figure(_dated(old, x.fmt, epoch), x.fmt)} -> {figure(_dated(new, x.fmt, epoch), x.fmt)}{f' {unit}' if unit else ''}"
    if not number(old) or not number(new):
        return text
    by, share = "" if "%" in str(x.fmt or "") else _by(new - old, figure(new, x.fmt)), change(old, new, x.fmt)
    said = ", ".join(t for t in (by, share) if t)
    return text + (f" ({said})" if said else "")


def _by(d: float, shown: str) -> str:
    """A difference with the decimals of the figure beside it, more where it would be nothing then."""
    places = len(shown.partition(".")[2]) if "e" not in shown else 2
    return f"{d:+,.{places}f}" if round(d, places) else f"{d:+.2g}"


# ---- results that stand still
def _still(e: _Edit, b: Book, m: Machine, main: list, moved: set, was: dict, now) -> list[str]:
    from engines.sheets.effect import _dropdowns
    lists = _dropdowns(b)

    added = any(area is False for _, area in e.steps)

    def acts(k) -> bool:                       # another figure, or another choice of a list; another word for a line is no reason for a result to move
        x, y = was.get(k), now(k)
        if added and x is None:                # one more of a kind, and a period more: nothing that stood there has changed
            return False
        return not alike(x, y) and (k in lists or not isinstance(x, str) and not isinstance(y, str) and not (x is None and k not in e.was and k not in b.cells))
    source = {k for k in e.changed if acts(k)}
    if not source or not main:
        return []
    stir, reach = moved | source, {x.key for x in b.after(source)}
    by: dict = defaultdict(list)
    for x in main:
        if x.key in reach:
            wall = _wall(b, x, stir, reach)
            if wall is not None and not _evens_out(b, m, wall, stir, was):
                by[wall.key].append(x)
    for typed, beside in _typed(e, b, moved).items():
        for x in main:
            if x.key not in reach and any(y.key == x.key for y in b.after([typed])):
                by[typed, beside].append(x)
    out, seen = [], set()
    for wall, xs in by.items():
        xs = [x for x in xs if x.key not in seen]
        if not xs or len(out) == 3:
            continue
        seen |= {x.key for x in xs}
        who = ", ".join(f"{_named(b, x)} = {figure(x.v, x.fmt)}" for x in xs[:3]) + (f" and {len(xs) - 3} more" if len(xs) > 3 else "")
        if isinstance(wall[0], tuple):
            t, f = (b.cells[k] for k in wall)
            why = f"{place(*t.key)} is a typed figure ({_exact(t.v, t.fmt)}), and {place(*f.key)} beside it is a formula that moved"
        else:
            why = _reason(b, b.cells[wall], stir)
        out.append(f"{who} did not move: {why}")
    return out


def _wall(b: Book, x: Cell, stir: set, reach: set) -> Cell | None:
    """Where the change stops on its way to x: the nearest formula that reads something that moved and shows what it showed."""
    seen, todo = {x.key}, [x]
    while todo and len(seen) < 20_000:
        y = todo.pop(0)
        reads = b.reads(y)
        if any(z.key in stir for z in reads):
            return y
        for z in reads:
            if z.key in reach and z.key not in seen:
                seen.add(z.key)
                todo.append(z)
    return None


def _evens_out(b: Book, m: Machine, x: Cell, stir: set, was: dict) -> bool:
    """What moved evens out in this formula: shares that add up to 1, a gain here and the same loss there. With one of them back where it was, it gives another
    figure, so nothing keeps the change from it and nothing is amiss."""
    held = [z for z in b.reads(x) if z.key in stir and z.key in was]
    return len(held) > 1 and any((v := m.alone(x, {z.key: was[z.key]})) is not None and not alike(_number_of(v), _number_of(x.v)) for z in held[:20])


def _number_of(v):
    return float(v) if number(v) else v


def _reason(b: Book, x: Cell, stir: set) -> str:
    """The formula at which a change stops, and the other single cells it reads: the switch, the limit, the nought it is multiplied with."""
    others = {}
    for n in x.refs:
        if (n[2], n[3]) == (n[4], n[5]) and n[1:4] not in stir and (y := b.cells.get(n[1:4])) is not None:
            others[y.key] = f"{place(*y.key)} = {figure(y.v, y.fmt)}"
    held = [t for _, t in zip(range(3), others.values())]
    return f"{place(*x.key)} reads the change and still gives {figure(x.v, x.fmt)} by {_cut(x.f, 160)}" + (f", with {', '.join(held)}" if held else "")


def _typed(e: _Edit, b: Book, moved: set) -> dict:
    """{a typed figure: the formula before it}: a gap in a row of formulas along time, where the ones before it moved and a copy of the last one would have moved, too."""
    out = {}
    for t in b.tables:
        if t.of != "period":
            continue
        order = [i for i in t.order() if t.heads[i].period]
        for ln in t.lines:
            cells = [(i, ln.cells[i]) for i in order if i in ln.cells]
            for (i, f), (j, x) in zip(cells, cells[1:]):
                if not x.typed or x.key in e.changed or f.key not in moved or f.tree is None or f.link is not None or t.heads[i].period[0] != t.heads[j].period[0]:
                    continue
                like = sum(1 for _, y in cells if y.tree is not None and _relative(y.f, y.r, y.c) == _relative(f.f, f.r, f.c))
                dr, dc = x.r - f.r, x.c - f.c
                reads = {(n[1], n[2] + (0 if n[6][0] else dr), n[3] + (0 if n[6][1] else dc)) for n in f.refs if (n[2], n[3]) == (n[4], n[5])}
                if like > 1 and reads & (moved | e.changed):
                    out[x.key] = f.key
    return out


def _nothing_reads(e: _Edit, b: Book, m, was: dict, now) -> list[str]:
    """Changed inputs that no formula, chart, rule or list reads; a cell that was empty is something new, and no heading is an input. Only where another figure of the same column or row is read: a column of data that nothing adds up
    is no input, and a formula that finds its cells by text, or a macro, could read any."""
    ks = [k for k in sorted(e.changed, key=e._order) if number(now(k)) and number(was.get(k)) and not e.now[k][0] and not e.was[k][0] and not alike(was[k], now(k)) and not b.is_read(k)]
    if not ks or any("vbaProject" in n for n in e.new.k.names()) or any(_BY_TEXT.search(x.f) for x in b.formulas) or b.unread:
        return []
    heads = b.headings() | {h.cell.key for side in (b.head_rows, b.head_cols) for hs in side.values() for of in hs.values() for h in of.values() if h.period}
    seen = _named_elsewhere(b.wb, e.new.k)
    out = []
    for k in ks:
        if k in heads or any(s == k[0] and r1 <= k[1] <= r2 and c1 <= k[2] <= c2 for s, r1, c1, r2, c2 in seen):
            continue
        near = [y for y in (*b.down(k[0], k[2]), *b.by_sheet[k[0]].get(k[1], {}).values()) if y.typed and y.key != k and y.key not in heads]
        if any(b.is_read(y.key) for y in near[:400]):
            out.append(k)
    return [f"Nothing rests on {', '.join(place(*k) for k in out[:NAMED])}{f' and {len(out) - NAMED} more' if len(out) > NAMED else ''}: no formula or chart of the workbook reads "
            f"{'it' if len(out) == 1 else 'them'}, so no figure followed the change"] if out else []


def _named_elsewhere(wb, k) -> list:
    """(sheet, first row, first column, last row, last column) of what charts, colour rules, drop-downs, names, pivot tables and sparklines read."""
    out = []

    def take(text, sheet):
        for s, c1, r1, c2, r2, _ in XR.refs(str(text)):
            if s or sheet:
                out.append((s or sheet, r1, XR._number(c1), r2 or r1, XR._number(c2 or c1)))
        for s, a, z in re.findall(r"(?:('(?:[^']|'')+'|[\w.]+)!)?\$?([A-Z]{1,3}):\$?([A-Z]{1,3})(?![\w(])", str(text)):
            out.append((s.strip("'").replace("''", "'") or sheet, 1, XR._number(a), 1_048_576, XR._number(z)))
        return text
    XR.each_formula(wb, lambda text, sheet, cell, sqref: text if cell is not None else take(text, sheet))
    for part in k.names():
        if re.match(r"xl/(?:charts|chartEx|drawings|pivotCache|slicer|timeline|ctrlProps)", part) and part.endswith((".xml", ".vml")):
            raw = k.text(part)
            for t in re.findall(r"<(?:\w+:)?(?:f|FmlaLink|FmlaRange)(?:\s[^<>]*)?>([^<]+)</", raw) + re.findall(r'(?:textlink|fmlaLink|fmlaRange)="([^"]+)"', raw):
                take(unescape(t), None)
            for tag in re.findall(r"<worksheetSource\b[^<>]*>", raw):
                a = PK.attrs(tag)
                if a.get("ref") and a.get("sheet"):
                    take(f"'{unescape(a['sheet'])}'!{a['ref']}", None)
    for s in k.sheets():
        if s["kind"] == "worksheet":
            for t in re.findall(r"<(?:\w+:)?f>([^<]+)</(?:\w+:)?f>", re.split(r"</(?:\w+:)?sheetData>|<(?:\w+:)?sheetData\s*/>", k.text(s["part"]))[-1]):
                take(unescape(t), s["name"])
    return out


# ---- checks
def _holds(b: Book, x: Cell, v) -> bool | None:
    got = verdict(v) if not number(v) else _flag(x, v)
    return got if got is not None else abs(v) <= 0.011 if number(v) and is_gap(b, x) else None


def _fails_now(e: _Edit, b: Book, was: dict, known) -> list[str]:
    called = check_cells(b)
    on, mine = {s for s in b.sheets if W._has(s, W.CHECK)}, {x.key for x in called}
    fails, turned = [], []
    for x in b.formulas:
        if not known(x.key) or alike(was[x.key], x.v) or not (x.key in mine or number(x.v) or isinstance(x.v, str) and is_check(x)):
            continue
        if _holds(b, x, was[x.key]) is not True or _holds(b, x, x.v) is not False or number(x.v) and passes(b, x):
            continue
        labelled = x.key in mine or number(x.v) and (x.sheet in on or W._has(b.name(x), W.CHECK) or is_gap(b, x))
        (fails if labelled else turned).append(x)
    say = lambda xs: "; ".join(f"{_named(b, x)}: {figure(was[x.key], x.fmt)} -> {figure(x.v, x.fmt)}" for x in xs[:NAMED]) + (f" and {len(xs) - NAMED} more" if len(xs) > NAMED else "")
    turned = [x for x in turned if isinstance(x.v, str)]
    return ([f"Held before and fails now: {say(fails)}"] if fails else []) + ([f"Answers that turned: {say(turned)}"] if turned else [])


# ---- a workbook whose results were never stored
def _never_calculated(e: _Edit, b: Book, was: dict, rest: set) -> None:
    """The figures from before of formulas that held no result: the changed cells are put back into the evaluator of shake.py, which is trusted only where it gives what
    the calculated workbook shows. What stays unknown isn't compared."""
    blank = [k for k in rest if k in e.was and e.was[k][0] and was.get(k) is None and k not in e.changed]
    if not blank or len(e.changed) > 300 or any(p.maps and any(x.n < 0 for x in p.maps) for p in e.went.places.values()) or e.went.gone:
        return
    put = {}
    for k in e.changed:
        f, v = e.was.get(k, (False, None))
        x, why = effect._new_cell(b, {"cell": place(*k), "formula": e.f_was.get(k)} if f else {"cell": place(*k), "value": v})
        if x is None:
            return
        put[k] = x
    m = Machine(b, seconds=3.0)
    if m.why:
        return
    try:
        got, _ = m.repair(put, blank)
    except (TimeoutError, RecursionError):
        return
    was.update(got)
    untouched = [k for k, (f, v) in e.was.items() if f and v is None and k not in rest and k not in e.changed and k in b.cells]
    was.update({k: e.now[k][1] for k in untouched if k in e.now})


# ------------------------------------------------------------------------------------------------ a large workbook
def _large(e: _Edit, size: str, closure) -> str:
    """The cells changed, and what the formulas that could rest on them (the saver's list) gave and give now. The main results aren't looked for, and that is said."""
    if e.changed is None or closure is None:
        return f"Not looked at, because the workbook has {size}: what this change does to its other cells."
    rest = {(t, *_at(ref)) for t, ref in closure}
    e.read_few(e.changed | rest)
    e.formulas()
    out = ["Cells changed, with what stood there:", *e.lines(None)] if e.changed else []
    both = [k for k in rest - e.changed if k in e.was and k in e.now and e.was[k][1] is not None and e.now[k][1] is not None]
    moved = [k for k in both if not alike(e.was[k][1], e.now[k][1])]
    if moved:
        out.append(f"Figures that moved with it: {len(moved):,} of the {len(both):,} that could rest on it ({', '.join(f'{s} {n:,}' for s, n in Counter(sorted(k[0] for k in moved)).most_common(5))})")
    say = lambda ks: ", ".join(f"{place(*k)} {figure(e.now[k][1])}" for k in sorted(ks, key=e._order)[:NAMED]) + (f" and {len(ks) - NAMED:,} more" if len(ks) > NAMED else "")
    turned = [k for k in moved if isinstance(e.now[k][1], str) and verdict(e.was[k][1]) is True and verdict(e.now[k][1]) is False]
    errors = [k for k in e.changed | rest if XC.is_error(v := e.now.get(k, (0, None))[1]) and not _not_worked_out(e.f_now.get(k), v) and not (k in e.was and (XC.is_error(e.was[k][1]) or e.was[k] == (True, None)))]
    out += [f"Answers that turned: {say(turned)}"] if turned else []
    out += [f"New errors: {say(errors)}"] if errors else []
    if e.changed or moved:
        out.append(f"Not looked at, because the workbook has {size}: which of these are its main results, and results that should have moved and didn't.")
    return "\n".join(out)
