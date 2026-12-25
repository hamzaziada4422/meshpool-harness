"""The figure book of a chat: every figure of its workbooks with a name, so a memo, a slide and the reply cannot each have their own.

    build(path) -> [figure]                      any workbook, made here or brought by the person; the file is only read
    load(chat) / refresh(chat, root) -> what changed: [{"id", "old", "new", "files"}]
    fill(text, book) -> (text, used, unknown)    {{Scenarios!C4}} or {{Exit equity | Rents fall 30%}} -> $412.6m
    find(said, near, book) -> figure | None      a written figure matched by value, unit, the words around it, case and date
    check(paths, book, sheet) -> findings        a figure from nowhere, one beside another case, an assumption told as a fact
    stale(chat) -> [path]                        files that used a figure that has changed since

A figure: {"id": "Scenarios!C4", "file", "name", "case", "date", "value", "unit", "format", "from", "source", "sheet", "cell"}; the shape is in
docs/plan/finance/shape.md, section 2. A percentage is kept as its share (0.08), whatever the sheet types. Beside the shape a figure may carry
`mark` (the words that call it an assumption), `section` (the heading it stands under), `link` (the cell it only repeats), `hidden` and `axis`."""
from __future__ import annotations

import re
from bisect import bisect_left
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

from engines.sheets import units as U

MOST_ROWS, MOST_COLS, MOST = 2000, 90, 20_000
_REF = re.compile(r"(?:(?:'([^']+)'|([A-Za-z_\u00c0-\u06ff][\w.]*))!)?\$?([A-Z]{1,3})\$?(\d{1,7})(?![\w(])")
_LINK = re.compile(r"^=\s*\+?\s*(?:(?:'([^']+)'|([A-Za-z_\u00c0-\u06ff][\w.]*))!)?\$?([A-Z]{1,3})\$?(\d{1,7})\s*$")
_ASSUMED = re.compile(r"(?i)\b(?:assum\w+|judge?ments?|estimated? by us|placeholder|illustrative|not disclosed|hypoth[\u00e8e]ses?)\b|\u0627\u0641\u062a\u0631\u0627\u0636|\u0641\u0631\u0636\u064a")
_ASSUMED_CELL = re.compile(r"(?i)^\W*(?:assum\w+|inputs? \(assumed\)|stress(?:ed)?|scenario|case|judge?ment|estimate|hypoth[\u00e8e]se|\u0627\u0641\u062a\u0631\u0627\u0636\w*|\u0641\u0631\u0636\u064a\u0629)\W*$")
_REPORTED = re.compile(r"(?i)\b(?:reported|actuals?|audited|annual report|filings?|10-[kq]|term sheet|agreement|contract|publi\u00e9\w*|r\u00e9el\w*|audit\u00e9\w*)\b|\u0641\u0639\u0644\u064a|\u0645\u062f\u0642\u0642|\u0627\u0644\u062a\u0642\u0631\u064a\u0631 \u0627\u0644\u0633\u0646\u0648\u064a")
_ORIGIN_HEAD = re.compile(r"(?i)^\W*(?:actuals?|audited|reported|forecast|projected|projections?|budget|estimates?|r\u00e9el|pr\u00e9vision\w*|\u0641\u0639\u0644\u064a|\u062a\u0642\u062f\u064a\u0631\u064a)\W*$")
_UNIT_HEAD = re.compile(r"(?i)^\W*(?:units?|uom|unit\u00e9s?|measure|\u0627\u0644\u0648\u062d\u062f\u0629|\u0648\u062d\u062f\u0629)\W*$")
_NOTE_HEAD = re.compile(r"(?i)^\W*(?:sources?|notes?|comments?|basis|references?|refs?|links?|description|rationale|type|status|remarks?|commentaires?|\u0627\u0644\u0645\u0635\u062f\u0631|\u0645\u0644\u0627\u062d\u0638\u0627\u062a|\u0627\u0644\u0646\u0648\u0639)\b.*$")
_SOURCE_HEAD = re.compile(r"(?i)^\W*(?:sources?|basis|references?|refs?|\u0627\u0644\u0645\u0635\u062f\u0631)\b")
_INDEX_HEAD = re.compile(r"(?i)^\W*(?:#|no\.?|n[\u00b0o]|id|row|line|year number)?\W*$")
_CASE_HEAD = re.compile(r"(?i)^\W*(?:cases?|scenarios?|sc\u00e9narios?|cas|\u0627\u0644\u062d\u0627\u0644\u0629|\u0627\u0644\u0633\u064a\u0646\u0627\u0631\u064a\u0648)\W*$")
_YEAR_HEAD = re.compile(r"(?i)^\W*(?:(?:fiscal|financial|calendar)\s+)?(?:years?|yrs?|periods?|fy|ann\u00e9es?|exercices?|month|quarter|\u0627\u0644\u0633\u0646\u0629|\u0633\u0646\u0629|\u0627\u0644\u0639\u0627\u0645)(?:\s+end(?:ed|ing)?)?\W*$")
# what a figure is measured in when the sheet does not say: a multiple, a share, a count
_TIMES = re.compile(r"(?i)\b(?:dscr|icr|fccr|moic|tvpi|dpi|cover(?:age)?|multiples?|leverage|times|turns?|current ratio|quick ratio)\b|(?:debt|ev|price|p)\s*/\s*(?:ebitda|ebit|sales|e|book|equity)\b|\u0645\u0636\u0627\u0639\u0641")
_SHARE = re.compile(r"(?i)\b(?:irr|xirr|ltv|ltc|wacc|margins?|growth|yields?|rates?|probabilit\w+|roe|roic|roa|occupancy|churn|haircut|shock|discount|premium|percent\w*|weights?|taux|marges?|croissance|rendement)\b|\u0646\u0633\u0628\u0629|\u0645\u0639\u062f\u0644|\u0647\u0627\u0645\u0634|\u0646\u0645\u0648")
_COUNT = re.compile(r"(?i)\b(?:shares|number|count|units|days?|months?|years?|headcount|employees|rooms|stores|sites|selector|switch|flag|checks?|toggle|beta)\b|\(\s*1\s*=|\u0639\u062f\u062f")
_PER = re.compile(r"(?i)\bper (?:share|unit|room|sq)|/\s?share|share price|price per|\bpar action|\bnav/s|\u0644\u0644\u0633\u0647\u0645")
_NOTHING = re.compile(r"(?i)^\W*(?:n/?[am]\.?|n\.[am]\.?|nil|none|tb[cd]|-+|\u2013|\u2014)?\W*$")


def told(fig: dict) -> bool:
    """The workbook itself calls this figure an assumption."""
    return fig.get("from") == "assumed" and bool(fig.get("mark"))


def words(t) -> str:
    """A label to compare: lower case, no signs, no unit in brackets."""
    t = U.label_unit(U.western(t).lower())[0] if t else ""
    return " ".join(re.sub(r"[^\w%/&+.]+", " ", t).replace(" . ", " ").split())


# ---- one sheet -------------------------------------------------------------------------------------------------------------
def _col(n: int) -> str:
    from openpyxl.utils import get_column_letter
    return get_column_letter(n)


class _Sheet:
    """The cells of one sheet and what each of them is: a period, a text or a number."""

    def __init__(self, ws, values, shown):
        self.ws, self.title = ws, ws.title
        self.v: dict = {}                                  # (row, col) -> value
        self.f: dict = {}                                  # (row, col) -> formula
        self.fmt: dict = {}
        self.over: dict = {}                               # (row, col) covered by a merged cell -> its top left
        for m in list(ws.merged_cells.ranges)[:2000]:
            for r in range(m.min_row, min(m.max_row, m.min_row + 400) + 1):
                for c in range(m.min_col, min(m.max_col, m.min_col + 60) + 1):
                    if (r, c) != (m.min_row, m.min_col):
                        self.over[r, c] = (m.min_row, m.min_col)
        for row in ws.iter_rows(max_row=min(ws.max_row or 0, MOST_ROWS), max_col=min(ws.max_column or 0, MOST_COLS)):
            for cell in row:
                v = cell.value
                if v is None or v == "":
                    continue
                k = (cell.row, cell.column)
                v = getattr(v, "text", v)                  # an array formula
                if isinstance(v, str) and v.startswith("="):
                    self.f[k] = v
                    v = values.get((ws.title, cell.coordinate))
                    if v is None and shown is not None:
                        v = shown[cell.coordinate].value
                    if v is None or v == "":
                        continue
                if isinstance(v, str) and v.startswith("#"):
                    continue
                self.v[k], self.fmt[k] = v.strip() if isinstance(v, str) else v, cell.number_format
        self.rows: dict = defaultdict(dict)
        for (r, c) in sorted(self.v):
            self.rows[r][c] = self.v[r, c]
        self.at = sorted(self.rows)
        self.period: dict = {}
        self._periods()
        self.kind = {k: "p" if k in self.period else "n" if self.number(v) else "t" for k, v in self.v.items()}

    @staticmethod
    def number(v) -> bool:
        return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v

    def _yearish(self, k) -> bool:
        v = self.v[k]
        return self.number(v) and float(v).is_integer() and 1950 <= v <= 2100 and not re.search(r"[%$\u20ac\u00a3,.]", str(self.fmt.get(k) or ""))

    def _periods(self) -> None:
        from datetime import date
        for k, v in self.v.items():
            if isinstance(v, date) or isinstance(v, str):
                if p := U.period(v):
                    self.period[k] = p
        for r in self.at:                                  # a row of years
            cs = [c for c, v in self.rows[r].items() if self.number(v)]
            if not cs or any((r, c) in self.period for c in cs):
                continue
            first = next(iter(self.rows[r].values()))
            label = first if isinstance(first, str) else ""
            vals = [self.rows[r][c] for c in cs]
            step = {round(b - a, 6) for a, b in zip(vals, vals[1:])}
            if all(self._yearish((r, c)) for c in cs) and (len(cs) > 1 and step == {1} or len(cs) == 1 and (not label or _YEAR_HEAD.match(label) or U.parse_unit(label)) and min(self.rows[r]) < cs[0]
                                                           and any((q, cs[0]) in self.v for q in (r + 1, r + 2))):
                for c in cs:
                    self.period[r, c] = str(int(self.rows[r][c]))
            elif len(cs) > 1 and step == {1} and _YEAR_HEAD.match(label):
                for c in cs:
                    self.period[r, c] = f"{label.strip().rstrip('s').capitalize()} {int(self.rows[r][c])}"
        run: list = []
        for r in [*self.at, 10 ** 9]:                      # a column of years, where the rows are the periods
            c = min(self.rows[r]) if r in self.rows else 0
            if run and c == run[-1][1] and r == run[-1][0] + 1 and self._yearish((r, c)) and abs(self.v[r, c] - self.v[run[-1]]) == 1:
                run.append((r, c))
                continue
            if len(run) > 1:
                for k in run:
                    self.period[k] = str(int(self.v[k]))
            run = [(r, c)] if c and (r, c) not in self.period and self._yearish((r, c)) else []

    # ---- where the header of a cell is
    def _filled(self, r: int, c: int):
        """The value a header row shows over a column, also when one title stands over several of them."""
        k = self.over.get((r, c), (r, c))
        return k if k in self.v and self.kind[k] != "n" else None

    def heads(self) -> None:
        self.header: set = set()
        for i, r in enumerate(self.at):
            row = self.rows[r]
            kinds = {c: self.kind[r, c] for c in row if not (isinstance(row[c], str) and _NOTHING.match(row[c]))}
            if "n" in kinds.values() or len(kinds) == 0:
                continue
            first = min(kinds)
            rest = [c for c in kinds if c != first] if kinds[first] == "t" else list(kinds)
            if not rest and not any(m == (r, first) for m in self.over.values()):
                # one text alone: a header only when it is over numbers and there is a label column before it
                under = self._under(i, [first])
                if not (first > 1 and under and any(c < first for q in self.at[i + 1:i + 4] for c in self.rows[q])):
                    continue
                rest = [first]
            first_of_block = i == 0 or self.at[i - 1] != r - 1 or self.at[i - 1] in self.header or len(self.rows[self.at[i - 1]]) == 1
            if any(kinds.get(c) == "p" for c in rest) and len([c for c in rest if kinds[c] == "p"]) * 2 >= len(rest) and not (first in rest and len(rest) == 1 and first == 1):
                self.header.add(r)
            elif first_of_block and (self._under(i, rest) or any(m[0] == r for m in self.over.values()) and self._under(i, range(first, max(kinds) + 8))):
                self.header.add(r)

    def _under(self, i: int, cols) -> bool:
        """Numbers stand below in one of these columns, before the next block of headers."""
        for q in self.at[i + 1:i + 7]:
            if any(self.kind.get((q, c)) == "n" for c in cols):
                return True
        return False

    def stack(self, r: int, c: int) -> list:
        """The header cells over a cell, the outer one first."""
        seen = 0
        for h in reversed(self._head_rows[:bisect_left(self._head_rows, r)]):
            k = self._filled(h, c)
            if k is None:
                if len(self.rows[h]) > 2 and seen == 0:
                    return []                              # another table begins here, without this column
                continue
            out = [k]
            up = h - 1
            while up in self.header:
                k2 = self._filled(up, c) or self._centred(up, h, c)
                if k2 and k2 not in out:
                    out.insert(0, k2)
                up -= 1
            return out
        return []

    def _centred(self, up: int, h: int, c: int):
        """A title typed over the first of its columns only: "Base" over 2026 2027, then "High" over 2026 2027 again."""
        ps = [self.period.get((h, x)) for x in self.rows[h]]
        if len(ps) == len(set(ps) - {None}):
            return None
        left = [x for x in self.rows[up] if x <= c and self.kind[up, x] == "t"]
        own = [x for x in self.rows[h] if (h, x) in self.period]
        return (up, max(left)) if left and own and max(left) >= min(own) else None


def _refs(formula: str, sheet: str) -> list[tuple[str, str]]:
    return [(a or b or sheet, col + n) for a, b, col, n in _REF.findall(re.sub(r'"[^"]*"', "", formula))]


def _quotient(formula: str) -> tuple[str, str] | None:
    """The two sides of a formula that is one division."""
    f = formula.lstrip("=+ ")
    m = re.fullmatch(r"(?i)IF(?:ERROR)?\((.*)\)", f)
    if m:
        args, depth, at = [], 0, 0
        for i, ch in enumerate(m.group(1)):
            depth += (ch == "(") - (ch == ")")
            if ch in ",;" and depth == 0:
                args.append(m.group(1)[at:i])
                at = i + 1
        args.append(m.group(1)[at:])
        f = next((a for a in args if _quotient("=" + a)), args[0]) if f.upper().startswith("IF(") else args[0]
    depth, cut = 0, -1
    for i, ch in enumerate(f):
        depth += (ch == "(") - (ch == ")")
        if depth == 0:
            if ch == "/":
                cut = i if cut < 0 else -2
            elif ch in "*+-" and i:
                return None
    return (f[:cut], f[cut + 1:]) if cut > 0 else None


def _read(sh: _Sheet, file: str) -> list[dict]:
    from openpyxl.utils.cell import coordinate_to_tuple
    sh.heads()
    sh._head_rows = sorted(sh.header)
    ws = sh.ws
    blocks: dict = {}                                      # row -> number of the run of rows without a gap
    n = 0
    for i, r in enumerate(sh.at):
        n += i > 0 and r != sh.at[i - 1] + 1
        blocks[r] = n
    first_n = next((r for r in sh.at if any(sh.kind[r, c] == "n" for c in sh.rows[r])), 0)
    titles = [str(next(iter(sh.rows[r].values()))) for r in sh.at if r < first_n and r not in sh.header and len(sh.rows[r]) == 1][:5]
    title_unit = next((u for t in titles if (u := U.parse_unit(t, loose=True)) and u not in ("%", "x")), "")

    def text(k):
        return str(sh.v[k]) if k else ""

    def head_text(h: int, c: int) -> str:
        return text(sh._filled(h, c)) if h else ""

    def last_head(r: int) -> int:
        i = bisect_left(sh._head_rows, r)
        return sh._head_rows[i - 1] if i else 0

    @lru_cache(maxsize=None)
    def section_of(r: int) -> str:
        for q in reversed(sh.at[:bisect_left(sh.at, r)]):
            if q in sh.header and len(sh.rows[q]) > 1:
                return ""
            if len(sh.rows[q]) == 1 and sh.kind[q, min(sh.rows[q])] == "t":
                return text((q, min(sh.rows[q])))
        return ""

    by_block: dict = defaultdict(list)
    for r in sh.at:
        by_block[blocks[r]].append(r)

    @lru_cache(maxsize=None)
    def alone(b: int) -> bool:
        return all(sum(sh.kind[q, x] == "n" for x in sh.rows[q]) <= 1 for q in by_block[b])

    @lru_cache(maxsize=None)
    def filled(h: int, b: int) -> int:
        """How many columns under this header hold numbers in this run of rows."""
        return sum(1 for x in sh.rows[h] if any(q > h and sh.kind.get((q, x)) == "n" for q in by_block[b]))

    # the columns that hold the names of the rows, for each run of rows
    label_cols: dict = {}
    over_rows: dict = defaultdict(list)
    for (q, c) in sh.over:
        over_rows[q].append(c)
    for b in by_block:
        rs = [r for r in by_block[b] if any(sh.kind[r, c] == "n" for c in sh.rows[r])]
        got: Counter = Counter()
        for r in rs:
            for c in {*sh.rows[r], *over_rows[r]}:
                k = sh.over.get((r, c), (r, c))
                if sh.kind.get(k) == "t" and not U.parse_unit(sh.v[k]) and not _ASSUMED_CELL.match(text(k)) and not _NOTHING.match(text(k)):
                    h = head_text(last_head(r), c)
                    if not (h and (_UNIT_HEAD.match(h) or _NOTE_HEAD.match(h))):
                        got[c] += 1
        label_cols[b] = {c for c, k in got.items() if k >= max(1, .5 * len(rs))}

    # which way a table under a text header lies: are its columns the quantities, or the cases?
    lies: dict = {}

    def columns_are_names(h: int, r0: int) -> bool:
        key = (h, blocks.get(r0))
        if key in lies:
            return lies[key]
        cols = [c for c in sh.rows[h] if sh._filled(h, c) and any(sh.kind.get((q, c)) == "n" for q in sh.at if q > h)]
        rs = [r for r in by_block[blocks[r0]] if r > h and any(sh.kind.get((r, c)) == "n" for c in cols)]
        cls = lambda k: (U.format_unit(sh.fmt.get(k))[0] or "") if sh.kind.get(k) == "n" else None  # noqa: E731
        by_col = [{cls((r, c)) for r in rs} - {None} for c in cols]
        by_row = [{cls((r, c)) for c in cols} - {None} for r in rs]
        in_head = sum(bool(U.label_unit(head_text(h, c))[1]) for c in cols)
        corner = head_text(h, min(sh.rows[h])) if sh.rows[h] else ""
        same_row = same_col = 0
        for r in rs:
            for c in cols:
                f = sh.f.get((r, c))
                for s, a in _refs(f, sh.title) if f else ():
                    if s == sh.title:
                        rr, cc = coordinate_to_tuple(a)
                        same_row += rr == r and cc != c
                        same_col += cc == c and rr != r
        if _CASE_HEAD.match(corner) or in_head >= 2:
            out = True
        elif len(cols) < 2 or len(rs) < 2:
            out = False
        elif all(len(x) <= 1 for x in by_col) and any(len(x) > 1 for x in by_row):
            out = True
        elif any(len(x) > 1 for x in by_col):
            out = False
        else:
            out = same_row > 2 * same_col
        lies[key] = out
        return out

    figs = []
    for (r, c) in sorted(k for k in sh.v if sh.kind[k] == "n"):
        row = sh.rows[r]
        v, fmt, formula = float(sh.v[r, c]), sh.fmt.get((r, c)) or "General", sh.f.get((r, c), "")
        # ---- the names around it
        left = [x for x in range(c - 1, 0, -1) if sh.kind.get(sh.over.get((r, x), (r, x))) == "t" and x in label_cols[blocks[r]]]
        run: list = []
        for x in left:
            if run and x != run[-1] - 1:
                break
            k = sh.over.get((r, x), (r, x))
            if not run or text(k) != run_text[-1]:
                run.append(x)
                run_text = [text(sh.over.get((r, y), (r, y))) for y in run]
        labels = [text(sh.over.get((r, x), (r, x))) for x in run]
        labels = list(dict.fromkeys(labels))
        if not labels and not left:                        # a label in this row only
            x = next((x for x in range(c - 1, 0, -1) if sh.kind.get((r, x)) == "t" and not U.parse_unit(sh.v[r, x])), 0)
            labels = [text((r, x))] if x else []
        row_period = next((sh.period[r, x] for x in range(c - 1, 0, -1) if (r, x) in sh.period), "")
        stack = sh.stack(r, c)
        ps = [sh.period[k] for k in stack if k in sh.period]
        heads = [text(k) for k in stack if k not in sh.period]
        if len(ps) > 1 and not U.year_of(ps[-1]) and U.year_of(ps[0]):
            ps = [f"{ps[-1]} {ps[0]}"]
        origin = [h for h in heads if _ORIGIN_HEAD.match(h)]
        h = last_head(r)
        corner = head_text(h, min(sh.rows[h])) if h and min(sh.rows[h]) < c else ""
        section = section_of(r)
        # one column of values in a run of its own does not belong to the first year of the table above it
        if ps and h and blocks.get(h) != blocks[r]:
            if alone(blocks[r]) and sum((h, x) in sh.period for x in sh.rows[h]) > 1:
                ps, stack = [], []
        name = case = when = col_head = ""
        axis = grid = listed = False
        if row_period and heads and not ps:
            name, when, case, listed = heads[-1], row_period, ", ".join([*reversed(labels), *heads[:-1]]), True
        elif labels:
            name, when = labels[0], ps[-1] if ps else ""
            plain = [x for x in heads if not (_ORIGIN_HEAD.match(x) and ps)]
            if ps:
                case = ", ".join(plain)
            elif plain and columns_are_names(h, r):
                name, case, listed = plain[-1], ", ".join([*reversed(labels), *plain[:-1]]), True
            elif plain:
                case, col_head = (", ".join(plain), "") if filled(h, blocks[r]) > 1 else ("", plain[-1])
            if not when and row_period:
                when = row_period
        elif heads:
            name, when, case = heads[-1], row_period or (ps[-1] if ps else ""), ", ".join(heads[:-1])
            if _INDEX_HEAD.match(name):
                continue
        else:                                              # a grid with numbers on both sides, or a number that nothing names
            r0, c0 = r, c
            while (r0 - 1, c) in sh.v and sh.kind[r0 - 1, c] == "n":
                r0 -= 1
            while (r, c0 - 1) in sh.v and sh.kind[r, c0 - 1] == "n":
                c0 -= 1
            name = section or (titles[-1] if titles else "")
            if not name or not (r0 < r or c0 < c):
                continue
            grid = True
            if r0 < r and c0 < c and (r0, c0) not in sh.v or r0 < r and c0 < c and sh.kind[r0, c0] == "t":
                case = f"{_plain(sh.v[r, c0], sh.fmt.get((r, c0)))}, {_plain(sh.v[r0, c], sh.fmt.get((r0, c)))}"
            else:
                axis = True
        full = name
        name, name_unit = U.label_unit(name)
        across = {a for s_, a in _refs(formula, sh.title) if s_ == sh.title} if formula else set()
        if (case or when) and labels and not listed and h and len({re.sub(r"\d", "", a) for a in across}) > 1:
            if sum(sh.kind[r, x] == "n" for x in row) == 1 and filled(h, blocks[r]) > 1:
                when, case = "", ""                        # one total over all the columns belongs to none of them
        if name and U.parse_unit(name) and (heads or section):
            name = heads[-1] if heads and heads[-1] != full else section
        if not name:
            continue
        # ---- the unit
        unit, places, div = U.format_unit(fmt)
        unit_cell = next((u for x in row if x not in run and sh.kind[r, x] == "t" and (u := U.parse_unit(sh.v[r, x]))), "")
        head_unit = next((u for x in reversed(heads) if (u := U.label_unit(x)[1] or U.parse_unit(x))), "")
        said = unit_cell or name_unit or head_unit
        cur, scale = U.parts(unit)
        value, points, counted = v / div, False, False
        if unit in ("%", "x", "bps"):
            pass
        elif said and not U.money(said):
            unit, points = said, said == "%"
        elif said:
            c2, s2 = U.parts(said)
            unit = U.make(c2 or cur, s2 if scale == 1.0 else scale)
        elif _COUNT.search(name) and not cur and not grid:
            counted = True
        elif _TIMES.search(name) and abs(v) < 1000 and not grid:
            unit = "x"
        elif _SHARE.search(name) and not cur and abs(v) <= 1.5 and not grid:
            unit = "%"
        elif not cur and not grid and (q := _quotient(formula)) and _REF.search(q[1]) and _REF.search(q[0]) and abs(v) < 1000 and not _PER.search(name):
            unit = "x"
        elif scale == 1.0:
            near = U.parse_unit(section, loose=True) if section else ""
            wide = near if U.money(near) and near else U.parse_unit(corner) or U.parse_unit(corner, loose=True) or title_unit or U.parse_unit(sh.title, loose=True)
            if U.money(wide):
                c2, s2 = U.parts(wide)
                unit = U.make(cur or c2, 1.0 if _PER.search(name) else s2)
        if axis and unit not in ("%", "x"):
            unit = ""
        # ---- reported, worked out or assumed
        beside = [(x, text((r, x))) for x in row if x not in run and x != c and sh.kind[r, x] == "t" and not U.parse_unit(sh.v[r, x])]
        src = next((t for x, t in beside if _SOURCE_HEAD.match(head_text(h, x))), "")
        note = src or next((t for x, t in beside if x > c and len(t) > 3 and not _ASSUMED_CELL.match(t) and not _REPORTED.fullmatch(t)), "")
        link = getattr(ws.cell(r, c).hyperlink, "target", None) if not src else None
        fig = {"id": f"{sh.title}!{_col(c)}{r}", "file": file, "name": name, "case": case, "date": when, "value": value, "unit": unit,
               "format": "0" if not places else "0." + "0" * places, "from": "worked out", "source": note or link or "", "sheet": sh.title, "cell": f"{_col(c)}{r}"}
        if points:
            fig["points"] = True
        if counted:
            fig["counted"] = True
        if fmt in ("General", "@", ""):
            fig["format"] = _free(value * (100 if unit == "%" else 1), unit, bool(formula))
        if m := re.search(r"(?<!\d)(?:FY|CY|FYE )?(?:19|20)\d\d(?:[/\u2013-](?:20)?\d\d)?(?:[AEFBP]\b)?(?!\d)", U.western(full)):
            fig["date"] = U.period(m.group(0)) or when
        if section:
            fig["section"] = section
        if col_head and not U.parse_unit(col_head):
            fig["column"] = col_head
        if axis:
            fig["axis"] = True
        if ws.sheet_state != "visible" or getattr(ws.row_dimensions.get(r), "hidden", False) or _hidden_col(ws, c):
            fig["hidden"] = True
        if m := _LINK.match(formula):
            fig["link"] = f"{m.group(1) or m.group(2) or sh.title}!{m.group(3)}{m.group(4)}"
        if formula:
            fig["formula"] = formula
        else:
            here = [t for _, t in beside] + [full, *origin, *heads]
            around = [section, corner, sh.title, *titles]
            says = next((t for t in here if _ASSUMED_CELL.match(t) or _ASSUMED.search(t)), "")
            real = next((t for t in here if _REPORTED.search(t)), "") or (when if re.search(r"(?i)\d(?:A| actual)$", when) else "")
            if says or not real and not note and (says := next((t for t in around if _ASSUMED.search(t)), "")):
                fig["from"], fig["mark"] = "assumed", says[:120]
            elif real or note or link:
                fig["from"] = "reported"
            elif re.search(r"(?i)\d(?:E|F|B|P)$", when):
                fig["from"] = "assumed"
            elif listed:
                fig["from"] = "reported"                   # a list somebody entered
            else:
                fig["from"] = "typed"                      # settled when the whole workbook is known
        figs.append(fig)
        if len(figs) >= MOST:
            break
    _points(figs)
    return figs


def _hidden_col(ws, c: int) -> bool:
    if not hasattr(ws, "_c1_hidden"):
        out = set()
        for d in ws.column_dimensions.values():
            if d.hidden:
                out |= set(range(d.min or 0, (d.max or 0) + 1))
        ws._c1_hidden = out
    return c in ws._c1_hidden


def _points(figs: list[dict]) -> None:
    """A percentage typed as 8 is 0.08. A sheet that types them so types all of them so: 0.5 beside 8 is half a percent."""
    own = [f for f in figs if f.get("points")]
    if any(abs(f["value"]) > 1.5 for f in own):
        for f in own:
            f["value"] = f["value"] / 100
            f["format"] = _free(f["value"] * 100, "%") if f["format"] == "0" else f["format"]
    else:
        for f in own:
            f.pop("points")
            f["format"] = _free(f["value"] * 100, "%") if f["format"] in ("0", "0.00") else f["format"]


def _free(v: float, unit: str, worked: bool = False) -> str:
    """Places for a cell without a number format: what a person would write."""
    v = abs(v)
    if unit == "x":
        return "0.0" if abs(v * 10 - round(v * 10)) < 1e-9 else "0.00"
    for n in range(2 if worked and v >= 1 else 3):
        if abs(v * 10 ** n - round(v * 10 ** n)) < 1e-9 * max(1.0, v * 10 ** n):
            return "0" if n == 0 else "0." + "0" * n
    return "0" if v >= 1000 else "0.0" if v >= (1 if worked else 10) or unit == "%" else "0.00"


def _plain(v, fmt) -> str:
    if not _Sheet.number(v):
        return str(v)
    unit, places, div = U.format_unit(fmt)
    return f"{v * 100:.{places}f}%" if unit == "%" else f"{v / div:,.{places}f}{'x' if unit == 'x' else ''}" if places else f"{v / div:,.6g}"


# ---- one workbook ----------------------------------------------------------------------------------------------------------
def _figures(wb, values: dict, file: str, shown=None) -> list[dict]:
    figs: list[dict] = []
    formulas: list[str] = []
    used: set = set()                                      # the cells the formulas run on
    for ws in wb.worksheets:
        try:
            sh = _Sheet(ws, values, shown[ws.title] if shown is not None else None)
            formulas += [f for f in sh.f.values() if re.search(r"[A-Za-z_]{3,}", f)]
            for f in sh.f.values():
                used |= {f"{s}!{a}" for s, a in _refs(f, ws.title)} | _ranges(f, ws.title)
            figs += _read(sh, file)
        except Exception as e:  # noqa: BLE001 - one odd sheet does not cost the figures of the others
            from meshpool_harness.core.swallowed import swallowed
            swallowed(e, "engines.sheets.book._read")
        if len(figs) >= MOST:
            break
    for name, d in getattr(wb, "defined_names", {}).items():       # a formula may run on a cell by its name
        if (m := _LINK.match("=" + str(getattr(d, "attr_text", "") or ""))) and any(name in f for f in formulas):
            used.add(f"{m.group(1) or m.group(2)}!{m.group(3)}{m.group(4)}")
    _same_layout(figs)
    by = {f["id"]: f for f in figs}
    for f in figs:
        if f["from"] == "typed":                           # no word about it: the model runs on it, or it is data somebody entered
            f["from"] = "assumed" if f["id"] in used and not _past(f["date"]) else "reported"
    for f in figs:
        seen, end = set(), f
        while end.get("link") in by and end["id"] not in seen:
            seen.add(end["id"])
            end = by[end["link"]]
        if end is not f:
            f["from"], f["source"] = end["from"], f["source"] or end["source"]
            f["root"] = end["id"]
            if end.get("mark"):
                f["mark"] = end["mark"]
            if f["unit"] != end["unit"] and end["unit"] and (not f["unit"] or not U.money(end["unit"])):
                f["unit"], f["value"] = end["unit"], f["value"] / 100 if end.get("points") else f["value"]
    _inherit(figs, by)
    return figs


def _inherit(figs: list[dict], by: dict) -> None:
    """A figure worked out from amounts in $m is in $m, also on a sheet that does not say so."""
    todo = [f for f in figs if f["from"] == "worked out" and not f["unit"] and not f.get("counted") and not f.get("axis")]
    for _ in range(4):
        left = []
        for f in todo:
            test = re.search(r"[<>=]|\b(?:AND|OR|COUNT\w*|MATCH|ROW|YEAR)\(", f["formula"][1:]) and not re.search(r"(?i)\bIF\(", f["formula"])
            if test or re.search(r",\s*[01]\s*,\s*[01]\s*\)$", f["formula"]) or _quotient(f["formula"]):
                continue
            refs = [by[x] for s, a in _refs(f["formula"], f["sheet"]) if (x := f"{s}!{a}") in by] or []
            refs += [by[x] for x in _ranges(f["formula"], f["sheet"]) if x in by]
            got = {x["unit"] for x in refs if x["unit"] and U.money(x["unit"])}
            if len(got) == 1:
                f["unit"] = got.pop()
                if _PER.search(f["name"]):
                    f["unit"] = U.make(U.parts(f["unit"])[0], 1.0)
            else:
                left.append(f)
        if len(left) == len(todo):
            break
        todo = left


def _ranges(formula: str, sheet: str) -> set[str]:
    out = set()
    for a, b, c1, r1, c2, r2 in re.findall(r"(?:(?:'([^']+)'|([A-Za-z_\u00c0-\u06ff][\w.]*))!)?\$?([A-Z]{1,3})\$?(\d+):\$?([A-Z]{1,3})\$?(\d+)", formula):
        from openpyxl.utils import column_index_from_string as ci
        lo, hi, top, end = ci(c1), ci(c2), int(r1), int(r2)
        if (hi - lo + 1) * (end - top + 1) <= 5000:
            out |= {f"{a or b or sheet}!{_col(c)}{r}" for c in range(lo, hi + 1) for r in range(top, end + 1)}
    return out


def _past(when: str) -> bool:
    import time
    y, part = U.key(when) if when else (0, "")
    now = time.localtime()
    return bool(y) and (y < now.tm_year or y == now.tm_year and part.startswith("m") and int(part[1:]) < now.tm_mon)


def _same_layout(figs: list[dict]) -> None:
    """Sheets with the same rows in the same places are one model in several cases ("Base case", "Downside case") or periods."""
    sheets: dict = defaultdict(set)
    for f in figs:
        sheets[f["sheet"]].add((f["cell"], words(f["name"])))
    left = [s for s in sheets if len({n for _, n in sheets[s]}) >= 3]
    while left:
        s = left.pop(0)
        twins = [t for t in left if len(sheets[s] & sheets[t]) >= .7 * max(len(sheets[s]), len(sheets[t]))]
        left = [t for t in left if t not in twins]
        for f in figs if twins else ():
            if f["sheet"] in (s, *twins):
                p = U.period(f["sheet"])
                if p and not f["date"]:
                    f["date"] = p
                elif not p:
                    f["case"] = f["sheet"] + (f", {f['case']}" if f["case"] else "")


def build(path, recalc: bool = True) -> list[dict]:
    """Every figure of a workbook. The file itself is never written to: formulas without a stored result are calculated in a copy."""
    p = Path(path)
    try:
        if p.suffix.lower() not in (".xlsx", ".xlsm") or p.stat().st_size > 25 * 1024 * 1024:
            return []
        import warnings

        from openpyxl import load_workbook
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            wb, shown = load_workbook(str(p)), load_workbook(str(p), data_only=True)
        values: dict = {}
        if recalc:
            from meshpool_harness import xl_values
            values = xl_values.values(p) or {}
        return _figures(wb, values, p.name, shown)
    except Exception as e:  # noqa: BLE001 - a file that does not open is told by its own check
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "engines.sheets.book.build")
        return []
