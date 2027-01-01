"""A large workbook opened for a small change: the sheets the steps name in full, of the others only what a step can depend on.

A workbook of a million cells takes openpyxl half a minute and a gigabyte each time it is opened, and one figure changed in it opens it more than once. A step on
one sheet reaches into the others through their formulas alone. So of a sheet nobody names, its formulas are read, the headings of its tables, its links and the
cells that say in words where INDIRECT looks; its typed figures and words are left out of memory. In the file they stay as they are, since the saver (xl_carry)
writes only what differs, and it opens the original with the same cells left out.

The same goes for the sheet that is named, when it is itself that large (a ledger of 120,000 lines) and the steps only write cells, or put rows or columns in or
take them out once: of it the formulas are read, its first and last rows and the rows near the change.

    light = plan(data, steps, op_of)    None: a workbook of ordinary size, or a step that needs all of it
    wb = load(data, light)              light goes with it as wb._light
    thin(k, light)                      the parts to read in place of a Package's own ones

A workbook opened this way is never written by openpyxl: what was left out would be gone."""
from __future__ import annotations

import io
import re
from html import unescape
from pathlib import Path

from meshpool_harness import xl_package as PK
from meshpool_harness import xl_refs as XR
from meshpool_harness.core.swallowed import swallowed

LARGE = 2_000_000                     # characters in the sheets of the file, about 40,000 cells: from there on a change is felt to take long
# steps that look at no typed cell on a sheet they don't name
STEPS = {"set_cell", "set_range", "clear_cell", "add_comment", "set_format", "add_row", "insert_rows", "delete_rows", "insert_columns", "delete_columns", "freeze_panes", "set_column_width",
         "set_row_height", "add_sheet", "rename_sheet"}
CELLS = {"set_cell", "set_range", "clear_cell", "add_comment", "set_format"}
MOVES = {"insert_rows", "delete_rows", "insert_columns", "delete_columns"}
FIRST, LAST, NEAR = 30, 5, 300        # rows at the top and the bottom that are always read, and above a change: a figure's heading is looked for that far up


class Light:
    """What is read of the sheets that are left thin: {title: {addresses kept beside the formulas}}, and {title: {rows kept whole}} of those the steps name."""

    def __init__(self, extra: dict, rows: dict | None = None):
        self.extra, self.rows = extra, rows or {}
        self.last = None              # (the file, what was read of it): the saver opens the same file once more
        self.cells: dict = {}         # {title: its cells as they were read}, so that they needn't be read twice


def _named(x, out: list) -> list:
    if isinstance(x, dict):
        for v in x.values():
            _named(v, out)
    elif isinstance(x, (list, tuple)):
        for v in x:
            _named(v, out)
    elif isinstance(x, str):
        out.append(x.casefold())
    return out


def plan(data: bytes, steps: list, op_of=lambda s: s.get("op")) -> Light | None:
    """What can be left out of memory for these steps; None when the workbook is opened as a whole."""
    if any(op_of(s) not in STEPS for s in steps):
        return None
    k = PK.Package(data)
    sheets = [s for s in k.sheets() if s["kind"] == "worksheet"]
    if sum(k.size(s["part"]) for s in sheets) < LARGE:
        return None
    said = _named(steps, [])
    whole = {s["name"] for s in sheets if any(s["name"].casefold() in x for x in said)}
    if any(not (s.get("sheet") or "!" in str(s.get("cell") or s.get("range") or s.get("start") or "")) for s in steps):          # it goes to the open sheet
        view = re.search(r"""\sactiveTab=["'](\d+)""", k.text(k.book))
        everyone = k.sheets()
        whole.add(everyone[min(int(view[1]) if view else 0, len(everyone) - 1)]["name"])
    extra, texts = {}, {s["name"]: k.text(s["part"]) for s in sheets}
    for title, xml in texts.items():
        if title in whole:
            continue
        p = PK.prefix(xml)
        if xml.count(f"<{p}c ") + xml.count(f"<{p}c>") + xml.count(f"<{p}c/>") != len(re.findall(rf"<{p}c r=", xml)):              # cells without an address, or it isn't said first
            continue
        extra[title] = _links(k, title, xml, p)
    rows = {}
    for title in whole & texts.keys():
        if len(texts[title]) >= LARGE and (near := _near(title, steps, op_of, texts[title])):
            rows[title], extra[title] = near, _links(k, title, texts[title], "")
    if not extra:
        return None
    if any("INDIRECT(" in xml for xml in texts.values()):
        titles = {t.casefold(): t for t in extra}
        for title, xml in texts.items():
            for m in re.finditer(r"<(?:[\w.-]+:)?f(?:\s[^<>]*)?>([^<]*INDIRECT\([^<]*)<", xml):
                for m2 in XR._REFS.finditer(unescape(m[1])):
                    if not m2["skip"] and m2["r1"] and not m2["r2"] and (t := titles.get((XR._sheet_of(m2) or title).casefold())):
                        extra[t].add(f"{m2['c1'].replace('$', '').upper()}{m2['r1']}")
    return Light(extra, rows)


def _near(title: str, steps: list, op_of, xml: str) -> set:
    """The rows of a named sheet that these steps can look at; none when they can look at more than that."""
    from openpyxl.utils.cell import range_boundaries
    ops = {op_of(s) for s in steps}
    if not ops <= CELLS and not (len(steps) == 1 and ops <= MOVES):
        return set()
    if xml.count("<c ") + xml.count("<c>") + xml.count("<c/>") != xml.count('<c r="') or xml.count("<row ") + xml.count("<row>") != xml.count('<row r="') or re.search(r'<c r="[A-Z]{3}', xml):
        return set()                                                # rows or cells without an address, or some at the very edge of the sheet
    last = int(xml[xml.rindex('<row r="') + 8:].partition('"')[0]) if '<row r="' in xml else 0
    out = {*range(1, FIRST + 1), *range(last - LAST + 1, last + 1)}
    for s in steps:
        if last > 1_000_000 or not s.get("sheet") and not any("!" in str(s.get(x) or "") for x in ("cell", "range", "start")):
            return set()
        if op_of(s) in ("insert_columns", "delete_columns"):
            continue
        if op_of(s) in MOVES:
            at = str(s.get("row") or s.get("start") or s.get("idx") or "")
            if not at.isdigit():
                return set()
            out |= set(range(int(at) - NEAR, int(at) + 4))
            continue
        for ref in (s.get("cells") or [s.get("cell") or s.get("range") or s.get("start")]) if isinstance(s.get("cells") or [], list) else [None]:
            try:
                c0, r0, c1, r1 = range_boundaries(str(ref).rpartition("!")[2].replace("$", ""))
                r1 += len(s.get("values") or ()) if op_of(s) == "set_range" else 0
            except (ValueError, TypeError):
                return set()
            if not r0 or not c0 or r1 - r0 > 2000:                  # a whole column
                return set()
            out |= set(range(r0 - NEAR, r1 + 4))
    return out


def _links(k: PK.Package, title: str, xml: str, p: str) -> set:
    """The cells of a sheet that count beside the formulas: those with a link or a note, the headings and totals of tables, and those that an array or a data table fills."""
    from openpyxl.utils.cell import range_boundaries
    areas = re.findall(rf"""<{p}hyperlink\s[^<>]*?\bref=["']([^"']+)""", PK.split_cells(xml)[2])
    areas += [a["ref"] for m in re.finditer(rf"<{p}f\s[^<>]*>", xml) if "ref" in (a := PK.attrs(m[0])) and a.get("t") in ("array", "dataTable") and ":" in a["ref"]] if "array" in xml or "dataTable" in xml else []
    out: set = set()
    for r in k.related(next(s["part"] for s in k.sheets() if s["name"] == title)).values():
        if r.kind == "table" and r.to in k:
            t = k.text(r.to)
            ref = PK.attrs(t[slice(*PK.root(t))]).get("ref", "")
            if ref:
                c0, r0, c1, r1 = range_boundaries(ref)
                areas += [f"{XR.name_of('col', c0)}{r}:{XR.name_of('col', c1)}{r}" for r in (r0, r1)]
        elif r.kind == "comments" and r.to in k:                      # openpyxl makes a cell for each note
            areas += re.findall(r"""<(?:[\w.-]+:)?comment\s[^<>]*?\bref=["']([^"']+)""", k.text(r.to))
    for a in areas:
        c0, r0, c1, r1 = range_boundaries(a.replace("$", ""))
        out |= {f"{XR.name_of('col', c)}{r}" for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)}
    return out


def thin(k: PK.Package, light: Light) -> dict:
    """{part: its XML with the formulas and the cells beside them that count}."""
    out = {}
    for s in k.sheets():
        keep = light.extra.get(s["name"])
        if keep is None or s["kind"] != "worksheet":
            continue
        xml = k.text(s["part"])
        head, data, tail = PK.split_cells(xml)
        if s["name"] in light.rows:
            out[s["part"]] = f"{head}{''.join(_few_rows(data, light.rows[s['name']], keep))}{tail}".encode()
            continue
        p = re.escape(PK.prefix(xml))
        end, few, row = f"</{PK.prefix(xml)}row>", [], None
        for m in re.finditer(rf"""<{p}row(?:\s[^<>]*)?>|<{p}c r=["'](?P<f>[A-Z]+\d+)["'][^<>]*>\s*<{p}f(?:(?!</{p}c>).)*</{p}c>""" + (rf"""|<{p}c r=["'](?P<c>{"|".join(sorted(keep))})["'][^<>]*?(?:/>|>(?:(?!</{p}c>).)*</{p}c>)""" if 0 < len(keep) <= 300 else
                             rf"""|<{p}c r=["'](?P<c>[A-Z]+\d+)["'][^<>]*?(?:/>|>(?:(?!</{p}c>).)*</{p}c>)""" if keep else ""), data, re.S):
            if m.lastgroup is None:
                row = m[0]
            elif m.lastgroup == "f" or m["c"] in keep:
                if row is not None:
                    few.append(end + row if few else row)
                    row = None
                few.append(m[0])
        out[s["part"]] = f"{head}{''.join(few)}{end if few else ''}{tail}".encode()
    return out


def _few_rows(data: str, rows: set, keep: set):
    """The rows that count, whole, and of the others the formulas and the cells in `keep`."""
    formula = re.compile(r"""<c r="([A-Z]+\d+)"(?:[^<>]*/>|[^<>]*>(?:(?!</c>).)*</c>)""" if keep else r"""<c r="([A-Z]+\d+)"(?:[^<>]*[^/<>])?>\s*<f(?:(?!</c>).)*</c>""", re.S)
    for m in re.finditer(r"""(<row r="(\d+)"[^<>]*?)(?:/>|>(.*?)</row>)""", data, re.S):
        if int(m[2]) in rows:
            yield m[0]
        elif m[3] and (cells := "".join(c[0] for c in formula.finditer(m[3]) if not keep or "<f" in c[0] or c[1] in keep)):
            yield f"{m[1]}>{cells}</row>"


def after(light: Light, steps) -> Light:
    """What is read of the same sheets after the rows and columns moved (xl_replay.Steps)."""
    if not any(steps.places[t].moves() for t in light.extra if t in steps.places):
        return light
    extra, rows = dict(light.extra), dict(light.rows)
    for title in light.rows:
        place = steps.places[title]
        rows[title] = {to for r in rows[title] if (to := place.one("row", r))} | {r for m in place.maps if m.axis == "row" and m.n > 0 for r in range(m.at, m.at + m.n)}
        extra[title] = {f"{XR.name_of('col', to[1])}{to[0]}" for ref in extra[title] for m in [re.fullmatch(r"([A-Z]+)(\d+)", ref)] if (to := place.cell(int(m[2]), XR._number(m[1])))}
    return Light(extra, rows)


def dress(k: PK.Package, light: Light, steps) -> None:
    """New columns look like the one on their left (xl_refs.look_like_before) in the rows that aren't in memory, too."""
    for title in light.rows:
        for m in [m for m in steps.places[title].maps if m.axis == "col" and m.n > 0 and m.at > 1]:
            part = k.sheet_part(title)
            left, new = XR.name_of("col", m.at - 1), [XR.name_of("col", c) for c in range(m.at, m.at + m.n)]
            head, data, tail = PK.split_cells(k.text(part))
            there = set(re.findall(rf'<c r="((?:{"|".join(new)})\d+)"', data))                  # cells inside a merged title have theirs already
            k.write(part, head + re.sub(rf"""<c r="{left}(\d+)"(?=[^<>]*?\ss="(\d+)")[^<>]*?(?:/>|>.*?</c>)""", lambda x, new=new, there=there: x[0] + ("" if x[2] == "0" else "".join(
                f'<c r="{c}{x[1]}" s="{x[2]}"/>' for c in new if f"{c}{x[1]}" not in there)), data, flags=re.S) + tail)


def load(data: bytes, light: Light | None, **kw):
    """openpyxl's workbook of the file, thin when light says so."""
    import openpyxl
    cells = None
    if light is not None:
        if light.last is not None and light.last[0] == data and light.cells:
            cells, light.cells = light.cells, {}
        if light.last is None or light.last[0] != data:
            k = PK.Package(data)
            light.last = data, k.bytes(thin(k, light), packed=False)
        data = light.last[1]
        if cells:
            k = PK.Package(data)
            data = k.bytes({s["part"]: _bare(k.text(s["part"])) for s in k.sheets() if s["name"] in cells}, packed=False)
    wb = openpyxl.load_workbook(io.BytesIO(data), rich_text=True, **kw)
    wb._light = light
    for title, them in (cells or {}).items():
        ws = wb[title]
        for x in them.values():
            x.parent = ws
        ws._cells, ws._current_row = them, max((r for r, _ in them), default=0)
    if light is not None and not cells and not light.cells:
        light.cells = {t: them for t in light.extra if t in wb.sheetnames and (them := _spare(wb[t]))}
    return wb


def _bare(xml: str) -> bytes:
    """The sheet with its rows and nothing in them."""
    head, data, tail = PK.split_cells(xml)
    p = PK.prefix(xml)
    return (head + re.sub(rf"(<{re.escape(p)}row(?:\s[^<>]*)?)(?<!/)>.*?</{re.escape(p)}row>", r"\1/>", data, flags=re.S) + tail).encode()


def _spare(ws) -> dict | None:
    """Copies of a sheet's cells before anything is done to them; None when some are more than a value and a look."""
    from copy import copy, deepcopy

    from openpyxl.cell.cell import Cell
    out = {}
    for at, x in ws._cells.items():
        if type(x) is not Cell or x._hyperlink is not None or x._comment is not None:
            return None
        n = out[at] = Cell.__new__(Cell)
        n.row, n.column, n.data_type, n.parent, n._hyperlink, n._comment, n._style = x.row, x.column, x.data_type, ws, None, None, copy(x._style)
        n._value = x._value if x._value is None or isinstance(x._value, (str, int, float)) else deepcopy(x._value)
    return out


# ------------------------------------------------------------------------------------------------ what is wrong in it after the change
def scan(path, wb) -> str | None:
    """None for a workbook of ordinary size. Every cell with an error and every formula that can't be right, as _workbook_scan says them, from the file's text and the formulas in memory: the workbook
    isn't opened again. What wasn't looked at is said. Never raises."""
    try:
        k = PK.Package(Path(path).read_bytes())
        return _scan(k, wb) if sum(k.size(s["part"]) for s in k.sheets() if s["kind"] == "worksheet") >= LARGE else None
    except Exception as e:  # noqa: BLE001 - the check in the usual way
        swallowed(e, "xl_light.scan")
        return None


def _scan(k: PK.Package, wb) -> str:
    from meshpool_harness import xl_cells as XC
    texts = _shared(k)
    wrong = {i for i, t in enumerate(texts) if t.startswith("#") and XC.is_error(t)}
    errs: dict = {}
    for s in k.sheets():
        if s["kind"] != "worksheet":
            continue
        xml = k.text(s["part"])
        p = re.escape(PK.prefix(xml))
        if 't="e"' in xml or "t='e'" in xml or wrong:
            for m in re.finditer(rf"""<{p}c\s([^<>]*?\bt=["'](e|s)["'][^<>]*)>(?:(?!</{p}c>).)*?<{p}v(?:\s[^<>]*)?>([^<]*)<""", xml, re.S):
                v = m[3] if m[2] == "e" else texts[int(m[3])] if wrong and m[3].isdigit() and int(m[3]) in wrong else ""
                if v and XC.is_error(unescape(v)):
                    errs.setdefault(s["name"], []).append((PK.attrs(m[1]).get("r", ""), unescape(v)))
    names, found, fine = list(wb.sheetnames), [], set()
    for ws in wb.worksheets:
        for at in sorted(ws._cells):
            v = getattr(ws._cells[at], "value", None)
            if isinstance(v, str) and v.startswith("=") and len(found) < 2000 and (shape := _shape(v)) not in fine:
                if problems := XC.lint_formula(v, names):
                    found += [{"sheet": ws.title, "cell": ws._cells[at].coordinate, "formula": v, **x} for x in problems]
                else:
                    fine.add(shape)
    left_out = [t for t in getattr(getattr(wb, "_light", None), "extra", ())]
    unread = any("!" in t and XC.text_ref(t, names) for t in texts) and left_out
    lines = [XC.error_report(errs, forms=wb) if errs else "", XC.lint_report(found)]
    if unread:
        lines.append(f"Not looked at, because the workbook is large: words typed on the {len(left_out)} sheets this change does not name. Some cells there may name another cell in words where a formula belongs.")
    return "\n".join(x for x in lines if x)


def _shape(formula: str) -> str:
    """The formula with its row numbers left out: the same all the way down a column. Not what stands in quotes, a sheet's name or words."""
    return "".join(x if i % 2 else re.sub(r"(?<=[A-Za-z$])\d+(?![\w!'.])", "0", x) for i, x in enumerate(re.split(r"""("[^"]*"|'[^']*')""", formula)))


def _shared(k: PK.Package) -> list:
    part = k.one(k.book, "sharedStrings")
    if not part:
        return []
    out = []
    for si in re.findall(r"<(?:\w+:)?si(?:\s[^<>]*)?(?:/>|>(.*?)</(?:\w+:)?si>)", k.text(part), re.S):
        out.append(unescape("".join(re.findall(r"<(?:\w+:)?t(?:\s[^<>]*)?>([^<]*)<", si))))
    return out
