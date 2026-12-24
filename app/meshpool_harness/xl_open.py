"""Workbooks opened to read their rows (openpyxl, read only), with each sheet's real size.

A sheet says its own size (<dimension ref="A1:C151"/>), and openpyxl reads no further. Exports of some systems (Apache
POI's streaming writer) say "A1" whatever they hold, so a list of 150 clients was read and shown as one row, without a
word (hunt X2)."""
from __future__ import annotations

import re

_CELL = re.compile(rb'<(?:\w+:)?c\b[^<>]*?\br="([A-Z]{1,3})(\d+)"')


def _size(ws) -> tuple[int, int] | None:
    """(last row, last column) from the cells themselves, read as plain bytes and never kept; None when the cells carry
    no addresses."""
    from openpyxl.utils import column_index_from_string
    cols: set = set()
    last, rest = 0, b""
    with ws._get_source() as src:
        while block := src.read(1 << 20):
            text = rest + block
            cut = text.rfind(b"<")
            text, rest = text[:cut], text[cut:]
            found = _CELL.findall(text)
            if found:
                cols.update(c for c, _ in found)
                last = max(last, int(found[-1][1]))
    return (last, max(column_index_from_string(c.decode()) for c in cols)) if cols else None


def real_sizes(wb, *same) -> None:
    """Each sheet's size from its cells, never the stored one; `same`: the same workbook opened another way."""
    for i, ws in enumerate(wb.worksheets):
        size = _size(ws)
        for w in (ws, *(o.worksheets[i] for o in same)):
            w.reset_dimensions()
            if size:
                w._max_row, w._max_column = size


def open_rows(path, data_only: bool = False, sized: bool = True):
    """openpyxl.load_workbook(read_only=True) that never trusts the stored size. sized: max_row and max_column are the
    real ones (else None, for a caller that only goes through the rows)."""
    import openpyxl
    wb = openpyxl.load_workbook(str(path), read_only=True, data_only=data_only)
    if sized:
        real_sizes(wb)
    else:
        for ws in wb.worksheets:
            ws.reset_dimensions()
    return wb


def same_sizes(wb, like) -> None:
    """The sizes of `like`, the same workbook opened with values, for the one opened with formulas."""
    for ws, other in zip(wb.worksheets, like.worksheets):
        ws._max_row, ws._max_column = other.max_row, other.max_column
