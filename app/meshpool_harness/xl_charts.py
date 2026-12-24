"""A chart never lies over the figures of its own sheet.

24 December 2026, a test user's budget: both charts were placed at column F, over "Comes with us", "Goes to" and "Note",
and the reply said they "sit beside the tables". free_charts() moves a chart that covers filled cells to the first free
columns on its right, at the same rows, and keeps the charts it moves apart. Only the place of the chart changes in the
file. It is called for a workbook the turn made, never for one the person had before.
"""
from __future__ import annotations

import re
import zipfile
from pathlib import Path

EMU_PT = 12700
_DEFAULT_W, _DEFAULT_H = 8.43, 15.0


def _box(ch, ws):
    """(first col, first row, last col, last row), from 0, of a chart as it is drawn; None when it is not anchored to cells."""
    a = ch.anchor
    fr = getattr(a, "_from", None)
    if fr is None:
        return None
    to = getattr(a, "to", None)
    if to is not None:
        return fr.col, fr.row, to.col - (not to.colOff), to.row - (not to.rowOff)
    w, h = a.ext.width / EMU_PT + fr.colOff / EMU_PT, a.ext.height / EMU_PT + fr.rowOff / EMU_PT
    c, r = fr.col, fr.row
    while w > _col_pt(ws, c) and c < 16000:
        w -= _col_pt(ws, c)
        c += 1
    while h > _row_pt(ws, r) and r < 1000000:
        h -= _row_pt(ws, r)
        r += 1
    return fr.col, fr.row, c, r


def _widths(ws) -> dict:
    """{column from 0: width}: openpyxl keeps one entry for a run of columns of the same width."""
    out = {}
    for d in ws.column_dimensions.values():
        if d.min and d.max and d.max - d.min < 400:
            for c in range(d.min, d.max + 1):
                out[c - 1] = 0 if d.hidden else (d.width or _DEFAULT_W)
    return out


def _col_pt(ws, c: int) -> float:
    w = ws.__dict__.setdefault("_mp_widths", _widths(ws)).get(c)
    return (_DEFAULT_W if w is None else w) * 5.25 + 3.75


def _row_pt(ws, r: int) -> float:
    d = ws.row_dimensions.get(r + 1)
    return _DEFAULT_H if d is None or d.height is None else d.height


def _covers(box, filled) -> bool:
    c0, r0, c1, r1 = box
    return any(c0 <= c <= c1 and r0 <= r <= r1 for c, r in filled)


def _apart(a, b) -> bool:
    return a[2] < b[0] or b[2] < a[0] or a[3] < b[1] or b[3] < a[1]


def moves(path) -> dict:
    """{drawing part: [((col, row) it starts at, new col, new row)]} of the charts that cover filled cells."""
    from openpyxl import load_workbook
    from meshpool_harness.xl_values import _sheet_parts
    out: dict = {}
    wb = load_workbook(path)
    with zipfile.ZipFile(path) as z:
        parts, names = _sheet_parts(z), set(z.namelist())
        for ws in wb.worksheets:
            charts = [(ch, _box(ch, ws)) for ch in ws._charts]
            if not charts or ws._images or any(b is None for _, b in charts):
                continue
            filled = {(c.column - 1, c.row - 1) for row in ws.iter_rows() for c in row if c.value not in (None, "")}
            if not any(_covers(b, filled) for _, b in charts):
                continue
            part = parts.get(ws.title, "")
            rels = f"{Path(part).parent.as_posix()}/_rels/{Path(part).name}.rels"
            m = re.search(r'Target="([^"]*drawings/drawing\d+\.xml)"', z.read(rels).decode("utf-8")) if rels in names else None
            if not m:
                continue
            drawing = "xl/drawings/" + m.group(1).rsplit("/", 1)[-1]
            placed = [b for _, b in charts if not _covers(b, filled)]
            todo = []
            for _ch, b in charts:
                if not _covers(b, filled):
                    continue
                w, h = b[2] - b[0], b[3] - b[1]
                col = max((c for c, r in filled if b[1] <= r <= b[3]), default=-1) + 2     # one free column between
                row, box = b[1], None
                for _ in range(200):
                    box = (col, row, col + w, row + h)
                    hit = next((p for p in placed if not _apart(box, p)), None)
                    if hit is None and not _covers(box, filled):
                        break
                    if hit is not None:
                        row = hit[3] + 2
                    else:
                        col += 1
                placed.append(box)
                todo.append(((b[0], b[1]), col, row))
            out[drawing] = todo
    return out


_ANCHOR = re.compile(r"<((?:\w+:)?)(oneCellAnchor|twoCellAnchor)\b.*?</\1\2>", re.S)


def _moved(xml: str, todo: list) -> str:
    left = list(todo)

    def one(m):
        block = m.group(0)
        at = re.search(r"<(?:\w+:)?from>.*?<(?:\w+:)?col>(\d+)<.*?<(?:\w+:)?row>(\d+)<", block, re.S)
        t = next((x for x in left if at and x[0] == (int(at.group(1)), int(at.group(2)))), None)
        if t is None:
            return block
        left.remove(t)
        dc, dr = t[1] - t[0][0], t[2] - t[0][1]
        return re.sub(r"(<(?:\w+:)?(col|row)>)(\d+)(<)",
                      lambda x: x.group(1) + str(int(x.group(3)) + (dc if x.group(2) == "col" else dr)) + x.group(4), block)
    return _ANCHOR.sub(one, xml)


def free_charts(path) -> int:
    """Moves the charts that cover filled cells; returns how many. 0, and the file untouched, when none does."""
    import io
    path = Path(path)
    if path.suffix.lower() != ".xlsx" or not zipfile.is_zipfile(path) or path.stat().st_size > 20_000_000:
        return 0
    with zipfile.ZipFile(path) as z:
        if not any(n.startswith("xl/charts/chart") for n in z.namelist()):
            return 0
    todo = moves(path)
    if not todo:
        return 0
    from meshpool_harness import fsio
    buf = io.BytesIO()
    with zipfile.ZipFile(path) as z, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as out:
        for it in z.infolist():
            data = z.read(it.filename)
            if it.filename in todo:
                data = _moved(data.decode("utf-8"), todo[it.filename]).encode("utf-8")
            out.writestr(it, data)
    fsio.atomic_write_bytes(path, buf.getvalue())
    return sum(len(v) for v in todo.values())
