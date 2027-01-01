"""A chart never lies over the figures of its own sheet.

24 December 2026, a test user's budget: both charts were placed at column F, over "Comes with us", "Goes to" and "Note",
and the reply said they "sit beside the tables". free_charts() moves a chart that covers filled cells to the first free
columns on its right, at the same rows, and keeps the charts it moves apart. Only the place of the chart changes in the
file. It is called for the sheets the turn made (xl_origin.py), never for one that stood in a file of the person: `only` holds
their names, and None means every sheet.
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


def _filled(ws) -> set:
    """The cells with something in them, and the empty ones their words run over: a long note under a table was hidden from
    "change the" on by a chart that covered no filled cell at all."""
    out = set()
    for row in ws.iter_rows():
        base = row[0].column - 1
        for c in row:
            v = c.value
            if v in (None, ""):
                continue
            out.add((c.column - 1, c.row - 1))
            if isinstance(v, str) and not v.startswith("=") and not c.alignment.wrap_text and c.alignment.horizontal in (None, "general", "left"):
                left, k = len(v) * 0.95 * (c.font.sz or 11) / 11 * 5.25 - _col_pt(ws, c.column - 1), c.column
                while left > 0 and k < c.column + 40 and (k - base >= len(row) or row[k - base].value in (None, "")):
                    out.add((k, c.row - 1))
                    left -= _col_pt(ws, k)
                    k += 1
    return out


def _covers(box, filled) -> bool:
    c0, r0, c1, r1 = box
    return any(c0 <= c <= c1 and r0 <= r <= r1 for c, r in filled)


def _apart(a, b) -> bool:
    return a[2] < b[0] or b[2] < a[0] or a[3] < b[1] or b[3] < a[1]


def moves(path, only=None) -> dict:
    """{drawing part: [((col, row) it starts at, new col, new row)]} of the charts that cover filled cells."""
    from openpyxl import load_workbook
    from meshpool_harness.xl_values import _sheet_parts
    out: dict = {}
    wb = load_workbook(path)
    with zipfile.ZipFile(path) as z:
        parts, names = _sheet_parts(z), set(z.namelist())
        for ws in wb.worksheets:
            if only is not None and ws.title not in only:
                continue
            charts = [(ch, _box(ch, ws)) for ch in ws._charts]
            if not charts or ws._images or any(b is None for _, b in charts):
                continue
            filled = _filled(ws)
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
                under = max((r for c, r in filled if b[0] <= c <= b[2] and b[1] <= r <= b[3]), default=-1)
                if under >= 0 and under - b[1] <= 3 and not any(r > under for _, r in filled):    # only the last lines of the sheet
                    col, row = b[0], under + 2                                                      # are in its way: just below them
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


def free_charts(path, only=None) -> int:
    """Moves the charts that cover filled cells; returns how many. 0, and the file untouched, when none does."""
    import io
    path = Path(path)
    if path.suffix.lower() != ".xlsx" or not zipfile.is_zipfile(path) or path.stat().st_size > 20_000_000:
        return 0
    with zipfile.ZipFile(path) as z:
        if not any(n.startswith("xl/charts/chart") for n in z.namelist()):
            return 0
    todo = moves(path, only)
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


def _page_wide(xml: str, landscape: bool) -> str:
    """The sheet's part with "fit to one page wide" in it; as it was when the sheet has a page set-up somebody chose."""
    setup = re.search(r"<pageSetup\b[^>]*/>", xml)
    if setup and "<colBreaks" not in xml and 'fitToWidth="1"' in setup.group(0) and 'scale="100"' in setup.group(0):
        # what LibreOffice writes for every sheet: full size, no fit, no break. Nobody chose it; the paper size stays
        plain = re.sub(r'(<pageSetUpPr\b[^>]*?)\s*fitToPage="(?:false|0)"', r"\1", xml)
        if "fitToPage=" not in plain:
            paper = re.search(r'\bpaperSize="\d+"', setup.group(0))
            xml = _page_wide(plain.replace(setup.group(0), "", 1), landscape or 'orientation="landscape"' in setup.group(0))
            return xml.replace("<pageSetup ", f"<pageSetup {paper.group(0)} ", 1) if paper else xml
    if setup or re.search(r"fitToPage=", xml) or not re.search(r"<pageMargins\b[^>]*/>", xml):
        return xml
    fit = '<pageSetUpPr fitToPage="1"/>'
    if re.search(r"<pageSetUpPr\b[^>]*/>", xml):
        xml = re.sub(r"<pageSetUpPr\b([^>]*)/>", r'<pageSetUpPr\1 fitToPage="1"/>', xml, count=1)
    elif re.search(r"<sheetPr\b[^>]*/>", xml):
        xml = re.sub(r"<sheetPr\b([^>]*)/>", rf"<sheetPr\1>{fit}</sheetPr>", xml, count=1)
    elif "</sheetPr>" in xml:
        xml = xml.replace("</sheetPr>", fit + "</sheetPr>", 1)
    else:
        xml = re.sub(r"(<worksheet\b[^>]*>)", rf"\1<sheetPr>{fit}</sheetPr>", xml, count=1)
    page = f'<pageSetup orientation="{"landscape" if landscape else "portrait"}" fitToWidth="1" fitToHeight="0"/>'
    options = re.search(r"<pageMargins\b[^>]*/>", xml)
    return xml[:options.end()] + page + xml[options.end():]


def _cut_words(ws) -> dict:
    """{column from 1: the width it needs} where a cell's words are cut by the filled cell beside it ("Total budget (£")."""
    out: dict = {}
    if ws.max_row * ws.max_column > 200_000:
        return out
    merged = {(r, c) for m in ws.merged_cells.ranges for r in range(m.min_row, m.max_row + 1) for c in range(m.min_col, m.max_col + 1)}
    was = _widths(ws)
    for row in ws.iter_rows():
        for a, b in zip(row, row[1:]):
            v = a.value
            if not isinstance(v, str) or v.startswith("=") or b.value in (None, "") or (a.row, a.column) in merged:
                continue
            if a.alignment.wrap_text or a.alignment.shrink_to_fit or a.alignment.textRotation:
                continue
            need = len(v) * (1.12 if a.font.b else 1.0) * (a.font.sz or 11) / 11 + 1.8
            have = was.get(a.column - 1, _DEFAULT_W)
            if have and have < need <= 48:
                out[a.column] = max(out.get(a.column, 0), round(need, 1))
    return out


def _wider(xml: str, need: dict) -> str:
    """The sheet's part with those columns as wide as their words; a run of columns with one width is left as it is."""
    def one(m):
        tag = m.group(0)
        lo, hi = re.search(r'\bmin="(\d+)"', tag), re.search(r'\bmax="(\d+)"', tag)
        w = need.get(int(lo.group(1))) if lo and hi and lo.group(1) == hi.group(1) else None
        return re.sub(r'\bwidth="[^"]*"', f'width="{w}"', tag, count=1) if w else tag
    return re.sub(r"<col\b[^>]*/>", one, xml)


def _one_typeface(xml: str, keep=()) -> str:
    """The styles part with the workbook's own typeface and size in each font that names none. A script's Font(bold=True) names
    neither, and the headings came out in another typeface than the figures under them (26 Dec 2026). keep: the numbers of the fonts that
    stay as they are, as a sheet of the person uses them."""
    fonts = re.search(r"<fonts\b[^>]*>.*?</fonts>", xml, re.S)
    every = re.findall(r"<font>.*?</font>|<font\s*/>", fonts.group(0), re.S) if fonts else []
    base = {tag: re.search(rf"<{tag}\b[^>]*/>", every[0]) for tag in ("name", "sz")} if every else {}
    if not all(base.values()) or not every:
        return xml

    at = iter(range(len(every)))

    def whole(m):
        if next(at) in keep:
            return m.group(0)
        own = "" if m.group(0).endswith("/>") else m.group(0)[6:-7]
        return "<font>" + own + "".join(base[tag].group(0) for tag in ("sz", "name") if not re.search(rf"<{tag}\b", own)) + "</font>"
    return xml[:fonts.start()] + re.sub(r"<font>.*?</font>|<font\s*/>", whole, fonts.group(0), flags=re.S) + xml[fonts.end():]


def print_one_page_wide(path, only=None, bare=frozenset()) -> int:
    """Every sheet of a workbook the turn made prints one page wide, lying down when it is wider than a standing page: a
    budget came out over two pages with its totals cut (24 December 2026). A sheet with a page set-up keeps it. A
    column whose words are cut by the cell beside them gets the width they need, and a font with no typeface the one of
    the workbook. only: the sheets the turn made, when others stand beside them, and bare: see xl_origin.keep_fonts. Returns how many
    parts changed."""
    import io

    import openpyxl

    from meshpool_harness import xl_origin
    path = Path(path)
    if path.suffix.lower() != ".xlsx" or not zipfile.is_zipfile(path) or path.stat().st_size > 20_000_000 or only is not None and not only:
        return 0
    wb = openpyxl.load_workbook(path)
    wide, cut = {}, {}
    for ws in wb.worksheets:
        if only is not None and ws.title not in only:
            continue
        right = max([ws.max_column] + [b[2] + 1 for b in (_box(c, ws) for c in ws._charts) if b])
        wide[ws.title] = sum(_col_pt(ws, c) for c in range(min(right, 200))) > 500
        cut[ws.title] = _cut_words(ws)
    with zipfile.ZipFile(path) as z:
        book, rels = z.read("xl/workbook.xml").decode("utf-8"), z.read("xl/_rels/workbook.xml.rels").decode("utf-8")
        parts = {}
        for rel in re.findall(r"<Relationship\b[^>]*>", rels):
            i, t = re.search(r'\bId="([^"]+)"', rel), re.search(r'\bTarget="([^"]+)"', rel)
            if i and t:
                parts[i.group(1)] = t.group(1).lstrip("/") if t.group(1).startswith("/") else "xl/" + t.group(1)
        from html import unescape
        todo = {}
        for tag in re.findall(r"<sheet\b[^>]*>", book):
            name, rid = re.search(r'\bname="([^"]*)"', tag), re.search(r'\br:id="([^"]+)"', tag)
            if name and rid and parts.get(rid.group(1)) in z.namelist() and unescape(name.group(1)) in wide:
                todo[parts[rid.group(1)]] = unescape(name.group(1))
        new = {}
        for part, title in todo.items():
            was = z.read(part).decode("utf-8")
            now = _wider(_page_wide(was, wide[title]), cut[title])
            if now != was:
                new[part] = now
        if "xl/styles.xml" in z.namelist():
            was = z.read("xl/styles.xml").decode("utf-8")
            if (now := _one_typeface(was, () if only is None else xl_origin.keep_fonts(z, only, bare))) != was:
                new["xl/styles.xml"] = now
        if not new:
            return 0
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as out:
            for it in z.infolist():
                out.writestr(it, new[it.filename].encode("utf-8") if it.filename in new else z.read(it.filename))
    from meshpool_harness import fsio
    fsio.atomic_write_bytes(path, buf.getvalue())
    return len(new)
