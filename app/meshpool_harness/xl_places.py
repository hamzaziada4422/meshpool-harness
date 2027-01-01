"""Where the cells a step names are now, after the rows an earlier step of the same edit added.

All steps of one edit are written from the sheet as it was read, and add_row puts a line above the total, so "A4", the
total, is in row 5 when the next step is done. Each sheet has a view here: the rows as whoever wrote the steps counts
them (the sheet as it was, then the new lines at its end) and the row each of them is in now. Rows that the steps
themselves insert or delete move in both. When the steps show that the new line was already counted above the total
(they would write over the line they have just added, or add the total up with its own lines), they are taken as given."""
from __future__ import annotations

import re

from meshpool_harness import xl_edit as XE
from meshpool_harness import xl_refs as R

_REF = re.compile(r"(\$?[A-Za-z]{1,3})?(\$?)([1-9]\d*)?(?::(\$?[A-Za-z]{1,3})?(\$?)([1-9]\d*)?)?")


def _number(v) -> int:
    try:
        return max(0, int(float(str(v))))
    except (ValueError, OverflowError):
        return 0


class _Counted:
    """The sheets whose rows are not as the next steps count them, because a step that puts rows in or takes them out was turned away."""

    def __init__(self, wb, ops: str):
        self.names, self.ops = {n: wb[n] for n in wb.sheetnames}, ops.split(", ")      # a sheet this edit makes: a list, as it has no rows yet
        self.here = self.names[wb.active.title]            # the one a step without a name is about
        self.off: dict = {}                                # id of a sheet, or "" for steps without a name: the first row that isn't as counted
        self.out: dict = {}                                # how many rows steps took out of it

    def moves(self, op) -> bool:
        return op in ("add_row", "insert_rows", "delete_rows") or op not in self.ops and bool({"row", "rows"} & set(str(op).split("_")))

    @staticmethod
    def row(o: dict):
        return next((o[k] for k in ("row", "start", "idx") if o.get(k) is not None), None)

    def sheet(self, name):
        return self.names.get(str(name)) if name else self.here

    def fails(self, o: dict, op) -> bool:
        if self.sheet(o.get("sheet")) is None or op not in self.ops:
            return True
        return o.get("values") is None if op == "add_row" else not _number(self.row(o)) or op == "insert_rows" and _number(o.get("count") or o.get("amount")) > 100000

    def missed(self, o: dict, op) -> None:
        from difflib import get_close_matches
        at, on = self.row(o), [self.sheet(o.get("sheet"))]
        if on == [None]:                                   # no sheet of that name: the only one, one with nearly this name, or the one a step without a name is about
            low = {n.casefold(): w for n, w in self.names.items()}
            on = list(low.values()) if len(low) == 1 else ["", *(low[n] for n in get_close_matches(str(o["sheet"]).casefold(), low, 9, .6))]
        for w in on:
            first = _number(at) if at is not None else _number(o["after"]) and _number(o["after"]) + 1 if o.get("after") is not None else 0
            if op == "add_row" and at is None and o.get("after") is None and hasattr(w, "_cells"):      # it would have gone in above the first total
                rows = XE._values_by_row(w)
                first = next((r for r in sorted(rows) if XE._is_total(w, r, rows[r])), max(rows, default=0) + 1) - self.out.get(id(w), 0)
            key = w if w == "" else id(w)
            self.off[key] = min(max(1, first), self.off.get(key, 1 << 30))

    def wrong(self, name, row: int) -> bool:
        low = str(name or "").casefold()
        w = next((w for n, w in self.names.items() if n.casefold() == low), None) if name else self.here
        return row >= min(self.off.get(id(w), 1 << 30), self.off.get("" if not name else None, 1 << 30))

    def names_one(self, o: dict, op) -> str:
        """What in a step names a row that isn't as it was counted, or ""."""
        name = o.get("sheet")
        if self.moves(op) and op != "add_row" and self.wrong(name, 1 << 29) or self.wrong(name, _number(self.row(o))):
            return f"row {self.row(o)}"
        for ref in [*(o.get("cells") or []), *(o.get(k) for k in ("cell", "range", "start"))]:
            on, _, ref = ref.rpartition("!") if isinstance(ref, str) else ("", "", "")
            a = _REF.fullmatch(ref.strip())
            last = max(_number(a.group(3)), _number(a.group(6))) if a else 0
            if last and self.wrong(on.strip().strip("'") or name, last + (len(o.get("values") or [1]) - 1 if op == "set_range" else 0)):
                return ref
        for v in (o.get("value"), o.get("formula"), *(v for row in o.get("values") or [] for v in (row if isinstance(row, list) else [row]))):
            for on, _, r1, _, r2, text in R.refs(v) if R._is_formula(v) else ():
                if self.wrong(on or name, max(r1, r2 or 0)):
                    return f"{text} in a formula"
        return ""


def counted_right(wb, steps: list, gone: dict, op_of, ops: str) -> tuple[list, list]:
    """(the steps to run, a line for each of the others.) A step that puts rows in or takes them out and is turned away leaves the rows where
    they were, and a step after it, written for the sheet with it, would write over a line that should stay. gone: {a place in `steps`: the
    steps that were turned away right before it}. ops: the names of all steps."""
    c, good, bad = _Counted(wb, ops), [], []
    for i, o in enumerate([*steps, {}]):
        for g in gone.get(i, ()):
            if c.moves(op_of(g)):
                c.missed(g, op_of(g))
        op, new = op_of(o), o.get("name") or o.get("title") or o.get("new_sheet")
        if c.off and (what := c.names_one(o, op)):
            bad.append(f"{op} ({what}) not run, as a step before it that changes the sheet's rows was not: the numbers of the rows are not what this step counts on")
            if c.moves(op):
                c.missed(o, op)
            continue
        good.append(o)
        if c.moves(op) and c.fails(o, op):
            c.missed(o, op)
        elif op == "delete_rows":
            w = id(c.sheet(o.get("sheet")))
            c.out[w] = c.out.get(w, 0) + (_number(o.get("count") or o.get("amount")) or 1)
        elif op == "add_sheet" and (new or o.get("sheet")):
            c.names.setdefault(str(new or o["sheet"]), [])
        elif op == "rename_sheet" and new and str(new).strip() not in c.names:
            old = next((n for n, w in c.names.items() if w is c.sheet(o.get("sheet"))), None)
            if old:
                c.names[str(new).strip()] = c.names.pop(old)
    return good[:len(steps) - len(bad)], bad


class _View:
    """One sheet: rows[v - 1] is the row that row v of the view is in now; past its end the two are the same."""

    def __init__(self, ws, first):
        self.old = set(XE._values_by_row(ws))             # rows that held something, where they are now
        self.first = set(first)                           # those of the sheet as it was read
        self.given = None                                 # rows of a list's sheet that steps wrote before the first new line, if not in `old`
        self.new = set()                                  # the lines this edit added, where they are now
        self.within = set()                               # those of them that went into the list, above its total
        self.loose = set()                                # those of them that went in above a row that an earlier step wrote
        self.named: set = set()                           # the rows of `given` as those steps named them
        self.down = 0                                     # how far what comes after the end of the view is moved
        self.rows = list(range(1, max(self.old, default=0) + 1))
        self.next = 0                                     # the view's row for the next new line; 0: right after the last
        self.wrote = 0                                    # the last row that a step wrote after the first new line

    def moved(self) -> bool:
        return any(r != v for v, r in enumerate(self.rows, 1))

    def row(self, v: int) -> int:
        r = self.rows[v - 1] if v <= len(self.rows) else v + self.down
        return v if not self.down and v in self.new and r not in self.old and r not in self.new else r      # an empty row, taken by a new line

    def upto(self, v: int) -> None:
        self.rows += range(len(self.rows) + 1 + self.down, v + 1 + self.down)

    def shift(self, at: int, n: int) -> None:
        """Rows went in before row `at` (n > 0), or -n rows from it went out."""
        def to(r):
            return r if r < at else r + n if r >= at - min(n, 0) else None
        self.rows = [to(r) or at for r in self.rows]
        self.old, self.new, self.within, self.loose, self.first, given = (
            {x for r in s if (x := to(r))} for s in (self.old, self.new, self.within, self.loose, self.first, self.given or ()))
        self.given = self.given and given
        self.down = self.down and max(0, self.down + n)

    def as_given(self) -> None:
        self.rows, self.next, self.down = list(range(1, max(self.old | self.new | {0}) + 1)), 0, 0

    def under(self) -> None:
        """A step would write over the new line, or over what a step wrote under the list before it: it is not about these, and the rows
        after them are still after them."""
        k = next((i for i, r in enumerate(self.rows) if r in self.loose), 0)
        if k and not any(r in self.old for r in self.rows[k:]):
            self.down = max(0, max(self.new) - k, min(self.given) - min(self.named) if self.named else self.rows[k - 1] - k)
            self.rows, self.next, self.old, self.given, self.named = self.rows[:k], 0, self.old | (self.given or set()), set(), set()

    def over(self, v: int, holds) -> bool:
        """Row v, as a step counts it, is the new line or one that a step wrote under the list, and that isn't meant."""
        r = self.row(v)
        return r in self.loose and r != v and holds(r) or self.pushed() and (
            v in self.named or r in self.given and holds(r) or min(self.named) < v < min(self.given) and (r not in self.new or holds(r)))

    def pushed(self) -> bool:
        return bool(self.named) and min(self.given or [0]) > min(self.named)


class Places:
    def __init__(self, wb, steps: list, op_of):
        self.wb, self.steps, self.op_of, self.views, self.settled = wb, steps, op_of, {}, set()
        self.first = {id(ws): set(XE._values_by_row(ws)) for ws in wb.worksheets}

    def view(self, ws) -> _View:
        if id(ws) not in self.views:
            self.views[id(ws)] = _View(ws, self.first.get(id(ws), ()))
        return self.views[id(ws)]

    # ------------------------------------------------------------------ rows that go in and out
    def before(self, ws) -> None:
        """A row is about to be added. The view is that of the sheet without it, an empty one too, and has the rows that other steps wrote
        between two new lines. What they wrote under a list before the first is where they say: the new line is counted in front of it."""
        view = self.view(ws)
        wrote = set(XE._values_by_row(ws)) - view.old - view.new
        if view.given is None:
            view.given = wrote if self.first.get(id(ws)) else set()
            view.named = set(view.given)
        for r in wrote - view.given:
            view.upto(r)
            view.old.add(r)
            view.wrote = max(view.wrote, r)
        while 0 < view.next <= len(view.rows) and view.rows[view.next - 1] in view.old | view.new:
            view.next += 1

    def landed(self, ws, at: int, shifted: int, within: bool, base: int = 0) -> None:
        """A new line went into row `at`. shifted: how far what was under it moved. within: it is a line of the list.
        base: the row the lines are counted from when their formulas show it."""
        view = self.view(ws)
        if not view.next:
            view.next = base or max((v for v, r in enumerate(view.rows, 1) if r in view.old or r in view.new), default=0) + 1
        if not shifted and (view.next <= view.wrote < at or not base and not view.moved() and at > max(view.first, default=0)):
            view.next = at                                # it went under what a step wrote further down, or nothing of the sheet is under it and nothing moved
        v, view.next = view.next, view.next + 1
        view.upto(v)
        free = view.rows[v - 1] not in view.old | view.new
        if shifted:
            view.shift(at, shifted)
        view.new.add(at)
        if any(r > at for r in (view.old - view.first) | (view.given or set())):
            view.loose.add(at)
        if within:
            view.within.add(at)
        if free:
            view.rows[v - 1] = at
            for i in range(v, len(view.rows)):            # empty rows after it are where they were
                if view.rows[i] not in view.old | view.new:
                    view.rows[i] = i + 1
        self.settled.discard(id(ws))

    def skipped(self, ws) -> None:
        """An empty row was left at the end: the next line is counted after it."""
        view = self.view(ws)
        view.next = (view.next or max(view.old | view.new | {0}) + 1) + 1

    def insert(self, ws, row: int, n: int) -> int:
        """The row above which n rows asked for above `row` go."""
        view = self.view(ws)
        at, view.named = view.row(row), set()
        view.upto(row - 1)
        view.shift(at, n)
        view.rows[row - 1:row - 1] = range(at, at + n)
        view.next = 0
        return at

    def delete(self, ws, row: int, n: int) -> list[tuple[int, int]]:
        """(first row, how many) of each run of rows that goes, the lowest on the sheet first. An empty row that a new
        line has taken is gone already: the line stays."""
        view = self.view(ws)
        view.named = set()
        end = min(row + n, len(view.rows) + 1)
        later = set(view.rows[end - 1:]) & view.new
        inside = sorted({r for v in range(row, end) if (r := view.row(v)) not in later})
        runs = [[r, 1] for r in inside]
        if row + n - 1 > len(view.rows):
            first = max(row, len(view.rows) + 1)
            runs.append([first, row + n - first])
        out: list = []
        for r, k in sorted(runs):
            if out and out[-1][0] + out[-1][1] == r:
                out[-1][1] += k
            else:
                out.append([r, k])
        del view.rows[row - 1:row - 1 + n]
        for r, k in reversed(out):
            view.shift(r, -k)
        view.next = 0
        return [(r, k) for r, k in reversed(out)]

    # ------------------------------------------------------------------ what a step names
    def now(self, ws, step: dict, op: str) -> tuple[dict, str]:
        """(the step with its cells and formulas where they are now, a note for the reply or "")."""
        i = next((i for i, s in enumerate(self.steps) if s is step), len(self.steps))
        for w in self.wb.worksheets:
            view = self.views.get(id(w))
            if view and id(w) not in self.settled and view.moved():
                self.settled.add(id(w))
                if self._counted(w, view, self.steps[i:]):
                    view.as_given()
        if op == "add_row" or not any(v.moved() or v.pushed() for v in self.views.values()):
            return step, ""
        o, view, was = dict(step), self.view(ws), []
        if op in ("set_cell", "set_range") and any(view.over(r, lambda at: self._holds(ws, at, c)) for r, c, _, _ in self._writes(o, op, view)):
            view.under()                                  # "Note 2" in the row after "Note 1", with a line added between the two
        for k in ("value", "formula"):
            if isinstance(o.get(k), str) and (k == "formula" or o[k].startswith("=")):
                o[k] = self.formula(o[k], ws)
        if op == "set_range":
            o["values"] = [[self.formula(v, ws) if R._is_formula(v) else v for v in row] if isinstance(row, list) else
                           self.formula(row, ws) if R._is_formula(row) else row for row in o.get("values") or []]
        elif op == "clear_cell":
            refs = [str(r) for r in (o.get("cells") or [o.get("cell") or o.get("range")]) if r]
            new = [p for r in refs for p in self._pieces(view, r)]
            if new != refs:
                o["cells"], was = new, refs
        elif op in ("set_cell", "add_comment", "freeze_panes", "set_format"):
            for k in ("cell", "range", "start"):
                if isinstance(o.get(k), str) and o[k]:
                    new = self._whole(view, o[k])
                    if new != o[k]:
                        was, o[k] = [o[k]], new
        return o, f" ({', '.join(was[:4])} before the new row{'' if len(view.new) == 1 else 's'})" if was else ""

    def _whole(self, view, ref: str) -> str:
        """A cell, or a range from its first row to its last."""
        a = _REF.fullmatch(ref.strip())
        if not a or not a.group(3):
            return ref
        r0, r1 = int(a.group(3)), int(a.group(6) or 0)
        if ":" not in ref:
            return f"{a.group(1) or ''}{a.group(2)}{view.row(r0)}"
        rows = [view.row(v) for v in {r0, *range(r0, min(r1, len(view.rows)) + 1), r1} if v]
        return f"{a.group(1) or ''}{a.group(2)}{min(rows)}:{a.group(4) or ''}{a.group(5)}{max(rows)}" if r1 else ref

    def _pieces(self, view, ref: str) -> list[str]:
        """A range as the runs of rows it is in now, none of another line between them."""
        a = _REF.fullmatch(ref.strip())
        if ":" not in ref or not a or not a.group(3) or not a.group(6):
            return [self._whole(view, ref)]
        r0, r1 = sorted((int(a.group(3)), int(a.group(6))))
        rows, runs = sorted({view.row(v) for v in range(r0, min(r1, len(view.rows)) + 1)} | ({r1} if r1 > len(view.rows) else set())), []
        for r in rows:
            if runs and (runs[-1][1] + 1 == r or runs[-1][1] >= len(view.rows)):
                runs[-1][1] = r
            else:
                runs.append([r, r])
        if [r0, r1] in runs:
            return [ref]
        return [f"{a.group(1) or ''}{x}" + (f":{a.group(4) or ''}{y}" if x != y or a.group(1) != a.group(4) or not a.group(1) else "") for x, y in runs]

    def formula(self, text: str, ws, own: bool | None = None) -> str:
        """The formula with its references where those cells are now. own: only those to the
        sheet it is on (True), or only those to others (False)."""
        views = {w.title.casefold(): (w, v) for w in self.wb.worksheets if (v := self.views.get(id(w))) and v.moved() and
                 own in (None, w is ws)}

        def of(sheet):
            return views.get((sheet or ws.title).casefold())
        alone = {(sheet or "").casefold() for sheet, _, r1, _, r2, _ in R.refs(text)          # it reads a new line by itself
                 if (got := of(sheet)) and any(got[1].row(r) in got[1].new for r in (r1, r2) if r)}

        def sub(m):
            got = None if m.group("skip") or m.group("cols") else of(R._sheet_of(m))
            if not got:
                return m.group(0)
            (w, view), pre = got, m.group("sheet") or ""
            if m.group("r1") and not m.group("r2"):
                return f"{pre}{m.group('c1')}{m.group('a1')}{view.row(int(m.group('r1')))}"
            a, b = (int(m.group(k)) for k in (("r1", "r2") if m.group("r1") else ("w1", "w2")))
            x, y = view.row(a), view.row(b)
            if x > y:
                rows = [view.row(v) for v in range(min(a, b), max(a, b) + 1)] if abs(b - a) < 100000 else [x, y]
                x, y = min(rows), max(rows)
            elif m.group("r1") and (R._sheet_of(m) or "").casefold() not in alone and self._begins(w, x, m.group("c1")):
                while y + 1 in view.within:        # all of the list: with its new lines
                    y += 1
            if m.group("w1"):
                return f"{pre}{m.group('b1')}{x}:{m.group('b2')}{y}"
            return f"{pre}{m.group('c1')}{m.group('a1')}{x}:{m.group('c2')}{m.group('a2')}{y}"
        return R._REFS.sub(sub, text) if views else text

    @staticmethod
    def _begins(ws, row: int, letters: str) -> bool:
        """No line of the list is above this row: its first, or its header."""
        from openpyxl.utils import column_index_from_string as N
        c = N(letters.replace("$", ""))
        up = getattr(ws._cells.get((row - 1, c)), "value", None) if row > 1 else None
        return up is None or isinstance(up, str) and not R._is_formula(up) or XE._is_total(ws, row - 1, XE._row_values(ws, row - 1, range(1, ws.max_column + 1)))

    # ------------------------------------------------------------------ how the steps were counted
    def _counted(self, ws, view, steps: list) -> bool:
        """The steps up to the next that moves rows were counted with the new lines above the total."""
        yes = no = False
        for s in steps:
            op = self.op_of(s)
            name, here = str(s.get("sheet") or ""), s.get("sheet")
            for k in ("cell", "range", "start"):
                if isinstance(s.get(k), str) and "!" in s[k]:
                    name = here = s[k].rsplit("!", 1)[0].strip().strip("'")
            here = here is None and ws is self.wb.active or name == ws.title
            if here and op in ("add_row", "insert_rows"):
                break
            for r, c, v, wipe in self._writes(s, op, view) if here else ():
                if view.row(r) == r or r in view.named:
                    continue
                over, given = self._holds(ws, view.row(r), c), self._holds(ws, r, c)
                mine, that = over and view.row(r) in view.new, given and r in view.new
                given = given and r not in view.old - view.first      # what this edit wrote itself before the new line is no total of the list
                fits = wipe or not R._is_formula(getattr(ws._cells.get((r, c)), "value", None)) or R._is_formula(v) or bool(s.get("replace_formula"))
                yes, no = yes or bool(mine and given and not that and fits), no or bool(that and not mine)
            vals = [s.get("value"), s.get("formula"), *(v for row in s.get("values") or [] for v in (row if isinstance(row, list) else [row]))]
            for v in vals if op in ("set_cell", "set_range", "add_row") else ():
                yes = yes or R._is_formula(v) and any(
                    (sh or name or self.wb.active.title).casefold() == ws.title.casefold() and r2 and r1 < r2 and view.row(r2) != r2
                    and self._total(ws, view.row(r2)) and not self._total(ws, view.row(r1)) for sh, _, r1, _, r2, _ in R.refs(v))
            if here and op == "delete_rows":
                break
        return yes and not no

    @staticmethod
    def _holds(ws, r: int, c) -> bool:
        cols = [c] if c else range(1, ws.max_column + 1)
        return any(getattr(ws._cells.get((r, x)), "value", None) not in (None, "") for x in cols)

    @staticmethod
    def _total(ws, r: int) -> bool:
        row = XE._row_values(ws, r, range(1, ws.max_column + 1))
        return bool(row) and XE._is_total(ws, r, row)

    @staticmethod
    def _writes(s: dict, op: str, view):
        """(row, column or None for all of it, value, whether it is only taken out) of what a step writes or takes out."""
        from openpyxl.utils import column_index_from_string as N
        if op == "delete_rows":
            r, n = int(s.get("row") or s.get("start") or s.get("idx") or 0), int(s.get("count") or s.get("amount") or 1)
            yield from ((x, None, None, True) for x in range(max(r, 1), min(r + n, len(view.rows) + 1)))
        elif op in ("set_cell", "set_range", "clear_cell"):
            for ref in s.get("cells") or [s.get("cell") or s.get("start") or s.get("range") or "A1"]:
                a = _REF.fullmatch(str(ref).rsplit("!", 1)[-1].strip())
                if not a or not a.group(1) or not a.group(3):
                    continue
                r, c = int(a.group(3)), N(a.group(1).replace("$", "").upper())
                if op == "set_range":
                    yield from ((r + i, c + j, v, False) for i, row in enumerate(s.get("values") or [])
                                for j, v in enumerate(row if isinstance(row, list) else [row]) if v is not None)
                elif op == "set_cell":
                    yield r, c, s.get("value", s.get("formula")), False
                elif not a.group(6):
                    yield r, c, None, True
