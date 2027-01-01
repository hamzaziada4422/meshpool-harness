"""A changed workbook saved into the person's own file: only what changed is written, into the XML that is there.

openpyxl writes a workbook from what it knows of it, so one typed figure rewrote every sheet, the styles and the charts, and what it doesn't know (sparklines,
slicers, text boxes) was gone. The steps of an edit are still worked out in the workbook in memory. Here the original is opened beside it, the two are compared,
and each difference goes into the original's own parts:

    got = save(before, wb, out)         before: the file's bytes; wb: the changed workbook; out: where to
    got.ok                              False: nothing was written, got.why says what stands in the way, and the caller saves as before (wb.save)
    got.changed                         {(sheet, cell)} whose content is another one now
    got.blank                           {(sheet, cell)} whose stored result could rest on the change and was taken out
    got.said                            what the person should hear of things only this file knows: a small chart that went with its figures
    work_out(out, got, before, notes)   works out the results that were taken out (xl_cut); what is still blank then is worked out when the file is opened

Rows and columns that moved are moved in the original's XML first (xl_replay), with everything that names them, so what is left to write are the few real differences.
What was written is read back and compared with the workbook in memory. If anything differs, or something changed that isn't known here, nothing is saved: a
file is never half this and half that."""
from __future__ import annotations

import datetime as dt
import io
import re
import warnings
from difflib import SequenceMatcher
from pathlib import Path
from typing import NamedTuple
from xml.sax.saxutils import escape

from meshpool_harness import xl_package as PK
from meshpool_harness import xl_refs as XR
from meshpool_harness import xl_replay as RP
from meshpool_harness.core.swallowed import swallowed

# the elements of a sheet in the order the format fixes
_ORDER = {n: i for i, n in enumerate((
    "sheetPr dimension sheetViews sheetFormatPr cols sheetData sheetCalcPr sheetProtection protectedRanges scenarios autoFilter sortState dataConsolidate customSheetViews mergeCells "
    "phoneticPr conditionalFormatting dataValidations hyperlinks printOptions pageMargins pageSetup headerFooter rowBreaks colBreaks customProperties cellWatches ignoredErrors smartTags "
    "drawing legacyDrawing legacyDrawingHF drawingHF picture oleObjects controls AlternateContent webPublishItems tableParts extLst").split())}
_BOOK_ORDER = {n: i for i, n in enumerate("fileVersion fileSharing workbookPr AlternateContent revisionPtr workbookProtection bookViews sheets functionGroups externalReferences definedNames calcPr oleSize "
                                          "customWorkbookViews pivotCaches smartTagPr smartTagTypes webPublishing fileRecoveryPr webPublishObjects extLst".split())}
_STYLES_ORDER = {n: i for i, n in enumerate("numFmts fonts fills borders cellStyleXfs cellXfs cellStyles dxfs tableStyles colors extLst".split())}


MANY = 1_000_000                                            # characters of a sheet's cells from which on only the stretch that differs is read back


class NotCarried(Exception):
    """Something changed that can't be put into the original's own XML; str(e) says what."""


class _Carried(NamedTuple):
    ok: bool
    why: str = ""
    changed: frozenset | set = frozenset()
    parts: tuple | list = ()
    blank: frozenset | set = frozenset()
    said: tuple | list = ()


class Carried(_Carried):
    base: bytes = b""                                       # the workbook as it was, with what the steps moved at its new place; empty when that isn't known
    steps = None                                            # what moved (xl_replay.Steps)

    def on(self, base: bytes, steps=None) -> "Carried":
        self.base, self.steps = base, steps
        return self


def save(before: bytes, wb, out, settled: bool = False) -> Carried:
    """See above. settled: wb was itself saved and opened again by openpyxl, so the original is looked at the same way."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            k, changed, blank, said, base, steps = _carry(before, wb, settled)
        data = k.bytes()
    except (NotCarried, RP.CantMove) as e:
        return Carried(False, str(e)).on(b"" if XR.moves(wb) else before)
    except Exception as e:  # noqa: BLE001 - a file it can't work with is saved the way it was before there was a saver
        swallowed(e, "xl_carry.save")
        return Carried(False, "the file is written in a way meshpool doesn't know").on(b"" if XR.moves(wb) else before)
    Path(out).write_bytes(data)
    return Carried(True, "", changed, k.changed(), blank, said).on(base, steps)


def _carry(before: bytes, wb, settled: bool):
    k = PK.Package(before)
    steps = _history(k, wb)
    did = RP.replay(k, steps)
    grown = _new_sheets(k, wb)
    light = getattr(wb, "_light", None)
    if light is not None:
        from meshpool_harness import xl_light
        xl_light.dress(k, light, steps)
        light = xl_light.after(light, steps)
    base = k.bytes() if k.changed() else before
    a = _open(base, light=light)
    if [s.title for s in a._sheets] != [s.title for s in wb._sheets]:
        raise NotCarried("a sheet is gone, or the sheets stand in another order")
    if a.epoch != wb.epoch:
        raise NotCarried("the dates count from another day")
    ed = _Edit(k, a, wb, grown, settled, did, steps)
    ed.run()
    did.said.extend(_grown(k, a, wb, ed))
    _check(k, wb, ed, settled)
    changed = {(t, _ref(*c)) for t, cells in ed.changed.items() for c in cells}
    return k, changed, {(t, _ref(*c)) for t, cells in ed.blank.items() for c in cells}, list(dict.fromkeys(did.said)), base, steps


def _open(data: bytes, light=None):
    from meshpool_harness import xl_light
    return xl_light.load(data, light)


def _face_of(wb, light: bytes, settled: bool) -> dict:
    """What is known of `wb` beside its cells. settled: as openpyxl gives it after it saved the file once itself. `light` is the same file with few cells or none,
    so that a big sheet isn't saved and read for it; what hangs on the cells is taken from `wb`."""
    face = _face(wb)
    if not settled:
        return face
    buf, again = io.BytesIO(), _open(light)
    again.save(buf)
    out = _face(_open(buf.getvalue()))
    for ws in wb.worksheets:
        out["sheet", ws.title] |= {x: face["sheet", ws.title][x] for x in ("rows", "links")}
    return out


# ------------------------------------------------------------------------------------------------ what happened to the workbook since it was opened
def remember(wb) -> None:
    """Notes the sheets' names and one cell of each row and column as they are on opening, so that a new name and moved cells are seen later."""
    from openpyxl.cell.cell import MergedCell
    seen = []
    for ws in wb.worksheets:
        rows, cols = {}, {}
        for (r, c), cell in ws._cells.items():
            if isinstance(cell, MergedCell):                # gone when the cells are parted, which moves nothing
                continue
            rows.setdefault(r, (cell, c))
            cols.setdefault(c, cell)
        seen.append((ws, ws.title, rows, cols))
    wb._as_opened = seen


def _history(k: PK.Package, wb) -> RP.Steps:
    """What was moved and renamed, as xl_refs noted it, and held against where the cells are now: what moved without a note can't be done once more."""
    noted, opened = list(XR.moves(wb)), getattr(wb, "_as_opened", None) or ()
    titles = [s["name"] for s in k.sheets()]
    steps = RP.Steps(noted, titles)
    renamed = []
    for ws, title, rows, cols in opened:
        if ws.parent is None or ws not in wb._sheets or title not in steps.places or title in steps.gone:
            continue
        place = steps.places[title]
        if place.title != ws.title:
            renamed.append((place.title, ws.title))
        there = {r for r, _ in ws._cells}
        if any(cell.row != to or to not in there and place.one("col", c) for r, (cell, c) in rows.items() if (to := place.one("row", r))) or any(c.column != to for n, c in cols.items() if (to := place.one("col", n))):
            raise NotCarried("rows or columns moved in a way that wasn't noted")
    if {n.casefold() for _, n in renamed} & {o.casefold() for o, _ in renamed}:
        raise NotCarried("sheets took each other's names")
    return RP.Steps([*noted, *(("rename", *x) for x in renamed)], titles) if renamed else steps


# ------------------------------------------------------------------------------------------------ canonical forms: what openpyxl knows of a thing, to compare
def _name(tag) -> str:
    return str(tag).rpartition("}")[2]


def _tree(el) -> tuple:
    """(name, attributes, text, children) of an element openpyxl wrote."""
    return (_name(el.tag), tuple(sorted((k, v) for k, v in el.attrib.items() if k != "xmlns")), el.text if el.text and (el.text.strip() or not len(el)) else "",
            tuple(_tree(c) for c in el if isinstance(c.tag, str)))


def _tree_or_none(x):
    el = x.to_tree() if x is not None else None
    return _tree(el) if el is not None else None


class _Looks:
    """The looks of a workbook's cells by what they show, not by their numbers, which differ from file to file."""

    def __init__(self, wb):
        self.wb, self._seen = wb, {}

    def key(self, style) -> tuple:
        t = tuple(style or ()) or (0,) * 9
        got = self._seen.get(t)
        if got is None:
            got = self._seen[t] = self._key(t)
        return got

    def _key(self, t) -> tuple:
        from openpyxl.styles.numbers import BUILTIN_FORMATS_MAX_SIZE, builtin_format_code
        wb = self.wb
        font, fill, border, fmt, prot, align, pivot, quote, xf = t
        code = wb._number_formats[fmt - BUILTIN_FORMATS_MAX_SIZE] if fmt >= BUILTIN_FORMATS_MAX_SIZE else builtin_format_code(fmt)
        return (_tree(wb._fonts[font].to_tree("font")), _tree(wb._fills[fill].to_tree()), _tree(wb._borders[border].to_tree("border")), code or "General",
                _set_apart(_tree(wb._alignments[align].to_tree("alignment"))), _set_apart(_tree(wb._protections[prot].to_tree("protection"))), wb._named_styles.names[xf] if xf < len(wb._named_styles) else xf, bool(pivot), bool(quote))


_DEFAULTS = {("horizontal", "general"), ("vertical", "bottom"), ("locked", "1"), ("locked", "true"),
             *((k, v) for k in ("textRotation", "wrapText", "shrinkToFit", "indent", "relativeIndent", "justifyLastLine", "readingOrder", "hidden") for v in ("0", "0.0", "false"))}


def _set_apart(tree: tuple) -> tuple:
    """Where the text stands or whether the cell is locked, without what is so anyway: LibreOffice spells the defaults out, and that is the same look."""
    return tree[0], tuple((k, v) for k, v in tree[1] if (k, str(v).lower()) not in _DEFAULTS), *tree[2:]


def _content(c, epoch):
    """What a cell holds, as something to compare; None for nothing."""
    from openpyxl.cell.rich_text import CellRichText
    from openpyxl.worksheet.formula import ArrayFormula, DataTableFormula
    v = getattr(c, "value", None)
    if v is None or isinstance(v, str) and v == "":
        return None
    if isinstance(v, ArrayFormula):
        return "array", v.ref, v.text or ""
    if isinstance(v, DataTableFormula):
        return "table", tuple(sorted((k, str(x)) for k, x in dict(v).items()))
    if isinstance(v, bool):
        return "b", v
    if isinstance(v, CellRichText):
        return "s", str(v)
    if isinstance(v, (int, float)):
        return ("n", v) if v == v and abs(v) != float("inf") else None
    if isinstance(v, (dt.datetime, dt.date, dt.time, dt.timedelta)):
        from openpyxl.utils.datetime import to_excel
        if getattr(v, "tzinfo", None) is not None:
            raise NotCarried("a time with a time zone")
        return "d", to_excel(v, epoch)
    if isinstance(v, str):
        return ("f" if c.data_type == "f" else "e" if c.data_type == "e" else "s"), v
    return ("n", float(v)) if hasattr(v, "__float__") else ("s", str(v))


def _same(a, b) -> bool:
    return a == b or bool(a and b and {a[0], b[0]} <= {"d", "n"} and "d" in (a[0], b[0]) and abs(a[1] - b[1]) < 1e-6)      # a date is a number with a look


def _rich(c):
    from openpyxl.cell.rich_text import CellRichText
    v = getattr(c, "value", None)
    return _tree(v.to_tree()) if isinstance(v, CellRichText) else None


def _rule(rule, wb) -> tuple:
    """A colour rule with its look in place of the look's number."""
    from copy import copy
    r = copy(rule)
    r.dxfId = None
    return _tree(r.to_tree()), _dxf(rule, wb)


def _dxf(rule, wb):
    from openpyxl.styles.differential import DifferentialStyle
    return None if rule.dxf is None or rule.dxf == DifferentialStyle() else _tree(rule.dxf.to_tree("dxf"))


def _islands(ws) -> dict:
    """{element name: its canonical form} of what stands beside the cells of a sheet and openpyxl knows whole."""
    from openpyxl.worksheet.merge import MergeCell, MergeCells
    out = {}

    def put(x, name=""):
        t = _tree_or_none(x)
        if t is not None:
            out[name or t[0]] = t
    put(ws.sheet_properties)
    put(ws.views)
    if "sheetViews" in out:
        out["sheetViews"] = _views(out["sheetViews"])
    put(ws.sheet_format)
    out["sheetFormatPr"] = _without(out["sheetFormatPr"], "outlineLevelCol")
    for x in (ws.protection, ws.scenarios, ws.auto_filter, ws.data_validations, ws.print_options, ws.page_margins, ws.page_setup, ws.HeaderFooter, ws.row_breaks, ws.col_breaks):
        if x:
            put(x)
    if ws.merged_cells:
        put(MergeCells(mergeCell=[MergeCell(str(r)) for r in sorted(ws.merged_cells.ranges, key=lambda r: (r.min_row, r.min_col))]))
    return out


def _views(tree: tuple) -> tuple:
    """The views of a sheet with one selection for each part of it: freezing panes that were frozen leaves two for some, and those without a cell are at A1."""
    def one(view):
        last = {}
        for x in view[3]:
            if x[0] == "selection":
                a = {"activeCell": "A1", "sqref": "A1", **dict(x[1])}
                last[a.get("pane", "topLeft")] = (x[0], tuple(sorted(a.items())), *x[2:])
        return (*view[:3], (*(x for x in view[3] if x[0] == "pane"), *last.values(), *(x for x in view[3] if x[0] not in ("pane", "selection"))))
    return (*tree[:3], tuple(one(v) if v[0] == "sheetView" else v for v in tree[3]))


def _without(tree: tuple, *names) -> tuple:
    return (tree[0], tuple((k, v) for k, v in tree[1] if k not in names), *tree[2:])


def _columns(ws, looks) -> dict:
    """{column number: its width, look and folding} of the columns that have any, as runs [(first, last, {attribute: value}, look)]."""
    runs = []
    for d in ws.column_dimensions.values():
        if XR.never_set(d):
            continue
        d.reindex()
        a = {"width": d.width if d.width else None, "hidden": bool(d.hidden), "outlineLevel": int(d.outlineLevel or 0), "collapsed": bool(d.collapsed), "bestFit": bool(d.bestFit)}
        runs.append((d.min, d.max, a, looks.key(d._style) if d.has_style else None))
    return sorted(runs, key=lambda r: r[:2])


def _rows(ws, looks) -> dict:
    """{row number: ({attribute: value}, look)} of the rows that have any."""
    out = {}
    for r, d in ws.row_dimensions.items():
        a = {"ht": d.ht, "hidden": bool(d.hidden), "outlineLevel": int(d.outlineLevel or 0), "collapsed": bool(d.collapsed), "thickBot": bool(d.thickBot), "thickTop": bool(d.thickTop)}
        if any(a.values()) or d.ht is not None or d.has_style:
            out[r] = a, looks.key(d._style) if d.has_style else None
    return out


def _links(ws) -> dict:
    out = {}
    for c in ws._cells.values():
        h = getattr(c, "hyperlink", None)
        if h is not None:
            out.setdefault(h.ref or c.coordinate, (h.location, h.tooltip, h.display, h.target))
    return out


def _comments(ws) -> dict:
    return {c.coordinate: (c.comment.content, c.comment.author or "") for c in ws._cells.values() if getattr(c, "comment", None) is not None}


def _chart(ch) -> tuple:
    """Where a chart stands and what it shows. The figures a chart keeps of its cells are left out: whoever opens it reads the cells."""
    def bare(t):
        return (*t[:3], tuple(bare(x) for x in t[3] if x[0] not in ("numCache", "strCache", "multiLvlStrCache")))
    tree = bare(_tree(ch._write()))
    # a series that went leaves a gap in the numbers of the others, which openpyxl closes and Excel keeps (its colour hangs on it): only which comes first counts
    seen: dict = {"idx": set(), "order": set()}

    def numbers(t, fn):
        return (*t[:3], tuple(fn(x) if t[0] == "ser" and x[0] in seen else numbers(x, fn) for x in t[3]))
    numbers(tree, lambda x: seen[x[0]].add(int(dict(x[1])["val"])) or x)
    rank = {(k, v): i for k, them in seen.items() for i, v in enumerate(sorted(them))}
    return _anchor(ch), numbers(tree, lambda x: (x[0], (("val", str(rank[x[0], int(dict(x[1])["val"])])),), *x[2:]))


def _anchor(d):
    a = d.anchor
    return a if isinstance(a, str) else _tree(a.to_tree())


def _names(wb) -> dict:
    """{(place of the sheet or None, name): (text, hidden)} of every name, those for printing included."""
    from openpyxl.utils import quote_sheetname
    out = {(None, n): (d.attr_text, bool(d.hidden)) for n, d in wb.defined_names.items()}
    for i, ws in enumerate(wb._sheets):
        for n, d in getattr(ws, "defined_names", {}).items():
            out[i, n] = d.attr_text, bool(d.hidden)
        if getattr(ws, "print_titles", None):
            out[i, "_xlnm.Print_Titles"] = ws.print_titles, False
        if getattr(ws, "print_area", None):
            out[i, "_xlnm.Print_Area"] = str(ws.print_area), False
        ref = getattr(getattr(ws, "auto_filter", None), "ref", None)
        if ref:
            out[i, "_xlnm._FilterDatabase"] = f"{quote_sheetname(ws.title)}!{_dollars(ref)}", True
    return out


def _dollars(ref: str) -> str:
    return re.sub(r"\$?([A-Z]+)\$?(\d+)", r"$\1$\2", ref)


def _face(wb) -> dict:
    """Everything openpyxl knows of a workbook beside its cells."""
    looks, out = _Looks(wb), {}
    out["names"] = _names(wb)
    out["calc"] = _tree(wb.calculation.to_tree()) if wb.calculation else None
    out["lock"] = _tree(wb.security.to_tree()) if wb.security else None
    out["code"], out["active"] = wb.code_name, wb._active_sheet_index
    out["properties"] = [(p.name, str(p.value)) for p in wb.custom_doc_props.props]
    for ws in wb._sheets:
        t = out["sheet", ws.title] = {"state": ws.sheet_state, "charts": [_chart(c) for c in getattr(ws, "_charts", ())]}
        if not hasattr(ws, "_cells"):
            continue
        t["images"] = [_anchor(i) for i in ws._images]
        t["pivots"] = [(_tree(p.location.to_tree()), _tree(p.cache.cacheSource.to_tree())) for p in ws._pivots]
        t["tables"] = {x.displayName: _without(_tree(x.to_tree()), "id") for x in ws.tables.values()}
        t["islands"], t["columns"], t["rows"], t["links"], t["comments"] = _islands(ws), _spread(_columns(ws, looks)), _rows(ws, looks), _links(ws), _comments(ws)
        t["colours"] = [(str(cf.sqref), [_rule(r, wb) for r in cf.rules]) for cf in ws.conditional_formatting]
    return out


def _spread(runs) -> list:
    """The runs of columns with neighbours of one kind joined, so that B:D equals B, C and D."""
    out = []
    for a, b, *rest in runs:
        if out and out[-1][1] + 1 == a and out[-1][2:] == rest:
            out[-1][1] = b
        else:
            out.append([a, b, *rest])
    return out


def _check(k: PK.Package, wb, ed, settled: bool) -> None:
    """Reads the new file back and holds it against the workbook in memory. A sheet or a row whose text is the original's was compared already and isn't read again:
    a big sheet in which one figure changed would take as long as opening it once more."""
    from openpyxl.cell.cell import MergedCell
    parts = {s["name"]: s["part"] for s in k.sheets() if s["kind"] == "worksheet"}
    instead, seen, unopened = {}, {}, {}
    light = getattr(getattr(wb, "_light", None), "extra", {})
    for title, part in parts.items():
        head, new, tail = PK.split_cells(k.text(part))
        if part in k.changed():
            _well_built(title, PK.children(head + tail), PK.children("".join(PK.split_cells(ed.was[part])[::2])) if part in ed.was else ())
        old = PK.split_cells(ed.was[part])[1] if part in ed.was else new
        few, seen[title] = _other_rows(old, new, PK.prefix(head), {r for r, _ in ed.todo[title]} | {r for r, _ in ed.blank.get(title, ())})
        if title in light and seen[title]:                          # a sheet of which only the formulas were opened: its other cells have to be the very text they were
            few, unopened[title] = _untouched(old, few, PK.prefix(head), seen[title],
                                              ed.a[title]._cells.keys() | {at for at, x in wb[title]._cells.items() if getattr(x, "value", None) is not None or x.has_style}, title)
        instead[part] = (head + few + tail).encode()
    few = k.bytes(instead, packed=False)
    c = _open(few)
    now = _face_of(c, few, settled)
    for title, rows in seen.items():                                # the heights of the rows that weren't read are the original's
        mine = now["sheet", title]["rows"]
        now["sheet", title]["rows"] = {**{r: x for r, x in ed.face["sheet", title]["rows"].items() if r not in rows}, **{r: x for r, x in mine.items() if r in rows}}
    if at := _first_difference(now, ed.want):
        raise NotCarried(f"read back, {at} was another one")
    lc, lw = _Looks(c), _Looks(wb)
    for title, rows in seen.items():
        if not rows:
            continue
        got, want, blank = c[title]._cells, wb[title]._cells, ed.blank.get(title, set())
        for at in {at for cells in (got, want) for at in cells if at[0] in rows} - unopened.get(title, set()):
            x, y = got.get(at), want.get(at)
            p, q = _content(x, c.epoch), _content(y, wb.epoch)
            if at in blank and (q is None or q[0] not in ("f", "array", "table")):
                q = None                                            # a result of an array, taken out to be worked out again
            covered = isinstance(x, MergedCell)                     # openpyxl doesn't read the look of a cell under a merged one
            if not ed.even(x, y, p, q) or not covered and lc.key(getattr(x, "_style", None)) != lw.key(getattr(y, "_style", None)):
                raise NotCarried(f"read back, {title}!{_ref(*at)} was another one")


def _well_built(title: str, now, was) -> None:
    """The elements of a sheet stand in the order the format fixes, each once. openpyxl reads them in any order, Excel calls the file damaged."""
    def faults(tags):
        names = [t.name for t in tags]
        places = [_ORDER.get(n, -1) for n in names]
        return places != sorted(places), {n for n in names if n not in _ORDER}, {n for n in names if names.count(n) > 1 and n not in ("conditionalFormatting", "AlternateContent")}
    if (new := faults(now)) != (False, set(), set()) and new != faults(was):
        raise NotCarried(f"read back, what stands beside the cells of {title} was out of order")


def _other_rows(old: str, new: str, p: str, worked_on: set, all_of_it: bool = False) -> tuple[str, set]:
    """(the rows of `new` whose text isn't the one in `old` or that were worked on, and those that hold a formula others lean on; the numbers of the first, rows
    that are gone too)."""
    def rows(data):
        out, last = {}, 0
        for m in re.finditer(rf"<{p}row(\s[^<>]*?)?(?:/>|>.*?</{p}row>)", data, re.S):
            said = re.search(r"""\sr=["'](\d+)""", m[1] or "")
            last = int(said[1]) if said else last + 1
            if last in out:
                raise NotCarried("a row stands in the sheet twice")
            out[last] = m[0]
        return out
    if old == new and not worked_on:
        return "", set()
    if len(new) > MANY and not all_of_it and (cut := _same_ends(old, new, p, worked_on)):              # one row of a hundred thousand: those above and below it are the same text
        first, a_end, b_end, leaned = cut
        few, other = _other_rows(old[first:a_end], new[first:b_end], p, worked_on, True)
        return leaned(0, first) + few + leaned(b_end, len(new)), other
    a, b = rows(old), rows(new)
    other = {r for r in a.keys() | b.keys() if a.get(r) != b.get(r)} | worked_on
    return "".join(x if re.search(r"""^[^>]*\sr=["']""", x) else x.replace("row", f'row r="{r}"', 1) for r, x in b.items() if r in other or " ref=" in x), other


def _same_ends(old: str, new: str, p: str, worked_on: set):
    """(where the rows start that may differ, where they end in `old` and in `new`, a function: the rows of a stretch of `new` that hold a formula others lean on).
    None when a row has no number or the numbers don't rise."""
    from bisect import bisect_left, bisect_right
    found = [(int(m[1]), m.start()) for m in re.finditer(rf'<{p}row r="(\d+)"', new)]
    numbers, starts = [n for n, _ in found], [at for _, at in found]
    if not found or len(found) != new.count(f"<{p}row") or any(a >= b for a, b in zip(numbers, numbers[1:])):
        return None

    def alike(x: str, y: str, most: int, piece) -> int:
        n, step = 0, 1 << 20
        while n < most and piece(x, n, min(step, most - n)) == piece(y, n, min(step, most - n)):
            n += min(step, most - n)
        lo, hi = n, min(n + step, most)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            lo, hi = (mid, hi) if piece(x, n, mid - n) == piece(y, n, mid - n) else (lo, mid - 1)
        return lo
    head = alike(old, new, min(len(old), len(new)), lambda x, n, size: x[n:n + size])
    tail = alike(old, new, min(len(old), len(new)) - head, lambda x, n, size: x[len(x) - n - size:len(x) - n])
    i, j = max(0, bisect_right(starts, head) - 1), bisect_left(starts, len(new) - tail)
    if worked_on:
        i, j = min(i, bisect_left(numbers, min(worked_on))), max(j, bisect_right(numbers, max(worked_on)))
    first, last = starts[i] if i < len(starts) else len(new), starts[j] if j < len(starts) else len(new)

    def leaned(a: int, b: int) -> str:
        out, at = [], new.find(" ref=", a, b)
        while at >= 0:
            k = bisect_right(starts, at)
            end = starts[k] if k < len(starts) else len(new)
            out.append(new[starts[k - 1]:end])
            at = new.find(" ref=", end, b)
        return "".join(out)
    return first, len(old) - (len(new) - last), last, leaned


def _untouched(old: str, few: str, p: str, rows: set, opened, title: str) -> tuple[str, set]:
    """(the rows `few` with the cells alone that were opened, {(row, column)} of the others), after making sure that the text of those others is the original's."""
    row, cell = re.compile(rf"(<{p}row(?:\s[^<>]*?)?)(?:/>|>(.*?)</{p}row>)", re.S), re.compile(rf"<{p}c\s[^<>]*?(?:/>|>.*?</{p}c>)", re.S)
    number, place = re.compile(r"""\sr=["'](\d+)"""), re.compile(r"""\sr=["']([A-Z]+)(\d+)["']""")
    columns: dict = {}

    def cells(data, kept=None):
        out = {}
        for m in row.finditer(data):
            said, mine = number.search(m[1]), []
            if m[2] and (kept is not None or not said or int(said[1]) in rows):
                for c in cell.findall(m[2]):
                    a = place.search(c)
                    if a is None:
                        raise NotCarried("cells without an address")
                    if a[1] not in columns:
                        columns[a[1]] = XR._number(a[1])
                    at = int(a[2]), columns[a[1]]
                    if at in opened:
                        mine.append(c)
                    elif at[0] in rows:
                        out[at] = c
            if kept is not None:
                kept.append(f"{m[1]}>{''.join(mine)}</{p}row>")
        return out
    kept: list = []
    b = cells(few, kept)
    if cells(old) != b:
        raise NotCarried(f"read back, a cell of {title} that wasn't opened was another one")
    return "".join(kept), set(b)


def _first_difference(a, b, at: str = "") -> str:
    if a == b:
        return ""
    if isinstance(a, dict) and isinstance(b, dict):
        return next((_first_difference(a.get(x), b.get(x), f"{at} {x[-1] if isinstance(x, tuple) else x}".strip()) for x in [*a, *b] if a.get(x) != b.get(x)), at)
    return at or "something"


def _ref(r: int, c: int) -> str:
    from openpyxl.utils import get_column_letter
    return f"{get_column_letter(c)}{r}"


# ------------------------------------------------------------------------------------------------ new sheets
def _new_sheets(k: PK.Package, wb) -> bool:
    """Puts an empty sheet into the file for each new one, at its place; whether there were any."""
    there = {s["name"] for s in k.sheets()}
    for at, ws in enumerate(wb._sheets):
        if ws.title in there:
            continue
        if not hasattr(ws, "_cells") or ws._charts or ws._images or ws._pivots or ws.tables:
            raise NotCarried("a new sheet with a chart, a picture or a table")
        part, book = k.free("xl/worksheets/sheet{}.xml"), k.book
        like = k.sheet_part(copied) if (copied := getattr(ws, "_copied_from", None)) in there else None
        margins = [PK.attrs(x[t.start:t.end]) for x in ["".join(PK.split_cells(k.text(like))[::2])] for t in PK.children(x) if t.name == "pageMargins"] if like else []
        margins = "".join("<pageMargins" + "".join(f' {n}="{v}"' for n, v in m.items()) + "/>" for m in margins[:1])      # openpyxl doesn't tell its own default from one that is stated
        k.add(part, f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<worksheet xmlns="{PK.MAIN}" xmlns:r="{PK.REL}"><sheetData/>{margins}</worksheet>', PK.SHEET_CT)
        rid, sheets, xml = k.relate(book, "worksheet", part), k.sheets(), k.text(book)
        block = next(t for t in PK.children(xml) if t.name == "sheets")
        inside, p = xml[block.start:block.end], PK.prefix(xml)
        r = next((n for n, uri in re.findall(r'xmlns:([\w.-]+)="([^"]*)"', xml[slice(*PK.root(xml))] + inside[slice(*PK.root(inside))]) if uri == PK.REL), "")
        tag = f'<{p}sheet name="{PK.quote(ws.title)}" sheetId="{max(int(s["sheetId"] or 0) for s in sheets) + 1}" ' + (f'{r}:id="{rid}"/>' if r else f'xmlns:r="{PK.REL}" r:id="{rid}"/>')
        tags = PK.children(inside)
        cut = tags[at].start if at < len(tags) else tags[-1].end
        xml = xml[:block.start] + inside[:cut] + tag + inside[cut:] + xml[block.end:]
        if at < len(tags):                                          # the sheets after it have moved one on
            def on(m, names):
                for n in names:
                    v = PK.attrs(m[0]).get(n)
                    if v is not None and int(v) >= at:
                        m = (PK.with_attr(m[0], n, int(v) + 1),)
                return m[0]
            xml = re.sub(r"<(?:\w+:)?definedName\s[^<>]*>", lambda m: on(m, ["localSheetId"]), xml)
            xml = re.sub(r"<(?:\w+:)?workbookView\s[^<>]*>", lambda m: on(m, ["activeTab", "firstSheet"]), xml)
        k.write(book, xml)
    return len(there) < len(wb._sheets)


# ------------------------------------------------------------------------------------------------ writing an element
def _xml(tree: tuple, p: str, r: str = "r") -> str:
    name, attrs, text, inside = tree
    a = "".join(f' {_attr_name(k, r)}="{PK.quote(v)}"' for k, v in attrs)
    body = escape(text).replace("\r", "&#13;") + "".join(_xml(x, p, r) for x in inside)
    return f"<{p}{name}{a}>{body}</{p}{name}>" if body else f"<{p}{name}{a}/>"


def _attr_name(k: str, r: str) -> str:
    if not k.startswith("{"):
        return k
    uri, _, name = k[1:].partition("}")
    if uri == PK.REL:
        return f"{r}:{name}"
    if uri.endswith("XML/1998/namespace"):
        return f"xml:{name}"
    raise NotCarried(f"an attribute of another kind ({name})")


def _merge(raw: str, a: tuple, b: tuple, p: str) -> str:
    """The element `raw`, which openpyxl reads as `a`, changed so that it reads as `b`. What openpyxl doesn't know in it stays."""
    if a == b:
        return raw
    if a[0] != b[0]:
        raise NotCarried(f"{a[0]} became {b[0]}")
    start, end = PK.root(raw)
    head = raw[start:end]
    was, now = dict(a[1]), dict(b[1])
    for key in was.keys() | now.keys():
        if was.get(key) != now.get(key):
            head = PK.with_attr(head, _attr_name(key, "r"), now.get(key))
    if head.endswith("/>"):
        if not b[3] and not b[2]:
            return raw[:start] + head + raw[end:]
        head, inside, tail = f"{head[:-2].rstrip()}>", "", f"</{re.match(r'<([^ />]+)', head)[1]}>"
    else:
        cut = raw.rindex("</")
        inside, tail = raw[end:cut], raw[cut:]
    if a[2] != b[2]:
        if a[3] or b[3] or "<" in inside:
            raise NotCarried(f"the text of {a[0]}")
        inside = escape(b[2]).replace("\r", "&#13;")
    if a[3] != b[3]:
        whole = f"<x>{inside}</x>"
        inside = _children(whole, list(a[3]), list(b[3]), p, {n: i for i, n in enumerate(dict.fromkeys(x[0] for x in (*b[3], *a[3])))})[3:-4]
    return raw[:start] + head + inside + tail


def _children(xml: str, a: list, b: list, p: str, order: dict, merge=None) -> str:
    """The children of the outermost element of `xml`, read as the list a, changed to read as b; others stay where they are."""
    merge = merge or _merge
    for name in dict.fromkeys(x[0] for x in (*a, *b)):
        old, new = [x for x in a if x[0] == name], [x for x in b if x[0] == name]
        if old == new:
            continue
        tags = [t for t in PK.children(xml) if t.name == name]
        if len(tags) != len(old):
            raise NotCarried(f"{name} is written in a way meshpool doesn't know")
        texts, out = [xml[t.start:t.end] for t in tags], []
        for op, i1, i2, j1, j2 in SequenceMatcher(None, [repr(x) for x in old], [repr(x) for x in new], autojunk=False).get_opcodes():
            if op == "equal":
                out += texts[i1:i2]
            elif op == "replace" and i2 - i1 == j2 - j1:
                out += [merge(t, x, y, p) for t, x, y in zip(texts[i1:i2], old[i1:i2], new[j1:j2], strict=True)]
            else:
                out += [_xml(y, p) for y in new[j1:j2]]
        if tags:
            for t in reversed(tags):
                xml = xml[:t.start] + ("".join(out) if t is tags[0] else "") + xml[t.end:]
        else:
            xml = _put(xml, name, "".join(out), order)
    return xml


def _in_a_view(xml: str, name: str, x, y, p: str) -> str:
    """openpyxl takes the filter, the margins and the breaks of a custom view for the sheet's own, the last one it meets. What changed there is changed there; "" when
    no view has such an element."""
    views = next((t for t in PK.children(xml) if t.name == "customSheetViews"), None)
    found = [(v.start + t.start, v.start + t.end) for block in [xml[views.start:views.end]] for v in PK.children(block) for t in PK.children(block[v.start:v.end]) if t.name == name] if views else []
    if not found:
        return ""
    if not (x and y) or any(t.name == name for t in PK.children(xml)):
        raise NotCarried(f"the {name} of the sheet and that of a custom view")
    a, b = (views.start + i for i in found[-1])
    return xml[:a] + _merge(xml[a:b], x, y, p) + xml[b:]


def _put(xml: str, name: str, new: str, order: dict) -> str:
    """`new` put among the children of the outermost element where the format wants an element of this name."""
    after = next((t for t in PK.children(xml) if order.get(t.name, 10_000) > order.get(name, 9_999)), None)
    return xml[:after.start] + new + xml[after.start:] if after else PK.append(xml, new)


# ------------------------------------------------------------------------------------------------ styles
class _Styles:
    """The looks of the original's styles part, and new ones added behind them. None gets another number."""

    def __init__(self, k: PK.Package):
        self.k, self.seen, self.known = k, {}, {}
        self.part = k.one(k.book, "styles")
        self.xml = k.text(self.part) if self.part else ""
        self.a = self._own()
        looks = _Looks(self.a)
        for i, style in enumerate(self.a._cell_styles):             # the first of two that look the same
            self.seen.setdefault(looks.key(style), i)

    def _own(self):
        """A workbook with nothing but the original's styles, numbered as they are in the file."""
        from openpyxl import Workbook
        from openpyxl.styles.stylesheet import apply_stylesheet

        class Only:
            def read(_, name):  # noqa: N805
                if not self.part:
                    raise KeyError(name)
                return self.k.read(self.part)
        wb = Workbook()
        apply_stylesheet(Only(), wb)
        return wb

    def number(self, look: tuple) -> int:
        if look not in self.seen:
            self.seen[look] = self._new(look)
        return self.seen[look]

    def _block(self, name: str):
        if not self.xml:
            raise NotCarried("the file has no styles")
        t = next((t for t in PK.children(self.xml) if t.name == name), None)
        return (t, self.xml[t.start:t.end]) if t else (None, "")

    def _add(self, name: str, tree: tuple, known: list | None = None) -> int:
        """The number of this font, fill, border or colour rule's look in its list; added behind the others when it isn't there."""
        t, block = self._block(name)
        if known is not None and tree in known:
            return known.index(tree)
        p = PK.prefix(self.xml)
        n = len(PK.children(block)) if t else 0
        if known is not None and n != len(known):
            raise NotCarried("the styles are written in a way meshpool doesn't know")
        if t:
            block = PK.append(block, _xml(tree, p))
            at = slice(*PK.root(block))
            block = PK.with_attr(block[at], "count", n + 1) + block[at.stop:]
            self.xml = self.xml[:t.start] + block + self.xml[t.end:]
        else:
            self.xml = _put(self.xml, name, f'<{p}{name} count="1">{_xml(tree, p)}</{p}{name}>', _STYLES_ORDER)
        if known is not None:
            known.append(tree)
        return n

    def _new(self, look: tuple) -> int:
        from openpyxl.styles.numbers import BUILTIN_FORMATS_REVERSE
        font, fill, border, code, align, prot, name, pivot, quote = look
        a = self.a
        if "fonts" not in self.known:
            self.known |= {"fonts": [_tree(x.to_tree("font")) for x in a._fonts], "fills": [_tree(x.to_tree()) for x in a._fills], "borders": [_tree(x.to_tree("border")) for x in a._borders]}
        ids = [self._add(n, x, self.known[n]) for n, x in (("fonts", font), ("fills", fill), ("borders", border))]
        formats = {}
        _t, block = self._block("numFmts")
        for t in PK.children(block) if block else ():
            x = PK.attrs(block[t.start:t.end])
            formats[int(x["numFmtId"])] = x.get("formatCode", "")
        fmt = next((i for i, c in formats.items() if c == code), None)
        if fmt is None and BUILTIN_FORMATS_REVERSE.get(code) is not None and BUILTIN_FORMATS_REVERSE[code] not in formats:
            fmt = BUILTIN_FORMATS_REVERSE[code]
        if fmt is None:
            fmt = max([163, *formats]) + 1
            self._add("numFmts", ("numFmt", (("numFmtId", str(fmt)), ("formatCode", code)), "", ()))
        base = self._base(name)
        inside = tuple(x for x in (align, prot) if x[1])
        attrs = [("numFmtId", fmt), ("fontId", ids[0]), ("fillId", ids[1]), ("borderId", ids[2]), ("xfId", base)]
        attrs += [(n, 1) for n, on in (("quotePrefix", quote), ("pivotButton", pivot), ("applyNumberFormat", fmt), ("applyFont", ids[0]), ("applyFill", ids[1]), ("applyBorder", ids[2]),
                                       ("applyAlignment", any(x[0] == "alignment" for x in inside)), ("applyProtection", any(x[0] == "protection" for x in inside))) if on]
        return self._add("cellXfs", ("xf", tuple((n, str(v)) for n, v in attrs), "", inside))

    def _base(self, name) -> int:
        """The number of the named style a look rests on."""
        if isinstance(name, int):
            return name
        names = list(self.a._named_styles.names)
        if name not in names:
            raise NotCarried(f"a new named style ({name})")
        return names.index(name)

    def rule_look(self, tree: tuple) -> int:
        if "dxfs" not in self.known:
            self.known["dxfs"] = [_tree(x.to_tree("dxf")) for x in self.a._differential_styles.styles]
        return self._add("dxfs", tree, self.known["dxfs"])

    def write(self) -> None:
        if self.part and self.xml != self.k.text(self.part):
            self.k.write(self.part, self.xml)


# ------------------------------------------------------------------------------------------------ the differences, written into the parts
_PLAIN = (int, float, str, bool, type(None))
_LOOK_ONLY = object()                                       # the cell shows the same in another look


class _Edit:
    def __init__(self, k: PK.Package, a, b, grown: bool = False, settled: bool = False, did=None, steps=None):
        self.k, self.a, self.b, self.did, self.steps = k, a, b, did or RP.Did({}, set(), []), steps
        self.was = {s["part"]: k.text(s["part"]) for s in k.sheets() if s["kind"] == "worksheet"}
        self.face = _face_of(a, k.bytes({n: "".join(PK.split_cells(x)[::2]).encode() for n, x in self.was.items()}, packed=False) if settled else b"", settled)
        self.want = _face(b)                                # what the new file has to read like
        if grown:                                           # openpyxl counts the open sheet by its place; the one that was open stays open
            self.want["active"] = a._active_sheet_index
        self.la, self.lb = _Looks(a), _Looks(b)
        self.like = all(list(getattr(a, x)) == list(getattr(b, x))[:len(getattr(a, x))] for x in ("_fonts", "_fills", "_borders", "_alignments", "_protections", "_number_formats")) and (
            a._named_styles.names == b._named_styles.names[:len(a._named_styles)])      # the numbers of looks mean the same in both
        self.styles = _Styles(k)
        self.changed: dict[str, set] = {}                   # {sheet: {(row, column)} of another content}
        self.blank: dict[str, set] = {}                     # {sheet: {(row, column)} whose result was taken out}
        self.todo: dict[str, dict] = {}                     # {sheet: {(row, column): content, None or _LOOK_ONLY}}

    def run(self) -> None:
        a, b = self.face, self.want
        for x in ("calc", "lock", "code", "active", "properties"):
            if a[x] != b[x]:
                raise NotCarried(f"the workbook's own settings ({x})")
        for ws in self.b.worksheets:
            self._cells(self.a[ws.title], ws)
        names = {n for (_, n), v in b["names"].items() if v != a["names"].get((_, n))} | {n for _, n in a["names"].keys() - b["names"].keys()}
        tables = {n for ws in self.b.worksheets for n in [t.displayName for t in ws.tables.values()] if a["sheet", ws.title]["tables"].get(n) != b["sheet", ws.title]["tables"].get(n)}
        seeds = {t: self.changed.get(t, set()) | self.did.anew.get(t, set()) for t in self.changed.keys() | self.did.anew.keys()}
        self.blank = rests_on(self.b, seeds, {n.casefold() for n in names | tables} | self.did.names, bool(self.k.changed()))
        self._array_ends()
        for ws in self.b._sheets:
            x, y = a["sheet", ws.title], b["sheet", ws.title]
            for what in ("images", "pivots", "state"):
                if x.get(what) != y.get(what) and what != "state":
                    raise NotCarried(f"{what} on {ws.title}")
            if x["charts"] != y["charts"]:
                self._charts(ws, x["charts"], y["charts"])
            if hasattr(ws, "_cells"):
                self._sheet(ws, x, y)
        self._book(a, b)
        self._chain()
        self.styles.write()

    # ---------------------------------------------------------------- cells
    def _cells(self, was, now) -> None:
        todo, changed = {}, set()
        for at in was._cells.keys() | now._cells.keys():
            x, y = was._cells.get(at), now._cells.get(at)
            if x is not None and y is not None and type(v := x._value) is type(w := y._value) and v == w and type(v) in _PLAIN and x.data_type == y.data_type and (
                    x._style == y._style if self.like else self.la.key(x._style) == self.lb.key(y._style)):
                continue                                    # nearly every cell: the same figure or words in the same look
            p, q = _content(x, self.a.epoch), _content(y, self.b.epoch)
            rich = _rich(y)
            if not self.even(x, y, p, q) or rich is not None and rich != _rich(x):
                changed.add(at)
                todo[at] = q if q is not None else None
            elif self.la.key(getattr(x, "_style", None)) != self.lb.key(getattr(y, "_style", None)):
                todo[at] = _LOOK_ONLY
        if changed:
            self.changed[now.title] = changed
        self.todo[now.title] = todo

    def even(self, x, y, p, q) -> bool:
        """The same content. An empty cell with a link shows, for openpyxl, where the link goes; when that place moved, the cell is still an empty one."""
        if _same(p, q):
            return True
        links = [getattr(c, "hyperlink", None) for c in (x, y)]
        return bool(p and q and p[0] == q[0] == "s" and all(links) and self.steps and p[1] in (links[0].target, links[0].location) and self.steps.text(q[1]) == p[1])

    def _array_ends(self) -> None:
        """The cells an array or a data table filled hold results, no figures of their own: they go when their formula does."""
        for ws in self.b.worksheets:
            old, todo = self.a[ws.title]._cells, self.todo[ws.title]
            for at in list(todo):
                p, q = _content(old.get(at), self.a.epoch), _content(ws._cells.get(at), self.b.epoch)
                if p and p[0] in ("array", "table") and not (q and q[0] == p[0]):
                    for c in _area_cells(old[at].value.ref) - {at}:
                        if c in old and c not in self.changed.get(ws.title, ()):
                            self.blank.setdefault(ws.title, set()).add(c)

    def _sheet(self, ws, a: dict, b: dict) -> None:
        title, part = ws.title, self.k.sheet_part(ws.title)
        todo, blank = self.todo[title], self.blank.get(title, set())
        rest = [x for x in ("islands", "columns", "rows", "links", "comments", "colours", "tables") if a[x] != b[x]]
        if not (todo or blank or rest):
            return
        xml = self.k.text(part)
        found = re.search(r"<((?:[\w.-]+:)?)sheetData(?:\s[^<>]*)?(?:/>|>)", xml)
        if not found:
            raise NotCarried(f"{title} has no cells in it")
        p, start = found[1], found.end()
        end = start if found[0].endswith("/>") else xml.index(f"</{p}sheetData>", start)
        opened, tail = (f"{found[0][:-2].rstrip()}>", f"</{p}sheetData>" + xml[end:]) if found[0].endswith("/>") else (found[0], xml[end:])
        data = xml[start:end]
        if todo or blank or "rows" in rest:
            data = self._data(ws, data, p, todo, blank, {r: (a["rows"].get(r), b["rows"].get(r)) for r in a["rows"].keys() | b["rows"].keys() if a["rows"].get(r) != b["rows"].get(r)})
        if data:
            around = xml[:found.start()] + opened + "\0" + tail
        else:
            around = xml[:found.start()] + found[0] + (xml[start:end] + tail if not found[0].endswith("/>") else xml[end:])
        around = self._around(ws, around, p, a, b, rest, part)
        self.k.write(part, around.replace("\0", data, 1))

    def _data(self, ws, data: str, p: str, todo: dict, blank: set, rows: dict) -> str:
        if "<!" in data or "<?" in data:
            raise NotCarried("remarks among the cells")
        old, new = self.a[ws.title], ws
        split = self._shared(ws.title, data, p, todo)               # shared formulas whose first cell changes: each writes its own
        by_row: dict[int, dict] = {}
        for at in {*todo, *blank, *split}:
            by_row.setdefault(at[0], {})[at[1]] = None
        waiting = sorted(by_row.keys() | rows.keys())
        row_rx = re.compile(rf"<{p}row(\s[^<>]*?)?(?:/>|>(.*?)</{p}row>)", re.S)
        out, pos, last, i = [], 0, 0, 0

        def cell(at, attrs, inner):
            return self._cell(p, at, attrs, inner, todo.get(at, 0), at in blank, at in split, old._cells.get(at), new._cells.get(at))

        def fresh(r):
            cells = "".join(x for c in sorted(by_row.get(r, ())) if (x := cell((r, c), "", None)))
            head = self._row_head(f'<{p}row r="{r}">', rows.get(r))
            return f"{head}{cells}</{p}row>" if cells else f"{head[:-1]}/>" if head != f'<{p}row r="{r}">' else ""
        for m in row_rx.finditer(data):
            said = _said(m[1] or "")
            r = int(said) if said else last + 1
            if r <= last:
                raise NotCarried("the rows stand out of order")
            last = r
            while i < len(waiting) and waiting[i] < r:
                out += [data[pos:m.start()], fresh(waiting[i])]
                pos, i = m.start(), i + 1
            if i < len(waiting) and waiting[i] == r:
                i += 1
                out += [data[pos:m.start()], self._row(p, r, m, by_row.get(r, {}), rows.get(r), cell)]
                pos = m.end()
            elif not said and waiting:                              # a row without a number is counted from the one before
                out += [data[pos:m.start()], f'<{p}row r="{r}"' + m[0][len(p) + 4:]]
                pos = m.end()
        out.append(data[pos:])
        return "".join(out + [fresh(r) for r in waiting[i:]])

    def _row(self, p: str, r: int, m, cells: dict, dims, cell) -> str:
        head = f"<{p}row{m[1] or ''}>"
        if not _said(m[1] or ""):
            head = PK.with_attr(head, "r", r)
        head = self._row_head(head, dims)
        inside, out, pos, last = m[2] or "", [], 0, 0
        waiting, i = sorted(cells), 0
        for c in re.finditer(rf"<{p}c(\s[^<>]*?)?(?:/>|>(.*?)</{p}c>)", inside, re.S):
            said = _said(c[1] or "")
            col = (_COLUMNS.get(said.rstrip("0123456789")) or _place(said)[1]) if said else last + 1
            if col <= last:
                raise NotCarried("the cells of a row stand out of order")
            last = col
            while i < len(waiting) and waiting[i] < col:
                out += [inside[pos:c.start()], cell((r, waiting[i]), "", None)]
                pos, i = c.start(), i + 1
            if i < len(waiting) and waiting[i] == col:
                i += 1
                out += [inside[pos:c.start()], cell((r, col), c[1] or "", c[2])]
                pos = c.end()
            elif not said:
                out += [inside[pos:c.start()], f'<{p}c r="{_ref(r, col)}"' + c[0][len(p) + 2:]]
                pos = c.end()
        out.append(inside[pos:])
        body = "".join(out + [cell((r, c), "", None) for c in waiting[i:]])
        spans = PK.attrs(head).get("spans", "")
        if cells and re.fullmatch(r"\d+:\d+", spans):
            lo, hi = map(int, spans.split(":"))
            if min(cells) < lo or max(cells) > hi:
                head = PK.with_attr(head, "spans", f"{min(lo, *cells)}:{max(hi, *cells)}")
        return f"{head}{body}</{p}row>" if body else f"{head[:-1]}/>"

    def _row_head(self, head: str, dims) -> str:
        if dims is None:
            return head
        was, now = (d or ({}, None) for d in dims)
        for key in was[0].keys() | now[0].keys():
            x, y = was[0].get(key), now[0].get(key)
            if (x or None) != (y or None) or key == "ht" and x != y:
                head = PK.with_attr(head, key, None if y in (None, False) or y == 0 and key != "ht" else 1 if y is True else _figure(y))
                if key == "ht":
                    head = PK.with_attr(head, "customHeight", None if y is None else 1)
        if was[1] != now[1]:
            head = PK.with_attr(PK.with_attr(head, "s", None if now[1] is None else self.styles.number(now[1])), "customFormat", None if now[1] is None else 1)
        return head

    def _cell(self, p: str, at, attrs: str, inner, want, blank: bool, split: bool, was, now) -> str:
        """The XML of one cell. want: its new content, None for none, _LOOK_ONLY, or 0 when only its result or the way its formula is written changes."""
        tag = f"<{p}c{attrs or ''}>"
        if not _said(attrs or ""):
            tag = PK.with_attr(tag, "r", _ref(*at))
        look = self.lb.key(getattr(now, "_style", None))
        if want != 0 and look != self.la.key(getattr(was, "_style", None)):
            n = self.styles.number(look)
            tag = PK.with_attr(tag, "s", n if n else None)
        inner = inner or ""
        if want == 0 or want is _LOOK_ONLY:
            if split:
                inner = self._formula(p, _content(now, self.b.epoch)) + re.sub(rf"<{p}f(?:\s[^<>]*)?(?:/>|>.*?</{p}f>)", "", inner, flags=re.S)
            if blank:
                has_formula = f"<{p}f" in inner
                inner = re.sub(rf"\s*<{p}v(?:\s[^<>]*)?(?:/>|>.*?</{p}v>)", f"<{p}v/>" if has_formula else "", inner, flags=re.S)
                tag = PK.with_attr(tag, "t", None)
            return f"{tag}{inner}</{p}c>" if inner or blank else f"{tag[:-1]}/>"
        a, b = _content(was, self.a.epoch), want
        rest = re.sub(rf"<{p}(f|v|is)(?:\s[^<>]*)?(?:/>|>.*?</{p}\1>)", "", inner, flags=re.S).strip()
        for x in ("t", "vm", *(() if a and b and a[0] == b[0] == "array" else ("cm",))):
            tag = PK.with_attr(tag, x, None)
        if b is None:
            held = {x for x in PK.attrs(tag) if x != "r"}
            return f"{tag[:-1]}/>" if held else ""
        kind, body = self._body(p, b, now)
        return f"{PK.with_attr(tag, 't', kind)}{body}{rest}</{p}c>"

    def _body(self, p: str, content: tuple, cell) -> tuple:
        kind, v = content[0], content[1]
        if kind in ("f", "array", "table"):
            return None, self._formula(p, content) + f"<{p}v/>"
        if kind == "b":
            return "b", f"<{p}v>{int(v)}</{p}v>"
        if kind == "e":
            return "e", f"<{p}v>{escape(v)}</{p}v>"
        if kind in ("n", "d"):
            return None, f"<{p}v>{_figure(v)}</{p}v>"
        rich = _rich(cell)
        if rich is not None:
            return "inlineStr", _xml(rich, p)
        keep = ' xml:space="preserve"' if v != v.strip() or "\n" in v or "  " in v else ""
        return "inlineStr", f"<{p}is><{p}t{keep}>{escape(v).replace(chr(13), '&#13;')}</{p}t></{p}is>"

    @staticmethod
    def _formula(p: str, content) -> str:
        if not content or content[0] not in ("f", "array", "table"):
            raise NotCarried("a formula of another kind")
        if content[0] == "f":
            return f"<{p}f>{escape(content[1][1:])}</{p}f>"
        if content[0] == "array":
            return f'<{p}f t="array" ref="{content[1]}">{escape(content[2].removeprefix("="))}</{p}f>'
        return f"<{p}f" + "".join(f' {k}="{PK.quote(v)}"' for k, v in content[1] if v != "None") + "/>"

    def _shared(self, title: str, data: str, p: str, todo: dict) -> set:
        """The cells that share the formula of a cell that changes: they lean on its text, so each gets its own."""
        members, first = {}, {}
        if 't="shared"' not in data and "t='shared'" not in data:
            return set()
        for m in re.finditer(rf"<{p}c(\s[^<>]*?)?>\s*<{p}f(\s[^<>]*?)(/>|>([^<]*)<)", data):
            f, c = PK.attrs(m[2]), PK.attrs(m[1] or "")
            if f.get("t") != "shared":
                continue
            if "r" not in c:
                raise NotCarried("shared formulas in cells without an address")
            at = _place(c["r"])
            members.setdefault(f.get("si"), set()).add(at)
            if m[4]:
                if f.get("si") in first and first[f.get("si")] != at:
                    raise NotCarried("shared formulas that are numbered twice")
                first[f.get("si")] = at
        return {c for si, at in first.items() if at in todo and todo[at] is not _LOOK_ONLY for c in members[si] if c not in todo or todo[c] is _LOOK_ONLY}

    # ---------------------------------------------------------------- beside the cells
    def _around(self, ws, xml: str, p: str, a: dict, b: dict, rest: list, part: str) -> str:
        """The sheet's part without its cells, with what changed beside them."""
        if "islands" in rest:
            for name in dict.fromkeys((*a["islands"], *b["islands"])):
                x, y = a["islands"].get(name), b["islands"].get(name)
                if x == y:
                    continue
                if name == "mergeCells":
                    xml = self._merges(xml, y, p)
                    continue
                there = any(t.name == name for t in PK.children(xml))
                xml = _in_a_view(xml, name, x, y, p) or _children(xml, [x] if x and there else [], [y] if y else [], p, _ORDER)
        if "columns" in rest:
            xml = self._cols(xml, a["columns"], b["columns"], p)
        if "colours" in rest:
            xml = _children(xml, self._rules(self.a[ws.title]), self._rules(ws), p, _ORDER)
        if "links" in rest:
            xml = self._hyperlinks(xml, a["links"], b["links"], p, part)
        if "comments" in rest:
            xml = self._notes(ws, xml, a["comments"], b["comments"], p, part)
        if "tables" in rest:
            xml = self._tables(ws, xml, a["tables"], b["tables"], part)
        fresh = [at for at, x in self.todo[ws.title].items() if x is not None and x is not _LOOK_ONLY]
        size = next((t for t in PK.children(xml) if t.name == "dimension"), None)
        if size and fresh:                                          # the size of the sheet, when a cell lies outside of it
            from openpyxl.utils.cell import range_boundaries
            tag = xml[size.start:size.end]
            c0, r0, c1, r1 = range_boundaries(PK.attrs(tag).get("ref") or "A1")
            box = (min([r0, *(r for r, _ in fresh)]), min([c0, *(c for _, c in fresh)]), max([r1, *(r for r, _ in fresh)]), max([c1, *(c for _, c in fresh)]))
            if box != (r0, c0, r1, c1):
                xml = xml[:size.start] + PK.with_attr(tag, "ref", f"{_ref(*box[:2])}:{_ref(*box[2:])}") + xml[size.end:]
        return xml

    @staticmethod
    def _merges(xml: str, now, p: str) -> str:
        want = [dict(x[1])["ref"] for x in now[3]] if now else []
        t = next((t for t in PK.children(xml) if t.name == "mergeCells"), None)
        if t is None:
            return _put(xml, "mergeCells", f'<{p}mergeCells count="{len(want)}">' + "".join(f'<{p}mergeCell ref="{r}"/>' for r in want) + f"</{p}mergeCells>", _ORDER)
        block, there = xml[t.start:t.end], set()
        for x in reversed(PK.children(block)):
            ref = PK.attrs(block[x.start:x.end]).get("ref", "").replace("$", "")
            if ref in want:
                there.add(ref)
            else:
                block = block[:x.start] + block[x.end:]
        for r in want:
            if r not in there:
                block = PK.append(block, f'<{p}mergeCell ref="{r}"/>')
        at = PK.root(block)[1]
        return xml[:t.start] + (PK.with_attr(block[:at], "count", len(want)) + block[at:] if want else "") + xml[t.end:]

    def _cols(self, xml: str, was: list, now: list, p: str) -> str:
        """Widths and folding: each column that differs gets its own entry, the others keep theirs."""
        def at(runs, c):
            return next((r[2:] for r in runs if r[0] <= c <= r[1]), [{}, None])
        edges = sorted({x for a, b, *_ in (*was, *now) for x in (a, b + 1)})
        t = next((t for t in PK.children(xml) if t.name == "cols"), None)
        block = xml[t.start:t.end] if t else f"<{p}cols></{p}cols>"
        old = [(int(x["min"]), int(x["max"]), block[y.start:y.end]) for y in PK.children(block) for x in [PK.attrs(block[y.start:y.end])]]
        for lo, hi in zip(edges, edges[1:], strict=False):
            (x, look_x), (y, look_y) = at(was, lo), at(now, lo)
            if (x, look_x) == (y, look_y):
                continue
            out, free = [], lo
            for a, b, tag in sorted(old):
                if b < lo or a > hi - 1:
                    out.append((a, b, tag))
                    continue
                if a < lo:
                    out.append((a, lo - 1, PK.with_attr(tag, "max", lo - 1)))
                if free < a:
                    out.append((free, a - 1, ""))
                out.append((max(a, lo), min(b, hi - 1), tag))
                free = min(b, hi - 1) + 1
                if b > hi - 1:
                    out.append((hi, b, PK.with_attr(tag, "min", hi)))
            if free < hi:
                out.append((free, hi - 1, ""))
            old = []
            for a, b, tag in sorted(out):
                if lo <= a and b < hi:
                    tag = tag or f"<{p}col/>"
                    for key in x.keys() | y.keys():
                        if x.get(key) != y.get(key):
                            v = y.get(key)
                            tag = PK.with_attr(tag, key, None if not v else 1 if v is True else _figure(v))
                            if key == "width":
                                tag = PK.with_attr(tag, "customWidth", 1 if v else None)
                    if look_x != look_y:
                        tag = PK.with_attr(tag, "style", None if look_y is None else self.styles.number(look_y))
                    tag = PK.with_attr(PK.with_attr(tag, "min", a), "max", b)
                    if not PK.attrs(tag).keys() - {"min", "max"}:
                        continue
                old.append((a, b, tag))
        block = f"<{p}cols>" + "".join(tag for *_, tag in sorted(old)) + f"</{p}cols>" if old else ""
        return xml[:t.start] + block + xml[t.end:] if t else _put(xml, "cols", block, _ORDER) if block else xml

    def _rules(self, ws) -> list:
        out = []
        for cf in ws.conditional_formatting:
            rules = []
            for r in cf.rules:
                tree, look = _rule(r, ws.parent)
                rules.append((tree[0], tuple(sorted((*tree[1], *(() if look is None else (("dxfId", str(self.styles.rule_look(look))),))))), *tree[2:]))
            out.append(("conditionalFormatting", (("sqref", str(cf.sqref)),), "", tuple(rules)))
        return out

    def _hyperlinks(self, xml: str, was: dict, now: dict, p: str, part: str) -> str:
        t = next((t for t in PK.children(xml) if t.name == "hyperlinks"), None)
        block = xml[t.start:t.end] if t else f"<{p}hyperlinks></{p}hyperlinks>"
        for ref in was.keys() | now.keys():
            if was.get(ref) == now.get(ref):
                continue
            there = next((x for x in PK.children(block) if PK.attrs(block[x.start:x.end]).get("ref") == ref), None)
            if ref in was and there is None:
                raise NotCarried(f"the link in {ref}")
            new = ""
            if ref in now:
                place, tip, shown, target = now[ref]
                if ref in was and target != was[ref][3] or ref not in was:
                    new = f'<{p}hyperlink ref="{ref}"' + (f' xmlns:r="{PK.REL}" r:id="{self.k.relate(part, "hyperlink", target, external=True)}"' if target else "") + "/>"
                else:
                    new = block[there.start:there.end]
                for key, v in (("location", place), ("tooltip", tip), ("display", shown)):
                    new = PK.with_attr(new, key, v)
            block = block[:there.start] + new + block[there.end:] if there else PK.append(block, new)
        if not PK.children(block):
            block = ""
        return xml[:t.start] + block + xml[t.end:] if t else _put(xml, "hyperlinks", block, _ORDER)

    def _notes(self, ws, xml: str, was: dict, now: dict, p: str, part: str) -> str:
        """Comments: the text goes into the sheet's comments part, the box it is shown in into the drawing that belongs to it."""
        k, moved = self.k, {r for r in was.keys() | now.keys() if was.get(r) != now.get(r)}
        for r in k.related(part).values():
            if r.kind == "threadedComment" and any(x.casefold() == ref.casefold() for ref in moved for x in re.findall(r'<(?:\w+:)?threadedComment\s[^<>]*\bref="([^"]*)"', k.text(r.to))):
                raise NotCarried("a comment with replies")
        notes = k.one(part, "comments")
        if not notes:
            notes = k.free("xl/comments{}.xml")
            k.add(notes, f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<comments xmlns="{PK.MAIN}"><authors></authors><commentList></commentList></comments>',
                  "application/vnd.openxmlformats-officedocument.spreadsheetml.comments+xml")
            k.relate(part, "comments", notes)
        legacy = next((t for t in PK.children(xml) if t.name == "legacyDrawing"), None)
        if legacy:
            rid = next(v for key, v in PK.attrs(xml[legacy.start:legacy.end]).items() if key.endswith(":id"))
            boxes = k.related(part)[rid].to
        else:
            boxes = k.free("xl/drawings/vmlDrawing{}.vml")
            k.add(boxes, '<xml xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:office" xmlns:x="urn:schemas-microsoft-com:office:excel"></xml>',
                  "application/vnd.openxmlformats-officedocument.vmlDrawing")
            xml = _put(xml, "legacyDrawing", f'<{p}legacyDrawing xmlns:r="{PK.REL}" r:id="{k.relate(part, "vmlDrawing", boxes)}"/>', _ORDER)
        text, vml = k.text(notes), k.text(boxes)
        q = PK.prefix(text)
        for ref in sorted(moved, key=_place):
            parts = {t.name: t for t in PK.children(text)}
            block = text[parts["commentList"].start:parts["commentList"].end]
            there = next((t for t in PK.children(block) if PK.attrs(block[t.start:t.end].partition(">")[0] + ">").get("ref") == ref), None)
            new = ""
            if ref in now:
                say, author = now[ref]
                who = text[parts["authors"].start:parts["authors"].end]
                names = [re.sub(r"<[^>]*>", "", who[t.start:t.end]) for t in PK.children(who)]
                if escape(author) not in names:
                    who, names = PK.append(who, f"<{q}author>{escape(author)}</{q}author>"), [*names, escape(author)]
                keep = ' xml:space="preserve"' if say != say.strip() or "\n" in say else ""
                new = f'<{q}comment ref="{ref}" authorId="{names.index(escape(author))}"><{q}text><{q}t{keep}>{escape(say)}</{q}t></{q}text></{q}comment>'
            else:
                who = text[parts["authors"].start:parts["authors"].end]
            block = block[:there.start] + new + block[there.end:] if there else PK.append(block, new)
            text = text[:parts["authors"].start] + who + text[parts["authors"].end:parts["commentList"].start] + block + text[parts["commentList"].end:]
            box = _box_of(vml, *_place(ref))
            if ref not in now and box:
                vml = vml[:box[0]] + vml[box[1]:]
            elif ref in now and not box:
                vml = _with_box(vml, *_place(ref), ws[ref].comment)
        k.write(notes, text)
        k.write(boxes, vml)
        return xml

    def _tables(self, ws, xml: str, was: dict, now: dict, part: str) -> str:
        if now.keys() - was.keys():
            raise NotCarried("a table was made")
        parts = {PK.attrs(x[slice(*PK.root(x))]).get("displayName"): (rid, r.to, x) for rid, r in self.k.related(part).items() if r.kind == "table" for x in [self.k.text(r.to)]}
        for name in was:
            if was[name] == now.get(name):
                continue
            rid, to, old = parts[name]
            columns = [{dict(c[1])["id"] for x in t[3] if x[0] == "tableColumns" for c in x[3]} if t else set() for t in (was[name], now.get(name))]
            if columns[0] != columns[1]:
                number = PK.attrs(old[slice(*PK.root(old))]).get("id")
                for n in self.k.names():
                    if n.lower().startswith("xl/slicercaches/"):
                        for m in re.finditer(r"<(?:[\w.-]+:)?tableSlicerCache\s[^<>]*>", self.k.text(n)):
                            x = PK.attrs(m[0])
                            if x.get("tableId") == number and x.get("column") in columns[0] - columns[1]:
                                raise NotCarried(f"a slicer filters the table {name} by a column that was deleted")
                if self.k.one(to, "queryTable"):
                    raise NotCarried(f"the table {name} is filled by a query, which has a list of its columns")
            if name in now:
                self.k.write(to, _merge(old, was[name], now[name], PK.prefix(old)))
                continue
            RP.remove(self.k, to)
            self.k.unlink(part, {rid})
            block = next(t for t in PK.children(xml) if t.name == "tableParts")
            left = re.sub(rf"""<(?:[\w.-]+:)?tablePart\s[^<>]*:id=["']{re.escape(rid)}["'][^<>]*/>""", "", xml[block.start:block.end])
            n = len(PK.children(left))
            end = PK.root(left)[1]
            xml = xml[:block.start] + (PK.with_attr(left[:end], "count", n) + left[end:] if n else "") + xml[block.end:]
        return xml

    def _charts(self, ws, was: list, now: list) -> None:
        """A chart that reads other cells now, and one with a series more. Anything else about a chart is not known here."""
        from openpyxl.drawing.spreadsheet_drawing import SpreadsheetDrawing
        from openpyxl.xml.functions import fromstring
        drawing = self.k.one(self.k.sheet_part(ws.title), "drawing")
        rels = self.k.related(drawing) if drawing else {}
        parts = [rels[r.id].to for r in SpreadsheetDrawing.from_tree(fromstring(self.k.read(drawing)))._chart_rels] if drawing else []
        if len(was) != len(now) or len(parts) != len(was):
            raise NotCarried(f"charts on {ws.title}")
        for i, (part, (at, x), (to, y)) in enumerate(zip(parts, was, now, strict=True)):
            if at != to:
                raise NotCarried(f"a chart on {ws.title} moved")
            other: dict = {}
            there = _count_series(x)
            new = there and _count_series(y) > there
            if new:
                y = _first_series(y, there)
            _pairs(x, y, other)
            if other:
                def sub(m, other=other):
                    from html import unescape
                    f = unescape(m[3])
                    if f not in other:
                        return m[0]
                    p = re.escape(m[1])
                    return f"<{m[1]}{m[2]}><{m[1]}f>{escape(other[f])}</{m[1]}f>" + re.sub(rf"<{p}(numCache|strCache|multiLvlStrCache)>.*?</{p}\1>", "", m[4], flags=re.S) + f"</{m[1]}{m[2]}>"
                self.k.write(part, re.sub(r"<((?:\w+:)?)(numRef|strRef|multiLvlStrRef)>\s*<(?:\w+:)?f>([^<]*)</(?:\w+:)?f>(.*?)</\1\2>", sub, self.k.text(part), flags=re.S))
            if new:
                self.k.write(part, _more_series(self.k.text(part), ws._charts[i], there))

    # ---------------------------------------------------------------- the workbook
    def _book(self, a: dict, b: dict) -> None:
        k, xml = self.k, self.k.text(self.k.book)
        p = PK.prefix(xml)
        for ws in self.b._sheets:
            state = b["sheet", ws.title]["state"]
            if a["sheet", ws.title]["state"] != state:
                xml = re.sub(r"<(?:\w+:)?sheet\s[^<>]*>", lambda m, t=ws.title, s=state: PK.with_attr(m[0], "state", None if s == "visible" else s) if PK.attrs(m[0]).get("name") == t else m[0], xml)
        was, now = a["names"], b["names"]
        if was != now:
            t = next((t for t in PK.children(xml) if t.name == "definedNames"), None)
            block = xml[t.start:t.end] if t else f"<{p}definedNames></{p}definedNames>"
            for key in dict.fromkeys((*was, *now)):
                if was.get(key) == now.get(key):
                    continue
                place, name = key

                def its(x, block=block, name=name, place=place):
                    at = PK.attrs(block[x.start:x.end].partition(">")[0] + ">")
                    return at.get("name", "").casefold() == name.casefold() and at.get("localSheetId") == (None if place is None else str(place))
                there = next((x for x in PK.children(block) if its(x)), None)
                if there is None and key in was:
                    if name == "_xlnm._FilterDatabase":
                        continue
                    raise NotCarried(f"the name {name}")
                new = ""
                if key in now:
                    head = block[there.start:there.end].partition(">")[0] + ">" if there else f'<{p}definedName name="{PK.quote(name)}"' + ("" if place is None else f' localSheetId="{place}"') + (' hidden="1"' if now[key][1] else "") + ">"
                    new = f"{head}{escape(str(now[key][0]))}</{p}definedName>"
                block = block[:there.start] + new + block[there.end:] if there else PK.append(block, new)
            block = block if PK.children(block) else ""
            xml = xml[:t.start] + block + xml[t.end:] if t else _put(xml, "definedNames", block, _BOOK_ORDER) if block else xml
        k.write(k.book, xml)

    def _chain(self) -> None:
        """The order Excel calculates in: a cell that holds no formula any more may not stand in it."""
        part = self.k.one(self.k.book, "calcChain")
        gone: dict = {}
        for i, s in enumerate(self.k.sheets(), 1):
            for at in self.changed.get(s["name"], ()):
                x, y = (_content(w[s["name"]]._cells.get(at), w.epoch) for w in (self.a, self.b))
                if x and x[0] in ("f", "array", "table") and not (y and y[0] in ("f", "array", "table")):
                    for n in {str(i), s["sheetId"]}:
                        gone.setdefault(_ref(*at), set()).add(n)
        if not part or not gone:
            return
        xml, out, pos, sheet, named, left = self.k.text(part), [], 0, "", "", 0
        for t in PK.children(xml):
            tag = xml[t.start:t.end]
            a = PK.attrs(tag)
            sheet = a.get("i", sheet)
            if sheet in gone.get(a.get("r"), ()):
                out += [xml[pos:t.start]]
            else:                                                   # an entry without a sheet goes by the one before it
                out += [xml[pos:t.start], tag if named == sheet or "i" in a else PK.with_attr(tag, "i", sheet)]
                named, left = sheet, left + 1
            pos = t.end
        if left:
            self.k.write(part, "".join([*out, xml[pos:]]))
        else:
            self.k.unrelate(self.k.book, part)
            self.k.remove(part)


# ------------------------------------------------------------------------------------------------ a chart with one series more
def _count_series(t: tuple) -> int:
    return sum(1 if x[0] == "ser" else _count_series(x) for x in t[3])


def _rank(ser: tuple) -> int:
    return next(int(dict(x[1])["val"]) for x in ser[3] if x[0] == "idx")


def _first_series(t: tuple, n: int) -> tuple:
    """The chart without the series numbered after the first n: a new one always gets a number after those there are."""
    return (*t[:3], tuple(x if x[0] == "ser" else _first_series(x, n) for x in t[3] if x[0] != "ser" or _rank(x) < n))


def _more_series(xml: str, chart, there: int) -> str:
    """The chart's own XML with the series put in that the chart in memory has more: each behind the one it follows there. The rest of the text stays."""
    from lxml import etree
    tree = etree.fromstring(_bytes_of(chart._write()))
    every = [x for x in tree.iter(f"{{{_C}}}ser")]
    number = {id(x): int(x.find(f"{{{_C}}}idx").get("val")) for x in every}
    new = {id(x) for x in sorted(every, key=lambda x: number[id(x)])[there:]}

    def reads(text) -> tuple:
        from html import unescape
        return tuple(unescape(f) for f in re.findall(r"<(?:[\w.-]+:)?f(?:\s[^<>]*)?>([^<]*)<", re.sub(r"<((?:[\w.-]+:)?)extLst>.*?</\1extLst>", "", text, flags=re.S)))
    for x in every:
        if id(x) not in new:
            continue
        before, after = x.getprevious(), x.getnext()
        beside = next(((y, behind) for y, behind in ((before, True), (after, False)) if y is not None and y.tag == x.tag), None)
        found = [m for m in RP._SER.finditer(xml) if beside and reads(m[0]) == reads(etree.tostring(beside[0]).decode())]
        if len(found) != 1:
            raise NotCarried("a chart was changed")
        m, p = found[0], found[0][1]
        for name in ("idx", "order"):
            used = [int(v) for v in re.findall(rf'<(?:[\w.-]+:)?{name}\s+val="(\d+)"', xml)]
            x.find(f"{{{_C}}}{name}").set("val", str(max(used) + 1))
        at = m.end() if beside[1] else m.start()
        xml = xml[:at] + _ser_xml(x, p) + xml[at:]
    return xml


_C, _A = "http://schemas.openxmlformats.org/drawingml/2006/chart", "http://schemas.openxmlformats.org/drawingml/2006/main"


def _bytes_of(el) -> bytes:
    from openpyxl.xml.functions import tostring
    data = tostring(el)
    return data if isinstance(data, bytes) else data.encode()


def _ser_xml(el, p: str) -> str:
    """A series as text, in the prefix the chart's own parts are written with."""
    def one(x, top=False):
        uri, _, name = x.tag[1:].partition("}")
        if uri not in (_C, _A):
            raise NotCarried("a chart was changed")
        tag = (p if uri == _C else "a:") + name
        a = (f' xmlns:a="{_A}"' if top else "") + "".join(f' {k}="{PK.quote(v)}"' for k, v in x.attrib.items() if not k.startswith("{"))
        body = escape(x.text or "") + "".join(one(y) for y in x if isinstance(y.tag, str) and y.tag.rpartition("}")[2] not in ("numCache", "strCache", "multiLvlStrCache"))
        return f"<{tag}{a}>{body}</{tag}>" if body else f"<{tag}{a}/>"
    return one(el, True)


def _pairs(x: tuple, y: tuple, out: dict) -> None:
    """Where two readings of a chart differ in nothing but the cells they name: {old: new}."""
    if x == y:
        return
    if x[0] != y[0] or x[1] != y[1] or len(x[3]) != len(y[3]) or x[2] != y[2] and x[0] != "f":
        raise NotCarried("a chart was changed")
    if x[2] != y[2] and out.setdefault(x[2], y[2]) != y[2]:
        raise NotCarried("a chart whose ranges went different ways")
    for p, q in zip(x[3], y[3], strict=True):
        _pairs(p, q, out)


# ------------------------------------------------------------------------------------------------ ranges that grew
def _grown(k: PK.Package, a, wb, ed) -> list[str]:
    """A chart over three regions shows the fourth one that came in behind them as well. openpyxl's charts, names and rules were made longer in memory; a small chart, a colour rule or a
    drop-down of a newer Excel over the same cells follows them. Taken over only where the lines it would take in were really filled."""
    if not ed.changed:
        return []
    from meshpool_harness import xl_offers
    offers: list = []
    for s in k.sheets() if getattr(wb, "_mh_longer", None) else ():
        if s["kind"] == "worksheet" and ":dataValidation" in (xml := k.text(s["part"])):
            xml, more = xl_offers.newer(wb, s["name"], xml)
            offers += more
            k.write(s["part"], xml)
    seen: dict = {}                                                 # (sheet, axis): {(first, last): {(first now, last now)}}

    def spans(text, host):
        return [((XR._sheet_of(m) or host or "").casefold(), XR._box(m[0].rpartition("!")[2])) for m in XR._REFS.finditer(str(text or "")) if not m["skip"] and m["r2"]]

    def learn(x, y, host):
        p, q = (spans(x, host), spans(y, host)) if x != y else ((), ())
        for (s, was), (t, now) in zip(p, q, strict=False) if len(p) == len(q) else ():
            for axis, i in (("col", 0), ("row", 1)):
                if s == t and was[1 - i::2] == now[1 - i::2] and now[i + 2] > was[i + 2] > was[i]:
                    seen.setdefault((s, axis), {}).setdefault((was[i], was[i + 2]), set()).add((now[i], now[i + 2]))
    for title, cells in ed.changed.items():
        for at in cells:
            x, y = (_content(w[title]._cells.get(at), w.epoch) for w in (a, wb))
            if x and y and x[0] == y[0] == "f":
                learn(x[1], y[1], title)
    for key, (text, _) in ed.want["names"].items():
        learn(ed.face["names"].get(key, ("",))[0], text, None)
    for (_, _, x), (_, _, y) in zip(XR._all_charts(a), XR._all_charts(wb), strict=False):
        for f, g in zip(XR._chart_refs(x), XR._chart_refs(y), strict=False):
            learn(f.f, g.f, None)
    for ws in wb.worksheets:
        x, y = (w[ws.title].conditional_formatting for w in (a, wb))
        for f, g in zip(x, y, strict=False):
            learn(str(f.sqref), str(g.sqref), ws.title)
    if not seen:
        return offers

    def longer(text, host):
        def sub(m):
            if m["skip"] or not m["r2"]:
                return m[0]
            title = (XR._sheet_of(m) or host or "").casefold()
            box = list(XR._box(m[0].rpartition("!")[2]))
            for axis, i in (("col", 0), ("row", 1)):
                known = seen.get((title, axis), {})
                same = known.get((box[i], box[i + 2])) or {(box[i], z) for (lo, hi), them in known.items() if hi == box[i + 2] for y, z in them if y == lo and box[i] < hi}
                if len(same) != 1:
                    continue
                lo, hi = next(iter(same))
                new = {(r, c) for t, cells in ed.changed.items() if t.casefold() == title for r, c in cells}
                if {x[1 - i] for x in new if box[1 - i] <= x[i] <= box[3 - i]} >= set(range(box[i + 2] + 1, hi + 1)):
                    box[i], box[i + 2] = lo, hi
            marks = [("$" * m[c].startswith("$"), m[r]) for c, r in (("c1", "a1"), ("c2", "a2"))]
            out = ":".join(f"{p}{_ref(1, c)[:-1]}{q}{r}" for (p, q), (c, r) in zip(marks, (box[:2], box[2:]), strict=True))
            return (m["sheet"] or "") + out
        return XR._REFS.sub(sub, text)
    RP.widen(k, [(s["name"], s["part"]) for s in k.sheets() if s["kind"] == "worksheet"], longer, _unread_charts(k))
    said = offers                                                   # a box that shows the last period still does
    ends = {(s, axis, hi) for (s, axis), them in seen.items() for _, hi in them}
    for s in k.sheets():
        for part in {k.one(s["part"], "drawing")} - {""} if s["part"] in k else ():
            for link in re.findall(r'\stextlink="([^"]+)"', k.text(part)):
                m = XR._REFS.fullmatch(link.replace("&apos;", "'").replace("&amp;", "&"))
                if m and m["r1"] and not m["r2"]:
                    t = (XR._sheet_of(m) or s["name"]).casefold()
                    if (t, "col", XR._number(m["c1"])) in ends or (t, "row", int(m["r1"])) in ends:
                        said.append(f"a text box on {s['name']} still shows {link.replace('$', '')}, which was the last one before")
    return said


def _unread_charts(k: PK.Package) -> list[str]:
    """The charts openpyxl can't read: those of Excel 2016 and what it gives up on."""
    from openpyxl.chart.reader import read_chart
    from openpyxl.chart.chartspace import ChartSpace
    from openpyxl.xml.functions import fromstring
    out = []
    for n in k.names():
        if re.match(r"xl/charts/chartEx\d*\.xml$", n, re.I):
            out.append(n)
        elif re.match(r"xl/charts/chart\d*\.xml$", n, re.I):
            try:
                read_chart(ChartSpace.from_tree(fromstring(k.read(n))))
            except Exception:  # noqa: BLE001 - whatever it stumbles over, the chart isn't in the workbook in memory
                out.append(n)
    return out


_ADDRESS = re.compile(r"""^\s*r=["']([A-Z]*\d+)["']""")
_COLUMNS = {XR.name_of("col", i): i for i in range(1, 703)}


def _said(attrs: str) -> str | None:
    """The address in the attributes of a row or a cell. It stands first in nearly every file, and a large one has a million of them."""
    m = _ADDRESS.match(attrs)
    return m[1] if m else PK.attrs(attrs).get("r")


def _place(ref: str) -> tuple[int, int]:
    from openpyxl.utils.cell import coordinate_to_tuple
    return coordinate_to_tuple(ref)


def _area_cells(ref: str) -> set:
    from openpyxl.utils.cell import range_boundaries
    c0, r0, c1, r1 = range_boundaries(ref)
    return {(r, c) for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)}


def _figure(v) -> str:
    return str(int(v)) if isinstance(v, float) and v.is_integer() and abs(v) < 1e15 else repr(v)


# ------------------------------------------------------------------------------------------------ the box of a comment
def _box_of(vml: str, row: int, col: int):
    """Where the box of this cell's comment stands in the drawing."""
    for t in PK.children(vml):
        x = vml[t.start:t.end]
        if t.name == "shape" and re.search(r"""ObjectType=["']Note["']""", x) and re.search(rf"<(?:\w+:)?Row>\s*{row - 1}\s*<", x) and re.search(rf"<(?:\w+:)?Column>\s*{col - 1}\s*<", x):
            return t.start, t.end
    return None


_VML = 'xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:office" xmlns:x="urn:schemas-microsoft-com:office:excel"'


def _with_box(vml: str, row: int, col: int, comment) -> str:
    kind = "" if 'id="_x0000_t202"' in vml else (f'<v:shapetype {_VML} id="_x0000_t202" coordsize="21600,21600" o:spt="202" path="m,l,21600r21600,l21600,xe"><v:stroke joinstyle="miter"/>'
                                                 '<v:path gradientshapeok="t" o:connecttype="rect"/></v:shapetype>')
    n = max([1024, *(int(x) for x in re.findall(r"_x0000_s(\d+)", vml))]) + 1
    top = max(row - 2, 0)
    return PK.append(vml, (
        f'{kind}<v:shape {_VML} id="_x0000_s{n}" type="#_x0000_t202" style="position:absolute;margin-left:59.25pt;margin-top:1.5pt;width:{comment.width}px;height:{comment.height}px;z-index:1;visibility:hidden" '
        'fillcolor="#ffffe1" o:insetmode="auto"><v:fill color2="#ffffe1"/><v:shadow color="black" obscured="t"/><v:path o:connecttype="none"/><v:textbox style="mso-direction-alt:auto"><div style="text-align:left"></div></v:textbox>'
        f'<x:ClientData ObjectType="Note"><x:MoveWithCells/><x:SizeWithCells/><x:Anchor>{col}, 15, {top}, 10, {col + 2}, 31, {top + 4}, 9</x:Anchor><x:AutoFill>False</x:AutoFill>'
        f"<x:Row>{row - 1}</x:Row><x:Column>{col - 1}</x:Column></x:ClientData></v:shape>"))


# ------------------------------------------------------------------------------------------------ results that could rest on the change
_ANYWHERE = re.compile(r"(?<![\w.])(?:INDIRECT|OFFSET)\s*\(|\)\s*:|:\s*[^\W\d][\w.]*\s*\(|(?:'[^'\[\]]*:[^']*'|[^\W\d][\w.]*:[^\W\d][\w.]*)!", re.I)
_BY_TEXT = re.compile(r"(?<![\w.])INDIRECT\s*\(|(?:'[^'\[\]]*:[^']*'|[^\W\d][\w.]*:[^\W\d][\w.]*)!", re.I)
_EACH_TIME = re.compile(r"(?<![\w.])(?:NOW|TODAY|RAND|RANDBETWEEN|RANDARRAY|CELL|INFO)\s*\(", re.I)          # another result at every calculation, whatever changed
_BY_SIZE = re.compile(r"(?<![\w.])(?:SUMIF|AVERAGEIF)\s*\(", re.I)
_ROW = re.compile(r"((?<![\w.\\'])\$?[A-Za-z]{1,3}\$?)\d+(?![\w.\\(!'])")
_WORD = re.compile(r"(?<![\w.\\'\[@#])[^\W\d][\w.\\]*(?![\w.\\(!'])")


class _Reads:
    """What a formula reads: areas (sheet, first row, first column, last row, last column), the names and tables it uses ("" for a function that gives another
    result each time), and whether it may read any cell."""

    def __init__(self, wb):
        from openpyxl.utils.cell import range_boundaries
        self.names, self.tables, self.boxes = {}, {}, {}
        for n, d in wb.defined_names.items():
            self.names[None, n.casefold()] = str(d.attr_text or "")
        for ws in wb.worksheets:
            for n, d in ws.defined_names.items():
                self.names[ws.title.casefold(), n.casefold()] = str(d.attr_text or "")
            for t in ws.tables.values():
                c0, r0, c1, r1 = range_boundaries(t.ref)
                self.tables[t.displayName.casefold()] = box = (ws.title.casefold(), r0, c0, r1, c1)
                self.boxes.setdefault(ws.title.casefold(), []).append(box)
        self.words = {n for _, n in self.names} | self.tables.keys()
        self.kinds: dict = {}

    def by_text(self, text: str, used: set) -> bool:
        """The formula, or a name it uses, finds a cell by a text or runs through several sheets: it can read any sheet."""
        return any(_BY_TEXT.search(x) for x in (text, *(v for (_, n), v in self.names.items() if n in used)))

    def _kind(self, bare: str) -> tuple:
        """(may read any cell, gives another result each time, takes its size from another range, the names in it) of a formula. The same all the way down a column."""
        shape = _ROW.sub(r"\1", bare)
        got = self.kinds.get(shape)
        if got is None:
            got = self.kinds[shape] = (bool(_ANYWHERE.search(bare)), bool(_EACH_TIME.search(bare)), bool(_BY_SIZE.search(bare)),
                                       {x.casefold() for x in _WORD.findall(bare)} & self.words if self.words else set())
        return got

    def of(self, text: str, home: str, at=None, deep: int = 0) -> tuple[list, set, bool]:
        from openpyxl.utils import column_index_from_string as N
        bare = re.sub(r'"(?:[^"]|"")*"', '""', text) if '"' in text else text                # not what stands in quotes
        any_cell, each_time, by_size, words = self._kind(bare)
        areas, used = [], {""} if each_time else set()
        for m in XR._REFS.finditer(text):
            if m["skip"]:
                continue
            sheet = (XR._sheet_of(m) or home or "").casefold()
            if m["r1"]:
                c, r = N(m["c1"].replace("$", "")), int(m["r1"])
                c2, r2 = (N(m["c2"].replace("$", "")), int(m["r2"])) if m["r2"] else (c, r)
                if deep and "$" not in m["c1"] + m["a1"]:
                    any_cell = True                                 # a name that counts from the cell it is used in
            elif m["w1"]:
                c, c2, r, r2 = 1, 16384, int(m["w1"]), int(m["w2"])
            else:
                c, c2 = (N(x.replace("$", "")) for x in m["cols"].split(":"))
                r, r2 = 1, 1048576
            areas.append((sheet, min(r, r2), min(c, c2), max(r, r2), max(c, c2)))
        if self.words:
            for w in words:
                used.add(w)
                if w in self.tables:
                    areas.append(self.tables[w])
                for to in [v for (_, n), v in self.names.items() if n == w]:       # one name can stand for two cells, on two sheets
                    if deep < 8:
                        x, y, z = self.of(to, home, None, deep + 1)
                        areas, used, any_cell = areas + x, used | y, any_cell or z
                    else:
                        any_cell = True
            if "[" in bare and at:                                  # [@Units] in the table itself
                areas += [b for b in self.boxes.get(home.casefold(), ()) if b[1] <= at[0] <= b[3] and b[2] <= at[1] <= b[4]]
        if by_size and areas:                         # SUMIF adds as many cells as it looks at, whatever its last range says
            h, w = max(a[3] - a[1] for a in areas), max(a[4] - a[2] for a in areas)
            areas = [(s, r, c, max(r2, r + h), max(c2, c + w)) for s, r, c, r2, c2 in areas]
        return areas, used, any_cell


def rests_on(wb, changed: dict, names: set, other: bool = False, alone: bool = False) -> dict:
    """{sheet: {(row, column)}} of the cells whose result could rest on the changed cells ({sheet: {(row, column)}}) or names; when in doubt, it does.
    other: something else changed that a formula made of text could reach (a sheet's name). alone: only what can rest on these cells: not what gives another result
    each time, and of the formulas that find their cells by OFFSET those that look on a sheet where something rests on them."""
    from openpyxl.worksheet.formula import ArrayFormula, DataTableFormula
    if not (changed or names or other):
        return {}
    reads, cells, title = _Reads(wb), [], {ws.title.casefold(): ws.title for ws in wb.worksheets}
    near: dict = {}                       # (sheet, row, column): the formulas that read it
    tall: dict = {}                       # (sheet, column): [(first row, last row, formula)]
    wide: dict = {}                       # sheet: [(first row, first column, last row, last column, formula)]
    hit = []
    loose: dict = {}                      # sheet: [formula] that can read any cell of it (alone)
    for ws in wb.worksheets:
        s = ws.title.casefold()
        for at, c in ws._cells.items():
            v = getattr(c, "value", None)
            out = (s, *at, *at)
            if isinstance(v, DataTableFormula):
                r, col = min(_area_cells(v.ref))[0], min(x[1] for x in _area_cells(v.ref))
                r2, c2 = max(_area_cells(v.ref))
                areas, used, anywhere = [(s, max(r - 1, 1), max(col - 1, 1), r2, c2)] + [(s, *_place(x), *_place(x)) for x in (v.r1, v.r2) if x], set(), False
                out = (s, r, col, r2, c2)
            elif isinstance(v, ArrayFormula):
                areas, used, anywhere = reads.of(v.text or "", ws.title, at)
                box = _area_cells(v.ref)
                out = (s, *min(box), *max(box))
            elif isinstance(v, str) and c.data_type == "f":
                areas, used, anywhere = reads.of(v, ws.title, at)
            else:
                continue
            i = len(cells)
            cells.append(out)
            if alone and (anywhere or "" in used) and not reads.by_text(getattr(v, "text", v), used):
                for t in {a[0] for a in areas} if anywhere else ():
                    loose.setdefault(t, []).append(i)
                anywhere, used = False, used - {""}
            if anywhere or "" in used or used & names or at in changed.get(ws.title, ()):
                hit.append(i)
            for t, r0, c0, r1, c1 in areas:
                if (r1 - r0 + 1) * (c1 - c0 + 1) <= 40:
                    for r in range(r0, r1 + 1):
                        for col in range(c0, c1 + 1):
                            near.setdefault((t, r, col), []).append(i)
                elif c1 - c0 < 40:
                    for col in range(c0, c1 + 1):
                        tall.setdefault((t, col), []).append((r0, r1, i))
                else:
                    wide.setdefault(t, []).append((r0, c0, r1, c1, i))
    done, seen = set(), set()
    queue = [(t.casefold(), *at) for t, them in changed.items() for at in them]
    while queue or hit:
        while hit:
            i = hit.pop()
            if i not in done:
                done.add(i)
                s, r0, c0, r1, c1 = cells[i]
                queue += [(s, r, c) for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)]
        if queue:
            x = s, r, c = queue.pop()
            if x in seen:
                continue
            seen.add(x)
            hit += near.pop(x, ()) + loose.pop(s, []) if s in loose else near.pop(x, ())
            for key, inside in ((s, c), lambda e: e[0] <= r <= e[1]), (s, lambda e: e[0] <= r <= e[2] and e[1] <= c <= e[3]):
                table = tall if isinstance(key, tuple) else wide
                if key in table:
                    hit += [e[-1] for e in table[key] if inside(e)]
                    if hit:
                        table[key] = [e for e in table[key] if not inside(e)]
    out: dict = {}
    for i in done:
        s, r0, c0, r1, c1 = cells[i]
        there, typed = wb[title[s]]._cells, changed.get(title[s], ())
        mine = {(r, c) for r in range(r0, r1 + 1) for c in range(c0, c1 + 1) if (r, c) in there and ((r, c) == (r0, c0) or (r, c) not in typed)}
        out.setdefault(title[s], set()).update(mine)
    return out


# ------------------------------------------------------------------------------------------------ after the save
def work_out(out, got: Carried, before: bytes, notes: list, mine: list | None = None) -> tuple[set, str]:
    """The results that were taken out, worked out again, and those of formulas that never had one, as a script leaves them: ({(sheet, "B2")} still missing, why)."""
    from meshpool_harness import xl_cut
    return xl_cut.work_out(out, before, notes, base=got.base, steps=got.steps, mine=mine)
