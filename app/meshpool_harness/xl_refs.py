"""Moving rows and sheets in a workbook opened with openpyxl, the way Excel does it.

openpyxl moves cells and nothing else: after ``ws.delete_rows`` a named total still pointed at the old row, so the
summary that read it showed 0, the chart kept drawing the old range, and merges, colours, drop-downs, the filter, the
print area and row heights all stayed where the rows used to be. Every place that holds a reference is walked here:

- ``each_formula(wb, fn)``: cell formulas, defined names, charts, conditional formats, drop-downs, tables, links
- ``shift_rows(wb, ws, at, n)``: insert (n > 0) or delete (n < 0) rows, everything below and every reference with them
- ``not_taken_in``: the totals that stop right above or below rows that were put in
- ``rename_sheet`` and ``remove_sheet``: the same for a sheet's name
- ``grow_ranges``: ranges that ended on a list's last row now end on the row added under it"""
from __future__ import annotations

import copy
import functools
import re

BROKEN = "#REF!"
# Text in quotes, a reference into another workbook and a table's [column] are matched first and left as they are.
_REFS = re.compile(
    r'''(?P<skip>"(?:[^"]|"")*"|'[^'\[]*\[[^']*'![$\w:]+|\[[^\[\]]+\][^\s!()+\-*/,;=<>&^]*![$\w:]+'''
    r'''|\[(?:[^\[\]]|\[[^\[\]]*\])*\])'''
    r'''|(?<![\w.!'"$])(?P<sheet>(?:'(?:[^']|'')+'|[^\W\d][\w.]*)!)?'''
    r'''(?:(?P<c1>\$?[A-Za-z]{1,3})(?P<a1>\$?)(?P<r1>[1-9]\d{0,6})(?::(?P<c2>\$?[A-Za-z]{1,3})(?P<a2>\$?)(?P<r2>[1-9]\d{0,6}))?'''
    r'''|(?P<b1>\$?)(?P<w1>[1-9]\d{0,6}):(?P<b2>\$?)(?P<w2>[1-9]\d{0,6})|(?P<cols>\$?[A-Za-z]{1,3}:\$?[A-Za-z]{1,3}))'''
    r'''(?![\w(.!])''')


def quoted(name: str) -> str:
    return "'" + str(name).replace("'", "''") + "'"


def _sheet_of(m) -> str | None:
    s = m.group("sheet")
    if not s:
        return None
    s = s[:-1]
    return s[1:-1].replace("''", "'") if s.startswith("'") else s


def _same(a, b) -> bool:
    return str(a).casefold() == str(b).casefold()


def refs(text: str):
    """(sheet or None, column letters, row, last column letters or None, last row or None, text) of each cell or range."""
    for m in _REFS.finditer(text or ""):
        if m.group("skip") or not m.group("r1"):
            continue
        yield (_sheet_of(m), m.group("c1").replace("$", "").upper(), int(m.group("r1")),
               (m.group("c2") or "").replace("$", "").upper() or None, int(m.group("r2")) if m.group("r2") else None,
               m.group(0))


class RowMap:
    """Where each row goes: n rows added before row `at`, or -n rows taken out from it."""

    def __init__(self, at: int, n: int):
        self.at, self.n = at, n
        self.last = at - n - 1                       # the last row taken out (deleting only)

    def one(self, r: int):
        if r < self.at:
            return r
        return None if self.n < 0 and r <= self.last else r + self.n

    def span(self, a: int, b: int):
        if a > b:
            a, b = b, a
        if self.n > 0:
            return self.one(a), self.one(b)
        if a >= self.at and b <= self.last:
            return None
        return (self.at if self.at <= a <= self.last else self.one(a),
                self.at - 1 if self.at <= b <= self.last else self.one(b))


def _move(text: str, host: str | None, sheet: str, rows: RowMap, tops=None) -> str:
    """`text` with its references to `sheet` moved. tops: (old, new) first row of the area a colour rule or a drop-down
    covers on that sheet: its rows without a $ count from there."""
    def sub(m):
        if m.group("skip") or m.group("cols") or not _same(_sheet_of(m) or host or "", sheet):
            return m.group(0)
        pre, d = m.group("sheet") or "", (tops[1] - tops[0]) if tops else 0
        if m.group("w1"):
            got = rows.span(int(m.group("w1")), int(m.group("w2")))
            return pre + (f"{m.group('b1')}{got[0]}:{m.group('b2')}{got[1]}" if got else BROKEN)
        r1 = int(m.group("r1"))
        if m.group("r2"):
            r2 = int(m.group("r2"))
            if tops and not (m.group("a1") and m.group("a2")):
                got = [r + d if not a else (rows.one(r) or rows.at) for r, a in ((r1, m.group("a1")), (r2, m.group("a2")))]
            else:
                got = rows.span(r1, r2)
            return pre + (f"{m.group('c1')}{m.group('a1')}{got[0]}:{m.group('c2')}{m.group('a2')}{got[1]}" if got else BROKEN)
        r = r1 + d if tops and not m.group("a1") else rows.one(r1)
        return pre + (f"{m.group('c1')}{m.group('a1')}{r}" if r else BROKEN)
    return _REFS.sub(sub, text)


def _resheet(text: str, old: str, new: str | None) -> str:
    """`text` with references to sheet `old` renamed, or broken when new is None."""
    def sub(m):
        if m.group("skip") or not m.group("sheet") or not _same(_sheet_of(m), old):
            return m.group(0)
        return BROKEN if new is None else quoted(new) + "!" + m.group(0)[len(m.group("sheet")):]
    return _REFS.sub(sub, text)


# ------------------------------------------------------------------------------------------------ every reference
def _all_charts(wb):
    """(sheet, chart on it, each chart drawn inside it) of the workbook."""
    for ws in list(wb.worksheets) + list(getattr(wb, "chartsheets", [])):
        for ch in list(getattr(ws, "_charts", [])):
            for part in list(getattr(ch, "_charts", None) or [ch]):
                yield ws, ch, part


def _chart_refs(part):
    """The objects of a chart whose `f` is a reference: values, categories, series names, titles."""
    def of(o, *kinds):
        return [x for x in (getattr(o, k, None) for k in kinds) if x is not None and getattr(x, "f", None)]
    out = []
    for s in getattr(part, "series", None) or []:
        for k in ("val", "yVal", "xVal", "cat", "bubbleSize"):
            out += of(getattr(s, k, None), "numRef", "strRef", "multiLvlStrRef")
        out += of(getattr(s, "tx", None), "strRef")
    for t in (part, getattr(part, "x_axis", None), getattr(part, "y_axis", None)):
        out += of(getattr(getattr(t, "title", None), "tx", None), "strRef")
    return out


def _is_formula(v) -> bool:
    return isinstance(v, str) and len(v) > 1 and v.startswith("=")


def each_formula(wb, fn) -> int:
    """Pass every text of the workbook that can hold a reference through fn(text, sheet name or None, cell or None,
    sqref or None); returns how many cell formulas changed."""
    changed = 0
    for ws in wb.worksheets:
        t = ws.title
        for c in list(ws._cells.values()):
            v = getattr(c, "value", None)
            if _is_formula(v):
                new = fn(v, t, c, None)
                if new != v:
                    c.value = new
                    changed += 1
            elif v is not None and _is_formula(getattr(v, "text", None)):           # an array formula
                new = fn(v.text, t, c, None)
                changed += new != v.text
                v.text = new
            link = getattr(c, "hyperlink", None)
            if link is not None and link.location:
                link.location = fn(link.location, t, None, None)
        for cf in ws.conditional_formatting:
            for rule in cf.rules:
                rule.formula = [fn(f, t, None, cf.sqref) if isinstance(f, str) else f for f in rule.formula or []]
                for scale in (rule.colorScale, rule.dataBar, rule.iconSet):
                    for v in getattr(scale, "cfvo", None) or []:
                        if v.type == "formula" and isinstance(v.val, str):
                            v.val = fn(v.val, t, None, cf.sqref)
        for dv in ws.data_validations.dataValidation:
            for k in ("formula1", "formula2"):
                if isinstance(getattr(dv, k), str):
                    setattr(dv, k, fn(getattr(dv, k), t, None, dv.sqref))
        for tab in ws.tables.values():
            for col in tab.tableColumns or []:
                for k in ("calculatedColumnFormula", "totalsRowFormula"):
                    f = getattr(col, k, None)
                    if f is not None and isinstance(f.attr_text, str):
                        f.attr_text = fn(f.attr_text, t, None, None)
        for dn in ws.defined_names.values():
            if isinstance(dn.attr_text, str):
                dn.attr_text = fn(dn.attr_text, None, None, None)
    for dn in wb.defined_names.values():
        if isinstance(dn.attr_text, str):
            dn.attr_text = fn(dn.attr_text, None, None, None)
    for _ws, _ch, part in _all_charts(wb):
        for ref in _chart_refs(part):
            new = fn(ref.f, None, None, None)
            if new != ref.f:
                ref.f = new
                for k in ("numCache", "strCache", "multiLvlStrCache"):               # the figures of the old range
                    if getattr(ref, k, None) is not None:
                        setattr(ref, k, None)
    return changed


def _drop_broken(wb) -> list[str]:
    """Take out what cannot show anything any more: chart series with no values, charts with no series, and colour
    rules and drop-downs that read a place that is gone. Says what went."""
    said, gone, series = [], 0, 0
    for ws in list(wb.worksheets) + list(getattr(wb, "chartsheets", [])):
        keep = []
        for ch in getattr(ws, "_charts", []):
            parts, left, cut = list(getattr(ch, "_charts", None) or [ch]), 0, 0
            for part in parts:
                had = list(getattr(part, "series", None) or [])
                live = [s for s in had if not any(BROKEN in r.f for k in ("val", "yVal")
                                                  for r in [getattr(getattr(s, k, None), "numRef", None)] if r is not None)]
                if len(live) != len(had):
                    part.series = live
                    cut += len(had) - len(live)
                for ref in _chart_refs(part):
                    if BROKEN in ref.f:                                              # a name or a label row that is gone
                        for s in live:
                            for k in ("tx", "cat", "xVal"):
                                if ref in [getattr(getattr(s, k, None), n, None) for n in ("numRef", "strRef", "multiLvlStrRef")]:
                                    setattr(s, k, None)
                left += len(live)
            if cut and not left:
                gone += 1
            else:
                keep.append(ch)
                series += cut
        if len(keep) != len(getattr(ws, "_charts", [])):
            ws._charts = keep
        if not hasattr(ws, "data_validations"):
            continue
        dvs = ws.data_validations.dataValidation
        ws.data_validations.dataValidation = [d for d in dvs if BROKEN not in f"{d.formula1}{d.formula2}"]
        if len(ws.data_validations.dataValidation) != len(dvs):
            said.append(f"a drop-down on {ws.title} that read it was removed")
        cfs = [(cf, r) for cf in ws.conditional_formatting for r in cf.rules]
        if any(BROKEN in str(f) for _, r in cfs for f in r.formula or []):
            _set_colours(ws, [(str(cf.sqref), r) for cf, r in cfs if not any(BROKEN in str(f) for f in r.formula or [])])
            said.append(f"a colour rule on {ws.title} that read it was removed")
    if series:
        said.append(f"{series} chart series that read it {'was' if series == 1 else 'were'} removed")
    if gone:
        said.append(f"{gone} chart{'' if gone == 1 else 's'} that showed only it {'was' if gone == 1 else 'were'} removed")
    return said


def _set_colours(ws, rules) -> None:
    from openpyxl.formatting.formatting import ConditionalFormattingList
    ws.conditional_formatting = ConditionalFormattingList()
    for sqref, rule in rules:
        ws.conditional_formatting.add(sqref, rule)


# ------------------------------------------------------------------------------------------------ rows
def _area(ref: str, rows: RowMap):
    """A1:D11 (or B9, or several with spaces between) moved; None when all of it is gone."""
    from openpyxl.utils import get_column_letter as L
    from openpyxl.utils.cell import range_boundaries
    out = []
    for piece in str(ref).replace("$", "").split():
        c0, r0, c1, r1 = range_boundaries(piece)
        if r0 is None:                                                               # whole columns
            out.append(piece)
            continue
        got = rows.span(r0, r1)
        if got:
            a, b = (f"{L(c)}{r}" if c else str(r) for c, r in ((c0, got[0]), (c1, got[1])))
            out.append(a if a == b and ":" not in piece else f"{a}:{b}")
    return " ".join(out) or None


def _top(sqref) -> int:
    return min((r.min_row for r in sqref.ranges), default=1)


def shift_rows(wb, ws, at: int, n: int) -> tuple[int, list[str]]:
    """Insert n empty rows before row `at` (n > 0), or delete -n rows from it. Returns (cell formulas re-pointed, what
    else the person should hear)."""
    rows, title, said = RowMap(at, n), ws.title, []

    def fn(text, host, _cell, sqref):
        tops = None
        if sqref is not None and _same(host, title):
            new = _area(str(sqref), rows)
            if new:
                old = _top(sqref)
                tops = (old, min(int(re.search(r"\d+", p).group()) for p in new.split() if re.search(r"\d", p))
                        if re.search(r"\d", new) else old)
        return _move(text, host, title, rows, tops)
    ws.new_rows = {r for r in map(rows.one, getattr(ws, "new_rows", ())) if r}      # see not_taken_in
    names = {k for k, d in wb.defined_names.items() if BROKEN not in str(d.attr_text)}
    changed = each_formula(wb, fn)
    lost = [k for k in names if BROKEN in str(wb.defined_names[k].attr_text)]
    if lost:
        said.append("the name" + ("s " if len(lost) > 1 else " ") + ", ".join(lost[:5]) + " pointed at a deleted row and "
                    f"now show{'' if len(lost) > 1 else 's'} #REF!")

    # the cells themselves, with their styles, notes and links
    from openpyxl.cell.cell import Cell, MergedCell
    cells = {}
    for (r, c), cell in sorted(ws._cells.items()):
        to = rows.one(r)
        if to is None:
            continue
        cell.row = to
        cells[(to, c)] = cell
        if getattr(cell, "hyperlink", None) is not None:
            cell.hyperlink.ref = cell.coordinate
        arr = getattr(cell, "value", None)
        if arr is not None and not isinstance(arr, str) and isinstance(getattr(arr, "ref", None), str):
            arr.ref = _area(arr.ref, rows) or arr.ref
    ws._cells = cells
    ws._current_row = max((r for r, _ in cells), default=0)
    dims = {r: d for r, d in sorted(ws.row_dimensions.items())}
    ws.row_dimensions.clear()
    for r, d in dims.items():
        to = rows.one(r)
        if to is not None:
            d.index = to
            ws.row_dimensions[to] = d

    merged = list(ws.merged_cells.ranges)
    ws.merged_cells.ranges.clear()
    for m in merged:
        got = rows.span(m.min_row, m.max_row)
        if got and (got[0] < got[1] or m.min_col < m.max_col):
            m.min_row, m.max_row = got
            ws.merged_cells.ranges.add(m)
            head = ws._cells.get((m.min_row, m.min_col))
            if isinstance(head, MergedCell):                                         # its top row, with the text, is gone
                ws._cells[(m.min_row, m.min_col)] = Cell(ws, row=m.min_row, column=m.min_col)
        else:
            for c in range(m.min_col, m.max_col + 1):
                if got and isinstance(ws._cells.get((got[0], c)), MergedCell):
                    ws._cells[(got[0], c)] = Cell(ws, row=got[0], column=c)

    _set_colours(ws, [(new, r) for cf in ws.conditional_formatting for new in [_area(str(cf.sqref), rows)] if new
                      for r in cf.rules])
    from openpyxl.worksheet.cell_range import MultiCellRange
    keep = []
    for dv in ws.data_validations.dataValidation:
        new = _area(str(dv.sqref), rows)
        if new:
            dv.sqref = MultiCellRange(new)
            keep.append(dv)
    ws.data_validations.dataValidation = keep

    if ws.auto_filter.ref:
        ws.auto_filter.ref = _area(ws.auto_filter.ref, rows)
        _sort_state(ws.auto_filter, rows)
    area = str(ws.print_area or "")
    if area:
        parts = [_area(p.rpartition("!")[2], rows) for p in re.split(r",(?=(?:[^']*'[^']*')*[^']*$)", area)]
        ws.print_area = [p for p in parts if p] or None
    if ws.print_title_rows:
        a, b = (int(x) for x in str(ws.print_title_rows).replace("$", "").split(":"))
        got = rows.span(a, b)
        if got:
            ws.print_title_rows = f"{got[0]}:{got[1]}"
        else:
            ws._print_rows = None
    pane = ws.sheet_view.pane
    if pane is not None and pane.state == "frozen" and pane.ySplit:
        top = max(1, _first_row(ws))
        head = rows.span(top, top + int(pane.ySplit) - 1)
        if head and at < top + int(pane.ySplit):
            pane.ySplit = head[1] - head[0] + 1
            col = re.sub(r"\d", "", pane.topLeftCell or "A1") or "A"
            pane.topLeftCell = f"{col}{head[1] + 1}"
    for tab in list(ws.tables.values()):
        said += _move_table(ws, tab, rows)
    for b in list(getattr(ws.row_breaks, "brk", None) or []):
        to = rows.one(b.id)
        if to:
            b.id = to
        else:
            ws.row_breaks.brk.remove(b)
    for d in list(ws._charts) + list(ws._images):
        _move_drawing(d, rows)
    _move_pivots(wb, ws, rows)
    return changed, said + _drop_broken(wb)


def not_taken_in(wb) -> list[str]:
    """The formulas with a range that ends right above the rows an edit put in (ws.new_rows), or begins right below them, and how each
    would read with them: a line put in under the last one of a group is not in the group's total, as in Excel, and nobody said so. Only
    said, never changed: whether the line belongs there is not known. Rows nothing was written to yet count, a new total does not."""
    from openpyxl.utils import column_index_from_string as N
    out = []
    for ws in wb.worksheets:
        new, cells = getattr(ws, "new_rows", None) or set(), ws._cells
        if not new:
            continue

        def line(r, edge, c0, c1):
            """Is row r like the row at the edge of the range: a figure where that has one, and not worked out from the rows there or their total?"""
            like = False
            for c in range(c0, c1 + 1):
                v, old = (getattr(cells.get((x, c)), "value", None) for x in (r, edge))
                if _is_formula(v) and any(_same(s or ws.title, ws.title) and N(k) <= c <= N(k2 or k) and (a, b or a) != (r, r) for s, k, a, k2, b, _ in refs(v)):
                    return False                          # worked out from the lines or their total: VAT, an average. In the sum it would read itself
                like = like or v is not None and (not isinstance(v, str) or _is_formula(v) or isinstance(old, str) and not _is_formula(old))
            return like
        written = {r for (r, _c), x in cells.items() if r in new and getattr(x, "value", None) is not None}

        @functools.lru_cache(None)
        def reach(r, step, c0, c1):
            """The last of the new rows next to row r that belong to its range."""
            edge, run = r, []
            while r + step in new:
                r += step
                run.append(r)
            if run and not written.isdisjoint(run):
                run = run[:next((i for i, x in enumerate(run) if not line(x, edge, c0, c1)), len(run))]
            return run[-1] if run else edge
        found, missed = [], set()

        def with_them(text, host, cell):
            def sub(m):
                if m.group("skip") or not m.group("r2") or not _same(_sheet_of(m) or host or "", ws.title):
                    return m.group(0)
                (a, b), (c0, c1) = sorted((int(m.group("r1")), int(m.group("r2")))), sorted(N(m.group(k).replace("$", "")) for k in ("c1", "c2"))
                here = cell is not None and _same(host, ws.title)
                if a == b and c0 != c1 or here and (cell.row in new or cell.row == b and not m.group("a2")):      # across; or a running total
                    return m.group(0)
                first, last = reach(a, -1, c0, c1), reach(b, 1, c0, c1)
                missed.update(range(first, a), range(b + 1, last + 1))
                return m.group(0) if (first, last) == (a, b) else \
                    f"{m.group('sheet') or ''}{m.group('c1')}{m.group('a1')}{first}:{m.group('c2')}{m.group('a2')}{last}"
            return _REFS.sub(sub, text)
        for w in wb.worksheets:
            for c in list(w._cells.values()):
                v = getattr(c, "value", None)
                v = v if isinstance(v, str) else getattr(v, "text", None)
                if _is_formula(v) and ":" in v and (got := with_them(v, w.title, c)) != v:
                    found.append(f"{'' if w is ws else quoted(w.title) + '!'}{c.coordinate} {v}, with {{}} {got}")
        for k, d in wb.defined_names.items():
            if (got := with_them(str(d.attr_text or ""), None, None)) != str(d.attr_text or ""):
                found.append(f"the name {k} {d.attr_text}, with {{}} {got}")
        if found:
            rows = sorted(missed)
            them = f"row {rows[0]}" if len(rows) == 1 else f"rows {rows[0]} to {rows[-1]}" if rows[-1] - rows[0] == len(rows) - 1 \
                else "rows " + ", ".join(map(str, rows[:10]))
            out.append(f"{them[0].upper()}{them[1:]} on {ws.title} {'is' if len(rows) == 1 else 'are'} outside the range of: "
                       + "; ".join(x.replace("{}", "it" if len(rows) == 1 else "them", 1) for x in found[:6])
                       + (f"; and {len(found) - 6} more" if len(found) > 6 else "")
                       + f". Nothing was changed there. If {them} belong{'s' if len(rows) == 1 else ''} to that group, set those formulas so with set_cell")
    return out


def formulas_left_out(wb) -> list[str]:
    """Cells left empty in a line that an edit put between two others (ws.new_rows), where both of those have the same formula: a product
    put into a stock list had no balance, and the total left it out. Said, never filled: it may be empty on purpose. A running balance under
    the line that still goes on from the row above it is named too."""
    from openpyxl.formula.translate import Translator
    from openpyxl.utils import get_column_letter as L

    from meshpool_harness import xl_edit as XE
    out = []
    for ws in wb.worksheets:
        new = set(getattr(ws, "new_rows", None) or ())
        runs = [[r] for r in sorted(new) if r - 1 not in new]
        for run in runs:
            while run[-1] + 1 in new:
                run.append(run[-1] + 1)
            a, b = run[0], run[-1]
            if a < 2:
                continue
            up, down = (XE._row_values(ws, r, range(1, ws.max_column + 1)) for r in (a - 1, b + 1))
            before = RowMap(a, a - b - 1)                   # as they read without the new rows
            same = [c for c, v in up.items() if isinstance(v, str) and isinstance(w := down.get(c), str) and _is_formula(v) and _is_formula(w) and
                    Translator(_move(v, ws.title, ws.title, before), f"{L(c)}{a - 1}").translate_formula(f"{L(c)}{a}") == _move(w, ws.title, ws.title, before)]
            lines = [r for r in run if XE._has_figure(got := XE._row_values(ws, r, range(1, ws.max_column + 1))) and not XE._is_total(ws, r, got)]
            past = [f"{L(c)}{b + 1}" for c in same if any(
                not m.group("skip") and m.group("r1") == str(a - 1) and not m.group("a1") and not m.group("r2") and _same(_sheet_of(m) or ws.title, ws.title)
                for m in _REFS.finditer(down[c]))]
            if past and lines:
                out.append(f"{', '.join(past[:12])}{' and more' if len(past) > 12 else ''} on {ws.title} still read{'s' if len(past) == 1 else ''} row {a - 1}, the row "
                           f"above the new one{'' if a == b else 's'}: if the sum goes on through row {lines[-1]}, set_cell {'it' if len(past) == 1 else 'them'} to read that")
            for r in run if same else ():
                cells = XE._row_values(ws, r, range(1, ws.max_column + 1))
                empty = [f"{L(c)}{r}" for c in same if c not in cells and type(ws._cells.get((r, c))).__name__ != "MergedCell"]
                if empty and XE._has_figure(cells) and not XE._is_total(ws, r, cells):
                    out.append(f"{', '.join(empty[:12])}{' and more' if len(empty) > 12 else ''} on {ws.title} {'is' if len(empty) == 1 else 'are'} empty; "
                               f"rows {a - 1} and {b + 1} have a formula there. If row {r} is a line like those, set_cell them too")
    return out[:6]


def _first_row(ws) -> int:
    m = re.search(r"\d+", ws.sheet_view.topLeftCell or "")
    return int(m.group()) if m else 1


def _sort_state(f, rows: RowMap) -> None:
    s = getattr(f, "sortState", None)
    if s is None:
        return
    new = _area(s.ref, rows) if s.ref else None
    if not new:
        f.sortState = None
        return
    s.ref = new
    for c in s.sortCondition or []:
        c.ref = _area(c.ref, rows) or c.ref


def _move_table(ws, tab, rows: RowMap) -> list[str]:
    from openpyxl.utils.cell import range_boundaries
    c0, r0, c1, r1 = range_boundaries(tab.ref)
    new = _area(tab.ref, rows)
    head = int(1 if tab.headerRowCount is None else tab.headerRowCount)
    if new is None or (head and rows.one(r0) is None):
        del ws.tables[tab.displayName]
        return [f"the table {tab.displayName} lost its header row, so its cells are plain cells now"] if new else []
    if tab.totalsRowCount and rows.one(r1) is None:                                  # its totals row went: the last line is a line
        tab.totalsRowCount, tab.totalsRowShown = None, False
        for col in tab.tableColumns or []:
            col.totalsRowLabel = col.totalsRowFunction = col.totalsRowFormula = None
    a, b = range_boundaries(new)[1::2]
    if b - a < head + int(tab.totalsRowCount or 0):                                  # Excel keeps one empty row in a table
        if any(ws._cells.get((b + 1, c)) is not None and ws._cells[(b + 1, c)].value is not None for c in range(c0, c1 + 1)):
            del ws.tables[tab.displayName]
            return [f"the table {tab.displayName} has no rows left, so its header is plain cells now"]
        b += 1
    set_table_rows(tab, a, b)
    return []


def set_table_rows(tab, first: int, last: int) -> None:
    from openpyxl.utils import get_column_letter as L
    from openpyxl.utils.cell import range_boundaries
    c0, _, c1, _ = range_boundaries(tab.ref)
    tab.ref = f"{L(c0)}{first}:{L(c1)}{last}"
    if tab.autoFilter is not None and tab.autoFilter.ref:
        f0, _, f1, _ = range_boundaries(tab.autoFilter.ref)
        tab.autoFilter.ref = f"{L(f0)}{first}:{L(f1)}{last - int(tab.totalsRowCount or 0)}"
        tab.autoFilter.sortState = None
    tab.sortState = None


def _move_drawing(d, rows: RowMap) -> None:
    """A chart or a picture that starts below the change moves with the rows under it."""
    a = d.anchor
    if isinstance(a, str):
        m = re.fullmatch(r"\$?([A-Za-z]+)\$?(\d+)", a)
        if m:
            d.anchor = f"{m.group(1)}{rows.one(int(m.group(2))) or rows.at}"
        return
    start = getattr(a, "_from", None)
    if start is None:
        return
    to = (rows.one(start.row + 1) or rows.at) - 1
    end = getattr(a, "to", None)
    if end is not None:
        end.row += to - start.row
    start.row = to


def _move_pivots(wb, ws, rows: RowMap) -> None:
    done = set()
    for w in wb.worksheets:
        for p in getattr(w, "_pivots", None) or []:
            if w is ws and p.location is not None:
                p.location.ref = _area(p.location.ref, rows) or p.location.ref
            src = getattr(getattr(getattr(p, "cache", None), "cacheSource", None), "worksheetSource", None)
            if src is not None and id(src) not in done and src.ref and _same(src.sheet, ws.title):
                done.add(id(src))
                src.ref = _area(src.ref, rows) or src.ref


def grow_ranges(wb, ws, last: int, starts, cols, skip_rows, by: int = 1) -> tuple[int, list]:
    """Ranges over a list that ended on its last row, `last`, end `by` rows lower: the totals under it, names, charts,
    colours, drop-downs, the filter and the print area. starts: the rows such a range may begin on. cols: (first, last)
    column of the list. A formula inside the list itself (rows skip_rows) is left alone: a running total stays one. Returns (ranges made longer, [(cell, its formula)] that end on that row
    but begin elsewhere and so were left as they were)."""
    from openpyxl.utils import column_index_from_string as N
    count, left = [0], {}

    def inside(a, b):
        return cols[0] <= N(a) and N(b) <= cols[1]

    def fn(text, host, cell, sqref):
        if sqref is not None:
            return text
        if cell is not None and _same(host, ws.title) and cell.row in skip_rows and cols[0] <= cell.column <= cols[1]:
            return text

        def sub(m):
            if (m.group("skip") or not m.group("r2") or not last <= int(m.group("r2")) < last + by
                    or not _same(_sheet_of(m) or host or "", ws.title)
                    or not inside(m.group("c1").replace("$", ""), m.group("c2").replace("$", ""))):
                return m.group(0)
            if int(m.group("r1")) not in starts:
                if cell is not None:
                    left[f"{host}!{cell.coordinate}"] = text
                return m.group(0)
            count[0] += 1
            return f"{m.group(0)[:-len(m.group('r2'))]}{last + by}"
        return _REFS.sub(sub, text)
    each_formula(wb, fn)

    def longer(ref, least=2):
        from openpyxl.utils import get_column_letter as L
        from openpyxl.utils.cell import range_boundaries
        out = []
        for piece in str(ref).replace("$", "").split():
            c0, r0, c1, r1 = range_boundaries(piece)
            if r1 and last <= r1 < last + by and r1 - r0 + 1 >= least and c0 and c0 <= cols[1] and c1 >= cols[0]:
                piece = f"{L(c0)}{r0}:{L(c1)}{last + by}"
            out.append(piece)
        return " ".join(out)
    least = 1 if len(skip_rows) <= 1 else 2
    _set_colours(ws, [(longer(cf.sqref, least), r) for cf in ws.conditional_formatting for r in cf.rules])
    from openpyxl.worksheet.cell_range import MultiCellRange
    for dv in ws.data_validations.dataValidation:
        dv.sqref = MultiCellRange(longer(dv.sqref, least))
    if ws.auto_filter.ref:
        ws.auto_filter.ref = longer(ws.auto_filter.ref)
    if ws.print_area:
        parts = [p.rpartition("!")[2] for p in re.split(r",(?=(?:[^']*'[^']*')*[^']*$)", str(ws.print_area))]
        ws.print_area = [longer(p) for p in parts]
    return count[0], list(left.items())


# ------------------------------------------------------------------------------------------------ sheets
def rename_sheet(wb, ws, new: str) -> int:
    old = ws.title
    ws.title = next(t for t in (f"~{i}" for i in range(len(wb.sheetnames) + 1)) if t not in wb.sheetnames)
    ws.title = new                                       # openpyxl counts the sheet's own old name as taken: sales, Sales1
    n = each_formula(wb, lambda text, *_: _resheet(text, old, ws.title))
    for w in wb.worksheets:
        for p in getattr(w, "_pivots", None) or []:
            src = getattr(getattr(getattr(p, "cache", None), "cacheSource", None), "worksheetSource", None)
            if src is not None and src.sheet and _same(src.sheet, old):
                src.sheet = ws.title
    return n


def remove_sheet(wb, ws) -> tuple[int, list[str]]:
    """Take a sheet out as Excel does: formulas that read it show #REF!, never a sheet that is not there."""
    title, tables = ws.title, [t.displayName for t in ws.tables.values()]
    active = wb.active
    wb.remove(ws)
    wb.active = wb.worksheets.index(active) if active in wb.worksheets else next(
        (i for i, w in enumerate(wb.worksheets) if w.sheet_state == "visible"), 0)
    rx = re.compile(r"(?<![\w.'\"!])(?:" + "|".join(map(re.escape, tables)) + r")(?![\w.!(])(?:\[(?:[^\[\]]|\[[^\[\]]*\])*\])?",
                    re.I) if tables else None

    def fn(text, host, cell, _sqref):
        text = _resheet(text, title, None)
        if rx is not None and (cell is not None or host is None):
            parts = re.split(r'("(?:[^"]|"")*")', text)
            text = "".join(x if i % 2 else rx.sub(BROKEN, x) for i, x in enumerate(parts))
        return text
    for w in wb.worksheets:                                     # a link to the sheet goes nowhere now
        for c in list(w._cells.values()):
            link = getattr(c, "hyperlink", None)
            if link is not None and any(_same(s, title) for s, *_ in refs((link.location or link.target or "").lstrip("#"))):
                c.hyperlink = None
    n = each_formula(wb, fn)
    said = _drop_broken(wb)
    texts = " ".join(str(getattr(c.value, "text", c.value)) for w in wb.worksheets for c in w._cells.values()
                     if _is_formula(getattr(getattr(c, "value", None), "text", getattr(c, "value", None))))
    dead = [k for k, d in wb.defined_names.items() if BROKEN in str(d.attr_text)]
    used = [k for k in dead if re.search(rf"(?<![\w.]){re.escape(k)}(?![\w.(])", texts, re.I)]
    for k in dead:
        if k not in used:                                       # one that a formula still reads stays, as #REF!
            del wb.defined_names[k]
    if used:
        said.append("formulas still use the name" + ("s " if len(used) > 1 else " ") + ", ".join(used[:5])
                    + ", which pointed at it and now shows #REF!")
    for w in wb.worksheets:
        for k in [k for k, d in w.defined_names.items() if BROKEN in str(d.attr_text)]:
            del w.defined_names[k]
    return n, said


def copy_style(src, dst) -> None:
    dst._style = copy.copy(src._style)
