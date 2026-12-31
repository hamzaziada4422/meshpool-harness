"""The statements of a report in the person's own line items, each of their totals beside the printed one.

    got = spread([fin], "their lines.xlsx", "out.xlsx")                          # equal labels find each other, got["ask"] lists the rest
    got = spread([fin], "their lines.xlsx", "out.xlsx", map={"Overheads": ["Selling expenses", "Administrative expenses"]})

fins: what scanned.read_financials gives, one for each report. Their cells become formulas over a sheet "As printed", where every figure stands with
its file and page; "Against the print" sets their totals beside the printed ones. A file that would lose a part when a sheet is added gets the figures
as values (fill_in.py), and the two sheets go into a workbook beside it."""
from __future__ import annotations

import datetime as dt
import os
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote

from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, PatternFill
from openpyxl.worksheet.hyperlink import Hyperlink
from openpyxl.worksheet.properties import PageSetupProperties

from engines.sheets import builder as B, fill_in as F, scanned as SN, statement_checks as SC, words as W
from engines.sheets.graph import is_check, letters, terms
from meshpool_harness import fsio, numnorm as N, scanread as SR

PRINTED, AGAINST = "As printed", "Against the print"
KIND = {"pl": "income statement", "bs": "balance sheet", "cf": "cash flow statement"}
YELLOW = PatternFill("solid", fgColor="FFF2A8")


# --------------------------------------------------------------------------------------------------- the reports
@dataclass(eq=False)
class Printed:
    """One line of a report: `name` is its label, with the total it stands under where a statement prints the same words twice."""
    line: SN.Line
    name: str
    key: str                              # the standard line it is, "" for none: a figure for each share has no thousands
    cost: bool                            # printed without brackets, and taken off in the printed total
    members: list                         # of a total: the lines it adds up from
    at: int = 0                           # its row on the sheet As printed

    def parts(self) -> set:
        """This line and every line that it adds up from, however deep."""
        out, todo = set(), [self]
        while todo:
            y = todo.pop()
            if y not in out:
                out.add(y)
                todo += y.members
        return out


class Report:
    def __init__(self, fin: SN.Financials):
        self.fin, self.name = fin, Path(fin.path).name
        self.scale = fin.scale or 1.0
        self.lines, by_page = [], {}
        lines = SN.printed_lines(fin)
        self.step = SN.print_step(fin, lines)
        pages = {p.index + 1: SR.stmt_of(p) for p in fin.pages if p.kind in KIND and p.rows}
        said = [(ln.kind, SC.fold(ln.label)) for ln in lines]
        for ln, key in zip(lines, said):
            st, name = pages[ln.page], ln.label
            if said.count(key) > 1:
                under = next((st.rows[t].label for t, _ in SN._under(st, ln.row)), "")
                name = f"{ln.label} ({under})" if under else f"{ln.label} (page {ln.page}, row {ln.row + 1})"
            x = Printed(ln, name, SC.role_of(ln.label), st.rows[ln.row].flipped, [])
            by_page[ln.page, ln.row] = x
            self.lines.append(x)
        for x in self.lines:
            if x.line.total:
                st = pages[x.line.page]
                m = next((m for c in range(len(st.rows[x.line.row].vals)) if (m := SC.foot_members(st.rows, x.line.row, c))), ())
                x.members = [by_page[x.line.page, j] for j in m if (x.line.page, j) in by_page]

    def find(self, label: str, text=None) -> list:
        """The lines with this label. The number of a note and the unit in brackets make no other line, all else that stands in them does."""
        for text in (text,) if text else (SC.fold, same_name):
            want = text(label)
            got = [x for x in self.lines if want and want in (text(x.name), text(x.line.label))]
            if got:
                return got
        return []

    def near(self, label: str) -> list:
        """The lines that have this label but for what stands in brackets: "Trade payables (related parties)" may be a part of the trade payables."""
        return self.find(label, _bare)


_IN_BRACKETS = re.compile(r"\(([^()]*)\)")
_NOTE = re.compile(r"(?:notes?|ايضاح|ايضاحات)?[\s\d]+[a-z]?(?:(?:and|و)?[\s\d]+[a-z]?)*")


def same_name(label: str) -> str:
    """A label without the brackets that hold the number of a note or a unit of money."""
    return SC.fold(_IN_BRACKETS.sub(lambda m: " " if W.unit(m[1]) == "money" or _NOTE.fullmatch(SC.fold(N.digits(m[1]))) else m[0], str(label)))


def _bare(label: str) -> str:
    return SC.fold(W._bare(str(label), 0))


# ------------------------------------------------------------------------------------------------- their own lines
@dataclass
class Own:
    label: str
    cells: dict                           # {year: (sheet, row, column)}
    total: bool                           # worked out by their own formula
    unit: str = ""
    made_of: list = field(default_factory=list)          # names of printed lines
    near: list = field(default_factory=list)             # the same but for what stands in brackets: to be proved


_BACK = re.compile(r"([^\W\d_]{1,4})(?:\s?[-\u2212]\s?(\d))?")          # FY, FY-1, N-2


def _headings(b, sh: str) -> dict:
    """The heading rows of a sheet, those with "FY-1 | FY" over an empty table included."""
    out = dict(b.head_rows[sh])
    for r, row in b.by_sheet[sh].items():
        back = [c for c, y in row.items() if (m := _BACK.fullmatch(b._text(y))) and (m[2] or any(b._text(z).startswith(f"{m[1]}-") for z in row.values()))]
        if r not in out and len(back) >= 2:
            out[r] = {c: b._head(c, row[c]) for c in back}
    return dict(sorted(out.items()))


def _years(heads: dict, last: int) -> dict:
    """{column: year} of a heading row: years and year ends, or "FY" and "FY-1" counted back from the last year of the report."""
    out = {}
    for c, h in heads.items():
        if h.period and h.period[0] == "Y":
            out[c] = h.period[1]
        elif h.period and h.period[0] == "M":
            out[c] = (h.period[1] - 1) // 12
        elif h.period and h.period[0] == "D":
            out[c] = dt.date.fromordinal(h.period[1]).year
    if not out:
        back = {c: m for c, h in heads.items() if (m := _BACK.fullmatch(h.text.strip()))}
        if len(back) >= 2 and len({m[1] for m in back.values()}) == 1 and len({m[2] for m in back.values()}) == len(back):
            out = {c: last - int(m[2] or 0) for c, m in back.items()}
    twice = [y for y in out.values() if list(out.values()).count(y) > 1]
    return {c: y for c, y in out.items() if y not in twice}      # twelve months of one year hold no annual figure


def own(t: F.Template, last: int) -> tuple:
    """(their lines, the years of their columns, the cells that hold a figure already)."""
    b, lines, years, held = t.b, {}, set(), []
    for sh in b.sheets:
        rows = _headings(b, sh)
        for r0, heads in rows.items():
            ycol = _years(heads, last)
            years |= set(ycol.values())
            end = min((r for r in rows if r > r0), default=10 ** 9)
            for r in range(r0 + 1, min(end, max(b.by_sheet[sh], default=0) + 1)):
                for c, y in ycol.items():
                    k = sh, r, c
                    x, place = b.cells.get(k), t.places.get(k)
                    label = b.row_name(sh, r, c)[0]
                    if not label or x is None and place is None or x is not None and x.f and (b.is_ratio(x) or is_check(x)):
                        continue
                    if x is not None and not x.f:
                        if x.num:
                            held.append((label, y, k))
                        continue
                    ln = lines.setdefault((sh, r), Own(label, {}, x is not None, (place or t._what(x))["unit"]))
                    ln.cells[y] = k
    return list(lines.values()), years, held


def unit_of(text: str) -> tuple:
    """(currency, scale or None) that words state."""
    cur, scale = W.money_unit(text) or ("", 1.0)
    said = SC.detect_units(text)[0]                            # "ألف جنيه" says a thousand too
    scale = max(scale, said)
    return cur or SN._currency(text), scale if cur or scale > 1 else None


def stated(t: F.Template, units: list, reports: list) -> tuple:
    """((currency, scale) that their file states, or None; the question when a report is in another currency). units: [(a unit, its sheet)]."""
    said = next((u for text, _ in units if (u := unit_of(text))[1]), None) or next((u for _, sh in units if (u := unit_of(t.b._notes[sh]))[1]), None)
    for r in reports:
        if said and said[0] and r.fin.currency and said[0] != r.fin.currency.upper():
            return said, f"Nothing was written: {r.name} is in {r.fin.currency} and {Path(t.path).name} in {said[0]}. At which rate should it be turned over?"
    return said, ""


def _sign(t: F.Template, k: tuple, x: Printed, totals: dict) -> int:
    """1 or -1: how a printed figure enters their cell k. The proof is a total of theirs that the report prints too: what the line does to it in the
    print, it does in their file. The highest such total counts, for "Total expenses" is shown with or without brackets. Without one it goes in as
    printed."""
    minus = any(v < 0 for v in x.line.values.values())         # brackets in the print
    if not (minus or x.cost):
        return 1
    out, seen, level = 1, {k}, [(k, 1)]
    while level:
        up = []
        for at, sign in level:
            for y in t.b.readers(at):
                if y.key in seen or y.tree is None or y.sheet == at[0] and y.c != at[2]:
                    continue
                s = next((s for s, n in terms(y.tree) if n[0] == "r" and n[1] == at[0] and n[2] <= at[1] <= n[4] and n[3] <= at[2] <= n[5]), 0)
                if s:
                    seen.add(y.key)
                    up.append((y.key, sign * s))
                    if any(p is not x and x in p.parts() for p in totals.get((y.sheet, y.r), ())):
                        out = -sign * s * (-1 if minus else 1)
        level = up
    return out


# ------------------------------------------------------------------------------------------------------ the spread
def spread(fins, into, out, map: dict | None = None) -> dict:
    """Their file with the figures of the reports. The result: "made" (their line and the printed lines it is made of), "ask" (their lines and
    printed lines without a partner), "totals", "left_out", "twice" and "notes", the sentences for the person."""
    reports = sorted((Report(f) for f in ([fins] if isinstance(fins, SN.Financials) else fins) if f.years), key=lambda r: -max(r.fin.years))
    if not reports:
        raise ValueError("No statement with years was read, so there is nothing to spread.")
    t = F.Template(into)
    lines, years, held = own(t, max(reports[0].fin.years))
    if not lines:
        raise ValueError(f"{Path(into).name} has no empty cells between line items and years to fill" + (f"; {len(held)} already hold a figure." if held else "."))
    said, ask = stated(t, [(ln.unit, next(iter(ln.cells.values()))[0]) for ln in lines], reports)
    if ask:
        return {"xlsx": "", "made": [], "ask": {}, "totals": [], "left_out": [], "twice": [], "notes": [ask]}
    notes = []
    factor = {id(r): r.scale / said[1] if said else 1.0 for r in reports}
    if not said:
        notes.append(f"{Path(into).name} names no unit; the figures stand in {reports[0].fin.currency} {reports[0].fin.unit_words or 'units'}, as printed.".replace("in  ", "in "))
    unknown = _match(lines, reports, map or {})
    if unknown:
        notes.append("Not found, so not used: " + "; ".join(unknown) + ". Is it written otherwise?")

    book = _Sheets(reports, factor, years)
    _prove(t, lines, reports, book)
    totals = {next(iter(ln.cells.values()))[:2]: [x for r in reports for n in ln.made_of for x in r.find(n)] for ln in lines if ln.total and ln.made_of}
    put, sources, made, short, none = {}, {}, {}, {}, {}
    for ln in lines:
        for y, k in ln.cells.items():
            r, xs = _of_year(reports, ln.made_of, y)
            if ln.total:
                continue
            if r is None:
                if ln.made_of and any(y in rep.fin.years for rep in reports):
                    none.setdefault(ln.label, []).append(str(y))
                continue
            if lost := [n for n in ln.made_of if not r.find(n)]:
                short.setdefault((ln.label, r.name, " + ".join(x.name for x in xs), _list(lost)), []).append(str(y))
            put[k] = y, [(r, x, _sign(t, k, x, totals)) for x in xs]
            made.setdefault(ln.label, dict.fromkeys(ln.made_of))
            sources[k] = f"{r.name}, page{'s' if len({x.line.page for x in xs}) > 1 else ''} {', '.join(str(p) for p in dict.fromkeys(x.line.page for x in xs))}: {' + '.join(x.name for x in xs)}"
            for x in xs:
                book.used.setdefault(id(x), {})[ln.label] = None
    checks = [(ln, y, k, *_of_year(reports, ln.made_of, y)) for ln in lines if ln.total and ln.made_of for y, k in ln.cells.items()]
    checks = [(ln.label, y, k, [(r, x, _sign(t, k, x, totals)) for x in xs]) for ln, y, k, r, xs in checks if r is not None]
    res = _write(t, into, out, put, sources, checks, book)
    notes = res.pop("notes") + notes
    left, twice = _unused(lines, reports, years)
    empty = [ln for ln in lines if not ln.total and not ln.made_of]
    asked = [ln.label for ln in empty]
    without = {(x.sheet, x.r) for x in t.b.after([k for ln in empty for k in ln.cells.values()])} - {k[:2] for (label, y, k, _), x in zip(checks, res["totals"]) if x["ok"]}
    without = [ln.label for ln in lines if ln.total and not W.names_check(ln.label) and next(iter(ln.cells.values()))[:2] in without]
    notes += brackets(lines)
    if asked and left:
        notes.append(f"No printed line has the name of: {_list(asked)}. Printed and not used yet: {_list(left)}. Which belong together?")
    elif asked:
        notes.append(f"Empty, because nothing is printed under the name: {_list(asked)}." + (f" Worked out without them, and proved by no printed total: {_list(without)}." if without else ""))
    elif left:
        notes.append(f"Printed and used in none of the lines: {_list(left)}. Should {'it' if len(left) == 1 else 'they'} go into one?")
    for (label, file, has, lost), ys in short.items():
        notes.append(f"{label} {', '.join(sorted(ys))} holds only {has}, because {file} does not print: {lost}.")
    if none:
        notes.append("Not printed for the year, so left empty: " + "; ".join(f"{label} {', '.join(sorted(ys))}" for label, ys in none.items()) + ".")
    for name, where in twice:
        notes.append(f"{name} is used more than once: {where}. Is that meant?")
    off = [x for x in res["totals"] if not x["ok"]]
    if off and asked and left:
        notes.append(f"Totals that don't agree with the print yet: {_list(x['line'] for x in off)}.")
    else:
        for x in off:
            notes.append(f"{x['line']} {x['year']} is {x['theirs']:,.10g} here and {x['printed']:,.10g} in the print ({x['where']}), a difference of {x['difference']:,.10g}. What is missing?")
    lone = [ln.label for ln in lines if ln.total and not ln.made_of and not W.names_check(ln.label) and (left or ln.label not in without)]
    if lone:
        notes.append(f"No total with this name is printed, so there was nothing to compare: {_list(lone)}.")
    missing = sorted(y for y in years if not any(y in r.fin.years for r in reports)) or []
    if missing:
        notes.append(f"No report given prints {_list([str(y) for y in missing])}: those columns stay empty.")
    if held:
        notes.append(f"{len(held)} cell{'s' * (len(held) != 1)} already held a figure and {'were' if len(held) != 1 else 'was'} left alone.")
    unsure = sorted({(x.name, y, x.line.page) for y, ps in put.values() for _, x, _ in ps if y in x.line.unsure})
    if unsure:
        notes.append("Hard to read, yellow on the sheet As printed: " + "; ".join(f"{n} {y}, page {p}" for n, y, p in unsure) + ". Please check them against the page.")
    return {**res, "made": [{"line": a, "made_of": list(v)} for a, v in made.items()], "ask": {"lines": asked, "printed": left} if asked else {}, "left_out": left,
            "twice": [n for n, _ in twice], "notes": notes}


def _list(names) -> str:
    return "; ".join(dict.fromkeys(names))


def _match(lines: list, reports: list, given: dict) -> list:
    """Sets what each of their lines is made of: what the map says, else the printed line of the same name. Returns the names nobody has."""
    unknown, names = [], {}
    for k, v in given.items():
        for text in (SC.fold, same_name, _bare):
            hit = {same_name(ln.label) for ln in lines if text(ln.label) == text(k)}
            if hit:
                break
        if len(hit) == 1:
            names[hit.pop()] = v
        else:
            unknown.append(k)
    for ln in lines:
        parts = names.get(same_name(ln.label))
        if parts is not None:
            parts = [parts] if isinstance(parts, str) else parts
            ln.made_of = [p for p in parts if any(r.find(p) for r in reports)]
            unknown += [p for p in parts if p not in ln.made_of]
            continue
        ln.made_of = _one([x for r in reports for x in r.find(ln.label)])
        ln.near = [] if any(r.find(ln.label) for r in reports) else list(dict.fromkeys(x.name for r in reports for x in r.near(ln.label)))
    return list(dict.fromkeys(unknown))


def _one(hits: list) -> list:
    """The name of the printed line that these are; none when they are lines with different figures: the cash of the balance sheet and of the cash
    flow is one figure, or a question."""
    if len({x.name for x in hits}) > 1:
        a = hits[0].line.values
        if any(abs(x.line.values[y] - a[y]) > 1e-9 for x in hits for y in a if y in x.line.values):
            return []
    return [hits[0].name] if hits else []


def leaves(b, k: tuple, held: dict, seen: tuple = ()) -> list | None:
    """[(sign, cell, figure)] of the figures that their cell adds up, those in `held` for cells that are still empty. None when it is no sum."""
    if k in held:
        return [(1, k, held[k])]
    x = b.cells.get(k)
    if x is None or x.f is None:
        return [(1, k, x.v)] if x is not None and x.num else []
    if k in seen or x.tree is None:
        return None
    out = []
    for sign, n in terms(x.tree):
        if n[0] == "n":
            out.append((sign, None, n[1]))
            continue
        if n[0] != "r" or n[1] not in b.by_sheet or (n[4] - n[2] + 1) * (n[5] - n[3] + 1) > F.WIDE:
            return None
        for r in range(n[2], n[4] + 1):
            for c in range(n[3], n[5] + 1):
                got = leaves(b, (n[1], r, c), held, (*seen, k))
                if got is None:
                    return None
                out += [(sign * s, at, v) for s, at, v in got]
    return out


def _prove(t: F.Template, lines: list, reports: list, book: _Sheets) -> None:
    """A line that has a printed one's name but for its brackets is that line when a total of theirs comes to the printed total with its figure in it, and
    not without it. Without such a total it is asked about."""
    open_ = [ln for ln in lines if len(ln.near) == 1 and not ln.total]
    if not open_:
        return
    for ln in open_:
        ln.made_of = ln.near
    totals = {next(iter(ln.cells.values()))[:2]: [x for r in reports for n in ln.made_of for x in r.find(n)] for ln in lines if ln.total and ln.made_of}
    held, whose = {}, {}
    for ln in lines:
        for y, k in ln.cells.items() if not ln.total else ():
            r, xs = _of_year(reports, ln.made_of, y)
            if r is not None:
                held[k], whose[k] = book.value([(r, x, _sign(t, k, x, totals)) for x in xs], y), ln
    proved = set()
    for ln in lines:
        for y, k in ln.cells.items() if ln.total and ln.made_of else ():
            r, xs = _of_year(reports, ln.made_of, y)
            got = leaves(t.b, k, held) if r is not None else None
            if not got:
                continue
            printed, here = book.value([(r, x, 1) for x in xs], y), sum(s * v for s, _, v in got)
            room = max(1.0, len(got) / 2) * r.step * book.factor[id(r)]
            if abs(abs(here) - abs(printed)) <= room:
                proved |= {id(whose[at]) for _, at, v in got if at in whose and abs(v) > room}
    for ln in open_:
        if id(ln) not in proved:
            ln.made_of = []


def brackets(lines: list) -> list:
    """The question about lines that only their brackets tell from a printed one."""
    said = {ln.label: ln.near for ln in lines if ln.near and not ln.made_of}
    return [f"The same words but for what stands in brackets, so not taken as one line: {'; '.join(f'{a}, printed: {_list(b)}' for a, b in list(said.items())[:12])}. Which are the same? A map says it."] if said else []


def _of_year(reports: list, names: list, y: int) -> tuple:
    """(the newest report that prints these lines for a year, the lines), (None, []) when none does."""
    for r in reports:
        xs = [x for n in names if (x := next((x for x in r.find(n) if y in x.line.values), None)) is not None]
        if xs:
            return r, list(dict.fromkeys(xs))
    return None, []


def _unused(lines: list, reports: list, years: set) -> tuple:
    """(printed lines that no line of theirs holds, [(a printed line that counts twice, where)]), in the statements that they have lines of."""
    left, twice = [], {}
    for r in reports:
        used: dict = {}
        whole: set = set()
        for ln in lines:
            xs = [x for n in ln.made_of for x in r.find(n)]
            if ln.total:
                continue
            for x in dict.fromkeys(xs):
                used.setdefault(x, []).append(ln.label)
                whole |= x.parts()
                for z in xs:
                    if z is not x and z in x.parts():
                        twice[z.name] = f"in {ln.label}, by itself and in {x.name}"
        for x, where in used.items():
            if len(set(where)) > 1:
                twice[x.name] = "in " + " and in ".join(dict.fromkeys(where))
        kinds = {x.line.kind for x in used}
        left += [x.name for x in r.lines if x.line.kind in kinds and not x.line.total and x not in whole and any(v and y in years for y, v in x.line.values.items())]
    return list(dict.fromkeys(left)), list(twice.items())


# --------------------------------------------------------------------------------------------------- the two sheets
def as_words(text) -> str:
    """Words of a page without the characters that a workbook can't hold: a page break in a label."""
    return ILLEGAL_CHARACTERS_RE.sub(" ", str(text))


def words_in(ws, row: int, column: int, text):
    """A cell with words of a document or a file: they are never worked out as a formula."""
    from engines.research.grid import _put
    return _put(ws, row, column, as_words(text))


class _Sheets:
    """As printed and Against the print, on any workbook."""

    def __init__(self, reports: list, factor: dict, years: set):
        self.reports, self.factor, self.used = reports, factor, {}
        self.years = sorted({y for r in reports for y in r.fin.years} | years & {y for r in reports for y in r.fin.years})
        self.unit_at: dict = {}

    def printed(self, ws, folder: Path) -> None:
        self.ws = ws
        self.page(ws)
        n = len(self.years)
        B.title(ws, "As printed in the reports. Blue: read from the page. Yellow: hard to read.")
        B.header(ws, 3, ["Statement", "Source file", "Page", "Line as printed", *[f"FY{y}" for y in self.years], "Goes into"])
        B.freeze(ws, "E4")
        at = 4
        for r in self.reports:
            B.section(ws, at, "", n + 5)
            words_in(ws, at, 1, f"{r.name}, {r.fin.currency} {r.fin.unit_words or 'units'}".replace(",  ", ", "))
            f = self.factor[id(r)]
            if f != 1:
                at += 1
                ws.cell(at, 4, "One unit of this report in the unit of the template")
                B.input_cell(ws, f"E{at}", f, "General")
                self.unit_at[id(r)] = f"$E${at}"
            for x in r.lines:
                at += 1
                x.at = at
                for c, v in enumerate((KIND[x.line.kind].capitalize(), r.name, f"page {x.line.page}", x.name), 1):
                    words_in(ws, at, c, v)
                if os.path.exists(r.fin.path):
                    ws.cell(at, 2).hyperlink = _relative(r.fin.path, folder)
                    ws.cell(at, 2).font = B.LINK_FONT
                for y, v in x.line.values.items():
                    c = B.input_cell(ws, f"{self.column(y)}{at}", v, "int" if float(v).is_integer() else "#,##0.00;(#,##0.00)")
                    c.fill = YELLOW if y in x.line.unsure else PatternFill()
                words_in(ws, at, 5 + n, ", ".join(self.used.get(id(x), ()))).alignment = Alignment(horizontal="left", indent=1)
            at += 2
        for c, w in zip("ABCD", (24, 28, 10, 48)):
            ws.column_dimensions[c].width = w
        for y in self.years:
            ws.column_dimensions[self.column(y)].width = 14
        ws.column_dimensions[letters(5 + n)].width = 34

    @staticmethod
    def page(ws) -> None:
        ws.page_setup.orientation, ws.page_setup.fitToHeight, ws.sheet_properties.pageSetUpPr = "landscape", 0, PageSetupProperties(fitToPage=True)

    def column(self, y: int) -> str:
        return letters(5 + self.years.index(y))

    def formula(self, parts: list, y: int) -> str:
        """='As printed'!F12-'As printed'!F13, brought into the unit of the template."""
        sh = B._q(self.ws.title)
        out = "".join(("-" if s < 0 else "+" if k else "") + f"{sh}!{self.column(y)}{x.at}" for k, (_, x, s) in enumerate(parts))
        f = self.unit_at.get(id(parts[0][0]))
        whole = any(x.key in ("eps", "shares") for _, x, _ in parts)
        return f"={out}" if f is None or whole else f"=({out})*{sh}!{f}" if len(parts) > 1 else f"={out}*{sh}!{f}"

    def value(self, parts: list, y: int) -> float:
        f = 1.0 if any(x.key in ("eps", "shares") for _, x, _ in parts) else self.factor[id(parts[0][0])]
        return round(sum(s * x.line.values.get(y, 0) for _, x, s in parts) * f, 9)

    def against(self, ws, rows: list) -> None:
        """rows: [(their label, year, their figure or formula, printed as formula, rounding allowed, where)]."""
        self.page(ws)
        B.title(ws, "Each total of the template beside the printed one")
        B.header(ws, 3, ["Total", "Year", "Here", "Printed", "Difference", "Rounding allowed", "Result", "Printed in"])
        B.freeze(ws, "A4")
        for at, (label, y, here, printed, room, where) in enumerate(rows, 4):
            words_in(ws, at, 1, label)
            ws.cell(at, 2, f"FY{y}")
            fmt = "int" if room >= .5 else "#,##0.000;(#,##0.000)"
            (B._f if isinstance(here, str) else B.input_cell)(ws, f"C{at}", here, fmt).fill = PatternFill()
            B._f(ws, f"D{at}", printed, fmt)
            B._f(ws, f"E{at}", f"=C{at}-D{at}", fmt)
            B.input_cell(ws, f"F{at}", room, "General").fill = PatternFill()
            B._f(ws, f"G{at}", f'=IF(ABS(E{at})<=F{at},"OK","Differs")').alignment = Alignment(horizontal="center")
            words_in(ws, at, 8, where)
        for c, w in zip("ABCDEFGH", (40, 10, 16, 16, 14, 18, 12, 44)):
            ws.column_dimensions[c].width = w


def _relative(path, folder: Path) -> str:
    """A link that still opens after the folder has moved."""
    try:
        return quote(os.path.relpath(path, folder).replace(os.sep, "/"))
    except ValueError:                                         # another drive
        return Path(path).resolve().as_uri()


def rebuilds(path) -> bool:
    """Whether openpyxl can load and save this file without losing or changing a part that a person sees: a drawing, a chart, an extension, macros'
    controls or a part of another program."""
    import io
    family = lambda n: re.sub(r"\d+", "", n.lower())
    plain = re.compile(r"xl/(calcchain\.xml|sharedstrings\.xml|printersettings/|worksheets/_rels/|metadata\.xml)|docprops/|.*/$")
    with zipfile.ZipFile(path) as z:
        before = {family(n) for n in z.namelist()}
        if any(n.startswith(("xl/charts/", "xl/drawings/")) and not n.endswith((".vml", ".rels")) for n in before):         # .vml: the notes on cells
            return False
        if any(b"extLst" in z.read(n) for n in z.namelist() if re.match(r"xl/worksheets/[^/]+\.xml$", n)):
            return False
    held = io.BytesIO()
    load_workbook(path, keep_vba=str(path).lower().endswith("m")).save(held)
    with zipfile.ZipFile(held) as z:
        after = {family(n) for n in z.namelist()}
    return not {n for n in before - after if not n.endswith(".vml") and "/comments" not in n and not plain.match(n)}


def turned(ws) -> None:
    """A sheet from right to left, its English title running into it."""
    ws.sheet_view.rightToLeft, ws["A1"].alignment = True, Alignment(horizontal="right")


def free(names, name: str) -> str:
    k = 2
    out = name
    while out.casefold() in {n.casefold() for n in names}:
        out, k = f"{name} ({k})", k + 1
    return out


def beside(out: Path, what: str) -> Path:
    """The second file of a result, "plan, changes.xlsx": never one that stands there already."""
    names = {p.stem for p in out.parent.glob("*.xlsx")} if out.parent.is_dir() else ()
    return out.with_name(f"{free(names, f'{out.stem}, {what}')}.xlsx")


def _write(t: F.Template, into, out, put: dict, sources: dict, checks: list, book: _Sheets) -> dict:
    """Writes the workbook, looks at what it works out to, and sets the totals beside the print."""
    from engines.sheets.qa import values_or_why
    out, clean, notes, second = Path(out), rebuilds(into), [], ""
    if clean:
        wb = load_workbook(into, keep_vba=str(into).lower().endswith("m"))
        wb.template = "template" in F.KINDS.get(out.suffix.lower(), "")
        ws, home = wb.create_sheet(free(wb.sheetnames, PRINTED)), out
    else:
        got = F.write(into, {f"{k[0]}!{letters(k[2])}{k[1]}": book.value(ps, y) for k, (y, ps) in put.items()}, out,
                      sources={f"{k[0]}!{letters(k[2])}{k[1]}": v for k, v in sources.items()})
        notes += [f"{x['cell']} was not filled: {x['why']}." for x in got["not_placed"]]
        wb, home = Workbook(), beside(out, "as printed")
        ws, ws.title = wb.active, PRINTED
        second = str(home)
        notes.append(f"{Path(into).name} holds charts or other parts that would be damaged if formulas and sheets were added, so it got the figures as values, and the pages stand in {home.name}.")
    book.printed(ws, home.parent)
    if any(t.b.wb[k[0]].sheet_view.rightToLeft for k in put):
        turned(ws)
    if clean:
        for k, (y, ps) in put.items():
            c, look = wb[k[0]].cell(k[1], k[2]), F._beside(t.b, *k)
            if look:
                c._style = wb[k[0]][look]._style
            elif not c.has_style:
                c.number_format = "#,##0"
            c.value = book.formula(ps, y)
            if at := F._source_cell(t.b, k):
                words_in(wb[at[0]], at[1], at[2], sources[k])
        wb.calculation.fullCalcOnLoad = True
        fsio.save_office(wb, out)
    now, why = values_or_why(str(out))
    errors, totals, rows = [], [], []
    if now is None:
        notes.append(f"The totals were not looked at here: {why}")
    else:
        errors = [f"{x.where} {v}" for x in t.b.formulas if isinstance(v := now[x.sheet].cell(x.r, x.c).value, str) and v in F.XV._ERRORS]
    for label, y, k, ps in checks:
        r = ps[0][0]
        room = max(1.0, len({p for _, x, _ in ps for p in x.parts() if not p.line.total}) / 2) * r.step * book.factor[id(r)]
        theirs, printed = now[k[0]].cell(k[1], k[2]).value if now is not None else None, book.value(ps, y)
        if isinstance(theirs, (int, float)) and abs(theirs + printed) <= room < abs(theirs - printed):
            ps, printed = [(r_, x, -s) for r_, x, s in ps], -printed          # shown without brackets in one of the two
        where = f"{r.name}, page {ps[0][1].line.page}"
        rows.append((label, y, f"={B._q(k[0])}!{letters(k[2])}{k[1]}" if clean else theirs, book.formula(ps, y), round(room, 9), where))
        if isinstance(theirs, (int, float)):
            totals.append({"line": label, "year": y, "theirs": theirs, "printed": printed, "difference": round(theirs - printed, 9), "ok": abs(theirs - printed) <= room, "where": where})
    if rows:
        ag = wb.create_sheet(free(wb.sheetnames, AGAINST))
        book.against(ag, rows)
        if ws.sheet_view.rightToLeft:
            turned(ag)
    if rows or not clean:
        fsio.save_office(wb, home)
    if errors:
        notes.append(f"After recalculation {len(errors)} formula{'s' * (len(errors) != 1)} of the template end{'s' * (len(errors) == 1)} in an error: {_list(errors[:8])}.")
    return {"xlsx": str(out), "beside": second, "totals": totals, "errors": errors, "notes": notes}
