"""What a change to a workbook does to the rest of it, counted: each case is a workbook and a few operations. They are done by the tool the app itself uses
(edit_office_file), and the WHOLE file is compared with the one before: what should have changed must have, and nothing else may.

    . testkit/swarm_env.sh
    python testkit/edit_exam.py                      the 60 changes of app/tests/edit_cases.py on the 20 workbooks of app/tests/edit_books.py
    python testkit/edit_exam.py --part 1/4           a quarter of them, about a minute
    python testkit/edit_exam.py DIR                  the cases in DIR
    python testkit/edit_exam.py DIR --only "insert a column" --json out.json      one kind, one file or one id; the whole result as JSON
    python testkit/edit_exam.py --facts book.xlsx    everything the exam compares in a workbook, in the words a case uses
    python testkit/edit_exam.py DIR --keep OUT       keeps each changed workbook in the folder OUT, to open and look at

Exit code: 0 when every case is right, 1 when one isn't, 2 when the list of cases can't be used or LibreOffice isn't here.

THE FORMAT OF THE CASES. DIR is a folder outside the repository: who builds the tool must not read the cases. It holds the workbooks (.xlsx or .xlsm, saved
by Excel or LibreOffice so that they hold results) and one file cases.json, a list with one entry for each case:

    [{"file": "hotel.xlsx", "kind": "change an input", "operations": [{"op": "set_cell", "sheet": "Inputs", "cell": "B2", "value": 8}],
      "cells": {"Inputs!B2": 0.08}, "says": ["8%"]},
     {"file": "hotel.xlsx", "kind": "insert a column", "operations": [{"op": "insert_columns", "sheet": "Model", "column": "D", "count": 1}],
      "moves": [["Model", "col", 4, 1]]},
     {"file": "hotel.xlsx", "kind": "add a line", "operations": [{"op": "add_row", "sheet": "Costs", "after": 6, "values": ["Energy", -4]}],
      "moves": [["Costs", "row", 7, 1]], "cells": {"Costs!A7": "Energy", "Costs!B7": -4, "Costs!B9": "=SUM(B4:B8)"}},
     {"file": "hotel.xlsx", "kind": "must be refused", "operations": [{"op": "delete_sheet", "sheet": "Inputs"}], "refused": true}]

    file        the workbook, by its path inside DIR. Many cases can use one: each works on a copy.
    kind        what is done, in any words. The table has one line for each.
    operations  what edit_office_file is given, as the assistant would write it. All are done in one call, in this order.
    id          a name for the case, if you like. Without it the case is called by its number.

What should have changed. Whatever isn't listed must be as it was, so list all of it. Addresses are those AFTER the change.

    cells       {"Model!D2": what is in the cell}: a number, a text, true or false, "=C2*1.1" for a formula, "date 2026-03-31" for a date, null for an empty
                cell. A formula in every cell of a range that is filled with it is written out cell by cell. "any": what is in it isn't judged.
    results     {"Model!D7": 41.2}: what a formula comes to, worked out by you. LibreOffice's result is held against it.
    moves       rows and columns that go in or out, in order: ["Model", "col", 4, 1] one new column before the 4th, ["Model", "row", 7, -2] rows 7 and 8
                out. Also ["Model", "rename", "Plan"], ["Old", "delete"], ["New", "add"]. The exam then moves every address in the workbook by its own rules
                (Excel's), and LibreOffice does the same insertion on its own: the tool has to agree with both. Not in need of listing after a move: formulas,
                names, charts, rules that only moved or grew, and the new lines themselves, which look like the line before them.
    looks       {"Model!E2": "like Model!D2"} or {"Model!D2": {"font": {"color": "0000FF"}, "number": "0.0%"}}: how a cell looks where that changed. Only the
                parts named are changed. A range and a range of the same size work too: {"Model!E1:E7": "like Model!D1:D7"}. "any": not judged.
    facts       anything else, by its name in --facts: {"panes of Model": "C2", "name net": "Model!$B$7:$E$7", "column Model!B": {"width": 18}}. null: gone.
                "any": not judged.
    says        words the reply must have. names: cells the reply must name, such as "Model!D4".
    refused     true: nothing may be done. The reply is an error in plain words, the file keeps its bytes. Leave out all of the above but says and names.
    libreoffice false: LibreOffice's own insertion is no reference here (it leaves a table as it was when a column goes in, for one). Say why in "note".

Other keys are kept in the result and not used.

HOW IT COUNTS. A case is right when nothing at all is wrong with it. Looked at, each time:
    the cells and formulas of every sheet, and how each cell looks (number format, font, fill, border, alignment, lock)
    the result stored with each formula, against LibreOffice working out the whole workbook again
    names, print areas, colour rules, drop-downs, merged cells, filters, panes, tables, sizes of rows and columns, notes, links, protection, settings
    every other part of the file (charts, pictures, macros, pivots, slicers, sparklines, controls): the same bytes, or after a move the same but for addresses
    that the file is whole: each part has its type, each link its part, rows and cells are in order, the calculation chain names formulas only
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT / "app", ROOT / "app" / "tests"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

SYSTEM_PYTHON = "/usr/bin/python3"
LAST = {"col": 1 << 14, "row": 1 << 20}
ANY = "any"
KEYS = {"cells": dict, "results": dict, "moves": list, "looks": dict, "facts": dict, "says": list, "names": list, "refused": bool, "libreoffice": bool, "operations": list}


class BadList(ValueError):
    """The cases can't be used as they are; the message says which entry and why."""


# ------------------------------------------------------------------------------------------------ addresses, by the exam's own rules
def letters(n: int) -> str:
    out = ""
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def number(col: str) -> int:
    n = 0
    for ch in col.upper():
        n = n * 26 + ord(ch) - 64
    return n


_WORD = r"[^\W\d][\w.]*"
_TOKEN = re.compile(rf'''"(?:[^"]|"")*"                                       # a text
    |(?P<sheet>(?:'(?:[^']|'')+'|(?:\[\d+\])?{_WORD}|\[\d+\])!)?              # the sheet
     (?:(?P<c1>\$?[A-Za-z]{{1,3}})(?P<r1>\$?\d+)(?P<two>:(?P<c2>\$?[A-Za-z]{{1,3}})(?P<r2>\$?\d+))?
       |(?P<cc>\$?[A-Za-z]{{1,3}}:\$?[A-Za-z]{{1,3}})|(?P<rr>\$?\d+:\$?\d+))(?![\w(.!\[])
    |(?:'(?:[^']|'')+'|\[\d+\]{_WORD}|{_WORD})!?(?:\[(?:[^\[\]]|\[[^\[\]]*\])*\])?   # a word, a name, a column of a table
    |\d+(?:\.\d+)?(?:[eE][+-]?\d+)?''', re.VERBOSE)


def plain_sheet(prefix: str) -> str:
    s = prefix.rstrip("!")
    return s[1:-1].replace("''", "'") if s[:1] == "'" else s


def quoted(sheet: str) -> str:
    return sheet if re.fullmatch(_WORD, sheet) and not re.fullmatch(r"[A-Za-z]{1,3}\d+|[RrCc]\d*", sheet) else "'" + sheet.replace("'", "''") + "'"


class Move:
    """One line of `moves`."""

    def __init__(self, move: list):
        self.sheet, self.what = str(move[0]), str(move[1])
        self.at, self.n = (int(move[2]), int(move[3])) if self.what in LAST else (0, 0)
        self.new = str(move[2]) if self.what == "rename" else ""

    def line(self, k: int):
        """Where a row or column is now; None when it is gone."""
        if k < self.at:
            return k
        if self.n < 0 and k < self.at - self.n:
            return None
        return k + self.n if k + self.n <= LAST[self.what] else None

    def span(self, a: int, z: int):
        """Where a run of lines is now: it grows with what goes in between its ends and loses what goes out."""
        if self.n > 0:
            return (a, z) if (a, z) == (1, LAST[self.what]) else (a + self.n if a >= self.at else a, min(LAST[self.what], z + self.n if z >= self.at else z))
        out = self.at - self.n                                          # the first line that stays behind those taken out
        a2 = a if a < self.at else self.at if a < out else a + self.n
        z2 = z if z < self.at else self.at - 1 if z < out else z + self.n
        return (a2, LAST[self.what] if (a, z) == (1, LAST[self.what]) else z2) if a2 <= z2 else None

    def box(self, c1: int, r1: int, c2: int, r2: int):
        got = self.span(c1, c2) if self.what == "col" else self.span(r1, r2)
        if got is None:
            return None
        return (got[0], r1, got[1], r2) if self.what == "col" else (c1, got[0], c2, got[1])

    def area(self, ref: str):
        """A1, A1:C3, A:C or 1:3 without a sheet, after the move. None when it is gone."""
        if self.what not in LAST:
            return ref
        m = re.fullmatch(r"(\$?)([A-Za-z]{1,3})?(\$?)(\d+)?(?::(\$?)([A-Za-z]{1,3})?(\$?)(\d+)?)?", ref)
        if not m:
            return ref
        c1, r1 = number(m[2]) if m[2] else 1, int(m[4]) if m[4] else 1
        two = ":" in ref
        c2 = (number(m[6]) if m[6] else LAST["col"]) if two else c1
        r2 = (int(m[8]) if m[8] else LAST["row"]) if two else r1
        if not two and not (m[2] and m[4]):
            return ref
        got = self.box(c1, r1, c2, r2)
        if got is None:
            return None
        d = (m[1] if m[2] else "", m[3] if m[2] else m[1] or m[3])      # in $1:$3 the first $ is the row's
        e = (m[5] if m[6] else "", m[7] if m[6] else m[5] or m[7]) if two else ("", "")
        one = (d[0] + letters(got[0]) if m[2] else "") + (d[1] + str(got[1]) if m[4] else "")
        return one + (":" + (e[0] + letters(got[2]) if m[6] else "") + (e[1] + str(got[3]) if m[8] else "") if two else "")

    def areas(self, text: str) -> str:
        return " ".join(a for a in (self.area(x) for x in text.split()) if a)

    def formula(self, text, home: str):
        """A formula, or any text with addresses, of the sheet `home`."""
        if not isinstance(text, str):
            return text

        def one(m):
            if not (m["c1"] or m["cc"] or m["rr"]):
                word = m[0]
                return quoted(self.new) + "!" if self.what == "rename" and word.endswith("!") and plain_sheet(word).casefold() == self.sheet.casefold() else word
            sheet = m["sheet"] or ""
            if (plain_sheet(sheet) if sheet else home).casefold() != self.sheet.casefold():
                return m[0]
            ref = m[0][len(sheet):]
            if self.what == "rename":
                return (quoted(self.new) + "!" if sheet else "") + ref
            if self.what == "delete":
                return "#REF!" if sheet else m[0]
            return sheet + (self.area(ref) or "#REF!")
        return _TOKEN.sub(one, text)

    def home(self, sheet: str):
        """The sheet's name now, None when it is gone."""
        same = sheet.casefold() == self.sheet.casefold()
        return self.new if same and self.what == "rename" else None if same and self.what == "delete" else sheet


def normal(text):
    """A formula without the quotes a sheet's name doesn't need, and =+ as =."""
    if not isinstance(text, str):
        return text
    return _TOKEN.sub(lambda m: quoted(plain_sheet(m["sheet"])) + "!" + m[0][len(m["sheet"]):] if m["sheet"] and "[" not in m["sheet"] else m[0], text)


# ------------------------------------------------------------------------------------------------ XML
def tag(el) -> str:
    return el.tag.rpartition("}")[2] if isinstance(el.tag, str) else ""


_QUIET = re.compile(r"revision|/2009/9/ac$|markup-compatibility")         # ids of a save, the height of the letters, what an old program may skip


def dump(el, rels: dict | None = None, skip=()) -> str:
    """An element as text that is the same for the same content: prefixes, the order of attributes and spaces between elements don't count."""
    name = tag(el)
    if name in skip:
        return ""
    attrs = []
    for k, v in sorted(el.attrib.items()):
        ns, _, short = k.rpartition("}")
        if ns and _QUIET.search(ns.strip("{")):
            continue
        attrs.append(f'{short}="{(rels or {}).get(v, v) if ns.endswith("relationships") else v}"')
    kids = "".join(dump(k, rels, skip) for k in el)
    text = el.text if el.text and (el.text.strip() or not len(el)) else ""
    return f"<{' '.join([name, *attrs])}>{text}{kids}</{name}>"


def short(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()[:12] if len(text) > 300 else text


# where an address stands in the parts of a file: elements whose text is one, and attributes that hold one
_REF_TEXT = {"f", "sqref", "formula1", "formula2", "formula", "FmlaLink", "FmlaRange", "FmlaMacro", "calculatedColumnFormula", "totalsRowFormula"}
_REF_ATTR = {"textlink", "fmlaLink", "fmlaRange", "ref", "sqref", "topLeftCell", "activeCell"}
_CACHES = ("numCache", "strCache", "multiLvlStrCache", "numLit")


def addresses(root, rels: dict | None = None) -> tuple:
    """(the part as text without its addresses, [(what, address)]). Stored figures of a chart are left out: they follow the cells."""
    found, stays = [], {}
    for el in root.iter():
        name = tag(el)
        if name in ("twoCellAnchor", "anchor"):                         # what moves with its cells and keeps its size, and what does neither
            how = el.get("editAs", "twoCell") if name == "twoCellAnchor" else "twoCell" if el.get("sizeWithCells") == "1" else "oneCell" if el.get("moveWithCells") == "1" else "absolute"
            stays.update({id(k): {"twoCell": "", "oneCell": " with its size", "absolute": " fixed"}[how] for k in el})
        if name in _REF_TEXT and el.text and el.text.strip():
            found.append((name, el.text.strip()))
            el.text = "@"
        for k, v in list(el.attrib.items()):
            if k in _REF_ATTR and v:
                src = el.get("sheet") if name == "worksheetSource" else None        # what a pivot table reads, on the sheet it names
                found.append(("source", f"{quoted(src)}!{v}") if src else (k, v))
                el.set(k, "@")
                if src:
                    el.set("sheet", "@")
        if name in ("from", "to"):
            at = {tag(k): k for k in el}
            if "col" in at and "row" in at:
                found.append((name + stays.get(id(el), ""), f"{letters(int(at['col'].text) + 1)}{int(at['row'].text) + 1}"))
                at["col"].text = at["row"].text = "@"
        if name == "Anchor" and el.text:                                # of an old control: column, offset, row, offset, twice
            v = [int(x) for x in re.findall(r"-?\d+", el.text)]
            if len(v) == 8:
                found += [("from", f"{letters(v[0] + 1)}{v[2] + 1}"), ("to of a control", f"{letters(v[4] + 1)}{v[6] + 1}")]
                el.text = f"@ {v[1]} {v[3]} {v[5]} {v[7]}"
        if name in ("Row", "Column") and (el.text or "").strip().isdigit():
            found.append((name, el.text.strip()))
            el.text = "@"
    return dump(root, rels, _CACHES), found


class File:
    """A workbook's parts and what links them."""

    def __init__(self, p):
        self.path = Path(p)
        with zipfile.ZipFile(p) as z:
            self.parts = {n: z.read(n) for n in z.namelist() if not n.endswith("/")}
        self.xml: dict = {}
        self.book = next((n for n in self.parts if re.fullmatch(r"xl/workbook\d*\.xml", n)), "xl/workbook.xml")
        ids = self.rels(self.book)
        self.sheets = {s.get("name"): ids.get(next((v for k, v in s.attrib.items() if k.endswith("}id")), ""), "") for s in self.root(self.book).iter() if tag(s) == "sheet"}
        self.owner: dict = {}
        for title, n in self.sheets.items():
            todo = [n]
            while todo:
                n = todo.pop()
                if n in self.parts and n not in self.owner:
                    self.owner[n] = title
                    todo += [t for t in self.rels(n).values() if "://" not in t and "pivotCache" not in t]

    def root(self, n: str):
        """A fresh tree each time: addresses() blanks what it reads."""
        return ET.fromstring(re.sub(rb"<!DOCTYPE[^>]*>", b"", self.parts[n]))

    def rels(self, n: str) -> dict:
        """{id: the part it leads to, or the address outside}."""
        if n not in self.xml:
            folder, _, name = n.rpartition("/")
            raw, out = self.parts.get(f"{folder}/_rels/{name}.rels"), {}
            for r in ET.fromstring(raw) if raw else []:
                to = r.get("Target", "")
                if r.get("TargetMode") != "External":
                    here = [] if to.startswith("/") else folder.split("/")
                    for q in to.strip("/").split("/"):
                        here = here[:-1] if q == ".." else here if q == "." else [*here, q]
                    to = "/".join(here)
                out[r.get("Id")] = to
            self.xml[n] = out
        return self.xml[n]


# ------------------------------------------------------------------------------------------------ what a workbook holds
def _colour(c) -> str:
    if c is None:
        return ""
    v = getattr(c, c.type, None)
    return (str(v)[-6:] if c.type == "rgb" else f"{c.type} {v}") + (f" {c.tint:+.2f}" if c.tint else "")


def _look(c) -> dict:
    f, b, a, k = c.font, c.border, c.alignment, c.protection
    font = {"name": f.name, "size": f.sz, "color": _colour(f.color), "bold": bool(f.b), "italic": bool(f.i), "underline": f.u or "", "strike": bool(f.strike)}
    line = {s: f"{e.style} {_colour(e.color)}".strip() for s in ("left", "right", "top", "bottom", "diagonal") if (e := getattr(b, s)) is not None and e.style}
    fill = c.fill
    paint = f"{fill.fill_type} {_colour(fill.fgColor)}" if getattr(fill, "fill_type", None) else dump_plain(fill) if type(fill).__name__ == "GradientFill" else ""
    align = {n: v for n in ("horizontal", "vertical", "wrap_text", "indent", "text_rotation", "shrink_to_fit", "readingOrder") if (v := getattr(a, n))}
    return {"number": c.number_format, "font": font, "fill": paint, "border": line, "align": align, "locked": k.locked is not False, "hidden": bool(k.hidden), "style": c.style}


def dump_plain(o) -> str:
    return re.sub(r"\s+", " ", repr(o))


def _value(v):
    kind = type(v).__name__
    if kind == "ArrayFormula":
        return f"array {v.ref} {v.text}"
    if kind == "DataTableFormula":
        return f"what-if table {v.ref} {v.r1 or ''} {v.r2 or ''}".strip()
    if kind == "CellRichText":
        return "rich " + "".join(f"[{'b' if x.font.b else ''}{'i' if x.font.i else ''}{_colour(x.font.color)}]{x.text}[]" if hasattr(x, "font") else str(x) for x in v)
    if isinstance(v, (dt.datetime, dt.date)):
        return "date " + (v.strftime("%Y-%m-%d %H:%M:%S").removesuffix(" 00:00:00") if isinstance(v, dt.datetime) else v.isoformat())
    if isinstance(v, (dt.time, dt.timedelta)):
        return f"time {v}"
    return v


def _within(area: str) -> set:
    """The addresses of an area, but for its first cell."""
    a, b = _first(area), _first(area.rpartition(":")[2])
    return {f"{letters(c)}{r}" for r in range(a[1], b[1] + 1) for c in range(a[0], b[0] + 1)} - {f"{letters(a[0])}{a[1]}"}


def _pivots(f: File) -> dict:
    """{sheet: [the area each of its pivot tables stands in]}: what it shows is worked out again by the program that opens it."""
    out: dict = {}
    for n, t in f.owner.items():
        if re.fullmatch(r"xl/pivotTables/[^/]+\.xml", n):
            out.setdefault(t, []).extend(el.get("ref") for el in f.root(n) if tag(el) == "location" and el.get("ref"))
    return out


def facts(p) -> dict:
    """Everything the exam compares in a workbook, by name. "result Model!D2" are the stored results, "rest of ..." what has no name of its own."""
    import openpyxl
    f = File(p)
    wb, results = openpyxl.load_workbook(p, rich_text=True), openpyxl.load_workbook(p, data_only=True)
    plain, looks, out = None, {}, {"sheets": list(f.sheets)}
    for ws in wb.worksheets:
        t = ws.title

        def look(c):
            key = tuple(c._style)
            if key not in looks:
                looks[key] = _look(c)
            return looks[key]
        if plain is None:
            blank = openpyxl.cell.Cell(ws, row=1, column=1)
            plain = _look(blank)
            out["look of an empty cell"] = plain
        filled = {a for x in ws._cells.values() if type(x.value).__name__ in ("ArrayFormula", "DataTableFormula") for a in _within(x.value.ref)}
        for (r, c), cell in sorted(ws._cells.items()):
            at = f"{t}!{letters(c)}{r}"
            if f"{letters(c)}{r}" in filled:                            # filled by a formula in another cell: a result, no figure of its own
                out[f"result {at}"] = _value(cell.value)
            elif cell.value is not None:
                out[at] = _value(cell.value)
                if cell.data_type == "f" and results[t]._cells.get((r, c)) is not None:
                    out[f"result {at}"] = _value(results[t]._cells[r, c].value)
            if cell.has_style and look(cell) != plain:
                out[f"look {at}"] = look(cell)
            if getattr(cell, "comment", None) is not None:
                out[f"note {at}"] = f"{cell.comment.author}: {cell.comment.text}"
        for d in ws.column_dimensions.values():
            a, z = d.min or number(d.index), d.max or d.min or number(d.index)
            got = {k: v for k, v in {"width": round(d.width, 2) if d.customWidth or d.width != 13 else None, "hidden": d.hidden, "level": d.outlineLevel, "folded": d.collapsed}.items() if v}
            if d.has_style and look(d) != plain:
                got["look"] = look(d)
            for k in range(a, min(z, 200) + 1) if got else ():
                out[f"column {t}!{letters(k)}"] = got
            if got and z > 200:
                out[f"column {t}!{letters(max(a, 201))}:{letters(z)}"] = got
        for r, d in ws.row_dimensions.items():
            got = {k: v for k, v in {"height": d.height if d.customHeight else None, "hidden": d.hidden, "level": d.outlineLevel, "folded": d.collapsed}.items() if v}
            if d.has_style and look(d) != plain:
                got["look"] = look(d)
            if got:
                out[f"row {t}!{r}"] = got
    _book(f, out)
    for t, n in f.sheets.items():
        if n in f.parts:
            _sheet(f, t, n, out)
    for n in f.parts:
        _part(f, n, out)
    out["file is whole"] = whole(f)
    return out


def _book(f: File, out: dict) -> None:
    rels, titles = f.rels(f.book), list(f.sheets)
    for el in f.root(f.book):
        name = tag(el)
        if name == "definedNames":
            for d in el:
                n, local = d.get("name"), d.get("localSheetId")
                on = f" of {titles[int(local)]}" if local is not None and int(local) < len(titles) else ""
                head = {"_xlnm.Print_Area": "print area", "_xlnm.Print_Titles": "print titles", "_xlnm._FilterDatabase": "filtered area"}.get(n) or f"name {n}"
                out[head + on] = normal(d.text or "")
                more = {k: v for k, v in d.attrib.items() if k not in ("name", "localSheetId") and not (k == "hidden" and n == "_xlnm._FilterDatabase")}
                if more:
                    out[f"{head}{on}, more"] = more
        elif name == "sheets":
            for s in el:
                if s.get("state", "visible") != "visible":
                    out[f"state of {s.get('name')}"] = s.get("state")
        elif name == "calcPr":
            got = {k: v for k, v in el.attrib.items() if k in ("iterate", "iterateCount", "iterateDelta", "fullPrecision", "refMode", "calcMode")}
            if got:
                out["settings"] = got
        elif name == "workbookPr":
            if el.get("date1904") in ("1", "true"):
                out["dates from 1904"] = True
        elif name not in ("fileVersion", "bookViews", "AlternateContent", "revisionPtr", "fileRecoveryPr") and (el.attrib or len(el)):
            out[f"rest of the workbook, {name}"] = short(dump(el, rels))
    if "xl/styles.xml" in f.parts:
        for el in f.root("xl/styles.xml"):
            if tag(el) == "cellStyles":
                out["named styles"] = sorted(s.get("name", "") for s in el)
            elif tag(el) in ("extLst", "colors") or tag(el) == "tableStyles" and len(el):
                out[f"rest of the styles, {tag(el)}"] = short(dump(el))
    app = f.parts.get("docProps/app.xml")
    if app:
        out["made by"] = next((e.text for e in ET.fromstring(app) if tag(e) == "Application"), "")


def _sheet(f: File, t: str, n: str, out: dict) -> None:
    rels, root = f.rels(n), f.root(n)
    dxfs = [dump(d) for el in (f.root("xl/styles.xml") if "xl/styles.xml" in f.parts else []) if tag(el) == "dxfs" for d in el]
    rules, seen = [], {}
    for el in root:
        name = tag(el)
        if name == "conditionalFormatting":
            for r in el:
                if tag(r) != "cfRule":
                    continue
                look = dxfs[int(r.get("dxfId"))] if (r.get("dxfId") or "").isdigit() and int(r.get("dxfId")) < len(dxfs) else ""
                more = {k: v for k, v in sorted(r.attrib.items()) if k not in ("priority", "dxfId")}
                rules.append((int(r.get("priority") or 0), {"on": el.get("sqref"), **more, "formulas": [normal(x.text or "") for x in r if tag(x) == "formula"], "look": look,
                                                            "rest": "".join(dump(x) for x in r if tag(x) != "formula")}))
        elif name == "dataValidations":
            out[f"drop-downs of {t}"] = sorted(({"on": d.get("sqref"), **{k: v for k, v in sorted(d.attrib.items()) if k != "sqref" and "}" not in k and v not in ("0", "false")},
                                                 "formulas": [normal(x.text or "") for x in d]} for d in el), key=lambda d: d["on"])
        elif name == "mergeCells":
            out[f"merged cells of {t}"] = sorted(m.get("ref") for m in el)
        elif name == "sheetViews":
            for v in el:
                pane = next((x for x in v if tag(x) == "pane"), None)
                if pane is not None:
                    a = pane.attrib
                    split = f"{letters(int(float(a.get('xSplit', 0))) + 1)}{int(float(a.get('ySplit', 0))) + 1}" if a.get("state", "").startswith("frozen") else dump(pane)
                    out[f"panes of {t}"] = split
                got = {k: v2 for k, v2 in v.attrib.items() if k not in ("tabSelected", "workbookViewId", "topLeftCell") and "}" not in k and v2 not in ("normal",)}
                if got:
                    out[f"view of {t}"] = got
        elif name == "autoFilter":
            out[f"filter of {t}"] = {"on": el.get("ref"), "rest": "".join(dump(x) for x in el)}
        elif name == "sheetProtection":
            out[f"protection of {t}"] = dict(el.attrib)
        elif name == "hyperlinks":
            for h in el:
                to = next((rels.get(v, v) for k, v in h.attrib.items() if k.endswith("}id")), "")
                out[f"link {t}!{h.get('ref')}"] = " ".join(x for x in (to, h.get("location"), h.get("tooltip")) if x)
        elif name == "sheetPr":
            for x in el:
                if x.attrib and set(x.attrib.values()) != {"1"} or len(x):
                    out[f"{tag(x)} of {t}"] = dump(x)
        elif name == "sheetFormatPr":
            got = {k: v for k, v in el.attrib.items() if k in ("defaultColWidth", "defaultRowHeight", "customHeight", "zeroHeight", "baseColWidth")}
            if got not in ({"defaultRowHeight": "15"}, {"baseColWidth": "8", "defaultRowHeight": "15"}):
                out[f"standard sizes of {t}"] = got
        elif name in ("dimension", "sheetData", "cols", "phoneticPr"):
            continue
        elif name in ("tableParts", "drawing", "legacyDrawing", "legacyDrawingHF", "picture"):
            seen[name] = seen.get(name, 0) + (len(el) or 1)
            out[f"{name} of {t}"] = [str(v) for k, v in sorted((k, rels.get(v, "?")) for x in [el, *el] for k, v in x.attrib.items() if k.endswith("}id"))]
        elif name == "extLst":
            for x in el:
                text, refs = addresses(x, rels)
                key = f"extra of {t}, {next((tag(k) for k in x), x.get('uri'))}"
                out[key] = [[k, normal(v)] for k, v in refs]
                out[f"rest of {key}"] = short(text)
        else:
            text, refs = addresses(el, rels)
            out[f"rest of {t}, {name}"] = short(text)
            if refs:
                out[f"places in {t}, {name}"] = [[k, v] for k, v in refs]
    if rules:
        out[f"colour rules of {t}"] = [r for _, r in sorted(rules, key=lambda x: x[0])]


# parts whose whole content is told by the facts of the workbook, its sheets and its cells
_TOLD = re.compile(r"\[Content_Types\]\.xml|_rels/\.rels|xl/_rels/workbook\d*\.xml\.rels|xl/workbook\d*\.xml|xl/styles\.xml|xl/sharedStrings\.xml|xl/calcChain\.xml|docProps/(?:app|core)\.xml"
                   r"|xl/worksheets/(?:_rels/)?[^/]+")
_MOVING = re.compile(r"xl/(?:charts/chart\w*\.xml|drawings/|ctrlProps/|threadedComments/|pivotTables/[^/]+\.xml|pivotCache/pivotCacheDefinition|tables/|comments(?:/|\d*\.xml)|slicerCaches/|timelineCaches/|queryTables/)[^/]*")


def _part(f: File, n: str, out: dict) -> None:
    """A part beside the sheets: a table by its lines, one that holds addresses as those and the rest, any other by its bytes."""
    if _TOLD.fullmatch(n):
        return
    if n.endswith(".rels"):
        src = n.replace("_rels/", "").removesuffix(".rels")
        out[f"links of {src}"] = sorted(f.rels(src).values())
        return
    if n.startswith("xl/tables/") and n.endswith(".xml"):
        t = f.root(n)
        cols = [c for el in t if tag(el) == "tableColumns" for c in el]
        name = t.get("displayName")
        out[f"table {name}"] = {"on": f"{quoted(f.owner.get(n, '?'))}!{t.get('ref')}", "columns": [c.get("name") for c in cols],
                                "formulas": {c.get("name"): normal(x.text or "") for c in cols for x in c if tag(x) == "calculatedColumnFormula"},
                                "totals": {c.get("name"): c.get("totalsRowLabel") or c.get("totalsRowFunction") for c in cols if c.get("totalsRowLabel") or c.get("totalsRowFunction")},
                                "filter": next((x.get("ref") for x in t if tag(x) == "autoFilter"), "")}
        out[f"rest of table {name}"] = " ".join(f"{k}={v}" for k, v in sorted(t.attrib.items()) if k not in ("ref",) and "}" not in k) + "".join(dump(x) for x in t if tag(x) == "tableStyleInfo")
        return
    if _MOVING.fullmatch(n) and not n.endswith(".rels"):
        try:
            text, refs = addresses(f.root(n), f.rels(n))
        except ET.ParseError:                                           # an old drawing need not be clean XML
            out[f"part {n}"] = hashlib.sha1(f.parts[n]).hexdigest()[:12]
            return
        if n.startswith("xl/comments"):
            return                                                      # each note is a fact of its cell
        out[f"part {n}"] = hashlib.sha1(text.encode()).hexdigest()[:12]
        if refs:
            out[f"addresses in {n}"] = [[k, normal(v)] for k, v in refs]
        out[f"bytes {n}"] = hashlib.sha1(f.parts[n]).hexdigest()[:12]
        return
    out[f"part {n}"] = hashlib.sha1(f.parts[n]).hexdigest()[:12]


def whole(f: File) -> list:
    """What would make Excel repair the file, [] when nothing does."""
    bad, root = [], ET.fromstring(f.parts["[Content_Types].xml"])
    usual = {d.get("Extension", "").lower() for d in root if tag(d) == "Default"}
    own = [d.get("PartName", "").lstrip("/") for d in root if tag(d) == "Override"]
    bad += [f"{n} has no type" for n in f.parts if n != "[Content_Types].xml" and n not in own and n.rpartition(".")[2].lower() not in usual]
    bad += [f"a type for {n}, which is not there" for n in own if n not in f.parts] + [f"two types for {n}" for n in set(own) if own.count(n) > 1]
    for n in f.parts:
        if n.endswith(".rels"):
            folder, _, name = n.rpartition("/")
            src = f"{folder.removesuffix('_rels')}{name.removesuffix('.rels')}"
            if src and src not in f.parts:
                bad.append(f"{n} belongs to nothing")
            for r in ET.fromstring(f.parts[n]):
                if r.get("TargetMode") != "External" and (to := f.rels(src).get(r.get("Id"))) and to.split("#")[0] not in f.parts:
                    bad.append(f"{src or 'the file'} leads to {to}, which is not there")
    strings = len(list(f.root("xl/sharedStrings.xml"))) if "xl/sharedStrings.xml" in f.parts else 0
    xfs = next((len(el) for el in f.root("xl/styles.xml") if tag(el) == "cellXfs"), 1) if "xl/styles.xml" in f.parts else 1
    formula = set()
    for t, n in f.sheets.items():
        if n not in f.parts:
            bad.append(f"the sheet {t} has no part")
            continue
        used, known, row = set(), set(f.rels(n)), 0
        data = f.root(n)
        for el in data.iter():
            used |= {v for k, v in el.attrib.items() if k.endswith("relationships}id")}
        bad += [f"{t} uses {i}, which leads nowhere" for i in sorted(used - known)]
        for r in (r for el in data if tag(el) == "sheetData" for r in el):
            at = int(r.get("r") or row + 1)
            if at <= row:
                bad.append(f"{t}: row {at} comes after row {row}")
            row, col = at, 0
            for c in r:
                ref = c.get("r") or f"{letters(col + 1)}{at}"
                k = number(re.sub(r"\d", "", ref))
                if k <= col or not ref.endswith(str(at)):
                    bad.append(f"{t}!{ref} is out of order")
                col = k
                v = next((x.text for x in c if tag(x) == "v"), None)
                if c.get("t") == "s" and (not (v or "").isdigit() or int(v) >= strings):
                    bad.append(f"{t}!{ref} has a text that is not there")
                if int(c.get("s") or 0) >= xfs:
                    bad.append(f"{t}!{ref} has a look that is not there")
                if any(tag(x) == "f" for x in c):
                    formula.add((t, ref))
    if "xl/calcChain.xml" in f.parts:
        numbers = {s.get("sheetId"): s.get("name") for s in f.root(f.book).iter() if tag(s) == "sheet"}
        sheet = ""
        for c in f.root("xl/calcChain.xml"):
            sheet = numbers.get(c.get("i"), "?") if c.get("i") else sheet
            if (sheet, c.get("r")) not in formula:
                bad.append(f"the calculation chain names {sheet}!{c.get('r')}, which holds no formula")
    return bad[:20] if f.sheets else ["there is no sheet"]


# ------------------------------------------------------------------------------------------------ what it should hold
_CELL = re.compile(r"(?P<kind>look |result |note |link |row |column )?(?P<sheet>.*)!(?P<at>[A-Z]{1,3}\d+(?::[A-Z]{1,3}\d+)?|\d+|[A-Z]{1,3}(?::[A-Z]{1,3})?)", re.DOTALL)


class Either(list):
    """Any one of these is right."""


def _key(k: str, m: Move, titles: list):
    """The name of a fact after the move, None when what it tells of is gone."""
    c = _CELL.fullmatch(k)
    if c and c["sheet"] in titles:
        t = m.home(c["sheet"])
        at = c["at"]
        if t and m.what in LAST and c["sheet"].casefold() == m.sheet.casefold():
            if at.isdigit():
                at = m.line(int(at)) if m.what == "row" else at
            elif at.isalpha():
                k2 = m.line(number(at)) if m.what == "col" else number(at)
                at = letters(k2) if k2 else None
            else:
                at = m.area(at)
        return f"{c['kind'] or ''}{t}!{at}" if t and at else None
    if m.what in ("rename", "delete"):
        o = next((o for t in titles for o in [re.fullmatch(rf"(.+? of |places in ){re.escape(t)}((?:, .*)?)", k, re.DOTALL)] if o and t.casefold() == m.sheet.casefold()), None)
        if o:
            return f"{o[1]}{m.new}{o[2]}" if m.what == "rename" else None
    return k


def _on(m: Move, title: str) -> bool:
    return m.what in LAST and title.casefold() == m.sheet.casefold()


def _first(area: str):
    c = re.match(r"\$?([A-Z]+)\$?(\d+)", area)
    return (number(c[1]), int(c[2])) if c else (1, 1)


def _moved(k: str, v, m: Move, titles: list, owner: dict):
    """The fact's value after the move, None when nothing is left of it."""
    if isinstance(v, Either):
        return Either(None if x is None else _moved(k, x, m, titles, owner) for x in v)
    sheet = next((t for t in titles if k.endswith(f" of {t}") or k.startswith((f"extra of {t},", f"places in {t},"))), "")
    c = _CELL.fullmatch(k)
    if c and c["sheet"] in titles:
        if c["kind"] in ("look ", "note ", "row ", "column ", "link ", "result "):
            return v
        if isinstance(v, str) and v.startswith("=") or isinstance(v, str) and re.match(r"array |what-if table ", v):
            head, ref, rest = re.fullmatch(r"(array |what-if table )?(\S+ )?(.*)", v, re.DOTALL).groups() if not v.startswith("=") else ("", "", v)
            if ref and _on(m, c["sheet"]):
                ref = (m.area(ref.strip()) or "#REF!") + " "
            return (head or "") + (ref or "") + (m.formula(rest, c["sheet"]) or "")
        return v
    if k == "sheets":
        return [t for t in (m.home(t) for t in v) if t] + ([m.sheet] if m.what == "add" else [])
    if k.startswith(("name ", "print area", "print titles", "filtered area")) and isinstance(v, str):
        got = m.formula(v, "")
        return None if "#REF!" in got and k.startswith(("print", "filtered")) else got
    if k.startswith("table ") and isinstance(v, dict):
        t, _, area = v["on"].rpartition("!")
        t = plain_sheet(t)
        if m.home(t) is None:
            return None
        if _on(m, t):
            new, flt = m.area(area), m.area(v["filter"]) if v["filter"] else ""
            return {**v, "on": f"{quoted(t)}!{new}", "filter": flt, "formulas": {a: m.formula(b, t) for a, b in v["formulas"].items()}} if new else None
        return {**v, "on": f"{quoted(m.home(t))}!{area}", "formulas": {a: m.formula(b, t) for a, b in v["formulas"].items()}}
    if k.startswith(("addresses in ", "extra of ", "places in ")):
        home = owner.get(k.removeprefix("addresses in "), "") if k.startswith("addresses") else sheet
        out, off = [], (0, 0)                                           # off: how far the last corner went
        for what, ref in v:
            if what in ("to with its size", "to of a control"):         # Excel keeps the size of a button, or lets it grow with the cells
                ways = []
                for one in ref if isinstance(ref, Either) else [ref]:
                    c, r = _first(one)
                    ways += [f"{letters(c + off[0])}{r + off[1]}", (m.area(one) if _on(m, home) else one) or one]
                out.append([what, ways[0] if what == "to with its size" else Either(dict.fromkeys(ways))])
            elif what.endswith(" fixed"):
                out.append([what, ref])
            elif what in ("sqref", "ref", "from", "to", "from with its size"):
                gone = m.area(ref) if _on(m, home) and " " not in ref else m.areas(ref) if _on(m, home) else ref
                if not gone and what[:4] in ("from", "to"):                 # a chart whose corner goes out stands on the line that takes its place
                    a = _first(ref)
                    gone = f"{letters(m.at)}{a[1]}" if m.what == "col" else f"{letters(a[0])}{m.at}"
                out.append([what, gone or ""])
                if what.startswith("from"):
                    off = tuple(b - a for a, b in zip(_first(ref), _first(gone), strict=True))
            elif what in ("Row", "Column"):
                line = m.line(int(ref) + 1) if _on(m, home) and m.what == ("row" if what == "Row" else "col") else int(ref) + 1
                out.append([what, str(line - 1) if line else ""])
            else:
                out.append([what, m.formula(ref, home)])
        return out
    if k.startswith(("colour rules of ", "drop-downs of ")):
        out = []
        for d in v:
            on = m.areas(d["on"]) if _on(m, sheet) else d["on"]
            if on:
                out.append({**d, "on": on, "formulas": [m.formula(x, sheet) for x in d["formulas"]]})
        return out or None
    if k.startswith("merged cells of ") and _on(m, sheet):
        got = [m.area(a) for a in v]
        return sorted(a for a in got if a and _first(a) != _first(a.rpartition(":")[2])) or None
    if k.startswith("filter of ") and _on(m, sheet):
        on = m.area(v["on"])
        return {**v, "on": on} if on else None
    if k.startswith("panes of ") and _on(m, sheet) and re.fullmatch(r"[A-Z]+\d+", v):
        c, r = _first(v)
        k2 = (c if m.what == "col" else r) - 1                          # the last line that stands still
        gone = sum(m.line(x) is None for x in range(1, k2 + 1)) if m.n < 0 else 0
        if gone and gone == k2:                                         # all of them went out: nothing stands still any more, or what came in their place
            free = f"A{r}" if m.what == "col" else f"{letters(c)}1"
            return Either([v, None if free == "A1" else free])
        k2 = k2 - gone if m.n < 0 else k2 + m.n if m.at <= k2 else k2
        c, r = (k2 + 1, r) if m.what == "col" else (c, k2 + 1)
        return f"{letters(c)}{r}" if (c, r) != (1, 1) else None
    return v


def expected(was: dict, case: dict, owner: dict) -> dict:
    """The facts the workbook should have: those it had, moved, and then the case's own list."""
    now = dict(was)
    for line in case.get("moves") or []:
        m, titles, new = Move(line), now["sheets"], {}
        if m.what != "add" and m.sheet.casefold() not in [t.casefold() for t in titles]:
            raise BadList(f"{case['id']}: there is no sheet {m.sheet} to move")
        for k, v in now.items():
            k2 = _key(k, m, titles)
            if k2 is not None and (v2 := _moved(k, v, m, titles, owner)) is not None:
                new[k2] = v2
        if m.what in LAST and m.n > 0 and m.at > 1:                     # a new line looks like the one before it
            for k, v in now.items():
                c = _CELL.fullmatch(k)
                if not c or c["sheet"].casefold() != m.sheet.casefold() or c["kind"] not in ("look ", "row ", "column ") or c["sheet"] not in titles:
                    continue
                col, row = re.fullmatch(r"([A-Z]*)(\d*)", c["at"]).groups() if ":" not in c["at"] else ("", "")
                if (number(col) if m.what == "col" and col else int(row) if m.what == "row" and row else 0) != m.at - 1:
                    continue
                for i in range(m.n):
                    at = f"{letters(m.at + i)}{row}" if m.what == "col" else f"{col}{m.at + i}"
                    new[f"{c['kind']}{c['sheet']}!{at}"] = v if c["kind"] == "look " else Either([v, None])
        if m.what in LAST and m.n < 0:                                  # the first line of a merged cell went out: its text goes to the next, or with it
            for t in titles:
                for area in now.get(f"merged cells of {t}") or [] if _on(m, t) else []:
                    was_at, left = area.partition(":")[0], m.area(area)
                    head = left and left.partition(":")[0]
                    if left and not m.area(was_at):
                        for kind in ("", "look "):
                            if f"{kind}{t}!{was_at}" in now:
                                new[f"{kind}{t}!{head}"] = Either([now[f"{kind}{t}!{was_at}"], new.get(f"{kind}{t}!{head}")])
        if m.what == "rename":
            owner = {n: m.new if t.casefold() == m.sheet.casefold() else t for n, t in owner.items()}
        now = new
    for at, v in (case.get("cells") or {}).items():
        at = _cell_name(at)
        if v is None:
            now.pop(at, None)
        else:
            now[at] = normal(v) if isinstance(v, str) and v.startswith("=") else v
    base = was["look of an empty cell"]
    for at, v in (case.get("looks") or {}).items():
        for one, model in _pairs(at, v):
            if v == ANY:
                now[f"look {one}"] = ANY
            elif model:
                now[f"look {one}"] = now.get(f"look {model}")
            else:
                old = now.get(f"look {one}") or base
                now[f"look {one}"] = {k: {**old[k], **v[k]} if k in v and isinstance(old[k], dict) and isinstance(v[k], dict) else v.get(k, old[k]) for k in old}
    for k, v in (case.get("facts") or {}).items():
        now[k] = v
    return now


def _cell_name(at: str) -> str:
    sheet, _, ref = at.rpartition("!")
    return f"{plain_sheet(sheet)}!{ref.replace('$', '').upper()}"


def _pairs(at: str, v):
    """[(cell, the cell it looks like or None)] of one line of `looks`."""
    def cells(area):
        sheet, _, ref = _cell_name(area).rpartition("!")
        a, _, z = ref.partition(":")
        (c1, r1), (c2, r2) = _first(a), _first(z or a)
        return [f"{sheet}!{letters(c)}{r}" for r in range(r1, r2 + 1) for c in range(c1, c2 + 1)]
    here = cells(at)
    if isinstance(v, str) and v.startswith("like "):
        there = cells(v[5:])
        if len(there) not in (1, len(here)):
            raise BadList(f"looks: {at} and {v[5:]} are not the same size")
        return list(zip(here, there * len(here) if len(there) == 1 else there, strict=True))
    return [(c, None) for c in here]


def same(a, b) -> bool:
    if isinstance(a, Either):
        return any(same(x, b) for x in a)
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(a, b, rel_tol=1e-12, abs_tol=1e-12)
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(map(same, a, b))
    if isinstance(a, str) and isinstance(b, str):
        return a == b or normal(a) == normal(b)
    return a == b


def told(v) -> str:
    if v is None:
        return "nothing"
    text = json.dumps(v, ensure_ascii=False, default=str) if not isinstance(v, str) else v
    return text if len(text) < 260 else text[:250] + "..."


def _apart(a, b) -> tuple:
    """Only the pieces of two dicts that differ, to read."""
    if isinstance(a, dict) and isinstance(b, dict):
        keys = [k for k in {**a, **b} if not same(a.get(k), b.get(k))]
        inner = {k: _apart(a.get(k), b.get(k)) for k in keys}
        return {k: v[0] for k, v in inner.items()}, {k: v[1] for k, v in inner.items()}
    return a, b


def _homes(k: str) -> list:
    """The list of addresses a fact goes with: the rest of a part has its own beside it."""
    n = re.sub(r"^(?:part|bytes|links of|addresses in) ", "", k)
    rest = k.removeprefix("rest of ")
    return [k, f"addresses in {n}", rest, rest.replace("extra of", "places in")]


def _still_there(k: str, refs) -> list | None:
    """The addresses of a part without those of what went out: a rule, a small chart or a note whose cell is gone, a line that reads only what is gone.
    None when all of it is still there."""
    if not isinstance(refs, list) or not all(isinstance(x, (list, tuple)) and len(x) == 2 for x in refs):
        return None
    groups, one = [], []
    for what, ref in refs:
        one.append([what, ref])
        if what in ("sqref", "Column") or what not in ("Row", "f", "formula1", "formula2") or what == "f" and k.startswith("addresses in "):
            groups.append(one)
            one = []
    groups += [one] if one else []
    left = [g for g in groups if not any(isinstance(r, str) and (r == "" or "#REF!" in r) for _, r in g)]
    return None if len(left) == len(groups) else [x for g in left for x in g]


def compare(want: dict, got: dict, moved: bool, fresh: set, noted: bool = False) -> list:
    """[what is wrong] of the facts a workbook should have and has. fresh: sheets that are new, of which only listed facts are judged.
    noted: the case adds or takes away a note, so the boxes notes are drawn in change with it."""
    covered = {f"{k.removeprefix('merged cells of ')}!{letters(c)}{r}" for f in (want, got) for k, v in f.items() if k.startswith("merged cells of ") for a in v or []
               for (c1, r1), (c2, r2) in [(_first(a), _first(a.partition(":")[2]))] for r in range(r1, r2 + 1) for c in range(c1, c2 + 1) if (c, r) != (c1, r1)}
    left = {k: rest for k, v in want.items() if k.startswith(("addresses in ", "extra of ", "places in ")) and (rest := _still_there(k, v)) is not None}
    out, plain = [], (want.get("look of an empty cell"), got.get("look of an empty cell"))
    for k in dict.fromkeys([*want, *got]):
        a, b = want.get(k), got.get(k)
        if k.startswith("result ") or a == ANY or k == "file is whole" or k.startswith("look ") and k[5:] in covered:       # under a merged cell nobody sees a look
            continue
        if k.startswith("bytes "):
            if not moved and a and b and a != b and not k.startswith("bytes xl/charts/") and not (noted and "drawings/" in k):
                out.append(f"{k[6:]}: other bytes, and nothing moved")
            continue
        if k.startswith("look "):
            a, b = a or plain[0], b or plain[1]
        if isinstance(a, Either):
            if any(same(x, b) for x in a):
                continue
            a = a[0]
        if same(a, b):
            continue
        what = next((w for w in _homes(k) if w in left), None)          # what stood on a line that went out, or read it, may be gone from the part, too
        if what and (k != what and (b or not left[what]) or k == what and same(left[what], b or [])):
            continue
        c = _CELL.fullmatch(k)
        if k not in want and (c and c["sheet"] in fresh and c["kind"] or not c and any(k.endswith(f" of {t}") or f" of {t}, " in k for t in fresh)):
            continue
        if k.startswith(("part ", "bytes ", "addresses in ")) and noted and re.search(r"drawings/(?:vml|comments|legacy)\w*", k):
            continue                                                    # the boxes of the notes, which are listed one by one
        if k.startswith("legacyDrawing of ") and noted and not a:
            continue
        x, y = _apart(a, b)
        out.append(f"{k}: should be {told(x)}, is {told(y)}")
    out += [f"the file is damaged: {x}" for x in got["file is whole"] if x not in want["file is whole"]]
    return out


# ------------------------------------------------------------------------------------------------ LibreOffice
_UNO = '''
import json, sys, time, subprocess, uno
from com.sun.star.beans import PropertyValue
prof, exe, jobs = sys.argv[1], sys.argv[2], json.load(open(sys.argv[3]))
pipe = "exam" + str(abs(hash(prof)))
p = subprocess.Popen([exe, "-env:UserInstallation=" + prof, "--headless", "--norestore", "--accept=pipe,name=" + pipe + ";urp;"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
def pv(k, v):
    x = PropertyValue(); x.Name = k; x.Value = v
    return x
try:
    local = uno.getComponentContext()
    find = local.ServiceManager.createInstanceWithContext("com.sun.star.bridge.UnoUrlResolver", local)
    for _ in range(200):
        try:
            ctx = find.resolve("uno:pipe,name=" + pipe + ";urp;StarOffice.ComponentContext")
            break
        except Exception:
            time.sleep(.25)
    desk = ctx.ServiceManager.createInstanceWithContext("com.sun.star.frame.Desktop", ctx)
    for src, dst, moves in jobs:
        try:
            doc = desk.loadComponentFromURL(uno.systemPathToFileUrl(src), "_blank", 0, (pv("Hidden", True),))
            for m in moves:
                if m[1] == "add":
                    doc.Sheets.insertNewByName(m[0], doc.Sheets.Count)
                    continue
                s = doc.Sheets.getByName(m[0])
                if s.isProtected():
                    s.unprotect("")
                if m[1] == "rename":
                    s.setName(m[2])
                elif m[1] == "delete":
                    doc.Sheets.removeByName(m[0])
                else:
                    lines = s.Columns if m[1] == "col" else s.Rows
                    (lines.insertByIndex if m[3] > 0 else lines.removeByIndex)(m[2] - 1, abs(m[3]))
            doc.calculateAll()
            doc.storeToURL(uno.systemPathToFileUrl(dst), (pv("FilterName", "Calc MS Excel 2007 XML"),))
            doc.close(True)
        except Exception as e:
            print(dst, repr(e)[:300], file=sys.stderr)
    try:
        desk.terminate()
    except Exception:
        pass
    p.wait(20)
finally:
    if p.poll() is None:
        p.kill()
'''


def no_libreoffice() -> str:
    if not Path(SYSTEM_PYTHON).exists() or not shutil.which("soffice"):
        return "LibreOffice with its Python isn't here, and the exam takes its insertions and its results for comparison"
    got = subprocess.run([SYSTEM_PYTHON, "-c", "import uno"], check=False, capture_output=True, timeout=30)
    return "" if got.returncode == 0 else "the system's Python has no uno module, so LibreOffice can't be driven"


def by_libreoffice(jobs: list, folder: Path) -> None:
    """Each job (src, dst, moves): the moves made by LibreOffice, everything worked out again, saved as .xlsx. A job that fails leaves no file."""
    for i in range(0, len(jobs), 20):
        some = folder / f"jobs{i}.json"
        some.write_text(json.dumps([(str(a), str(b), m) for a, b, m in jobs[i:i + 20]]))
        try:
            subprocess.run([SYSTEM_PYTHON, "-c", _UNO, (folder / "office").as_uri(), shutil.which("soffice"), str(some)], check=False, capture_output=True, text=True, timeout=300)
        except subprocess.TimeoutExpired:
            pass


def _sheets_of(p, values: bool = False) -> dict:
    import openpyxl
    wb = openpyxl.load_workbook(p, data_only=values)
    return {(ws.title, f"{letters(c)}{r}"): _value(x.value) for ws in wb.worksheets for (r, c), x in ws._cells.items() if x.value is not None}


def against_libreoffice(ref: Path, again: Path, case: dict, free: set) -> list:
    """The cells of LibreOffice's own insertion and of the tool's file as LibreOffice reads it. Those the case lists itself are left out, and those in
    `free`: where more than one thing is right. What a pivot table shows is left out as well: LibreOffice works it out anew when it saves."""
    if not ref.exists():
        return ["LibreOffice could not make the change itself, so there is nothing to compare with; set \"libreoffice\": false in the list if it never can"]
    a, b, own = _sheets_of(ref), _sheets_of(again), {_cell_name(k) for k in case.get("cells") or {}}
    own |= free
    for p in (ref, again):
        own |= {f"{t}!{x}" for t, areas in _pivots(File(p)).items() for area in areas for x in {area.partition(":")[0]} | _within(area)}
    out = []
    for k in dict.fromkeys([*a, *b]):
        x, y = a.get(k), b.get(k)
        if "!".join(k) in own or same(x, y) or isinstance(x, str) and isinstance(y, str) and "#REF!" in x.upper() and "#REF!" in y.upper():
            continue
        out.append(f"{k[0]}!{k[1]}: LibreOffice's own insertion gives {told(x)}, the tool {told(y)}")
    return out


_ERRORS = {"#N/A", "#DIV/0!", "#VALUE!", "#REF!", "#NAME?", "#NUM!", "#NULL!"}


def results(got: dict, was: dict, again: Path) -> list:
    """Each stored result, as LibreOffice works it out. What it could not work out in the file before either (another workbook, a what-if table) isn't judged."""
    if not again.exists():
        return ["LibreOffice can't open the changed file"]
    now, out, lost = _sheets_of(again, True), [], []
    filled = {k.removeprefix("result "): "=" for k in got if k.startswith("result ") and k.removeprefix("result ") not in got}
    for k, v in [*got.items(), *filled.items()]:
        if isinstance(v, str) and v.startswith(("=", "array ", "what-if table ")) and _CELL.fullmatch(k):
            has = got.get(f"result {k}")
            sheet, _, at = k.rpartition("!")
            right = now.get((sheet, at))
            if "[" in v or isinstance(right, str) and right in _ERRORS and has not in (None, right):
                continue
            if has is None:
                lost += [k] if right not in (None, "") else []
            elif not (same(has, right) or right is None and has in ("", 0) or isinstance(has, (int, float)) and isinstance(right, (int, float)) and math.isclose(has, right, rel_tol=1e-6, abs_tol=1e-7)):
                out.append(f"{k}: the file shows {told(has)}, worked out it is {told(right)}")
    if lost and any(k.startswith("result ") and v is not None for k, v in was.items()):
        out.append(f"no result is stored for {len(lost)} formulas ({', '.join(lost[:4])}), so a preview shows them empty")
    return out


# ------------------------------------------------------------------------------------------------ the list
def check_entry(c, n: int) -> list:
    if not isinstance(c, dict):
        return [f"entry {n} is no object"]
    name = f"entry {n}, {c.get('file')}"
    wrong = [f"{name}: {k} must be a {t.__name__}" for k, t in KEYS.items() if k in c and not isinstance(c[k], t)]
    if wrong:
        return wrong
    if not str(c.get("file") or "").strip():
        return [f"entry {n} has no file"]
    if not str(c.get("kind") or "").strip():
        wrong.append(f"{name}: it has no kind")
    if not c.get("operations") or not all(isinstance(o, dict) and o.get("op") for o in c["operations"]):
        wrong.append(f"{name}: operations must be a list of steps, each with an op")
    if c.get("refused") and any(c.get(k) for k in ("cells", "moves", "looks", "facts")):
        wrong.append(f"{name}: it is refused and lists changes")
    if not c.get("refused") and not any(c.get(k) for k in ("cells", "moves", "looks", "facts")):
        wrong.append(f"{name}: nothing is listed that should change")
    for k in [*(c.get("cells") or {}), *(c.get("results") or {}), *(c.get("looks") or {}), *(c.get("names") or [])]:
        if not re.fullmatch(r"(?s).+!\$?[A-Za-z]{1,3}\$?\d+(?::\$?[A-Za-z]{1,3}\$?\d+)?", str(k)):
            wrong.append(f"{name}: '{k}' is no cell; write Model!D2")
    for m in c.get("moves") or []:
        ok = isinstance(m, list) and len(m) > 1 and (m[1] in LAST and len(m) == 4 and all(isinstance(x, int) for x in m[2:]) and m[2] > 0 and m[3] or m[1] == "rename" and len(m) == 3 or m[1] in ("delete", "add"))
        if not ok:
            wrong.append(f"{name}: the move {m} can't be read; write [\"Model\", \"col\", 4, 1]")
    return wrong


def read_list(folder: Path) -> list:
    """The entries of cases.json, each looked at before the first workbook is opened."""
    try:
        cases = json.loads((folder / "cases.json").read_text(encoding="utf-8-sig"))
    except OSError:
        raise BadList(f"there is no cases.json in {folder}") from None
    except ValueError as e:
        raise BadList(f"cases.json is no valid JSON: {e}") from None
    if not isinstance(cases, list) or not cases:
        raise BadList("cases.json must be a list with at least one entry")
    wrong = [w for n, c in enumerate(cases, 1) for w in check_entry(c, n)]
    for n, c in enumerate(cases, 1):
        if isinstance(c, dict) and isinstance(c.get("file"), str) and c["file"].strip():
            c["id"] = str(c.get("id") or n)
            p = (folder / c["file"]).resolve()
            if not p.is_relative_to(folder.resolve()):
                wrong.append(f"entry {n}, {c['file']}: the file is outside the folder")
            elif not p.is_file():
                wrong.append(f"entry {n}, {c['file']}: the file is not in the folder")
    if wrong:
        raise BadList("; ".join(wrong[:12]) + (f"; and {len(wrong) - 12} more" if len(wrong) > 12 else ""))
    return cases


# ------------------------------------------------------------------------------------------------ the exam
_CODE = re.compile(r"Traceback|openpyxl|unknown op|\w+Error\b|invalid literal|NoneType|object has no")


def do(p: Path, case: dict, after=None) -> tuple:
    """(the reply, what is wrong with it) of the case done in the file p. after(p): what a test does to the file behind the tool's back."""
    from meshpool_harness.agent import office_mcp_server as OM
    was = p.read_bytes()
    try:
        msg, err = OM.edit_office_file(str(p), [dict(o) for o in case["operations"]], in_place=True)
    except Exception as e:  # noqa: BLE001 - a crash is the worst reply, and it must not end the exam
        return "", [f"the tool broke down: {type(e).__name__}: {str(e)[:200]}"]
    reply, bad = str(msg).replace(str(p), ""), []
    if after is not None:
        after(p)
    if case.get("refused"):
        bad += [] if err else ["it should have been refused"]
        bad += [] if p.read_bytes() == was else ["it was refused and the file is changed"]
        bad += ["the reply is not in plain words"] if _CODE.search(reply) else []
    elif err or "Not done" in reply:
        bad.append(f"it was not done: {reply[:300]}")
    bad += [f"the reply does not say '{w}'" for w in case.get("says") or [] if str(w).casefold() not in reply.casefold()]
    bad += [f"the reply does not name {c}" for c in case.get("names") or [] if not names(reply, c)]
    return reply, bad


def names(reply: str, cell: str) -> bool:
    sheet, _, at = _cell_name(cell).rpartition("!")
    c, r = _first(at)
    for m in re.finditer(rf"{re.escape(sheet)}'?!((?:\$?[A-Z]{{1,3}}\$?\d+(?::\$?[A-Z]{{1,3}}\$?\d+)?(?:, | and )?)+)", reply):
        for a in re.findall(r"[A-Z$]+\d+(?::[A-Z$]+\d+)?", m[1].replace("$", "")):
            (c1, r1), (c2, r2) = _first(a), _first(a.partition(":")[2] or a)
            if c1 <= c <= c2 and r1 <= r <= r2:
                return True
    return False


def judge(before: Path, p: Path, case: dict, was: dict, ref: Path | None, again: Path) -> list:
    """Everything that is wrong in the changed file p."""
    f = File(before)
    want, got = expected(was, case, f.owner), facts(p)
    moves = case.get("moves") or []
    out = compare(want, got, any(m[1] != "add" for m in moves), {m[0] for m in moves if m[1] == "add"},
                  any(k.startswith("note ") for k in case.get("facts") or {}))
    out += results(got, was, again)
    if case.get("results") and again.exists():
        now = _sheets_of(again, True)
        for at, v in case["results"].items():
            sheet, _, ref_ = _cell_name(at).rpartition("!")
            is_ = now.get((sheet, ref_))
            if not (same(is_, v) or isinstance(is_, (int, float)) and isinstance(v, (int, float)) and math.isclose(is_, v, rel_tol=1e-6, abs_tol=1e-6)):
                out.append(f"{at}: should come to {told(v)}, comes to {told(is_)}")
    if ref is not None and again.exists():
        out += against_libreoffice(ref, again, case, {k for k, v in want.items() if isinstance(v, Either)})
    return out


def run(folder, only: str = "", part: tuple = (1, 1), keep=None, after=None, say=lambda line: None) -> dict:
    """The cases of a folder. after(case, path): see do()."""
    folder, t0 = Path(folder), time.time()
    cases = read_list(folder)
    if only:
        cases = [c for c in cases if only.casefold() in (c["file"].casefold(), c["kind"].casefold(), c["id"].casefold())]
        if not cases:
            raise BadList(f"no entry has the kind, the file or the id '{only}'")
    k, n = part
    cases = cases[len(cases) * (k - 1) // n:len(cases) * k // n]
    kinds: dict = {}
    out: dict = {"cases": [], "kinds": kinds}
    with tempfile.TemporaryDirectory(prefix="edit-exam-") as tmp:
        tmp, jobs, rows, first = Path(tmp), [], [], {}
        for i, c in enumerate(cases):
            here = tmp / str(i)
            here.mkdir()
            p, before = here / Path(c["file"]).name, folder / c["file"]
            shutil.copyfile(before, p)
            beside = set(here.iterdir())
            reply, bad = do(p, c, (lambda q, c=c: after(c, q)) if after else None)
            new = [q.name for q in set(here.iterdir()) - beside if q.is_file()]
            bad += [f"new files beside the workbook: {', '.join(sorted(new))}"] if new else []
            rows.append((c, p, before, reply, bad))
            done = not c.get("refused") and not any(b.startswith(("it was not done", "the tool broke")) for b in bad)
            if done:
                jobs.append((p, here / "again.xlsx", []))
                if [m for m in c.get("moves") or [] if m[1] != "add"] and c.get("libreoffice", True):
                    shutil.copyfile(before, here / f"before{before.suffix}")         # LibreOffice locks what it opens: never the file of the case itself
                    jobs.append((here / f"before{before.suffix}", here / "ref.xlsx", c["moves"]))
            say(f"{i + 1}/{len(cases)} {c['file']}, {c['kind']}")
        by_libreoffice(jobs, tmp)
        wanted = {str(b) for _, b, _ in jobs}
        for c, p, before, reply, bad in rows:
            again, ref = p.parent / "again.xlsx", p.parent / "ref.xlsx"
            if str(again) in wanted:
                try:
                    if before not in first:
                        first[before] = facts(before)
                    bad += judge(before, p, c, first[before], ref if str(ref) in wanted else None, again)
                except BadList:
                    raise
                except Exception as e:  # noqa: BLE001 - a file nobody can read is a fault of the case, never the end of the exam
                    bad.append(f"the changed file can't be read: {type(e).__name__}: {str(e)[:200]}")
            if keep:
                Path(keep).mkdir(parents=True, exist_ok=True)
                shutil.copyfile(p, Path(keep) / f"{c['id']}-{p.name}")
            k2 = kinds.setdefault(c["kind"], {"right": 0, "wrong": 0})
            k2["wrong" if bad else "right"] += 1
            out["cases"].append({**c, "reply": reply, "wrong": bad})
    out["right"], out["total"], out["s"] = sum(not c["wrong"] for c in out["cases"]), len(cases), round(time.time() - t0, 1)
    return out


def table(got: dict, most: int = 6) -> str:
    wide = max(len(k) for k in got["kinds"]) + 2
    lines = [f"{'':{wide}}right  wrong"] + [f"{k:{wide}}{v['right']:5}{v['wrong'] or '':>7}" for k, v in got["kinds"].items()]
    lines.append(f"\n{got['right']} of {got['total']} changes are right, in {got['s']} seconds")
    for c in got["cases"]:
        if c["wrong"]:
            lines.append(f"\n{c['id']}. {c['file']}, {c['kind']}: {json.dumps(c['operations'], ensure_ascii=False)[:300]}")
            lines += [f"    {w}" for w in c["wrong"][:most]] + ([f"    and {len(c['wrong']) - most} more"] if len(c["wrong"]) > most else [])
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", nargs="?", help="the folder with cases.json and its workbooks; without it the 60 visible changes")
    ap.add_argument("--only", default="", help="one kind, one file or one id")
    ap.add_argument("--part", default="1/1", help="1/4: the first quarter of the cases")
    ap.add_argument("--json", help="the whole result in this file")
    ap.add_argument("--keep", help="a folder for the changed workbooks")
    ap.add_argument("--facts", metavar="FILE", help="print what the exam sees in a workbook")
    ap.add_argument("--all", action="store_true", help="every fault of a case, not the first six")
    a = ap.parse_args(argv)
    if a.facts:
        print(json.dumps(facts(a.facts), ensure_ascii=False, indent=1, default=str))
        return 0
    os.environ.setdefault("MESHPOOL_HOME", tempfile.mkdtemp(prefix="edit-exam-home-"))
    try:
        m = re.fullmatch(r"(\d+)/(\d+)", a.part)
        if not m or not 1 <= int(m[1]) <= int(m[2]):
            raise BadList("--part is written 1/4, 2/4 and so on")
        part, say = (int(m[1]), int(m[2])), lambda line: print(line, file=sys.stderr, flush=True)
        if a.folder:
            folder = Path(a.folder)
            if folder.resolve().is_relative_to(ROOT):
                raise BadList(f"{folder} is inside the repository. Keep the cases outside it, where nobody who builds the tool comes across them")
            read_list(folder)
        if why := no_libreoffice():
            raise BadList(why)
        if a.folder:
            got = run(folder, a.only, part, a.keep, say=say)
        else:
            import edit_cases
            with tempfile.TemporaryDirectory(prefix="edit-cases-") as tmp:
                edit_cases.write(Path(tmp))
                got = run(tmp, a.only, part, a.keep, say=say)
    except BadList as e:
        print(f"The exam can't be held: {e}", file=sys.stderr)
        return 2
    print(table(got, 1000 if a.all else 6))
    if a.json:
        Path(a.json).write_text(json.dumps(got, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    return 0 if got["right"] == got["total"] else 1


if __name__ == "__main__":
    sys.exit(main())
