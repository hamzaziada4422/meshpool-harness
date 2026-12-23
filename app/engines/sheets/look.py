"""How a sheet the engine wrote reads as a page: columns as wide as what they show, long notes and long headers wrapped,
each header over its values, dates without a stray 0:00:00, an Arabic sheet from right to left, bars from zero.

builder.table() asks for a layout as it writes; ``finish(wb)`` runs when a builder workbook is saved, once every value
is there, and settles what depends on the values."""
from __future__ import annotations

import datetime as _dt
import re

from openpyxl.cell.cell import MergedCell
from openpyxl.utils import get_column_letter

LINE_H = 15                                                           # points a line of text takes
NOTE_W = 45                                                           # characters across a column of notes
HEAD_W = 24                                                           # a longer header goes on a second line
_ARABIC = re.compile(r"[\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufeff]")


def swallowed(exc, where):
    try:
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:
        return
    _note(exc, where)


def is_arabic(text) -> bool:
    """The first letter decides, as it does for a paragraph's direction: "Rent (الإيجار)" is English."""
    m = re.search(r"[^\W\d_]", str(text or ""))
    return bool(m and _ARABIC.match(m.group()))


def shown_len(v, fmt: str | None = None) -> int:
    """About how many characters a typed value takes in its cell; 0 for a formula, whose result is not known here."""
    if v is None or v == "":
        return 0
    if isinstance(v, bool):
        return 5
    if isinstance(v, (_dt.datetime, _dt.date)):
        f = str(fmt or "yyyy-mm-dd")
        return len(f) if re.search(r"[dmy]", f) and len(f) < 24 else 10
    if isinstance(v, (int, float)):
        f = str(fmt or "General")
        if f == "General":
            return len(f"{v:.10g}")
        sec = f.split(";")[0]
        dec = len(re.search(r"\.([0#?]+)", sec).group(1)) if re.search(r"\.([0#?]+)", sec) else 0
        body = f"{abs(v) * (100 if '%' in sec else 1):,.{dec}f}"
        words = re.sub(r"\\(.)", r"\1", "".join(re.findall(r'"([^"]*)"', sec)))
        return len(body if "," in sec else body.replace(",", "")) + len(words) + len(re.findall(r"[$€£%]", re.sub(r'"[^"]*"', "", sec))) + 2 * (v < 0)
    s = str(v)
    return 0 if s.startswith("=") else max((len(x) for x in s.split("\n")), default=0)


def _lines(text, width: float) -> int:
    """Lines a text takes in a column this wide: words do not break."""
    n = 0
    for part in str(text).split("\n"):
        n, room = n + 1, max(1.0, width * 1.05 - 1)
        left = room
        for w in part.split():
            if len(w) > left and left < room:
                n, left = n + 1, room
            left -= len(w) + 1
    return n


def _aligned(cell, **new) -> None:
    from copy import copy
    al = copy(cell.alignment)
    for k, v in new.items():
        setattr(al, k, v)
    cell.alignment = al


def _taller(ws, row: int, lines: int) -> None:
    if lines > 1:
        dim = ws.row_dimensions[row]
        dim.height = max(dim.height or 0, min(409, LINE_H * lines))


# ------------------------------------------------------------------------------------------------ one table
def date_format(values) -> str | None:
    """The format of a column of dates nobody gave one for; None when it holds no dates."""
    days = [v for v in values if isinstance(v, _dt.datetime)]
    if not days:
        return "yyyy-mm-dd" if any(isinstance(v, _dt.date) for v in values) else None
    return "yyyy-mm-dd hh:mm" if any(v.hour or v.minute or v.second for v in days) else "yyyy-mm-dd"


def lay_out(ws, row: int, columns: list, data: list, summed=()) -> None:
    """Widths and wrapping of a table just written: header in `row`, `data` under it, summed: labels with a total."""
    tops, prev, tall = set(), "", 1
    rtl = sum(map(is_arabic, columns)) * 2 > len(columns)
    for i, lab in enumerate(columns, 1):
        L, col = get_column_letter(i), [r[i - 1] for r in data if i - 1 < len(r)]
        fmt = next((ws.cell(row + k, i).number_format for k in range(1, min(len(data), 1) + 1)), None)
        numbers = [v for v in col if isinstance(v, (int, float)) and not isinstance(v, bool)]
        need = max((shown_len(v, fmt) for v in col[:2000]), default=0)
        if lab in summed and numbers:
            need = max(need, shown_len(sum(numbers), fmt))
        if any(isinstance(v, str) and v.startswith("=") for v in col[:200]):
            need = max(need, 12)
        kinds = [k for k in (_kind(ws.parent, ws, v) for v in col[:50]) if k]
        kind = max(("number", "text"), key=kinds.count) if kinds else ""
        # words right after a column of figures would touch them (5Yes): they start a little further in
        gap = 1 if kind == "text" and prev == "number" and not rtl else 0
        prev = kind or prev
        if gap:
            for k in range(row, row + len(data) + 1):
                _aligned(ws.cell(k, i), horizontal="left", indent=1)
            need += 2
        head = len(str(lab)) + 4 + 2 * gap                                     # room for the filter's arrow
        wide = max(10, need + 2)
        if wide > NOTE_W + 2:
            wide = NOTE_W
        if head > wide:
            wide = max(wide, min(head, HEAD_W), max((len(w) + 4 for w in str(lab).split()), default=0))
        ws.column_dimensions[L].width = wide
        lines = _lines(lab, wide - 3)
        if lines > 1:
            _aligned(ws.cell(row, i), wrap_text=True)
            _taller(ws, row, lines)
            tall = max(tall, lines)
        if need + 2 > NOTE_W + 2:
            for k, v in enumerate(col, row + 1):
                if isinstance(v, str) and not v.startswith("=") and (len(v) > wide - 1 or "\n" in v):
                    _aligned(ws.cell(k, i), wrap_text=True, vertical="top")
                    _taller(ws, k, _lines(v, wide))
                    tops.add(k)
    for i in range(1, len(columns) + 1) if tall > 1 else ():
        _aligned(ws.cell(row, i), vertical="center")
    for k in tops:                                                    # the rest of the line starts at the top too
        for i in range(1, len(columns) + 1):
            if not ws.cell(k, i).alignment.wrap_text:
                _aligned(ws.cell(k, i), vertical="top")


def fit_widths(ws) -> dict:
    """{column letter: width} that fits what a plain sheet holds. A title or a note with nothing beside it runs on over
    the empty cells and does not count."""
    out, used = {}, {}
    for (r, c), cell in ws._cells.items():
        v = getattr(cell, "value", None)
        if v is not None and v != "" and not isinstance(cell, MergedCell):
            used.setdefault(r, {})[c] = cell
    for r, cells in used.items():
        for c, cell in cells.items():
            alone = isinstance(cell.value, str) and c == max(cells) and (len(cells) == 1 or len(cell.value) > NOTE_W)
            if alone and len(cell.value) > 12:
                continue
            n = shown_len(cell.value, cell.number_format) or 10
            out[c] = max(out.get(c, 8.43), min(NOTE_W, n + 2))
    return {get_column_letter(c): float(w) for c, w in out.items()}


# ------------------------------------------------------------------------------------------------ the whole book
def headers_at(ws) -> dict:
    """{(row, column): the alignment header() gave it}: the headers builder.header() wrote on this sheet."""
    return ws.__dict__.setdefault("_mp_headers", {})


def finish(wb) -> None:
    """Called once, when a builder workbook is saved. Each part stands alone: one that fails never costs the save."""
    for part in (_dates, _direction, _headers, _bars):
        try:
            part(wb)
        except Exception as e:  # noqa: BLE001 - looks never fail a save
            swallowed(e, f"engines.sheets.look.{part.__name__}")


def _dates(wb) -> None:
    for ws in wb.worksheets:
        for c in ws._cells.values():
            v = getattr(c, "value", None)
            if isinstance(v, _dt.datetime) and c.number_format == "yyyy-mm-dd h:mm:ss" and not (v.hour or v.minute or v.second):
                c.number_format = "yyyy-mm-dd"


def _direction(wb) -> None:
    """An Arabic sheet reads from the right; a sheet with no words of its own goes with the workbook."""
    counts = {}
    for ws in wb.worksheets:
        ar = en = 0
        for n, c in enumerate(ws._cells.values()):
            if n > 5000:
                break
            v = getattr(c, "value", None)
            if isinstance(v, str) and not v.startswith("=") and re.search(r"[^\W\d_]", v):
                if is_arabic(v):
                    ar += 1
                else:
                    en += 1
        counts[ws.title] = (ar, en)
    book = getattr(wb, "_mp_arabic", None)
    if book is None:
        book = sum(a for a, _ in counts.values()) > sum(e for _, e in counts.values())
    for ws in wb.worksheets:
        ar, en = counts[ws.title]
        if ws.sheet_view.rightToLeft is None and (ar > en or (book and (ar or not en or getattr(wb, "_mp_arabic", None)))):
            ws.sheet_view.rightToLeft = True
        if ws.sheet_view.rightToLeft:                                 # said on the cell: a program that guesses puts
            for n, c in enumerate(ws._cells.values()):                # the full stop and a word like OK in the wrong place
                if n > 20000:
                    break
                if is_arabic(getattr(c, "value", None)) and not c.alignment.readingOrder:
                    _aligned(c, readingOrder=2)


_FIGURE = re.compile(r"=\+?\(?(?:COUNT|SUM|AVERAGE|MAX|MIN|MEDIAN|ROUND|ABS|INT)[A-Z]*\(", re.I)


def _kind(wb, ws, v, depth: int = 0, fmt: str = "General") -> str:
    """"number" (dates too), "text" or "" for what a cell shows."""
    if v is None or v == "" or isinstance(v, bool):
        return ""
    if isinstance(v, (int, float, _dt.date, _dt.time, _dt.timedelta)):
        return "number"
    v = getattr(v, "text", v)
    if not isinstance(v, str):
        return ""
    if not v.startswith("="):
        return "text"
    m = re.fullmatch(r"=\+?(?:(?:'((?:[^']|'')+)'|([^\W\d][\w.]*))!)?\$?([A-Z]{1,3})\$?(\d+)", v)
    if m:                                                             # a plain link shows what that cell shows
        name = (m.group(1) or "").replace("''", "'") or m.group(2) or ws.title
        if depth < 4 and name in wb.sheetnames:
            from openpyxl.utils import column_index_from_string as N
            c = wb[name]._cells.get((int(m.group(4)), N(m.group(3))))
            return _kind(wb, wb[name], getattr(c, "value", None), depth + 1, getattr(c, "number_format", None))
        return ""
    if fmt not in ("General", "@", None) or _FIGURE.match(v):
        return "number"
    return "text" if re.search(r'"[^"]*[^\W\d_][^"]*"', v) else "number"


def _step_in(ws, r: int, c: int, rows) -> None:
    """Words in the column right after figures start a little further in, or the two touch: "6.0%Management accounts"."""
    head, empty = ws._cells[(r, c)], 0
    _aligned(head, indent=1)
    for k in range(r + 1, ws.max_row + 1):
        b = ws._cells.get((k, c))
        v = getattr(b, "value", None)
        empty = empty + 1 if v is None else 0
        if k in rows or empty > 3:
            return
        if v is not None and not isinstance(b, MergedCell) and b.alignment.horizontal in (None, "general", "left"):
            if _kind(ws.parent, ws, v, 0, b.number_format) == "text":
                _aligned(b, horizontal="left", indent=max(1, int(b.alignment.indent or 0)))


def _headers(wb) -> None:
    """Each header lines up with the values under it: over figures and dates at the right, over words at the left.
    A header its column cuts is wrapped."""
    for ws in wb.worksheets:
        rtl = bool(ws.sheet_view.rightToLeft)
        spots = headers_at(ws)
        rows = {r for r, _ in spots}
        for (r, c), given in sorted(spots.items()):
            cell = ws._cells.get((r, c))
            if cell is None or cell.value is None or isinstance(cell, MergedCell) or cell.alignment.horizontal != given:
                continue                                              # set by hand after header(): it stays
            under, sides, gap = [], [], 0
            for k in range(r + 1, r + 41):
                b = ws._cells.get((k, c))
                if k in rows:
                    break
                kind = _kind(wb, ws, getattr(b, "value", None), 0, b.number_format) if b is not None else ""
                gap = 0 if kind else gap + 1
                if gap > 3:
                    break
                if kind:
                    under.append(kind)
                    sides.append(b.alignment.horizontal)
            if not under:
                continue
            if len(set(sides)) == 1 and sides[0] in ("left", "right", "center"):
                side = sides[0]                                       # the column has a side of its own
            else:
                numbers = under.count("number") * 2 >= len(under)
                side = "right" if numbers or rtl else "left"
            if side != given:
                _aligned(cell, horizontal=side)
                spots[(r, c)] = side
            beside = ws._cells.get((r, c - 1))
            if side == "left" and not rtl and (r, c - 1) in spots and beside is not None and beside.alignment.horizontal == "right":
                _step_in(ws, r, c, rows)
            if isinstance(cell.value, str) and not cell.value.startswith("=") and not cell.alignment.wrap_text:
                width = ws.column_dimensions[get_column_letter(c)].width or 13
                width -= 2 * int(cell.alignment.indent or 0)
                if len(cell.value) > width and ws._cells.get((r, c + 1)) is not None:
                    _aligned(cell, wrap_text=True)
                    _taller(ws, r, _lines(cell.value, width))


def _bars(wb) -> None:
    """Bars start at zero: a program left to choose drew 2.7, 2.8 and 2.9 from 2.6 up, so the last bar looked three
    times the first. A chart with a loss in it, or with values not known here, keeps the program's own scale."""
    todo = [(ws, ch) for ws in wb.worksheets for ch in ws._charts
            if getattr(ch, "_mp_bars", False) and ch.y_axis.scaling.min is None]
    if not todo:
        return
    from openpyxl.utils.cell import range_boundaries
    cells = {}
    for i, (_ws, ch) in enumerate(todo):
        for s in ch.series:
            sheet, _, ref = str(s.val.numRef.f).rpartition("!")
            sheet = sheet.strip("'").replace("''", "'")
            c0, r0, c1, r1 = range_boundaries(ref.replace("$", ""))
            cells.setdefault(i, []).extend((sheet, r, c) for r in range(r0, r1 + 1) for c in range(c0, c1 + 1))
    values = _worked_out(wb, {x for spots in cells.values() for x in spots})
    for i, (_ws, ch) in enumerate(todo):
        got = [values.get(x) for x in cells.get(i, [])]
        if got and all(isinstance(v, (int, float)) and v >= 0 or v == "" for v in got):
            ch.y_axis.scaling.min = 0


def _worked_out(wb, spots) -> dict:
    """{(sheet, row, column): number, "" when empty}; a formula this app cannot work out is left out."""
    out, forms = {}, []
    for sheet, r, c in spots:
        v = getattr(wb[sheet]._cells.get((r, c)), "value", None)
        v = getattr(v, "text", v)
        if isinstance(v, str) and v.startswith("="):
            forms.append((sheet, r, c))
        else:
            out[(sheet, r, c)] = v if isinstance(v, (int, float)) else ""
    if forms and len(forms) <= 400:
        from meshpool_harness import xl_eval

        def go():
            calc = xl_eval.Calc(wb, None, fresh=True)
            end = max(ws.max_row for ws in wb.worksheets)             # B:B is read down to the last row in use
            for sheet, r, c in forms:
                f = wb[sheet]._cells[(r, c)].value
                if isinstance(f, str):
                    calc.over[(sheet, f"{get_column_letter(c)}{r}")] = re.sub(
                        r"(?<![\w.$:])(\$?[A-Z]{1,3}):(\$?[A-Z]{1,3})(?![\w.(])", rf"\g<1>1:\g<2>{end}", f)
                try:
                    v = calc.cell(sheet, f"{get_column_letter(c)}{r}")
                except Exception:  # noqa: BLE001 - not worked out here: the chart keeps its own scale
                    return
                if isinstance(v, (int, float)):
                    out[(sheet, r, c)] = v
        xl_eval.deep(go)
    return out


