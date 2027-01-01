"""A few results worked out anew in a large workbook, without calculating all of it.

    left, why = work_out(out, before, notes)

`out` is a workbook in which some formulas have no stored result, because they rest on what was changed. LibreOffice gets a cut copy of it: those formulas, the
cells they read at their own sheets and addresses, each with the figure it shows, and the names and tables. What it works out is written into `out`; every other
cell stays as it is, and a result that comes out as it was keeps its old text. So one figure changed in a workbook of 100,000 formulas is as quick as in a small one.

A function LibreOffice doesn't know keeps the value the workbook had (xl_keep). What can't be worked out is left out, never old and never wrong: work_out says
which cells and why, and the file asks to be calculated when it is opened."""
from __future__ import annotations

import re
import shutil
import tempfile
from html import unescape
from pathlib import Path
from xml.sax.saxutils import escape

from meshpool_harness import xl_package as PK
from meshpool_harness import xl_refs as XR
from meshpool_harness.core.swallowed import swallowed

TIMEOUT = 25
_WIDE = 16384
# what stands beside the cells and has a say in what a formula shows; pictures, charts, colours and lists have none
_ASIDE = ("sheetPr", "dimension", "sheetFormatPr", "cols", "autoFilter", "mergeCells", "tableParts")
_KEPT = ("table", "pivotTable")
_PARTS = re.compile(r"xl/(?:drawings|charts|media|printerSettings|ctrlProps|activeX|embeddings|threadedComments|persons|diagrams|slicers|slicerCaches|timelines|timelineCaches)/|xl/(?:comments\d*|calcChain)\.xml|xl/comments/|"
                    r"xl/vbaProject|customXml/", re.I)


class Cell:
    """A formula cell of a sheet's XML: its place, its attributes, its formula as it stands there, and that formula as text with "=" ("" for a data table)."""
    __slots__ = ("at", "ref", "attrs", "f", "text", "kind", "area")

    def __init__(self, at, ref, attrs, f, text, kind, area):
        self.at, self.ref, self.attrs, self.f, self.text, self.kind, self.area = at, ref, attrs, f, text, kind, area


def _rx(p: str):
    p = re.escape(p)
    return (re.compile(rf"<{p}c(?P<attrs>\s[^<>]*)?>\s*<{p}f(?P<f>\s[^<>]*?)?(?:/>|>(?P<text>[^<]*)</{p}f>)\s*(?P<v><{p}v(?:\s[^<>]*)?(?:/>|>(?P<shown>[^<]*)</{p}v>))?\s*(?P<more>(?:(?!</{p}c>).)+)?</{p}c>", re.S),
            re.compile(rf"<{p}row(\s[^<>]*?)?(?:/>|>(.*?)</{p}row>)", re.S),
            re.compile(rf"<{p}c(\s[^<>]*?)?(?:/>|>(.*?)</{p}c>)", re.S))


def _at(ref: str) -> tuple[int, int]:
    m = re.fullmatch(r"([A-Za-z]{1,3})(\d+)", ref)
    if not m:
        raise ValueError(f"no address: {ref[:20]}")
    return int(m[2]), XR._number(m[1])


class _Letters(dict):
    """The number of a column by its letters, worked out once."""

    def __missing__(self, letters: str) -> int:
        n = self[letters] = XR._number(letters)
        return n


_COLUMN = _Letters()


class Sheet:
    """One sheet's cells as they stand in the file."""

    def __init__(self, title: str, part: str, xml: str):
        self.title, self.part, self.xml, self.p = title, part, xml, PK.prefix(xml)
        self.formula, self.row, self.cell = _rx(self.p)

    def formulas(self, want: set | None = None) -> dict:
        """{(row, column): Cell} of the formulas at these places; without any given, of those that have no result."""
        found, shared, wanted = {}, {}, []
        for m in self.formula.finditer(self.xml):
            a, f = PK.attrs(m["attrs"] or ""), PK.attrs(m["f"] or "")
            if "r" not in a:
                raise ValueError("cells without an address")
            kind, text = f.get("t", ""), unescape(m["text"] or "")
            if kind == "shared" and text:
                shared[f.get("si")] = a["r"], text
            if want is None and (m["shown"] or m["v"] and a.get("t") == "str" or m["more"]):
                continue
            at = _at(a["r"])
            if want is not None and at not in want:
                continue
            c = found[at] = Cell(at, a["r"], a, m["f"] or "", "=" + text if text else "", kind, f.get("ref") if kind in ("array", "dataTable") else None)
            if kind == "shared":
                wanted.append((c, f.get("si")))
        for c, si in wanted:
            if not c.text and si in shared:
                from openpyxl.formula.translate import Translator
                home, text = shared[si]
                c.text = Translator("=" + text, origin=home).translate_formula(c.ref)
        for at in [at for at, c in found.items() if not c.text and c.kind != "dataTable"]:
            del found[at]                                           # an empty formula shows nothing
        return found

    def beside(self, found: dict) -> set:
        """{(row, column)} of the cells next to these formulas that one of them fills, an array or a data table, and that show nothing."""
        beside, areas = set(), [(at, c.area) for at, c in found.items() if c.area and ":" in c.area]
        if areas:
            shown = {_at(a["r"]) for a, inner in self.cells() if "r" in a and re.search(rf"<{re.escape(self.p)}(?:v|is)\b[^<>]*[^/]>", inner)}
            for at, area in areas:
                c0, r0, c1, r1 = _box(area)
                beside |= {(r, c) for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)} - {at} - shown
        return beside

    def cells(self):
        for m in self.cell.finditer(self.xml):
            yield PK.attrs(m[1] or ""), m[2] or ""

    def few(self, refs) -> dict | None:
        """{address: (start, end) of its cell in the XML} without reading the others; None where that isn't sure: a cell that is written in another way, or not there."""
        out = {}
        for ref in refs:
            at = self.xml.find(f'<{self.p}c r="{ref}"')
            m = self.cell.match(self.xml, at) if at >= 0 else None
            if not m or self.xml.find(f'<{self.p}c r="{ref}"', m.end()) >= 0:
                return None
            out[ref] = m.span()
        return out

    def shown(self, want: set) -> dict:
        """{(row, column): (kind, text) of the result stored there} of these cells."""
        out, refs = {}, {XR.name_of("col", c) + str(r) for r, c in want}
        if len(refs) <= 50 and (few := self.few(refs)) is not None:
            data = "".join(self.xml[a:b] for a, b in few.values())
        else:
            data = self.xml
        value = re.compile(rf"<{re.escape(self.p)}v(?:\s[^<>]*)?(?:/>|>([^<]*)</)")
        for m in self.cell.finditer(data) if refs else ():
            r = _REF.search(m[1] or "")
            if r and r[1] in refs and (v := value.search(m[2] or "")):
                out[_at(r[1])] = PK.attrs(m[1]).get("t", "n"), v[1] or ""
        return out


_REF = re.compile(r"""\sr=["']([A-Za-z]{1,3}\d+)["']""")


def _box(ref: str) -> tuple:
    from openpyxl.utils.cell import range_boundaries
    return range_boundaries(ref.replace("$", ""))


class _Areas:
    """The cells that are needed: single ones and small areas by their places, large ones as they are. Everything, when a formula can read any cell."""

    def __init__(self):
        self.few: dict[str, dict] = {}                              # sheet: {row: {columns}}
        self.large: dict[str, set] = {}
        self.all = False

    def add(self, areas) -> None:
        for s, r0, c0, r1, c1 in areas:
            if (r1 - r0 + 1) * (c1 - c0 + 1) <= 60:
                rows = self.few.setdefault(s, {})
                for r in range(r0, r1 + 1):
                    rows.setdefault(r, set()).update(range(c0, c1 + 1))
            else:
                self.large.setdefault(s, set()).add((r0, c0, r1, c1))

    def of(self, title: str):
        """(rows with their columns, large areas) needed of this sheet."""
        s = title.casefold()
        large = self.large.get(s, set())
        if self.all or len(large) > 64:                             # hundreds of large areas: looking each cell up takes longer than reading it
            large = {(1, 1, 1048576, _WIDE)}
        return self.few.get(s, {}), large


def _aside(sheet: Sheet) -> tuple[str, str]:
    """What stands before and after a sheet's cells, only the elements that count."""
    head, _, tail = PK.split_cells(sheet.xml)
    whole, p = head + tail, sheet.p
    b = PK.root(whole)[1]
    before = after = ""
    for t in PK.children(whole):
        if t.name == "sheetData":
            before, after = after, ""
        elif t.name in _ASIDE:
            after += whole[t.start:t.end]
    opened = whole[:b]
    return f"{opened}{before}<{p}sheetData>", f"</{p}sheetData>{after}</{p}worksheet>"


def _cut(sheet: Sheet, need: dict, beside: set, areas: _Areas, live: bool, results: bool) -> str:
    """The sheet with the needed cells alone. need: formulas that stay formulas; the others are what they show. live: every formula stays one, for a data table,
    which works a formula out again and again with other figures. results: the formulas keep the result they have, too."""
    p, (few, large) = sheet.p, areas.of(sheet.title)
    f_rx = re.compile(rf"\s*<{re.escape(p)}f(?:\s[^<>]*)?(?:/>|>([^<]*)</{re.escape(p)}f>)\s*")
    whole = any(r0 <= 1 and c0 <= 1 and r1 >= 1048576 and c1 >= _WIDE for r0, c0, r1, c1 in large)
    here: dict[int, dict] = {}
    for (r, c), x in need.items():
        here.setdefault(r, {})[c] = x
    skip = {(r, c) for r, c in beside}
    first = sheet.xml.count(f"<{p}c ") == sheet.xml.count(f'<{p}c r="')         # each cell says its address first: the columns that are needed can be picked out
    picks: dict = {}
    out = []
    before, after = _aside(sheet)
    last = 0
    for m in sheet.row.finditer(PK.split_cells(sheet.xml)[1]):
        said = re.search(r"""\sr=["'](\d+)""", m[1] or "")
        last = r = int(said[1]) if said else last + 1
        cols, mine = few.get(r, ()), here.get(r, {})
        spans = [(c0, c1) for r0, c0, r1, c1 in large if r0 <= r <= r1]
        if not (cols or mine or spans) or not m[2]:
            continue
        cells = []
        if whole and not mine and not skip and f"<{p}f" not in m[2]:
            out.append(m[0])
            continue
        pick = sheet.cell
        if first and not whole and sum(b - a + 1 for a, b in spans) + len(cols) + len(mine) <= 40:
            letters = frozenset({*cols, *mine, *(c for a, b in spans for c in range(a, b + 1))})
            if letters not in picks:
                picks[letters] = re.compile(rf"""<{re.escape(p)}c(?=\sr="(?:{'|'.join(XR.name_of('col', c) for c in letters)})\d)(\s[^<>]*?)(?:/>|>(.*?)</{re.escape(p)}c>)""", re.S)
            pick = picks[letters]
        for x in pick.finditer(m[2]):
            ref = _REF.search(x[1] or "")
            if not ref:
                raise ValueError("cells without an address")
            c = _COLUMN[ref[1].rstrip("0123456789")] if not whole or mine or skip else 0
            if c in mine:
                cells.append(_formula_cell(p, mine[c], x, results))
                continue
            if (r, c) in skip and not results or not (whole or c in cols or any(a <= c <= b for a, b in spans)):
                continue
            inner = x[2] or ""
            f = f_rx.search(inner) if f"<{p}f" in inner else None
            if f and not (live and not (f[1] and _strange("=" + unescape(f[1])))):
                rest = inner.replace(f[0], "", 1)
                if not re.search(rf"<{re.escape(p)}v(?:\s[^<>]*)?>[^<]", rest) and PK.attrs(x[1]).get("t") == "str":
                    cells.append(f'<{p}c{PK.with_attr("<c" + x[1] + ">", "t", None)[2:-1]}><{p}f>""</{p}f></{p}c>')        # an empty text is no empty cell
                    continue
                cells.append(x[0].replace(f[0], "", 1))
            else:
                cells.append(x[0])
        if cells:
            out.append(f"<{p}row{m[1] or ''}{'' if said else ' r=' + chr(34) + str(r) + chr(34)}>{''.join(cells)}</{p}row>")
    return before + "".join(out) + after


def _formula_cell(p: str, x: Cell, m, results: bool) -> str:
    tag = f"<{p}c{m[1]}>"
    for a in ("cm", "vm", *(() if results else ("t",))):
        tag = PK.with_attr(tag, a, None)
    f = f"<{p}f>{escape(x.text[1:])}</{p}f>" if x.kind not in ("array", "dataTable") else f"<{p}f{x.f}>{escape(x.text[1:])}</{p}f>"
    v = re.search(rf"<{re.escape(p)}v(?:\s[^<>]*)?(?:/>|>[^<]*</{re.escape(p)}v>)", m[2] or "") if results else None
    return f"{tag}{f}{v[0] if v else ''}</{p}c>"


def _file(k: PK.Package, sheets: dict, to: Path) -> None:
    """The cut copy as a file: the sheets given, and of the other parts those a calculation can need."""
    import zipfile
    with zipfile.ZipFile(to, "w", zipfile.ZIP_STORED) as z:
        gone = {n for n in k.names() if _PARTS.match(n)}
        for n in k.names():
            if n in gone:
                continue
            owner = re.fullmatch(r"(.*/)_rels/([^/]+)\.rels", n)
            if owner and owner[1] + owner[2] in sheets:
                data = _only(k.text(n), lambda a: a.get("Type", "").rpartition("/")[2] in _KEPT)
            elif n == "[Content_Types].xml":
                data = _only(k.text(n), lambda a: a.get("PartName", "").lstrip("/") not in gone)
            elif n == f"{k.book.rpartition('/')[0]}/_rels/{k.book.rpartition('/')[2]}.rels":
                data = _only(k.text(n), lambda a: a.get("Type", "").rpartition("/")[2] not in ("calcChain", "vbaProject", "slicerCache", "timelineCache", "person", "customXml"))
            else:
                data = sheets[n] if n in sheets else k.read(n)
            z.writestr(n, data)


def _only(xml: str, keep) -> str:
    for t in reversed(PK.children(xml)):
        if not keep(PK.attrs(xml[t.start:t.end].partition(">")[0] + ">")):
            xml = xml[:t.start] + xml[t.end:]
    return xml


# ------------------------------------------------------------------------------------------------ the results
def work_out(path, before: bytes | None = None, notes: list | None = None, timeout: float = TIMEOUT, base: bytes | None = None, steps=None, mine: list | None = None) -> tuple[set, str]:
    """({(sheet, "B2")} of the cells of the workbook at `path` that still have no result, why). before: the workbook as it was; base: the same with everything at the
    place it has now, empty when that isn't known; steps: what moved (xl_replay.Steps). mine: [the file as the change left it]; the results that are put in go into it, too. `notes` gets the sentence about results that LibreOffice doesn't know how to work out and that kept their value."""
    from meshpool_harness import fsio, office_runtime
    from meshpool_harness import xl_values as XV
    path = Path(path)
    held = mine[0] if mine else path.read_bytes()      # a later save of somebody else is seen when the results are written
    k = PK.Package(held)
    sheets, need, beside = {}, {}, {}
    for s in k.sheets():
        if s["kind"] == "worksheet":
            x = sheets[s["name"]] = Sheet(s["name"], s["part"], k.text(s["part"]))
            found = x.formulas()
            more = x.beside(found)
            if found:
                need[x.title] = found
            if more:
                beside[x.title] = more
    wanted = {(t, c.ref) for t, cells in need.items() for c in cells.values()} | {(t, XR.name_of("col", c) + str(r)) for t, them in beside.items() for r, c in them}
    if not wanted:
        XV.known(path, "")
        return set(), ""
    why = office_runtime.unavailable_reason()
    vals: dict = {}
    if not why:
        try:
            vals, unknown = _calculate(path, k, sheets, need, beside, before, notes, timeout, base, steps)
            why = "" if vals else "LibreOffice did not finish in time"
            if unknown:
                why = f"meshpool cannot calculate {', '.join(unknown[:6])}"
        except Exception as e:  # noqa: BLE001 - nothing was written: the results stay out, and that is said
            swallowed(e, "xl_cut.work_out")
            why = "LibreOffice could not work with this file"
    if vals:
        was = {s["name"]: Sheet(s["name"], s["part"], b.text(s["part"])) for b in [PK.Package(base)] for s in b.sheets() if s["name"] in vals and s["kind"] == "worksheet"} if base else {}
        for title, cells in vals.items():
            old = was[title].shown(set(cells)) if title in was else {}
            k.write(sheets[title].part, _written(sheets[title], cells, old))
    left = wanted - {(t, XR.name_of("col", c) + str(r)) for t, cells in vals.items() for r, c in cells}
    if left:
        _on_opening(k)
    if k.changed():
        new = k.bytes()
        if XV._open_elsewhere(path) or path.read_bytes() != held:    # somebody saved it while the results were worked out: theirs stays
            XV.known(path, "")
            if notes is not None and not mine and path.read_bytes() != held:
                notes.append(f"Another program saved {path.name} right after this change was made, and that version was left as it is: look in it whether the change is still there.")
            return wanted, "another program has saved or opened the file since"
        fsio.atomic_write_bytes(path, new)
        if mine:
            mine[0] = new
    why = why or (left and "LibreOffice gave no result for them") or ""
    XV.known(path, why if left else "")
    return left, why


def _on_opening(k: PK.Package) -> None:
    """The file says that it is to be calculated when it is opened."""
    from meshpool_harness.xl_carry import _BOOK_ORDER, _put
    xml = k.text(k.book)
    p = PK.prefix(xml)
    t = next((t for t in PK.children(xml) if t.name == "calcPr"), None)
    k.write(k.book, xml[:t.start] + PK.with_attr(xml[t.start:t.end], "fullCalcOnLoad", 1) + xml[t.end:] if t else _put(xml, "calcPr", f'<{p}calcPr fullCalcOnLoad="1"/>', _BOOK_ORDER))


def _reads(k: PK.Package, sheets: dict):
    """What each formula reads (xl_carry._Reads), from the workbook's names and tables alone."""
    import io

    import openpyxl

    from meshpool_harness.xl_carry import _Reads
    book = k.bytes({s.part: "".join(_aside(s)).encode() for s in sheets.values()} | {n: b"" for n in k.names() if n.startswith("xl/media/")})
    return _Reads(openpyxl.load_workbook(io.BytesIO(book)))


def _calculate(path: Path, k: PK.Package, sheets: dict, need: dict, beside: dict, before: bytes | None, notes, timeout: float, base: bytes | None, steps) -> tuple[dict, list]:
    """({sheet: {(row, column): result}} as LibreOffice works them out from a cut copy, {} when it could not; the functions it doesn't know and nothing is known of)."""
    from meshpool_harness import xl_cells as XC
    from meshpool_harness import xl_keep
    from meshpool_harness import xl_values as XV
    reads, areas = _reads(k, sheets), _Areas()
    live = any(c.kind == "dataTable" for cells in need.values() for c in cells.values())
    areas.all = live
    by: dict = {}                                                   # what each formula reads, for those that rest on one that can't be worked out
    for title, cells in need.items():
        for at, c in cells.items():
            if c.text:
                found, _, anywhere = reads.of(c.text, title, at)
                areas.all |= anywhere
                areas.add(found)
                by[title, at] = found, anywhere
    tmp = Path(tempfile.mkdtemp(prefix="meshpool-cut-"))
    try:
        cut = tmp / path.name
        _file(k, {s.part: _cut(s, need.get(t, {}), beside.get(t, set()), areas, live, False) for t, s in sheets.items()}, cut)
        got = _by_libreoffice(cut, {t: set(need.get(t, ())) | beside.get(t, set()) for t in need.keys() | beside.keys()}, timeout)
        if not got:
            return {}, []
        texts = {(t, c.ref): c.text for t, cells in need.items() for c in cells.values() if c.text}
        vals = {(t, need[t][at].ref): XV.own_error(need[t][at].text, v) for t, cells in got.items() for at, v in cells.items() if at in need.get(t, ())}
        kept: dict = {}
        if before and any(XC.is_error(vals.get(x)) or xl_keep._CATCH.search(f) or _strange(f) for x, f in texts.items()):
            old, at = _before(before, base, steps, need, live, tmp / "before.xlsx") if base else (before, None)
            new, said = xl_keep.keep(cut, texts, vals, old, timeout, at)
            kept = {x: v for x, v in new.items() if x not in vals or v is not vals[x]}
            vals = new
            if said and notes is not None:
                notes.append(said)
        first = {(t, _at(ref)) for (t, ref), f in texts.items() if (t, ref) not in kept and _unknown(f, vals.get((t, ref)))}
        lost = set(first)
        while more := {x for x, (found, anywhere) in by.items() if x not in lost and (x[0], need[x[0]][x[1]].ref) not in kept
                       and (anywhere and lost or any((t.casefold(), r0 <= at[0] <= r1, c0 <= at[1] <= c1) == (s, True, True) for t, at in lost for s, r0, c0, r1, c1 in found))} if lost else ():
            lost |= more                                            # what rests on a result nobody here knows isn't known either
        for (t, ref), v in vals.items():
            got[t][_at(ref)] = v
        _as_excel_says(by, need, got)
        unknown = list(dict.fromkeys(fn for t, at in sorted(first) for fn in _strange(need[t][at].text)))
        return {t: {at: v for at, v in cells.items() if (t, at) not in lost and v is not None} for t, cells in got.items()}, unknown
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _as_excel_says(by: dict, need: dict, got: dict) -> None:
    """A formula that lost what it read shows #REF! in Excel, and so does what reads it. LibreOffice shows #NAME? or #VALUE! where the sheet's name still stands before #REF!."""
    other = ("#NAME?", "#VALUE!")
    wrong = {(t, at) for t, cells in got.items() for at, v in cells.items() if v in other and (t, at) in by}
    todo = {(t, at) for t, cells in got.items() for at, v in cells.items() if (t, at) in by and (v == "#REF!" or (t, at) in wrong and "#REF!" in re.sub(r'"[^"]*"', "", need[t][at].text))}
    while todo:
        for t, at in todo:
            got[t][at] = "#REF!"
        wrong -= todo
        todo = {x for x in wrong if any((t.casefold(), r0 <= at[0] <= r1, c0 <= at[1] <= c1) == (s, True, True) for t, at in todo for s, r0, c0, r1, c1 in by[x][0])}


_ASKED: dict = {}                                                   # a column of formulas asks the same question a hundred thousand times


def _strange(formula: str) -> list:
    """The functions of a formula that LibreOffice doesn't know."""
    from meshpool_harness import xl_cells as XC
    from meshpool_harness.xl_carry import _ROW
    shape = _ROW.sub(r"\1", formula)
    got = _ASKED.get(shape)
    if got is None:
        if len(_ASKED) > 5000:
            _ASKED.clear()
        got = _ASKED[shape] = XC.unknown_functions(formula)
    return got


def _unknown(formula: str, value) -> bool:
    """LibreOffice shows an error because it doesn't know a function that Excel has. An add-in's or a misspelled one shows #NAME? in Excel, too."""
    from meshpool_harness import xl_cells as XC
    return bool(XC.is_error(value) and set(XC._not_known_here(formula, value)) - set(XC.own_functions(formula)))


def _before(before: bytes, base: bytes, steps, need: dict, live: bool, to: Path) -> tuple[bytes, dict]:
    """(the workbook as it was, cut to these formulas with the results they had and to what they read there; {(sheet, "B2") now: the cell that held the formula then}).
    A formula the steps wrote, or that reads #REF! because what it read was deleted, has no cell from before."""
    k, now, sheets, mine, at = PK.Package(before), PK.Package(base), {}, {}, {}
    parts = {s["name"]: s["part"] for s in now.sheets()}
    for s in k.sheets():
        if s["kind"] != "worksheet":
            continue
        x = sheets[s["name"]] = Sheet(s["name"], s["part"], k.text(s["part"]))
        place = steps.places.get(x.title) if steps else None
        title = place.title if place else x.title
        want = need.get(title)
        if not want or title not in parts:
            continue
        came = {x: x for x in want}
        if place and place.moves():
            most = [max(at[i] for at in want) + sum(max(0, -m.n) for m in place.maps) for i in (0, 1)]
            rows, cols = ({t: i for i in range(1, n + 1) if (t := place.one(axis, i))} for axis, n in zip(("row", "col"), most))
            came = {(rows[r], cols[c]): (r, c) for r, c in want if r in rows and c in cols}
        mine[x.title] = x.formulas(set(came))
        then = Sheet(title, parts[title], now.text(parts[title])).formulas(set(want))
        for was, c in mine[x.title].items():
            there = came[was]
            if there in then and then[there].text == want[there].text and ("#REF!" in c.text or "#REF!" not in want[there].text):
                at[title, want[there].ref] = x.title, c.ref
    reads, areas = _reads(k, sheets), _Areas()
    areas.all = live
    for title, cells in mine.items():
        for where, c in cells.items():
            if c.text:
                found, _, anywhere = reads.of(c.text, title, where)
                areas.all |= anywhere
                areas.add(found)
    _file(k, {x.part: _cut(x, mine.get(t, {}), set(), areas, live, True) for t, x in sheets.items()}, to)
    return to.read_bytes(), at


def _by_libreoffice(path: Path, want: dict, timeout: float) -> dict:
    """{sheet: {(row, column): result}} of these cells after LibreOffice calculated the file; "" is an empty text."""
    from meshpool_harness import xl_values as XV
    made = XV.calculated_file(path, timeout)
    if made is None:
        return {}
    file, tmp = made
    try:
        return _results(PK.Package(Path(file).read_bytes()), want)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _results(k: PK.Package, want: dict) -> dict:
    """{sheet: {(row, column): result}} stored in the workbook for these cells; "" is an empty text."""
    from meshpool_harness import xl_values as XV
    texts, out = None, {}
    for s in k.sheets():
        if not want.get(s["name"]):
            continue
        cells = out[s["name"]] = {}
        for at, (kind, text) in Sheet(s["name"], s["part"], k.text(s["part"])).shown(want[s["name"]]).items():
            if kind == "s":
                texts = XV._shared_strings(k._zip) if texts is None else texts
                cells[at] = texts[int(text)]
            elif kind in ("str", "e", "inlineStr"):
                cells[at] = unescape(text)
            elif text:
                cells[at] = text.strip() == "1" if kind == "b" else float(text)
    return out


class _Any:
    """Every place of a sheet."""

    def __contains__(self, at) -> bool:
        return True


def bring_up(path, made, wb) -> tuple[int, list]:
    """The results stored in the workbook at `path` that aren't what its formulas come to, and those that are missing, taken from `made`, a copy that LibreOffice
    calculated. wb: the workbook's formulas (openpyxl). Returns (how many were stored, ["Sheet!B2"] of the formulas whose result can't be known here: a function
    LibreOffice doesn't know, another file, and what rests on them. They keep what they show)."""
    from meshpool_harness import fsio, xl_carry
    from meshpool_harness import xl_cells as XC
    from meshpool_harness import xl_values as XV
    path = Path(path)
    k = PK.Package(path.read_bytes())
    sheets, cells, want, first = {}, {}, {}, {}
    for s in k.sheets():
        if s["kind"] == "worksheet":
            x = sheets[s["name"]] = Sheet(s["name"], s["part"], k.text(s["part"]))
            if found := x.formulas(_Any()):
                cells[x.title] = found
                want[x.title] = set(found) | {(r, c) for f in found.values() if f.area for c0, r0, c1, r1 in [_box(f.area)] for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)}
    had, now = _results(k, want), _results(PK.Package(Path(made).read_bytes()), want)
    for title, found in cells.items():
        for at, c in found.items():
            v = now.get(title, {}).get(at)
            if XC.is_error(v):
                v = XV.own_error(c.text, v)
                now[title][at] = v
            if XC.is_error(v) and "[" in c.text and not XC.is_error(had[title].get(at)) or c.text and _strange(c.text):
                first.setdefault(title, set()).add(at)
    unsure = xl_carry.rests_on(wb, first, set()) if first else {}
    new, left = {}, []
    for title, them in want.items():
        for at in them:
            if at in unsure.get(title, ()):
                left += [f"{title}!{XR.name_of('col', at[1])}{at[0]}"] if at in cells[title] else []
                continue
            if at not in now.get(title, {}):                        # no result: a what-if table that can't be worked out here (xl_tables), or an empty cell beside an array
                left += [f"{title}!{XR.name_of('col', at[1])}{at[0]}"] if at in cells[title] and at in had[title] else []
                continue
            v = now[title][at]
            if at not in had[title] or not _alike(had[title][at], v):
                new.setdefault(title, {})[at] = v
    for title, them in new.items():
        k.write(sheets[title].part, _written(sheets[title], them, {}))
    if k.changed():
        fsio.atomic_write_bytes(path, k.bytes())
        XV.known(path, "")
    return sum(map(len, new.values())), left


def _alike(a, b) -> bool:
    if isinstance(a, bool) or isinstance(b, bool) or not (isinstance(a, float) and isinstance(b, float)):
        return a == b
    return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))


def _written(sheet: Sheet, vals: dict, old: dict) -> str:
    """The sheet with these results in its cells. A result that is the one the cell had keeps its text."""
    from datetime import date, datetime, time, timedelta

    from meshpool_harness.xl_values import _ERRORS
    p, refs, done = sheet.p, {XR.name_of("col", c) + str(r): (r, c) for r, c in vals}, set()
    value = re.compile(rf"\s*<{re.escape(p)}v(?:\s[^<>]*)?(?:/>|>[^<]*</{re.escape(p)}v>)")

    def result(v):
        if isinstance(v, bool):
            return "b", str(int(v))
        if isinstance(v, (datetime, date, time, timedelta)):
            from openpyxl.utils.datetime import to_excel
            v = float(to_excel(v))
        if isinstance(v, (int, float)):
            return None, str(int(v)) if float(v).is_integer() and abs(v) < 1e15 else repr(float(v))
        return "e" if v in _ERRORS else "str", escape(str(v))

    def same(had, kind, text) -> bool:
        if (had[0] if had[0] != "n" else None) != kind:
            return False
        if kind is not None:
            return unescape(had[1]) == unescape(text)
        try:
            a, b = float(had[1]), float(text)
        except ValueError:
            return False
        return abs(a - b) <= 1e-14 * max(abs(a), abs(b))

    def sub(m):
        ref = _REF.search(m[1] or "")
        if not ref or ref[1] not in refs:
            return m[0]
        at = refs[ref[1]]
        done.add(at)
        kind, text = result(vals[at])
        if at in old and same(old[at], kind, text):
            text = old[at][1]
        return f"{PK.with_attr(f'<{p}c{m[1]}>', 't', kind)}{value.sub('', m[2] or '')}<{p}v>{text}</{p}v></{p}c>"
    if len(refs) <= 50 and (few := sheet.few(refs)) is not None:
        out, end = [], 0
        for a, b in sorted(few.values()):
            out += [sheet.xml[end:a], sub(sheet.cell.match(sheet.xml, a))]
            end = b
        return "".join(out) + sheet.xml[end:]
    head, data, tail = PK.split_cells(sheet.xml)
    data = sheet.cell.sub(sub, data)
    new: dict = {}
    for r, c in sorted(vals.keys() - done):                         # a cell an array fills that the file doesn't have
        kind, text = result(vals[r, c])
        new.setdefault(r, []).append((c, f'<{p}c r="{XR.name_of("col", c)}{r}"{f" t={chr(34)}{kind}{chr(34)}" if kind else ""}><{p}v>{text}</{p}v></{p}c>'))
    return head + (_with_cells(sheet, data, new) if new else data) + tail


def _with_cells(sheet: Sheet, data: str, new: dict) -> str:
    """The rows with these cells in them, {row: [(column, its XML)]}, each at its place."""
    p, out, last, end = sheet.p, [], 0, 0

    def rows(before):
        return [f'<{p}row r="{r}">{"".join(x for _, x in new.pop(r))}</{p}row>' for r in sorted(new) if r < before]
    for m in sheet.row.finditer(data):
        said = re.search(r"""\sr=["'](\d+)""", m[1] or "")
        last = int(said[1]) if said else last + 1
        out += [data[end:m.start()], *(rows(last) if said else ())]
        end = m.end()
        if last in new:
            cells = [(_at(_REF.search(x[1])[1])[1], x[0]) for x in sheet.cell.finditer(m[2] or "")] + new.pop(last)
            attrs = re.sub(r"""\sspans=(?:"[^"]*"|'[^']*')""", "", m[1] or "")
            out.append(f"<{p}row{attrs}>{''.join(x for _, x in sorted(cells))}</{p}row>")
        else:
            out.append(m[0])
    return "".join([*out, data[end:], *rows(1 << 30)])
