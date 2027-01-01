"""Small edit helpers for an agent changing a deck or a workbook itself, built on the code the engines and the checks
use, so what an agent writes by hand passes the same rules (P5 text fit, P7 grid, native charts and tables, X10
input/formula/link colours, values recalculated by meshpool's LibreOffice):

  fit_text(text, width_in, height_in, ...)   the largest size that fits a box, measured with the font's own metrics
                                             (common.text_width_in / wrap_lines), never below the P5 floor
  grid(path?) / place_on_grid(col, span)     the deck's column grid (validate_pptx._grid, the edges P7 checks) and the
                                             left edge and width of a shape spanning columns of it
  add_chart(pptx, slide, ...)                a native PowerPoint chart (editable data, positive axis ids)
  add_table(pptx, slide, rows, ...)          a native PowerPoint table, its type size fitted to the columns
  write_cells(xlsx, sheet, cells)            values and formulas with the model colours (inputs blue on yellow,
                                             formulas black, links to other sheets green) and number formats
  recalc_and_read(xlsx, refs)                every formula recalculated by engines.sheets.qa.recalc and the computed
                                             values read back (None with the reason when there is no LibreOffice)

Each returns plain data; the office MCP server turns it into a tool reply. Sizes are inches and points."""
from __future__ import annotations

import re
import tempfile
from pathlib import Path

EMU = 914400


def _rules() -> dict:
    from .common import load_rules
    return load_rules()


# ------------------------------------------------------------------------------------------------ text fit (P5)
def fit_text(text: str, width_in: float, height_in: float, font: str = "Calibri", bold: bool = False,
             max_pt: float = 28.0, min_pt: float | None = None, title: bool = False) -> dict:
    """{"size_pt", "lines", "height_in", "fits", "min_pt"}: the largest size in half points from max_pt down that
    fits the box, with the wrap safety and line height P5 checks with. min_pt defaults to P5's floor (body 12 pt,
    title 20 pt); when nothing at or above it fits, fits is False at that floor: cut words or widen the box."""
    from .common import font_file, wrap_lines
    tf = _rules()["pptx"]["text_fit"]
    floor = float(min_pt if min_pt is not None else (tf["min_title_pt"] if title else tf["min_body_pt"]))
    path = font_file(font, bold)[0]
    lh, safety = float(tf["line_height"]), float(tf["wrap_safety"])
    size = max(float(max_pt), floor)
    while True:
        lines = wrap_lines(str(text or ""), float(width_in), size, path, safety)
        h = lines * size * lh / 72
        if h <= float(height_in) + 1e-6:
            return {"size_pt": size, "lines": lines, "height_in": round(h, 3), "fits": True, "min_pt": floor}
        if size - 0.5 < floor:
            return {"size_pt": floor, "lines": lines, "height_in": round(h, 3), "fits": False, "min_pt": floor}
        size -= 0.5


# ------------------------------------------------------------------------------------------------ the grid (P7)
def grid(path: str | None = None, slide_w_in: float = 13.333) -> dict:
    """{"edges", "left", "right", "columns", "gutter_in", "column_in", "slide_w_in"}: the vertical edges P7 accepts
    for this deck (its template's body and placeholders when it has them, else the rules' 24 columns)."""
    from .validate_pptx import _grid, _template_geometry
    R = _rules()["pptx"]
    m: dict = {}
    if path:
        from pptx import Presentation
        slide_w_in = Presentation(path).slide_width / EMU
        _template_geometry(path, m)
    m["slide_size_in"] = (slide_w_in, 0)
    edges, (left, right) = _grid(m, R)
    cols, gut = int(R["layout"]["grid_columns"]), float(R["layout"]["gutter_in"])
    return {"edges": [round(e, 4) for e in edges], "left": round(left, 4), "right": round(right, 4),
            "columns": cols, "gutter_in": gut, "column_in": round((right - left - gut * (cols - 1)) / cols, 4),
            "slide_w_in": round(slide_w_in, 4), "tolerance_in": float(R["layout"]["snap_tolerance_in"])}


def place_on_grid(col: int, span: int, path: str | None = None, g: dict | None = None) -> dict:
    """{"left_in", "width_in"} of a shape starting at column `col` (1-based) and spanning `span` columns."""
    g = g or grid(path)
    col, span = int(col), int(span)
    if col < 1 or span < 1 or col + span - 1 > g["columns"]:
        raise ValueError(f"columns {col} to {col + span - 1} are outside the grid of {g['columns']} columns")
    step = g["column_in"] + g["gutter_in"]
    left = g["left"] + (col - 1) * step
    return {"left_in": round(left, 4), "width_in": round(span * g["column_in"] + (span - 1) * g["gutter_in"], 4)}


def snap(x_in: float, g: dict) -> float:
    """The grid edge nearest x_in."""
    return min(g["edges"], key=lambda e: abs(e - float(x_in)))


# ------------------------------------------------------------------------------------------------ native chart and table
_KINDS = {"bar": "BAR_CLUSTERED", "column": "COLUMN_CLUSTERED", "stacked_column": "COLUMN_STACKED",
          "stacked_bar": "BAR_STACKED", "line": "LINE_MARKERS", "pie": "PIE", "doughnut": "DOUGHNUT",
          "area": "AREA", "scatter": "XY_SCATTER"}


def _slide(prs, slide: int):
    n = int(slide)
    if not 1 <= n <= len(prs.slides):
        raise ValueError(f"the deck has {len(prs.slides)} slides; there is no slide {n}")
    return prs.slides[n - 1]


def _box(left, top, width, height):
    from pptx.util import Emu
    return [Emu(int(round(float(v) * EMU))) for v in (left, top, width, height)]


def add_chart(pptx: str, slide: int, kind: str, categories: list, series: dict, left: float, top: float,
              width: float, height: float, title: str = "", number_format: str = "", legend: bool | None = None,
              alt_text: str = "") -> dict:
    """A native chart on a slide (1-based), its data editable in PowerPoint. series: {name: [values]}. alt_text
    (P18) defaults to the title, else the kind and the series named."""
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData, XyChartData
    from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
    from .common import positive_axis_ids
    k = str(kind or "column").lower()
    if k not in _KINDS:
        raise ValueError(f"unknown chart kind {kind!r}: use one of {', '.join(_KINDS)}")
    if not series:
        raise ValueError("a chart needs at least one series")
    prs = Presentation(pptx)
    s = _slide(prs, slide)
    if k == "scatter":
        data = XyChartData()
        for name, pts in series.items():
            ser = data.add_series(str(name))
            for x, y in pts:
                ser.add_data_point(float(x), float(y))
    else:
        data = CategoryChartData(number_format=number_format or "General")
        data.categories = [str(c) for c in categories]
        for name, vals in series.items():
            if len(vals) != len(categories):
                raise ValueError(f"series {name!r} has {len(vals)} values for {len(categories)} categories")
            data.add_series(str(name), [None if v is None else float(v) for v in vals])
    frame = s.shapes.add_chart(getattr(XL_CHART_TYPE, _KINDS[k]), *_box(left, top, width, height), data)
    ch = frame.chart
    positive_axis_ids(ch)
    frame._element.nvGraphicFramePr.cNvPr.set("descr", str(alt_text or title or (
        f"{k.replace('_', ' ')} chart of {', '.join(map(str, series))}"
        + (f" by {categories[0]} to {categories[-1]}" if categories and k != "scatter" else ""))))
    ch.has_title = bool(title)
    if title:
        ch.chart_title.text_frame.text = str(title)
    show_legend = (len(series) > 1 or k in ("pie", "doughnut")) if legend is None else bool(legend)
    ch.has_legend = show_legend
    if show_legend:
        ch.legend.position = XL_LEGEND_POSITION.BOTTOM
        ch.legend.include_in_layout = False
    prs.save(pptx)
    return {"slide": int(slide), "shape": frame.name, "kind": k, "series": len(series),
            "points": len(categories) if k != "scatter" else sum(len(v) for v in series.values())}


def add_table(pptx: str, slide: int, rows: list, left: float, top: float, width: float, height: float,
              font: str = "Calibri", max_pt: float = 14.0, header: bool = True) -> dict:
    """A native table on a slide (1-based): rows[0] is the header when header=True. The type size is the largest
    (from max_pt down, never below P5's dense floor) at which every row, measured with the font's metrics in its
    column, fits `height`; each row is then as tall as its text, so no row is stretched (P20). The cells' side
    margins are the 0.06 in the check measures with. fits is False when even the floor does not fit."""
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from .common import font_file, wrap_lines
    if not rows or not all(isinstance(r, (list, tuple)) for r in rows):
        raise ValueError("rows must be a list of rows, each a list of cells")
    ncol = max(len(r) for r in rows)
    grid_rows = [[("" if c is None else str(c)) for c in r] + [""] * (ncol - len(r)) for r in rows]
    tf = _rules()["pptx"]["text_fit"]
    floor, lh, safety = float(tf["min_dense_pt"]), float(tf["line_height"]), float(tf["wrap_safety"])
    side, cap = 0.06, 0.1                                  # side margins; top and bottom margins together (0.05 each)
    text_w = max(float(width) / ncol - 2 * side, 0.1)

    def heights(size):
        out = []
        for i, r in enumerate(grid_rows):
            path = font_file(font, bool(header and i == 0))[0]
            n = max((wrap_lines(c, text_w, size, path, safety) for c in r if c.strip()), default=1)
            out.append(n * size * lh / 72 + cap)
        return out
    size = max(float(max_pt), floor)
    while sum(heights(size)) > float(height) + 1e-6 and size - 0.5 >= floor:
        size -= 0.5
    hs = heights(size)
    from pptx.enum.text import PP_ALIGN
    from . import table_check as TC
    prs = Presentation(pptx)
    s = _slide(prs, slide)
    frame = s.shapes.add_table(len(grid_rows), ncol, *_box(left, top, width, sum(hs)))
    tbl = frame.table
    tbl.first_row = bool(header)
    body = grid_rows[1:] if header else grid_rows
    # a column of figures is right-aligned, its heading too, so the digits line up (P41); words stay left
    figures = set(TC.Grid([f"c{j}" for j in range(ncol)], body).numeric_cols()) if body else set()
    for i, r in enumerate(grid_rows):
        tbl.rows[i].height = Inches(hs[i])
        for j, c in enumerate(r):
            cell = tbl.cell(i, j)
            cell.margin_left = cell.margin_right = Inches(side)
            cell.text = c
            for p in cell.text_frame.paragraphs:
                p.alignment = PP_ALIGN.RIGHT if j in figures and j > 0 else PP_ALIGN.LEFT
                for run in p.runs:
                    run.font.size, run.font.name = Pt(size), font
                    run.font.bold = bool(header and i == 0)
    frame.height = sum((row.height for row in tbl.rows), 0)
    prs.save(pptx)
    # a body cell left blank (a short row is padded with blanks) is said, column by column: an "Owner" column blank
    # in rows 3 to 5 shipped from the deck engine (live run, Dec 2026); the caller fills it or drops the column
    blank = {}
    for j in range(1 if header else 0, ncol):
        gone = [i for i, r in enumerate(grid_rows) if (i or not header) and not r[j].strip() and any(c.strip() for c in r)]
        if gone:
            blank[(grid_rows[0][j].strip() if header else "") or f"column {j + 1}"] = gone
    # what the table checks (P38-P40) will fail on this table, said now so the caller fixes the rows it gave
    problems = TC.grid_problems(grid_rows, bool(header), prs.slide_width / 914400, prs.slide_height / 914400,
                                float(width))
    return {"slide": int(slide), "shape": frame.name, "rows": len(grid_rows), "columns": ncol, "size_pt": size,
            "height_in": round(sum(hs), 3), "fits": sum(hs) <= float(height) + 1e-6, "blank": blank,
            "problems": problems}


# ------------------------------------------------------------------------------------------------ workbook cells (X10)
_REF = re.compile(r"^\$?[A-Z]{1,3}\$?\d+$")


def _role(value, role: str | None) -> str:
    if role:
        r = str(role).lower()
        if r not in ("input", "formula", "link", "label"):
            raise ValueError(f"unknown role {role!r}: use input, formula, link or label")
        return r
    if isinstance(value, str) and value.startswith("="):
        return "link" if "!" in value else "formula"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return "input"
    return "label"


def write_cells(xlsx: str, sheet: str, cells: list) -> dict:
    """Write cells [{"ref": "B4", "value": 1200 | "=B3*1.1" | "text", "role"?: input|formula|link|label,
    "format"?: usd|pct|num|x|int|... or an Excel format}] on a sheet (made when missing; the workbook too). A typed
    number is an input (blue on light yellow), a formula black, a formula that reads another sheet a link (green):
    the sheets engine's colours, which the X10 rule checks. That is for sheets made here. On any other a cell keeps its
    font, fill, borders, alignment and number format (but for a "format" given), an empty one without a look takes that
    of its neighbour (XE.like_neighbour), and "kept" is in the answer. A formula is written as a formula, never its result."""
    from openpyxl import Workbook
    from openpyxl.utils.cell import coordinate_to_tuple
    from engines.sheets.builder import CALC_FONT, INPUT_FILL, INPUT_FONT, LINK_FONT, fmt_code
    from meshpool_harness import xl_edit as XE
    p = Path(xlsx)
    wb, keep_rich = XE.open_book(p) if p.is_file() else (Workbook(), None)
    if not p.is_file() and wb.active is not None and wb.active.title == "Sheet":
        wb.active.title = str(sheet)
    there = p.is_file() and str(sheet) in wb.sheetnames
    new = not p.is_file() or str(sheet) not in wb.sheetnames or not any(
        getattr(c, "value", None) is not None for c in wb[str(sheet)]._cells.values())        # or an empty one
    ws = wb[str(sheet)] if str(sheet) in wb.sheetnames else wb.create_sheet(str(sheet))
    heads, fitted, notes = XE.table_heads(wb), None if new else XE.fitted(ws), []
    styled = new and there and any(c.has_style for c in ws._cells.values())
    if new and there and (styled or ws.column_dimensions or ws.page_setup.orientation or getattr(ws.sheet_properties.pageSetUpPr, "fitToPage", None) is not None or ws.print_area):
        fitted = {}                                        # empty, but somebody set its page, columns or cells: they stay
    theirs = there and (fitted == {} if new else not XE.coloured(ws))
    counts = {"input": 0, "formula": 0, "link": 0, "label": 0}
    coming = {}                                            # what stands beside a year says whether it is a heading
    for c in cells or []:
        m = _REF.match(str(c.get("ref", "")).upper().replace("$", ""))
        if m:
            coming[coordinate_to_tuple(m.group(0))] = c.get("value")
    for c in cells or []:
        ref = str(c.get("ref", "")).upper().replace("$", "")
        if not _REF.match(ref):
            raise ValueError(f"not a cell reference: {c.get('ref')!r}")
        value = c.get("value")
        cell, note = XE.one_cell(ws, ref)
        if note and any(str(x.get("ref", "")).upper().replace("$", "") == cell.coordinate for x in cells):
            if value not in (None, ""):
                notes.append(f"{ref} was not written: a merged cell covers it")
            continue
        notes += [ref + note] if note else []
        code = fmt_code(c["format"]) if c.get("format") else None
        bare = theirs and cell.value is None and not cell.has_style
        shown = None                                       # "$1,240.50" as text would be left out of a total
        if str(c.get("role") or "").lower() != "label" and code != "@":
            if code:
                cell.number_format = code
            value, shown = XE.typed(value, cell, XE.above(ws, cell), coming=None if code or c.get("role") else coming)
        role = _role(value, c.get("role"))
        if role in ("formula", "link") and not (isinstance(value, str) and value.startswith("=")):
            raise ValueError(f"{ref}: a {role} cell needs a formula starting with '=', not a typed result")
        cell.value = value
        if theirs:
            if bare:
                cell.number_format = "General"
                XE.like_neighbour(ws, cell)
                if shown and not code and isinstance(value, (int, float)) and "%" in shown and "%" not in str(c.get("value")) and abs(value) > 1:
                    shown = None                           # 12 under 10% is not 1200%
            elif isinstance(value, (int, float)) and not code and (("%" in cell.number_format and abs(value) >= 2) or XE._is_date_format(cell.number_format)):
                notes.append(f"{ref} shows {value} as a {'percent' if '%' in cell.number_format else 'date'}: that is the cell's own format")
        elif role == "input":
            cell.font, cell.fill = INPUT_FONT, INPUT_FILL
        elif role == "formula":
            cell.font = CALC_FONT
        elif role == "link":
            cell.font = LINK_FONT
        if code or shown:
            cell.number_format = code or shown
        XE.make_room(ws, cell)
        counts[role] += 1
    XE.full_names(wb)
    notes += XE.rename_columns(wb, heads)
    XE.refit(ws, fitted)
    if keep_rich:
        keep_rich()
    p.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(p))
    return {"sheet": ws.title, "written": sum(counts.values()), **counts, **({"kept": True} if theirs else {}), **({"notes": notes} if notes else {})}


def recalc_and_read(xlsx: str, refs: list) -> dict:
    """{"values": {"Sheet!B4": value}, "errors": [refs holding an Excel error], "checked": bool, "why": str}. The
    workbook is recalculated by meshpool's LibreOffice (engines.sheets.qa.recalc, into a temporary folder: the file
    itself is not changed) and the computed values read back. With no LibreOffice, values are None, checked is
    False and why says how to get it."""
    import subprocess
    from openpyxl import load_workbook
    from engines.sheets.qa import recalc
    from meshpool_harness import office_runtime
    from meshpool_harness.lo_run import RunFailed
    errs = tuple(_rules()["xlsx"]["errors"]["error_values"])
    with tempfile.TemporaryDirectory(prefix="mh-recalc-") as tmp:
        why = ""
        try:
            out = recalc(xlsx, tmp)                  # the one recalculation path (shared LibreOffice, content cache)
        except (RunFailed, subprocess.TimeoutExpired) as e:
            why = f"LibreOffice could not recalculate the workbook: {e}"
        except RuntimeError as e:
            if not office_runtime.is_unavailable(e):
                raise
            why = str(e) or office_runtime.unavailable_reason()
        if why:
            return {"values": {str(r): None for r in refs}, "errors": [], "checked": False,
                    "why": f"{why.rstrip('.')}; the formulas were not recalculated, so their values were not checked"}
        wb = load_workbook(str(out), data_only=True)
        default = wb.sheetnames[0]
        values, bad = {}, []
        for r in refs:
            sh, _, cell = str(r).rpartition("!")
            sh = sh.strip("'") or default
            if sh not in wb.sheetnames:
                raise ValueError(f"there is no sheet {sh!r} in {Path(xlsx).name}")
            v = wb[sh][cell.replace("$", "").upper()].value
            values[str(r)] = v
            if isinstance(v, str) and v.startswith(errs):
                bad.append(str(r))
        wb.close()
    return {"values": values, "errors": bad, "checked": True, "why": ""}

