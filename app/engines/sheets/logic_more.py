"""What an audit reads from the file itself, one check each (logic.py runs them): a hidden row or column inside a sum, a link to another file, a
circle, a stored value that is not what its formula gives, a result that is typed, empty or fed by nothing.

`Book.file` is the workbook as it was saved; without it the stored values and the place of a linked file stay unknown, and nothing is said of them."""
from __future__ import annotations

import datetime as dt
import math
import re
from collections import Counter, defaultdict
from functools import cached_property
from pathlib import Path
from urllib.parse import unquote

from openpyxl.formula.tokenizer import Token, Tokenizer, TokenizerError
from openpyxl.utils import column_index_from_string
from openpyxl.utils.datetime import to_excel

from engines.sheets import words as W
from engines.sheets.graph import Cell, _far, is_check, letters, terms, walk
from engines.sheets.logic_parts import _COLOUR, _sheet, address, copied, swapped


_FIGURE = {"AVERAGE": "the average", "MEDIAN": "the median", "MIN": "the lowest", "MAX": "the highest"}


class More:
    """The checks; the book, say() and the helpers come from logic.Logic."""

    # ---------------------------------------------------------------------------------------------- hidden rows and columns
    def _hidden(self, sh: str) -> tuple:
        """(rows, columns) that are hidden one by one. A folded outline group is left out: the sheet shows a plus sign for it."""
        if not hasattr(self, "_out_of_sight"):
            self._out_of_sight: dict = {}
        if sh not in self._out_of_sight:
            ws = self.b.wb[sh]
            rows = {r: (bool(d.hidden) or d.height is not None and d.height < 1, d.outlineLevel or 0) for r, d in ws.row_dimensions.items()}
            cols: dict = {}
            for key, d in ws.column_dimensions.items():
                first = d.min or column_index_from_string(key)
                for c in range(first, min(d.max or first, first + 1000) + 1):
                    cols[c] = bool(d.hidden) or d.width is not None and d.width < 0.1, d.outlineLevel or 0
            self._out_of_sight[sh] = _one_by_one(rows), _one_by_one(cols)
        return self._out_of_sight[sh]

    def _adds_up(self, x: Cell) -> list:
        """The blocks of cells next to each other that a formula adds up, as references: its ranges, and =B2+B3+B4 as one."""
        ts = [n for s, n in terms(x.tree) if n[0] == "r" and s > 0]
        out = [n for n in ts if n[7]] + [a for fn, a in self._spans(x) if fn in ("SUM", "AVERAGE", "MEDIAN", "MIN", "MAX") and a not in ts]
        one = [n for n in ts if not n[7]]
        if len(one) >= 3 and len({n[1] for n in one}) == 1:
            rs, cs = sorted({n[2] for n in one}), sorted({n[3] for n in one})
            if len(cs) == 1 and len(rs) == len(one) == rs[-1] - rs[0] + 1 or len(rs) == 1 and len(cs) == len(one) == cs[-1] - cs[0] + 1:
                out.append(("r", one[0][1], rs[0], cs[0], rs[-1], cs[-1], (False,) * 4, True))
        return out

    def hidden_sums(self) -> None:
        """A total that takes in a row or a column nobody sees."""
        b, found = self.b, defaultdict(list)
        if not any(any(self._hidden(sh)) for sh in b.sheets):
            return
        for x in b.formulas:
            if x.tree is None or x.r in self._hidden(x.sheet)[0] or x.c in self._hidden(x.sheet)[1]:
                continue
            for n in self._adds_up(x):
                if n[1] not in b.by_sheet or b.wb[n[1]].sheet_state != "visible":
                    continue
                for side, gone in enumerate(self._hidden(n[1])):
                    if not gone:
                        continue
                    ys = [y for y in b.inside(n) if y.num]
                    out = [y for y in ys if (y.c if side else y.r) in gone]
                    if out and any(y.v for y in out) and len(out) < len(ys):
                        lines = tuple(sorted({y.c if side else y.r for y in out}))
                        found[n[1], side, lines].append((x, out))
        for (sh, side, lines), hits in found.items():
            hits.sort(key=lambda h: h[0].sheet != sh)              # the sheet that hides it comes first
            if not self._says_hidden(sh, side, lines, [x for x, _ in hits]) and not (side and self._past(sh, lines, hits)):
                self._hidden_hit(sh, side, lines, hits)

    def _hidden_hit(self, sh: str, side: int, lines: tuple, hits: list) -> None:
        x, out = next((h for h in hits if sum(y.v for y in h[1])), hits[0])        # with an amount to name
        what, amount = ("column", "row")[1 - side], sum(y.v for y in out)
        names = [letters(k) if side else str(k) for k in lines]
        head = self.b.header(sh, out[0].r, out[0].c)
        first = next((y.v for c, y in sorted(self.b.by_sheet[sh][out[0].r].items()) if isinstance(y.v, str) and c < out[0].c), "")
        name = (head.text if head is not None else "") if side else first or self.b.name(out[0])
        which = f"the hidden {what} {names[0]}{f', {name[:40]!r}' if name else ''}" if len(lines) == 1 else f"{len(lines)} hidden {what}s ({', '.join(names[:4])}{' and more' if len(names) > 4 else ''})"
        there = "" if sh == x.sheet else f" of '{sh}'"
        rest = f" It is the same in {len(hits) - 1} more total{'s' if len(hits) > 2 else ''}, {hits[-1][0].where if hits[-1][0].sheet != x.sheet else hits[-1][0].at}{' among them' if len(hits) > 2 else ''}" if len(hits) > 1 else ""
        took = next((fn for fn, a in self._spans(x) if fn in _FIGURE and any((a[2] <= y.r <= a[4]) and (a[3] <= y.c <= a[5]) and a[1] == y.sheet for y in out)), None)
        if took:
            seen = f"{len(out)} figure{'s' if len(out) > 1 else ''} nobody sees {'are' if len(out) > 1 else 'is'} in {_FIGURE[took]}, {_exact(out[0].v, out[0])}{' among them' if len(out) > 1 else ''}"
            self.say("hidden_sum", x, f"{x.f[:60]} takes in {which}{there}", seen + ("." + rest if rest else ""), f"Show the {what}{'s' if len(lines) > 1 else ''}, or leave {'them' if len(lines) > 1 else 'it'} out of the range")
            return
        why = f"{_exact(amount, x)} of the total comes from there" + (f": what shows adds up to {_exact(x.v - amount, x)}, not to {_exact(x.v, x)}" if x.num and x.tree[:2] == ("f", "SUM") and len(x.tree[2]) == 1 else "")
        n = len(self.out)
        self.say("hidden_sum", x, f"{x.f[:60]} takes in {which}{there}", why + ("." + rest if rest else ""), f"Show the {what}{'s, or say in the label that they are' if len(lines) > 1 else ', or say in the label that it is'} in the total")
        for f in self.out[n:]:
            f.update(amount=amount, stake=f"{_exact(amount, x)} of the total comes from there")      # what hangs on it is known without a repair

    def _says_hidden(self, sh: str, side: int, lines: tuple, totals: list) -> bool:
        """The file speaks of the hidden lines: in a label, a note on the sheet, a comment, or on another sheet with the name of this one or of the line."""
        ws = self.b.wb[sh]
        if self._texts(_UNSEEN, {sh, *(x.sheet for x in totals)}):
            return True
        names = [W.tokens(self.b.name(y)) for r in lines for y in list(self.b.by_sheet[sh].get(r, {}).values())[:3] if y.num] if not side else []
        for y in self._texts(_UNSEEN):
            said = W.tokens(y.v)
            if W.tokens(sh) and W.tokens(sh) <= said or any(n and n <= said for n in names):
                return True
        near = [ws.cell(x.r, c) for x in totals for c in range(1, min(x.c + 3, 60))] if totals[0].sheet == sh else []
        near += [ws.cell(k, c) if not side else ws.cell(c, k) for k in lines for c in range(1, 12)]
        return any(c.comment is not None and W._has(str(c.comment.text or ""), _UNSEEN) for c in near if hasattr(c, "comment"))

    def _texts(self, words: tuple, sheets=None) -> list:
        """The typed words of the workbook that hold one of these phrases."""
        if not hasattr(self, "_said_with"):
            self._said_with: dict = {}
        if words not in self._said_with:
            self._said_with[words] = [y for y in self.b.cells.values() if y.f is None and isinstance(y.v, str) and W._has(y.v, words)]
        return [y for y in self._said_with[words] if sheets is None or y.sheet in sheets]

    def _past(self, sh: str, lines: tuple, hits: list) -> bool:
        """The months gone by are hidden and the year beside them says that it holds them: 'FY 2026' after January to June."""
        x, out = hits[0]
        y, top = out[0], self.b.header(x.sheet, x.r, x.c)
        inner = [self.b.header(sh, y.r, c) for c in lines]
        first = min((c for c, q in self.b.by_sheet[sh][y.r].items() if q.num), default=0)
        return bool(top is not None and top.period and all(h is not None and h.period for h in inner) and lines[0] == first and list(lines) == list(range(lines[0], lines[-1] + 1)))

    # ---------------------------------------------------------------------------------------------- other files
    def _linked(self) -> dict:
        """{file as the workbook names it: the cells whose formula reads it}, by name, by Excel's number for it or through a defined name."""
        wb, names, out = self.b.wb, {}, defaultdict(list)
        for owner in (wb, *wb.worksheets):
            defined = getattr(owner, "defined_names", None)
            for name, d in (defined.items() if hasattr(defined, "items") else ()):
                m = _OUT.match(str(getattr(d, "attr_text", "") or ""))
                if m:
                    names[name.upper()] = self._file_named(m)
        for x in self.b.formulas:
            if "[" not in x.f and not names:
                continue
            try:
                items = Tokenizer(x.f).items
            except (TokenizerError, ValueError, IndexError):
                continue
            files = []
            for t in items:
                if t.type == Token.OPERAND and t.subtype == Token.RANGE:
                    m = _OUT.match(t.value)
                    files += [self._file_named(m)] if m else [names[t.value.upper()]] if t.value.upper() in names else []
            for name in dict.fromkeys(files):
                out[name].append(x)
        return out

    def _file_named(self, m) -> str:
        folder, file = m["folder"].lstrip("'").replace("''", "'"), m["file"].replace("''", "'")
        if file.isdigit() and not folder:
            links = getattr(self.b.wb, "_external_links", None) or []
            link = links[int(file) - 1] if 0 < int(file) <= len(links) else None
            to = getattr(getattr(link, "file_link", None), "Target", None)
            return unquote(str(to)) if to else f"link {file}"
        return folder + file

    def _is_there(self, name: str) -> bool | None:
        """Whether a linked file can be found where the link says or beside the workbook. None: not looked at (a web address, another computer)."""
        at = getattr(self.b, "file", None)
        if not at or name.startswith("link "):
            return None
        plain = re.sub(r"(?i)^file:/+(?=[a-z]:)|^file://(?=/[^/])", "", name)
        try:
            if (Path(at).parent / _last(plain)).is_file():
                return True
            if re.match(r"(?i)[a-z][a-z0-9+.-]+:|[\\/]{2}", plain):      # a server is never asked: opening its address would sign the person in there
                return None
            return (Path(at).parent / plain.replace("\\", "/")).is_file()
        except (OSError, ValueError):
            return None

    def other_files(self) -> None:
        """Figures that come out of another workbook."""
        for name, xs in self._linked().items():
            file, there = _last(name), self._is_there(name)
            stem = W.norm(file.rpartition(".")[0] or file).strip()
            if there and stem and self._texts((f" {stem} ",)):
                continue                                           # it is beside this one, and a note names it as the source
            behind = self._behind_all(xs)
            ends = [y for y in behind if not self.b.is_read(y.key)] or behind
            many = f"{len(behind)} other cell{'s depend' if len(behind) != 1 else ' depends'} on it, {ends[-1].where} among them" if len(behind) > 1 else f"{behind[0].where} depends on it" if behind else "no other cell depends on it"
            where = "The file stands beside this one, but the link breaks when only one of them is sent" if there else "It could not be looked for from here" if there is None else "That file is not beside this one, so the figure can't be checked or brought up to date"
            old = self._stored().get(xs[0].key)
            broken = isinstance(old, str) and old.startswith("#")
            more = f", like {', '.join(x.where for x in xs[1:4])}{f' and {len(xs) - 4} more' if len(xs) > 4 else ''}" if len(xs) > 1 else ""
            self.say("other_file", xs[0], f"it takes its figure from another file, {file}{more}" + (f", and shows {old}" if broken else ""), f"{where}; {many}",
                     f"Type the figure{'s' if len(xs) > 1 else ''} in with the source beside {'them' if len(xs) > 1 else 'it'}, or send {file} along", level="fault" if broken or there is False and old is None else "question")

    def _behind_all(self, xs: list) -> list:
        """The formulas that depend on these cells, however far."""
        return sorted(self.b.after({x.key for x in xs}), key=lambda y: (self._sheet_nth[y.sheet], y.r, y.c))

    @cached_property
    def _sheet_nth(self) -> dict:
        return {sh: k for k, sh in enumerate(self.b.sheets)}

    # ---------------------------------------------------------------------------------------------- circles
    def _circles(self) -> list:
        """The groups of formulas that read each other round in a circle."""
        if not hasattr(self, "_rounds"):
            self._rounds = [g for g in _rings(self.b) if all(x.tree is not None for x in g)]
        return self._rounds

    def circles(self) -> None:
        """Formulas that lead back to themselves. With iteration switched on Excel says nothing, so the person is asked."""
        b = self.b
        on = bool(getattr(b.wb.calculation, "iterate", False))
        groups: dict = {}
        first = lambda ring: min((b.sheets.index(x.sheet), x.c, x.r) for x in ring)  # noqa: E731 - the earliest year speaks for the others
        for ring in sorted(self._circles(), key=first):
            if not on and not any(isinstance(x.v, str) and x.v.startswith(("#", "Err:")) for x in ring):
                continue                                           # a switch in the formula keeps the circle open
            by_row, by_col = frozenset((x.sheet, x.r) for x in ring), frozenset((x.sheet, x.c) for x in ring)
            key = by_row if len(by_col) == 1 else by_col if len(by_row) == 1 else frozenset(x.key for x in ring)
            groups.setdefault(key, []).append(ring)
        if on and groups and (self._texts(_CIRCLE) or self._explained()):
            return
        for rings in groups.values():
            ring = sorted(rings[0], key=lambda x: (b.sheets.index(x.sheet), x.r, x.c))
            way = _round(ring[0], {x.key for x in ring}, b)
            x = way[0]
            shown = " to ".join([y.where if y.sheet != x.sheet else y.at for y in way[:5]]) + (f" and on, back to {x.at}" if len(way) > 5 else f" to {x.at}")
            more = f", and {len(rings) - 1} more like it" if len(rings) > 1 else ""
            fix = self._without_itself(x) if len(ring) == 1 else None
            odd = self._breaks(ring) if len(ring) > 1 else None
            if odd:
                y, z, put = odd
                self.say("circular", y, f"Circular reference, {y.f[:60]} closes the circle{more}: {shown}", f"{z.at} is {z.f[:60]}, like the rest of the line, and makes none", f"Write {put[:80]}", level="fault", fix=put)
                self._ring(rings)
                continue
            if on:
                why = "Iterative calculation is switched on, so Excel shows a figure without a warning, and nothing in the file says that the circle is meant"
            else:
                why = "Excel can't work it out and shows a warning or 0"
            self.say("circular", x, f"Circular reference, the formula refers back to itself{more}: {shown}" if len(way) > 1 else f"Circular reference, {x.f[:60]} refers back to itself{more}", why,
                     f"Write {fix[:80]}" if fix else "Say in the file that it is meant, or work one of the figures out from the opening balance" if on else "Work one of the figures out from the opening balance or the period before",
                     level="question" if on else None, fix=fix)
            self._ring(rings)

    def _ring(self, rings: list) -> None:
        """Every cell of the circles a finding speaks of, for those who would say it once more (audit.circles)."""
        cells = {x.key: x.where for r in rings for x in r}
        f = next((f for f in reversed(self.out) if f["rule"] == "circular" and f["where"] in cells.values()), None)
        if f is not None:
            f["ring"] = list(cells)

    def _breaks(self, ring: list) -> tuple | None:
        """(the one cell of a circle that is not worked out like its line, the cell beside it, its formula as that one has it) when that opens the circle."""
        return self._breaks_in(ring, "row") or self._breaks_in(ring, "column")

    def _breaks_in(self, ring: list, line_of: str) -> tuple | None:
        b, keys, hits = self.b, {x.key for x in ring}, []
        for x in ring:
            rows = b.by_sheet[x.sheet]                               # a cell in a circle shows an error, so no table holds it
            for line in (list(rows[x.r].values()) if line_of == "row" else [r[x.c] for r in rows.values() if x.c in r],):
                fs = [y for y in line if y.tree is not None and y.key not in keys]
                (top, n), = Counter(map(_far, fs)).most_common(1) or [("", 0)]
                if n < 2 or _far(x) == top:
                    continue
                z = min((y for y in fs if _far(y) == top), key=lambda y: abs(y.c - x.c) + abs(y.r - x.r))
                put = copied(x, z, None)
                new = self._reads_of(put, x) if put else None
                if new and any(k in b.cells and isinstance(b.cells[k].v, str) and not b.cells[k].v.startswith(("#", "Err:")) for k in new):
                    continue                                       # copied into the first period it would read the name of the line
                if new is not None and not self._leads_to(new, x.key, keys):
                    hits.append((x, z, put))
        return hits[0] if len({x.key for x, *_ in hits}) == 1 else None

    def _reads_of(self, f: str, x: Cell) -> set | None:
        from engines.sheets.graph import _Parser
        try:
            tree = _Parser(f[1:], x.sheet, self.b.names, (x.r, x.c)).whole()
        except Exception:  # noqa: BLE001 - a formula that can't be read proves nothing
            return None
        return {y.key for n in walk(tree) if n[0] == "r" for y in self.b.inside(self.b._clip(n))}

    def _leads_to(self, start: set, to: tuple, keys: set) -> bool:
        seen, todo = set(), [k for k in start if k in keys]
        while todo:
            k = todo.pop()
            if k == to:
                return True
            if k not in seen:
                seen.add(k)
                todo += [y.key for y in self.b.reads(self.b.cells[k]) if y.key in keys]
        return False

    def _explained(self) -> bool:
        """A comment or a defined name speaks of the circle."""
        wb = self.b.wb
        return any(W._has(re.sub(r"[_.]", " ", n), _CIRCLE) for n in getattr(wb.defined_names, "keys", list)()) or any(
            c.comment is not None and W._has(str(c.comment.text or ""), _CIRCLE) for ws in wb.worksheets for c in getattr(ws, "_cells", {}).values())

    def _without_itself(self, x: Cell) -> str | None:
        """A sum that ends or begins with its own cell, up to the cell before."""
        for n in walk(x.tree) if x.tree is not None else ():
            if n[0] == "r" and n[7] and n[1] == x.sheet and n[2] <= x.r <= n[4] and n[3] <= x.c <= n[5]:
                r1, c1, r2, c2 = n[2:6]
                if c1 == c2 and r2 - r1 >= 2:
                    return swapped(x, n, r1, c1, r2 - 1, c2) if x.r == r2 else swapped(x, n, r1 + 1, c1, r2, c2) if x.r == r1 else None
                if r1 == r2 and c2 - c1 >= 2:
                    return swapped(x, n, r1, c1, r2, c2 - 1) if x.c == c2 else swapped(x, n, r1, c1 + 1, r2, c2) if x.c == c1 else None
        return None

    # ---------------------------------------------------------------------------------------------- stored values
    def _stored(self) -> dict:
        """{cell: the value the file remembers} for its formulas; {} when the file isn't known or holds none."""
        if not hasattr(self, "_kept"):
            self._kept = {}
            at = getattr(self.b, "file", None)
            if at:
                from openpyxl import load_workbook
                wb = load_workbook(str(at), data_only=True, read_only=True)      # row by row, and only the sheets with formulas: a large list isn't held a third time
                on = defaultdict(set)
                for x in self.b.formulas:
                    on[x.sheet].add((x.r, x.c))
                found = {}
                for ws in wb.worksheets:
                    if ws.title in on:
                        ws.reset_dimensions()                      # a file can name a smaller area than it fills
                        found.update({(ws.title, *at_): c.value for row in ws.iter_rows() for c in row if c.value is not None and (at_ := (c.row, c.column)) in on[ws.title]})
                wb.close()
                self._kept = {x.key: found[x.key] for x in self.b.formulas if x.key in found}
        return self._kept

    def stale(self) -> None:
        """The figure that the file shows is not the one its formula gives now. What another program may work out in its own way is left out: today's
        date, a random number, a function that isn't known here, another file, a circle, and all that depends on them."""
        b = self.b
        if getattr(b.wb.calculation, "fullPrecision", None) is False:
            return                                                 # "precision as displayed": Excel rounds on the way
        kept = self._stored()
        if not kept:
            return
        off = {y.key for xs in self._linked().values() for y in xs} | {x.key for ring in self._circles() for x in ring}
        off |= {x.key for x in b.formulas if x.tree is None or any(n[0] == "f" and n[1] not in _PLAIN_WORK for n in walk(x.tree)) or isinstance(x.v, str) and x.v.startswith(("#", "Err:"))}
        loose = off | {y.key for y in self._behind_all([b.cells[k] for k in off])}
        old = {x.key: x for x in b.formulas if x.key in kept and x.key not in loose and self._is_old(kept[x.key], x)}
        roots = [x for x in old.values() if not any(y.key in old for y in b.reads(x))]
        if not roots:
            return
        manual = getattr(b.wb.calculation, "calcMode", None) == "manual"
        again = bool(getattr(b.wb.calculation, "fullCalcOnLoad", False)) and not manual
        why = ("The workbook is set to manual calculation, so Excel keeps the old figure too" if manual else
               "Excel works it out again on opening; a preview, a phone or a program that reads the file shows the old figure" if again else "Whoever opens the file reads a figure that its inputs no longer give")
        level = "question" if again else None
        if len(roots) == 1 or len(roots) == len(old) <= 3:         # a few figures by themselves; else an input has changed and what hangs on it is one finding
            for x in roots:
                behind = [y for y in self._behind_all([x]) if y.key in old]
                self._stale_hit(x, kept[x.key], why, level, behind)
            return
        last = max(old.values(), key=lambda x: (not b.is_read(x.key), x.num and bool(x.v) and isinstance(kept[x.key], (int, float)) and abs(kept[x.key] / x.v - 1), -b.sheets.index(x.sheet)))
        self._stale_hit(last, kept[last.key], why, level, [x for x in old.values() if x is not last])

    def _stale_hit(self, x: Cell, was, why: str, level, others: list) -> None:
        n = len(others)
        more = f", and {n} more stored value{'s are' if n > 1 else ' is'} old as well, {others[-1].where}{' among them' if n > 1 else ''}" if n else ""
        self.say("stale", x, f"the file has {_exact(was, x)} stored here, and the formula gives {_exact(x.v, x)}{more}", why, "Calculate the workbook again and save it", level=level)

    def _is_old(self, was, x: Cell) -> bool:
        now = x.v
        if isinstance(was, bool) or isinstance(now, bool):
            return isinstance(was, bool) and isinstance(now, bool) and was != now
        if isinstance(was, str) or isinstance(now, str):           # "OK" where the check now says "ERROR": both are words of the formula
            own = {n[1] for n in walk(x.tree) if n[0] == "s"}
            return isinstance(was, str) and isinstance(now, str) and was != now and {was, now} <= own
        try:
            a, c = (float(to_excel(v)) if isinstance(v, (dt.datetime, dt.date, dt.time, dt.timedelta)) else float(v) for v in (was, now))
        except (TypeError, ValueError):
            return False
        if not math.isfinite(a) or not math.isfinite(c) or abs(a - c) <= max(1e-9, 1e-6 * max(abs(a), abs(c))):
            return False
        near = max((abs(y.v) for y in self.b.reads(x)[:200] if y.num), default=0.0)
        return abs(a - c) > 1e-9 * near                            # what is left when two large figures cancel out

    # ---------------------------------------------------------------------------------------------- results
    def results(self) -> None:
        """A result that is typed, empty, or takes a cell that nothing fills, on a sheet where the results are links to the model, or that is named after its results."""
        b = self.b
        for sh in b.sheets:
            links = defaultdict(list)
            for r, row in b.by_sheet[sh].items():
                for c, x in row.items():
                    if x.f and x.r == r and x.c == c and self._stands_alone(sh, r, c) and not is_check(x):
                        links[c].append(x)
            for c, xs in links.items():
                xs = [x for x in xs if any(self._of_model(n, sh) for n in x.refs)]
                if xs:
                    self._result_column(sh, c, xs)
            if b.tables and W._has(sh, _SHOWS) and not any(any(self._of_model(n, sh) for n in x.refs) for xs in links.values() for x in xs):
                self._result_column(sh, min((c for row in b.by_sheet[sh].values() for c, y in row.items() if isinstance(y.v, str)), default=1) + 1, [])

    def _of_model(self, n: tuple, sh: str) -> bool:
        """A reference to another sheet, or on the same one to a table along time."""
        return n[1] in self.b.by_sheet if n[1] != sh else any(t.of == "period" for y in self.b.inside(n)[:3] for t, _, _ in self.b.place.get(y.key, ()))

    def _stands_alone(self, sh: str, r: int, c: int) -> bool:
        """A figure with a name to its left, in no table of periods or cases."""
        place = self.b.place.get((sh, r, c), ())
        if any(t.of != "text" and (t.down or len(ln.cells) != 1 or len(t.heads) < 3) for t, ln, _ in place):
            return False
        head = self.b.header(sh, r, c)
        below = head is not None and head.cell is not None and self._block_top(sh)[r] > head.cell.r + 1      # an empty row ends the table above
        return bool(self.b.row_name(sh, r, c)[0]) and (below or head is None or not head.period and not head.case) and (below or all(t.of == "text" for t, _, _ in place))

    def _block_top(self, sh: str) -> dict:
        """{row: the first row of the block it stands in}; an empty row ends a block."""
        if not hasattr(self, "_block_of"):
            self._block_of: dict = {}
        if sh not in self._block_of:
            at = self._block_of[sh] = {}
            for r in sorted(self.b.by_sheet[sh]):
                at[r] = at.get(r - 1, r)
        return self._block_of[sh]

    def _result_column(self, sh: str, c: int, xs: list) -> None:
        b = self.b
        rows = b.by_sheet[sh]
        across = xs
        if sum(x.num for x in xs if self._reads_something(x)) >= sum(isinstance(x.v, str) for x in xs):      # a column of figures, not of notes and units
            for x in across:
                if any(n[1] != sh for n in x.refs):
                    self._unfed(x)
        near = {x.r for x in across if self._reads_something(x)} or {x.r for x in across}
        block = set()                                              # the lines above and below the links, up to an empty row
        for r0 in near:
            for step in (-1, 1):
                r = r0 + step
                while r in rows and r not in block:
                    block.add(r)
                    r += step
        alone = not xs                                             # nothing on this sheet of results comes from the model
        block = set(rows) if alone else block
        for r in sorted(block):
            x = rows[r].get(c)
            if x is not None and (x.f or not x.num or x.r != r or x.c != c) or x is None and any(y.num or y.f for y in rows[r].values()) or not self._stands_alone(sh, r, c) or r in b.head_rows[sh]:
                continue
            lab = b.row_name(sh, r, c)[0]
            if W.limit(lab) or W.actual(lab) or W.budget(lab) or W._has(lab, _SET):
                continue
            top = x is None and r == min(rows)                     # the first line of a sheet, and no figure: its title, unless it names one figure of one year
            want, at, y = self._named_in_model(lab, sh, {n[1] for z in across for n in z.refs}) if not top or W.years(lab) else (None, "", None)
            if top and want is None:
                continue
            if x is None:
                if any(sum(y.num or y.f is not None for y in rows.get(q, {}).values()) > 1 or q in near and self._label_of(sh, q, c)[:1] != self._label_of(sh, r, c)[:1] for q in (r - 1, r + 1)):
                    continue                                       # the heading of a table with several columns
                if want is not None:
                    self.say("output_empty", Cell(sh, r, c, None, None, "General"), "the result has a name and no figure", f"{'' if alone else 'The cells around it take theirs from the model, and '}{at[0].upper() + at[1:] if alone else at} holds it ({_exact(y.v, y)})", f"Write {want}", fix=want, level="question" if top else None)
                elif ({r - 1, r + 1} <= {z.r for z in xs} and (W.kind(lab) or W.total(lab)) or {r - 1, r + 1} & {z.r for z in xs} and W.kind(lab) in _MEASURES) and self._label_of(sh, r, c) in [self._label_of(sh, q, c) for q in (r - 1, r + 1) if q in near]:
                    self.say("output_empty", Cell(sh, r, c, None, None, "General"), "the result has a name and no figure", "The results beside it have one", "Link it to the model, or take the line out", level="question")
                continue
            if b.is_read(x.key):
                continue
            if want is not None:
                note = self._noted(x)
                said = f"{'A note says' if note != _COLOUR else 'It has'} {note}. " if note else ""
                self.say("output_typed", x, f"{_exact(x.v, x)} is typed {'on the sheet of results' if alone else 'where the other results are links'}", f"{said}{at[0].upper() + at[1:] if at.startswith('the ') else at} {'gives' if at.startswith('the ') else 'works it out as' if y.f else 'holds'} {_exact(y.v, y)}, and this cell doesn't follow", "Say whether it is meant to stay" if note else f"Write {want}",
                         level="question" if note else None, fix=want)
            elif not alone and (W.kind(lab) in _RESULTS or W.total(lab)) and {r - 1, r + 1} & {z.r for z in across} and len(across) >= 2 and not self._noted(x):
                self.say("output_typed", x, f"{_exact(x.v, x)} is typed where the other results are links", "No cell of the model by this name was found, so it can't be checked and doesn't follow the inputs", "Link it to the model, or say where it comes from", level="question")

    def _label_of(self, sh: str, r: int, c: int) -> tuple:
        """Where the label of a row stands and how it is written: a heading over a block is bold, or stands further left."""
        ws = self.b.wb[sh]
        cell = next((ws.cell(r, k) for k in range(1, c) if isinstance(ws.cell(r, k).value, str)), None)
        return (cell.column, bool(cell.font.b), cell.fill.fill_type, cell.alignment.indent) if cell is not None and cell.font is not None else ()

    def _reads_something(self, x: Cell) -> bool:
        return bool(x.refs) and any(self.b.inside(n) for n in x.refs)

    def _unfed(self, x: Cell) -> None:
        """A result whose formula reads cells that hold nothing."""
        b = self.b
        if x.tree is None or not x.refs or x.v not in (0, None, "") or self._reads_something(x) or any(n[1] not in b.by_sheet for n in x.refs) \
                or any(n[0] == "s" or n[0] == "f" and n[1] in ("IF", "ISBLANK", "COUNT", "COUNTA", "N", "IFERROR") for n in walk(x.tree)):
            return
        n = x.refs[0]
        rows = b.by_sheet[n[1]]
        row = [y for r in range(n[2], min(n[4], n[2] + 200) + 1) for y in rows.get(r, {}).values()]
        named = any(isinstance(y.v, str) and y.c < n[3] for y in row)
        column = [y for r, q in rows.items() for k, y in q.items() if n[3] <= k <= n[5] and y.num]
        what = f"{_sheet(n[1])}!{letters(n[3])}{n[2]}" + (f":{letters(n[5])}{n[4]}" if n[7] else "")
        want, at, y = self._named_in_model(b.row_name(x.sheet, x.r, x.c)[0], x.sheet, set(b.by_sheet))
        if named and column:                                       # a line that waits for its figure
            blank = [r for r, q in rows.items() if any(isinstance(z.v, str) and z.c < n[3] for z in q.values()) and not any(n[3] <= k <= n[5] for k in q)]
            if len(blank) > max(1, len(column) // 4):
                return                                             # a form to be filled in
            level = None if want else "question"
        elif not rows or not any(z.num for q in rows.values() for z in q.values()):
            return                                                 # the whole sheet is still empty
        else:
            level = None
        self.say("output_unfed", x, f"{x.f[:60]} takes {what}, which is empty", "Nothing in the model feeds this result, so it shows 0" + (f", while {at} holds {_exact(y.v, y)} under that name" if want else ""),
                 f"Write {want}" if want else "Link it to the figure it is named after", level=level, fix=want)

    def _by_name(self) -> tuple:
        """({name: [(table, line)] along time}, {name: [figures worked out in no table]}), read once."""
        if not hasattr(self, "_named_once"):
            b, lines, alone = self.b, defaultdict(list), defaultdict(list)
            for t in b.tables:
                for ln in t.lines if t.of == "period" else ():
                    lines[_name(ln.label)].append((t, ln))
            for y in b.formulas:
                if y.num and y.link is None and not b.place.get(y.key):
                    alone[_name(b.row_name(*y.key)[0])].append(y)
            self._named_once = lines, alone
        return self._named_once

    def _named_in_model(self, label: str, here: str, first: set) -> tuple:
        """(formula, where it is, cell) of the one figure of the model that a label names: its line and its year, the sum of a line, or a single figure."""
        b, ys = self.b, W.years(label)
        of = next((f for f, words in _TAKEN if W._has(label, words)), "SUM" if W.total(label) else "")
        said = _name(label) - _TAKEN_WORDS if of else _name(label)
        if not said or len(ys) > 1 or ys and W.year_named(label)[1] != "own":
            return None, "", None
        hits, sums, single = [], [], []
        lines, alone = self._by_name()
        for t, ln in lines.get(said, ()):
            if t.sheet == here and len(ln.cells) < 2 or W.kind(ln.label) != W.kind(label) and W.kind(label) and W.kind(ln.label) and not of:
                continue
            if ys:
                hits += [y for i, y in ln.cells.items() if t.heads[i].period == ("Y", ys[0])]
            elif of and (of != "SUM" or not W.opening(ln.label) and not W.closing(ln.label) and W.kind(ln.label) not in ("debt", "cash", "net_debt")) and all(t.heads[i].period for i in ln.cells) and len({t.heads[i].period[0] for i in ln.cells}) == 1:
                sums.append(ln)
        if not ys and not sums:
            single = [y for y in alone.get(_name(label), ()) if y.sheet != here and W.total(label) == W.total(b.row_name(*y.key)[0])]
        for found in (hits, single):
            found = [y for y in found if y.sheet in first] or found
            made = [y for y in found if y.link is None] or found    # the figure itself before its copies
            if len(made) == 1:
                return f"={address(made[0], here)}", made[0].where, made[0]
        sums = [ln for ln in sums if ln.list()[0].sheet in first] or sums
        if len(sums) == 1 and len(sums[0].cells) >= 2 and (of != "SUM" or not b.is_ratio(sums[0].list()[0])):
            row = sums[0].list()
            vs = [y.v for y in row if y.num] or [0]
            v = {"SUM": sum(vs), "MIN": min(vs), "MAX": max(vs), "AVERAGE": sum(vs) / len(vs)}[of]
            return f"={of}({address(row[0], here)}:{row[-1].at})", f"the {dict(SUM='sum', MIN='lowest', MAX='highest', AVERAGE='average')[of]} of {row[0].where} to {row[-1].at}", Cell(*row[-1].key, None, v, row[-1].fmt)
        return None, "", None


# ------------------------------------------------------------------------------------------------ small parts
_OUT = re.compile(r"=?(?P<folder>'?[^\[\]!]*)\[(?P<file>[^\[\]]+)\][^\[\]!]*!")
_UNSEEN = W._phrases("hidden|hide|not shown|not visible|out of sight|masque|masquee|masques|masquees|cache|cachee|caches|cachees|مخفي|مخفية|المخفي|المخفية|مخفى|oculto|oculta|ausgeblendet")
_CIRCLE = W._phrases("iterative|iteration|iterations|iterate|circular|circularity|circ|circularite|circulaire|iteratif|iterativement|تكرار|التكرار|تكراري|التكراري|دائري|دائرية|الدائرية|zirkel|circularidad")
_SET = W._phrases("target|goal|objective|hurdle|minimum required|last year|prior year|previous year|consensus|guidance|objectif|cible|exercice precedent|المستهدف|مستهدف|الهدف|العام السابق|ziel|vorjahr")
_RESULTS = frozenset(("ebitda", "ebit", "ebt", "gross_profit", "net_income", "ev", "equity_value", "irr", "moic", "npv", "per_share", "fcf", "cfads", "tv", "tv_pv", "dscr", "icr", "debt", "net_debt", "cash", "revenue", "multiple", "yield"))
_MEASURES = frozenset(("irr", "moic", "npv", "per_share", "dscr", "icr", "ebitda", "net_income", "equity_value", "fcf", "multiple", "yield", "margin"))
_SHOWS = W._phrases("summary|result|results|output|outputs|dashboard|key figure|key figures|returns|synthese|resultats|الملخص|ملخص|النتائج|zusammenfassung|ergebnis|resumen")
# what a result says of a whole row
_TAKEN = (("MIN", W._phrases("lowest|smallest|plus bas|plus basse|ادنى|اقل")), ("MAX", W._phrases("highest|peak|largest|plus haut|plus haute|اعلى")), ("AVERAGE", W._phrases("average|avg|mean|moyen|moyenne|متوسط")),
          ("SUM", W._phrases("all years|all periods|all months|cumulative|cumule|cumulee|over the period|over the plan|over three years|over four years|over five years|over six years|over ten years|sum|whole period|sur la periode|مجموع")))
_TAKEN_WORDS = W.tokens("lowest smallest plus bas basse highest peak largest haut haute average avg mean moyen moyenne all years periods months cumulative cumule cumulee over period plan two three four five six seven eight nine ten sum whole sur periode "
                        "ادنى أدنى اقل أقل اعلى أعلى متوسط مجموع إجمالي اجمالي")
# functions that every program works out alike, from the cells they read alone
_PLAIN_WORK = frozenset("SUM SUMIF SUMIFS SUMPRODUCT AVERAGE AVERAGEIF AVERAGEIFS MIN MAX MEDIAN ROUND ROUNDUP ROUNDDOWN INT TRUNC ABS SIGN MOD POWER SQRT EXP LN LOG10 IF AND OR NOT IFERROR IFNA CHOOSE INDEX MATCH VLOOKUP HLOOKUP "
                        "LOOKUP COUNT COUNTA COUNTIF COUNTIFS COUNTBLANK NPV PMT PV FV IPMT PPMT SLN YEAR MONTH DAY DATE EDATE EOMONTH ISNUMBER ISBLANK ISERROR ISTEXT N PRODUCT LARGE SMALL SUBTOTAL".split())


def _name(label: str) -> frozenset:
    """The words of a label without its year and without 'all years'."""
    return frozenset(w for w in W.tokens(label) if not re.fullmatch(r"(?:fy|cy)?\d{2,4}[a-z]?", w) and w not in ("all", "years", "year", "sum", "cumulative", "cumule", "مجموع", "إجمالي", "اجمالي"))


def _one_by_one(lines: dict) -> frozenset:
    """The hidden lines of {line: (hidden, outline level)} but for whole outline groups that are folded."""
    out = set()
    for k, (hidden, level) in lines.items():
        if not hidden:
            continue
        if level:
            a = c = k
            while lines.get(a - 1, (0, 0))[1]:
                a -= 1
            while lines.get(c + 1, (0, 0))[1]:
                c += 1
            if all(lines[q][0] for q in range(a, c + 1) if lines[q][1] >= level):
                continue
        out.add(k)
    return frozenset(out)


def _last(name: str) -> str:
    return re.split(r"[\\/]", name.rstrip("\\/"))[-1] or name


def _exact(v, cell: Cell) -> str:
    """A figure with the digits that tell it from another one."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return v.isoformat()[:10] if isinstance(v, (dt.datetime, dt.date)) else f"'{str(v)[:30]}'" if isinstance(v, str) else str(v)
    if "%" in str(cell.fmt or ""):
        return f"{v * 100:.4g}%"
    return f"{v:,.0f}" if abs(v) >= 10_000 else f"{v:.6g}"


def _rings(b) -> list:
    """The strongly connected groups of the graph {cell: its readers} that hold a circle (Tarjan, without recursion)."""
    left = b.unsettled()                                           # whatever can be worked out in order is in no circle
    index, low, on, stack, out = {}, {}, set(), [], []
    for start in left:
        if start in index:
            continue
        work = [(start, iter(b.users(start)))]
        index[start] = low[start] = len(index)
        stack.append(start)
        on.add(start)
        while work:
            k, more = work[-1]
            for y in more:
                q = y.key
                if q not in left:
                    continue
                if q not in index:
                    index[q] = low[q] = len(index)
                    stack.append(q)
                    on.add(q)
                    work.append((q, iter(b.users(q))))
                    break
                if q in on:
                    low[k] = min(low[k], index[q])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[k])
                if low[k] == index[k]:
                    ring = []
                    while True:
                        q = stack.pop()
                        on.discard(q)
                        ring.append(left[q])
                        if q == k:
                            break
                    if len(ring) > 1 or any(y.key == k for y in b.readers(k)):
                        out.append(ring)
    return out


def _round(x: Cell, ring: set, b) -> list:
    """The shortest way from a cell of a circle back to itself."""
    came, todo = {x.key: None}, [x]
    for y in todo:
        for z in b.users(y.key):
            if z.key == x.key:
                way = [y]
                while came[way[-1].key] is not None:
                    way.append(came[way[-1].key])
                return way[::-1]
            if z.key in ring and z.key not in came:
                came[z.key] = y
                todo.append(z)
    return [x]
