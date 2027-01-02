"""The statements of a report in the person's own line items, each of their totals beside the printed one.

    got = spread([fin], "their lines.xlsx", "out.xlsx")                          # equal labels find each other, got["ask"] lists the rest
    got = spread([fin], "their lines.xlsx", "out.xlsx", map={"Overheads": ["Selling expenses", "Administrative expenses"]})

fins: what scanned.read_financials gives, one for each report. Their cells become formulas over a sheet "As printed", where every figure stands with
its file and page; "Against the print" sets their totals beside the printed ones, and "Changes" lists the figures that a newer report prints otherwise. A file that would lose a part when a sheet is added gets the figures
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
from openpyxl.worksheet.properties import PageSetupProperties

from engines.sheets import builder as B, fill_in as F, scanned as SN, statement_checks as SC, words as W
from engines.sheets.graph import is_check, letters, terms
from engines.sheets.trace import key_of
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
        self._period()

    def _period(self) -> None:
        """close: the month its years end in, None when it isn't said. split: whether it prints 2024/25. part: the words that say that its figures are
        of a part of a year, or a balance sheet at two different days of the year: a half-year report beside the last year end."""
        ends, self.split, self.part = {}, False, ""
        for p in self.fin.pages:
            if p.kind not in KIND or not p.rows:
                continue
            heads = [str(p.columns[c]) for c, y in SN.year_columns(p.columns).items() if y]
            for h in heads:
                self.split = self.split or bool(_SPLIT.fullmatch(N.digits(h).strip()))
                if m := month_of(h) or month_of(p.title):
                    ends.setdefault(p.kind == "bs", {}).setdefault(m, h if month_of(h) else p.title)
                if p.kind != "bs" and not self.part and (short(h) or not _whole(h) and short(p.title)):
                    self.part = h if short(h) else p.title
        days = sorted(ends.get(True, ()))
        if not self.part and len(days) > 1 and 1 < days[-1] - days[0] < 11:         # 3 January beside 28 December is a year of 53 weeks
            self.part = " and ".join(ends[True][m] for m in (days[0], days[-1]))
        months = {m for ms in ends.values() for m in ms}
        self.close = months.pop() if len(months) == 1 else None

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
    """A label without the brackets that hold the number of a note, a unit of money or a second name of the same thing."""
    label = W.one_name(label) if "(" in str(label) else label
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
    money: tuple | None = None            # (currency, scale) that their file states for it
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


def year_tables(b, sh: str, rep: Report) -> tuple:
    """([(the row that a table of theirs begins with, its heads, its rows)], questions). Every row that may be years cuts a table, for what stands below it
    may belong to those years: the figures of the report prove the one or the other, and where they don't, nothing below is read or written, and it is
    said. Who writes into their cells takes the years from here."""
    rows, maybe, cut = _headings(b, sh), b.maybe_years.get(sh, {}), []           # cut: [row, sure, its columns]
    for r in sorted({*rows, *b.by_sheet[sh]}):
        if r in rows and r not in maybe:
            heads = rows[r]
            cut.append((r, True, {c for c, h in heads.items() if h.period} or {c for c in heads if c > min(heads)}))
        elif (over := next((x for x in reversed(cut) if x[2] & set(b.by_sheet[sh][r])), None)) and (r in maybe or _may_be_years(b, sh, r, over, rows, rep)):
            cut.append((r, False, over[2]))
    last, out, asked = max(b.by_sheet[sh], default=0), [], []
    for k, (r0, sure, cols) in enumerate(cut):
        down = range(r0 + 1, next((r for r, _, cs in cut[k + 1:] if cs & cols), last + 1))
        heads = rows.get(r0) or {c: b._head(c, x) for c, x in b.by_sheet[sh][r0].items()}
        now = next((x for x in reversed(out) if x[3] & cols), None)
        before, mine = _years(now[1], rep)[0] if now else {}, _years(heads, rep)[0]
        less = {y for c, y in before.items() if c not in mine} & set(rep.fin.years)             # "Stores | 2023 | 2024 | " under 2023, 2024, 2025
        if sure and not (less and mine and all(before.get(c) == y and heads[c].cell.num for c, y in mine.items())):
            out.append((r0, heads, down, cols))
            continue
        if now and mine and not less and all(before.get(c) == y for c, y in mine.items()):
            out.append((now[0], {c: h for c, h in now[1].items() if c in heads}, down, cols))       # the same years again, for the columns that it names
            continue
        here, there = _fits(b, sh, down, mine, rep), _fits(b, sh, down, before, rep)
        if len(here - there) > 1 and not there - here:
            out.append((r0, heads, down, cols))
        elif now and len(there - here) > 1 and not here - there:
            out.append((now[0], now[1], range(r0, down.stop), cols))
        elif any(rep.find(name) or rep.near(name) for r in down if (name := b.row_name(sh, r, min(cols))[0])):
            said = [h.text for c, h in sorted(heads.items()) if h.text]
            year = next(iter(mine.values()), max(rep.fin.years))
            asked.append(f"{sh}, rows {r0} to {down.stop - 1}: {' | '.join(said)} in row {r0} may be the years of another table or a line of figures, so nothing was read or changed there. "
                         f"If they are years, write them as FY{year}, one over each column, and give the report again.")
    return [x[:3] for x in out], asked


def _may_be_years(b, sh: str, r: int, over: tuple, rows: dict, rep: Report) -> bool:
    """Whether all that a row holds under the heading above it are years or days: that heads the next table, or is a count that looks like it. A line of the report
    is none: trade receivables of 2,000 and 2,100."""
    q, sure, cols = over
    row = b.by_sheet[sh][r]
    at = {c: W.period(x.v) for c, x in row.items() if c in cols and x.v not in (None, "")}
    if not at or sure and r == q + 1 and b._spans(rows[q]) or not all(p and p[0] in "YD" and not (row[c].num and "," in str(row[c].fmt)) for c, p in at.items()):
        return False
    last = max(rep.fin.years)
    if rep.find(b.row_name(sh, r, min(cols))[0]) or any(p[0] == "Y" and not last - 40 <= p[1] <= last + 15 for p in at.values()):
        return False
    return len(at) == 1 or len(set(at.values())) > 1


def _fits(b, sh: str, down, years: dict, rep: Report) -> set:
    """The rows whose figures are the printed ones of these years, whatever the unit: a figure that is too small to tell counts for nothing."""
    out = set()
    for r in down:
        for c, y in years.items():
            x = b.cells.get((sh, r, c))
            if x is None or not x.num or not x.v:
                continue
            for p in (q.line.values.get(y) for q in rep.find(b.row_name(sh, r, c)[0])):
                if p and abs(p) > 20 * rep.step and any(SN.same_print(abs(x.v), abs(p) * f, (rep.step * f + SN._step([x.v])) / 2, False) for f in (1.0, 1e3, 1e-3, 1e6, 1e-6)):
                    out.add(r)
    return out


_SPLIT = re.compile(r"(?:19|20)\d\d\s*/\s*(?:\d\d){1,2}")
_DATE = re.compile(r"(?<!\d)(?:(\d{4})[./-](\d{1,2})[./-]\d{1,2}|(\d{1,2})[./-](\d{1,2})[./-](?:\d\d){1,2})(?!\d)")
_STEPS = {**{w: k for w, k in W._STEP.items() if k in "MQW"}, "اشهر": "M", "شهور": "M", "اسابيع": "W", "h1": "H", "h2": "H", "half": "H", "halbjahr": "H", "semester": "H", "semestre": "H", "نصف": "H"}
_ALL = {"M": ("12", "twelve", "douze", "عشر"), "Q": ("4", "four"), "W": ("52", "53")}
_PLANNED = frozenset(W.norm("e f b p bud budget budgeted fc forecast fcst plan planned proj projected projection estimate est estimated prevu prevision متوقع موازنه ميزانيه تقدير توقعات").split())


def month_of(text) -> int | None:
    """The month of the day or the year that a heading or a title names: 12 for "31 December 2025" and "31.12.2025"."""
    ws = W.norm(text).split()
    for k, w in enumerate(ws):
        if w in W._MONTHS and any(v[:1].isdigit() for v in ws[max(0, k - 1):k] + ws[k + 1:k + 2]):
            return W._MONTHS[w]
    if m := _DATE.search(N.digits(str(text or ""))):
        a, b = (int(m[2]), 0) if m[1] else (int(m[4]), int(m[3]))
        return a if 1 <= a <= 12 else b if 1 <= b <= 12 else None
    return None


def short(text) -> bool:
    """Whether a heading speaks of a part of a year: "Six months ended 30 June 2025", "H1 2025", "Q2 2025"."""
    ws, p = W.norm(text).split(), W.period(str(text or ""))
    months = [int(n) for a, n, z in map(W._cut, ws) if n and not a and z == "m"]        # 9M 2025
    if p and p[0] == "Q" or any(n < 12 for n in months) or p and p[0] == "M" and month_of(text) is None:
        return True
    return any(k == "H" or k == "Q" and not i or i and ws[i - 1] not in _ALL[k] for i, w in enumerate(ws) if (k := _STEPS.get(w)))


def _whole(text) -> bool:
    """Whether a heading says that its figures are of a whole year."""
    return not short(text) and any(W._STEP.get(w) in ("Y", "M", "W") for w in W.norm(text).split())


def _planned(h) -> bool:
    """A year headed as a plan or an estimate, 2025E: an annual report prints no figure of it."""
    ws = W.norm(h.text).split()
    return bool(h.case) or not W.actual(h.text) and any(w in _PLANNED or W._cut(w)[1] and W._cut(w)[2] in _PLANNED for w in ws)


def _years(heads: dict, rep: Report) -> tuple:
    """({column: year} of a heading row for the columns that stand for the years of a report: years, year ends in the month in which its year closes, or
    "FY" and "FY-1" counted back from its last year; {column: (year, why)} for those that stand for something else)."""
    out, other, dated = {}, {}, {}
    for c, h in heads.items():
        kind, n = h.cell is not None and W.period(h.cell.v) or h.period or ("", 0)       # the book calls Jun 2024 beside Jun 2025 a year
        if kind == "Y":
            split = bool(_SPLIT.fullmatch(h.text.strip()))
            y, why = n + (split and not rep.split), "another year end" if split and not rep.split and rep.close == 12 else ""
        elif kind == "D" and h.cell is not None and re.fullmatch(r"[yY]+", str(h.cell.fmt).split(";")[0]):
            y, why = dt.date.fromordinal(n).year, ""
        elif kind in ("M", "D"):
            y, m = ((n - 1) // 12, (n - 1) % 12 + 1) if kind == "M" else (dt.date.fromordinal(n).year, dt.date.fromordinal(n).month)
            y -= rep.split
            why = "a part of a year" if short(h.text) else "" if m == (rep.close or 12) else "another year end" if rep.close else "a month that the report doesn't name as its year end"
            dated.setdefault(y, []).append(c)
        elif kind == "Q" and n >= 4:
            y, why = (n - 1) // 4, "a part of a year"
        else:
            continue
        why = why or ("a plan or an estimate" if _planned(h) else "")
        if why:
            other[c] = y, why
        else:
            out[c] = y
    if any(len(cs) > 1 for cs in dated.values()):              # twelve months or two half years of one year hold no annual figure
        for y, cs in dated.items():
            for c in cs:
                out.pop(c, None)
                other[c] = y, "a part of a year"
    if not out and not other:
        back = {c: m for c, h in heads.items() if (m := _BACK.fullmatch(h.text.strip()))}
        if len(back) >= 2 and len({m[1] for m in back.values()}) == 1 and len({m[2] for m in back.values()}) == len(back):
            out = {c: max(rep.fin.years) - int(m[2] or 0) for c, m in back.items()}
    twice = [y for y in out.values() if list(out.values()).count(y) > 1]
    return {c: y for c, y in out.items() if y not in twice}, {**other, **{c: (y, "a year that stands there twice") for c, y in out.items() if y in twice}}


def left_columns(b, sh: str, heads: dict, rows, ycol: dict, other: dict, rep: Report) -> list:
    """The question about columns over lines of the report that hold none of its years, where no other column holds the year."""
    name, other = rep.name, {c: x for c, x in other.items() if x[0] not in ycol.values()}
    if not any(y in rep.fin.years for y, _ in other.values()) or not any(rep.find(b.row_name(sh, r, min(other))[0]) for r in rows):
        return []
    why = " and ".join(dict.fromkeys(w for _, w in other.values()))
    return [f"{sh}, {', '.join(heads[c].text for c in list(other)[:4])}{' and more' if len(other) > 4 else ''}: {why}, so nothing of {name} was set against {'it' if len(other) == 1 else 'them'}. Which figures belong there?"]


def own(t: F.Template, rep: Report) -> tuple:
    """(their lines, the years of their columns, the cells that hold a figure already, questions about columns of another period)."""
    b, lines, years, held, asked = t.b, {}, set(), [], []
    for sh in b.sheets:
        tables, open_ = year_tables(b, sh, rep)
        asked += open_
        for _, heads, down in tables:
            ycol, other = _years(heads, rep)
            years |= set(ycol.values())
            asked += left_columns(b, sh, heads, down, ycol, other, rep)
            for r in down:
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
    return list(lines.values()), years, held, list(dict.fromkeys(asked))


def unit_of(text: str) -> tuple:
    """(currency, scale or None) that words state."""
    cur, scale = W.money_unit(text) or ("", 1.0)
    said = SC.detect_units(text)[0]                            # "ألف جنيه" says a thousand too
    scale = max(scale, said)
    return cur or SN._currency(text), scale if cur or scale > 1 else None


def stated(t: F.Template, items: list) -> list:
    """The (currency, scale) that their file states for each of the items [(label, a unit, its sheet)]: in the brackets of the label, in a unit cell or a
    heading, on the sheet, else what it states first anywhere; None when it states none."""
    out = []
    for label, text, sh in items:
        own = [m for m in _IN_BRACKETS.findall(str(label)) if W.unit(m) == "money"]
        out.append(next((u for w in (*own, text, t.b._notes[sh]) if (u := unit_of(w))[1]), None))
    first = next((u for u in out if u), None)
    return [u or first for u in out]


def called(cur: str, scale: float) -> str:
    return f"{cur} {({1e3: 'thousand', 1e6: 'million', 1e9: 'billion'}).get(scale, '' if scale == 1 else f'{scale:,.10g}')}".strip() or "single units"


def other_money(t: F.Template, units: list, r: Report) -> str:
    """The question when a report is in another currency than all that the file states."""
    curs = {u[0] for u in units if u and u[0]}
    if not r.fin.currency or not curs or r.fin.currency.upper() in curs or any(not u or not u[0] for u in units):
        return ""
    return f"Nothing was written: {r.name} is in {r.fin.currency} and {Path(t.path).name} in {' and '.join(sorted(curs))}. At which rate should it be turned over?"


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
    fins = [fins] if isinstance(fins, SN.Financials) else list(fins)
    reports = sorted((Report(f) for f in fins if f.years), key=lambda r: -max(r.fin.years))
    if not reports:
        raise ValueError("No statement with years was read, so there is nothing to spread" + (SN._why_no_years(fins[0]) if fins else "."))
    t = F.Template(into)
    lines, years, held, columns = own(t, reports[0])
    if not lines:
        raise ValueError(f"{Path(into).name} has no empty cells between line items and years to fill" + (f"; {len(held)} already hold a figure." if held else ".") + "".join(f" {x}" for x in columns))
    sheet = lambda ln: next(iter(ln.cells.values()))[0]
    for ln, u in zip(lines, stated(t, [(ln.label, ln.unit, sheet(ln)) for ln in lines])):
        ln.money = u
    said = next((ln.money for ln in lines if ln.money), None)
    ask = next((q for r in reports if (q := other_money(t, [ln.money for ln in lines], r))), "")
    curs = {r.fin.currency.upper(): r for r in reports if r.fin.currency}
    if not ask and len(curs) > 1:
        ask = "Nothing was written: " + " and ".join(f"{r.name} is in {c}" for c, r in curs.items()) + ". In which currency should the figures stand, and at which rate?"
    if ask:
        return {"xlsx": "", "made": [], "ask": {}, "totals": [], "left_out": [], "twice": [], "notes": [ask]}
    notes = columns + [f"{r.name} covers a part of a year ({r.part}), and its figures stand under {', '.join(str(y) for y in sorted(years & set(r.fin.years)))}. Is that meant?" for r in reports if r.part and years & set(r.fin.years)]
    foreign = [ln for ln in lines if ln.money and ln.money[0] and any(c != ln.money[0] for c in curs)]
    if foreign:
        lines = [ln for ln in lines if ln not in foreign]
        notes.append(f"{_list(sheet(ln) for ln in foreign)} is in {_list(ln.money[0] for ln in foreign)} and the report in {next(iter(curs))}, so nothing was filled there. At which rate should it be turned over?")
    if not said:
        notes.append(f"{Path(into).name} names no unit; the figures stand in {reports[0].fin.currency} {reports[0].fin.unit_words or 'units'}, as printed.".replace("in  ", "in "))
    unknown = _match(lines, reports, map or {})
    if unknown:
        notes.append("Not found, so not used: " + "; ".join(unknown) + ". Is it written otherwise?")

    book = _Sheets(reports, {ln.money[1] if ln.money else reports[0].scale for ln in lines}, years)
    unit = {k: ln.money[1] if ln.money else reports[0].scale for ln in lines for k in ln.cells.values()}
    _prove(t, lines, reports, book, unit)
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
    otherwise, told = _otherwise(reports, [(ln, y, k, put[k][1]) for ln in lines for y, k in ln.cells.items() if k in put]
                                 + [(ln, y, k, ps) for ln in lines if ln.total for _, y, k, ps in checks if ln.cells.get(y) == k], book, unit)
    res = _write(t, into, out, put, sources, checks, book, unit, otherwise)
    notes = res.pop("notes") + told + notes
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
        ln.near = [x.name for r in reports for x in r.find(ln.label)] if not ln.made_of and any(r.find(ln.label) for r in reports) else [] if ln.made_of else list(dict.fromkeys(x.name for r in reports for x in r.near(ln.label)))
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


def _prove(t: F.Template, lines: list, reports: list, book: _Sheets, unit: dict) -> None:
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
                held[k], whose[k] = book.value([(r, x, _sign(t, k, x, totals)) for x in xs], y, unit[k]), ln
    proved = set()
    for ln in lines:
        for y, k in ln.cells.items() if ln.total and ln.made_of else ():
            r, xs = _of_year(reports, ln.made_of, y)
            got = leaves(t.b, k, held) if r is not None else None
            if not got:
                continue
            printed, here = book.value([(r, x, 1) for x in xs], y, unit[k]), sum(s * v for s, _, v in got)
            room = max(1.0, len(got) / 2) * r.step * book.factor(r, unit[k])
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


def _twins(r: Report, o: Report) -> list:
    """[(a line of r, the line of o)] with the same words in the same statement, each printed once in both."""
    by: dict = {}
    for k, rep in enumerate((r, o)):
        for x in rep.lines:
            by.setdefault((x.line.kind, same_name(x.name)), ([], []))[k].append(x)
    return [(a[0], z[0]) for a, z in by.values() if len(a) == len(z) == 1]


def _otherwise(reports: list, used: list, book: _Sheets, unit: dict) -> tuple:
    """(the figures of their lines that an older report prints otherwise for the same year, the sentences about them). used: [(their line, year, cell,
    [(report, printed line, sign)])]. Reports of two companies agree in hardly any figure: that is asked, and nothing is called restated."""
    found, odd, same = [], {}, {}
    for ln, y, k, ps in used:
        r, whole = ps[0][0], any(x.key in ("eps", "shares") for _, x, _ in ps)
        for o in reports[reports.index(r) + 1:]:
            if r.part or o.part:
                continue
            theirs = []
            for _, x, s in ps:
                names = [x.name] if len(ps) > 1 or o.find(x.name) else ln.made_of
                zs = {id(z): z for n in names for z in o.find(n) if y in z.line.values and z.line.kind == x.line.kind}
                if len({z.line.values[y] for z in zs.values()}) == 1:
                    z = next(iter(zs.values()))
                    theirs.append((o, z, -s if z.cost != x.cost and z.line.values[y] * x.line.values[y] < 0 else s))
            if len(theirs) < len(ps):
                continue
            now, before = book.value(ps, y, unit[k]), book.value(theirs, y, unit[k])
            room = sum(rep.step * (1.0 if whole else book.factor(rep, unit[k])) for rep in (r, o)) / 2 * len(ps)
            if SN.same_print(now, before, room, False):
                continue
            place = lambda qs: f"{qs[0][0].name}, page {qs[0][1].line.page}"
            if (r, o) not in same:
                both = [(x.line.values[q] * r.scale, z.line.values[q] * o.scale) for x, z in _twins(r, o) for q in x.line.values if z.line.values.get(q) and x.line.values[q] and x.key not in ("eps", "shares")]
                same[r, o] = 3 * sum(SN.same_print(a, b, (r.step * r.scale + o.step * o.scale) / 2, False) for a, b in both) >= len(both)
            if not same[r, o]:
                odd.setdefault((r, o), f"{ln.label} {y}: {before:,.10g} in {place(theirs)}, {now:,.10g} in {place(ps)}")
                continue
            if any((x["cell"], x["before"]) == (_at(k), before) for x in found):
                continue
            words = " + ".join(x.name for _, x, _ in theirs)
            found.append({"cell": _at(k), "line": ln.label, "year": y, "before": before, "now": now, "file": r.name, "page": ps[0][1].line.page, "printed": " + ".join(x.name for _, x, _ in ps),
                          "before_from": f"{place(theirs)}: {words}", "path": r.fin.path, "parts": ps if ln.total else None,
                          "said": f"{ln.label} {y}: {before:,.10g} in {place(theirs)}, {now:,.10g} in {place(ps)} ({_at(k)}{', hard to read' if any(y in x.line.unsure for _, x, _ in ps + theirs) else ''})"})
    told, n = [], len(found)
    if n:
        told.append(f"{n} figure{'s are' if n != 1 else ' is'} restated: {'; '.join(x['said'] for x in found[:12])}{f'; and {n - 12} more' if n > 12 else ''}. The newer report is used, and both stand on the sheet Changes.")
    told += [f"Hardly any figure that {r.name} and {o.name} both have agrees ({said}). Are they of the same company, and in the units that they name? Where both print a year, {r.name} was used." for (r, o), said in odd.items()]
    return found, told


def _at(k: tuple) -> str:
    return f"{k[0]}!{letters(k[2])}{k[1]}"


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

    def __init__(self, reports: list, scales: set, years: set):
        self.reports, self.scales, self.used = reports, sorted(scales), {}
        self.years = sorted({y for r in reports for y in r.fin.years} | years & {y for r in reports for y in r.fin.years})
        self.unit_at: dict = {}

    def factor(self, r: Report, scale: float) -> float:
        """What a figure of a report is multiplied by to stand in a unit of the template: 1,000 for thousands is its scale."""
        return r.scale / scale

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
            for scale in self.scales:
                if (f := self.factor(r, scale)) != 1:
                    at += 1
                    ws.cell(at, 4, "One unit of this report in " + (called(r.fin.currency, scale) if len(self.scales) > 1 else "the unit of the template"))
                    B.input_cell(ws, f"E{at}", f, "General")
                    self.unit_at[id(r), scale] = f"$E${at}"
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

    def formula(self, parts: list, y: int, scale: float) -> str:
        """='As printed'!F12-'As printed'!F13, brought into the unit of the template."""
        sh = B._q(self.ws.title)
        out = "".join(("-" if s < 0 else "+" if k else "") + f"{sh}!{self.column(y)}{x.at}" for k, (_, x, s) in enumerate(parts))
        f = self.unit_at.get((id(parts[0][0]), scale))
        whole = any(x.key in ("eps", "shares") for _, x, _ in parts)
        return f"={out}" if f is None or whole else f"=({out})*{sh}!{f}" if len(parts) > 1 else f"={out}*{sh}!{f}"

    def value(self, parts: list, y: int, scale: float) -> float:
        f = 1.0 if any(x.key in ("eps", "shares") for _, x, _ in parts) else self.factor(parts[0][0], scale)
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


OTHERWISE = ", what it prints otherwise than the reports above"     # ends the heading of the figures that an update adds


@dataclass
class Row:
    """A line on a sheet As printed of theirs: its report, the unit that its figures stand in, and whether an update added it."""
    line: str
    goes: str
    money: tuple
    head: int                                                  # the row that names the report
    late: bool


def print_sheets(b) -> dict:
    """{sheet: {row: Row}} of the sheets As printed that spread() wrote into a workbook, known by their headings."""
    out = {}
    text = lambda sh, r, c: str(x.v) if (x := b.cells.get((sh, r, c))) is not None and isinstance(x.v, str) else ""
    for sh in b.sheets:
        if [text(sh, 3, c) for c in (1, 2, 3, 4)] != ["Statement", "Source file", "Page", "Line as printed"]:
            continue
        rows, head, last = {}, None, max(b.by_sheet[sh][3])
        for r in sorted(r for r in b.by_sheet[sh] if r > 3):
            if text(sh, r, 1) and not text(sh, r, 2):
                late = text(sh, r, 1).endswith(OTHERWISE)
                head = r, unit_of(text(sh, r, 1).removesuffix(OTHERWISE).rpartition(", ")[2]), late
            elif text(sh, r, 1) and head:
                rows[r] = Row(text(sh, r, 4), text(sh, r, last), (head[1][0], head[1][1] or 1.0), head[0], head[2])
        out[sh] = rows
    return out


def replaced(b, sh: str, rows: dict) -> set:
    """The (row, column) of the figures there that a newer report prints otherwise or again: their cells read another row, or an update added one."""
    out, by = set(), {}
    for r, w in rows.items():
        for c, x in b.by_sheet[sh][r].items():
            if x.typed:
                by.setdefault((c, b.cells[sh, r, 1].v, same_name(w.line)), []).append(r)
                if w.goes:
                    by.setdefault((c, "", w.goes), []).append(r)
    for (c, kind, _), rs in by.items():
        read = [r for r in rs if b.is_read((sh, r, c))]
        now = read or [r for r in rs if rows[r].late][-1:] or rs[:1]
        out |= {(r, c) for r in rs if r not in now and (kind or read)}
    return out


class Restated:
    """The restated figures of a report on the sheets As printed of a workbook: each gets a row under those of the older reports, with its own file and
    page, and the formulas that read the old figure read the new one. put: {cell: value}; like: the cell whose look it takes; now: {old cell: new one}."""

    def __init__(self, t: F.Template, rep: Report, found: list, sheets: dict):
        """found: [(cell, year, the printed lines, whether their figure stands with the other sign)]"""
        self.t, self.rep, self.put, self.like, self.now, self.links, self.unread = t, rep, {}, {}, {}, [], []
        self.told, self.tokens = [], {}                        # tokens: {old cell: the new figure in the unit and with the sign of the old one}
        for sh in dict.fromkeys(k[0] for k, *_ in found):
            self.tokens.update(self._sheet(sh, [x for x in found if x[0][0] == sh], sheets[sh]))
        self._follow(self.tokens)

    def _set(self, k: tuple, v, look: tuple) -> None:
        self.put[k] = v
        self.like[k] = f"{letters(look[1])}{look[0]}"

    def _sheet(self, sh: str, found: list, rows: dict) -> dict:
        b, rep, q = self.t.b, self.rep, B._q(sh)
        at, last = max(b.by_sheet[sh]) + 2, max(b.by_sheet[sh][3])
        head = rows[found[0][0][1]].head
        for c in range(1, last + 1):
            self.like[sh, at, c] = f"{letters(c)}{head}"
        self.put[sh, at, 1] = as_words(f"{rep.name}, {rep.fin.currency} {rep.fin.unit_words or 'units'}{OTHERWISE}".replace(",  ", ", "))
        scales = dict.fromkeys(rows[k[1]].money[1] for k, _, xs, _ in found if not any(x.key in ("eps", "shares") for x in xs))
        turn = {}
        for scale in scales:
            if scale != rep.scale:
                at += 1
                self.put[sh, at, 4] = f"One unit of this report in {called(rep.fin.currency, scale)}"
                self.put[sh, at, 5] = rep.scale / scale
                turn[scale] = f"{q}!$E${at}"
        mine, goes, tokens, first = {}, {}, {}, at + 1
        for k, y, xs, turned_ in found:
            old, refs = rows[k[1]], []
            for x in xs:
                if id(x) not in mine:
                    at += 1
                    mine[id(x)] = at
                    for c, v in enumerate((KIND[x.line.kind].capitalize(), rep.name, f"page {x.line.page}", x.name), 1):
                        self._set((sh, at, c), as_words(v), (k[1], c))
                    self.links.append((sh, at, 2))
                r = mine[id(x)]
                self._set((sh, r, k[2]), x.line.values[y], k[1:])
                goes.setdefault(r, {}).update(dict.fromkeys(g for g in old.goes.split(", ") if g))
                self._set((sh, r, last), ", ".join(goes[r]), (k[1], last))
                refs.append(f"{q}!{letters(k[2])}{r}")
            self.now[k] = (sh, mine[id(xs[0])], k[2])
            f = "" if any(x.key in ("eps", "shares") for x in xs) else turn.get(old.money[1], "")
            token = refs[0] if len(refs) == 1 else f"({'+'.join(refs)})"
            token = f"{token}*{f}" if f else token
            tokens[k] = f"(-{token})" if turned_ else f"({token})" if f else token
        self.told.append(f"{sh} keeps the figures of the older reports; those of {rep.name} stand below them from row {first} on, and the formulas read them.")
        return tokens

    def _follow(self, tokens: dict) -> None:
        """The formulas that name an old figure by its cell. The lists of earlier updates go on saying what those brought."""
        from openpyxl.formula.tokenizer import Token, Tokenizer
        b = self.t.b
        lists = {sh for sh in b.sheets if (x := b.cells.get((sh, 4, 6))) is not None and x.v == "Cell" and (y := b.cells.get((sh, 4, 4))) is not None and y.v in ("Now", "Printed")}
        for x in {y.key: y for k in tokens for y in b.readers(k) if y.sheet not in lists}.values():
            wants, out = {k for k in tokens if any(n[1] == k[0] and n[2] <= k[1] <= n[4] and n[3] <= k[2] <= n[5] for n in x.refs)}, []
            for p in Tokenizer(x.f).items:
                at = key_of(p.value, b.sheets) if p.type == Token.OPERAND and p.subtype == Token.RANGE else None
                k = (at[0] or x.sheet, *F.coordinate_to_tuple(at[1])) if at else None
                out.append(tokens[k] if k in tokens else p.value)
                wants.discard(k)
            if wants or not isinstance(b.wb[x.sheet]._cells[x.r, x.c].value, str):
                self.unread.append(x.where)
                continue
            self.put[x.key] = F.Formula("=" + "".join(out))
            if x.c == 4 and (h := b.cells.get((x.sheet, 3, 8))) is not None and h.v == "Printed in" and (x.sheet, x.r, 8) in b.cells:       # Against the print
                k = next(k for k in tokens if any(n[1:4] == k for n in x.refs))
                page = self.put[(self.now[k][0], self.now[k][1], 3)]
                self.put[x.sheet, x.r, 8] = as_words(f"{self.rep.name}, {page}")

    def write(self, wb, folder: Path) -> None:
        """Into a workbook that openpyxl holds."""
        for k in dict.fromkeys([*self.like, *self.put]):
            ws, v = wb[k[0]], self.put.get(k)
            c = ws.cell(k[1], k[2])
            if k in self.like:
                c._style = ws[self.like[k]]._style
            if isinstance(v, F.Formula):
                c.value = str(v)
            elif isinstance(v, str):
                words_in(ws, k[1], k[2], v)
            elif v is not None:
                c.value = int(v) if float(v).is_integer() else v
        if os.path.exists(self.rep.fin.path):
            for sh, r, c in self.links:
                x = wb[sh].cell(r, c)
                x.hyperlink, x.font = _relative(self.rep.fin.path, folder), B.LINK_FONT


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


def _write(t: F.Template, into, out, put: dict, sources: dict, checks: list, book: _Sheets, unit: dict, otherwise: list) -> dict:
    """Writes the workbook, looks at what it works out to, and sets the totals beside the print."""
    from engines.sheets.qa import values_or_why
    out, clean, notes, second = Path(out), rebuilds(into), [], ""
    if clean:
        wb = load_workbook(into, keep_vba=str(into).lower().endswith("m"))
        wb.template = "template" in F.KINDS.get(out.suffix.lower(), "")
        ws, home = wb.create_sheet(free(wb.sheetnames, PRINTED)), out
    else:
        got = F.write(into, {f"{k[0]}!{letters(k[2])}{k[1]}": book.value(ps, y, unit[k]) for k, (y, ps) in put.items()}, out,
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
            c.value = book.formula(ps, y, unit[k])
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
        room = max(1.0, len({p for _, x, _ in ps for p in x.parts() if not p.line.total}) / 2) * r.step * book.factor(r, unit[k])
        theirs, printed = now[k[0]].cell(k[1], k[2]).value if now is not None else None, book.value(ps, y, unit[k])
        if isinstance(theirs, (int, float)) and abs(theirs + printed) <= room < abs(theirs - printed):
            ps, printed = [(r_, x, -s) for r_, x, s in ps], -printed          # shown without brackets in one of the two
        where = f"{r.name}, page {ps[0][1].line.page}"
        rows.append((label, y, f"={B._q(k[0])}!{letters(k[2])}{k[1]}" if clean else theirs, book.formula(ps, y, unit[k]), round(room, 9), where))
        if isinstance(theirs, (int, float)):
            totals.append({"line": label, "year": y, "theirs": theirs, "printed": printed, "difference": round(theirs - printed, 9), "ok": abs(theirs - printed) <= room, "where": where})
    if rows:
        ag = wb.create_sheet(free(wb.sheetnames, AGAINST))
        book.against(ag, rows)
        if ws.sheet_view.rightToLeft:
            turned(ag)
    if otherwise:
        from engines.sheets import new_report as NR
        for x in otherwise:
            if ps := x.pop("parts"):                           # their total is worked out, the printed one stands on As printed
                k = next(k for _, y, k, qs in checks if qs is ps)
                x["reads"] = book.formula(ps, x["year"], unit[k])[1:]
        ch = wb.create_sheet(free(wb.sheetnames, NR.CHANGES))
        NR._changes(ch, {"changes": otherwise, "ask": [], "fill": []}, [], book.reports[0], clean, home.parent, "", "What the newer report prints otherwise than the older one",
                    "Restated: the newer report prints another figure for the same year, and that one is used")
        if ws.sheet_view.rightToLeft:
            turned(ch)
    if rows or otherwise or not clean:
        fsio.save_office(wb, home)
    if errors:
        notes.append(f"After recalculation {len(errors)} formula{'s' * (len(errors) != 1)} of the template end{'s' * (len(errors) == 1)} in an error: {_list(errors[:8])}.")
    return {"xlsx": str(out), "beside": second, "totals": totals, "errors": errors, "notes": notes}
