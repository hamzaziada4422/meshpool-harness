"""Read scanned and picture pages of financial documents (English and Arabic) well enough to model from them.

    doc = read_pdf("report.pdf", pages=None)       # DocRead: pages read, how, what is unsure
    doc.markdown_for(page_index)                    # a table with a flags column and a line saying how it was read
    doc.statements()                                # {page key: Stmt} for the checks and for read_financials()

How a page is read (every scanned page, quality first):
  1. the page is rendered 300 dpi, long side 1600 to 2200 px, turned upright and straightened (pdfpages);
  2. local OCR (ocrtable, where installed) reads it into a table;
  3. the chat model reads the page picture (visionread) when the setting is on and the model takes pictures;
  4. the two readings are compared cell by cell; a cell both agree on is kept; where they differ, or where only the model
     read it, the footing checks (engines/sheets/statement_checks) decide, and a second look at the page in enlarged bands
     breaks a tie; whatever is still undecided is shown with both readings as "unsure". Nothing is guessed.
"""
from __future__ import annotations

import contextlib
import difflib
import hashlib
import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path

from meshpool_harness import numnorm as N
from meshpool_harness import pdfpages as PP
from meshpool_harness import visionread as VR


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


VERSION = 28
PROGRESS = {"fn": None}                 # set by a caller that wants plain-words progress lines
LABEL = threading.local()               # "2023 report: " when several reports are read side by side


def say(msg: str) -> None:
    fn = PROGRESS["fn"]
    if fn:
        try:
            fn(getattr(LABEL, "text", "") + msg)
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "scanread.say")


# ---------- statements: titles and kinds ---------------------------------------------------------------------------------
from engines.sheets import statement_checks as SC  # noqa: E402

_KIND = [
    ("cf", r"(cash flows?|statement of cash|التدفقات النقديه|التدفق النقدي)"),
    ("bs", r"(financial position|balance sheet|statement of assets|المركز المالي|الميزانيه العموميه|الميزانيه)"),
    ("pl", r"(profit or loss|profit and loss|income statement|statement of (comprehensive )?income|statement of operations|"
           r"results of operations|earnings|قائمه الدخل|الربح او الخساره|الارباح والخسائر|الدخل الشامل|قائمه الربح)"),
    ("eq", r"(changes in (share ?holders'? )?equity|التغيرات في حقوق)"),
    ("notes", r"(notes to the|notes? to (the )?(consolidated )?(financial )?statements|ايضاحات حول|الايضاحات|إيضاحات)"),
]
_KIND_C = [(k, re.compile(p)) for k, p in _KIND]


# 0.0.34 (Edita FY2025, pages 45-46): a note page whose strip carries only the note's own heading ("7. Property, plant
# and equipment") is a note: without this it was "other" and the fixed-asset table by class never reached the model
_NUMBERED_NOTE = re.compile(r"^\s*\(?\d{1,2}(\.\d{1,2}){0,2}\)?\.?\s+[^\W\d_]{3,}")
_NOT_A_NOTE = re.compile(r"(?i)^\s*\d{1,2}\.?\s+(jan(uary)?|feb(ruary)?|mar(ch)?|apr(il)?|may|june?|july?|aug(ust)?|"
                         r"sep(t|tember)?|oct(ober)?|nov(ember)?|dec(ember)?|months?|weeks?|days?|years?|page|of)\b")


def kind_of_title(title: str) -> str:
    f = SC.fold(title)
    for k, rx in _KIND_C:
        if rx.search(f):
            return k
    if _NUMBERED_NOTE.match(title or "") and not _NOT_A_NOTE.match(title or ""):
        return "notes"
    return ""


def is_note_page(p) -> bool:
    """A page of notes: read as one, or read before 0.0.34 as "other" with a numbered note heading for its title."""
    k = getattr(p, "kind", "")
    return k == "notes" or (k in ("other", "") and kind_of_title(getattr(p, "title", "") or "") == "notes")


def kind_of_text(text: str) -> str:
    """The kind of a statement page from its text layer: by its title, else (a title that is a picture, or missing from
    the layer) by the lines in it: the label before the first number of each line."""
    k = kind_of_title((text or "")[:600])
    if k in ("pl", "bs", "cf"):
        return k
    rows = []
    for ln in (text or "").splitlines():
        m = re.search(r"[\d٠-٩]", ln)
        lab = (ln[:m.start()] if m else ln).strip()
        if lab and m:
            rows.append({"label": lab})
    if len(rows) < 5 or len({SC.role_of(r["label"]) for r in rows} - {""}) < 3:
        return k                                       # a page of notes mentions a line or two; a statement has many
    return kind_of_rows(rows)


_TITLE_LINE = re.compile(r"(?i)^\s*((consolidated|separate|standalone|condensed|interim|group|company)\s+){0,3}"
                         r"(statements?\s+of\b|balance\s+sheets?\b|income\s+statements?\b)")


def statement_titles(text: str) -> list:
    """The statements a page's text layer names as titles (pl, bs, cf), in order. A title is a short line in capitals or
    one that opens with "(consolidated) statement of" / "balance sheet"; a sentence in a note that mentions a statement
    is not one."""
    out: list = []
    for ln in (text or "").splitlines():
        t = ln.strip()
        if not t or len(t) > 90:
            continue
        letters = [c for c in t if c.isalpha()]
        caps = bool(letters) and sum(c.isupper() for c in letters) / len(letters) > 0.8
        if not (caps or _TITLE_LINE.search(t)):
            continue
        k = kind_of_title(t)
        if k in ("pl", "bs", "cf") and k not in out:
            out.append(k)
    return out


_FOLIO = re.compile(r"(?<![\d/.,])(\d{2,3})(?![\d/.,%])")          # printed page numbers 10-999


def is_spread(info) -> bool:
    """Two printed pages side by side on one landscape PDF page (an annual report laid out in spreads, Oriental
    Weavers 2023: the balance sheet on the left, the income statement on the right): the text layer names two
    statements, or its footer carries two consecutive printed page numbers ("67 . Annual Report ... . 68")."""
    w, h = float(getattr(info, "width", 0) or 0), float(getattr(info, "height", 0) or 0)
    if not w or not h or w < 1.25 * h:
        return False
    text = str(getattr(info, "text", "") or "")
    if len(statement_titles(text)) >= 2:
        return True
    nums = [int(x) for x in _FOLIO.findall(text[-240:])]
    return any(a + 1 in nums[k + 1:] for k, a in enumerate(nums) if a > 0)


def kind_of_rows(rows: list) -> str:
    roles = {SC.role_of(r["label"]) for r in rows}
    if {"total_assets", "total_liab_equity", "total_equity"} & roles:
        return "bs"
    if {"cfo", "cfi", "cff", "net_change_cash", "cash_end"} & roles:
        return "cf"
    if {"revenue", "gross_profit", "operating_income", "net_income", "pretax_income"} & roles:
        return "pl"
    return "other"


# ---------- the data -------------------------------------------------------------------------------------------------------

def _norm(s) -> str:
    """The key two readings of a cell are compared by: the number itself (23100 and 23,100 are one reading), else the
    normalised text."""
    if s in (None, ""):
        return ""
    p = N.parse(s)
    return f"#{p.value}" if p is not None else N.normal(s)


@dataclass
class Cell:
    reads: dict = field(default_factory=dict)       # source -> printed string ("vision", "vision2", "local")
    pick: str = ""                                  # the printed string kept ("" for a blank cell)
    status: str = "blank"                           # agree | check | single | unsure | blank
    why: str = ""
    marked_col: bool = False                        # the column prints thousands marks (set by _grouping); bare readings of 4+ digits are suspect
    disputed: bool = False                          # ... and some look lost them: nothing here is settled without two kinds of look agreeing

    def alts(self) -> list:
        seen, out = set(), []
        for s in self.reads.values():
            if s and _norm(s) not in seen:
                seen.add(_norm(s))
                out.append(s)
        return out

    def live_alts(self) -> list:
        """The distinct readings that count (see _live_reads); all of them when none does."""
        seen, out = set(), []
        for s in _live_reads(self).values():
            if _norm(s) not in seen:
                seen.add(_norm(s))
                out.append(s)
        return out or self.alts()


@dataclass
class RowData:
    label: str
    cells: list
    note: str = ""
    doubt: bool = False

    @property
    def is_head(self) -> bool:
        return all(not c.reads for c in self.cells)


@dataclass
class PageData:
    index: int                              # 0-based page index
    kind: str = ""                          # pl | bs | cf | eq | notes | other
    title: str = ""
    units: str = ""
    columns: list = field(default_factory=list)
    rows: list = field(default_factory=list)
    text: str = ""                          # non-table text
    method: str = ""                        # "vision", "ocr", "ocr+vision"
    how: list = field(default_factory=list)  # plain words
    findings: list = field(default_factory=list)
    reasons: str = ""                       # why this page was read as a picture
    error: str = ""
    how_looks: list = field(default_factory=list)
    part: str = ""                          # "left" / "right": one half of a two-page spread

    @property
    def key(self) -> str:
        return f"p{self.index + 1}" + ("R" if self.part == "right" else "")

    def unsure_cells(self):
        for i, r in enumerate(self.rows):
            for c, cell in enumerate(r.cells):
                if cell.status == "unsure":
                    yield i, c, cell


def _vals_cell(cell: Cell):
    return cell.pick if cell.pick else None


def stmt_of(page: PageData):
    rows = [SC.Row(r.label, [_vals_cell(c) for c in r.cells]) for r in page.rows]
    return SC.Stmt(page.key, page.kind if page.kind in ("pl", "bs", "cf") else "other", page.columns, rows, page.units)


# ---------- reading to rows -----------------------------------------------------------------------------------------------

_NOTE_REF = re.compile(r"^\s*\((\d{1,2})\)\s+(\(?\s*[\d٠-٩][\d٠-٩ ,.،٬]*\)?)\s*$")


def _strip_note(v):
    """(the figure, the note number) from a reading that carried the note column into it ("(16) 252 358 760" is note
    16 and 252,358,760); (v, "") when it did not."""
    m = _NOTE_REF.match(v or "") if isinstance(v, str) else None
    if m and N.parse(m.group(2)) is not None:
        return m.group(2), m.group(1)
    return v, ""


def rows_of_vision(d: dict) -> tuple[list, list]:
    cols = [str(c) if c is not None else "" for c in (d.get("columns") or [])]
    rows = []
    for r in d.get("rows") or []:
        if not isinstance(r, dict):
            continue
        vals = r.get("values")
        if vals is None:
            vals = []
        if not isinstance(vals, list):
            vals = [vals]
        vals = [None if v in (None, "", "null") else str(v) for v in vals]
        note = str(r.get("note") or "")
        for k, v in enumerate(vals):            # "(16) 252 358 760": the note column read into the figure (a half page)
            v2, ref = _strip_note(v)
            if ref:
                vals[k], note = v2, note or ref
        rows.append({"label": str(r.get("label") or "").strip(), "raw": vals, "note": note,
                     "doubt": bool(r.get("doubt"))})
    ncol = max([len(cols)] + [len(r["raw"]) for r in rows]) if rows else len(cols)
    for r in rows:
        r["raw"] = (r["raw"] + [None] * ncol)[:ncol]
    while len(cols) < ncol:
        cols.append("")
    return cols, rows


def _label_sim(a: str, b: str) -> float:
    fa, fb = SC.fold(a), SC.fold(b)
    if not fa or not fb:
        return 0.0
    return difflib.SequenceMatcher(None, fa, fb).ratio()


def _row_sim(a: dict, b: dict) -> float:
    ca = [(_norm(x)) for x in a["raw"]]
    cb = [(_norm(x)) for x in b["raw"]]
    both = [(x, y) for x, y in zip(ca, cb) if x and y]
    num = (sum(1 for x, y in both if x == y) / len(both)) if both else 0.0
    if both and any(ca) and any(cb):
        return 0.5 * _label_sim(a["label"], b["label"]) + 0.5 * num
    return _label_sim(a["label"], b["label"]) if not (any(ca) or any(cb)) else 0.0


def align(a: list, b: list, floor: float = 0.4) -> list[tuple[int, int]]:
    """Pairs (i, j) of rows that are the same line in two readings of a page, in order."""
    n, m = len(a), len(b)
    sim = [[_row_sim(a[i], b[j]) for j in range(m)] for i in range(n)]
    best = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            s = sim[i][j]
            best[i][j] = max(best[i + 1][j], best[i][j + 1], (s + best[i + 1][j + 1]) if s >= floor else 0.0)
    out, i, j = [], 0, 0
    while i < n and j < m:
        s = sim[i][j]
        if s >= floor and abs(best[i][j] - (s + best[i + 1][j + 1])) < 1e-9:
            out.append((i, j))
            i, j = i + 1, j + 1
        elif best[i + 1][j] >= best[i][j + 1]:
            i += 1
        else:
            j += 1
    return out


def build_page(index: int, vis: dict | None, loc: dict | None, vis2: dict | None = None) -> PageData:
    """One PageData from the readings. The first reading present is the base (the model's, else the local one); the
    others are added to the cells of the rows they line up with."""
    pg = PageData(index=index)
    srcs = [("vision", vis), ("local", loc), ("vision2", vis2)]
    srcs = [(n, d) for n, d in srcs if d]
    if not srcs:
        pg.error = "nothing was read"
        return pg
    base_name, base = srcs[0]
    pg.title = str(base.get("title") or "")
    pg.units = str(base.get("units") or "")
    cols, rows = rows_of_vision(base) if "rows" in base else ([], [])
    pg.columns = cols
    pg.text = str(base.get("text") or "")
    for r in rows:
        pg.rows.append(RowData(r["label"], [Cell({base_name: v} if v else {}) for v in r["raw"]], r["note"], r["doubt"]))
    others = [(n, rows_of_vision(d)) for n, d in srcs[1:]]
    for name, (ocols, orows) in others:
        for i, j in align(rows, orows):
            for c in range(len(pg.columns)):
                if c < len(orows[j]["raw"]) and orows[j]["raw"][c]:
                    if len(ocols) == len(pg.columns) or True:
                        pg.rows[i].cells[c].reads[name] = orows[j]["raw"][c]
    pg.kind = kind_of_title(pg.title) or kind_of_rows([{"label": r.label} for r in pg.rows])
    return pg


# ---------- resolving ------------------------------------------------------------------------------------------------------

_FAMILY = {"vision": "page", "vision3": "page", "vision2": "bands", "vision4": "fine", "vision5": "mid", "vision6": "big", "local": "local"}   # looks that share a picture size slip the same way


def _close_reading(a: str, b: str) -> bool:
    """Two readings that could be the same printed number slipped in a digit or two (about the same number of digits); a stray
    note number or a dropped column is not a competitor."""
    da, db = re.sub(r"\D", "", N.digits(a or "")), re.sub(r"\D", "", N.digits(b or ""))
    return bool(da) and bool(db) and abs(len(da) - len(db)) <= 1


_MARKED = re.compile(r"\d{1,3}(?:,\d{3})+")


def _grouping(s: str) -> str:
    """"marked" when a number of four or more digits is printed with its thousands marks in the usual places (185,400),
    "bare" when it has none (185400 or 1854,00), "" for short numbers, decimals and anything else."""
    t = re.sub(r"[()\s\-+−‎‏]", "", N.digits(str(s or "")))
    if not t or re.search(r"[.%]", t) or not re.fullmatch(r"[\d,]+", t):
        return ""
    if len(re.sub(r"\D", "", t)) < 4:
        return ""
    return "marked" if _MARKED.fullmatch(t) else "bare"


def _live_reads(cell: Cell) -> dict:
    """The readings that count in a vote. In a column that prints thousands marks, a reading that lost them is dropped
    unless a reading that kept them gives the same number: the models drop the small mark and then invent or lose a digit
    (618,500 came back as 6185000), and they do it the same way in every whole-page look."""
    reads = {k: v for k, v in cell.reads.items() if v}
    if not cell.marked_col:
        return reads
    kept = {_norm(v) for v in reads.values() if _grouping(v) == "marked"}
    return {k: v for k, v in reads.items() if _grouping(v) != "bare" or _norm(v) in kept}


def _grouping_pass(pages: list) -> None:
    """Per column: when at least two kinds of look (or one look and the local reader) give the column with its thousands
    marks (most of their numbers of 4+ digits are marked), the column prints marks. Any reading of 4+ digits without them
    is then suspect, and the whole column is "disputed" if such a reading exists: its cells are settled only by readings
    that kept the marks, from two kinds of look, otherwise they are unsure."""
    for p in pages:
        ncol = max((len(r.cells) for r in p.rows), default=0)
        for c in range(ncol):
            per: dict = {}
            for r in p.rows:
                if c < len(r.cells):
                    for src, v in r.cells[c].reads.items():
                        g = _grouping(v) if v and src != "arith" else ""
                        if g:
                            per.setdefault(src, [0, 0])[0 if g == "marked" else 1] += 1
            marked_src = [s for s, (m, b) in per.items() if m + b >= 3 and m >= 0.6 * (m + b)]
            style = len({_FAMILY.get(s, s) for s in marked_src}) >= 2
            bare = style and any(b for (_, b) in per.values())
            for r in p.rows:
                if c < len(r.cells):
                    r.cells[c].marked_col, r.cells[c].disputed = style, bare


def _set_status(cell: Cell) -> None:
    """From the readings alone: blank, single (one reading), agree (two or more readings give one number, or two of
    three do), or conflict."""
    alts = cell.alts()
    if not alts:
        cell.status, cell.pick, cell.why = "blank", "", ""
        return
    groups: dict[str, list] = {}
    live = _live_reads(cell)
    for src, s in live.items():
        groups.setdefault(_norm(s), []).append((src, s))
    order = ["vision", "local", "vision2", "vision3", "vision4", "vision5", "vision6", "arith"]
    cell.why = ""
    if not groups:                                    # every reading lost the column's thousands marks
        cell.pick = next(iter(cell.alts()))
        cell.status, cell.why = "unsure", "the readings lost the thousands marks the page prints"
        return
    _set_status_groups(cell, groups, live, order)
    if cell.disputed and cell.status in ("single", "conflict"):
        cell.status, cell.why = "unsure", "the readings disagree on the thousands marks and only one kind of look kept them"


def _set_status_groups(cell: Cell, groups: dict, live: dict, order: list) -> None:
    cell.alts()
    if len(groups) == 1:
        srcs = next(iter(groups.values()))
        cell.pick = sorted(srcs, key=lambda x: order.index(x[0]) if x[0] in order else 9)[0][1]
        cell.status = "agree" if len(srcs) >= 2 else "single"
        return
    ranked = sorted(groups.values(), key=lambda g: -len(g))
    close = sum(len(g) for g in ranked if _close_reading(g[0][1], ranked[0][0][1]))
    if len(ranked[0]) >= 2 and len(ranked[0]) > len(ranked[1]) and len({_FAMILY.get(x[0], x[0]) for x in ranked[0]}) >= 2:
        cell.pick = sorted(ranked[0], key=lambda x: order.index(x[0]) if x[0] in order else 9)[0][1]
        rival = max((len(g) for g in ranked[1:] if _close_reading(g[0][1], ranked[0][0][1])), default=0)
        if len(ranked[0]) * 2 <= close or (rival >= 2 and len(ranked[0]) < 2 * rival):
            cell.status, cell.why = "unsure", f"only {len(ranked[0])} of {close} close readings agree"      # a digit differs between looks (a 3 to 2 split is not agreement); the sums are not asked to choose
        else:
            cell.status, cell.why = "agree", f"{len(ranked[0])} of {len(live)} readings agree"
        return
    first = live.get("vision") or live.get("local") or next(iter(live.values()))
    cell.pick, cell.status = first, "conflict"


def _failing(pages: list) -> tuple[list, set]:
    stmts = {p.key: stmt_of(p) for p in pages}
    fs = SC.run_checks(stmts)
    cells = set()
    for f in fs:
        if f.level == "fail":
            cells.update(f.cells)
    return fs, cells


def _read_values(cell: Cell) -> list:
    """Each distinct number the readings of a cell give: [value, printed string, how many readings gave it]."""
    out: dict = {}
    for src, s in _live_reads(cell).items():
        if src != "arith":
            v = SC.Row("", [s]).vals[0]
            if v is not None:
                out.setdefault(round(v, 4), [v, s, 0])[2] += 1
    return list(out.values())


def _solve_foot_by_reads(pages: list) -> bool:
    """A total that does not add up, with several readings among the lines and the total: every way of choosing one reading
    per cell is weighed exactly (sums, not guesses). When exactly one choice adds up with the most readings behind it, and
    it moves at most two cells, it is taken and those cells are marked as decided by the arithmetic."""
    by_key = {p.key: p for p in pages}
    fs, _ = _failing(pages)
    changed = False
    for f in fs:
        if f.check != "foot" or f.level != "fail":
            continue
        key, i, c = f.cells[0]
        p = by_key.get(key)
        if p is None:
            continue
        kinds = [SC.row_kind(r) for r in stmt_of(p).rows]
        lines = [j for k2, j, c2 in f.cells[1:] if k2 == key and kinds[j] != "total"]
        if len(lines) < 2 or len(lines) > 14:
            continue
        cells = [(j, p.rows[j].cells[c]) for j in lines] + [(i, p.rows[i].cells[c])]
        opts = [_read_values(cell) for _, cell in cells]
        if not all(opts) or not any(len(o) > 1 for o in opts):
            continue
        tot = p.rows[i].cells[c]
        tv = SC.Row("", [tot.pick]).vals[0]
        if tv is None:
            continue
        states = {0.0: (0, 1, ())}
        for n, o in enumerate(opts):
            sign = -1 if n == len(opts) - 1 else 1
            new: dict = {}
            for g, (votes, cnt, picks) in states.items():
                for v, s, k in o:
                    ng, nv = round(g + sign * v, 4), votes + k
                    cur = new.get(ng)
                    if cur is None or nv > cur[0]:
                        new[ng] = (nv, cnt, picks + (s,))
                    elif nv == cur[0]:
                        new[ng] = (nv, cur[1] + cnt, cur[2])
            states = new
        tol = max(3.0, min(0.000002 * abs(tv), 33.0))      # a choice that adds up to within rounding, not within the loose allowance
        hits = [st for g, st in states.items() if abs(g) <= tol]
        if not hits:
            continue
        top = max(h[0] for h in hits)
        win = [h for h in hits if h[0] == top]
        if len(win) != 1 or win[0][1] != 1:
            continue
        picks = win[0][2]
        moved = [(cell, s) for (_, cell), s in zip(cells, picks) if _norm(cell.pick) != _norm(s)]
        if not moved or len(moved) > 2:
            continue
        for cell, s in moved:
            cell.pick, cell.status, cell.why = s, "check", "the other reading did not add up"
        changed = True
    return changed


def _decide_by_checks(pages: list) -> bool:
    """Readings the footing checks can settle. Where a check fails, the cells in it that have more than one reading are
    tried in every combination and the combination with the fewest failures is kept, even when the odd reading out was
    the one that was right (two readings can slip the same way; the arithmetic does not). Then any other conflict is
    tried one cell at a time. True when anything changed."""
    import itertools
    by_key = {p.key: p for p in pages}
    changed = False
    for _ in range(4):
        again = False
        if _solve_foot_by_reads(pages):
            changed = again = True
            continue
        fs, bad = _failing(pages)
        base = SC.score(fs)
        for f in fs:
            if f.level != "fail":
                continue
            cells = []
            for key, i, c in dict.fromkeys(f.cells):
                cell = by_key[key].rows[i].cells[c] if key in by_key else None
                if cell is not None and len(cell.live_alts()) > 1 and cell not in cells:
                    cells.append(cell)
            if not cells or len(cells) > 8:
                continue
            keep = [c.pick for c in cells]
            results = []
            for combo in itertools.product(*[c.live_alts() for c in cells]):
                if len(results) > 700:
                    break
                for cell, v in zip(cells, combo):
                    cell.pick = v
                results.append((SC.score(_failing(pages)[0]), combo))
            best = min(r[0] for r in results)
            winners = [r[1] for r in results if r[0] == best]
            if best < base and len(winners) == 1:
                for cell, v, k in zip(cells, winners[0], keep):
                    cell.pick = v
                    if cell.status != "check":
                        cell.status, cell.why = "check", "the other reading did not add up"
                again = True
                break
            for cell, k in zip(cells, keep):
                cell.pick = k
        if not again:
            break
        changed = True
    for _ in range(3):
        again = False
        for p in pages:
            for r in p.rows:
                for cell in r.cells:
                    if cell.status != "conflict":
                        continue
                    keep, scores = cell.pick, {}
                    for alt in cell.live_alts():
                        cell.pick = alt
                        scores[alt] = SC.score(_failing(pages)[0])
                    best = min(scores.values())
                    winners = [a for a, s2 in scores.items() if s2 == best]
                    if len(winners) == 1 and best < max(scores.values()):
                        cell.pick, cell.status, again = winners[0], "check", True
                        cell.why = "the other reading did not add up"
                    else:
                        cell.pick = keep
        changed = changed or again
        if not again:
            break
    return changed


def _printed_like(cell: Cell, value: float) -> str:
    """`value` written the way this cell was printed (digits, separators, brackets), for showing as a candidate reading."""
    ref = cell.pick or next(iter(cell.alts()), "") or ""
    n = int(round(abs(value)))
    east = any("٠" <= ch <= "٩" for ch in ref)
    sep = "٬" if "٬" in ref else ","
    t = f"{n:,}".replace(",", sep)
    if east:
        t = t.translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))
    return f"({t})" if value < 0 else t


def _verified(pages: list) -> set:
    """Cells that a total which adds up stands behind: the total and the lines it was found to be the sum of. A digit
    wrong in one of these would have broken that total, so they are not the likely slip when another check fails."""
    out = set()
    for p in pages:
        st = stmt_of(p)
        if st.kind not in ("pl", "bs", "cf"):
            continue
        for i, r in enumerate(st.rows):
            if SC.row_kind(r) != "total":
                continue
            for c in range(len(r.vals)):
                if r.vals[c] is None:
                    continue
                js = SC.foot_members(st.rows, i, c, tight=True)
                if js and len(js) >= 2:
                    out.add((p.key, i, c))
                    out.update((p.key, j, c) for j in js)
    return out


def _well_read(cell: Cell) -> bool:
    """Read three times or more and at least three quarters of the readings the same number as the one kept: a figure
    whose reading is not in question (one look of six that slipped a column does not put it in question)."""
    vals = [_norm(v) for k, v in cell.reads.items() if v and k != "arith"]
    if not vals or not cell.pick:
        return False
    same = sum(1 for v in vals if v == _norm(cell.pick))
    return same >= 3 and same >= 0.75 * len(vals)


def _tie_gap(check: str, vals: list):
    """The amount a failing tie is out by, from its cells' values in the order the check lists them."""
    if None in vals:
        return None
    if check in ("net_income", "cash_tie") and len(vals) == 2:
        return vals[0] - vals[1]
    if check == "cash_roll" and len(vals) == 3:
        return vals[0] + vals[1] - vals[2]
    if check == "balance":
        return vals[0] - sum(vals[1:])
    return None


def _as_printed(f, pages: list) -> bool:
    """A failing tie (balance, cash roll, profit or cash across statements) whose every figure is well read and that no
    single digit slip closes: the statements differ there (cash equivalents beyond the balance sheet's cash, a line
    between them), not the reading. Said on the pages; the figures are not doubted."""
    cells = [(next((x for x in pages if x.key == key), None), i, c) for key, i, c in f.cells]
    if not cells or any(p is None for p, _i, _c in cells):
        return False
    vals = [stmt_of(p).rows[i].vals[c] if c < len(stmt_of(p).rows[i].vals) else None for p, i, c in cells]
    gap = _tie_gap(f.check, vals)
    if gap is None or not all(_well_read(p.rows[i].cells[c]) for p, i, c in cells) or not _no_slip_explains(vals, gap):
        return False
    for p, _i, _c in cells:
        m_ = (f"{f.message}: every figure in it was read the same way at least three times, so the statements themselves "
              f"differ there by {abs(gap):,.0f} (not the reading)")
        if m_ not in p.findings:
            p.findings.append(m_)
    return True


def _no_slip_explains(vals: list, gap: float, east: bool = False) -> bool:
    """No one digit slip in any of vals closes gap (the difference a check found): the figures are as printed and the
    difference is in the document (a line it does not print, a definition that differs), not in the reading."""
    for v in vals:
        if v is None:
            continue
        for nv in SC.slips(v, east):
            if abs((nv - v) - gap) <= SC._tol(gap) or abs((v - nv) - gap) <= SC._tol(gap):
                return False
    return True


def _doubt(cell: Cell, why: str) -> None:
    """A cell every reading agreed on, now in doubt because a check around it fails: kept as read, flagged."""
    if cell.status in ("agree", "check", "single") and cell.reads:
        cell.status, cell.why = "unsure", why


def _arithmetic_candidates(pages: list) -> set:
    """Totals that still do not add up after every look. Where one cell, changed by a single digit slip, would make the
    total foot, that value is added as the cell's "arith" reading and the cell is marked unsure (never settled silently).
    Whatever the arithmetic says, every other line in that total that no other total confirms is marked unsure too: the
    readings of a page often share a wrong digit, so a total that fails means "one of these lines is off", not "only the
    line the digit slip points at"."""
    by_key = {p.key: p for p in pages}
    fs, _ = _failing(pages)
    ver = _verified(pages)
    printed = set()
    for f in fs:
        if f.check != "foot" or f.level != "fail":
            continue
        key, i, c = f.cells[0]
        p = by_key.get(key)
        if p is None:
            continue
        east = any("٠" <= ch <= "٩" for x in p.rows[i].cells[c].reads.values() if x for ch in x)
        sols = SC.implied_fixes(stmt_of(p).rows, i, c, east)
        if not sols and all(_well_read(p.rows[j].cells[c2]) for k2, j, c2 in f.cells if k2 == key):
            # every figure read alike three times or more and no digit slip closes the gap: the statement as printed
            # does not add up (Oriental Weavers 2023: the income statement prints no G&A line, about EGP 513m), so
            # the figures stay as read and the page says so, instead of thirty yellow cells "hard to read"
            rows_ = stmt_of(p).rows
            _ok, block = SC.foots(rows_, i, c)
            tot_ = rows_[i].vals[c] or 0
            gap = tot_ - sum(rows_[j].vals[c] or 0 for j in block)
            if abs(gap) <= max(abs(tot_), 1.0):
                msg = (f"{f.message}: every figure was read the same way at least three times and no misread digit "
                       f"explains the difference of {gap:,.0f}, so a line is missing from the printed statement (the "
                       "figures are kept as printed)")
            else:                    # a line named like a total that is not the sum of the lines above it
                msg = (f"\"{rows_[i].label}\" is not the sum of the lines above it (its figures were read the same way "
                       "at least three times and are kept as printed)")
            if msg not in p.findings:
                p.findings.append(msg)
            printed.update(f.cells)
            continue
        one = len(sols) == 1
        seen = set()
        for sol in sols:
            for j, v in sol:
                if (j, v) in seen:
                    continue
                seen.add((j, v))
                cell = p.rows[j].cells[c]
                if cell.reads.get("arith") and not one:
                    continue
                cell.reads["arith"] = _printed_like(cell, v)
                if one:
                    cell.pick = cell.reads["arith"]
                cell.status = "unsure"
                cell.why = ("it does not add up as read; the totals around it would work with " + cell.reads["arith"]) if one else \
                    "a total near it does not add up and this could be the slip"
        for key2, j, c2 in f.cells:
            if key2 == key and (key2, j, c2) not in ver:
                _doubt(p.rows[j].cells[c2], "a total it belongs to does not add up and the numbers cannot say which line is off")
    return printed


def _unanimous(cell: Cell) -> bool:
    """Two or more readings, all the same number."""
    vals = [s for k, s in cell.reads.items() if s and k != "arith"]
    return len(vals) >= 2 and len({_norm(v) for v in vals}) == 1


def _hold_disputed(pages: list) -> None:
    """In a column whose readings disagree on the thousands marks, a cell is settled only when readings that kept the marks
    agree from two kinds of look. A number the sums chose, or one read once, is unsure."""
    for p in pages:
        for r in p.rows:
            for c in r.cells:
                if not c.disputed or c.status in ("blank", "unsure"):
                    continue
                live = _live_reads(c)
                kinds = {_FAMILY.get(k, k) for k, v in live.items() if _norm(v) == _norm(c.pick)}
                if c.status != "agree" or len(kinds) < 2:
                    c.status, c.why = "unsure", "the readings disagree on the thousands marks and this number is not confirmed by two kinds of look"


def _refresh(pages: list) -> None:
    _grouping_pass(pages)
    for p in pages:
        for r in p.rows:
            for c in r.cells:
                _set_status(c)
    _decide_by_checks(pages)
    _hold_disputed(pages)


def _is_statement(p: PageData) -> bool:
    return p.kind in ("pl", "bs", "cf") or (p.kind == "other" and sum(1 for r in p.rows if not r.is_head) >= 6)


def _needs_look(p: PageData, bad: set) -> bool:
    if not _is_statement(p):
        return False
    return any(c.status in ("conflict", "single") or (p.key, i, k) in bad
               for i, r in enumerate(p.rows) for k, c in enumerate(r.cells))


def resolve(pages: list, looks=()) -> None:
    """Settle every cell: agree, decided by the checks, or unsure. `looks` is a list of (name, fn): fn(page) gives another
    reading of the page as a vision-style dict (or None); each is asked, in order, only for pages that still have a cell
    that is read once, in conflict, or part of a failing check."""
    _refresh(pages)
    for name, fn in looks:
        _, bad = _failing(pages)
        todo = [p for p in pages if _needs_look(p, bad) and name not in p.how_looks]
        for p in todo:
            p.how_looks.append(name)
            try:
                v = fn(p)
            except Exception:  # noqa: BLE001 - another reading is extra; the page stands without it
                v = None
            if v:
                _add_reading(p, name, v)
                p.how.append({"vision2": "looked at again", "vision3": "looked at a third time"}.get(name, "looked at closely"))
        if todo:
            _refresh(pages)
    printed = _arithmetic_candidates(pages)      # totals that fail as printed, every figure read alike: not doubted
    fs, bad = _failing(pages)
    for p in pages:
        for i, r in enumerate(p.rows):
            for c, cell in enumerate(r.cells):
                if cell.status == "conflict":
                    cell.status, cell.why = "unsure", "the readings differ and the numbers do not settle it"
                elif cell.status == "single" and (p.key, i, c) in bad:
                    cell.status, cell.why = "unsure", "read once and the numbers around it do not add up"
    _hold_disputed(pages)
    ver = _verified(pages)
    for f in fs:
        if f.level == "fail" and f.check in ("balance", "cash_roll", "net_income", "cash_tie"):
            if _as_printed(f, pages):            # every figure well read and no digit slip closes it: as printed
                printed.update(f.cells)
                continue
            for key, i, c in f.cells:                    # every number in a tie that fails, unless a total confirms it
                p = next((x for x in pages if x.key == key), None)
                if p is not None and (key, i, c) not in ver:
                    _doubt(p.rows[i].cells[c], f.message)
    for f in fs:
        if f.level != "fail" or set(f.cells) <= printed:
            continue
        for key, i, c in f.cells[:1]:                    # the total that fails, when nothing under it is already doubtful
            p = next((x for x in pages if x.key == key), None)
            if p is None:
                continue
            cell = p.rows[i].cells[c]
            if f.check in ("foot", "balance", "cash_roll", "net_income", "cash_tie") and cell.status in ("agree", "check", "single") \
                    and not any(x.rows[j].cells[k].status == "unsure" for (kk, j, k) in f.cells for x in pages if x.key == kk):
                cell.status, cell.why = "unsure", f.message
    ver = _verified(pages)                                # a split vote is settled by a total that adds up exactly with one side
    for p in pages:
        for i, r in enumerate(p.rows):
            for c, cell in enumerate(r.cells):
                if cell.status == "unsure" and cell.why.startswith("only ") and not cell.disputed and (p.key, i, c) in ver:
                    cell.status, cell.why = "check", "the printed total adds up exactly with this reading"
    for p in pages:
        for r in p.rows:
            for cell in r.cells:
                if cell.status in ("agree", "single") and r.doubt and len(cell.reads) < 2:
                    cell.status, cell.why = "unsure", "hard to read"
        for f in fs:
            if any(x[0] == p.key for x in f.cells) and f.message not in p.findings:
                p.findings.append(f.message)
        for f in SC.run_checks({p.key: stmt_of(p)}):
            if f.level == "warn" and f.message not in p.findings:
                p.findings.append(f.message)


def _fix_order(base_rows: list, rows: list, ncol: int) -> None:
    """A piece of a page can come back with its columns in another order (the years in the heading decide nothing for a
    piece that has no heading, and a note-number column sits among the columns). Every ordering of the columns is tried
    against the page's own lines; the one that matches best is used, and the order as given is kept unless another
    is strictly better."""
    import itertools
    if ncol < 2 or ncol > 6:
        return
    pairs = align(base_rows, rows, floor=0.3)
    mine = [([_norm(x) for x in base_rows[i]["raw"][:ncol]], [_norm(x) for x in rows[j]["raw"][:ncol]]) for i, j in pairs]
    def score(perm):
        return sum(1 for a, b in mine for k in range(ncol) if a[k] and k < len(b) and perm[k] < len(b) and a[k] == b[perm[k]])
    ident = tuple(range(ncol))
    best, top = ident, score(ident)
    for perm in itertools.permutations(range(ncol)):
        sc = score(perm)
        if sc > top:
            best, top = perm, sc
    if best != ident:
        for r in rows:
            raw = (r["raw"][:ncol] + [None] * ncol)[:ncol]
            r["raw"] = [raw[k] for k in best] + r["raw"][ncol:]


def _add_reading(p: PageData, name: str, d: dict) -> None:
    _, rows = rows_of_vision(d)
    mine = [{"label": r.label, "raw": [(c.reads.get("vision") or c.reads.get("local")) for c in r.cells]} for r in p.rows]
    ncol = len(p.columns)
    for i, j in align(mine, rows):
        for c in range(ncol):
            if c < len(rows[j]["raw"]) and rows[j]["raw"][c]:
                p.rows[i].cells[c].reads[name] = rows[j]["raw"][c]


# ---------- markdown ---------------------------------------------------------------------------------------------------------

def show_num(s: str) -> str:
    """A printed number for the agent: ASCII digits, the same brackets and marks."""
    return N.digits(s or "").replace("،", ",").replace("−", "-").strip()


def _read_once(p: PageData) -> tuple[int, int]:
    """(numbers that one reading gave and no total on the page proves, all numbers). A line that is the sum of the lines
    above it is a total whatever it is called; without a name for a total it has to be large and add up exactly, and a
    small one (3 = 1 + 2) has to be called one."""
    st = stmt_of(p)
    proved: set = set()
    for i, r in enumerate(st.rows):
        for c, v in enumerate(r.vals):
            js = SC.foot_members(st.rows, i, c, tight=True) if v else None
            off = abs(sum(st.rows[j].vals[c] or 0 for j in js) - v) if js and len(js) >= 2 else None
            if off is not None and (off < 0.01) + (abs(v) >= 1000) + (SC.row_kind(r) == "total") >= 2:
                proved |= {(j, c) for j in (*js, i)}
    nums = [(i, c, cell) for i, r in enumerate(p.rows) for c, cell in enumerate(r.cells) if cell.reads and st.rows[i].vals[c]]
    return sum(1 for i, c, cell in nums if cell.status == "single" and (i, c) not in proved), len(nums)


def _once_line(once: int, total: int) -> str:
    if not once:
        return ""
    # what was done, and no more: a sum across a row or a running balance may confirm them, and nobody has looked at that here
    return ("" if once == total else f"{once} of {total} numbers ") + "read once, not confirmed by a sum that meshpool checked"


def summarize(p: PageData) -> str:
    n_unsure = sum(1 for _ in p.unsure_cells())
    total = sum(1 for r in p.rows for c in r.cells if c.reads)
    how = []
    if "vision" in p.method:
        how.append("read by your model" + (" and by local text reading" if "ocr" in p.method else ""))
    elif "ocr" in p.method:
        how.append("read by local text reading only")
    if any("again" in h for h in p.how):
        how.append("looked at again")
    once = _once_line(*_read_once(p))
    if n_unsure:
        tail = f"{n_unsure} number{'s' if n_unsure != 1 else ''} unsure: shown with both readings" + (f"; {once}" if once else "")
    elif once:
        tail = once
    else:
        fails = [f for f in p.findings]
        tail = "all numbers check" if total and not fails else ("the numbers could not be checked" if not total else "all numbers read; see notes below")
    return ", ".join(["scanned"] + how + [tail])


def markdown(p: PageData) -> str:
    if p.error and not p.rows:
        return f"## Page {p.index + 1} (scanned, could not be read)\n{p.error}"
    head = f"## Page {p.index + 1} ({summarize(p)})"
    lines = [head]
    meta = " ".join(x for x in (p.title, f"Amounts: {p.units}." if p.units else "") if x)
    if meta:
        lines.append(meta)
    if p.rows:
        cols = [c or f"Column {i + 1}" for i, c in enumerate(p.columns)]
        lines.append("| Line | " + " | ".join(cols) + " | Flags |")
        lines.append("|---|" + "---:|" * len(cols) + "---|")
        for r in p.rows:
            flags, cells = [], []
            for c in r.cells:
                if c.status == "unsure":
                    alts = [show_num(a) for a in c.alts()]
                    cells.append(f"{show_num(c.pick)} (unsure: {' or '.join(alts)})" if len(alts) > 1 else f"{show_num(c.pick)} (unsure)")
                    flags.append(c.why or "unsure")
                else:
                    cells.append(show_num(c.pick))
            fl = "; ".join(dict.fromkeys(flags))
            lines.append(f"| {r.label.replace('|', '/')} | " + " | ".join(cells) + f" | {fl} |")
    if years := [h for h in p.how if h.startswith(("the years above", "the title names"))]:
        lines += ["", "Years: " + "; ".join(years) + "."]
    if p.findings:
        lines.append("")
        lines.append("Checks: " + "; ".join(dict.fromkeys(p.findings)) + ".")
    if p.text.strip():
        lines.append("")
        lines.append(p.text.strip())
    return "\n".join(lines)


# ---------- the page pipeline ------------------------------------------------------------------------------------------------

def _cache_file(fhash: str, index: int, sig: str) -> Path:
    from meshpool_harness import config as C
    return C.home() / "cache" / "scanread" / f"{fhash[:24]}-{index}-{sig}.json"


def _sig(opts: dict) -> str:
    return hashlib.sha1(json.dumps([VERSION, opts], sort_keys=True).encode()).hexdigest()[:10]


def _local(img):
    try:
        from meshpool_harness import ocrtable
        return ocrtable.read(img)
    except ImportError:
        return None
    except Exception:  # noqa: BLE001
        return None


def local_available() -> bool:
    if os.environ.get("MH_SCAN_LOCAL", "1") == "0":
        return False
    try:
        from meshpool_harness import ocr
        return ocr.available()
    except Exception:  # noqa: BLE001
        return False


def vision_wanted() -> tuple[bool, str]:
    return VR.usable()


def _bands(img, per: int = 8, phase: int = 0):
    """Enlarged horizontal pieces of a page (about `per` text lines each, one line shared), for a second look."""
    import numpy as np
    from PIL import ImageOps
    g = ImageOps.autocontrast(img.convert("L"), cutoff=2)
    a = np.asarray(g) < 140
    rows = a.sum(axis=1)
    on = rows > max(2, a.shape[1] * 0.004)
    lines, y = [], 0
    H = len(on)
    while y < H:
        if on[y]:
            y0 = y
            while y < H and (on[y] or (y + 8 < H and on[y:y + 8].any())):
                y += 1
            lines.append((y0, y))
        y += 1
    lines = [l for l in lines if l[1] - l[0] >= 8]
    cols = np.where(a.sum(axis=0) > 1)[0]
    if not len(cols):
        return []
    if len(lines) < 4:                                   # blurred or faint: lines cannot be told apart, cut equal strips
        top, bot = (lines[0][0], lines[-1][1]) if lines else (0, img.height)
        if bot - top < img.height * 0.25:
            top, bot = int(img.height * 0.1), int(img.height * 0.9)
        n = max(4, per // 2)
        h = (bot - top) / n
        lines = [(int(top + k * h), int(top + (k + 1) * h)) for k in range(n * 3)]
        lines = [(y0, min(y1, img.height)) for y0, y1 in lines if y0 < img.height]
    x0, x1 = max(0, int(cols[0]) - 25), min(img.width, int(cols[-1]) + 25)
    out = []
    step = max(2, per - 2)
    starts = list(range(0, len(lines), step))
    if phase:                                            # cut the pieces at other places, so a line sits in different company
        starts = [0] + list(range(phase, len(lines), step))
    for s in starts:
        grp = lines[s:s + per] if s else lines[:per if not phase else phase + 1]
        if not grp:
            break
        y0, y1 = max(0, grp[0][0] - 20), min(img.height, grp[-1][1] + 20)
        crop = img.crop((x0, y0, x1, y1))
        k = 2200 / max(crop.size)
        if k > 1:
            from PIL import Image
            crop = crop.resize((int(crop.width * k), int(crop.height * k)), Image.LANCZOS)
        out.append(crop)
        if s + per >= len(lines):
            break
    return out


def _piece_rows(img, page: PageData, jobs: list) -> dict:
    """Read enlarged pieces of a page and put their lines in the page's own column order."""
    hint = ("The number columns, starting with the column nearest the labels, are: " + " | ".join(c or "?" for c in page.columns) +
            ". Keep that order.")
    base = [{"label": r.label, "raw": [(c.reads.get("vision") or c.reads.get("local")) for c in r.cells]} for r in page.rows]
    ncol = len(page.columns)
    seen, rows = set(), []
    for crop in jobs:
        d = VR.read_page(PP.jpeg_bytes(crop), hint=hint, rows_only=True)
        _, got = rows_of_vision(d)
        for r in got:
            r["raw"] = (r["raw"] + [None] * ncol)[:ncol]
        _fix_order(base, got, ncol)
        for r in got:
            k = (SC.fold(r["label"]), tuple(_norm(v) for v in r["raw"]))
            if k not in seen:
                seen.add(k)
                rows.append({"label": r["label"], "values": r["raw"]})
    return {"columns": page.columns, "rows": rows} if rows else None


def _look_bands(img, page: PageData):
    """Second look: the page in enlarged pieces of about eight lines each."""
    return _piece_rows(img, page, _bands(img))


def _look_fine(img, page: PageData):
    """Fourth look: very tight pieces (about three lines each, so every digit is large), read with the same column hint."""
    return _piece_rows(img, page, _bands(img, per=3))


def _look_mid(img, page: PageData):
    """Fifth look: pieces of about five lines, cut at other places than the second look."""
    return _piece_rows(img, page, _bands(img, per=5, phase=2))


def _look_big(img, page: PageData):
    """Sixth look: the whole page enlarged well beyond the first look."""
    from PIL import Image
    k = 3200 / max(img.size)
    big = img.resize((max(1, int(img.width * k)), max(1, int(img.height * k))), Image.LANCZOS)
    return _piece_rows(img, page, [big])


def _look_rescaled(img, page: PageData):
    """Third look: the whole page again at a different size (a new picture to the model, so not the same slip twice)."""
    from PIL import Image
    k = 1900 / max(img.size)
    small = img.resize((max(1, int(img.width * k)), max(1, int(img.height * k))), Image.LANCZOS)
    return _piece_rows(img, page, [small])


@dataclass
class DocRead:
    path: str
    infos: list
    pages: dict = field(default_factory=dict)        # index -> PageData
    notes: list = field(default_factory=list)        # plain-words lines about the document
    not_read: list = field(default_factory=list)
    picture_pages: dict = field(default_factory=dict)  # index -> markdown for pictures inside text pages
    halves: dict = field(default_factory=dict)       # index -> PageData of the right half of a two-page spread

    def all_pages(self) -> list:
        return list(self.pages.values()) + list(self.halves.values())

    def statements(self) -> dict:
        return {p.key: stmt_of(p) for p in self.all_pages() if p.rows}

    def markdown_for(self, index: int) -> str | None:
        if index in self.pages:
            md = markdown(self.pages[index])
            if index in self.halves:
                md += "\n\n(right half of the spread)\n" + markdown(self.halves[index])
            return md
        return self.picture_pages.get(index)

    def unsure(self) -> list:
        out = []
        for p in self.all_pages():
            for i, c, cell in p.unsure_cells():
                out.append((p, i, c, cell))
        return out


def _prepare(img, local_conf, local_turn: bool = True):
    """Upright and straight. Returns the image and what was done. `local_turn` False: the model reads the page and
    says how it is turned (read_one turns it then), so the local reader's four-way look is skipped; it was 8 local
    passes on every page, notes included, and held every reader thread (0.0.35: no page read in the first 8 minutes)."""
    done = []
    if local_turn and local_available():
        try:
            from meshpool_harness import ocrtable
            d = PP.best_orientation(img, ocrtable.quick_score)
            if d:
                img, done = PP.rotate_by(img, d), done + [f"turned {d} degrees"]
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "scanread._prepare")
    img, a = PP.deskew(img)
    if a:
        done.append(f"straightened {a:+.1f} degrees")
    return img, done


def read_one(path: str, index: int, info, opts: dict, fhash: str, image=None, crop=None, doc=None,
             part: str = "") -> PageData:
    """The full pipeline for one page (cached by file hash, page and settings). `part`: one half of a two-page spread,
    rendered at twice the size so the half has a whole page's resolution."""
    cf = _cache_file(fhash, index, _sig(opts)) if fhash else None
    cached = cf is not None and os.environ.get("MH_DOC_CACHE", "1") != "0"
    hit = _cached_page(cf, part) if cached else None
    if hit is not None:
        return hit
    if not cached:
        return _read_one_now(path, index, info, opts, cf, image, crop, doc, part)
    with _page_lock(cf):                 # the app reading ahead and the agent asking: one of them reads the page
        hit = _cached_page(cf, part)
        if hit is not None:
            return hit
        return _read_one_now(path, index, info, opts, cf, image, crop, doc, part)


def _cached_page(cf: Path, part: str):
    try:
        d = json.loads(cf.read_text(encoding="utf-8"))
        p_ = _page_from_dict(d)
        p_.part = part or p_.part
        return p_
    except (OSError, ValueError, KeyError, TypeError):
        return None


PAGE_LOCK_WAIT = 600.0     # seconds a reader waits for another reading the same page


@contextlib.contextmanager
def _page_lock(cf: Path):
    """An exclusive lock on one page's reading, across processes (the app reads attached reports ahead while the
    agent's office server reads them too: prewarm.py). The second reader waits and then takes the first one's
    reading from the cache. No lock where the platform has none; a lock that cannot be taken never stops a read."""
    f, locked = None, False
    try:
        cf.parent.mkdir(parents=True, exist_ok=True)
        f = open(str(cf) + ".lock", "a+b")
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            for _ in range(60):          # LK_LOCK gives up after 10 s: wait up to 10 minutes for the other reader
                try:
                    msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
                    locked = True
                    break
                except OSError:
                    continue
        else:
            import fcntl
            end = time.monotonic() + PAGE_LOCK_WAIT      # a reader that hangs never holds the others for good
            while True:
                try:
                    fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    locked = True
                    break
                except BlockingIOError:
                    if time.monotonic() >= end:
                        break                            # read it ourselves: a second reading costs less than a hang
                    time.sleep(0.25)
    except Exception as e:  # noqa: BLE001
        swallowed(e, "scanread._page_lock")
    try:
        yield
    finally:
        if f is not None:
            if locked and os.name == "nt":
                try:
                    import msvcrt
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
                except Exception as e:  # noqa: BLE001
                    swallowed(e, "scanread._page_lock.unlock")
            try:
                f.close()                 # closing releases a flock
            except Exception as e:  # noqa: BLE001
                swallowed(e, "scanread._page_lock.close")


def _read_one_now(path: str, index: int, info, opts: dict, cf, image, crop, doc, part: str) -> PageData:
    if image is not None:
        img = image
    elif part:
        img = PP.render(path, index, crop=crop, doc=doc, long_side=2 * PP.LONG_SIDE)
        if max(img.size) > PP.LONG_SIDE:
            from PIL import Image
            k = PP.LONG_SIDE / max(img.size)
            img = img.resize((max(1, int(img.width * k)), max(1, int(img.height * k))), Image.LANCZOS)
    else:
        img = PP.render(path, index, crop=crop, doc=doc)
    pg = PageData(index=index, reasons=getattr(info, "reason", "") if info else "", part=part)
    img, done = _prepare(img, None, local_turn=not opts.get("vision"))
    vis = None
    err = ""
    # the local reader (CPU, a few slots) and the model (network) read the page at the same time: one after the other,
    # every reader thread queued for a local slot before it asked the model (0.0.35: no page finished for six minutes)
    box: list = []
    local_job = None
    if opts.get("local") and opts.get("vision"):
        local_job = threading.Thread(target=lambda im=img: box.append(_local(im)), daemon=True)
        local_job.start()
    loc = _local(img) if opts.get("local") and local_job is None else None
    turned = False
    if opts.get("vision"):
        try:
            vis = VR.read_page(PP.jpeg_bytes(img))
            turn = int(vis.get("rotation") or 0) % 360
            if turn in (90, 180, 270) and not any("turned" in x for x in done):
                img = PP.rotate_by(img, turn)
                img, _ = PP.deskew(img)
                turned = True
                vis = VR.read_page(PP.jpeg_bytes(img))
        except RuntimeError as e:
            err = str(e)
    if local_job is not None:
        local_job.join()
        loc = box[0] if box else None
    if turned and opts.get("local"):
        loc = _local(img)                # the model found the page turned: the local reader reads the turned page
    if vis is None and loc is None:
        pg.index, pg.error = index, err or "no reader was available for this page"
        return pg
    p = build_page(index, vis, loc)
    p.reasons, p.part = pg.reasons, part
    p.method = ("ocr+vision" if (vis and loc) else "vision" if vis else "ocr")
    p.how = list(done)
    if err:
        p.how.append(err)
    looks = []
    if vis and opts.get("second", True):
        flat = PP.flatten(img) if os.environ.get("MH_SCAN_FLAT") == "1" else img     # flattened copy: opt-in, it made dev pages worse
        looks = [("vision2", lambda page: _look_bands(flat, page)), ("vision3", lambda page: _look_rescaled(flat, page)),
                 ("vision4", lambda page: _look_fine(flat, page)), ("vision5", lambda page: _look_mid(flat, page)),
                 ("vision6", lambda page: _look_big(flat, page))]
    resolve([p], looks=looks)
    if cf:
        try:
            cf.parent.mkdir(parents=True, exist_ok=True)
            cf.write_text(json.dumps(_page_to_dict(p), ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    return p


def _page_to_dict(p: PageData) -> dict:
    return {"index": p.index, "kind": p.kind, "title": p.title, "units": p.units, "columns": p.columns, "text": p.text,
            "method": p.method, "how": p.how, "findings": p.findings, "reasons": p.reasons, "error": p.error, "part": p.part,
            "rows": [{"label": r.label, "note": r.note, "doubt": r.doubt,
                      "cells": [{"reads": c.reads, "pick": c.pick, "status": c.status, "why": c.why} for c in r.cells]} for r in p.rows]}


def _page_from_dict(d: dict) -> PageData:
    p = PageData(index=d["index"], kind=d["kind"], title=d["title"], units=d["units"], columns=d["columns"], text=d["text"],
                 method=d["method"], how=d["how"], findings=d["findings"], reasons=d["reasons"], error=d["error"],
                 part=str(d.get("part") or ""))
    for r in d["rows"]:
        cells = [Cell({k: _strip_note(v)[0] for k, v in c["reads"].items()}, _strip_note(c["pick"])[0], c["status"], c["why"])
                 for c in r["cells"]]               # a reading saved before the note column was taken out of figures
        p.rows.append(RowData(r["label"], cells, r["note"], r["doubt"]))
    return p


def default_opts() -> dict:
    vis_ok, _ = vision_wanted()
    return {"vision": vis_ok, "local": local_available(), "second": True}


def _years_of(p: PageData) -> tuple:
    return tuple(y for y in (N.year_of(h) for h in p.columns) if y)


def _title_years(p: PageData) -> list:
    return [int(y) for y in re.findall(r"(?<!\d)(?:19|20)\d\d(?!\d)", N.digits(p.title or ""))]


def _title_has_pair(p: PageData, want: tuple, turned: bool = False) -> bool:
    """The title names the two years of the columns side by side, newest first ("2025 and 2024"); `turned`: "2024/2025" too."""
    t, two = N.digits(p.title or ""), want[:2]
    return len(two) == 2 and any(re.search(rf"(?<!\d){a}\W*[^\W\d]{{0,3}}\W*{b}(?!\d)", t) for a, b in [two, two[::-1]][:1 + turned])


def _shift_years(p: PageData, mine: tuple, to: tuple, why: str) -> None:
    delta = to[0] - mine[0]
    for c, h in enumerate(p.columns):
        y = N.year_of(h)
        if y:
            p.columns[c] = N.digits(str(h)).replace(str(y), str(y + delta), 1)
    p.how.append("the years above the columns were read as " + " and ".join(map(str, mine)) + " and set to "
                 + " and ".join(map(str, to)) + " " + why)


def _reconcile_years(ps: list) -> None:
    """The year headings of a statement can be read a year (or two) off, in every column the same way. The statements of one report
    share their years; where two others agree with each other and not with the headings, the headings are set to the years they give,
    and the page says so. A title moves them only when two others agree with it, or when it names both years side by side and one other
    does: a year in it may be the one the accounts were approved, issued or planned in ("approved by the board in March 2026" over
    2025 and 2024), and one other page with that year may be a budget. Else the page keeps its headings and notes both."""
    from collections import Counter
    stm = [p for p in ps if p.kind in ("pl", "bs", "cf") and len(_years_of(p)) >= 1]
    if not stm:
        return
    def newest_first(p):                                   # a page that prints the older year first has the same years
        return tuple(sorted(_years_of(p), reverse=True))
    common = ()
    if len(stm) >= 3:
        top, n = Counter(newest_first(p) for p in stm if len(_years_of(p)) >= 2).most_common(1)[0] if any(
            len(_years_of(p)) >= 2 for p in stm) else ((), 0)
        common = top if n >= 2 else ()
    for p in stm:
        mine = newest_first(p)
        if len(mine) < 1:
            continue
        named = _title_years(p)
        ty = max(named, default=None)
        others = [newest_first(o) for o in stm if o is not p]
        pair = any(o != mine and _title_has_pair(p, o, o == common) for o in others)
        # the title and the headings agree: a later year behind theirs is a budget's, or the one the accounts were approved in
        if named and (ty == mine[0] or mine[0] in named[:named.index(ty)] and not pair):
            continue
        if ty is not None and abs(ty - mine[0]) <= 3 and (not common or common[0] == ty):
            want = tuple(ty - k for k in range(len(mine))) if all(mine[k] == mine[0] - k for k in range(len(mine))) else None
            if want and (want == common or want in others and _title_has_pair(p, want)):
                _shift_years(p, mine, want, "to match the year in the page title and another statement")
                continue
        if common and mine != common and len(mine) == len(common):
            delta = common[0] - mine[0]
            if delta and abs(delta) <= 3 and all(b - a == delta for a, b in zip(mine, common)):
                _shift_years(p, mine, common, "to match the other statements")
                continue
        if ty is not None:
            note = f"the title names {ty} and the columns " + " and ".join(map(str, mine)) + "; the columns are kept as printed"
            p.how += [] if note in p.how else [note]


def _align_headings(p: PageData) -> None:
    """The model lists the column headings in one order and the values of a row in another when a note-number column sits
    among them (headings: note, 2024, 2023; values: 2025, 2024, blank). The headings that carry a year are moved onto the
    columns that hold numbers, in the same order, when there are as many of them as columns of numbers."""
    if p.kind not in ("pl", "bs", "cf") or not p.rows:
        return
    ncol = len(p.columns)
    counts = []
    for c in range(ncol):
        vals = [N.digits(r.cells[c].pick) for r in p.rows if c < len(r.cells) and r.cells[c].pick]
        counts.append(sum(1 for v in vals if len(re.sub(r"\D", "", v)) >= 4))
    top = max(counts, default=0)
    big = [c for c in range(ncol) if top >= 3 and counts[c] >= 0.4 * top]     # a column that only a few looks filled is not a year column
    ycols = [c for c, h in enumerate(p.columns) if N.year_of(h)]
    if not ycols or len(ycols) != len(big) or ycols == big:
        return
    heads = [p.columns[c] for c in ycols]
    new = [""] * ncol
    for c, h in zip(big, heads):
        new[c] = h
    p.columns[:] = new
    p.how.append("the year headings were moved onto the columns that hold the numbers")


def _tie_counts(ps: list) -> dict:
    stats: dict = {}
    SC.check_ties({p.key: stmt_of(p) for p in ps}, stats)
    return stats


def _years_by_ties(ps: list) -> None:
    """A statement whose year headings were read a year or two off, with nothing in its title to say so: shift its headings
    by the one amount that makes its closing cash and profit equal the other statements' figures for the same year.
    Taken only when the shifted headings tie more often than the ones as read, with no more misses, and only one shift does."""
    stm = [p for p in ps if p.kind in ("pl", "bs", "cf") and _years_of(p)]
    if len(stm) < 2:
        return
    for p in stm:
        if p.kind != "cf" or any("match" in x for x in p.how if "years" in x):
            continue
        base = _tie_counts(stm)
        if base.get("hit", 0) and not base.get("miss", 0):
            continue
        mine = _years_of(p)
        saved = list(p.columns)
        good = []
        for d in (-2, -1, 1, 2):
            p.columns[:] = [N.digits(str(h)).replace(str(N.year_of(h)), str(N.year_of(h) + d), 1) if N.year_of(h) else h for h in saved]
            st = _tie_counts(stm)
            if st.get("hit", 0) >= 1 and st.get("hit", 0) > base.get("hit", 0) and st.get("miss", 0) <= base.get("miss", 0):
                good.append((d, st["hit"], list(p.columns)))
        p.columns[:] = saved
        if len(good) == 1:
            d, _h, cols = good[0]
            p.columns[:] = cols
            p.how.append("the years above the columns were read as " + " and ".join(map(str, mine)) + " and set to "
                         + " and ".join(map(str, _years_of(p))) + " because the cash and profit then match the other statements")


def settle_document(pages: dict) -> None:
    """After all pages are read: the checks that need more than one page (balance sheet against cash flow)."""
    ps = [p for p in pages.values() if p.rows]
    for p in ps:
        _align_headings(p)
    _reconcile_years(ps)
    _years_by_ties(ps)
    if len(ps) >= 2:
        fs, bad = _failing(ps)
        for f in fs:                              # a tie across pages that fails as printed: its figures stand
            if f.level == "fail" and f.check in ("net_income", "cash_tie", "cash_roll", "balance") and _as_printed(f, ps):
                bad -= set(f.cells)
                for key, i, c in f.cells:
                    p = next(x for x in ps if x.key == key)
                    cell = p.rows[i].cells[c]
                    if cell.status == "unsure" and cell.why == f.message:
                        cell.status, cell.why = "agree", ""
        for p in ps:
            for i, r in enumerate(p.rows):
                for c, cell in enumerate(r.cells):
                    if (p.key, i, c) in bad and cell.status in ("agree", "check", "single") and cell.status != "unsure":
                        others = [f for f in fs if (p.key, i, c) in f.cells and f.check in ("net_income", "cash_tie")]
                        if others:
                            cell.status, cell.why = "unsure", others[0].message
                            if others[0].message not in p.findings:
                                p.findings.append(others[0].message)
    _tie_unsure(ps)


def _tie_unsure(ps: list) -> None:
    """A total that adds up only stands behind its lines when every one of them is solid. Where a line of that total is
    unsure, two wrong lines can cancel each other (one too high by 5,000, one too low by 5,000): a line the arithmetic
    chose between readings (status "check") in such a total is unsure too, never a silent pick."""
    for p in ps:
        st = stmt_of(p)
        if st.kind not in ("pl", "bs", "cf"):
            continue
        for i, r in enumerate(st.rows):
            if SC.row_kind(r) != "total":
                continue
            for c in range(len(r.vals)):
                if r.vals[c] is None:
                    continue
                js = SC.foot_members(st.rows, i, c)
                if not js or len(js) < 2:
                    continue
                cells = [p.rows[j].cells[c] for j in js if j < len(p.rows) and c < len(p.rows[j].cells)]
                cells.append(p.rows[i].cells[c])
                gap = abs(sum(st.rows[j].vals[c] for j in js) - st.rows[i].vals[c])
                if gap > 3.0:                          # adds up only within the rounding allowance: a pick the sums made
                    for x in cells:                    # is not proven by it (a 42 gap on 16 million was a slipped digit)
                        if x.status == "check":
                            x.status, x.why = "unsure", "the total only nearly adds up"
                if not any(x.status == "unsure" for x in cells):
                    continue
                for x in cells:
                    if x.status == "check":
                        x.status, x.why = "unsure", "a number in the same total is hard to read"


TITLES: dict = {}                # (path, page index) -> the title the model read on the page's top strip
# notes that carry statement lines the face of the statements leaves out (D&A in older IFRS cash flows)
CF_NOTE = re.compile(r"(?i)cash generated from operations|cash (flows? )?from operating activities")
FULL_LIMIT = 12                  # more scanned pages than this: find the statement pages by their titles first
NOTES_LIMIT = int(os.environ.get("MH_NOTES_LIMIT", "40") or 40)   # 0.0.34: the notes carry the breakdowns
LOCAL_NOTES = 12                 # notes read without the model (the local reader is slow): the ones below first
VALUE_NOTE = re.compile(r"(?i)propert|plant|equipment|fixed asset|intangible|right.of.use|lease|borrow|loan|debt|"
                        r"bank|facilit|revenue|sales|segment|cost of|inventor|receivable|payable|cash|depreciat|"
                        r"amorti|capital commit|share capital|dividend|tax")
REVENUE_NOTE = re.compile(r"(?i)revenue|sales|segment|turnover|إيراد|مبيعات|قطاع")   # read first: the revenue breakdown


def _note_rank(path: str, i) -> tuple:
    """Notes in reading order of use: the revenue and segment notes first, then the ones a model is built from."""
    t = TITLES.get((path, i.index), "")
    return (0 if REVENUE_NOTE.search(t) else 1 if VALUE_NOTE.search(t) else 2, i.index)


def _unclear(p) -> bool:
    """A page the model alone did not read well: an error, a number it was unsure of, or nothing at all (no table
    and almost no text: a faint scan). A notes page of plain text has no table and is not unclear: in the 0.0.35 live
    run treating it so sent nearly every notes page through the slow local reader again."""
    if getattr(p, "error", ""):
        return True
    if not getattr(p, "rows", None):
        return len((getattr(p, "text", "") or "").strip()) < 200
    return any(True for _ in p.unsure_cells())


def find_statement_pages(path: str, todo: list, opts: dict) -> dict:
    """{page index: kind} for scanned pages, from each page's title: pl, bs, cf, eq, notes or other. The title strip
    of each page goes to the model as a small picture (or is read locally where the local reader is installed)."""
    out: dict = {}
    try:
        fh = PP.file_hash(path)
    except Exception:  # noqa: BLE001
        fh = ""

    def one(info):
        known = _known_kinds(path, fh, [info], local=not opts.get("vision"))   # titles read before: no second look
        if info.index in known:
            return info.index, known[info.index], True
        img = PP.render(path, info.index, dpi=150, long_side=1600, doc=pdf)
        top = img.crop((0, 0, img.width, int(img.height * 0.42)))
        if opts.get("vision"):
            try:
                d = VR.ask_json(PP.jpeg_bytes(top, 80), VR.TITLE_PROMPT, need_rows=False)
                k = {"income": "pl", "balance": "bs", "cashflow": "cf", "equity": "eq", "notes": "notes"}.get(str(d.get("kind")), "")
                TITLES[(path, info.index)] = str(d.get("title") or "")
                kind = kind_of_title(str(d.get("title") or "")) or k or "other"
                _save_kind(fh, info.index, kind, TITLES[(path, info.index)])
                return info.index, kind, bool(d.get("table"))
            except RuntimeError:
                pass
        try:
            from meshpool_harness import ocrtable
            t = ocrtable.title_text(top)
            TITLES[(path, info.index)] = t or ""
            kind = kind_of_title(t) or "other"
            # kept too (0.0.35 DCF run: every read_document of a 48-page scan read all 48 title strips again locally)
            _save_kind(fh, info.index, kind, t or "", local=True)
            return info.index, kind, True
        except Exception:  # noqa: BLE001
            return info.index, "other", True
    workers = _workers() if opts.get("vision") else 1   # the local reader is CPU-bound: one page at a time
    with PP.opened(path) as pdf, ThreadPoolExecutor(max_workers=workers) as ex:     # the file opened once
        for n, (i, k, _t) in enumerate(ex.map(one, todo), 1):
            out[i] = k
            if n % 5 == 0 or n == len(todo):
                say(f"Looked at the titles of {n} of {len(todo)} pages.")
    return out


def _kind_file(fhash: str, index: int, local: bool = False) -> Path:
    """The model's reading of a page's title, or the local reader's (kept apart: a model that can see pages later reads
    the title again rather than trust the local reading)."""
    from meshpool_harness import config as C
    return C.home() / "cache" / "scanread" / f"{fhash[:24]}-{index}-kind{'l' if local else ''}.json"


def _save_kind(fhash: str, index: int, kind: str, title: str, local: bool = False) -> None:
    """The model's reading of a page's title, kept with the page reads: a later read of the same report (the agent
    asking for pages, or a copy of the file under another name) knows which pages are notes."""
    if not fhash:
        return
    try:
        f = _kind_file(fhash, index, local)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"kind": kind, "title": title}, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _known_kinds(path: str, fhash: str, todo: list, local: bool = False) -> dict:
    """{page index: kind} for the pages whose titles were read before (any copy of this file). `local`: the local
    reader's readings count too (a model reading is always preferred)."""
    out: dict = {}
    if not fhash or os.environ.get("MH_DOC_CACHE", "1") == "0":
        return out
    for i in todo:
        try:
            f = _kind_file(fhash, i.index)
            if local and not f.exists():
                f = _kind_file(fhash, i.index, True)
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out[i.index] = str(d.get("kind") or "other")
        TITLES.setdefault((path, i.index), str(d.get("title") or ""))
    return out


def _submit_order(jobs: list, kinds: dict, opts: dict) -> list:
    """Job indexes in the order to start them: a page the local reader also reads (one of a few CPU slots) after every
    two the model reads alone, so the reader threads are never all waiting for a local slot while notes pages wait."""
    if not opts.get("vision"):
        return list(range(len(jobs)))
    slow = [k for k, (i, _c, _p) in enumerate(jobs) if opts.get("local") and kinds.get(i.index) != "notes"]
    quick = [k for k in range(len(jobs)) if k not in set(slow)]
    out: list = []
    while slow or quick:
        if slow:
            out.append(slow.pop(0))
        out += quick[:2]
        quick = quick[2:]
    return out


def _workers() -> int:
    """Pages read side by side with the model: 6 by default (MH_SCAN_WORKERS, 1 to 12). 0.0.34: an 85-page audited
    report took 37 minutes at 4."""
    try:
        return max(1, min(12, int(os.environ.get("MH_SCAN_WORKERS", "6"))))
    except ValueError:
        return 6


def read_pdf(path: str | Path, pages: list[int] | None = None, infos: list | None = None, want_pictures: bool = True,
             explicit_pages: bool = False, statements_only: bool = False) -> DocRead:
    """Read the scanned and bad-layer pages of a PDF (and the pictures in text pages that look like tables). `pages`
    are 0-based indexes (None: every page)."""
    path = str(path)
    infos = infos if infos is not None else PP.classify(path, pages)
    doc = DocRead(path, infos)
    opts = default_opts()
    why_no_vision = "" if opts["vision"] else VR.usable()[1]
    fh = PP.file_hash(path)
    todo = [i for i in infos if i.needs_reading]
    if todo:
        line = PP.summary_line(infos)
        doc.notes.append(line)
    if todo and not (opts["vision"] or opts["local"]):
        doc.notes.append("meshpool cannot read these pages here: " + (why_no_vision or "no reader is available") +
                         ". Look at the pages as pictures, or turn on the setting under Settings, Features.")
        return doc
    if todo and not opts["vision"]:
        doc.notes.append(f"Pages were read without your model ({why_no_vision}), so numbers are less certain and Arabic pages "
                         "especially.")
    keep = [i for i in todo]
    # pages read before as notes keep that reading (0.0.35: the agent asked for five notes pages fetch_financials had
    # read, and the local reader read them again for five minutes)
    kinds: dict = _known_kinds(path, fh, todo) if opts["vision"] else {}
    if len(todo) > FULL_LIMIT and not explicit_pages:
        say(f"This report has {len(todo)} scanned pages. Finding the financial statements first...")
        kinds = find_statement_pages(path, todo, opts)
        notes = [i for i in todo if kinds.get(i.index) == "notes"]
        if statements_only:
            notes_ok = [i for i in notes if CF_NOTE.search(TITLES.get((path, i.index), ""))][:2]
        elif opts["vision"]:             # past the cap the revenue and segment notes still get read (Edita: notes 36, 37)
            notes_ok = sorted(notes, key=lambda i: _note_rank(path, i))[:NOTES_LIMIT]
        else:                            # read locally, one page at a time: only the notes a model is built from
            ranked = sorted(notes, key=lambda i: _note_rank(path, i))
            notes_ok = ([i for i in ranked if _note_rank(path, i)[0] < 2] or ranked)[:LOCAL_NOTES]
        # a page whose text layer names a statement (its numbers are pictures) is kept whatever its title strip said
        keep = [i for i in todo if kinds.get(i.index) in ("pl", "bs", "cf", "eq") or getattr(i, "hint", "")] + notes_ok
        keep = sorted(keep, key=lambda i: i.index)
        doc.not_read = [i.index for i in todo if i not in keep]
        doc.notes.append(f"Statement pages found: {', '.join(str(i.index + 1) for i in keep) or 'none'}.")
    pic = [i for i in infos if want_pictures and i.has_pictures and opts["vision"]]
    jobs: list = []
    for i in keep:                                 # a two-page spread is read as its two halves, each a whole page
        if is_spread(i):
            jobs += [(i, (0.0, 0.0, 0.5, 1.0), "left"), (i, (0.5, 0.0, 1.0, 1.0), "right")]
        else:
            jobs.append((i, None, ""))
    jobs += [(i, i.images[0], "") for i in ([] if statements_only else pic[:6])]
    workers = _workers() if opts["vision"] else 1
    say(f"Reading {len(jobs)} scanned page{'s' if len(jobs) != 1 else ''}...")

    def run(job):
        info, crop, part = job
        o = dict(opts)
        if kinds.get(info.index) == "notes":
            o["second"] = False
            if o.get("vision"):          # the model reads it; the local reader runs one page at a time (~20 s each),
                o["local"] = False       # so a notes page waits for it for nothing (0.0.35: 40 notes, 13 minutes)
        if crop:
            o["crop"] = list(crop)
        if part:
            o["part"] = part
        p = read_one(path, info.index, info, o, fh, crop=crop, doc=pdf, part=part)
        if o.get("local") is False and opts.get("local") and _unclear(p):
            # a notes page the model could not read cleanly (a faint or skewed scan): read it again the full way,
            # with the local reader and the closer looks
            p = read_one(path, info.index, info, dict(o, local=True, second=True), fh, crop=crop, doc=pdf, part=part)
        if kinds.get(info.index) == "notes" and p is not None:
            p.note_title = TITLES.get((path, info.index), "")   # the note's heading from the title strip ("36 Segment
            # reporting"): the model often titles a notes page with the company's running header instead
        return info, crop, part, p
    with PP.opened(path) as pdf, ThreadPoolExecutor(max_workers=workers) as ex:     # the file opened once
        futs = [None] * len(jobs)
        for k in _submit_order(jobs, kinds, opts):
            futs[k] = ex.submit(run, jobs[k])
        for n, _f in enumerate(as_completed(futs), 1):
            say(f"Read {n} of {len(jobs)} statement pages.")
        for f in futs:
            info, crop, part, p = f.result()
            if part == "right":
                doc.halves[info.index] = p
            elif part:
                doc.pages[info.index] = p
            elif crop:
                p.reasons = "a table or chart that is a picture inside a text page"
                doc.picture_pages[info.index] = markdown(p).replace(f"## Page {info.index + 1} (scanned,", f"### Picture on page {info.index + 1} (", 1) if p.rows else None
                if not p.rows:
                    doc.picture_pages.pop(info.index, None)
            else:
                doc.pages[info.index] = p
    settle_document({**doc.pages, **{f"{k}R": v for k, v in doc.halves.items()}})
    n_unsure = sum(1 for _ in doc.unsure())
    if doc.pages:
        done = len(doc.pages)
        once, total = (sum(x) for x in zip(*(_read_once(p) for p in doc.all_pages())))
        doc.notes.append(f"meshpool read {done} scanned page{'s' if done != 1 else ''}" + (" and checked the numbers" if once < total or not total else "")
                         + (f"; {n_unsure} number{'s are' if n_unsure != 1 else ' is'} unsure and shown with both readings" if n_unsure else "")
                         + (f"; {_once_line(once, total)}." if once else "."))
    return doc


def read_image_file(path: str | Path, index: int = 0) -> PageData:
    """One picture file (a photo or scan of a page) through the same page pipeline."""
    from PIL import Image
    from meshpool_harness import ocr
    ocr._heif()
    path = str(path)
    with Image.open(path) as im:
        img = im.convert("L")
    long_px = max(img.size)
    if long_px > PP.LONG_SIDE:
        k = PP.LONG_SIDE / long_px
        img = img.resize((int(img.width * k), int(img.height * k)), Image.LANCZOS)
    elif long_px < PP.MIN_LONG:
        k = PP.MIN_LONG / long_px
        img = img.resize((int(img.width * k), int(img.height * k)), Image.LANCZOS)
    fh = PP.file_hash(path)
    return read_one(path, index, None, default_opts(), fh, image=img)
