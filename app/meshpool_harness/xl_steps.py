"""More steps for a workbook, beside xl_edit's: a word changed everywhere, a column put in or taken out, rows sorted, a
range's look, new rows with what goes in them. Also which sheet a step means, and what the person typed after the model
last read the file."""
from __future__ import annotations

import copy
import datetime as _dt
import io
import threading
from string import ascii_uppercase

from meshpool_harness import xl_edit as E
from meshpool_harness import xl_refs as R
from meshpool_harness import xl_totals as T
from meshpool_harness.agent import word_text as WT

ALIASES = {"replace": "replace_text", "find_replace": "replace_text", "insert_column": "insert_columns", "add_column": "insert_columns",
           "add_columns": "insert_columns", "delete_column": "delete_columns", "remove_column": "delete_columns",
           "remove_columns": "delete_columns", "sort_range": "sort", "sort_rows": "sort", "format": "set_format",
           "format_range": "set_format", "format_cell": "set_format", "set_style": "set_format", "style": "set_format"}
OPS = "replace_text, insert_columns, delete_columns, sort"


class Miss(Exception):
    """A step that cannot be done; the text says why and how to give it."""


# ------------------------------------------------------------------------------------------------ which sheet
def _plain(s) -> str:
    return " ".join(WT.even(str(s))[0].split()).casefold()


def sheet(wb, o: dict, op: str):
    """The sheet a step means. A name in other capitals or with other spaces is that sheet. With none named it is the open
    one, unless the cell is empty there and holds something on another sheet: then it is asked, not guessed."""
    name = o.get("sheet") or (o.get("name") if op == "delete_sheet" else None)
    if name:
        near = [w for w in wb.worksheets if w.title == name] or [w for w in wb.worksheets if _plain(w.title) == _plain(name)]
        if len(near) == 1:
            return near[0]
        raise Miss(f"no sheet {name!r}: sheets are {wb.sheetnames}")
    here = wb.active if wb.active in wb.worksheets else wb.worksheets[0]
    at = o.get("cell") or o.get("start") or o.get("range")
    if op not in ("set_cell", "set_range", "clear_cell", "add_comment", "set_format") or not isinstance(at, str):
        return here
    try:
        c0, r0, c1, r1 = _box(here, at)
    except (ValueError, TypeError):
        return here

    def held(w):
        return any(getattr(w._cells.get((r, c)), "value", None) not in (None, "")
                   for r in range(r0, min(r1, r0 + 200) + 1) for c in range(c0, min(c1, c0 + 50) + 1))
    there = [w.title for w in wb.worksheets if w is not here and w.sheet_state == "visible" and held(w)]
    if held(here) or not there or not any(getattr(c, "value", None) not in (None, "") for c in here._cells.values()):
        return here
    raise Miss(f"{at} is empty on {here.title!r}, the sheet that is open, and holds something on "
               f"{', '.join(map(repr, there))}. Give `sheet`")


def _box(ws, ref: str) -> tuple:
    from openpyxl.utils.cell import range_boundaries
    c0, r0, c1, r1 = range_boundaries(str(ref).rpartition("!")[2].replace("$", "").upper())
    return c0 or 1, r0 or 1, c1 or ws.max_column, r1 or ws.max_row


def _letter(c: int) -> str:
    from openpyxl.utils import get_column_letter
    return get_column_letter(c)


def _letters(t: str) -> bool:
    """B, $AB: a column by its letters."""
    t = t.removeprefix("$")
    return 0 < len(t) <= 3 and t.isascii() and t.isalpha()


def column(ws, v, area=None) -> int:
    """A column given as a letter, a number or its heading."""
    from openpyxl.utils import column_index_from_string
    t = str(v if v is not None else "").strip()
    heads = [c for c in ws._cells.values() if isinstance(c.value, str) and _plain(c.value) == _plain(t)] if t else []
    if area is not None and area.head:
        heads = [c for c in heads if c.row == area.head] or heads
    if _letters(t) and not (heads and len(t) > 1):
        return column_index_from_string(t.lstrip("$").upper())
    if t.isdigit() and 0 < int(t) <= 16384:
        return int(t)
    if heads:
        return min(heads, key=lambda c: c.row).column
    raise Miss(f"there is no column {t!r}: give its letter, e.g. B, or its heading")


def show(v) -> str:
    if v is None or v == "":
        return "empty"
    if isinstance(v, (_dt.datetime, _dt.date)):
        return f"{v.day} {v:%B %Y}"
    if isinstance(v, float):
        return f"{v:g}"
    s = " ".join(str(getattr(v, "text", v)).split())
    return s if len(s) <= 60 else s[:57] + "..."


# ------------------------------------------------------------------------------------------------ what the model has read
_SEEN: dict = {}
_LOCK = threading.Lock()


def saw(path, who: str = "") -> None:
    """The model has the workbook as it is now: it read it, or its own edit wrote it. Kept as it is on the disk and only
    read when an edit asks."""
    from pathlib import Path
    try:
        p = Path(path).resolve()
        if p.stat().st_size > 3_000_000:
            return
        with _LOCK:
            _SEEN.pop((who, str(p)), None)
            _SEEN[(who, str(p))] = p.read_bytes()
            while len(_SEEN) > 12:
                _SEEN.pop(next(iter(_SEEN)))
    except OSError:                                         # not knowing only means no value is held back
        return


def _then(path, who: str) -> dict | None:
    """{(sheet, row, column): value} of the workbook as the model last had it; None when unknown."""
    from openpyxl import load_workbook
    from pathlib import Path
    key = (who, str(Path(path).resolve()))
    got = _SEEN.get(key)
    if isinstance(got, bytes):
        try:
            wb = load_workbook(io.BytesIO(got))
            got = {(ws.title, c.row, c.column): c.value for ws in wb.worksheets for c in ws._cells.values()
                   if getattr(c, "value", None) is not None}
        except Exception as e:  # noqa: BLE001
            from meshpool_harness.core.swallowed import swallowed
            swallowed(e, "xl_more.saw")
            got = {}
        _SEEN[key] = got
    return got


def persons_own(path, ws, cell, value, who: str = "") -> bool:
    """Whether `value` is only what the model read there, and the person has typed another since: a model that writes a
    whole column again to change one figure must not put the old ones back."""
    moved = ws.__dict__.get("mp_moves")                     # this edit moved the cells: what was read stood elsewhere
    seen = _then(path, who) if value not in (None, "") and not moved and not R._is_formula(value) else None
    was = seen.get((ws.title, cell.row, cell.column)) if seen else None
    return was is not None and cell.value != was and E.typed(value, cell, E.above(ws, cell))[0] == was


# ------------------------------------------------------------------------------------------------ the steps
def replace_text(wb, ws, o: dict) -> str:
    find, new = str(o.get("find") or ""), "" if o.get("replace") is None else str(o["replace"])
    if not find.strip():
        raise Miss("give `find`: the words to look for")
    at = o.get("range") or o.get("cell")
    part = o.get("whole_word") in (False, "false", 0, "no")
    sheets = [ws] if o.get("sheet") or at else wb.worksheets
    words = [c.value for w in sheets for c in w._cells.values() if isinstance(getattr(c, "value", None), str) and not c.value.startswith("=")]
    look = WT.Finder(find, words)
    done, inside, formulas = [], 0, 0
    for w in sheets:
        box = _box(w, at) if at else None
        for c in list(w._cells.values()):
            v = getattr(c, "value", None)
            if v is None or box and not (box[1] <= c.row <= box[3] and box[0] <= c.column <= box[2]):
                continue
            if isinstance(v, str) and not v.startswith("="):
                spans = look.all(v)
                ok = [(a, b) for a, b in spans if part or not (
                    a and v[a - 1].isalnum() and v[a].isalnum() or b < len(v) and v[b - 1].isalnum() and v[b].isalnum())]
                inside += len(spans) - len(ok)
                for a, b in reversed(ok):
                    v = v[:a] + new + v[b:]
                if ok:
                    if len(ok) == 1 and v == new:
                        E.put(w, c, new)
                    else:
                        c.value = v
                    done.append(f"{w.title}!{c.coordinate}")
            elif R._is_formula(getattr(v, "text", v)):
                formulas += find.casefold() in str(getattr(v, "text", v)).casefold()
            elif not isinstance(v, bool) and E.typed(find, c, c)[0] == v:       # "100" is the cell that holds 100
                E.put(w, c, new)
                done.append(f"{w.title}!{c.coordinate}")
    left = (f"; {inside} inside longer words left as they are (whole_word=false changes them too)" if inside else "") + \
        (f"; {formulas} formula(s) that name it were left as they are" if formulas else "")
    if not done:
        near = WT.nearest(find, words)
        raise Miss(f"text not found: {find[:60]!r}" + left + (f". The nearest is {near[:120]!r}" if near else ""))
    return f"replaced {find[:40]!r} in {len(done)} cell(s): {', '.join(done[:8])}{'...' if len(done) > 8 else ''}{left}"


_COLOURS = {"red": "C00000", "green": "00803C", "blue": "1F4E9E", "yellow": "FFFF00", "orange": "ED7D31", "grey": "808080",
            "gray": "808080", "black": "000000", "white": "FFFFFF", "light green": "C6EFCE", "light red": "FFC7CE",
            "light yellow": "FFF2CC", "light blue": "DDEBF7", "light grey": "E7E6E6", "light gray": "E7E6E6", "purple": "7030A0"}


def _colour(v) -> str:
    t = str(v).strip().lower()
    h = _COLOURS.get(t) or t.lstrip("#")
    if len(h) == 3:
        h = "".join(x * 2 for x in h)
    if len(h) != 6 or set(h.lower()) - set("0123456789abcdef"):
        raise Miss(f"{v!r} is no colour: give one such as #C00000 or red")
    return h.upper()


def _yes(v) -> bool:
    return str(v).strip().lower() not in ("false", "0", "no", "off", "none", "")


def look(wb, ws, o: dict) -> str:
    from openpyxl.styles import Alignment, PatternFill
    ref = o.get("range") or o.get("cell") or o.get("start") or (f"{o['column']}:{o['column']}" if o.get("column") else None)
    if ref is None and o.get("row"):
        ref = f"{o['row']}:{o['row']}"
    code = ""
    given = next((o[k] for k in ("number_format", "format", "value", "style") if isinstance(o.get(k), str) and o[k]), "")
    if given:
        from engines.sheets.builder import fmt_code
        try:
            code = fmt_code(given)
        except ValueError as e:
            raise Miss(str(e)) from None
    said = [code and f"shown as {code}", *(w if _yes(o[k]) else f"not {w}" for k, w in
                                         (("bold", "bold"), ("italic", "italic"), ("underline", "underlined"), ("wrap", "wrapped"))
                                         if o.get(k) is not None),
            o.get("color") and f"in {o['color']}", o.get("fill") and f"filled {o['fill']}",
            o.get("size") and f"at {float(o['size']):g} points", o.get("align") and f"aligned {o['align']}"]
    said = [x for x in said if x]
    if not ref or not said:
        raise Miss("set_format needs range (B2:B20 or B:B) and what to set: number_format (usd, pct, date or an Excel format "
                   "such as #,##0.00), bold, italic, underline, color, fill, size, align or wrap")
    c0, r0, c1, r1 = _box(ws, ref)
    cells = [ws.cell(r, c) for r in range(r0, min(r1, max(ws.max_row, r0)) + 1) for c in range(c0, min(c1, max(ws.max_column, c0)) + 1)]
    cells = [c for c in cells if type(c).__name__ != "MergedCell"]
    font = {k: _yes(o[f]) for k, f in (("b", "bold"), ("i", "italic")) if o.get(f) is not None}
    if o.get("underline") is not None:
        font["u"] = "single" if _yes(o["underline"]) else None
    if o.get("color"):
        font["color"] = _colour(o["color"])
    if o.get("size"):
        font["sz"] = float(o["size"])
    for c in cells:
        if code:
            c.number_format = code
        if font:
            f = copy.copy(c.font)
            for k, v in font.items():
                setattr(f, k, v)
            c.font = f
        if o.get("fill"):
            c.fill = PatternFill() if str(o["fill"]).lower() in ("none", "no") else PatternFill("solid", fgColor=_colour(o["fill"]))
        if o.get("align") or o.get("wrap") is not None:
            a = copy.copy(c.alignment)
            if o.get("align"):
                if str(o["align"]).lower() not in ("left", "center", "right", "justify", "general"):
                    raise Miss("align must be left, center or right")
                a.horizontal = str(o["align"]).lower()
            if o.get("wrap") is not None:
                a.wrap_text = _yes(o["wrap"])
            c.alignment = a if isinstance(a, Alignment) else Alignment(horizontal=a.horizontal)
    return f"{ws.title}!{ref} {', '.join(said)}"


def _rows_of(v) -> list:
    v = v or []
    return [r if isinstance(r, list) else [r] for r in v] if any(isinstance(r, list) for r in v) else [v] if v else []


def at_the_edge(wb, ws, at: int, n: int) -> tuple[int, list]:
    """New rows `at`..`at+n-1` that stand right above a total, or first under the heading of the lines it adds up. The rows
    a range already read are inside it by themselves; these two places are outside it, and the total beside them counts them
    all the same, with every range, name and chart that reads the same lines. -> (ranges made longer, who still misses it)"""
    new, grown, missed = range(at, at + n), 0, []

    def own(row, col, want):                              # the ranges of its own column that the formula in this cell reads
        v = getattr(ws._cells.get((row, col)), "value", None)
        return {(r1, r2) for s, c1, r1, c2, r2, _ in R.refs(v) if r2 and c1 == c2 == _letter(col) and want(r1, r2)
                and (s is None or R._same(s, ws.title))} if R._is_formula(v) else set()
    under = {c for r, c in ws._cells if r == at + n}
    over = {c: got for c in under if (got := own(at + n, c, lambda a, b: b == at - 1))}
    if over:
        first = min(a for got in over.values() for a, _ in got)
        grown += R.grow_ranges(wb, ws, at - 1, {a for got in over.values() for a, _ in got}, (min(under), max(under)),
                               set(range(first, at + n)), n)[0]
    begin = {(a, b) for r, c in list(ws._cells) if r > at + n for a, b in own(r, c, lambda a, b, r=r: a == at + n and b == r - 1)}
    if begin:
        def fn(text, host, cell, sqref):
            def sub(m):
                if m.group("skip") or not m.group("r2") or (int(m.group("r1")), int(m.group("r2"))) not in begin \
                        or not R._same(R._sheet_of(m) or host or "", ws.title):
                    return m.group(0)
                nonlocal grown
                grown += 1
                return f"{m.group('sheet') or ''}{m.group('c1')}{m.group('a1')}{at}:{m.group('c2')}{m.group('a2')}{m.group('r2')}"
            return text if sqref is not None else R._REFS.sub(sub, text)
        R.each_formula(wb, fn)
    foot = [v for c in under if R._is_formula(v := getattr(ws._cells.get((at + n, c)), "value", None))]
    if not over and not begin and any(r2 is None and r1 == at - 1 for v in foot for _, _, r1, _, r2, _ in R.refs(v)):      # a total that names its lines one by one
        low = at
        while low > 1 and any(isinstance(getattr(ws._cells.get((low - 1, c)), "value", None), (int, float)) for c in under):
            low -= 1
        cols, lines = (min(under), max(under)), range(low, at)
        grown = T.count_in(wb, ws, cols, lines, new)
        missed = T.left_out(wb, ws, cols, lines, new)
    return grown, missed


def add_rows(wb, ws, at: int, rows: list) -> str:
    """Rows with values, inside the list, above its row `at`: they look like the lines beside them, the worked-out columns
    go on, and a total that names its lines one by one counts them too. What reads a range over the list grew already."""
    n, filled = len(rows), E._values_by_row(ws)
    area = E._find_list(ws, filled, list(max(rows, key=len)))
    moved, said = R.shift_rows(wb, ws, at, n)
    listed = area is not None and area.first <= at <= area.last
    src = at - 1 if at > 1 and not (listed and at == area.first) else at + n
    cols = area if listed else E._List(1, max(map(len, rows)), 0, src, src, 0)
    missed = []
    for i, r in enumerate(rows):
        E._look(ws, cols, src, at + i)
        missed += E._write(ws, cols, at + i, r, src if listed else None, at)
    grown = 0
    if listed:
        lines, new = {r for r in range(area.first, area.last + n + 1) if not at <= r < at + n}, range(at, at + n)
        grown = T.count_in(wb, ws, (area.c0, area.c1), lines, new)
        missed += T.left_out(wb, ws, (area.c0, area.c1), lines, new)
    edge, short = at_the_edge(wb, ws, at, n)
    missed += [x for x in short if x not in missed]
    where = f"row {at}" if n == 1 else f"rows {at} to {at + n - 1}"
    return "; ".join([f"inserted {n} row(s) on {ws.title}: {where} now"] + ([f"{moved} formula(s) re-pointed"] if moved else [])
                     + ([f"{grown} total(s) that name each line now count them"] if grown else [])
                     + ([f"{edge} range(s) that a total beside them reads now include them"] if edge else []) + said + missed)


class _Cols(R.RowMap):
    """Where each column goes; RowMap counts whatever it is given."""


def _move_cols(text: str, host, title: str, cols: _Cols) -> str:
    from openpyxl.utils import column_index_from_string as N

    def side(ref, c):
        return ("$" if ref.startswith("$") else "") + _letter(min(c, 16384))

    def sub(m):
        if m.group("skip") or m.group("w1") or not R._same(R._sheet_of(m) or host or "", title):
            return m.group(0)
        pre = m.group("sheet") or ""
        if m.group("cols"):
            a, b = m.group("cols").split(":")
            got = cols.span(N(a.replace("$", "").upper()), N(b.replace("$", "").upper()))
            return pre + (f"{side(a, got[0])}:{side(b, got[1])}" if got else R.BROKEN)
        c1 = N(m.group("c1").replace("$", "").upper())
        if m.group("r2"):
            got = cols.span(c1, N(m.group("c2").replace("$", "").upper()))
            return pre + (f"{side(m.group('c1'), got[0])}{m.group('a1')}{m.group('r1')}:"
                          f"{side(m.group('c2'), got[1])}{m.group('a2')}{m.group('r2')}" if got else R.BROKEN)
        got = cols.one(c1)
        return pre + (f"{side(m.group('c1'), got)}{m.group('a1')}{m.group('r1')}" if got else R.BROKEN)
    return R._REFS.sub(sub, text)


def _area(ref: str, cols: _Cols):
    from openpyxl.utils.cell import range_boundaries
    out = []
    for piece in str(ref).replace("$", "").split():
        c0, r0, c1, r1 = range_boundaries(piece)
        got = cols.span(c0, c1) if c0 else (None, None)
        if got:
            a, b = (f"{_letter(c) if c else ''}{r or ''}" for c, r in ((got[0], r0), (got[1], r1)))
            out.append(a if a == b and ":" not in piece else f"{a}:{b}")
    return " ".join(out) or None


def shift_cols(wb, ws, at: int, n: int) -> tuple[int, list[str]]:
    """Insert n empty columns before column `at`, or delete -n columns from it, with everything that points at them."""
    from openpyxl.cell.cell import Cell, MergedCell
    from openpyxl.worksheet.cell_range import MultiCellRange
    cols, title, said = _Cols(at, n), ws.title, []
    names_ = {k for k, d in wb.defined_names.items() if R.BROKEN not in str(d.attr_text)}
    changed = R.each_formula(wb, lambda text, host, _c, _s: _move_cols(text, host, title, cols))
    lost = [k for k in names_ if R.BROKEN in str(wb.defined_names[k].attr_text)]
    if lost:
        said.append(f"the name {', '.join(lost[:5])} pointed at a deleted column and now shows #REF!")
    cells = {}
    for (r, c), cell in sorted(ws._cells.items()):
        to = cols.one(c)
        if to is None:
            continue
        cell.column = to
        cells[(r, to)] = cell
        if getattr(cell, "hyperlink", None) is not None:
            cell.hyperlink.ref = cell.coordinate
        arr = getattr(cell, "value", None)
        if arr is not None and not isinstance(arr, str) and isinstance(getattr(arr, "ref", None), str):
            arr.ref = _area(arr.ref, cols) or arr.ref
    ws._cells = cells
    dims = []
    for d in list(ws.column_dimensions.values()):
        d.reindex()
        for c in range(d.min or 1, (d.max or d.min or 1) + 1) if (d.max or 0) - (d.min or 0) < 200 else ():
            dims.append((c, d))
    ws.column_dimensions.clear()
    for c, d in dims:
        to = cols.one(c)
        if to is not None:
            x = copy.copy(d)
            x.index, x.min, x.max = _letter(to), to, to
            ws.column_dimensions[_letter(to)] = x
    merged = list(ws.merged_cells.ranges)
    ws.merged_cells.ranges.clear()
    for m in merged:
        got = cols.span(m.min_col, m.max_col)
        if got and (got[0] < got[1] or m.min_row < m.max_row):
            m.min_col, m.max_col = got
            ws.merged_cells.ranges.add(m)
            if n > 0:
                for r in range(m.min_row, m.max_row + 1):
                    for c in range(m.min_col, m.max_col + 1):
                        if (r, c) != (m.min_row, m.min_col) and (r, c) not in ws._cells:
                            ws._cells[(r, c)] = MergedCell(ws, row=r, column=c)
            if isinstance(ws._cells.get((m.min_row, m.min_col)), MergedCell):
                ws._cells[(m.min_row, m.min_col)] = Cell(ws, row=m.min_row, column=m.min_col)
        elif got:
            for r in range(m.min_row, m.max_row + 1):
                if isinstance(ws._cells.get((r, got[0])), MergedCell):
                    ws._cells[(r, got[0])] = Cell(ws, row=r, column=got[0])
    R._set_colours(ws, [(new, r) for cf in ws.conditional_formatting for new in [_area(str(cf.sqref), cols)] if new for r in cf.rules])
    keep = []
    for dv in ws.data_validations.dataValidation:
        new = _area(str(dv.sqref), cols)
        if new:
            dv.sqref = MultiCellRange(new)
            keep.append(dv)
    ws.data_validations.dataValidation = keep
    if ws.auto_filter.ref:
        first = _box(ws, ws.auto_filter.ref)[0]
        ws.auto_filter.ref = _area(ws.auto_filter.ref, cols)
        now = _box(ws, ws.auto_filter.ref)[0] if ws.auto_filter.ref else 0
        kept = []
        for f in ws.auto_filter.filterColumn or []:
            to = cols.one(first + f.colId)
            if to is not None and now:
                f.colId = to - now
                kept.append(f)
        ws.auto_filter.filterColumn = kept
        ws.auto_filter.sortState = None
    if ws.print_area:
        parts = [_area(p.rpartition("!")[2], cols) for p in (m.group(0) for m in R._REFS.finditer(str(ws.print_area)))]
        ws.print_area = [p for p in parts if p] or None
    pane = ws.sheet_view.pane
    if pane is not None and pane.state == "frozen" and pane.xSplit and at <= int(pane.xSplit):
        pane.xSplit = max(1, int(pane.xSplit) + (n if n > 0 else -min(-n, int(pane.xSplit) - at + 1)))
        pane.topLeftCell = f"{_letter(int(pane.xSplit) + 1)}{(pane.topLeftCell or 'A1').lstrip('$').lstrip(ascii_uppercase).lstrip('$') or '1'}"
    for tab in list(ws.tables.values()):
        _table_columns(ws, tab, cols, at, n)
    for d in list(ws._charts) + list(ws._images):
        a = getattr(d, "anchor", None)
        if getattr(a, "_from", None) is not None:
            to = (cols.one(a._from.col + 1) or at) - 1
            if getattr(a, "to", None) is not None:
                a.to.col += to - a._from.col
            a._from.col = to
    ws.__dict__.setdefault("mp_moves", []).append(("col", at, n))         # for xl_exact: the same in the person's own file
    return changed, said + R._drop_broken(wb)


def _table_columns(ws, tab, cols: _Cols, at: int, n: int) -> None:
    from openpyxl.worksheet.table import TableColumn
    c0, r0, c1, r1 = _box(ws, tab.ref)
    new = _area(tab.ref, cols)
    if new is None:
        del ws.tables[tab.displayName]
        return
    if n > 0 and c0 < at <= c1:                             # new columns inside it: each has a name of its own
        for k in range(n):
            have, i = {str(c.name).casefold() for c in tab.tableColumns}, 1
            while f"column{i}" in have:
                i += 1
            col = TableColumn(id=max(c.id for c in tab.tableColumns) + 1, name=f"Column{i}")
            tab.tableColumns.insert(at - c0 + k, col)
            if tab.headerRowCount != 0:
                ws.cell(r0, at + k).value = col.name
    elif n < 0:
        tab.tableColumns = [c for i, c in enumerate(tab.tableColumns) if cols.one(c0 + i) is not None]
    tab.ref = new
    if tab.autoFilter is not None and tab.autoFilter.ref:
        tab.autoFilter.ref = _area(tab.autoFilter.ref, cols) or new
        tab.autoFilter.filterColumn = []
        tab.autoFilter.sortState = None


def insert_columns(wb, ws, o: dict) -> str:
    vals = _rows_of(o.get("values"))
    vals = [r[0] if r else None for r in vals] if vals and all(len(r) == 1 for r in vals) and len(vals) > 1 else (vals[0] if vals else [])
    filled = E._values_by_row(ws)
    area = E._find_list(ws, filled, ["x"]) if filled else None
    given = o.get("column") if o.get("column") is not None else o.get("col") or o.get("start")
    after = None if given is not None or area is None else area.c1 + 1
    at = after or column(ws, given, area)
    n = 1 if vals else max(1, int(o.get("count") or 1))
    end = area is not None and at == area.c1 + 1
    busy = any(getattr(ws._cells.get((r, at)), "value", None) is not None for r in filled)
    moved, said = shift_cols(wb, ws, at, n) if not end or busy else (0, [])
    like = at + n if at == 1 or area is not None and at <= area.c0 else at - 1
    for r in sorted({k[0] for k in ws._cells}):
        up = ws._cells.get((r, like))
        for c in range(at, at + n) if up is not None and up.has_style else ():
            if type(ws.cell(r, c)).__name__ != "MergedCell":
                R.copy_style(up, ws.cell(r, c))
                if r != getattr(area, "head", 0) and vals and not isinstance(up.value, (int, float)):
                    ws.cell(r, c).number_format = "General"
    if _letter(like) in ws.column_dimensions and _letter(at) not in ws.column_dimensions:
        ws.column_dimensions[_letter(at)].width = ws.column_dimensions[_letter(like)].width
    head = o.get("header") or o.get("name") or o.get("title")
    top = (area.head or area.first) if area is not None else 1
    if head and not (vals and _plain(vals[0]) == _plain(head)):
        vals = [head, *vals]
        top = area.head or max(1, area.first - 1) if area is not None else 1
    for i, v in enumerate(vals):
        if v is not None:
            c, _ = E.one_cell(ws, f"{_letter(at)}{top + i}")
            E.put(ws, c, v)
    return "; ".join([f"inserted {n} column(s) at {_letter(at)} on {ws.title}" + (f"; {moved} formula(s) re-pointed" if moved else "")] + said)


def delete_columns(wb, ws, o: dict) -> str:
    given = o.get("column") if o.get("column") is not None else o.get("columns") or o.get("col") or o.get("range") or o.get("start")
    first, _, last = str(given or "").strip().partition(":")
    if _letters(first) and _letters(last):
        a, b = sorted((column(ws, first), column(ws, last)))
    else:
        a = column(ws, given)
        b = a + max(1, int(o.get("count") or 1)) - 1
    head = next((c.value for _, c in sorted(ws._cells.items()) if c.column == a and isinstance(c.value, str)), "")
    moved, said = shift_cols(wb, ws, a, -(b - a + 1))
    where = (f'{_letter(a)} ("{show(head)}")' if head else _letter(a)) if a == b else f"{_letter(a)} to {_letter(b)}"
    return "; ".join([f"deleted column {where} on {ws.title}" + (f"; {moved} formula(s) re-pointed" if moved else "")] + said)


# ------------------------------------------------------------------------------------------------ sorting
def sort(wb, ws, o: dict) -> str:
    from openpyxl.formula.translate import Translator
    filled = E._values_by_row(ws)
    area = E._find_list(ws, filled, ["x"]) if filled else None
    if o.get("range"):
        c0, r0, c1, r1 = _box(ws, o["range"])
        r1 = min(r1, ws.max_row)
        if area is not None and r0 == area.head and area.head:
            r0 = area.first                                 # the header stays on top
        while r1 > r0 and E._is_total(ws, r1, E._row_values(ws, r1, range(c0, c1 + 1))):
            r1 -= 1                                         # and the total at the foot
        if area is not None and r0 >= area.first and r1 <= area.last and c0 <= area.c1 and c1 >= area.c0:
            c0, c1 = min(c0, area.c0), max(c1, area.c1)     # a line is moved whole, or its cells no longer belong together
    elif area is not None:
        c0, r0, c1, r1 = area.c0, area.first, area.c1, area.last
    else:
        raise Miss("there is no list to sort: give `range`")
    by = o.get("column") if o.get("column") is not None else o.get("by") or o.get("col") or o.get("name")
    key = column(ws, by, area) if by is not None else c0
    if not c0 <= key <= c1:
        raise Miss(f"column {_letter(key)} is not in the list {_letter(c0)}{r0}:{_letter(c1)}{r1}")
    down = _yes(o["descending"]) if o.get("descending") is not None else str(o.get("order") or "").lower().startswith("desc")
    if any(m.min_row <= r1 and m.max_row >= r0 and m.min_col <= c1 and m.max_col >= c0 for m in ws.merged_cells.ranges):
        raise Miss("the list has merged cells, which cannot be sorted; unmerge them first")
    rows = []
    for r in range(r0, r1 + 1):
        line = {c: ws._cells.get((r, c)) for c in range(c0, c1 + 1)}
        for c in line.values():
            v = getattr(c, "value", None)
            if R._is_formula(v) and any((s is None or R._same(s, ws.title)) and not (a == r and (b in (None, r)))
                                        and not _fixed(v, text) and r0 <= a <= r1 for s, _, a, _, b, text in R.refs(v)):
                raise Miss(f"{ws.title}!{c.coordinate} is worked out from another line of the list ({v[:60]}), so sorting would "
                           "change its result")
        rows.append((r, line))
    kinds: dict = {}

    def rank(item):
        v = getattr(item[1][key], "value", None)
        if R._is_formula(v):
            kinds["f"] = True
        if v is None or v == "":
            return None
        if isinstance(v, bool):
            return 2, str(v)
        if isinstance(v, (int, float)):
            return 0, v
        if isinstance(v, (_dt.datetime, _dt.date)):
            return 0, (v - _dt.datetime(1899, 12, 30)).total_seconds() / 86400 if isinstance(v, _dt.datetime) else (v - _dt.date(1899, 12, 30)).days
        return 1, str(v).casefold()
    ranks = {r: rank((r, line)) for r, line in rows}
    if kinds:
        raise Miss(f"column {_letter(key)} is worked out with formulas, so its order is not known here; sort by a typed column")
    full = sorted((x for x in rows if ranks[x[0]] is not None), key=lambda x: ranks[x[0]], reverse=down)
    order = full + [x for x in rows if ranks[x[0]] is None]
    fills = [copy.copy(ws.cell(r, c0).fill) for r, _ in rows]
    striped = len(rows) > 3 and fills[0] != fills[1] and all(fills[i] == fills[i - 2] for i in range(2, len(fills)))
    was = {(r, c): (cell.value, copy.copy(cell._style), cell.hyperlink, cell.comment) for r, line in rows for c, cell in line.items() if cell is not None}
    for (r, _), (src, _line) in zip(rows, order):
        for c in range(c0, c1 + 1):
            v, style, link, note = was.get((src, c), (None, None, None, None))
            if v is None and style is None and (r, c) not in ws._cells:
                continue
            cell = ws.cell(r, c)
            fill = copy.copy(cell.fill)
            if R._is_formula(v) and src != r:
                v = Translator(v, f"{_letter(c)}{src}").translate_formula(f"{_letter(c)}{r}")
            cell.value = v
            if style is not None:
                cell._style = style
            if striped:
                cell.fill = fill
            cell.hyperlink = None
            if link is not None:
                cell.hyperlink = copy.copy(link)
                cell.hyperlink.ref = cell.coordinate
                if style is not None:
                    cell._style = copy.copy(style)
            cell.comment = None
            if note is not None:
                note = copy.copy(note)
                cell.comment = note
    return f"sorted {ws.title}!{_letter(c0)}{r0}:{_letter(c1)}{r1} by {_letter(key)}, {'from high to low' if down else 'from low to high'}"


def _fixed(formula: str, text: str) -> bool:
    """A reference with $ on its rows reads the same cells wherever the line goes."""
    return any(m.group("a1") or m.group("a2") for m in R._REFS.finditer(text))
