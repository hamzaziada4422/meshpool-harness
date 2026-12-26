"""New figures for a chart on a slide. The chart keeps its look; a figure goes into the cell of the chart's own workbook it
comes from, and everything else in that workbook (formulas, other sheets, notes beside the table) stays as it was."""
from __future__ import annotations

import io
import tempfile
from pathlib import Path

import openpyxl
from lxml import etree
from openpyxl.utils import get_column_letter, range_boundaries
from pptx.chart.data import CategoryChartData
from pptx.chart.xmlwriter import SeriesXmlRewriterFactory
from pptx.oxml.ns import qn

from meshpool_harness import xl_refs as R
from meshpool_harness.core.swallowed import swallowed


def _ref(el, kind: str):
    """(the c:f, its cache) under c:tx, c:cat or c:val of a series, or None."""
    at = el.find(qn(f"c:{kind}"))
    f = None if at is None else next(at.iter(qn("c:f")), None)
    cache = None if f is None else next((c for c in f.getparent() if c.tag in (qn("c:strCache"), qn("c:numCache"))), None)
    return None if cache is None else (f, cache)


def _cells(f: str) -> tuple[str, list]:
    """The sheet and the (row, column) of each cell of "Sheet1!$B$2:$B$4", in order."""
    sheet, _, area = f.strip().rpartition("!")
    c1, r1, c2, r2 = range_boundaries(area)
    if not sheet or None in (c1, r1, c2, r2):
        raise ValueError(f)
    name = sheet[1:-1].replace("''", "'") if sheet.startswith("'") else sheet
    return name, [(r, c) for r in range(r1, r2 + 1) for c in range(c1, c2 + 1)]


def _points(cache) -> dict:
    return {int(p.get("idx")): p.findtext(qn("c:v")) or "" for p in cache.findall(qn("c:pt"))}


def _same(was: str | None, now) -> bool:
    if was is None or now is None:
        return was is None and now is None
    try:
        return float(was) == float(now)
    except (TypeError, ValueError):
        return str(was) == str(now)


def _set(cache, k: int, v) -> None:
    pt = next((p for p in cache.findall(qn("c:pt")) if p.get("idx") == str(k)), None)
    if v is None:
        if pt is not None:
            cache.remove(pt)
        return
    if pt is None:
        pt = etree.Element(qn("c:pt"), {"idx": str(k)})
        etree.SubElement(pt, qn("c:v"))
        later = next((p for p in cache.findall(qn("c:pt")) if int(p.get("idx")) > k), cache.find(qn("c:extLst")))
        cache.append(pt) if later is None else later.addprevious(pt)
    pt.find(qn("c:v")).text = str(v)


def _table(cs, cats: list, series: dict) -> list | None:
    """[(sheet, row, column, new value)] once the chart shows the new figures, when it has the same table as before with
    other figures or words in it; None when lines or columns come or go."""
    sers = sorted(cs.iter(qn("c:ser")), key=lambda s: int(s.find(qn("c:order")).get("val")))
    if len(sers) != len(series):
        return None
    todo, out = [], []
    for ser, (name, values) in zip(sers, series.items()):
        for kind, new in (("tx", [name]), ("cat", cats), ("val", values)):
            got = _ref(ser, kind)
            if got is None:
                return None
            sheet, cells = _cells(got[0].text or "")
            was = _points(got[1])
            if len(cells) != len(new) or (kind == "cat" and got[1].tag == qn("c:numCache") and not all(
                    _same(was.get(k), v) for k, v in enumerate(new))):
                return None
            todo += [(got[1], k, v, sheet, cells[k]) for k, v in enumerate(new) if not _same(was.get(k), v)]
    for cache, k, v, sheet, cell in todo:
        _set(cache, k, v)
        if (sheet, *cell, v) not in out:
            out.append((sheet, *cell, v))
    return out


def _shown(cs) -> dict:
    """{(sheet, row, column): what the chart shows for that cell}."""
    out = {}
    for ser in cs.iter(qn("c:ser")):
        for x in (_ref(ser, k) for k in ("tx", "cat", "val")):
            try:
                sheet, cells = _cells(x[0].text or "") if x else ("", [])
            except ValueError:
                continue
            out.update({(sheet, *cells[k]): v for k, v in _points(x[1]).items() if k < len(cells)} if x else {})
    return out


def _corner(cs, book) -> tuple[str, int, int, int, int] | None:
    """Where the chart's table stands when it is written in columns: (sheet, row of the names, column of the categories, how
    many categories, how many series)."""
    sers = sorted(cs.iter(qn("c:ser")), key=lambda s: int(s.find(qn("c:order")).get("val")))
    at = [[_ref(s, k) for k in ("tx", "cat", "val")] for s in sers]
    if not at or any(x is None for row in at for x in row):
        return None
    got = [[_cells(x[0].text or "") for x in row] for row in at]
    sheet, cats = got[0][1]
    top, col = cats[0][0] - 1, cats[0][1]
    for k, (tx, cat, val) in enumerate(got, 1):
        down = [(top + 1 + i, col + k) for i in range(len(cats))]
        if {tx[0], cat[0], val[0]} != {sheet} or cat[1] != cats or tx[1] != [(top, col + k)] or val[1] != down:
            return None
    if (book is not None and sheet not in book.sheetnames) or [c for _r, c in cats] != [col] * len(cats):
        return None
    return sheet, top, col, len(cats), len(sers)


def _place(cs, book, n_cats: int, n_ser: int) -> tuple[str, int, int, list]:
    """Where a table of another size goes: over the old one when the cells it needs are free, else on a sheet of its own.
    Also the cells of the old table it no longer fills."""
    try:
        old = _corner(cs, book)
    except ValueError:
        old = None
    if old:
        sheet, top, col, cats, sers = old
        ws = book[sheet]
        mine = {(top + r, col + c) for r in range(cats + 1) for c in range(sers + 1)}
        need = {(top + r, col + c) for r in range(n_cats + 1) for c in range(n_ser + 1)}
        if all(ws.cell(r, c).value is None for r, c in need - mine):
            return sheet, top, col, sorted(mine - need)
    name, k = "Chart data", 2
    while name in book.sheetnames:
        name, k = f"Chart data {k}", k + 1
    book.create_sheet(name)
    return name, 1, 1, []


def _write(blob: bytes, book, cells: list) -> bytes:
    """The workbook with these cells set, all other parts of it as they were."""
    from meshpool_harness import xl_exact as XX
    with tempfile.TemporaryDirectory() as d:
        src, out = Path(d) / "a.xlsx", Path(d) / "b.xlsx"
        src.write_bytes(blob)
        try:
            exact = XX.Exact(src, book)
        except XX.Unkept:
            exact = None
        for sheet, r, c, v in cells:
            book[sheet].cell(r, c).value = v
        if exact:
            exact.let_go()
        whole = io.BytesIO()
        book.save(whole)
        try:
            if exact:
                exact.save(out, whole.getvalue())
                return out.read_bytes()
        except XX.Unkept:
            pass
        return whole.getvalue()


def _linked(chart) -> str:
    """The name of the workbook on disk a chart is linked to, "" when its workbook is inside the deck."""
    ext = chart._chartSpace.find(qn("c:externalData"))
    rel = None if ext is None else chart.part.rels.get(ext.get(qn("r:id")))
    return Path(rel.target_ref.replace("%20", " ").replace("\\", "/")).name if rel is not None and rel.is_external else ""


def put(chart, cats: list, series: dict, fmt: str) -> str:
    """Give a chart with categories its new figures. Returns what a person has to know besides, or ""."""
    cs, linked = chart._chartSpace, _linked(chart)
    part = None if linked else chart.part.chart_workbook.xlsx_part
    note = f"; it is linked to {linked}, which still has its own figures" if linked else ""
    book, had = None, part is not None
    if had:
        try:                                                   # before anything changes: an .xlsb or a broken one cannot be read
            book = openpyxl.load_workbook(io.BytesIO(part.blob), rich_text=True)
        except Exception as e:  # noqa: BLE001
            swallowed(e, "deck_chart.put")
            note = "; its own workbook could not be read and still has the old figures"
    try:
        cells = _table(cs, cats, series)
    except ValueError:                                         # a named range, or no area this can read
        cells = None
    if cells is not None:
        if book is not None and cells:
            if all(s in book.sheetnames for s, *_ in cells):
                part._blob = _write(part.blob, book, cells)
        return note
    data = CategoryChartData(number_format=fmt)
    data.categories = cats
    for name, values in series.items():
        data.add_series(name, values)
    if not had and not linked:
        chart.replace_data(data)
        return note
    if book is not None:
        sheet, top, col, gone = _place(cs, book, len(cats), len(series))
    else:                                                      # linked or unread: the areas grow in a workbook that stays
        try:
            old = _corner(cs, None)
        except ValueError:
            pass
        sheet, top, col, gone = (*old[:3], []) if old else ("", 1, 1, [])
    q = next((x for x in (e.text.rpartition("!")[0] for e in cs.iter(qn("c:f")) if e.text) if x.strip("'").replace("''", "'") == sheet),
             R.quoted(sheet))                                  # the sheet as the chart writes it
    shown = _shown(cs)                                         # a formula whose figure did not change stays a formula
    had_sers = len(list(cs.iter(qn("c:ser"))))
    SeriesXmlRewriterFactory(chart.chart_type, data).replace_series_data(cs)
    sers = sorted(cs.iter(qn("c:ser")), key=lambda s: int(s.find(qn("c:order")).get("val")))
    for ser in sers[had_sers:]:                                # a new line is a copy of the last one: not in its color
        for x in [x for at in (ser, *ser.findall(qn("c:marker"))) for x in at if x.tag in (qn("c:spPr"), qn("c:dPt"))]:
            x.getparent().remove(x)
    if not sheet:
        return note
    at = lambda r, c: f"${get_column_letter(c)}${r}"           # noqa: E731
    cells = [(sheet, r, c, None) for r, c in gone] + [(sheet, top + 1 + i, col, v) for i, v in enumerate(cats)]
    for k, (ser, (name, values)) in enumerate(zip(sers, series.items()), 1):
        for kind, area in (("tx", at(top, col + k)), ("cat", f"{at(top + 1, col)}:{at(top + len(cats), col)}"),
                           ("val", f"{at(top + 1, col + k)}:{at(top + len(cats), col + k)}")):
            f = next((x for x in (ser.find(qn(f"c:{kind}")),) if x is not None), ser)
            f = next(f.iter(qn("c:f")), None)
            if f is not None:
                f.text = f"{q}!{area}"
        cells += [(sheet, top, col + k, name)] + [(sheet, top + 1 + i, col + k, v) for i, v in enumerate(values)]
    if book is None:
        return note
    keep = [(s, r, c, v) for s, r, c, v in cells if not _same(
        shown[s, r, c] if (s, r, c) in shown else None if (x := book[s].cell(r, c).value) is None else str(x), v)]
    part._blob = _write(part.blob, book, keep)
    return note
