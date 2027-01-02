"""The person's own template, filled exactly.

    read("template.xlsx")                                      # {"fill": [{"cell", "label", "period", "unit", "format", "value" or "blank"}]}
    write("template.xlsx", {"Plan!C4": 1250}, "plan.xlsx")     # placed, not placed and why, still blank, errors and checks after recalculation

The file is never rebuilt: write() changes the cells it fills inside the sheet's own XML and the setting that makes Excel work everything out on
opening. Every other part (charts, macros, dropdowns, custom parts) stays byte for byte. The results that formulas had stored before are brought up to
date, so that a preview doesn't show the old ones. A formula, a label or a stray cell is never written over: it is named with the reason."""
from __future__ import annotations

import contextlib
import datetime as _dt
import gc
import json
import math
import os
import pickle
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from types import SimpleNamespace
from xml.sax.saxutils import escape

from openpyxl import load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE, MergedCell
from openpyxl.styles.numbers import is_date_format
from openpyxl.utils.cell import coordinate_to_tuple
from openpyxl.worksheet.formula import DataTableFormula

from engines.sheets import words as W
from engines.sheets.graph import Book, Cell, is_check, letters, ties, verdict, walk
from engines.sheets.qa import _blue
from engines.sheets.trace import key_of
from meshpool_harness import numnorm as N, xl_values as XV

KINDS = {".xlsx": "sheet", ".xlsm": "sheet.macroEnabled", ".xltx": "template", ".xltm": "template.macroEnabled"}
LARGE = 1_000_000                         # bytes of a file from which its recalculation is worth a process of its own (as in modelmap.py)
WIDE = 4000                               # a range of more cells than this names no blank cell to fill


class Formula(str):
    """A formula for a cell. All other words that begin with "=" stay words."""


@contextlib.contextmanager
def _steady():
    """Without looking for garbage among a million cells that are all still needed: that took a third of the time."""
    on = gc.isenabled()
    gc.disable()
    try:
        yield
    finally:
        if on:
            gc.enable()


# ------------------------------------------------------------------------------------------------ what there is to fill
class Template:
    """A workbook and the cells that wait for a figure: typed ones that formulas read, and blank ones that formulas read or that stand between a
    label and a period where the sheet marks its inputs (unlocked, blue, a fill of their own, a dropdown)."""

    def __init__(self, path):
        if Path(path).suffix.lower() not in KINDS:
            raise ValueError(f"{Path(path).name} is no .xlsx, .xlsm, .xltx or .xltm file, so it can't be filled without being rebuilt. Save it as .xlsx in Excel first.")
        self.path = str(path)
        try:
            self.b = Book(load_workbook(self.path), limit=10 ** 9)
        except Exception as e:  # noqa: BLE001 - one sentence, not openpyxl's words
            raise ValueError(f"{Path(path).name} can't be opened as an Excel workbook ({type(e).__name__}). It may be damaged or locked with a password.") from None
        self.places: dict = {}                                 # (sheet, row, column) -> what stands there
        self.new: dict = {}                                    # the formulas that are to be written: {(sheet, row, column): Cell}
        self.heads = {h.cell.key for side in (self.b.head_rows, self.b.head_cols) for hs in side.values() for g in hs.values() for h in g.values() if h.period}
        read = self._read_blanks()
        for sh in self.b.sheets:
            self._sheet(sh, read.get(sh, set()))

    def _read_blanks(self) -> dict:
        """{sheet: the empty cells that formulas read}."""
        out: dict = {}
        for n in {n[1:6] for x in self.b.formulas for n in x.refs if n[1] in self.b.by_sheet}:
            sh, r1, c1, r2, c2 = n
            if (r2 - r1 + 1) * (c2 - c1 + 1) <= WIDE:
                out.setdefault(sh, set()).update((r, c) for r in range(r1, r2 + 1) for c in range(c1, c2 + 1) if (sh, r, c) not in self.b.cells)
        return out

    def _sheet(self, sh: str, read) -> None:
        b, ws = self.b, self.b.wb[sh]
        cells = ws._cells
        guarded = bool(ws.protection.sheet) and any(not c.protection.locked for c in cells.values())
        choices = self._choices(ws)

        def fill(c) -> str:
            f = c.fill
            return f"{f.fgColor.type}{f.fgColor.value}{f.fgColor.tint}" if f is not None and f.fill_type == "solid" and f.fgColor.value not in ("FFFFFFFF", "00000000") else ""
        taken = {fill(c) for (r, k), c in cells.items() if (x := b.cells.get((sh, r, k))) is not None and (x.f or isinstance(x.v, str) and (r, k) not in choices)}

        def marked(c) -> bool:
            return guarded and not c.protection.locked or (r_c := (c.row, c.column)) in choices and r_c not in b.head_rows.get(sh, {}) or not guarded and (_blue(c) or bool(fill(c)) and fill(c) not in taken)
        blanks = {at for at, c in cells.items() if (sh, *at) not in b.cells and not isinstance(c, MergedCell) and marked(c)}
        plain = not blanks and not guarded                     # no sign of an input anywhere: the grid of labels and periods itself says it
        for at in sorted(set(read) | blanks | (self._grid(sh, read) if plain else set())):
            c = cells.get(at)
            if isinstance(c, MergedCell) or (sh, *at) in b.areas or guarded and (c is None or c.protection.locked):
                continue
            x = Cell(sh, *at, None, None, c.number_format if c is not None else "General")
            got = self._what(x)
            if got["label"] and not W.period(got["label"]) and at[0] not in b.head_rows.get(sh, {}) and self._waits(x, at in read, guarded or at in choices, at in blanks):
                self.places[x.key] = {**got, "blank": True, **({"choices": choices[at]} if at in choices else {})}
        if not guarded and any(p.get("blank") for k, p in self.places.items() if k[0] == sh):
            self._asked(sh)
        for (r, k), c in cells.items():
            x = b.cells.get((sh, r, k))
            if x is None or x.f or x.key in b.areas or x.key in self.heads or guarded and c.protection.locked:
                continue
            if x.num or isinstance(x.v, (_dt.date, bool)):
                if b.is_read(x.key) or marked(c):
                    self.places[x.key] = {**self._what(x), "value": x.v, **({"choices": choices[r, k]} if (r, k) in choices else {})}
            elif (r, k) in choices or guarded and self._what(x)["label"]:
                self.places[x.key] = {**self._what(x), "value": x.v, **({"choices": choices[r, k]} if (r, k) in choices else {})}

    def _asked(self, sh: str) -> None:
        """On a sheet that is still to be filled, the empty cell after a label that ends in a colon: "Period:"."""
        ws, rows = self.b.wb[sh], self.b.by_sheet[sh]
        for r, row in rows.items():
            ys = {id(y): y for y in row.values()}
            y = next(iter(ys.values()))
            if len(ys) > 1 or not self.b._text(y).endswith(":") or y.r != r or (sh, r + 1, y.c) in self.places:
                continue
            c = next((m.max_col for m in ws.merged_cells.ranges if (m.min_row, m.min_col) == (r, y.c)), y.c) + 1
            x = Cell(sh, r, c, None, None, ws._cells[r, c].number_format if (r, c) in ws._cells else "General")
            self.places.setdefault(x.key, {**self._what(x), "label": self.b._text(y).rstrip(": "), "period": "", "heading": "", "blank": True})

    def _waits(self, x: Cell, read: bool, sure: bool, mark: bool) -> bool:
        """Whether an empty cell waits for a figure. In a row that formulas fill, it does when one of them reads it: the first year of a growth rate is
        empty for good. A mark alone (a fill, a blue font) counts in a row without any figure: beside "Tax rate | 25%" the marked cells stay empty.
        A mark counts in a row of formulas when a formula names this one cell: the opening balance of the first week. A range that only passes over it,
        such as an average of growth rates, says nothing."""
        row = [y for y in self.b.by_sheet[x.sheet].get(x.r, {}).values() if y.r == x.r and (y.f or y.num)]
        typed = any(y.f is None for y in row)
        own = any(n[1] == x.sheet and n[2] <= x.r <= n[4] and n[3] <= x.c <= n[5] for y in row if y.f for n in y.refs)
        return sure or not row or own or read and typed or mark and x.key in self.b.one

    def _grid(self, sh: str, read) -> set:
        """The empty cells between a row label and a period, in a table that nobody has filled yet. A label in bold is a heading of its own."""
        out, ws, rows = set(), self.b.wb[sh], self.b.by_sheet[sh]
        for t, hs in self.b.head_rows.get(sh, {}).items():
            cols, here, worked = [c for c, h in hs.items() if h.period], set(), False
            for r in range(t + 1, max(rows, default=0) + 1):
                row = rows.get(r, {})
                if r in self.b.head_rows[sh]:
                    break
                if any(row[c].typed for c in cols if c in row):
                    here = set()
                    break
                worked = worked or any(row[c].f for c in cols if c in row)
                first = next((y for y in row.values() if isinstance(y.v, str)), None)
                if first is not None and not any(c in row for c in cols) and not (ws.cell(r, first.c).font or first).b:
                    here |= {(r, c) for c in cols}
            if not worked or here & read:                      # formulas that read none of them: a finished table with a line of words under it
                out |= here
        return out

    def _choices(self, ws) -> dict:
        """{(row, column): what a dropdown offers} for lists written out in the rule or standing in cells."""
        out = {}
        for dv in ws.data_validations.dataValidation if ws.data_validations else ():
            f = str(dv.formula1 or "")
            if dv.type != "list" or not f:
                continue
            if f.startswith('"'):
                offers = [w.strip() for w in f.strip('"').split(",")]
            else:
                n = self.b.names.definition(f.lstrip("="), ws.title) or f
                sh, _, area = n.lstrip("=").rpartition("!")
                sh = sh.strip("'").replace("''", "'") or ws.title
                try:
                    offers = [str(c.value) for row in self.b.wb[sh][area.replace("$", "")] for c in (row if isinstance(row, tuple) else (row,)) if c.value is not None]
                except Exception:  # noqa: BLE001 - a list that a formula picks: the cell is one to fill, its offers aren't known
                    offers = []
            for rng in dv.sqref.ranges:
                if rng.size["rows"] * rng.size["columns"] <= WIDE:
                    out.update({(r, c): offers for r, c in rng.cells})
        return out

    def _what(self, x: Cell) -> dict:
        """The label, period and unit of a cell, as the sheet words them."""
        b = self.b
        name, unit, _ = b.row_name(x.sheet, x.r, x.c)
        head = b.header(x.sheet, x.r, x.c)
        if not name and (y := b.by_sheet[x.sheet].get(x.r - 1, {}).get(x.c)) is not None and b._text(y):
            name = b._text(y).rstrip(": ")                     # a box under its label
        over = head.text if head is not None else next((t for r in range(x.r - 1, max(0, x.r - 30), -1) if (y := b.by_sheet[x.sheet].get(r, {}).get(x.c)) is not None and (t := b._text(y))), "")
        period = head is not None and head.period and not b.alone(x, head)
        unit = unit or (over if not period and W.unit(over) else "") or ("%" if "%" in str(x.fmt) else next((t for t in b._notes[x.sheet].split(" | ") if W.money_unit(t)), ""))
        return {"cell": x.where, "label": name or over, "period": over if period else "", "heading": "" if period or not name else over, "unit": unit, "format": x.fmt}

    # ---- may a value go there
    def at(self, key: str) -> tuple:
        """((sheet, row, column), "") of "Plan!C4", or (None, why it is no cell of the workbook)."""
        sh = str(key).strip().rpartition("!")[0].strip()
        if not sh and len(self.b.sheets) > 1:
            return None, "no sheet is named, and the workbook has several"
        at = key_of(str(key), self.b.sheets)
        if at is None:
            bare = sh.strip("'")
            return None, f"the workbook has no sheet {bare}" if sh and bare.casefold() not in [s.casefold() for s in self.b.sheets] else "that is not one cell"
        return (at[0], *coordinate_to_tuple(at[1])), ""

    def takes(self, key: str, value) -> tuple:
        """((sheet, row, column), the value as it is stored, "") or (None, None, why it has no place)."""
        k, why = self.at(key)
        if why:
            return None, None, why
        x, here = self.b.cells.get(k), self.places.get(k)
        if x is not None and x.f or k in self.b.areas:
            return None, None, "a formula stands there"
        if here is None and isinstance(c := self.b.wb[k[0]]._cells.get(k[1:]), MergedCell):
            home = next(m for m in self.b.wb[k[0]].merged_cells.ranges if c.coordinate in m)
            return None, None, f"it is part of a merged cell: give {letters(home.min_col)}{home.min_row}"
        if here is None and x is None and isinstance(value, str) and value.strip() and not N.looks_like_number(value):
            what = self._what(Cell(*k, None, None, "General"))
            if what["heading"] and not self.b.wb[k[0]].protection.sheet:
                return self._day(k, value, words=True) or (k, value, "")                            # words in a column for words: remarks, an explanation
        if here is None and x is None and self._beside_label(k):
            return self._day(k, value, words=True) or (k, value, "")
        if here is None:
            if x is None:
                what = self._what(Cell(*k, None, None, "General"))
                if self.b.is_read(k):
                    return None, None, "the sheet is protected and the cell is locked" if not _open(self.b, k) else "formulas read it, but the sheet does not show it as an input: it has no label, or formulas work out its row and nothing marks this cell"
                return None, None, f"no formula reads a figure there (its column is headed \"{what['heading']}\")" if what["heading"] else "an empty cell that no formula reads and no label and heading name"
            if self.b.wb[k[0]].protection.sheet and self.b.wb[k[0]]._cells[k[1:]].protection.locked:
                return None, None, "the sheet is protected and the cell is locked"
            if isinstance(x.v, str) or k in self.heads:
                return None, None, "a label or a heading stands there"
            here = {}                                          # a typed figure that nothing reads: a memo line of theirs
        if value is None or value == "":
            return None, None, "no value was given"
        offers = here.get("choices")
        if offers:
            hit = next((o for o in offers if o.casefold() == str(value).strip().casefold()), None)
            return (k, N.parse(hit).value if N.looks_like_number(hit) and not isinstance(value, str) else hit, "") if hit is not None else (None, None, f"its dropdown offers only {', '.join(offers[:12])}")
        if isinstance(value, str) and value.startswith("=") and not isinstance(here.get("value"), str):
            why = self._formula(k, value)
            return (None, None, why) if why else (k, Formula(value), "")
        if isinstance(value, float) and not math.isfinite(value):
            return None, None, f"{value} is no figure: give it as a plain number"
        if (got := self._day(k, value, here.get("format"))) is not None:
            return got
        if isinstance(value, str) and (here.get("period") or "value" in here and not isinstance(here["value"], str) or here.get("format", "General") not in ("General", "@")
                                       or here.get("blank") and here.get("format") != "@" and self.b.is_read(k) and N.looks_like_number(value) and not re.match(r"0\d", value.strip())):
            num = N.parse(value)
            if num is None or num.dash:
                return None, None, f"a figure belongs there, not \"{value[:40]}\"" + ("; if it is nil, give 0" if num is not None else "")
            if two_ways(value):
                return None, None, f"\"{value[:40]}\" can be read as more than one figure: give it as a plain number, without marks for thousands"
            value = num.value / 100 if num.percent else num.value
        return k, value, ""


    def _day(self, k: tuple, value, look=None, words: bool = False) -> tuple | None:
        """What takes() gives for a cell that shows dates; None for another cell, and for a value that is stored as it is."""
        look = str(look or getattr(self.b.wb[k[0]]._cells.get(k[1:]), "number_format", "") or "")
        plain = N.digits(str(value)).strip()
        if not is_date_format(look) or not re.search(r"[dy]", re.sub(r"\[[^\]]*\]|\"[^\"]*\"", "", look), re.I) or not plain or isinstance(value, (_dt.date, _dt.time, _dt.timedelta)) \
                or re.fullmatch(r"\d+(\.\d+)?", plain) and 18264 <= float(plain) < 73416:       # 46477 is how Excel counts a day of 1950 to 2100; 2027 is a year and 1200 no day
            return None
        got = days(str(value), "d" not in re.sub(r"\[[^\]]*\]|\"[^\"]*\"", "", look).lower())
        if len(got) == 1:
            return k, got[0], ""
        if not got and words and not re.search(r"\d", plain):        # "to be agreed" on a line that nothing reads
            return None
        return None, None, (f"{value} can be {' or '.join(f'{d.day} {d:%B %Y}' for d in got)}: give it as {' or '.join(map(str, got))}" if got else
                            f"a date belongs there, not \"{str(value)[:40]}\": give it as 2027-03-31")

    def _beside_label(self, k: tuple) -> bool:
        """The empty cell right of a label in the head of a form: "Borrower | ", "Unit | ", under or over another such line and in no table."""
        sh, r, c = k
        ws, rows = self.b.wb[sh], self.b.by_sheet[sh]

        def label(q: int):
            """The one text of a row, when the cell of our column is the next to it."""
            ys = {id(y): y for at, y in rows.get(q, {}).items() if at < c and y.v is not None}
            y = next(iter(ys.values()), None)
            end = next((m.max_col for m in ws.merged_cells.ranges if (m.min_row, m.min_col) == (q, y.c)), y.c) if y is not None else 0
            return y if len(ys) == 1 and end == c - 1 and self.b._text(y) and W.unit(y.v) != "money" and not any(at > c for at in rows[q]) and q not in self.b.head_rows.get(sh, {}) else None
        y = label(r)
        if y is None or ws.protection.sheet or self.b.header(sh, r, c) is not None or isinstance(ws._cells.get((r, c)), MergedCell):
            return False
        bold = lambda y: bool(getattr(ws._cells[y.r, y.c].font, "b", False))
        return any((z := label(q)) is not None and z.c == y.c and bold(z) == bold(y) for q in (r - 1, r + 1))

    def _formula(self, k: tuple, text: str) -> str:
        """Why a formula can't stand in a cell, "" when it can: it adds, takes off, multiplies and divides figures and cells of the workbook that hold
        figures or wait for one, and none of them hangs on the cell itself."""
        x = Cell(*k, text, None, "General")
        try:
            x.tree = self.b.read(x)[0]
        except Exception:  # noqa: BLE001 - whatever the parser stumbles over
            return f"\"{text[:60]}\" can't be read as a formula of this workbook"
        nodes = list(walk(x.tree))
        if any(n[0] not in "nrouf" or n[0] == "f" and n[1] != "SUM" or n[0] in "ou" and n[1] not in ("+", "-", "*", "/", "^", "%") for n in nodes):
            return "a formula here holds figures, cells, + - * / ^ and SUM, nothing else"
        x.refs = tuple(n for n in nodes if n[0] == "r")
        for n in x.refs:
            if n[1] not in self.b.by_sheet:
                return f"the workbook has no sheet {n[1]}"
            y = self.b.cells.get(n[1:4]) if n[2:4] == n[4:6] else None
            if y is not None and isinstance(y.v, str) and y.f is None:
                return f"{y.where} holds words, not a figure"
        if any(self._holds(n, at) for at in self.below([k]) for n in x.refs):
            return "the formula would go round in a circle: one of its cells hangs on this one"
        self.new[k] = x
        return ""

    @staticmethod
    def _holds(n: tuple, at: tuple) -> bool:
        return n[1] == at[0] and n[2] <= at[1] <= n[4] and n[3] <= at[2] <= n[5]

    def below(self, keys: list) -> set:
        """These cells and all that hang on them, the new formulas too."""
        out, more = set(keys), set(keys)
        while more:
            more = ({x.key for x in self.b.after(list(more))} | {at for at, x in self.new.items() if any(self._holds(n, k) for n in x.refs for k in out)}) - out
            out |= more
        return out


def two_ways(text: str) -> bool:
    """Whether a figure written out has another value where a comma marks the decimals: 1.250,50 and 1.250. Thousands with commas are read as such."""
    num, t = N.parse(text), re.sub(r"[^\d.,]", "", N.digits(text))
    return num is not None and (not num.clean or "," in t and not re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", t) or not num.percent and re.fullmatch(r"[1-9]\d{0,2}\.\d{3}", t) is not None)


def days(text: str, months: bool = False) -> list:
    """The days that a date written out can be: one for 2027-03-31, 31/03/2027, 31.3.27, 31 March 2027 and "31. März 2027", two for 03/04/2027, none when it is
    no date. months: for a cell that shows no day, "March 2027" is a date too, the first of the month."""
    from engines.review.asked_for import _dates
    t = re.sub(r"[T ]+0?0:00(?::00)?(?:\.0+)?Z?$", "", N.digits(text).strip())         # a time of day is never dropped: it is no date alone
    t = re.sub(r"^[^\W\d_]+,\s*(?=\d)", "", t)                 # Sonntag, 31. Januar 2027
    full = lambda y: [int(y)] if len(y) == 4 else [2000 + int(y)] if int(y) < 30 else [1900 + int(y), 2000 + int(y)]
    ws = [w for w in re.split(r"[\s,./-]+", t) if w]
    names = [W._MONTHS.get(W.norm(w).strip()) if not w[:1].isdigit() else None for w in ws]
    said: set = set()
    if m := re.fullmatch(r"(\d{4})([./-])(\d{1,2})\2(\d{1,2})", t):
        said = {(int(m[1]), int(m[3]), int(m[4]))}
    elif m := re.fullmatch(r"(\d{1,2})([./-])(\d{1,2})\2(\d{4}|\d\d)", t):
        a, b = int(m[1]), int(m[3])
        said = {x for y in full(m[4]) for x in ([(y, b, a), (y, a, b)] if m[2] != "." else [(y, b, a)])}        # 03.04.2027 is the third of April wherever it is written so
    elif len(ws) == 3 and sum(n is not None for n in names) == 1:
        k = next(k for k, n in enumerate(names) if n is not None)
        a, z = [re.sub(r"(?i)(?<=\d)(?:st|nd|rd|th|er)$", "", w) for h, w in enumerate(ws) if h != k]
        if k == 1 and len(a) == 4:                                         # 2027 March 31
            a, z = z, a
        if k < 2 and re.fullmatch(r"\d{1,2}", a) and re.fullmatch(r"\d{4}|\d\d", z):
            said = {(y, names[k], int(a)) for y in full(z)}
    elif months and len(ws) == 2 and names[0] and re.fullmatch(r"\d{4}|\d\d", ws[1]):
        said = {(y, names[0], 1) for y in full(ws[1])}
    said = said or {(y, m, d) for d, m, y, _, start, end, _ in _dates(t) if y and end == len(t) and not re.search(r"\d", t[:start])}       # Wednesday, 31 March 2027
    out = []
    for y, m, d in said:
        with contextlib.suppress(ValueError):
            out.append(_dt.date(y, m, d))
    return sorted(out)


@_steady()
def read(path) -> dict:
    """The cells of a template that are there to be filled, with what each of them is."""
    t = Template(path)
    fill = [{k: v for k, v in p.items() if v != ""} for _, p in sorted(t.places.items(), key=lambda kv: (t.b.sheets.index(kv[0][0]), *kv[0][1:]))]
    return {"file": Path(path).name, "sheets": t.b.sheets, "fill": fill}


def as_text(got: dict) -> str:
    """What read() found, a line for each row of cells side by side."""
    out, runs = [], []
    for p in got["fill"]:
        sh, _, at = p["cell"].rpartition("!")
        r, c = coordinate_to_tuple(at)
        same = (sh, r, p["label"], p.get("unit"), p["format"], "blank" in p, tuple(p.get("choices", ())))
        if runs and runs[-1][0] == same and runs[-1][1][-1][0] == c - 1:
            runs[-1][1].append((c, p))
        else:
            runs.append((same, [(c, p)]))
    for (sh, r, label, unit, fmt, blank, choices), cells in runs:
        said = [label, ", ".join(f"{head} {p['cell']}".strip() + ("" if blank else f" = {p['value']}") for _, p in cells for head in [str(p.get("period") or p.get("heading") or "")]),
                unit, fmt if fmt != "General" else "", f"one of: {', '.join(choices[:12])}" if choices else "", "empty" if blank else ""]
        out.append(" | ".join(x for x in said if x))
    n, empty = len(got["fill"]), sum("blank" in p for p in got["fill"])
    return (f"{got['file']}: {empty} empty cell{'s' * (empty != 1)} to fill and {n - empty} that hold{'s' * (n - empty == 1)} an input already.\n" + "\n".join(out)) if n else f"{got['file']} has no cell that waits for a figure."


def told(got: dict) -> str:
    """What write() did, in sentences."""
    out = [f"{len(got['placed'])} value{'s' * (len(got['placed']) != 1)} placed. Every other part of the file is as it was."]
    if got["not_placed"]:
        out.append("Not placed: " + "; ".join(f"{x['cell']}, {x['why']}" for x in got["not_placed"]) + ".")
    if n := len(got["blank"]):
        out.append(f"Still empty: {', '.join(got['blank'][:30])}{f' and {n - 30} more' if n > 30 else ''}." + (f" {got['waiting']} result{'s wait' if got['waiting'] != 1 else ' waits'} for them." if got["waiting"] else ""))
    if got["errors"]:
        out.append("These formulas end in an error now: " + ", ".join(got["errors"][:20]) + ".")
    if got["checks"]:
        out.append("These checks of the file fail now: " + ", ".join(got["checks"][:20]) + ".")
    if got["sources"]:
        out.append("The template has no free cell for these sources; say them in your answer: " + "; ".join(f"{k}: {v}" for k, v in got["sources"].items()) + ".")
    if got["old_sources"]:
        out.append("The source beside these cells is that of the figure before: " + "; ".join(f"{k} ({v})" for k, v in list(got["old_sources"].items())[:20])
                   + ". Fill them again with `sources`, or tell the person.")
    return "\n".join([*out, *([got["why"]] if got["why"] else [])])


# --------------------------------------------------------------------------------------------------------- filling it
@_steady()
def write(path, values: dict, out, labels: dict | None = None, sources: dict | None = None, check: bool = True) -> dict:
    """The template with the values written in and nothing else touched. labels: {cell: new words} for titles, names and typed years. sources:
    {cell: words}: they go into the template's own source column, or come back under "sources" to be told. check=False: without the recalculation;
    the results that formulas had stored are then taken out."""
    with _Ahead(path, values if check and not labels and not sources else None) as ahead:
        return _write(path, values, out, labels, sources, check, ahead)


def _write(path, values, out, labels, sources, check, ahead) -> dict:
    t = Template(path)
    put, placed, refused = {}, [], []
    for key, v in (values or {}).items():
        k, v, why = t.takes(key, v)
        if why:
            refused.append({"cell": str(key), "why": why})
        else:
            put[k] = v
            placed.append(f"{k[0]}!{letters(k[2])}{k[1]}")
    named = []
    for key, v in (labels or {}).items():
        x = t.b.cells.get(t.at(key)[0])
        if x is None or x.f or v is None:
            refused.append({"cell": str(key), "why": "a formula stands there" if x is not None and x.f else "no label stands there"})
            continue
        put[x.key] = int(v) if x.num and isinstance(v, str) and v.strip().isdigit() else v
        named.append(x.where)
    beside, said, olds = _beside_them(t, put, sources or {})
    put.update(beside)
    _put(path, put, out, t.b)
    blank = [p["cell"] for k, p in t.places.items() if p.get("blank") and k not in put]
    return {"xlsx": str(out), "placed": placed, "labels": named, "not_placed": refused, "blank": blank, "sources": said,
            "old_sources": {f"{k[0]}!{letters(k[2])}{k[1]}": " ".join(y.v.split()) for k, y in olds.items()},
            **_after(t, out, [k for k, p in t.places.items() if p.get("blank") and k not in put], check, ahead.shown(t.b, put))}


def _beside_them(t: Template, given: dict, sources: dict) -> tuple:
    """({cell of a source column: its new words}, {cell: words that have no place there}, {cell: the old source that could not be changed}) for the
    figures `given` and where they come from."""
    put = dict(given)
    said, moved = {}, {k for k in put if (x := t.b.cells.get(k)) is not None and x.v is not None and _stored(x.v) != _stored(put[k])}
    olds = {k: y for k in moved if (y := _old_source(t.b, k)) is not None}        # what stands beside a figure is where the old one came from
    for key, words in sources.items():
        k = t.at(key)[0]
        y = olds.pop(k, None)
        at = _source_cell(t.b, k) if k and y is None else y.key if y is not None and _open(t.b, y.key) else None
        if at is None:
            said[str(key)] = words
        elif y is not None and at not in put and any(z.c == c and z.num and z.f is None and z.key not in moved and _old_source(t.b, z.key) is y for c, z in t.b.by_sheet[k[0]][k[1]].items()):
            put[at] = f"{' '.join(y.v.split())}; {letters(k[2])}{k[1]}: {words}"  # it still holds for the other figures of the row
        else:
            put[at] = "; ".join(dict.fromkeys([*str(put[at]).split("; "), str(words)])) if at in put else str(words)
    return {k: v for k, v in put.items() if k not in given}, said, olds


class _Ahead:
    """What the formulas of a large workbook show with the values in it, worked out in a process of its own (modelmap.py, filled) while this one
    opens the template. It counts only when exactly these values were placed."""

    def __init__(self, path, values):
        self.p, self.new = None, {}
        try:
            if not values or os.path.getsize(path) <= LARGE or Path(path).suffix.lower() not in (".xlsx", ".xlsm") or any(not isinstance(v, (int, float)) for v in values.values()):
                return
            with zipfile.ZipFile(path) as z:
                sheets = list(_parts(z))
            for key, v in values.items():
                sh, at = key_of(str(key), sheets)
                self.new[(sh, *coordinate_to_tuple(at))] = v
        except (OSError, KeyError, TypeError, ValueError, zipfile.BadZipFile):      # Template and takes() have the words for it
            return
        said = json.dumps([[[*k, v] for k, v in self.new.items()]])
        if len(said) > 100_000:                                # more than a command line takes
            return
        self.dir = tempfile.TemporaryDirectory(prefix="fill_")
        self.out = os.path.join(self.dir.name, "shown")
        kit = Path(__file__).resolve().parents[1] / "office_kits" / "excel" / "tools" / "modelmap.py"
        self.p = subprocess.Popen([sys.executable, str(kit), "part", "filled", os.path.abspath(path), said, "-o", self.out], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        if self.p is not None:
            self.p.wait()                                      # it takes its own copies away at its end
            self.dir.cleanup()

    def shown(self, b: Book, put: dict) -> dict | None:
        """{sheet: {(row, column): what the formula there shows}}, or None: then the filled file itself is to be recalculated."""
        if self.p is None or {k: _stored(v) for k, v in put.items()} != {k: _stored(v) for k, v in self.new.items()} or any(_beside(b, *k) for k in put):
            return None                                        # a cell that takes the look of its neighbour: a look can change a result
        if self.p.wait() != 0:
            return None
        with open(self.out, "rb") as f:
            got = pickle.load(f)
        at = {ws.title: cells for ws, (_, cells) in zip(b.wb.worksheets, got or ())}     # by position: LibreOffice cuts long names
        return at if got and all((x.r, x.c) in at.get(x.sheet, ()) for x in b.formulas) else None


def _old_source(b: Book, k: tuple) -> Cell | None:
    """The words in the source column beside a figure."""
    from engines.sheets.sourced import _of
    y = _of(b)._column(b.cells[k]) if b.cells[k].num else None
    return y if y is not None and isinstance(y.v, str) and y.f is None else None


def _open(b: Book, at: tuple) -> bool:
    """Whether a cell can be written: no hidden part of a merged one, not locked on a protected sheet."""
    c, ws = b.wb[at[0]]._cells.get(at[1:]), b.wb[at[0]]
    return not isinstance(c, MergedCell) and not (ws.protection.sheet and (c is None or c.protection.locked))


def _source_cell(b: Book, k: tuple) -> tuple | None:
    """The empty cell of the template's own source column in the row of a cell."""
    from engines.sheets.sourced import _of
    heads = [h for h in _of(b).heads.get(k[0], ()) if h.r < k[1] and h.c != k[2]]
    h = max(heads, key=lambda h: h.r, default=None)
    if h is None or any(h.r < r < k[1] and k[2] in hs for r, hs in b.head_rows.get(k[0], {}).items()):
        return None
    at = k[0], k[1], h.c
    return at if at not in b.cells and _open(b, at) else None


# ------------------------------------------------------------------------------------------------- the file as it is
class _Xml:
    """The XML of one sheet, changed cell by cell. `p` is the prefix some programs put before every name ("x:")."""

    def __init__(self, xml: str):
        self.xml = xml
        self.p = p = (re.search(r"<(\w+:)?worksheet\b", xml) or [None, None])[1] or ""
        self.cell = re.compile(rf"<{p}c\b([^>]*?)(?:/>|>(.*?)</{p}c>)", re.S)
        self.row = re.compile(rf"<{p}row\b([^>]*?)(?:/>|>(.*?)</{p}row>)", re.S)

    def put(self, cells: dict, like: dict) -> None:
        """cells: {(row, column): (kind, text)}; like: {(row, column): the cell whose look a cell without one of its own takes}."""
        todo: dict = {}
        self.like = {at: m[1] for at, a in like.items() if (m := re.search(rf'<{self.p}c\b(?=[^>]*\br="{a}")[^>]*?\bs="(\d+)"', self.xml))}
        for (r, c), v in cells.items():
            todo.setdefault(r, {})[c] = v

        def row(m):
            at = re.search(r'\br="(\d+)"', m[1])
            if at is None:
                raise ValueError("The rows of this file carry no numbers, so its cells can't be filled without rebuilding it. Open it in Excel, save it, and try again.")
            new = todo.pop(int(at[1]), None)
            return m[0] if new is None else f"<{self.p}row{m[1].rstrip()}>{self._cells(m[2] or '', int(at[1]), new, m[1])}</{self.p}row>"
        self.xml = self.row.sub(row, self.xml)
        for r in sorted(todo):                                 # rows that the file doesn't hold yet
            new = f'<{self.p}row r="{r}">{self._cells("", r, todo[r], "")}</{self.p}row>'
            self.xml = re.sub(rf"<{self.p}sheetData\s*/>", f"<{self.p}sheetData></{self.p}sheetData>", self.xml, count=1)
            after = next((m.start() for m in re.finditer(rf'<{self.p}row\b[^>]*?\br="(\d+)"', self.xml) if int(m[1]) > r), None)
            after = self.xml.index(f"</{self.p}sheetData>") if after is None else after
            self.xml = self.xml[:after] + new + self.xml[after:]

    def _cells(self, inner: str, r: int, new: dict, row: str) -> str:
        new = dict(new)

        def cell(m):
            at = re.search(r'\br="([A-Z]+)\d+"', m[1])
            c = _col(at[1]) if at else 0
            if c not in new:
                return m[0]
            look = self.like.get((r, c))
            attrs = re.sub(r'\ss="[^"]*"', "", m[1]).rstrip() + f' s="{look}"' if look else m[1]
            return self._one(re.sub(r'\st="[^"]*"', "", attrs).rstrip(), *new.pop(c))
        inner = self.cell.sub(cell, inner)
        for c in sorted(new):
            style = re.search(r'\bs="(\d+)"', row)
            style = f' s="{self.like[r, c]}"' if (r, c) in self.like else f' s="{style[1]}"' if style and 'customFormat="1"' in row else self._column_style(c)
            made = self._one(f' r="{letters(c)}{r}"{style}', *new[c])
            after = next((m.start() for m in self.cell.finditer(inner) if (at := re.search(r'\br="([A-Z]+)\d+"', m[1])) and _col(at[1]) > c), len(inner))
            inner = inner[:after] + made + inner[after:]
        return inner

    def unlink(self, cells: list) -> None:
        """Takes the links off these cells, and the list of links with its last one."""
        p = self.p
        for at in cells:
            self.xml = re.sub(rf'<{p}hyperlink\b(?=[^>]*\bref="{at}")[^>]*?(?:/>|>\s*</{p}hyperlink>)', "", self.xml)
        self.xml = re.sub(rf"<{p}hyperlinks\b[^>]*?(?:/>|>\s*</{p}hyperlinks>)", "", self.xml)

    def _column_style(self, c: int) -> str:
        for m in re.finditer(rf"<{self.p}col\b([^>]*)>", self.xml):
            lo, hi, s = (re.search(rf'\b{k}="(\d+)"', m[1]) for k in ("min", "max", "style"))
            if lo and hi and s and int(lo[1]) <= c <= int(hi[1]):
                return f' s="{s[1]}"'
        return ""

    def _one(self, attrs: str, kind: str, text: str) -> str:
        p = self.p
        if kind == "f":
            return f"<{p}c{attrs}><{p}f>{escape(text)}</{p}f></{p}c>"
        if kind == "s":
            return f'<{p}c{attrs} t="inlineStr"><{p}is><{p}t xml:space="preserve">{escape(text)}</{p}t></{p}is></{p}c>'
        return f'<{p}c{attrs}{chr(32) + "t=" + chr(34) + "b" + chr(34) if kind == "b" else ""}><{p}v>{text}</{p}v></{p}c>'

    def results(self, sheet: dict) -> int:
        """Brings the stored results of formulas up to date: {(row, column): value or None for "not known"}. A formula without one stays so."""
        n, p = 0, self.p

        def cell(m):
            nonlocal n
            at = re.search(r'\br="([A-Z]+)(\d+)"', m[1])
            f = re.fullmatch(rf"\s*(<{p}f\b[^>]*?(?:/>|>(?:(?!</{p}f>).)*</{p}f>))\s*<{p}v\b[^>]*>([^<]+)</{p}v>\s*", m[2] or "", re.S)
            if at is None or f is None or (k := (int(at[2]), _col(at[1]))) not in sheet or _same(sheet[k], f[2], m[1]):
                return m[0]
            n += 1
            attrs, v = re.sub(r'\st="[^"]*"', "", m[1]).rstrip(), sheet[k]
            kind, text = ("str", v) if isinstance(v, str) else _stored(v) if v is not None else ("", "")
            kind = "e" if kind == "str" and v.startswith("#") else kind
            return f'<{p}c{attrs}{f" t={chr(34)}{kind}{chr(34)}" if kind in ("str", "e", "b") else ""}>{f[1]}' + (f"<{p}v>{escape(text)}</{p}v>" if v is not None else "") + f"</{p}c>"
        self.xml = self.cell.sub(cell, self.xml)
        return n


    def first_results(self, cells: dict) -> None:
        """The results of formulas that have only just been written: {(row, column): value}."""
        p = self.p
        for (r, c), v in cells.items():
            kind, text = ("e" if v.startswith("#") else "str", v) if isinstance(v, str) else _stored(v)
            self.xml = re.sub(rf'(<{p}c\b[^>]*?\br="{letters(c)}{r}"[^>]*?)>(<{p}f>[^<]*</{p}f>)(?=</{p}c>)',
                              lambda m: m[1] + (f' t="{kind}"' if kind != "n" else "") + f">{m[2]}<{p}v>{escape(text)}</{p}v>", self.xml, count=1)


def _same(v, stored: str, attrs: str) -> bool:
    if v is None:
        return False
    if isinstance(v, str):
        return 't="' in attrs and XV._unescape(stored) == v
    try:
        a, b = float(_stored(v)[1]), float(stored)
    except ValueError:
        return False
    return abs(a - b) <= 1e-9 * max(abs(a), abs(b), 1e-9)


def _col(a: str) -> int:
    n = 0
    for ch in a:
        n = n * 26 + ord(ch) - 64
    return n


def _stored(v, since_1904: bool = False) -> tuple:
    """(kind, text) of a value as a cell stores it."""
    if isinstance(v, Formula):
        return "f", v[1:]
    if isinstance(v, bool):
        return "b", str(int(v))
    if isinstance(v, (int, float)):
        return "n", repr(v)
    if isinstance(v, (_dt.date, _dt.time, _dt.timedelta)):
        from openpyxl.utils.datetime import CALENDAR_MAC_1904, CALENDAR_WINDOWS_1900, to_excel
        s = to_excel(v, CALENDAR_MAC_1904 if since_1904 else CALENDAR_WINDOWS_1900)
        return "n", repr(int(s) if s == int(s) else float(s))
    return "s", ILLEGAL_CHARACTERS_RE.sub(" ", str(v))         # one page break in a cell, and Excel can't open the file


def _put(path, put: dict, out, b: Book, like: dict | None = None) -> None:
    """A copy of the file with these cells changed. like: {cell: "F5"}, the cell of its sheet whose look a cell takes."""
    from openpyxl.utils.datetime import CALENDAR_MAC_1904
    late = b.wb.epoch == CALENDAR_MAC_1904
    kind, was = KINDS.get(Path(out).suffix.lower()), KINDS[Path(path).suffix.lower()]
    if kind is None or ("macro" in kind) != ("macro" in was):
        raise ValueError(f"{Path(path).name} is {'a workbook with' if 'macro' in was else 'no workbook with'} macros: save the filled copy as "
                         f"{'.xlsm' if 'macro' in was else '.xlsx'}.")
    by_sheet: dict = {}
    for (sh, r, c), v in put.items():
        by_sheet.setdefault(sh, {})[r, c] = _stored(v, late)
    with zipfile.ZipFile(path) as z:
        parts = _parts(z)
        new = {}
        for sh, cells in by_sheet.items():
            x = _Xml(z.read(parts[sh]).decode("utf-8-sig"))
            links = {at: a for at, (kind_, _) in cells.items() if kind_ == "s" and (a := _unlinked(b, sh, *at)) is not None}
            x.put(cells, {**{at: a for at, (kind_, _) in cells.items() if kind_ in "nf" and (a := _beside(b, sh, *at))}, **{at: a for at, a in links.items() if a}, **{k[1:]: a for k, a in (like or {}).items() if k[0] == sh}})
            x.unlink([f"{letters(c)}{r}" for r, c in links])
            new[parts[sh]] = x.xml
        new["xl/workbook.xml"] = _recalculates(z.read("xl/workbook.xml").decode("utf-8-sig"))
        if kind != was:                                        # a template saved as a workbook
            new["[Content_Types].xml"] = z.read("[Content_Types].xml").decode("utf-8-sig").replace(f".{was}.main+xml", f".{kind}.main+xml")
    _save(path, new, out)


def _beside(b: Book, sh: str, r: int, c: int) -> str:
    """The nearest figure to the left in the row of a cell that has no look of its own: 30000 beside 32,000.00 reads as another kind of figure."""
    own = b.wb[sh]._cells.get((r, c))
    if own is not None and own.has_style:
        return ""
    y = next((y for k in range(c - 1, 0, -1) if (y := b.by_sheet[sh].get(r, {}).get(k)) is not None and (y.num or y.f)), None)
    return y.at if y is not None and re.search("[0#]", str(y.fmt)) and "%" not in y.fmt else ""


def _unlinked(b: Book, sh: str, r: int, c: int) -> str | None:
    """New words in a cell with a link: the link led to what the old words named. Gives the cell of words in the same column whose look they take
    ("" for none), and None for a cell without a link."""
    own = b.wb[sh]._cells
    if getattr(own.get((r, c)), "hyperlink", None) is None:
        return None
    near = sorted((abs(q - r), q) for q in b.by_sheet[sh] if q != r and (y := own.get((q, c))) is not None and isinstance(y.value, str) and y.hyperlink is None and (sh, q, c) in b.cells
                  and any(z.num and z.f is None for z in b.by_sheet[sh][q].values()))
    return f"{letters(c)}{near[0][1]}" if near else ""


def _parts(z) -> dict:
    """{sheet: its part in the zip}, also where a prefix stands before every name."""
    return XV._sheet_parts(SimpleNamespace(read=lambda name: re.sub(rb"<(/?)\w+:", rb"<\1", z.read(name))))


def _save(path, new: dict, out) -> None:
    """The zip with these parts replaced and every other one as it is; the file at `out` is the old one or the whole new one."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f"{out.name}.meshpool-{os.getpid()}.tmp")
    try:
        with zipfile.ZipFile(path) as z, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as to:
            for info in z.infolist():
                to.writestr(info, new[info.filename].encode("utf-8") if info.filename in new else z.read(info))
        os.replace(tmp, out)
    finally:
        tmp.unlink(missing_ok=True)


def _recalculates(xml: str) -> str:
    """xl/workbook.xml with the setting that makes Excel work everything out when it opens the file."""
    p = (re.search(r"<(\w+:)?workbook\b", xml) or [None, None])[1] or ""
    m = re.search(rf"<{p}calcPr\b[^>]*?(/?)>", xml)
    if m:
        new = re.sub(r'\sfullCalcOnLoad="[^"]*"', "", m[0])
        return xml[:m.start()] + new[:len(f"<{p}calcPr")] + ' fullCalcOnLoad="1"' + new[len(f"<{p}calcPr"):] + xml[m.end():]
    after = max(k + len(t) for t in (f"</{p}sheets>", f"</{p}functionGroups>", f"</{p}externalReferences>", f"</{p}definedNames>") if (k := xml.find(t)) >= 0)
    return f'{xml[:after]}<{p}calcPr fullCalcOnLoad="1"/>{xml[after:]}'


# ------------------------------------------------------------------------------------------------ what it works out to
_UNKNOWN = "Some formulas use functions that can't be worked out here; Excel works them out when it opens the file."


def _after(t: Template, out, blank: list, check: bool, shown: dict | None = None) -> dict:
    """The errors and the failing checks of the filled workbook, recalculated. What only waits for a cell that is still blank is counted apart.
    shown: what its formulas show, when that is known already."""
    from engines.sheets.qa import values_or_why
    b, tables = t.b, {}
    for x in t.b.formulas:                                     # LibreOffice doesn't work out Excel's data tables: all their figures stay as they are until Excel does
        if isinstance(f := b.wb[x.sheet]._cells[x.r, x.c].value, DataTableFormula):
            tables[x.key] = f"{x.sheet}!{f.ref}"
    formulas = [x for x in (*b.formulas, *t.new.values()) if x.key not in tables]
    why = f"The data table{'s' * (len(tables) > 1)} in {', '.join(tables.values())} show{'s' * (len(tables) == 1)} the figures from before until Excel opens the file and works them out." if tables else ""
    if not formulas:
        return {"errors": [], "checks": [], "waiting": 0, "why": why}
    if shown is None and check:
        wb, no = values_or_why(str(out))
        why = " ".join(x for x in (no, why) if x)
        shown = {ws.title: {at: c.value for at, c in wb.worksheets[k]._cells.items()} for k, ws in enumerate(b.wb.worksheets) if k < len(wb.worksheets)} if wb is not None else None      # by position: LibreOffice cuts long names
    now: dict = {sh: {} for sh in b.sheets}
    for x in formulas:
        now[x.sheet][x.r, x.c] = (shown or {}).get(x.sheet, {}).get((x.r, x.c))
    waits = t.below(blank)
    errors, checks, waiting = [], [], 0
    for x in formulas if shown is not None else ():
        v = now[x.sheet][x.r, x.c] = XV.own_error(x.f, now[x.sheet][x.r, x.c])
        x.v = v
        bad = isinstance(v, str) and v.startswith("#") and v in XV._ERRORS
        if bad and v == "#NAME?" and v not in x.f:             # a function that LibreOffice doesn't know: Excel may
            now[x.sheet][x.r, x.c] = None
            why += "" if _UNKNOWN in why else f"{' ' * bool(why)}{_UNKNOWN}"
        elif bad or is_check(x) and verdict(v) is False and ties(b.wb, x.f, x.sheet):
            waiting += x.key in waits
            if x.key not in waits:
                (errors if bad else checks).append(f"{x.where} {v}")
    with zipfile.ZipFile(out) as z:
        parts, new = _parts(z), {}
        for sh, cells in now.items():
            if cells and sh in parts:
                x = _Xml(z.read(parts[sh]).decode("utf-8-sig"))
                x.first_results({at: v for at, v in cells.items() if (sh, *at) in t.new and v is not None})
                if x.results(cells) or any(k[0] == sh for k in t.new):
                    new[parts[sh]] = x.xml
    if new:
        _save(out, new, out)
    return {"errors": errors, "checks": checks, "waiting": waiting, "why": why}
