"""How a figure is built: a cell as a tree down to the typed inputs, or up to everything it feeds, read from the workbook's graph (graph.py).

Each line has the cell, its name and period, its value and its formula. Nothing is left out without a word: a name or a table says which cells
it stands for, what can't be followed is named, and a tree that stops before the inputs says so. Under a typed figure stands its source (sourced.py)."""
from __future__ import annotations

import datetime as _dt
import re

from engines.sheets import words as W
from engines.sheets.graph import _NO_FORMULA, ROWS, Book, Cell, _bare_sheet, _Parser, letters, quoted, ref, walk

LIMIT = 11_000                            # characters of a tree: more is cut on the way to the model
WIDTH = 12                                # cells under one cell
_CELL = re.compile(r"\$?[A-Za-z]{1,3}\$?\d+")


def place(sheet: str, r: int, c: int) -> str:
    return f"{quoted(sheet)}!{letters(c)}{r}"


def key_of(text: str, sheets: list) -> tuple | None:
    """(sheet, cell without $) of Model!D7, 'Q1''s P&L'!$D$7, Q1's P&L!D7 or D7, a cell of the first sheet; None when that is no cell."""
    sh, bang, at = text.strip().rpartition("!")
    if not _CELL.fullmatch(at.strip()):
        return None
    if not bang:
        sheet = sheets[0]
    else:
        sh = sh.strip()
        by = {s.casefold(): s for s in sheets}
        quote = len(sh) > 1 and sh[0] == sh[-1] == "'"
        sheet = next((by[s.casefold()] for s in (sh, *((_bare_sheet(sh), sh[1:-1]) if quote else ())) if s.casefold() in by), None)
    return None if sheet is None else (sheet, at.strip().replace("$", "").upper())


def figure(v, fmt: str = "") -> str:
    if v is None:
        return "not worked out here"
    if isinstance(v, bool):
        return str(v).upper()
    if isinstance(v, (int, float)):
        plain = re.sub(r'"[^"]*"|\\.|\[[^\]]*\]', "", str(fmt or ""))
        return f"{v * 100:.6g}%" if "%" in plain else f"{v:.6g}" if abs(v) < 10_000 or abs(v) >= 1e15 else f"{v:,.0f}" if v == int(v) else f"{v:,.1f}"
    if isinstance(v, _dt.datetime):
        return v.date().isoformat() if not (v.hour or v.minute or v.second) else v.isoformat(" ", "minutes")
    if isinstance(v, (_dt.date, _dt.time)):
        return v.isoformat()
    s = " ".join(str(v).split())
    return s if s.startswith("#") else f'"{_cut(s, 60)}"'


def _cut(s: str, n: int) -> str:
    return s if len(s) <= n else s[:n].rstrip() + "..."


class Tracer:
    def __init__(self, book: Book, width: int = WIDTH):
        self.b, self.width, self._machine = book, width, None
        self._under: dict = {}

    # ---- one cell in words
    def name(self, x: Cell) -> str:
        if x.f is None and isinstance(x.v, str) and not any(c < x.c and isinstance(y.v, str) for c, y in self.b.by_sheet[x.sheet].get(x.r, {}).items()):
            return ""                                          # a label itself, not a cell that has one
        lab, _, head = self.b.named(x)
        lab = lab or self.b.row_name(*x.key)[1]                # a row called "Units": elsewhere a unit, here the only name there is
        h = head.text if head is not None and head.cell is not x and W.kind(head.text) != "value" and head.text not in lab and not self.b.alone(x, head) else ""
        return " / ".join(_cut(t, 50) for t in (lab, h) if t)

    def line(self, x: Cell) -> str:
        b = self.b
        name = self.name(x)
        said = f"{place(*x.key)}  {f'[{name}]  ' if name else ''}= {figure(x.v, x.fmt)}   "
        area = b.areas.get(x.key)
        if x.f is None:
            said += "(typed text)" if isinstance(x.v, str) else "(typed input)"
        elif area is None:
            said += _cut(x.f, 240)
        else:
            said += "{" + _cut(x.f, 240) + "}"
            first = place(x.sheet, area.r1, area.c1)
            if area.many:
                said += f" (a cell of the {'data table' if area.tree else 'array formula'} in {first}:{letters(area.c2)}{area.r2})"
        return said + (" (hidden)" if self.hidden(x) else "")

    def hidden(self, x: Cell) -> bool:
        ws = self.b.wb[x.sheet]
        rows, cols = ws.row_dimensions, ws.column_dimensions
        return ws.sheet_state != "visible" or x.r in rows and bool(rows[x.r].hidden) or \
            any(d.hidden and (d.min or 0) <= x.c <= (d.max or 0) for d in cols.values() if d.min)

    # ---- what stands under it
    def under(self, x: Cell, down: bool) -> tuple:
        """([a cell or a line of words under this one], [every cell under it])."""
        got = self._under.get(x.key)
        if got is None:
            got = self._under[x.key] = self._users(x) if down else self._built(x)
        return got

    def _users(self, x: Cell) -> tuple:
        order = {s: k for k, s in enumerate(self.b.sheets)}
        ys = sorted({y.key: y for y in self.b.readers(x.key)}.values(), key=lambda y: (order[y.sheet], y.r, y.c))
        return self._first([(None, ys)]), ys

    def _built(self, x: Cell) -> tuple:
        b, out = self.b, []
        if x.f is None:
            return [], []
        today = self._picked(x)
        notes = b.notes(x)
        for how, text in notes[:12]:
            out.append(f"({_cut(text, 240)})" if how == "is" else f"(not followed: {_cut(text, 240)})")
        if len(notes) > 12:
            out.append(f"({len(notes) - 12} more names in this formula)")
        groups, seen = [], set()
        for n in [*x.refs, *today]:
            if n[1] not in b.by_sheet:
                continue                                       # another file, a sheet that is gone: the notes say so
            ys = [y for y in b.inside(b._clip(n)) if y.key not in seen]
            seen.update(y.key for y in ys)
            if ys or not b.inside(b._clip(n)):
                groups.append((n, ys))
        for n in today:
            out.append(f"(today it takes {_range(n)})")
        for n, ys in groups:
            if not ys and n[2:4] != n[4:6]:
                out.append(f"({_range(n)} is empty)")
        empty = [Cell(n[1], n[2], n[3], None, None, "") for n, ys in groups if not ys and n[2:4] == n[4:6]]
        return out + [f"{place(*y.key)}  {f'[{name}]  ' if (name := self.name(y)) else ''}(empty cell)" for y in empty[:self.width]] + self._first([g for g in groups if g[1]]), [y for _, ys in groups for y in ys]

    def _first(self, groups: list) -> list:
        """As many cells as the width takes, some of every range, and what was left out by its address."""
        room = self.width
        if sum(len(ys) for _, ys in groups) <= room:
            return [y for _, ys in groups for y in ys]
        share = {k: 0 for k in range(len(groups))}
        while room:
            before = room
            for k, (_, ys) in enumerate(groups):
                if room and share[k] < len(ys):
                    share[k], room = share[k] + 1, room - 1
            if room == before:
                break
        out, rest = [], []
        for k, (n, ys) in enumerate(groups):
            out += ys[:share[k]]
            left = ys[share[k]:]
            if left and n is not None and n[2:4] != n[4:6] and share[k]:
                out.append(f"({len(left):,} more cells of {_range(n)})")
            elif left:
                rest += [_range(n)] if n is not None else [place(*y.key) for y in left]
        if rest:
            out.append(f"({len(rest):,} more: {', '.join(rest[:20])}{', ...' if len(rest) > 20 else ''})")
        return out

    def _picked(self, x: Cell) -> list:
        """Where OFFSET and INDIRECT in a formula point with the figures of today."""
        if x.tree is None:
            return []
        out = []
        for n in walk(x.tree):
            if n[0] != "f" or n[1] not in ("OFFSET", "INDIRECT") or not n[2]:
                continue
            try:
                got = self._pick(n, x)
            except Exception:  # noqa: BLE001 - then the note alone says that these cells are picked while the workbook runs
                continue
            if got is not None:
                out.append(got)
        return out

    def _pick(self, n, x: Cell):
        from engines.sheets.shake import Machine
        from meshpool_harness.xl_eval import _num, _txt
        if self._machine is None:
            self._machine = Machine(self.b, work=False)
        m = self._machine
        args = [m._one(m._ev(a, x)) if k or n[1] == "INDIRECT" else a for k, a in enumerate(n[2])]
        if n[1] == "INDIRECT":
            got = _Parser(_txt(args[0]), x.sheet, self.b.names, (x.r, x.c)).whole() if len(args) == 1 or args[1] else None
            return got if got is not None and got[0] == "r" else None
        a = args[0]
        if a[0] != "r":
            return None
        down, across = int(_num(args[1])), int(_num(args[2])) if len(args) > 2 else 0
        high = int(_num(args[3])) if len(args) > 3 and args[3] is not None else a[4] - a[2] + 1
        wide = int(_num(args[4])) if len(args) > 4 and args[4] is not None else a[5] - a[3] + 1
        r, c = a[2] + down, a[3] + across
        return ref(f"{letters(c)}{r}:{letters(c + wide - 1)}{r + high - 1}", a[1]) if r > 0 and c > 0 and high > 0 and wide > 0 else None

    # ---- the tree
    def tree(self, x: Cell, depth: int, down: bool) -> tuple:
        """([lines], [the cells it stopped at], whether it is whole, {number of a line: the typed figure it shows}); more than LIMIT characters are never made."""
        lines, stopped, seen, size, typed = [], [], set(), 0, {}

        def show(y: Cell, level: int, path: tuple) -> bool:
            nonlocal size
            pad = "  " * level
            items, cells = self.under(y, down)
            mark, go = "", bool(items)
            if y.key in path:
                mark, go = " (a circle: it is built from itself)" if not down else " (a circle: it feeds itself)", False
            elif go and y.key in seen:
                mark, go = " (seen above)", False
            elif cells and level >= depth:
                mark, go = " (goes on)", False
                stopped.append(y)
            if y.given:
                typed[len(lines)] = y
            lines.append(pad + self.line(y) + mark)
            size += len(lines[-1]) + 1
            if size > LIMIT:
                return False
            if not go:
                return True
            seen.add(y.key)
            for it in items:
                if isinstance(it, str):
                    lines.append(f"{pad}  {it}")
                    size += len(lines[-1]) + 1
                elif level >= depth or not show(it, level + 1, (*path, y.key)):
                    return level >= depth
            return size <= LIMIT
        done = show(x, 0, ())
        return lines, stopped, done, typed

    def sources(self, lines: list, typed: dict) -> list:
        """The lines with the source of each typed figure under it, as far as one reply holds them; one line when none has a source."""
        from engines.sheets import sourced as S
        heads, first = self.b.headings(), {}
        for k, x in typed.items():
            first.setdefault(x.key, k)                         # a figure shown twice has its source once
        said = {k: S.source_of(self.b, typed[k]) for k in first.values()}
        said = {k: s for k, s in said.items() if s or typed[k].f is None and typed[k].key not in heads}         # a year over a column needs none
        if not said:
            return lines
        if not any(said.values()):
            n = len(said)
            return [*lines, f"\nNo source is given for the {f'{n:,} typed figures' if n > 1 else 'typed figure'} above."]
        out, size, left = [], sum(len(x) + 1 for x in lines), 0
        for k, line in enumerate(lines):
            out.append(line)
            if k in said:
                s = said[k]
                more = " " * (len(line) - len(line.lstrip()) + 2) + (S.told(self.b, typed[k], s) if s else "no source given")
                if size + len(more) + 1 > LIMIT:
                    left += 1
                    continue
                out.append(more)
                size += len(more) + 1
        return out + ([f"\nThe sources of {left:,} more typed figures don't fit into this reply: trace those cells one by one."] if left else [])

    def further(self, cells: list, down: bool) -> list:
        """Every cell under these, however deep."""
        seen, todo = {x.key: x for x in cells}, list(cells)
        first = set(seen)
        while todo:
            for y in self.under(todo.pop(), down)[1]:
                if y.key not in seen:
                    seen[y.key] = y
                    todo.append(y)
        return [y for k, y in seen.items() if k not in first]


def _range(n) -> str:
    a = f"{letters(n[3])}{n[2]}"
    if n[4] >= ROWS:
        a = f"{letters(n[3])}:{letters(n[5])}"
    elif n[2:4] != n[4:6]:
        a += f":{letters(n[5])}{n[4]}"
    return f"{quoted(n[1])}!{a}"


def _start(b: Book, cell: str) -> tuple:
    """(the cell to begin with, "") or (None, why there is none)."""
    got = key_of(cell, b.sheets)
    if got is None:
        n = None
        if "!" not in cell and b.names.definition(cell.strip(), "") is not None:
            try:
                n = _Parser(cell.strip(), b.sheets[0], b.names, (1, 1)).whole()
            except _NO_FORMULA:
                n = None
        if n is None or n[0] != "r" or n[2:4] != n[4:6]:
            sh, bang, at = cell.strip().rpartition("!")
            if bang and _CELL.fullmatch(at.strip()):
                if _bare_sheet(sh.strip()) in [c.title for c in b.wb.chartsheets]:
                    return None, f"{sh} is a chart on a sheet of its own and has no cells."
                return None, f"This workbook has no sheet {sh}. Its sheets: {', '.join(quoted(s) for s in b.sheets[:40])}{', ...' if len(b.sheets) > 40 else ''}."
            return None, f"'{cell}' is not one cell of this workbook. Give a cell as Sheet!B7, or a name that stands for one cell."
        key = n[1:4]
    else:
        n = ref(got[1], got[0])
        key = n[1:4]
    x = b.cells.get(key)
    return x if x is not None else Cell(*key, None, None, ""), ""


def trace(book: Book, cell: str, down: bool = False, depth: int | None = None, width: int = WIDTH) -> tuple:
    """(the tree in words, whether it could be made). Without `depth` it goes down to the typed inputs, or as far as one reply holds."""
    x, why = _start(book, cell)
    if x is None:
        return why, False
    title = f"{'Dependents' if down else 'Precedents'} of {place(*x.key)}"
    if x.raw is None and not down:
        return f"{title}\n{place(*x.key)} is empty.", True
    t = Tracer(book, max(1, width))
    want = max(1, int(depth)) if depth else 10 ** 6
    lines, stopped, at, whole, typed = [], [], 0, True, {}
    for d in range(1, want + 1):
        got, stop, done, figures = t.tree(x, d, down)
        if not done and lines:
            break
        lines, stopped, at, whole, typed = got, stop, d, done, figures
        if not stop or not done:
            break
    out = [title, *t.sources(lines, typed)]
    if not whole:
        out.append("\nThe tree is cut here: one level of it is already too long for one reply. Trace the cells it names one by one.")
    elif stopped:
        new = t.further(stopped, down)
        f, typed = sum(y.f is not None for y in new), sum(y.f is None and not isinstance(y.v, str) for y in new)
        more = f"{f:,} more formula{'s' * (f != 1)}" + (f" and {typed:,} typed figure{'s' * (typed != 1)}" if typed else "") if f or typed else "cells that are shown above"
        because = f"at depth {at}" if at == want else f"at depth {at}, because a deeper tree is too long for one reply"
        out.append(f"\nThe tree stops {because}: the {len(stopped)} cell{'s' * (len(stopped) != 1)} marked (goes on) {('leads to' if len(stopped) == 1 else 'lead to') if down else ('is' if len(stopped) == 1 else 'are') + ' built from'} {more}. "
                   f"Trace one of them{' or ask for more depth' if at == want else ''} to go further.")
    if down:
        users = {y.key for y in t.further([x], True)}
        n = len(users)
        out.append(f"\n{n:,} cell{'s depend' if n != 1 else ' depends'} on {place(*x.key)} in total.")
        picks = [y for y in book.formulas if y.key not in users and y.tree is not None and any(m[0] == "f" and m[1] in ("OFFSET", "INDIRECT") for m in walk(y.tree))]
        lost = [y for y in book.formulas if y.key not in users and y.tree is None]
        for ys, said in ((picks, ("picks its cells", "pick their cells")), (lost, ("can't be read here as a whole",) * 2)):
            if ys:
                how = said[len(ys) != 1] + (" with OFFSET or INDIRECT" if ys is picks else "")
                out.append(f"{len(ys)} formula{'s' * (len(ys) != 1)} {how} and may read it too: {', '.join(place(*y.key) for y in ys[:10])}{', ...' if len(ys) > 10 else ''}")
    return "\n".join(out), True
