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
import time
from bisect import bisect_left
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

from engines.sheets import dims as D
from engines.sheets import units as U
from engines.sheets.vocab import Words, brackets, cut, digits

MOST_ROWS, MOST_COLS, MOST = 2000, 90, 20_000
# what a cell or a header says about the figures beside it
_ASSUMED = Words("assum*; judgement(s); judgment(s); estimated by us; estimate by us; placeholder; illustrative; not disclosed; hypoth\u00e8se(s); hypothese(s); *\u0627\u0641\u062a\u0631\u0627\u0636*; *\u0641\u0631\u0636\u064a*")
_ASSUMED_CELL = Words("assum*; input (assumed); inputs (assumed); stress(ed); scenario; case; judgement; judgment; estimate; hypoth\u00e8se; hypothese; \u0627\u0641\u062a\u0631\u0627\u0636*; \u0641\u0631\u0636\u064a\u0629")
_REPORTED = Words("reported; actual(s); audited; annual report; filing(s); 10-k; 10-q; term sheet; agreement; contract; publi\u00e9*; r\u00e9alis\u00e9(s); r\u00e9el*; audit\u00e9*; *\u0641\u0639\u0644\u064a*; *\u0645\u062f\u0642\u0642*; *\u0627\u0644\u062a\u0642\u0631\u064a\u0631 \u0627\u0644\u0633\u0646\u0648\u064a*")
_ORIGIN_HEAD = Words("actual(s); audited; reported; forecast; projected; projection(s); budget; estimate(s); r\u00e9alis\u00e9(s); r\u00e9el; pr\u00e9vision*; \u0641\u0639\u0644\u064a; \u062a\u0642\u062f\u064a\u0631\u064a")
_UNIT_HEAD = Words("unit(s); uom; unit\u00e9(s); measure; \u0627\u0644\u0648\u062d\u062f\u0629; \u0648\u062d\u062f\u0629")
_SOURCES = "source(s); basis; reference(s); ref(s); \u0627\u0644\u0645\u0635\u062f\u0631"
_SOURCE_HEAD = Words(_SOURCES)
_NOTE_HEAD = Words(_SOURCES + "; note(s); comment(s); link(s); description; rationale; type; status; remark(s); commentaire(s); \u0645\u0644\u0627\u062d\u0638\u0627\u062a; \u0627\u0644\u0646\u0648\u0639")
_INDEX_HEAD = Words("#; no; no.; n\u00b0; no; id; row; line; year number")
_CASE_HEAD = Words("case(s); scenario(s); sc\u00e9nario(s); cas; \u0627\u0644\u062d\u0627\u0644\u0629; \u0627\u0644\u0633\u064a\u0646\u0627\u0631\u064a\u0648")
_YEAR_HEAD = Words("year(s); yr(s); period(s); fy; ann\u00e9e(s); exercice(s); month; quarter; \u0627\u0644\u0633\u0646\u0629; \u0633\u0646\u0629; \u0627\u0644\u0639\u0627\u0645")
_COMPARED = Words("change; difference; variance; delta; \u0394; vs; versus; \u00e9cart; \u0627\u0644\u0641\u0631\u0642; \u0627\u0644\u062a\u063a\u064a\u0631")
_ENDING = Words("fiscal; financial; calendar; end; ended; ending")
_NOTHING = Words("n/a; na; n/m; nm; n.a.; n.a; n.m.; n.m; nil; none; tbc; tbd")
# what a figure is measured in when the sheet does not say: a multiple, a share, a count
_TIMES = Words("dscr; icr; fccr; moic; tvpi; dpi; cover(age); multiple(s); leverage; times; turn(s); current ratio; quick ratio; *\u0645\u0636\u0627\u0639\u0641*; "
               + "; ".join(f"{a}/{b}" for a in ("debt", "ev", "price", "p") for b in ("ebitda", "ebit", "sales", "e", "book", "equity")))
_SHARE = Words("irr; xirr; ltv; ltc; wacc; margin(s); growth; yield(s); rate(s); probabilit*; roe; roic; roa; occupancy; churn; haircut; shock; discount; premium; percent*; weight(s); taux; marge(s); croissance; rendement; "
               "*\u0646\u0633\u0628\u0629*; *\u0645\u0639\u062f\u0644*; *\u0647\u0627\u0645\u0634*; *\u0646\u0645\u0648*")
_COUNT = Words("day(s); month(s); year(s); selector; switch; flag; check(s); toggle; beta")
_NUMBER_OF = Words("number; count; headcount; fte(s); nombre; effectif(s); *\u0639\u062f\u062f*")          # whatever stands beside it, this is a count
_THINGS = Words("shares; units; employees; rooms; stores; sites")
_PEOPLE = Words("staff; people; persons; workers; workforce; customers; subscribers; patients; salari\u00e9(s); \u0645\u0648\u0638\u0641*")
_OF = Words("of; to; from; for; per; by; with; on; and; de; des; du; par; pour")
_RATE_OF = Words("rate(s); fx; spot; exchange; taux; cours; kurs; wechselkurs; *\u0635\u0631\u0641*")          # beside a column of currencies: a price of one in another
_PER = Words("per share*; per unit*; per room*; per sq*; /share*; share price; price per; par action; nav/s*; \u0644\u0644\u0633\u0647\u0645")
_SPAN = Words("day(s); week(s); month(s); quarter(s); year(s); jour(s); mois; ans; ann\u00e9e(s)")


def _empty_text(t: str) -> bool:
    return not any(c.isalnum() for c in t) or bool(_NOTHING.whole(t))


def _counts(name: str) -> bool:
    """A name of how many there are of something, or of a switch: "Rooms", "Number of staff", "Case (1 = base)", "Include tax (1 yes, 0 no)".
    What is about people or things in money is none: "Cost of stores"."""
    for _, _, x in brackets(name):
        ps = [w for w, _, _ in cut(x)]
        if ps[:1] in (["0"], ["1"]) and (ps[1:2] == ["="] or {"0", "1"} & set(ps[1:])):
            return True
    if _COUNT.find(name) or _NUMBER_OF.find(name):
        return True
    return _THINGS.find(name) is not None and not U.AMOUNT.find(name)


def _people(name: str) -> bool:
    """ "Full-time staff", "Staff at year end": how many there are, or what they are paid. "Staff costs" and "Payments to staff" are money."""
    who = _PEOPLE.find(name)
    if not who or U.AMOUNT.find(name) or _OF.find(name[:who.start]):
        return False
    after = next((w for w, a, _ in cut(name) if a >= who.end), "")
    return not after.isalpha() or after in ("at", "in", "employed")


def _spans(name: str) -> bool:
    """A length of time: "Days in the year", not "Price per day"."""
    return any(name[:h.start].lower().split()[-1:] not in (["per"], ["a"], ["an"], ["each"]) for h in _SPAN.all(name))


def _after_year(when: str, *ends: str) -> bool:
    """ "2025A", "FY2026 actual": the letter or the word after the digits of a period."""
    return any(when.lower().endswith(e) and digits(when[:-len(e)][-1:]) for e in ends)


def told(fig: dict) -> bool:
    """The workbook itself calls this figure an assumption."""
    return fig.get("from") == "assumed" and bool(fig.get("mark"))


@lru_cache(maxsize=50000)
def words(t) -> str:
    """A label to compare: lower case, no signs, no unit in brackets."""
    t = U.label_unit(U.western(t).lower())[0] if t else ""
    return " ".join("".join(c if c.isalnum() or c in "_%/&+." else " " for c in t).replace(" . ", " ").split())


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
        return self.number(v) and float(v).is_integer() and 1950 <= v <= 2100 and not any(c in str(self.fmt.get(k) or "") for c in "%$\u20ac\u00a3,.")

    def _periods(self) -> None:
        from datetime import date
        for k, v in self.v.items():
            if isinstance(v, date) or isinstance(v, str):
                name, unit = U.label_unit(v) if isinstance(v, str) and len(v) < 40 else ("", "")
                if p := U.period(v) or (U.period(name) if U.money(unit) else ""):          # "2026 \u00a3k" is a year
                    self.period[k] = p
        for r in self.at:                                  # a row of years
            cs = [c for c, v in self.rows[r].items() if self.number(v)]
            if not cs or any((r, c) in self.period for c in cs):
                continue
            first = next(iter(self.rows[r].values()))
            label = first if isinstance(first, str) else ""
            vals = [self.rows[r][c] for c in cs]
            step = {round(b - a, 6) for a, b in zip(vals, vals[1:])}
            again = [i for i, v in enumerate(vals) if v == vals[0]]             # 2026 2027 2028, 2026 2027 2028: under two cases
            turn = len(again) > 1 and all(vals[i:j] == vals[:again[1]] for i, j in zip(again, [*again[1:], len(vals)])) and all(b - a == 1 for a, b in zip(vals[:again[1]], vals[1:again[1]]))
            if all(self._yearish((r, c)) for c in cs) and (len(cs) > 1 and (step == {1} or turn) or len(cs) == 1 and (not label or _YEAR_HEAD.whole(_ENDING.without(label)) or U.parse_unit(label)) and min(self.rows[r]) < cs[0]
                                                           and any((q, cs[0]) in self.v for q in (r + 1, r + 2))):
                for c in cs:
                    self.period[r, c] = str(int(self.rows[r][c]))
            elif len(cs) > 1 and step == {1} and _YEAR_HEAD.whole(_ENDING.without(label)):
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
            kinds = {c: self.kind[r, c] for c in row if not (isinstance(row[c], str) and _empty_text(row[c]))}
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
    return [(s, x) for s, a, b in D.refs(formula, sheet) for x in ((a,) if a == b else (a, b))]


def _link(formula: str, sheet: str) -> str:
    """The cell that a formula only repeats: "Inputs!B2" of =Inputs!$B$2."""
    toks = D.tokens(formula) if formula else None
    return next((f"{s}!{a}" for s, a, b in D.refs(formula, sheet) if a == b), "") if toks and len(toks) == 1 and toks[0][0] == "ref" else ""


def _quotient(formula: str) -> tuple[str, str] | None:
    """The two sides of a formula that is one division."""
    f = formula.lstrip("=+ ")
    if f.upper().startswith(("IF(", "IFERROR(")) and f.endswith(")"):
        inner = f[f.index("(") + 1:-1]
        args, depth, at = [], 0, 0
        for i, ch in enumerate(inner):
            depth += (ch == "(") - (ch == ")")
            if ch in ",;" and depth == 0:
                args.append(inner[at:i])
                at = i + 1
        args.append(inner[at:])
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

    @lru_cache(maxsize=None)
    def wide_of(section: str, corner: str, cur: str) -> str:
        """The unit that the section, the corner of the table, the title or the name of the sheet gives, money or a counted thing with a scale."""
        for u in (U.parse_unit(section, loose=True), U.label_unit(corner)[1], U.parse_unit(corner), U.parse_unit(corner, loose=True), title_unit, U.parse_unit(sh.title, loose=True)):
            if u and (U.money(u) or U.size(u) > 1 and not cur):
                return u
        return U.told_last(sh.title)

    def headed(heads: list, wide: str) -> str:
        """The same for one column, whose heading may end in a currency. Dollars in a sheet of \u00a3m have a size that nobody knows."""
        last = next((u for x in reversed(heads) if (u := U.told_last(x))), "")
        if not last or not U.money(wide) or U.size(last) > 1:
            return last or wide
        return wide if U.parts(wide)[0] in ("", U.parts(last)[0]) else "" if U.size(wide) > 1 else last

    def text(k):
        return str(sh.v[k]) if k else ""

    def head_text(h: int, c: int) -> str:
        return text(sh._filled(h, c)) if h else ""

    def last_head(r: int) -> int:
        i = bisect_left(sh._head_rows, r)
        return sh._head_rows[i - 1] if i else 0

    def corner_of(h: int, c: int) -> str:
        """What stands left of the headers: "$m" over the names of the rows, in the last row of headers or in one right above it."""
        while sh.kind[h, min(sh.rows[h])] == "p" and h - 1 in sh.header:
            h -= 1
        return head_text(h, min(sh.rows[h])) if min(sh.rows[h]) < c else ""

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

    @lru_cache(maxsize=None)
    def year_column(b: int, c: int) -> bool:
        ks = [(q, c) for q in by_block[b] if sh.kind.get((q, c)) == "n"]
        return len(ks) > 1 and all(sh._yearish(k) for k in ks)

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
                if sh.kind.get(k) == "t" and not U.parse_unit(sh.v[k]) and not _ASSUMED_CELL.whole(text(k)) and not _empty_text(text(k)):
                    h = head_text(last_head(r), c)
                    if not (h and (_UNIT_HEAD.whole(h) or _NOTE_HEAD.starts(h))):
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
        if _CASE_HEAD.whole(corner) or in_head >= 2:
            out = True
        elif len(cols) < 2 or len(rs) < 2:
            out = False
        elif all(len(x) <= 1 for x in by_col) and any(len(x) > 1 for x in by_row):
            out = True
        elif any(_COMPARED.find(head_text(h, c)) for c in cols) and not any((r, x) in sh.period for r in rs for x in sh.rows[r]):
            out = False                                    # "Model, Market, Change": one quantity a row, seen from two sides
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
        origin = [h for h in heads if _ORIGIN_HEAD.whole(h)]
        h = last_head(r)
        corner = corner_of(h, c) if h else ""
        section = section_of(r)
        # one column of values in a run of its own does not belong to the first year of the table above it
        if h and blocks.get(h) != blocks[r]:
            if ps and alone(blocks[r]) and sum((h, x) in sh.period for x in sh.rows[h]) > 1:
                ps, stack = [], []
            elif not ps and labels and alone(blocks[r]) and filled(h, blocks[h]) > 1 and columns_are_names(h, h + 1):
                stack, heads, origin = [], [], []          # nor does "Discount rate  10%" below a list of cases belong to their first column
        name = case = when = col_head = ""
        axis = grid = listed = False
        if row_period and heads and not ps:
            name, when, case, listed = heads[-1], row_period, ", ".join([*reversed(labels), *heads[:-1]]), True
        elif labels:
            name, when = labels[0], ps[-1] if ps else ""
            plain = [x for x in heads if not (_ORIGIN_HEAD.whole(x) and ps)]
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
            if not any(c.isalnum() for c in name) or _INDEX_HEAD.whole(name):
                continue
        else:                                              # a grid with numbers on both sides, or a number that nothing names
            r0, c0 = r, c
            while (r0 - 1, c) in sh.v and sh.kind[r0 - 1, c] == "n":
                r0 -= 1
            while (r, c0 - 1) in sh.v and sh.kind[r, c0 - 1] == "n":
                c0 -= 1
            name = section or (titles[-1] if titles else "")
            if not name or not (r0 < r or c0 < c or sh.kind.get((r, c + 1)) == "n" or sh.kind.get((r + 1, c)) == "n"):
                continue
            grid = True
            if r0 < r and c0 < c and (r0, c0) not in sh.v or r0 < r and c0 < c and sh.kind[r0, c0] == "t":
                case = f"{_plain(sh.v[r, c0], sh.fmt.get((r, c0)))}, {_plain(sh.v[r0, c], sh.fmt.get((r0, c)))}"
            else:
                axis = True
        full = name
        name, name_unit = U.label_unit(name)
        across = {a for s_, a in _refs(formula, sh.title) if s_ == sh.title} if formula else set()
        if (case or when) and labels and not listed and h and len({a.rstrip("0123456789") for a in across}) > 1:
            if sum(sh.kind[r, x] == "n" for x in row) == 1 and filled(h, blocks[r]) > 1:
                when, case = "", ""                        # one total over all the columns belongs to none of them
        exchange = _exchange(name)
        if name and (u := U.parse_unit(name)) and (heads or section) and not exchange and (U.money(u) or u in ("%", "x", "bps")):      # "Rooms" is a name
            name = heads[-1] if heads and heads[-1] != full else section
        if not name:
            continue
        # ---- the unit
        unit, places, div = U.format_unit(fmt)
        unit_cell = next((u for x in row if x not in run and sh.kind[r, x] == "t" and (u := U.parse_unit(sh.v[r, x]))), "")
        head_unit = next((u for x in reversed([text(k) for k in stack]) if (u := U.label_unit(x)[1] or U.parse_unit(x))), "")
        said = unit_cell or name_unit or head_unit
        thing = U.format_thing(fmt)
        coin, unsure = "", False                           # a column of currencies: "Currency | Balance (m)" with GBP in it
        if U.money(unit_cell) and U.size(unit_cell) == 1 and (at_ := next(x for x in row if x not in run and sh.kind[r, x] == "t" and U.parse_unit(sh.v[r, x]))) and head_text(h, at_) and not _UNIT_HEAD.whole(head_text(h, at_)) \
                and not U.parse_unit(head_text(h, at_)):
            coin, told_ = U.parts(unit_cell)[0], name_unit or head_unit
            if U.money(told_):
                said = told_ if U.parts(told_)[0] else U.make(coin, U.size(told_))
            elif told_:
                said = told_
            elif unit == "%":
                said = ""
            elif _RATE_OF.find(name) and (any(U.currency(w)[0] for w in name.split()) or any(abs(sh.v[q, c]) > 1.5 for q in by_block[blocks[r]] if sh.kind.get((q, c)) == "n") or not _SHARE.find(name)):
                exchange, said = True, ""
            elif _counts(name) or _people(name) or _TIMES.find(name) or _SHARE.find(name) or U.parts(unit)[0]:
                said = ""
            else:
                c3, s3 = U.parts(wide_of(section, corner, ""))
                said, unsure = U.make(coin, s3) if c3 in ("", coin) else "", c3 not in ("", coin) and s3 > 1
                said = said or ("" if unsure else unit_cell)
        own = "" if unit_cell else next((text((r, x)) for x in row if x not in run and x != c and sh.kind[r, x] == "t" and _UNIT_HEAD.whole(head_text(h, x))
                                         and not _empty_text(sh.v[r, x]) and text((r, x)) not in labels), "")
        exchange = exchange or _exchange(own)
        maybe = ""
        if own:
            thing, said = thing or _people(own) or _NUMBER_OF.find(own) is not None, ""
        elif said and said == head_unit and _NUMBER_OF.find(name) and not U.parts(unit)[0] and all(not U.label_unit(x)[0].strip() or U.parse_unit(x) for x in heads):
            thing, said = "in number", ""                  # "Number of staff" under "2026 \u00a3k"
        each = _per_one(name) or any(U.rate(t) for t in (*(text((r, x)) for x in row if x not in run and sh.kind[r, x] == "t" and U.parse_unit(sh.v[r, x])), full, *heads))
        cur, scale = U.parts(unit)
        value, points, counted, unsaid = v / div, False, False, None
        if said and not U.money(said) and unit not in ("%", "x", "bps"):
            unit, points = said, said == "%"
        elif unit in ("%", "x", "bps") or unit and not U.money(unit):
            pass
        elif thing and not cur:
            unit, counted = "", True
        elif exchange or unsure or own and not cur:        # the sheet gives a unit, one that nobody here knows: it is not the money of the heading
            unit = ""
        elif said:
            c2, s2 = U.parts(said)
            unit = U.make(c2 or cur, s2 if scale == 1.0 else scale)
        elif _counts(name) and not cur and not grid:
            counted, unsaid = True, (cur, headed(heads, wide_of(section, corner, cur)))
        elif _people(name) and v >= 0 and not cur and not grid:
            unit, maybe = "", _by_sheet(False, cur, headed(heads, wide_of(section, corner, cur)))
        elif _TIMES.find(name) and abs(v) < 1000 and not grid:
            unit = "x"
        elif _SHARE.find(name) and not cur and abs(v) <= 1.5 and not grid:
            unit = "%"
        elif scale == 1.0:
            wide = headed(heads, wide_of(section, corner, cur))
            unsaid = (cur, wide)                           # its formula may say more than its sheet: _worked_out
            unit = _by_sheet(each, cur, wide)
            if not cur and not grid and (q := _quotient(formula)) and D.refs(q[1]) and D.refs(q[0]) and abs(v) < 1000 and not each \
                    and not (U.money(wide) and "," in fmt):
                unit = "x"
        if axis and unit not in ("%", "x"):
            unit = ""
        if unit and not said and not cur and U.money(unit) and not when and sh._yearish((r, c)) and year_column(blocks[r], c):
            unit, unsaid = "", None                        # "Founded  2019  12.5" in a sheet of \u00a3m
        # ---- reported, worked out or assumed
        beside = [(x, text((r, x))) for x in row if x not in run and x != c and sh.kind[r, x] == "t" and not U.parse_unit(sh.v[r, x])]
        src = next((t for x, t in beside if _SOURCE_HEAD.starts(head_text(h, x))), "")
        note = src or next((t for x, t in beside if x > c and len(t) > 3 and not _ASSUMED_CELL.whole(t) and not _REPORTED.whole(t)), "")
        link = getattr(ws.cell(r, c).hyperlink, "target", None) if not src else None
        fig = {"id": f"{sh.title}!{_col(c)}{r}", "file": file, "name": name, "case": case, "date": when, "value": value, "unit": unit,
               "format": "0" if not places else "0." + "0" * places, "from": "worked out", "source": note or link or "", "sheet": sh.title, "cell": f"{_col(c)}{r}"}
        if points:
            fig["points"] = True
        if counted:
            fig["counted"] = True
        if maybe and U.money(maybe):
            fig["maybe"] = maybe
        if exchange:
            fig["exchange"] = True
        if each:
            fig["each"] = True
        if unsaid and formula and not axis:
            fig["unsaid"] = unsaid
        if fmt in ("General", "@", ""):
            fig["free"] = True
            fig["format"] = _free(value * (100 if unit == "%" else 1), unit, bool(formula))
        if m := next((d for d in U.dates(full) if d[2] in ("year", "span", "month", "day")), None):
            fig["date"] = U.period(m[3]) or when
        if section:
            fig["section"] = section
        if col_head and not U.parse_unit(col_head):
            fig["column"] = col_head
        if axis:
            fig["axis"] = True
        if grid and not axis:
            fig["grid"] = True
        if ws.sheet_state != "visible" or getattr(ws.row_dimensions.get(r), "hidden", False) or _hidden_col(ws, c):
            fig["hidden"] = True
        if link_ := _link(formula, sh.title):
            fig["link"] = link_
        if formula:
            fig["formula"] = formula
        else:
            here = [t for _, t in beside] + [full, *origin, *heads]
            around = [section, corner, sh.title, *titles]
            says = next((t for t in here if _ASSUMED_CELL.whole(t) or _ASSUMED.find(t)), "")
            when = fig["date"]
            real = next((t for t in here if _REPORTED.find(t)), "") or (when if _after_year(when, "a", " actual") else "")
            if says or not real and not note and not _past(when) and (says := next((t for t in around if _ASSUMED.find(t)), "")):
                fig["from"], fig["mark"] = "assumed", says[:120]
            elif real or note or link:
                fig["from"] = "reported"
            elif _after_year(when, "e", "f", "b", "p"):
                fig["from"] = "assumed"
            elif listed:
                fig["from"] = "reported"                   # a list somebody entered
            else:
                fig["from"] = "typed"                      # settled when the whole workbook is known
        figs.append(fig)
        if len(figs) >= MOST:
            break
    _points(figs)
    rows: dict = defaultdict(list)                         # 412.6 beside 301 in one row is 301.0
    for f in figs:
        if f.pop("free", False):
            rows[f["name"], f["unit"], digits(f["cell"])].append(f)
    for row in rows.values():
        widest = max((f["format"] for f in row), key=len)
        for f in row:
            f["format"] = widest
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
            formulas += sh.f.values()
            for f in sh.f.values():
                used |= {f"{s}!{a}" for s, a in _refs(f, ws.title)} | _ranges(f, ws.title)
            figs += _read(sh, file)
        except Exception as e:  # noqa: BLE001 - one odd sheet does not cost the figures of the others
            from meshpool_harness.core.swallowed import swallowed
            swallowed(e, "engines.sheets.book._read")
        if len(figs) >= MOST:
            break
    for name, d in getattr(wb, "defined_names", {}).items():       # a formula may run on a cell by its name
        if (at := _link("=" + str(getattr(d, "attr_text", "") or ""), "")) and any(name in f for f in formulas):
            used.add(at)
    _same_layout(figs)
    by = {f["id"]: f for f in figs}
    for f in figs:
        if f["from"] == "typed":                           # no word about it: the model runs on it, or it is data somebody entered
            f["from"] = "assumed" if f["id"] in used and not _past(f["date"]) else "reported"
    _people_or_pay(figs, by)
    _worked_out(figs, by)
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


def _per_one(name: str) -> bool:
    return _PER.find(name) is not None or U.rate(name)


def _exchange(name: str) -> bool:
    """ "Pounds per euro", "USD/EGP": the price of one currency in another, a plain number."""
    name = name or ""
    for a, y, how in U.per(name)[:1]:
        one = name[:a].split()[-1:] if "each" not in name[a:y].lower() else []
        other = next((name[y:i] for i in range(y, len(name)) if name[i] in ",(:;"), name[y:]).strip()
        return bool(one) and len(other.split()) <= 2 and bool(U.currency(one[0].strip("("))[0] and U.currency(other)[0])
    return False


def _by_sheet(each: bool, cur: str, wide: str) -> str:
    """The unit a sheet gives a figure that has none of its own."""
    if not U.money(wide):
        return cur or wide
    c2, s2 = U.parts(wide)
    return U.make(cur or c2, 1.0 if each else s2)


def _worked_out(figs: list[dict], by: dict) -> None:
    """A figure whose unit nobody says has the unit of what it is worked out from: pounds a case by cases are pounds, pounds by pounds are a multiple."""
    memo: dict = {}

    def dim(f: dict) -> D.Dim | None:
        if f["id"] in memo:
            return memo[f["id"]]
        memo[f["id"]] = None                               # a circle ends here
        u = f["unit"]
        x = _of(f) if f.get("formula") and ("unsaid" in f or f.get("counted")) else None
        if x is None and "unsaid" not in f or not f.get("formula"):
            if f.get("exchange"):
                x = D.Dim(cur=D.OTHER)
            elif u in ("%", "x", "bps") or u and U.TIME.whole(u):
                x = D.PLAIN
            elif f.get("counted") or u and u in U.SUFFIX.values() and _counts(f["name"]):
                x = D.PLAIN if _spans(f["name"]) else D.Dim(count=1, scale=U.parts(u)[1])
            elif u and U.parts(u)[0]:
                c, s = U.parts(u)
                x = D.Dim(1, -1 if f.get("each") else 0, s, c)
            elif u and not U.money(u):
                x = D.Dim(count=1, scale=U.size(u), of=u)
        elif x is None and U.money(u) and U.parts(u)[0]:
            x = D.Dim(1, -1 if f.get("each") else 0, U.parts(u)[1], U.parts(u)[0])
        memo[f["id"]] = x
        return x

    def _of(f: dict) -> D.Dim | None:
        def cell(t: str) -> str:
            return next(f"{s}!{a}" for s, a in _refs(t, f["sheet"]))
        return D.of(f["formula"], lambda t: dim(by[k]) if (k := cell(t)) in by else None, lambda t: [dim(by[k]) for k in sorted(_ranges(t, f["sheet"])) if k in by])

    for f in figs:
        if "unsaid" in f:
            cur, wide = f["unsaid"]
            x = _of(f)
            if x and x.lit is None:
                c = cur or U.parts(wide)[0] or x.cur
                if x.money == 1:
                    f.pop("counted", None)
                if (x.money, x.count) == (1, 0):
                    f["unit"] = _by_sheet(False, cur, wide) if U.money(wide) else U.make(c, x.scale) if c and x.scale in U.SUFFIX else f["unit"]
                elif (x.money, x.count) == (1, -1) and c and round(x.scale, 9) in U.SUFFIX:
                    f["unit"] = U.make(c, round(x.scale, 9))
                elif (x.money, x.count) == (0, 1) and not f.get("counted"):
                    f["unit"] = x.of if not x.of or U.size(x.of) == x.scale else ""
                    f["counted"] = not f["unit"]
                elif not x.money and not x.count and not cur and not f.get("counted"):
                    f["unit"] = "x" if _quotient(f["formula"]) else ""
    for f in figs:
        f.pop("unsaid", None)


def _people_or_pay(figs: list[dict], by: dict) -> None:
    """ "Staff" in a sheet of money: summed with money it is money, else it is how many there are."""
    for f in figs:
        toks = (D.tokens(f["formula"]) or []) if f.get("formula") else []
        if all(k in ("ref", "op") and t not in ("*", "/", "^") or k == "fn" and t.upper() == "SUM" for k, t in toks if t not in ("(", ")", ",")):
            refs = [by[k] for k in {f"{s}!{a}" for s, a in _refs(f["formula"], f["sheet"])} | _ranges(f["formula"], f["sheet"]) if k in by] if toks else []
            if any("maybe" not in x and U.money(x["unit"]) for x in refs):
                for x in refs:
                    x["unit"] = x.pop("maybe", x["unit"])
    for f in figs:
        if f.pop("maybe", ""):
            f["counted"] = True


def _inherit(figs: list[dict], by: dict) -> None:
    """A figure worked out from amounts in $m is in $m, also on a sheet that does not say so."""
    todo = [f for f in figs if f["from"] == "worked out" and not f["unit"] and not f.get("counted") and not f.get("axis")]
    for _ in range(4):
        left = []
        for f in todo:
            toks = D.tokens(f["formula"]) or []
            fns = {t.upper() for k, t in toks if k == "fn"}
            test = "IF" not in fns and (any(k == "op" and t in ("<", ">", "=", "<=", ">=", "<>") for k, t in toks) or fns & {"AND", "OR", "MATCH", "ROW", "YEAR"} or any(x.startswith("COUNT") for x in fns))
            if test or f["formula"].replace(" ", "").endswith((",0,1)", ",1,0)", ",0,0)", ",1,1)")) or _quotient(f["formula"]):
                continue
            refs = [by[x] for s, a in _refs(f["formula"], f["sheet"]) if (x := f"{s}!{a}") in by] or []
            refs += [by[x] for x in _ranges(f["formula"], f["sheet"]) if x in by]
            got = {x["unit"] for x in refs if x["unit"] and U.money(x["unit"])}
            if len(got) == 1:
                f["unit"] = got.pop()
                if f.get("each"):
                    f["unit"] = U.make(U.parts(f["unit"])[0], 1.0)
            else:
                left.append(f)
        if len(left) == len(todo):
            break
        todo = left


def _ranges(formula: str, sheet: str) -> set[str]:
    out = set()
    from openpyxl.utils.cell import range_boundaries
    for where, a, b in D.refs(formula, sheet):
        if a != b:
            lo, top, hi, end = range_boundaries(f"{a}:{b}")
            if (hi - lo + 1) * (end - top + 1) <= 5000:
                out |= {f"{where}!{_col(c)}{r}" for c in range(lo, hi + 1) for r in range(top, end + 1)}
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
            wb = load_workbook(str(p))
            worked = any(c.data_type == "f" for ws in wb.worksheets for row in ws.iter_rows(max_row=min(ws.max_row or 0, MOST_ROWS), max_col=min(ws.max_column or 0, MOST_COLS)) for c in row)
            shown = load_workbook(str(p), data_only=True) if worked else None      # a list without a formula shows what it holds
        values: dict = {}
        if recalc and worked:
            from meshpool_harness import xl_values
            values = xl_values.values(p) or {}
        return _figures(wb, values, p.name, shown)
    except Exception as e:  # noqa: BLE001 - a file that does not open is told by its own check
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "engines.sheets.book.build")
        return []


# ---- a figure as it is written ------------------------------------------------------------------------------------------------
def _figs(book) -> list[dict]:
    if isinstance(book, _Refs):
        return book.figs
    return book if isinstance(book, list) else list((book or {}).get("figures") or [])


def _round(v: float, places: int) -> str:
    """The digits of a figure, rounded as Excel does: half away from zero, on the fifteen digits it keeps."""
    from decimal import ROUND_HALF_UP, Decimal
    return f"{Decimal(f'{abs(v):.15g}').quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP):f}"


def _write(v: float, places: int, sep: bool = True) -> str:
    whole, dot, rest = _round(v, places).partition(".")
    t = (f"{int(whole):,}" if sep else whole) + dot + rest
    return ("-" if v < 0 and digits(t).strip("0") else "") + t


def written_in(text: str) -> str:
    """How a text writes its figures: "en" 1,234.5, "fr" 1 234,5, "de" 1.234,5, "ar", "ar\u0661" with Arabic digits. What the text itself writes
    decides; a text without a figure of its own is known by its letters."""
    t = REF.sub(" ", str(text or ""))
    letters = [c for c in t if c.isalpha()]
    if sum("\u0600" <= c <= "\u06ff" for c in letters) * 2 > len(letters):
        return "ar\u0661" if any("\u0660" <= c <= "\u0669" for c in t) else "ar"
    from engines.sheets import said as S
    point, comma, dots = S.marks(t)
    ws = t.lower().replace("\u2019", "'").split()
    umlaut = sum(any(c in "\u00e4\u00f6\u00fc\u00df" for c in w) for w in ws)
    odd = umlaut + sum(w.strip("(\u00ab\"")[:2] in ("d'", "l'") or any("\u00e0" <= c <= "\u017f" and c not in "\u00e4\u00f6\u00fc\u00df" for c in w) for w in ws)
    if point > comma or not comma and not dots and (odd < 2 or odd * 20 < len(ws)) or not comma and odd * 20 < len(ws):
        return "en"
    return "de" if dots or umlaut * 2 > odd else "fr"


_LOCAL = {"fr": {1e3: "k", 1e6: "M", 1e9: "Md"}, "de": {1e3: "Tsd. ", 1e6: "Mio. ", 1e9: "Mrd. "},
          "ar": {1e3: "\u0623\u0644\u0641 ", 1e6: "\u0645\u0644\u064a\u0648\u0646 ", 1e9: "\u0645\u0644\u064a\u0627\u0631 "}}
_AR_MONEY = {"EGP": "\u062c\u0646\u064a\u0647", "SAR": "\u0631\u064a\u0627\u0644", "AED": "\u062f\u0631\u0647\u0645", "$": "\u062f\u0648\u0644\u0627\u0631", "\u20ac": "\u064a\u0648\u0631\u0648",
             "\u00a3": "\u062c\u0646\u064a\u0647 \u0625\u0633\u062a\u0631\u0644\u064a\u0646\u064a"}


def _local(t: str, style: str) -> str:
    """The digits of 1,234.5 as the language of the text writes them."""
    if style == "ar\u0661":
        return t.replace(",", "\u066c").replace(".", "\u066b").translate(str.maketrans("0123456789", "\u0660\u0661\u0662\u0663\u0664\u0665\u0666\u0667\u0668\u0669"))
    return t if style in ("en", "ar") else t.replace(",", "\x00").replace(".", ",").replace("\x00", "." if style == "de" else "\u00a0")


def show(fig: dict, known: str | None = None, style: str = "en") -> str:
    """The figure with its unit: "$412.6m", "0.88x", "8.0%". known: the unit its table gives already, "" for a cell of a table that gives none.
    style: how the text writes figures (written_in): "412,6 M$" in French."""
    v, unit, places = float(fig["value"]), fig.get("unit") or "", len(str(fig.get("format") or "0").partition(".")[2])
    if unit == "%":
        t = _local(_write(v * 100, places), style)
        return t if known == "%" else t + ("\u00a0%" if style in ("fr", "de") else "%")
    if unit in ("x", "bps"):
        return _local(_write(v, places), style) + ("" if known == unit else "x" if unit == "x" else " bps")
    if unit and U.money(unit):
        cur, scale = U.parts(unit)
        if known and U.money(known) and (U.parts(known)[0] in (cur, "") or not cur):
            to = U.parts(known)[1] if U.parts(known)[1] > 1 or scale == 1 else scale
            x = v * scale / to
            return _local(_write(x, places if to == scale else 1 if abs(x) >= 1 else 2), style)
        if scale == 1.0 and abs(v) >= 1e6 and known is None:   # 412,600,000 in a sentence is 412.6 million
            scale = 1e9 if abs(v) >= 1e9 else 1e6
            v, places = v / scale, 1
        t = _write(abs(v), places)
        minus = "-" if v < 0 and float(t.replace(",", "")) else ""
        if style != "en" and cur and scale in (1.0, 1e3, 1e6, 1e9):
            big = _LOCAL[style[:2]].get(scale, "")
            return minus + _local(t, style) + (" " if style[:2] == "ar" else "\u00a0") + big + (_AR_MONEY.get(cur, cur) if style[:2] == "ar" else ("\u00a0" if big and len(cur) > 1 and big[-1:] != " " else "") + cur)
        lead = cur + (" " if len(cur) > 1 else "")
        return minus + lead + _local(t, style) + U.SUFFIX.get(scale, "")
    t = _local(_write(v, places, sep="year" not in fig["name"].lower().split() or abs(v) >= 2200), style)
    return t + (f" {unit}" if unit and known is None else "")


def label(fig: dict) -> str:
    """The name to refer to it with: "Exit equity | Rents fall 30%"."""
    return " | ".join(x for x in (U.label_unit(fig["name"])[0], fig.get("case") or "", fig.get("date") or "") if x)


# ---- references ------------------------------------------------------------------------------------------------------------------
REF = re.compile(r"\{\{\s*([^{}\n]{1,160}?)\s*\}\}")
_AFTER = Words("%; x; bps; bn; mn; m; k; million(s); billion; thousand; milliard(s)")


def _address(ref: str) -> tuple[str, str, str, str] | None:
    """("Model.xlsx", "Plan", "B", "5") of [Model.xlsx]Plan!$B$5."""
    left, sep, cell = ref.rpartition("!")
    cell = cell.replace("$", "").upper()
    col = cell.rstrip("0123456789")
    if not sep or not 1 <= len(col) <= 3 or not col.isascii() or not col.isalpha() or col == cell:
        return None
    left = left.strip("'")
    file, sep, sheet = left[1:].partition("]") if left.startswith("[") else ("", "", left)
    return file.strip(), sheet.strip().strip("'"), col, cell[len(col):]


def _currency_before(t: str) -> int:
    """Where a currency begins that a text ends with: the writer typed it, and the figure brings its own; -1 when there is none."""
    sign = next((x for x in ("US$", "$", "\u20ac", "\u00a3") if t.endswith(x)), "")
    word = t.removesuffix(" ")
    if not sign and word[-3:] in {"USD", "EUR", "GBP", *U._CODES} and not word[-4:-3].isalnum():
        return len(word) - 3
    return len(t) - len(sign) if sign else -1


class _Refs:
    """The figures by address and by the words of their names: a text with 200 references looks each up and does not go through the workbook 200 times."""

    def __init__(self, book):
        self.figs = _figs(book)
        self.ids: dict = defaultdict(list)
        self.names: dict = defaultdict(list)               # a name as a whole -> its figures, a word of a name -> the figures with it
        self.word: dict = defaultdict(set)
        self.files = {f["file"].lower() for f in self.figs}
        for i, f in enumerate(self.figs):
            self.ids[f["id"].lower()].append(f)
            if f.get("axis"):
                continue
            for n in dict.fromkeys(self.fields(i)[0]):
                self.names[n].append(i)
                for w in n.split():
                    self.word[w].add(i)

    def fields(self, i: int) -> tuple:
        f = self.figs[i]
        return (words(f["name"]), words(_no_year(f["name"]))), [words(f["case"]), words(f.get("section") or ""), words(f["sheet"])], f["date"]

    def named(self, parts: list[str], loose: bool) -> list[int]:
        got: set = set()
        for p in parts:
            got |= set(self.names.get(p, ())) if not loose else set.intersection(*(self.word.get(w, set()) for w in p.split()))
        return sorted(got)

    def near(self, parts: list[str]) -> list[str]:
        """The figures that somebody may have meant."""
        from difflib import SequenceMatcher
        want, some = " ".join(parts), {w for w in " ".join(parts).split() if len(w) > 2}
        like: dict = {}
        got = []
        for i, f in enumerate(self.figs):
            if f.get("axis"):
                continue
            name = words(_no_year(f["name"]))
            if name not in like:
                like[name] = SequenceMatcher(None, parts[0], name).ratio()
            whole = words(label(f).replace("|", " "))
            if like[name] > .75 or some & set(whole.split()):      # a word in common or a slip of the pen
                got.append((like[name], len(some & set(whole.split())), -i, whole))
        best = sorted(((SequenceMatcher(None, want, whole).ratio() + .5 * r, i) for r, _, i, whole in sorted(got, reverse=True)[:400]), reverse=True)
        return [f"{label(self.figs[-i])} = {show(self.figs[-i])} ({self.figs[-i]['id']})" for r, i in best[:5] if r > .55]


def resolve(ref: str, book) -> tuple[dict | None, list[str]]:
    """(the figure, []) or (None, the nearest names)."""
    refs = book if isinstance(book, _Refs) else _Refs(book)
    figs = refs.figs
    ref = " ".join(str(ref).split())
    if at := _address(ref):
        file, sheet, col, row = at
        got = [f for f in refs.ids.get(f"{sheet}!{col}{row}".lower(), ()) if not file or f["file"].lower() == file.lower()]
        if len({f["file"] for f in got}) == 1:
            return got[0], []
        if got:
            return None, [f"[{f['file']}]{f['id']} = {label(f)}, {show(f)}" for f in got]
        same = [f for f in figs if f["sheet"].lower() == sheet.lower()]
        near = sorted(same, key=lambda f: (abs(int(digits(f["cell"])) - int(row)), f["cell"]))[:4]
        return None, [f"{f['id']} = {label(f)}, {show(f)}" for f in near]
    parts = [words(p) for p in ref.split("|") if words(p)]
    file = next((p.strip().lower() for p in ref.split("|") if p.strip().lower() in refs.files), "")
    parts = [p for p in parts if p != words(file)] if file else parts
    if not parts:
        return None, []

    def fits(p: str, vals, loose: bool) -> bool:
        have = [v for v in vals if v]
        return p in have or loose and any(set(p.split()) <= set(v.split()) for v in have)

    for loose in (False, True):
        got = []
        for f_ in refs.named(parts, loose):
            f = figs[f_]
            if file and f["file"].lower() != file:
                continue
            names, rest, when = refs.fields(f_)
            for i, p in enumerate(parts):
                if not fits(p, names, loose):
                    continue
                others = parts[:i] + parts[i + 1:]
                if all(fits(o, rest, loose) or when and U.period(o) and U.same_period(o, when) for o in others):
                    got.append(f)
                    break
        if got:
            exact = [f for f in got if words(f["name"]) in parts]
            got = exact or got
            bare = [f for f in got if (not f["case"] or words(f["case"]) in parts) and (not f["date"] or any(U.period(p) for p in parts) or f["date"] in f["name"])]
            got = bare or got
            seen = [f for f in got if not f.get("hidden")] or got
            if len({(show(f), f["unit"]) for f in seen}) == 1:
                return next((f for f in seen if not f.get("link")), seen[0]), []
            return None, [f"{label(f)} = {show(f)} ({f['id']})" for f in _spread(seen, 6)]
    return None, refs.near(parts)


def _spread(figs: list[dict], n: int) -> list[dict]:
    return figs if len(figs) <= n else [figs[round(i * (len(figs) - 1) / (n - 1))] for i in range(n)]


@lru_cache(maxsize=50000)
def _no_year(name: str) -> str:
    return " ".join(U.undated(name).split()).strip(" ,-") or name


def fill(text: str, book, style: str = "") -> tuple[str, list[dict], list[dict]]:
    """Every {{reference}} replaced by its figure, with the unit and the places of the workbook. In a Markdown table a unit the header or the row
    gives already is not written again. style: how the file writes figures, when the text is only a part of it. A name nobody knows stays as it is and comes back in `unknown` with the near ones."""
    text = str(text or "")
    figs = _figs(book)
    if "{{" not in text or not figs:
        return text, [], []
    out, used, unknown, long = [], [], [], 0
    style = style or written_in(text)
    refs = book if isinstance(book, _Refs) else _Refs(figs)
    lines = text.split("\n")
    head: list[str] = []
    chart = False                                          # in a block of JSON, a chart or an exhibit: a value there is a bare number
    for n, line in enumerate(lines):
        if line.lstrip().startswith("```"):
            chart = not chart and next((x.strip()[:1] in ("[", "{") for x in lines[n + 1:] if x.strip()), False)
        cells = _cells(line) if line.lstrip().startswith("|") else None
        if cells is None:
            head = []
        elif not head:
            head = cells
        done, at = "", 0
        for m in REF.finditer(line):
            fig, near = resolve(m.group(1), refs)
            if fig is None:
                if not (m.group(1)[0].isalpha() and set(m.group(1)) & {"_", "."} and m.group(1).isascii() and all(x.isalnum() for x in m.group(1).replace("_", ".").split("."))):       # {{client_name}} is a field of somebody's template
                    unknown.append({"said": m.group(1), "near": near})
                continue
            known = None
            if cells is not None:
                c = line[:m.start()].replace("\\|", "").count("|") - (0 if not line.lstrip().startswith("|") else 1)
                c -= sum(x.group(0).count("|") for x in REF.finditer(line[:m.start()]))
                alone = REF.sub("", cells[c]).strip(" *_") == "" if 0 <= c < len(cells) else False
                given = [cells[0] if c else "", head[c] if c < len(head) else "", head[0] if head else ""]
                known = next((u for t in given if (u := U.label_unit(REF.sub("", t))[1] or U.parse_unit(REF.sub("", t)))), "") if alone else None
            say = show(fig, known, style)
            before = done + line[at:m.start()]
            if chart and (before.rstrip()[-1:] or ",") in ":,[":
                say = _write(float(fig["value"]) * (100 if fig.get("unit") == "%" else 1), len(str(fig.get("format") or "0").partition(".")[2]), False)
            after = line[m.end():]
            if known is None or known == "":
                b = _currency_before(before)
                if b >= 0 and U.parts(fig.get("unit") or "")[0] and known is None:
                    before = before[:b] + ("" if style == "en" or not before[:b] or before[b - 1:b].isspace() else " ")
                a = _AFTER.starts(after)
                if style != "en" and known is None and (own := U._CS.match(after.lstrip("\u00a0 "))) and (own.group("c") or own.group("c2")) and U.parts(fig.get("unit") or "")[0]:
                    after = after.lstrip("\u00a0 ")[own.end():]           # "{{Revenue}} k\u20ac": the figure brings its own
                elif a and after[:a.start] in ("", " ") and say.endswith(("%", "x", "bps", "k", "m", "bn")):
                    after = after[a.end:]
            start = long + len(before)
            done = before + say
            at = len(line) - len(after)
            used.append({"id": fig["id"], "file": fig["file"], "text": say, "at": start, **({"drawn": True} if chart else {})})
        out.append(done + line[at:])
        long += len(out[-1]) + 1
    text = "\n".join(out)
    for u in used:
        u["before"], u["after"] = text[max(0, u["at"] - 80):u["at"]], text[u["at"] + len(u["text"]):u["at"] + len(u["text"]) + 60]
    return text, used, unknown


def _cells(line: str) -> list[str]:
    s = REF.sub(lambda m: m.group(0).replace("|", "\x00"), line.strip()).strip("|")
    return [c.replace("\x00", "|").replace("\x01", "\\|").strip() for c in s.replace("\\|", "\x01").split("|")]


def unknown_note(unknown: list[dict]) -> str:
    """What the writer gets back for a reference nobody knows."""
    rows = [f"- {{{{{u['said']}}}}}: " + ("which one? " if len(u["near"]) > 1 and any(u["said"].lower() in n.lower() for n in u["near"]) else "not in the figure book. Near it: " if u["near"] else "not in the figure book, and nothing like it")
            + "; ".join(u["near"]) for u in unknown[:12]]
    return "These references name no single figure of the workbook:\n" + "\n".join(rows) + "\nWrite {{Sheet!Cell}} or {{Name | case | year}} as given here; a field that somebody fills in later is {{like_this}}."


def a_field(said: str) -> bool:
    """Is {{this}} a field that somebody fills in later: {{client_name}}, {{ name | upper }}? A name in words is a figure, or a mistake."""
    name, _, last = (x.strip() for x in said.rpartition("|"))
    return last.isascii() and last.islower() and last.isidentifier() and (not name or name.isidentifier())


def _ours(said: str, near) -> bool:
    """Is it certain that {{this}} was meant as a figure? In a file that a script wrote, {{Client contact}} may be a field of somebody's template."""
    return bool(near) or _address(said) is not None or "|" in said and not a_field(said)


def open_refs(text: str, book, sure: bool = False, keep=()) -> list[dict]:
    """The references in a text that name no single figure: [{"said", "near"}]. sure: only those that were certainly meant as one. keep: names that stay."""
    out: list[dict] = []
    refs = book if isinstance(book, _Refs) else _Refs(book)
    for m in REF.finditer(str(text or "")):
        fig, near = resolve(m.group(1), refs)
        if fig is None and m.group(1) not in keep and (_ours(m.group(1), near) or not sure and not a_field(m.group(1))):
            out.append({"said": m.group(1), "near": near})
    return out


def left_open(text: str, book, sure: bool = False, keep=()) -> tuple[str, list[dict]]:
    """The text without the sentences that hold a reference nobody can fill, and those references. In a table the cell is a dash."""
    from engines.sheets import said as S
    out, gone, code = [], [], False
    refs = book if isinstance(book, _Refs) else _Refs(book) if "{{" in str(text or "") else None
    for line in str(text or "").split("\n"):
        code ^= line.lstrip().startswith("```")
        bad = [] if code or "{{" not in line else open_refs(line, refs, sure, keep)
        if not bad:
            out.append(line)
            continue
        gone += bad
        said = {b["said"] for b in bad}
        if line.lstrip().startswith("|"):
            out.append(REF.sub(lambda m: "\u2013" if m.group(1) in said else m.group(0), line))
            continue
        n = next((i for i, c in enumerate(line) if c.isalnum() or c in "{*_\"'\u201c(`[$"), 0)          # "- ", "## ", "> " stay
        keep_ = [line[n:][a:b] for a, b in S._sentences(line[n:]) if not any(m.group(1) in said for m in REF.finditer(line[n:][a:b]))]
        if keep_:
            out.append(line[:n] + " ".join(keep_))
    return "\n".join(out), gone


def settle(path, book, write: bool = True) -> tuple[list[dict], list[dict], list[str]]:
    """The references that a script wrote into a file: each becomes its figure, and the sentence of one that names none goes. ->
    (what was put in, what could not be, the fields of a template that stay)."""
    from engines.sheets import said as S
    p, figs = Path(path), _Refs(book)
    if p.suffix.lower() in (".md", ".txt", ".html", ".htm"):
        old = p.read_text(encoding="utf-8")
        if "{{" not in old:
            return [], [], []
        text, used, _ = fill(old, figs)
        text, gone = left_open(text, figs, True)
        if write and text != old:
            from meshpool_harness import fsio
            fsio.atomic_write_text(p, text)
        return used, gone, [m.group(1) for m in REF.finditer(text)]
    doc = S.open_file(p)
    pls = S.places(p, doc, whole=True)
    used, gone, done = [], [], False
    style = written_in(_all_text(p, pls)) if any("{{" in x.text for x in pls) else "en"
    for x in pls:
        if x.value is not None or "{{" not in x.text:
            continue
        bad = open_refs(x.text, figs, True)
        said = {b["said"] for b in bad}
        gone += bad
        alone = x.table is not None and not REF.sub("", x.text).strip()
        jobs = [(m.start(), m.end(), fig) for m in REF.finditer(x.text) if m.group(1) not in said and (fig := resolve(m.group(1), figs)[0])]
        drop = [(m.start(), m.end()) for m in REF.finditer(x.text) if m.group(1) in said] if x.table is not None else \
            [(a, b + len(x.text[b:]) - len(x.text[b:].lstrip())) for a, b in S._sentences(x.text) if any(m.group(1) in said for m in REF.finditer(x.text[a:b]))]
        for a, b, fig in sorted([(a, b, None) for a, b in drop] + [j for j in jobs if not any(a <= j[0] < b for a, b in drop)], key=lambda j: -j[0]):
            _splice(x.nodes, a, b, show(fig, x.unit if alone else None, style) if fig else "\u2013" if x.table is not None else "")
            done = True
        x.text = S._joined(x.nodes)
        used += [{"id": f["id"], "file": f["file"], "text": show(f, x.unit if alone else None, style), "before": x.text[max(0, a - 80):a], "after": ""} for a, _, f in sorted(jobs, key=lambda j: j[0])]
    if done and write:
        from meshpool_harness import fsio
        S.twins(doc)
        fsio.save_office(doc, p)
    return used, gone, [n for n in raw(p) if write or n not in {b["said"] for b in gone}]


def raw(path) -> list[str]:
    """The references that still show in a file, read from every part of it as it is on disk."""
    from engines.sheets import said as S
    p = Path(path)
    t = p.read_text(encoding="utf-8", errors="replace") if p.suffix.lower() not in USERS else _all_text(p, S.places(p) if p.suffix.lower() == ".pdf" else [])
    return list(dict.fromkeys(m.group(1) for m in REF.finditer(t)))


def left_out(rows: list[tuple[str, list[dict], list[str]]], lang: str = "en") -> str:
    """For the person: which sentences went, and which fields a file still has. rows: [(name of the file, "" for the reply, open references, fields)]."""
    say = _LEFT.get(lang[:2], _LEFT["en"])
    out = []
    for f, gone, fields in rows:
        for u in list({u["said"]: u for u in gone}.values())[:3]:
            near = [n.partition(" (")[0].replace(" | ", ", ") for n in u["near"]] if len(u["near"]) > 1 and any(u["said"].lower() in n.lower() for n in u["near"]) else []
            out.append(say[0].format(f=say[4].format(f=f) if f else say[3], n=u["said"].replace(" | ", ", "), w=say[2].format(n="; ".join(near[:4])) if near else say[1]))
        if fields:
            out.append(say[5].format(f=f, n=", ".join(dict.fromkeys(fields))))
    return " ".join(out)


_LEFT = {"en": ("A sentence was left out of {f}: \u201c{n}\u201d {w}.", "names no figure of the workbook", "can be more than one figure ({n})", "this answer", "{f}", "{f} has fields to fill in: {n}. It is not finished."),
         "fr": ("Une phrase a \u00e9t\u00e9 retir\u00e9e de {f} : \u00ab {n} \u00bb {w}.", "ne d\u00e9signe aucun chiffre du classeur", "peut d\u00e9signer plusieurs chiffres ({n})", "cette r\u00e9ponse", "{f}", "{f} contient des champs \u00e0 remplir : {n}. Il n\u2019est pas termin\u00e9."),
         "ar": ("\u062d\u064f\u0630\u0641\u062a \u062c\u0645\u0644\u0629 \u0645\u0646 {f}: \u00ab{n}\u00bb {w}.", "\u0644\u0627 \u064a\u0634\u064a\u0631 \u0625\u0644\u0649 \u0631\u0642\u0645 \u0641\u064a \u0627\u0644\u0645\u0635\u0646\u0641", "\u0642\u062f \u064a\u0639\u0646\u064a \u0623\u0643\u062b\u0631 \u0645\u0646 \u0631\u0642\u0645 ({n})",
                "\u0647\u0630\u0627 \u0627\u0644\u0631\u062f", "{f}", "\u0641\u064a {f} \u062d\u0642\u0648\u0644 \u062a\u064f\u0645\u0644\u0623: {n}. \u0627\u0644\u0645\u0644\u0641 \u063a\u064a\u0631 \u0645\u0643\u062a\u0645\u0644.")}


# ---- a written figure --------------------------------------------------------------------------------------------------------------
def find(said, near, book) -> dict | None:
    """The figure of the book a written figure is, by value, unit, the words around it, case and date. None when there is none, or no telling which."""
    from engines.sheets import said as S
    got = S.mentions(str(said))
    if not got:
        return None
    return (book if isinstance(book, S.Index) else S.Index(_figs(book))).find(got[0], str(near))


def check(paths, book, sheet=None, words: str = "", root=None) -> list[dict]:
    """Findings (docs/plan/finance/shape.md, section 3) for the documents and decks in `paths`: a figure that is in no workbook, request or source; one
    beside another case or year; an assumption told as a fact. A workbook too large to read whole says nothing about a figure it may hold."""
    from engines.sheets import said as S
    if isinstance(book, dict) and any(f.get("part") for f in (book.get("files") or {}).values()):
        return []
    paths = [p for p in paths if Path(p).suffix.lower() in (".docx", ".pptx", ".pdf")]
    figs = _figs(book)
    if not paths or not figs:
        return []
    out, refs = [], None
    for p in paths:                                        # a script wrote a reference that nothing can fill: said while the writer can still put it right
        for x in S.places(p, whole=True) if Path(p).suffix.lower() != ".pdf" else ():
            for u in open_refs(x.text, (refs := refs or _Refs(figs))) if "{{" in x.text else ():
                out.append({"rule": "reference", "file": Path(p).name, "where": x.here, "said": u["said"], "should": "", "why": "names no single figure", "scope": "content",
                            "message": f"{x.here}: {{{{{u['said']}}}}} names no single figure of the workbook." + (f" Near it: {'; '.join(u['near'][:4])}." if u["near"] else "")})
    return out + S.check(paths, figs, S.Given(given(words, root, sheet)), show)


def facts(text: str, figs, texts=()) -> list[dict]:
    """For each figure of a text, in the order written: every place where it stands, the places with the same digits and another unit or scale, and what
    it can be worked out from (engines/sheets/facts.py). texts: [(name, text)] of whatever else the person gave. States this and judges nothing."""
    from engines.sheets import facts as F
    return F.facts(text, _figs(figs), texts, show)


def given(words: str, root=None, sheet=None) -> list[str]:
    """The person's words, the text of what they attached, and the terms of the job sheet."""
    from engines.review import asks as K
    out = list(K._messages(words)) if words else []
    out += [K._text_of(p) for p in K.attached(words, root)] if words else []
    for key in ("terms", "assumed", "decisions", "tasks"):
        for t in (sheet or {}).get(key) or []:
            out.append(" ".join(str(v) for v in t.values()) if isinstance(t, dict) else str(t))
    return [t for t in out if t]


# ---- the book of a chat --------------------------------------------------------------------------------------------------------------
BOOKS = (".xlsx", ".xlsm")
USERS = (".docx", ".pptx", ".pdf")


def home(chat) -> Path:
    """The chat's own folder in meshpool's data, where its job sheet is: chat is its id, or that folder itself."""
    if isinstance(chat, Path) or "/" in str(chat) or "\\" in str(chat):
        return Path(chat)
    from meshpool_harness import config as C
    return C.runs_dir() / "sessions" / str(chat)


def _empty() -> dict:
    return {"v": 1, "root": "", "files": {}, "figures": [], "used": [], "made": {}}


def load(chat) -> dict:
    if not chat:
        return _empty()
    from meshpool_harness import fsio
    try:
        d = fsio.read_json(home(chat) / "book.json")
    except (fsio.CorruptFile, OSError):
        return _empty()
    return {**_empty(), **d} if isinstance(d, dict) and isinstance(d.get("figures"), list) else _empty()


def _update(chat, fn) -> dict:
    from meshpool_harness import fsio
    p = home(chat) / "book.json"

    def change(d):
        return fn({**_empty(), **d} if isinstance(d, dict) else _empty())
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        return fsio.update_json(p, change)
    except fsio.CorruptFile:                               # half a file helps nobody: it is put aside, and the book begins again
        fsio.quarantine(p)
        return fsio.update_json(p, change)


def _key(path: Path, root) -> str:
    try:
        return path.resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return str(path.resolve())


def _path(key: str, root) -> Path:
    return Path(key) if Path(key).is_absolute() else Path(root) / key


def _sha(p: Path) -> str:
    import hashlib
    return hashlib.sha1(p.read_bytes()).hexdigest()


def _stat(p: Path) -> list:
    st = p.stat()
    return [st.st_mtime_ns, st.st_size]


def _label_key(f: dict) -> tuple:
    return (f["file"], f["sheet"], words(f.get("section") or ""), words(f["name"]), words(f["case"]), str(U.key(f["date"])) if f["date"] else "", words(f.get("column") or ""))


def _moved(old: list[dict], new: list[dict]) -> dict:
    """{old id: the figure now}. A row put in between moves the cells: the names tell where a figure went."""
    def one(figs):
        n = Counter(_label_key(f) for f in figs)
        return {_label_key(f): f for f in figs if n[_label_key(f)] == 1}
    a, b = one(old), one(new)
    by = {f["id"]: f for f in new}
    out = {}
    names = {f["sheet"] for f in new}
    gone = [f for f in old if f["sheet"] not in names]     # the sheet has another name now: the one that holds the same cells
    for sheet in {f["sheet"] for f in gone}:
        mine = {f["cell"]: _label_key(f)[2:] for f in gone if f["sheet"] == sheet}
        fits = Counter(f["sheet"] for f in new if f["sheet"] not in {x["sheet"] for x in old} and mine.get(f["cell"]) == _label_key(f)[2:])
        for to, n in fits.most_common(1):
            if 2 * n >= len(mine):
                out |= {f["id"]: by[f"{to}!{f['cell']}"] for f in gone if f["sheet"] == sheet and f"{to}!{f['cell']}" in by}
    for f in old:
        k = _label_key(f)
        if f["id"] in out:
            continue
        if a.get(k) is f and k in b:
            out[f["id"]] = b[k]
        elif f["id"] in by and (by[f["id"]]["sheet"] == f["sheet"]):
            g = by[f["id"]]
            if _label_key(g) not in a or _label_key(g) == k or a.get(_label_key(g), {}).get("id") == f["id"]:
                out[f["id"]] = g                           # the same cell, under another name or one of several of that name
    return out


def _is(figs: list[dict]) -> set[str]:
    """What a workbook is about: the names and cases of its figures, wherever they stand."""
    return {f"{words(f['name'])}|{words(f['case'])}" for f in figs}


def _same_book(old: set, new: set) -> bool:
    """A model that somebody worked on keeps most of its lines. Another one saved under the same name has its own."""
    return 2 * len(old & new) >= len(old)


def note(chat, root, paths) -> list[str]:
    """Workbooks that belong to this chat from now on. They are read (and calculated) at the next refresh(), not here. -> the ones that are new."""
    have = load(chat)["files"]
    new = [k for p in paths if (q := _path(str(p), root)).suffix.lower() in BOOKS and q.is_file() and not q.name.startswith("~$") and (k := _key(q, root)) not in have]
    if new:
        def put(d):
            d["root"] = str(root)
            for k in new:
                d["files"].setdefault(k, {})
            return d
        _update(chat, put)
    return new


def refresh(chat, root, add=None) -> list[dict]:
    """The book brought up to the workbooks as they are now, also when somebody changed one by hand. Returns what changed: [{"id", "old", "new", "name", "files"}].
    add: the workbooks of this chat; None takes those of the folder itself."""
    changes, put = _look(load(chat), root, add)
    if put:
        _update(chat, put)
    return changes


def _look(book: dict, root, add=None) -> tuple[list[dict], object]:
    """(what changed in the workbooks since the book was written, what brings a book up to them or None)."""
    root = Path(root or book["root"] or ".")
    paths = [_path(k, root) for k in book["files"]]
    if add is None and not paths:
        add = sorted(p for p in root.glob("*.xls[xm]") if not p.name.startswith(("~$", ".")))[:6]
    for p in add or []:
        p = _path(str(p), root)
        if p.suffix.lower() in BOOKS and p.is_file() and p not in paths and not p.name.startswith("~$"):
            paths.append(p)
    changes, fresh, swapped, put = [], {}, [], None
    for p in paths:
        k = _key(p, root)
        was = book["files"].get(k) or {}
        try:
            st = _stat(p)
            if was.get("stat") == st:
                continue
            sha = _sha(p)
        except OSError:
            continue                                       # moved away or open elsewhere: what is known stays
        if was.get("sha") == sha:
            fresh[k] = ({**was, "stat": st}, None, None)
            continue
        figs = build(p)
        for f in figs:
            f["file"] = k
            f.pop("formula", None)
        old = [f for f in book["figures"] if f["file"] == k]
        if not figs and old:
            continue                                       # half written, or open: the next look finds it whole
        info = {"sha": sha, "at": _now(), "stat": st, **({"part": True} if len(figs) >= MOST else {})}
        first, new = set(was.get("first") or ()), _is(figs)
        back = bool(first) and _same_book(first, new)     # the workbook the files were made from is in its place again
        other = not back and bool(old) and not _same_book(_is(old), new)
        if other or first and not back:
            info["first"] = sorted(first or _is(old))
        fresh[k] = (info, figs, None)
        if other:
            swapped.append(k)
            fresh[k] = (info, figs, {f["id"]: "" for f in old})
        elif old:
            to = {} if back else _moved(old, figs)
            used = defaultdict(list)
            for u in book["used"]:
                used[u["id"]].append(u["file"])
                if u.get("less"):
                    used[u["less"]["id"]].append(u["file"])
            for f in old:
                g = to.get(f["id"])
                if not g and not back and used.get(f["id"]):
                    changes.append({"id": f["id"], "old": show(f), "new": "", "name": label(f), "book": k, "typed": False, "files": list(dict.fromkeys(used[f["id"]]))})
                if g and (show(f) != show(g)):
                    changes.append({"id": g["id"], "old": show(f), "new": show(g), "name": label(g), "book": k, "typed": g["from"] != "worked out" and not g.get("link"),
                                    "files": list(dict.fromkeys(used.get(f["id"], [])))})
            if not back:
                fresh[k] = (info, figs, {f["id"]: to[f["id"]]["id"] if f["id"] in to else "" for f in old if f["id"] not in to or to[f["id"]]["id"] != f["id"]})
    if fresh:
        def put(d):
            d["root"] = str(root)
            for k, (info, figs, ids) in fresh.items():
                d["files"][k] = info
                if figs is None:
                    continue
                was = {f["id"]: _is([f]).pop() for f in d["figures"] if f["file"] == k}
                now = {f["id"]: _is([f]).pop() for f in figs}
                d["figures"] = [f for f in d["figures"] if f["file"] != k] + figs
                for u in [*d["used"], *(u for f in (d.get("past") or {}).values() for uses in f.values() for u in uses)]:
                    for x in (u, u.get("less") or {}):
                        if not x.get("id") or x.get("book", k) != k:
                            continue
                        if ids and x["id"] in ids:
                            new = ids[x["id"]]
                            x["gone"] = was.get(x["id"], "")
                            x["id"] = new or x["id"] + "?"       # its row is gone
                        elif x["id"].endswith("?") and not info.get("first") and now.get(x["id"][:-1]) == x.get("gone"):
                            x["id"] = x["id"][:-1]             # and here it is again
            if swapped:
                d.setdefault("news", {"changes": [], "filled": []})["other"] = swapped
            return d
    changes.sort(key=lambda c: (not c["files"], not c["typed"]))
    return changes, put


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


# ---- the files that use them ------------------------------------------------------------------------------------------------------------
def _mult(n: float, places: int, value: float) -> float | None:
    """What the figure was multiplied with to be written as n."""
    for m in (1.0, 100.0, 1e-3, 1e-6, 1e-9, 1e3, 1e6, 1e4, .01):
        if abs(abs(value) * m - n) <= .505 * 10 ** -places + 1e-9 * max(1.0, n):
            return m
    return None


_RUN = re.compile(r"[-\u2212]?\d[\d.,\u00a0\u202f ]*(?<![., \u00a0\u202f])")          # one number with its separators


def _mask(t: str) -> str:
    return _RUN.sub("0", U.western(t))


def _window(p, at: int, end: int) -> tuple[str, str]:
    """The words before and after a figure in its own sentence: what stands in the next one says nothing about it."""
    from engines.sheets import said as S
    a, b = next(((a, b) for a, b in S._sentences(p.text) if a <= at < b), (0, len(p.text)))
    return p.text[min(a, at):at], p.text[end:max(b, end)]


def _ctx(p, at: int, end: int) -> str:
    """What tells this place from the others, numbers left out: the words around it, of a cell the names of its row and column too."""
    a, b = _window(p, at, end)
    t = (_mask(a)[-40:] + "\x00" + _mask(b)[:40]).strip()
    if p.table is not None:
        return f"{t}\x00{_mask(p.row)}\x00{_mask(p.col)}"
    return t if t.strip("\x00 ") else f"{t}\x00{_mask(p.head)}"


def _nums(p, at: int, end: int, spans=(), names=None) -> list:
    """The numbers among those words as they are written: "2027" of FY2027 tells a column as well as any name. None for one that is itself a figure of
    the book, which changes with it. spans: where such figures stand in this text; names: {text of a cell: where they stand in it}."""
    def runs(t, off=0, holes=()):
        return [None if any(x < m.end() + off and m.start() + off < y for x, y in holes) else m.group(0).strip() for m in _RUN.finditer(U.western(t))]
    a, b = _window(p, at, end)
    n, k = _mask(a)[-40:].count("0"), _mask(b)[:40].count("0")
    before, after = runs(a, at - len(a), spans), runs(b, end, spans)
    out = (before[-n:] if n else []) + after[:k]
    for t in (p.row, p.col) if p.table is not None else () if out or (a + b).strip() else (p.head,):
        out += runs(t, 0, [(i + x, i + y) for cell, ss in (names or {}).items() if (i := t.find(cell)) >= 0 for x, y in ss])
    return out


def _framed(uses: list[dict], pls: list) -> list[dict]:
    """The uses with the words and numbers that tell where each stands, from the file as it is."""
    by = {p.where: p for p in pls}
    here = [(u, by[u["where"]]) for u in uses if u.get("at") is not None and not u.get("lost") and u["where"] in by]
    spans, names = defaultdict(list), defaultdict(dict)
    for u, p in here:
        spans[p.where].append((u["at"], u["at"] + len(u["text"])))
        if (t := p.text.strip()) and t != u["text"]:       # "Rents fall 30%" names a column, and holds a figure
            off = p.text.find(t)
            names[p.table if p.table is not None else p.head == p.text and "head"].setdefault(t, []).append((u["at"] - off, u["at"] - off + len(u["text"])))
    for u, p in here:
        a, b = u["at"], u["at"] + len(u["text"])
        u["around"], u["nums"] = _ctx(p, a, b), _nums(p, a, b, spans[p.where], names[p.table] if p.table is not None else names["head"])
    return uses


def _whole(text: str, s) -> tuple[int, int]:
    """Where a figure stands with its sign or its brackets: they are written anew with it."""
    a, b = s.start, s.end
    if s.neg and a and text[a - 1] in "-\u2212(" and not text[a - 2:a - 1].isalnum():
        a -= 1
    return a, b + (s.neg and "(" in text[a:b] and text[b:b + 1] == ")")


def _new_file(d: dict, k: str, uses: list[dict], sha: str, **more) -> None:
    """The record of a file as it is now, kept beside its fingerprint: Undo that puts back the file puts back the record."""
    d["used"] = [u for u in d["used"] if u["file"] != k] + uses
    d["made"][k] = {"at": 0, **(d["made"].get(k) or {}), "sha": sha, **more}
    past = d.setdefault("past", {}).setdefault(k, {})
    past.pop(sha, None)
    past[sha] = [dict(u) for u in uses]
    for old in list(past)[:-(12 if len(uses) <= 200 else 4)]:
        del past[old]


def _placed(u: dict, p, j: int | None) -> dict:
    """The use at the place where it is now. j None: the words around it are new, so it is no reference any more."""
    out = {k: v for k, v in u.items() if k not in ("mark", "key", "lost")} | {"where": p.where, **({"key": p.key} if p.key else {}), **({"mark": p.mark} if p.mark else {})}
    return {**out, "at": None, "ref": False} if j is None else {**out, "at": j}


def _use(k: str, p, s, f: dict, ref: bool) -> dict:
    """The record of one figure in one place. A sign that is written belongs to the figure; one that the words tell ("a loss of $12m") does not."""
    v = float(f["value"])
    m = _mult(s.n, s.places, v)
    a, b = (0, len(p.text)) if p.value is not None else _whole(p.text, s)
    t = p.text[a:b]
    u = {"file": k, "where": p.where, "id": f["id"], "book": f["file"], "text": t, "at": a, "around": "", "nums": [], "mult": m or 1.0, "places": s.places, "unit": f["unit"],
         "name": label(f), "ref": bool(ref) and m is not None and not p.still, **({"key": p.key} if p.key else {}), **({"mark": p.mark} if p.mark else {}), **({"bar": True} if p.value is not None else {})}
    if p.value is None and (sign := _sign(t)):
        u["minus"] = sign
        u["mult"] *= -1 if v > 0 else 1                    # a cost that the model has above zero, and the memo in brackets
    elif p.value is None and v < 0:
        u["sign"] = -1
    return u


def _sign(t: str) -> str:
    """The sign a written figure carries: "-", "\u2212", "(" or none."""
    return t[0] if t[:1] in ("-", "\u2212", "(") else next((c for c in "-\u2212(" if c in t.partition(next((d for d in t if digits(U.western(d))), ""))[0]), "")


def _seen(k: str, pls: list, figs: list[dict], uses: list[dict], only=None) -> list[dict]:
    """The figures of the book that stand in a file besides the ones that are followed, wherever they were typed: when one changes, the file is out of date.
    only: the figures an engine made the file from; those are followed too."""
    from engines.sheets import said as S
    idx = S.Index(figs)
    by = {(f["file"], f["id"]): f for f in figs}
    taken = {(u["where"], u["at"]) for u in uses if u.get("at") is not None and not u.get("lost")}
    out: list[dict] = []
    spot = lambda w: w.split("/")[0]  # noqa: E731            # one slide, one paragraph
    near = defaultdict(dict)
    for u in uses:
        if "less" not in u and (u["book"], u["id"]) in by:
            near[spot(u["where"])][u["book"], u["id"]] = u

    def note(p, s, f, ref):
        u = _use(k, p, s, f, ref)
        taken.add((p.where, u["at"]))
        out.append(u)
        return u
    left = [(p, s) for p in pls for s in S.said_in(p) if (p.where, 0 if p.value is not None else _whole(p.text, s)[0]) not in taken]
    rest = []
    for p, s in left:
        f = None
        if not s.counts or p.table is not None:
            ctx = S.near(p) if p.table is not None or len(p.text) < 90 else p.text
            mine = {idx.figs[j]["id"]: idx.figs[j] for j in idx.fits(s) if idx.figs[j]["id"] in only} if only and s.kind != "num" else {}
            f = next(iter(mine.values())) if len(mine) == 1 else idx.find(s, ctx, only) if only else None      # the one figure of the request it can be
            ref = f is not None and not s.about
            if not f and (f := idx.find(s, ctx)):
                ref = only is not None and not s.about and s.kind != "num"
        if f:
            u = note(p, s, f, ref)
            near[spot(p.where)][u["book"], u["id"]] = u
        else:
            rest.append((p, s))
    for p, s in rest:                                      # "0.39x lower": the difference of two figures told beside it is no figure of its own
        if s.counts or s.about or s.kind not in ("x", "money", "%") or len(digits(s.text).strip("0")) < 2:
            continue
        two = list(near[spot(p.where)].values())[:12]
        pair = next(((a, b) for a in two for b in two if a is not b and (f := by[a["book"], a["id"]])["unit"] == (g := by[b["book"], b["id"]])["unit"]
                     and S.Index([{**f, "value": float(f["value"]) - float(g["value"])}]).fits(s) and float(f["value"]) > float(g["value"])), None)
        if pair:
            a, b = reversed(pair) if s.neg else pair       # an arrow with a minus sign: the lower less the higher
            f = {**by[a["book"], a["id"]], "value": float(by[a["book"], a["id"]]["value"]) - float(by[b["book"], b["id"]]["value"])}
            if _mult(s.n, s.places, f["value"]) is not None:
                note(p, s, f, a["ref"] and b["ref"])["less"] = {"book": b["book"], "id": b["id"]}
    return out


def record(chat, root, path, used=None, ids=None, made=None) -> list[dict]:
    """Which figures a file uses, and where. used: what fill() put in; ids: the figures an engine made the file from. Every other figure that is one of the
    book is noted too, without `ref`: when it changes, the file is out of date, and nobody writes into it. made: how to make the file again (a PDF)."""
    from engines.sheets import said as S
    book = load(chat)
    p = Path(path)
    k = _key(p, root)
    uses: list[dict] = []
    try:
        pls = S.places(p, whole=True) if p.suffix.lower() in USERS and p.is_file() else []
    except Exception as e:  # noqa: BLE001 - a file nobody can read uses nothing we can follow
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "engines.sheets.book.record")
        pls = []
    figs = _figs(book)
    by = {(f["file"], f["id"]): f for f in figs}
    had = [u for u in book["used"] if u["file"] == k and u.get("ref") and not u.get("less") and (u.get("book", ""), u["id"]) in by]
    spots = [(i, s) for i, pl in enumerate(pls) for s in S.said_in(pl)]
    taken: set = set()
    lost: list[dict] = []

    def note(i, s, f, ref):
        if u := _use(k, pls[i], s, f, ref):
            taken.add((i, s.start))
            uses.append(u)
    if used:
        whole = _Letters(pls)
        last = -1
        for u in used:
            f = by.get((u.get("file", ""), u["id"])) or next((x for x in figs if x["id"] == u["id"]), None)
            said = S.mentions(u["text"], pls[0].comma if pls else None)
            if not f:
                continue
            best = None
            for i, s in spots:
                if not said or (i, s.start) in taken or abs(s.n - said[0].n) > 1e-9 or s.places != said[0].places:
                    continue
                fit = whole.like(i, s, u.get("before", ""), u.get("after", ""))
                key = (fit, (i, s.start) > last if isinstance(last, tuple) else True, -i, -s.start)
                if best is None or key > best[0]:
                    best = (key, i, s)
            if best:
                note(best[1], best[2], f, True)
                last = (best[1], best[2].start)
            elif u.get("drawn") and made:                  # in a picture that is drawn again from its numbers
                lost.append({"file": k, "where": "", "id": f["id"], "book": f["file"], "text": u["text"], "at": None, "around": "", "mult": _mult(said[0].n, said[0].places, float(f["value"])) or 1.0,
                             "places": said[0].places, "unit": f["unit"], "name": label(f), "ref": True})
            else:                                          # put in, and not to be seen where a reader looks: never forgotten
                lost.append({"file": k, "where": "", "id": f["id"], "book": f["file"], "text": u["text"], "at": 0, "around": "", "mult": (_mult(said[0].n, said[0].places, float(f["value"])) if said else 0) or 1.0,
                             "places": said[0].places if said else 0, "unit": f["unit"], "name": label(f), "ref": False, "lost": True})
    lost += [u for u in book["used"] if u["file"] == k and (u.get("lost") or u.get("own"))] if not made else []
    at = _locate(had, pls)[0] if had else {}                # an edit of the file leaves its other references what they are
    for n, u in enumerate(had):
        if n in at and at[n][1] is not None and at[n][2] == u["text"]:
            i = pls.index(at[n][0])
            s = next((s for j, s in spots if j == i and _whole(pls[i].text, s)[0] == at[n][1]), None)
            if s and (i, s.start) not in taken:
                note(i, s, by[u["book"], u["id"]], True)
    uses += _seen(k, pls, figs, uses, set(ids) if ids else None)
    own = {(u["where"], u["at"]) for u in lost if u.get("own")}
    uses = _framed([u for u in uses if (u["where"], u["at"]) not in own], pls)
    if p.suffix.lower() == ".docx" and any(u["ref"] and not u.get("mark") and "/" not in u["where"] for u in uses):
        _anchor(p, uses)
    uses += lost

    def put(d):
        d["root"] = d["root"] or str(root)
        if p.is_file():
            at = (d["made"].pop(k, None) or {}).get("at") or time.time()
            _new_file(d, k, uses, _sha(p), at=at, **({"by": made} if made else {}))
            d["seen"] = d.get("seen") or sorted(_folder(Path(root)))
        return d
    if uses or k in book["made"] or made:
        _update(chat, put)
    if uses:
        from meshpool_harness import fsio
        at = {str(_path(u["book"], root).resolve()) for u in uses}
        have = fsio.read_json(_index(chat)) if _index(chat).is_file() else {}
        if any(str(chat) not in (have.get(b) or ()) for b in at):
            fsio.update_json(_index(chat), lambda d: {**(d or {}), **{b: list(dict.fromkeys([*((d or {}).get(b) or ()), str(chat)]))[-20:] for b in at}})
    return uses


def _anchor(path: Path, uses: list[dict]) -> None:
    """A hidden bookmark in each paragraph that holds a reference: Word and LibreOffice keep it when lines and tables move around it."""
    import uuid

    from engines.sheets import said as S
    try:
        doc = S.open_file(path)
        by = {p.where: p for p in S.places(path, doc)}
        n = max((int(i) for e in doc.element.body.iter(S.W + "bookmarkStart") if (i := e.get(S.W + "id") or "").isdigit()), default=0)
        new: dict = {}
        for u in uses:
            w = u["where"]
            if not u["ref"] or u.get("mark") or w in new or w not in by or not by[w].nodes or "/" in w:
                continue
            el = next(e for e in by[w].nodes[0].iterancestors(S.W + "p"))
            n += 1
            new[w] = f"_mp{uuid.uuid4().hex[:10]}"
            el.insert(1 if el[0].tag == S.W + "pPr" else 0, el.makeelement(S.W + "bookmarkStart", {S.W + "id": str(n), S.W + "name": new[w]}))
            el.append(el.makeelement(S.W + "bookmarkEnd", {S.W + "id": str(n)}))
        if new:
            from meshpool_harness import fsio
            fsio.save_office(doc, path)
            for u in uses:
                if u["where"] in new:
                    u["mark"] = new[u["where"]]
    except Exception as e:  # noqa: BLE001 - open in Word: the words around a figure are its place
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "engines.sheets.book._anchor")


class _Letters:
    """How well the words before and after a place agree with those of a text, signs and spaces left out."""

    def __init__(self, pls):
        self.t = "\n".join(p.text for p in pls)
        self.start, n = [], 0
        for p in pls:
            self.start.append(n)
            n += len(p.text) + 1

    @staticmethod
    def _bare(t: str) -> str:
        for a, b, _ in reversed(brackets(t)):              # the address of a link is not read
            t = t[:a] + t[b:] if t[a - 1:a] == "]" else t
        return "".join(c for c in U.western(t).lower() if c.isalnum())

    def like(self, i, s, before: str, after: str) -> int:
        a = self.start[i] + s.start
        b = self.start[i] + s.end
        x, y = self._bare(self.t[max(0, a - 90):a])[::-1], self._bare(before)[::-1]
        n = next((k for k, (p, q) in enumerate(zip(x, y)) if p != q), min(len(x), len(y)))
        x, y = self._bare(self.t[b:b + 70]), self._bare(after)
        return min(n, 40) + min(next((k for k, (p, q) in enumerate(zip(x, y)) if p != q), min(len(x), len(y))), 20)


def _scale(u: dict, f: dict) -> tuple[float, str, str] | None:
    """(what the value is multiplied with, the currency the place writes, the one it has now): a workbook that went from $m to $k says the same.
    None when a place cannot follow the new unit."""
    a, b = u.get("unit", f["unit"]), f["unit"]
    if a == b:
        return 1.0, "", ""
    if U.money(a) and U.money(b):
        (c1, s1), (c2, s2) = U.parts(a), U.parts(b)
        return None if c1 and not c2 else (s2 / s1, *((c1, c2) if c1 and c1 != c2 else ("", "")))
    same = a and b and not {a, b} & {"%", "x", "bps"} and a.split()[-1] == b.split()[-1]
    return (U.size(b) / U.size(a), "", "") if same and U.size(a) and U.size(b) else None


def _other_money(text: str, a: str, b: str) -> str | None:
    """ "$150m" in pounds. None when the place gives no currency itself: a heading does, and nobody writes into that."""
    a, b = U.make(a, 1.0), U.make(b, 1.0)
    i = text.find(a)
    if i < 0 or i and text[i - 1].isalpha() or a[-1:].isalpha() and text[i + len(a):i + len(a) + 1].isalpha():
        return None
    rest = text[i + len(a):]
    return text[:i] + b + ((" " if b[-1:].isalpha() else "") + rest.lstrip() if rest.strip() else rest)


def _now_written(u: dict, f: dict) -> str | None:
    """The figure as this place writes it, with the value and the unit it has now; None when it cannot be put in without the words changing."""
    fit = _scale(u, f)
    text = u["text"] if fit and not fit[1] else _other_money(u["text"], *fit[1:]) if fit else None
    if text is None:
        return None
    v = float(f["value"]) * fit[0] * u["mult"]
    if u.get("bar"):                                       # the number behind a bar
        t = f"{float(_round(v, u['places'])) * (-1 if v < 0 else 1):.10g}"
        return text if abs(float(text) - float(t)) < 1e-9 * max(1.0, abs(v)) else t
    if u.get("sign") and v > 0:
        return None                                        # "a loss of $12m" is a gain now
    had = _sign(text)
    if had and v > 0 and u.get("minus") and u["around"].count("\x00") < 2:
        return None                                        # "takes -$4m" was written about a loss: the sentence goes back to the writer
    if had and v >= 0:                                     # the sign goes, wherever it stands
        text = text.replace(had, "", 1).replace(")", "", had == "(")
    west = U.western(text)
    m = _RUN.search(west)
    if not m:
        return None
    raw, places = m.group(0).lstrip("-\u2212"), u["places"]
    dec = "," if places and raw[-places - 1] == "," else "."
    space = next((c for c in "\u00a0\u202f " if c in raw), "")
    whole = raw.rsplit(dec, 1)[0] if places else raw
    sep = bool(space) or "," in whole or "." in whole and dec == "," or len(digits(whole)) < 4
    t = _write(abs(v), places, sep)
    if dec == "," or space:
        t = t.replace(",", "\x00").replace(".", dec).replace("\x00", space or ".")
    if any("\u0660" <= c <= "\u0669" for c in text):
        t = t.translate(str.maketrans("0123456789.", "\u0660\u0661\u0662\u0663\u0664\u0665\u0666\u0667\u0668\u0669\u066b"))
    out = text[:m.end() - len(raw)] + t + text[m.end():]
    if v >= 0 or u.get("sign") or had and digits(U.western(t)).strip("0"):
        return out
    if not digits(U.western(t)).strip("0"):                # no less than nothing: "0.0"
        return out.replace(had, "", 1).replace(")", "", had == "(") if had else out
    sign = u.get("minus") or "-"
    return f"({out})" if sign == "(" else sign + out


def _of(u: dict, by: dict) -> dict | None:
    """The figure a use speaks of; for a difference of two, that difference."""
    f = by.get((u.get("book", ""), u["id"]))
    if not f or not u.get("less"):
        return f
    g = by.get((u["less"]["book"], u["less"]["id"]))
    return {**f, "value": float(f["value"]) - float(g["value"]), "name": f"{label(f)} less {label(g)}", "case": "", "date": ""} if g else None


def _old(book: dict, root) -> dict:
    """{file: [(use, its new text or None)]} of the uses that no longer say what the workbook says."""
    by = {(f["file"], f["id"]): f for f in book["figures"]}
    out: dict = defaultdict(list)
    for u in book["used"]:
        f = _of(u, by)
        new = _now_written(u, f) if f else None
        if new is None or new != u["text"]:
            out[u["file"]].append((u, None if u.get("lost") else new))
    return out


def stale(chat) -> list[Path]:
    """The files that used a figure that has changed since, for the "out of date" mark."""
    book = load(chat)
    root = Path(book["root"] or ".")
    return [p for k in sorted(_old(book, root)) if (p := _path(k, root)).is_file()]


def _splice(nodes: list, a: int, b: int, new: str) -> None:
    """The characters a..b of a run of text nodes replaced; the first of them keeps its look for the new text."""
    at, first = 0, True
    for n in nodes:
        t = n.text or ""
        lo, hi = max(a - at, 0), min(b - at, len(t))
        if lo < hi or first and lo == hi == len(t) and False:
            n.text = t[:lo] + (new if first else "") + t[hi:]
            first = False
        at += len(t)


def _kind(where: str) -> str:
    """s/h/p of "s2/h5/p0"."""
    return "".join(c for c in where if not c.isdigit())


def _finds(t: str, x: str) -> list[int]:
    """Where a figure stands in a text, not where it is part of a longer number or follows a sign of its own."""
    out, j = [], t.find(x) if x else -1
    while j >= 0:
        a, b = t[:j], t[j + len(x):]
        if not (x[0].isdigit() and (a[-1:].isdigit() or a[-1:] in (".", ",") and a[-2:-1].isdigit())) and not (x[-1].isdigit() and (b[:1].isdigit() or b[:1] in (".", ",") and b[1:2].isdigit())) \
                and not (a[-1:] in ("-", "\u2212") and not a[-2:-1].strip()):
            out.append(j)
        j = t.find(x, j + 1)
    return out


def _locate(uses: list[dict], pls: list) -> tuple[dict, list[dict]]:
    """({index of the use: (place, where in it, what stands there)}, the copies). A place is known by its words, its row and its column as they are written, and
    by the figure it held. Where two figures of the book fit one place, or one figure two places, nobody can say which: the position is None, as it is
    where the words themselves are new. A use that is nowhere is left out."""
    from engines.sheets import said as S
    marks, keys, wheres, spots = {}, {}, {}, defaultdict(list)
    want = {(_kind(u["where"]), u["around"]) for u in uses}
    for p in pls:
        wheres[p.where] = p
        keys.setdefault(p.key, p)
        marks.setdefault(p.mark, p)
        for s in S.said_in(p):
            a, b = (0, len(p.text)) if p.value is not None else _whole(p.text, s)
            if (key := (_kind(p.where), _ctx(p, a, b))) in want:
                spots[key].append((p, a, p.text[a:b], s.kind, _nums(p, a, b)))

    def home(u):
        return u.get("mark") and marks.get(u["mark"]) or u.get("key") and keys.get(u["key"]) or wheres.get(u["where"])

    def fits(u) -> list:
        ns = u.get("nums")
        return [c for c in spots[_kind(u["where"]), u["around"]] if ns is not None and len(ns) == len(c[4]) and all(x is None or x == y for x, y in zip(ns, c[4]))]
    what = lambda u: (u["book"], u["id"], str(u.get("less")), u["mult"])  # noqa: E731
    cands = {i: fits(u) for i, u in enumerate(uses)}
    same = {i: [c for c in cs if c[2] == uses[i]["text"]] for i, cs in cands.items()}
    whose, groups = defaultdict(set), defaultdict(list)
    for i, cs in same.items():
        for c in cs:
            whose[id(c[0]), c[1]].add(what(uses[i]))
        groups[what(uses[i]), tuple((id(c[0]), c[1]) for c in cs)].append(i)
    out: dict = {}
    copies: list[dict] = []
    taken: set = set()

    def put(i, c):
        taken.add((id(c[0]), c[1]))
        out[i] = c[:3]
    for (_, at), mine in groups.items():
        cs = [c for c in same[mine[0]] if len(whose[id(c[0]), c[1]]) == 1]
        if len(cs) != len(at) or not cs:
            continue
        if len(cs) > len(mine):                            # copied: the first one is where it was
            for i in mine:
                if c := next((c for c in cs if c[0] is home(uses[i]) and (id(c[0]), c[1]) not in taken), None):
                    put(i, c)
            if all(i in out for i in mine):
                copies += [{**_placed(uses[mine[0]], c[0], c[1]), "ref": False} for c in cs if (id(c[0]), c[1]) not in taken]
        elif len(cs) == len(mine):
            for i, c in zip(mine, cs):
                put(i, c)
    for i, u in enumerate(uses):                           # another figure between the same words
        if i in out or not u["around"].partition("\x00")[0].strip() and not any(x.strip() for x in u["around"].split("\x00")[2:]):
            continue
        kind = [s.kind for s in S.mentions(u["text"])][:1]
        left = [c for c in cands[i] if (id(c[0]), c[1]) not in taken and (c[3] == kind[0] if kind else False)]
        if len(left) == 1 and sum(left[0] in cands[j] for j in cands if j not in out) == 1 and left[0][2] != u["text"]:
            put(i, left[0])
    for i, u in enumerate(uses):
        if i not in out and (p := home(u)) is not None and any((id(p), j) not in taken for j in _finds(p.text, u["text"])):
            out[i] = (p, None, u["text"])
    return out, copies


def _all_text(path: Path, pls: list) -> str:
    """Every word of a document or deck, also in headers, notes and boxes: what is not in here is not in the file."""
    import zipfile

    from lxml import etree

    from engines.sheets import said as S
    if path.suffix.lower() == ".pdf":
        return "\n".join(p.text for p in pls)
    out = []
    with zipfile.ZipFile(path) as z:
        for n in z.namelist():
            if n.endswith(".xml") and n.startswith(("word/", "ppt/")):
                root = etree.fromstring(z.read(n), etree.XMLParser(resolve_entities=False, huge_tree=True))
                for tag_p, tag_t in ((S.W + "p", S.W + "t"), (S.A + "p", S.A + "t")):
                    out += [S._joined(S._own(p, tag_p, tag_t)) for p in root.iter(tag_p) if not any(a.tag.endswith(S._SKIP) for a in p.iterancestors())]
                out += [v.text or "" for v in root.iter(S.C + "v")] + [e.get("descr") for e in root.iter("{*}docPr", "{*}cNvPr") if e.get("descr")]
    return "\n".join(out)


def _now_at(path: Path, uses: list[dict], pls: list, figs: list[dict]) -> list[dict]:
    """The uses of a file somebody changed, each accounted for: it is in its place, or provably nowhere in the file, or it stays in the record as lost
    and marks the file when it changes."""
    from engines.sheets import said as S
    at, copies = _locate(uses, pls)
    out, all_ = [], None
    n = Counter(t for _, j, t in at.values() if j is not None)
    for i, u in enumerate(uses):
        if i in at:
            p, j, text = at[i]
            typed = {} if j is None or text == u["text"] else {"text": text, "places": next((s.places for s in S.mentions(text)), 0), "ref": False, "own": True, "told": ""}
            out.append({**_placed(u, p, j), **typed})
            continue
        all_ = _all_text(path, pls) if all_ is None else all_
        if not u["where"] or len(_finds(all_, u["text"])) > n[u["text"]]:
            out.append({**u, "ref": False, "lost": True})
    out += copies
    new = _seen(uses[0]["file"], pls, figs, out) if uses else []
    known = {(v["where"], v["id"], v["text"]) for v in new}
    return _framed([u for u in out if u["at"] is not None or u.get("lost") or (u["where"], u["id"], u["text"]) not in known] + new, pls)


def _put_in(path: Path, uses: list[tuple[dict, str]]) -> list[str]:
    """Writes the new figures into a document or a deck, and nothing else. What came of it is read from the file afterwards. -> the sentences they stand in."""
    from engines.sheets import said as S
    doc = S.open_file(path)
    by = {p.where: p for p in S.places(path, doc, whole=True)}
    todo: dict = defaultdict(list)
    for u, new in uses:                                    # _follow() has just looked: the file is the one that was recorded
        p = by.get(u["where"])
        if p is not None and u["at"] is not None and p.text[u["at"]:u["at"] + len(u["text"])] == u["text"]:
            todo[id(p)].append((p, u["at"], u, new))
    sentences = []
    charts: dict = {}
    for jobs in todo.values():
        for p, at, u, new in sorted(jobs, key=lambda j: -j[1]):
            if p.value is not None:
                p.nodes[0].text = new
                charts.setdefault(p.where.rsplit("/", 1)[0], []).append((p.where.rsplit("/v", 1)[1], p.nodes[0].text))
            else:
                _splice(p.nodes, at, at + len(u["text"]), new)
        p = jobs[0][0]
        p.text = S._joined(p.nodes)
        if p.table is None and p.value is None:
            sentences.append(" ".join(p.text.split())[:240])
    for at, vals in charts.items():
        _chart_data(doc, at, vals)
    if todo:
        from meshpool_harness import fsio
        S.twins(doc)
        fsio.save_office(doc, path)
    return sentences


def _chart_data(prs, at: str, vals: list) -> None:
    """The workbook inside a chart, so "Edit data" shows the same numbers as the bars."""
    import io

    from engines.sheets import said as S
    try:
        n, shape = (x[1:] for x in at.split("/"))
        x = next(s for s in S._shapes(prs.slides[int(n) - 1].shapes) if s.shape_id == int(shape))
        part = x.chart.part.chart_workbook.xlsx_part
        from openpyxl import load_workbook
        from openpyxl.utils.cell import coordinate_to_tuple, range_boundaries
        wb = load_workbook(io.BytesIO(part.blob))
        sers = list(x.chart._chartSpace.iter(S.C + "ser"))
        for ref, v in vals:
            k, idx = map(int, ref.split("."))
            f = next((e.text for tag in ("val", "yVal") for e in sers[k].iterfind(f"{S.C}{tag}//{S.C}f")), "")
            sheet, _, area = f.rpartition("!")
            c1, r1, c2, _ = range_boundaries(area.replace("$", ""))
            ws = wb[sheet.strip("'")]
            ws.cell(r1 + (idx if c1 == c2 else 0), c1 + (0 if c1 == c2 else idx)).value = float(v)
        out = io.BytesIO()
        wb.save(out)
        part._blob = out.getvalue()
    except Exception as e:  # noqa: BLE001 - a chart without its workbook still shows the right bars
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "engines.sheets.book._chart_data")


def _folder(root: Path, more=()) -> dict:
    """{key: path} of the workbooks, documents and decks in the folder of a chat and beside its files elsewhere. A very large folder is read in part."""
    import os
    out, n = {}, 0
    for top, deep in [(Path(root), Path(root).resolve() != Path.home()), *((d, False) for d in more)]:      # nobody asked us to look through a whole home folder
        for at, dirs, names in os.walk(top):
            dirs[:] = [d for d in sorted(dirs) if not d.startswith((".", "node_modules"))] if deep and len(Path(at).relative_to(top).parts) < 5 else []
            for x in names:
                if x.lower().endswith((*BOOKS, *USERS)) and not x.startswith(("~$", ".")):
                    out[_key(Path(at) / x, root)] = Path(at) / x
            n += len(names)
            if n > 5000:
                break
    return out


def _find_files(chat, root) -> None:
    """A file is what is in it, not its name. One that was renamed or moved keeps its record under its new name, and a copy gets a record of its own. Only files
    that were not here before can be either: two models of one kind side by side are two models."""
    from engines.sheets import said as S
    book = load(chat)
    mine = [k for k in {*book["files"], *book["made"]}]
    if not mine:
        return
    root = Path(root or book["root"] or ".")
    here = _folder(root, {p.parent for k in mine if Path(k).is_absolute() and (p := Path(k)).parent.is_dir()})
    new = {k: p for k, p in here.items() if k not in set(book.get("seen") or here) and k not in mine}
    lost = [k for k in mine if not _path(k, root).is_file()]
    moved, copies = {}, {}
    for n, (k, p) in enumerate(new.items()):
        if n > 40:                                         # a folder full of files came in: the rest at the next look
            here.pop(k, None)
            continue
        try:
            sha, ext = _sha(p), p.suffix.lower()
            if ext in BOOKS:
                to = [o for o in lost if o in book["files"] and book["files"][o].get("sha") == sha]
                if not to and (gone := [o for o in lost if o in book["files"] and any(f["file"] == o for f in book["figures"])]):
                    names = _is(build(p))
                    to = [o for o in gone if _same_book(_is([f for f in book["figures"] if f["file"] == o]), names)]
            else:
                to = [o for o, m in book["made"].items() if Path(o).suffix.lower() == ext and (sha == m.get("sha") or sha in (book.get("past") or {}).get(o, {}))]
                if not to and ext != ".pdf":
                    pls = S.places(p, whole=True)
                    marks = {x.mark for x in pls if x.mark}
                    for o in book["made"]:
                        uses = [u for u in book["used"] if u["file"] == o]
                        found = sum(j is not None for _, j, _ in _locate(uses, pls)[0].values()) if uses and Path(o).suffix.lower() == ext else 0
                        if found and (marks & {u.get("mark") for u in uses} or 2 * found >= max(4, len(uses))):
                            to.append(o)
            to = [o for o in to if o in lost] or to
            if len(to) == 1 and to[0] in lost and to[0] not in moved.values():
                moved[k] = to[0]
            elif len(to) == 1 and Path(k).parent == Path(to[0]).parent:       # in a folder of its own it is somebody's archive
                copies[k] = to[0]
        except Exception as e:  # noqa: BLE001 - open or half written: the next look finds it
            from meshpool_harness.core.swallowed import swallowed
            swallowed(e, "engines.sheets.book._find_files")
            here.pop(k, None)
    if not moved and not copies and set(here) == set(book.get("seen") or ()):
        return

    def put(d):
        past = d.get("past") or {}
        for k, o in copies.items():
            if o in d["made"]:
                sha = _sha(new[k])                         # what the first one said when it was copied, or its places looked for in the copy
                known = past.get(o, {}).get(sha) or [u for u in d["used"] if u["file"] == o]
                d["used"] += [{**u, "file": k, "ref": False} for u in known]
                d["made"][k] = {"at": d["made"][o].get("at", 0), "sha": sha if sha in past.get(o, {}) or sha == d["made"][o].get("sha") else ""}
        for k, o in moved.items():
            for part in (d["files"], d["made"], past):
                if o in part:
                    part[k] = part.pop(o)
            for f in d["figures"]:
                f["file"] = k if f["file"] == o else f["file"]
            for u in [*d["used"], *(u for x in past.values() for us in x.values() for u in us)]:
                for x, key in ((u, "file"), (u, "book"), (u.get("less") or {}, "book")):
                    if x.get(key) == o:
                        x[key] = k
        d["seen"] = sorted(here)
        d["away"] = [k for k in d.get("away") or () if not _path(k, root).is_file()]
        return d
    _update(chat, put)


def _elsewhere(chat, root, book: dict) -> list[str]:
    """What the files of other chats still say of a workbook that this chat has too: [(file, row of marks())], each state of the workbook told once."""
    from meshpool_harness import fsio
    try:
        index = fsio.read_json(_index(chat)) or {}
    except (fsio.CorruptFile, OSError):
        return []
    out, told = [], dict(book.get("told") or {})
    for k, info in book["files"].items():
        p = _path(k, root).resolve()
        for c in [c for c in index.get(str(p)) or () if c != str(chat)][-6:]:
            if told.get(f"{c} {k}") == info.get("sha") or not (other := load(c))["used"]:
                continue
            at = Path(other["root"] or ".")
            _, put = _look(other, at, [])
            other = put(other) if put else other
            out += [(_path(m["path"], at), m) for m in _marks(other, _key(p, at)) if _path(m["path"], at).resolve() not in {_path(o, root).resolve() for o in book["made"]}]
            told[f"{c} {k}"] = info.get("sha")
    if told != (book.get("told") or {}):
        _update(chat, lambda d: {**d, "told": told})
    return out


def _index(chat) -> Path:
    """Which chats have files made from a workbook: {its path: [chats]}."""
    return home(chat).parent / "workbooks.json"


def _follow(chat, root) -> None:
    """The places of the files that were changed since they were noted. A file that is what it was before (Undo) has the record it had then."""
    from engines.sheets import said as S
    book = load(chat)
    moved = {}
    for k, m in list(book["made"].items()):
        p = _path(k, root)
        try:
            if not p.is_file() or (sha := _sha(p)) == m.get("sha"):
                continue
            uses = [u for u in book["used"] if u["file"] == k]
            was = (book.get("past") or {}).get(k, {}).get(sha)
            moved[k] = (sha, was if was is not None else [{**u, "ref": False} for u in uses] if p.suffix.lower() == ".pdf" else _now_at(p, uses, S.places(p, whole=True), book["figures"]))
        except Exception as e:  # noqa: BLE001 - open or half written: the next look finds it whole
            from meshpool_harness.core.swallowed import swallowed
            swallowed(e, "engines.sheets.book._follow")
    if moved:
        def put(d):
            for k, (sha, new) in moved.items():
                _new_file(d, k, new, sha)
            return d
        _update(chat, put)


def _read_again(p: Path, book: dict, uses: list[dict], todo: list[tuple[dict, str]]) -> list[dict]:
    """The record of a file that was written to, from the file as anybody finds it now. Nothing but the figures moved, so each has one place where it must be.
    One that is not there with its new value keeps the old text in the record, and that marks the file."""
    from engines.sheets import said as S
    by = {(f["file"], f["id"]): f for f in book["figures"]}
    new = {id(u): t for u, t in todo}
    pls = defaultdict(list)
    seen = S.places(p, whole=True)
    for x in seen:
        pls[x.where].append(x)
    out, longer = [], Counter()
    for u in sorted(uses, key=lambda u: u["at"] or 0):
        if u.get("lost") or u["at"] is None:
            out.append(u)
            continue
        text = new.get(id(u), u["text"])
        at = u["at"] + longer[u["where"]]
        x = next((x for x in pls[u["where"]] if x.text[at:at + len(text)] == text and (x.value is not None or at in _finds(x.text, text))), None)
        if x is None:
            out.append(u)
            continue
        longer[u["where"]] += len(text) - len(u["text"])
        if id(u) in new:
            f = _of(u, by)
            u = {**u, "text": text, "mult": u["mult"] * _scale(u, f)[0], "unit": f["unit"]}
        out.append({**u, "at": at})
    return _framed(out, seen)


def sync(chat, root, add=None, own=None, remake=None, lang: str = "en") -> dict:
    """The book, and then the files, brought up to the workbooks: {"changes", "filled": [path], "stale": [path], "read": [sentence], "line"}.
    A file made with references gets the new figures in the same places and nothing else in it moves; any other file is out of date.
    Filled is a file that was read again afterwards and holds every figure recorded for it, each with the value it has now.
    own(paths): a context manager around each write, for Undo. remake(path, how): makes a PDF again."""
    from contextlib import nullcontext
    _find_files(chat, root)
    _follow(chat, root)
    changes = refresh(chat, root, add)
    book = load(chat)
    wrote, read, texts = [], [], {}
    for k, uses in _old(book, root).items():
        p = _path(k, root)
        todo = [(u, new) for u, new in uses if u.get("ref") and new is not None]
        if not todo or not p.is_file():
            continue
        try:
            how = (book["made"].get(k) or {}).get("by")
            if p.suffix.lower() == ".pdf":
                if how and remake and len(todo) == len(uses):
                    with own([p]) if own else nullcontext():
                        if remake(p, how):
                            wrote.append(k)
                            texts[k] = ({(u["book"], u["id"]): u["text"] for u, _ in todo}, "")
                continue
            with own([p]) if own else nullcontext():
                read += [f"{p.name}: {x}" for x in _put_in(p, todo)]
            wrote.append(k)
            texts[k] = (_read_again(p, book, [u for u in book["used"] if u["file"] == k], todo), _sha(p))
        except Exception as e:  # noqa: BLE001 - open in Word or PowerPoint: it stays marked out of date
            from meshpool_harness.core.swallowed import swallowed
            swallowed(e, "engines.sheets.book.sync")
    if texts:
        def put(d):
            for k, (now, sha) in texts.items():
                if sha:
                    _new_file(d, k, now, sha)
                    continue
                for u in d["used"]:                        # a PDF made again: a figure that cannot be read in it may still be the old one
                    if u["file"] == k and u.get("lost"):
                        u["text"] = now.get((u["book"], u["id"]), u["text"])
            return d
        _update(chat, put)
    left = stale(chat) if changes or wrote else []
    late = {_key(p, root) for p in left}
    filled = [_path(k, root) for k in wrote if k not in late]
    if changes or filled:
        _tell(chat, changes, [_key(p, root) for p in filled])
    return {"changes": changes, "filled": filled, "stale": left, "read": read[:12], "line": line(changes, filled, left, lang, marks(chat) if left else ()) if changes else ""}


def _tell(chat, changes: list[dict], filled: list[str]) -> None:
    """Kept for the person's one line at the end of the turn: a figure that moved twice is told once, one that moved back is not told."""
    def put(d):
        news = d.setdefault("news", {"changes": [], "filled": []})
        have = {(c["book"], c["id"]): c for c in news["changes"]}
        for c in changes:
            if (o := have.get((c["book"], c["id"]))):
                o.update(new=c["new"], files=list(dict.fromkeys(o["files"] + c["files"])))
            else:
                news["changes"].append(dict(c))
        news["changes"] = [c for c in news["changes"] if c["old"] != c["new"]][-400:]
        news["filled"] = list(dict.fromkeys(news["filled"] + filled))
        return d
    _update(chat, put)


def told_once(chat, since: float = 0, lang: str = "en") -> str:
    """The one line about everything that changed since it was last asked for, and then it is forgotten. "" when no file of an earlier turn than `since`
    is touched: figures that moved while the model and its memo were being made are no news to the person."""
    book = load(chat)
    news = book.get("news") or {}
    say = _SAY.get(lang[:2], _SAY["en"])
    by = {(f["file"], f["id"]): f for f in book["figures"]}
    root = Path(book["root"] or ".")
    out = []
    if news.get("changes"):
        rows = marks(chat)
        left = [r["path"] for r in rows]
        hit = [k for k in dict.fromkeys(news["filled"] + left) if not since or (book["made"].get(k) or {}).get("at", 0) < since]
        changes = [c for c in news["changes"] if set(c["files"]) & set(hit) or c["typed"]]
        if hit and changes:
            own = {r["path"] for r in rows if all(f.get("own") for f in r["figures"])}       # told below in words of its own
            out.append(line(changes, [k for k in news["filled"] if k in hit and k not in left], [k for k in left if k in hit and k not in own], lang, rows))
    for q, m in _elsewhere(chat, root, book):
        out.append(say[11].format(f=late(q, m["figures"], say)))
    away, gone = set(book.get("away") or ()), []
    for k in [k for k in book["files"] if not _path(k, root).is_file() and k not in away]:
        if files := sorted({Path(u["file"]).name for u in book["used"] if u["book"] == k and _path(u["file"], root).is_file()}):
            out.append(say[12].format(b=Path(k).name, f=_some(files, say)))
            gone.append(k)
    if files := [k for k in _old(book, root) if not _path(k, root).is_file() and k not in away]:
        out.append(say[10].format(f=_some([Path(k).name for k in files], say)))
        gone += files
    for k in news.get("other") or ():
        files = sorted({Path(u["file"]).name for u in book["used"] if u["book"] == k and _path(u["file"], root).is_file()})
        if files:
            out.append(say[7].format(b=Path(k).name, f=_some(files, say)))
    typed = [(u, f, new) for u in book["used"] if u.get("own") and (f := _of(u, by)) and (new := _now_written(u, f)) not in (None, u["text"], u.get("told")) and _path(u["file"], root).is_file()]
    if typed:
        rows = [say[6].format(f=Path(u["file"]).name, a=u["text"], n=label(f).replace(" | ", ", "), b=new) for u, f, new in typed]
        out.append(_some(rows, say, "; ") + ".")
    if news or typed or gone:
        def put(d):
            d.pop("news", None)
            d["away"] = [*(d.get("away") or ()), *gone]
            now = {(u["file"], u["where"], u["at"]): new for u, _, new in typed}
            for u in d["used"]:
                if u.get("own") and (u["file"], u["where"], u["at"]) in now:
                    u["told"] = now[u["file"], u["where"], u["at"]]
            return d
        _update(chat, put)
    return " ".join(out)


def marks(chat) -> list[dict]:
    """For the card of a file: [{"path", "name", "figures": [{"text", "now", "name"}]}], the files that are out of date and what they still say."""
    return _marks(load(chat))


def _marks(book: dict, only: str = "") -> list[dict]:
    """The same of a book in hand; only: of one workbook."""
    root = Path(book["root"] or ".")
    by = {(f["file"], f["id"]): f for f in book["figures"]}
    out = []
    for k, uses in sorted(_old(book, root).items()):
        p = _path(k, root)
        uses = [(u, new) for u, new in uses if not only or u["book"] == only]
        if uses and p.is_file():
            rows = [{"text": u["text"], "now": new or "", "name": label(f) if (f := _of(u, by)) else u.get("name", ""), **({"own": True} if u.get("own") else {})} for u, new in uses]
            out.append({"path": k, "name": p.name, "figures": [dict(t) for t in dict.fromkeys(tuple(r.items()) for r in rows)][:20]})
    return out


_SAY = {"en": ("{b} changed: {c}.", "{a} to {b}", "and {n} more", " Updated to match: {f}.", " Out of date: {f}.", "{n} still says {a}", "{f} says {a} for {n}, the workbook {b}",
               "{b} is now another workbook. {f} still hold the figures of the first one. Should they be made again from the new one?",
               "{n} may still say {a}", "{n} is no longer there", "I could not find {f}, so its figures are as they were.", "From another chat, out of date: {f}.",
               "I could not find {b}, so {f} could not be compared with it."),
        "fr": ("{b} a chang\u00e9 : {c}.", "de {a} \u00e0 {b}", "et {n} autres", " Mis \u00e0 jour : {f}.", " \u00c0 revoir, plus \u00e0 jour : {f}.", "{n} : encore {a}",
               "{f} indique {a} pour {n}, le classeur {b}",
               "{b} est maintenant un autre classeur. Les chiffres du premier restent dans {f}. Faut-il refaire ces fichiers \u00e0 partir du nouveau ?",
               "{n} : peut-\u00eatre encore {a}", "{n} n\u2019y est plus", "Je n\u2019ai pas trouv\u00e9 {f} : ses chiffres sont rest\u00e9s tels quels.",
               "D\u2019une autre conversation, plus \u00e0 jour : {f}.", "Je n\u2019ai pas trouv\u00e9 {b} : {f} n\u2019a pas pu y \u00eatre compar\u00e9."),
        "ar": ("\u062a\u063a\u064a\u0651\u0631 {b}: {c}.", "\u0645\u0646 {a} \u0625\u0644\u0649 {b}", "\u0648{n} \u0623\u062e\u0631\u0649", " \u062a\u0645 \u0627\u0644\u062a\u062d\u062f\u064a\u062b: {f}.", " \u0644\u0645 \u062a\u0639\u062f \u0645\u062d\u062f\u0651\u062b\u0629: {f}.", "{n}: \u0645\u0627 \u0632\u0627\u0644 {a}",
               "\u0641\u064a {f} \u0642\u064a\u0645\u0629 {n} \u0647\u064a {a}\u060c \u0648\u0641\u064a \u0627\u0644\u0645\u0635\u0646\u0641 {b}",
               "{b} \u0623\u0635\u0628\u062d \u0645\u0635\u0646\u0641\u064b\u0627 \u0622\u062e\u0631. \u0645\u0627 \u0632\u0627\u0644\u062a \u0623\u0631\u0642\u0627\u0645 \u0627\u0644\u0623\u0648\u0644 \u0641\u064a {f}. \u0647\u0644 \u0646\u0639\u064a\u062f \u0625\u0639\u062f\u0627\u062f\u0647\u0627 \u0645\u0646 \u0627\u0644\u062c\u062f\u064a\u062f\u061f",
               "{n}: \u0631\u0628\u0645\u0627 \u0645\u0627 \u0632\u0627\u0644 {a}", "{n} \u0644\u0645 \u064a\u0639\u062f \u0645\u0648\u062c\u0648\u062f\u064b\u0627",
               "\u0644\u0645 \u0623\u062c\u062f {f}\u060c \u0641\u0628\u0642\u064a\u062a \u0623\u0631\u0642\u0627\u0645\u0647 \u0643\u0645\u0627 \u0647\u064a.", "\u0645\u0646 \u0645\u062d\u0627\u062f\u062b\u0629 \u0623\u062e\u0631\u0649\u060c \u0644\u0645 \u062a\u0639\u062f \u0645\u062d\u062f\u0651\u062b\u0629: {f}.",
               "\u0644\u0645 \u0623\u062c\u062f {b}\u060c \u0641\u0644\u0645 \u062a\u0645\u0643\u0646 \u0645\u0642\u0627\u0631\u0646\u0629 {f} \u0628\u0647.")}


def _some(names, say, sep: str = ", ") -> str:
    """Three of them, and how many more there are: the rest is counted and not dropped."""
    names = list(names)
    return sep.join(names[:3]) + (f" {say[2].format(n=len(names) - 3)}" if len(names) > 3 else "")


def late(path, figs: list[dict], say) -> str:
    """"Memo.docx (DSCR still says 1.31x and 2 more)"."""
    old = [say[5 if f["now"] else 8].format(n=f["name"].replace(" | ", ", "), a=f["text"]) for f in figs if f["name"] and not f.get("own")]
    return Path(path).name + (f" ({old[0]}{' ' + say[2].format(n=len(figs) - 1) if len(figs) > 1 else ''})" if old else "")


def line(changes: list[dict], filled: list, left: list, lang: str = "en", rows=()) -> str:
    """One line for the person: what changed, which files follow it, which do not and what they still say. rows: marks()."""
    say = _SAY.get(lang[:2], _SAY["en"])
    want = [c for c in changes if c["files"]] or changes
    want = [c for c in changes if c["typed"]][:2] + [c for c in want if not c["typed"]] if any(c["typed"] for c in changes) else want
    want = list({(c["name"], c["old"], c["new"]): c for c in want}.values())
    told = [f"{c['name'].replace(' | ', ', ')} " + say[1].format(a=c["old"], b=c["new"]) if c["new"] else say[9].format(n=c["name"].replace(" | ", ", ")) for c in want[:6]]
    more = len({(c["name"], c["old"], c["new"]) for c in changes}) - len(told)
    what = "; ".join(told) + (f" {say[2].format(n=more)}" if more > 0 else "")
    books = ", ".join(dict.fromkeys(Path(c["book"]).name for c in changes))
    names = lambda ps: ", ".join(Path(p).name for p in ps)  # noqa: E731
    figs = {Path(r["path"]).name: r["figures"] for r in rows}
    return say[0].format(b=books, c=what) + (say[3].format(f=names(filled)) if filled else "") + (say[4].format(f="; ".join(late(p, figs.get(Path(p).name, []), say) for p in left)) if left else "")
