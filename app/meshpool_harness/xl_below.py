"""Which rows of one edit belong under the total that is on the sheet, and what their formulas read there.

"Coffee | 30" goes into the list, above its total. "VAT | =B4*0.14", "Budget | 500" with "Remaining | =B5-B4", or a
second list with its own total go under it, and so does what follows them. Whoever writes the rows counts them as if each
went at the end of the sheet, so a formula tells: it reads the total, or rows that are only there when nothing was put
above the total. When some rows did go above it, the formulas of the rows under it are moved to where those cells are now.

The same goes for an Excel table with no total yet, and for a list that is added up somewhere else: "Budget | 500" must
not become one of the lines that SUM(Costs[Cost]) counts."""
from __future__ import annotations

import re

from meshpool_harness import xl_edit as XE
from meshpool_harness import xl_refs as R

# a line that is nothing but this: "VAT (14%)", not "Tax advisor"
_ONLY = re.compile(
    r"(?i)\s*(?:less:?|plus:?|add:?|sales|value[- ]added|estimated)?\s*(?:vat|tax(?:es)?|gst|hst|discount|shipping(?: (?:&|and) handling)?|delivery|deposit|"
    r"(?:amount )?paid|balance|(?:amount |balance )?due|net|budget|remaining)(?: (?:fee|cost|charge|amount|rate))?s?"
    r"\s*[@(]?\s*(?:[\d.٠-٩٫]+\s*[%٪])?\s*\)?\s*:?\s*"
    r"|\s*(?:ضريبة القيمة المضافة|(?:ال)?(?:ضريبة|خصم|شحن|توصيل|مدفوع|متبقي|ميزانية))\s*\(?\s*(?:[\d.٠-٩٫]+\s*[%٪]|[%٪][\d.٠-٩٫]+)?\s*\)?\s*:?\s*")


def _text(v) -> str:
    return str(getattr(v, "text", v) or "")


def _name(values) -> str:
    return next((v for v in values if isinstance(v, str) and v.strip() and not v.startswith("=")), "")


# what is added to a cost, and so may be a line of a list of costs; a budget or a payment is not
_CHARGE = re.compile(r"(?i)\b(?:vat|tax|taxes|gst|hst|discounts?|shipping|delivery)\b|ضريبة|خصم|شحن|توصيل")


def is_extra(values) -> bool:
    """A line by its name: one word for it and one figure or formula, not a dated entry that happens to be a tax."""
    row = [v for v in values if v not in (None, "")]
    figures = [v for v in row if not isinstance(v, str) or XE.reads_as_figure(v)]
    words = [v for v in row if isinstance(v, str) and not v.startswith("=") and not XE.reads_as_figure(v)]
    return len(words) == 1 and bool(_ONLY.fullmatch(words[0].strip())) and (len(figures) < 2 or any(R._is_formula(v) for v in row))


def _shape(v) -> str:
    return re.sub(r"(?<=[A-Z])\d+", "#", _text(v).replace("$", "").replace(" ", "").upper())


def _filled_like(ws, area, c: int, v) -> bool:
    """The list has this very formula in its last line: a worked-out column goes on."""
    return area.last >= area.first and _shape(getattr(ws._cells.get((area.last, c)), "value", None)) == _shape(v)


def _of_lines(v, ws, tab, area) -> bool:
    """The formula reads lines of the list together: Costs[Cost], or a range of its rows."""
    from openpyxl.utils import column_index_from_string as N
    v = _text(v)
    return bool(tab and re.search(rf"(?i)(?<![\w.]){re.escape(tab.displayName)}\[(?!\s*@|\s*\[#This Row)", v)) or any(
        (s is None or s.casefold() == ws.title.casefold()) and r2 and area.first <= r1 <= r2 <= area.last
        and area.c0 <= N(c1) <= N(c2) <= area.c1 for s, c1, r1, c2, r2, _ in R.refs(v))


def _added_up(wb, ws, tab, area) -> tuple[bool, set]:
    """(something outside the list reads all of it: a total, a name, a chart; the cells of this sheet that do)."""
    cells, seen = set(), []

    def look(text, host, cell, sqref):
        inside = cell is not None and host == ws.title and area.first <= cell.row <= area.last and area.c0 <= cell.column <= area.c1
        if not inside and sqref is None:
            on = [(s or host or "").casefold() == ws.title.casefold() and r2 == area.last and r1 in (area.first, area.head)
                  for s, _, r1, _, r2, _ in R.refs(text)]
            if any(on) or cell is not None and _of_lines(text, ws, tab, area) and host == ws.title:
                seen.append(1)
                if cell is not None and host == ws.title:
                    cells.add((cell.row, cell.column))
        return text
    R.each_formula(wb, look)
    return bool(seen), cells


def sums_table(ws, tab, area, values: list) -> bool:
    """The row is a total of the Excel table: by its name, or words and formulas over the table's own lines."""
    row = [(area.c0 + j, v) for j, v in enumerate(values) if v not in (None, "")]
    if XE._TOTAL.fullmatch(_name(values).strip()):
        return True
    if not all(isinstance(v, str) for _, v in row) or any(_filled_like(ws, area, c, v) for c, v in row if R._is_formula(v)):
        return False
    return any(XE._SUMMARY.search(v) and _of_lines(v, ws, tab, area) for _, v in row if R._is_formula(v))


class Below:
    """The rows of one edit for one sheet: `at` says from which of them on they go under its list, or under the total
    that is there. foot: the rows right under the list; total: one of them is its total; sums: the cells that add the
    list up when none is."""

    def __init__(self, ws, area, foot: list, lines: list, tab=None, total: bool = True, sums=()):
        self.ws, self.area, self.lines, self.n, self.tab, self.total, self.sums = ws, area, lines, len(lines), tab, total, set(sums)
        self.row_of: dict = {}                            # an old row -> one of its cells, which knows where it is now
        for (r, _), cell in ws._cells.items():
            self.row_of.setdefault(r, cell)
        self.foot, self.new, self.above, self.plain = foot, {}, [], None
        own = [{c: getattr(cell, "value", None) for c in range(area.c0, area.c1 + 1) if (cell := ws._cells.get((r, c)))} for r in foot]
        self.figures = {(r, c) for r, row in zip(foot, own) for c, v in row.items()
                        if v is not None and (not isinstance(v, str) or R._is_formula(v))}
        ends = (max(foot) + 1,) if foot else (area.last + 1, *([XE.table_end(tab) + 1] if tab else []))
        tries = [self._start(b) for b in dict.fromkeys((*ends, max(XE._values_by_row(ws)) + 1))]
        self.at, self.named, self.base = max(tries, key=lambda t: t[1])

    @classmethod
    def of(cls, wb, ws, lines: list):
        """None when nothing adds up the list the first of the lines belongs to."""
        first = next((v for v in lines if XE.trimmed(v)), None)
        if first is None:
            return None
        filled = XE._values_by_row(ws)
        area, tab = XE.list_for(ws, filled, XE.trimmed(first))
        if area is None:
            return None
        span, r, foot = range(area.c0, area.c1 + 1), area.tail or area.last + 1, []
        while any(c in filled.get(r, {}) for c in span):
            foot.append(r)
            r += 1
        if any(XE._is_total(ws, r, row := XE._row_values(ws, r, span)) or XE._adds_up(ws, r, row) for r in foot):
            return cls(ws, area, foot, lines, tab)
        read, sums = _added_up(wb, ws, tab, area)
        return cls(ws, area, foot, lines, tab, False, sums) if tab or read else None

    # ------------------------------------------------------------------ where the rows go
    def _reads(self, k: int, base: int, shown: bool = True):
        """What line k reads, counted from `base`: (rows of the total, single new lines, ranges of new lines).
        shown=False: without the cells that only show the one above them in their column, =C4."""
        foot, one, many = set(), set(), []
        for j, v in enumerate(self.lines[k]):
            if not R._is_formula(v) or not shown and re.fullmatch(rf"(?i)=\s*\+?\s*\$?{XE._letter(self.area.c0 + j)}\$?\d+\s*", _text(v)):
                continue
            for s, c1, r1, c2, r2, _ in R.refs(_text(v)):
                if s is not None and s.casefold() != self.ws.title.casefold():
                    continue
                if self._is_figure(r1, c1):
                    foot.add(r1)
                    if r2:
                        one |= {r - base for r in range(max(r1, base), r2 + 1) if r - base < k}
                elif base <= r1 < base + k:
                    if r2 is None:
                        one.add(r1 - base)
                    elif c1 == c2 and r1 <= r2 < base + k:
                        many.append(r1 - base)
        return foot, one, many

    def _is_figure(self, r: int, letters: str) -> bool:
        from openpyxl.utils import column_index_from_string as N
        return (r, N(letters)) in self.figures

    def _adds_up(self, k: int) -> bool:
        """Line k reads the whole list, or a cell that adds it up. The share of one line in all of them is that line's."""
        from openpyxl.utils import column_index_from_string as N
        forms = [_text(v) for v in self.lines[k] if R._is_formula(v)]
        return any((_of_lines(v, self.ws, self.tab, self.area) or any(
            r2 is None and (s is None or s.casefold() == self.ws.title.casefold()) and (r1, N(c1)) in self.sums for s, c1, r1, _, r2, _ in R.refs(v)))
            and not re.match(r"=\s*\$?[A-Za-z]{1,3}\$?\d+\s*/", v) for v in forms)

    def _reads_a_line(self, k: int) -> bool:
        """It names a line that was in the list before by itself."""
        return any(r2 is None and self.area.first <= r1 <= self.area.last and (s is None or s.casefold() == self.ws.title.casefold())
                   for v in self.lines[k] if R._is_formula(v) for s, _, r1, _, r2, _ in R.refs(_text(v)))

    def _is_line(self, values: list) -> bool:
        """A line of the list all the same: Share | 4 | =B5/$B$4, or a column that is worked out in every line."""
        c0, foot = self.area.c0, {c for _, c in self.figures} or {self.area.c0 + j for j in XE._figures(self.ws, self.area)}
        forms = [(c0 + j, v) for j, v in enumerate(values) if R._is_formula(v)]
        return any(_filled_like(self.ws, self.area, c, v) for c, v in forms) or bool(forms) and any(
            c0 + j in foot and v not in (None, "") and not R._is_formula(v) and (not isinstance(v, str) or XE.reads_as_figure(v))
            for j, v in enumerate(values))

    def _start(self, base: int):
        """(the first line that goes under the total, how many new lines the formulas name, base)"""
        body = (XE._row_values(self.ws, r, range(self.area.c0, self.area.c1 + 1)) for r in range(self.area.first, self.area.last + 1))
        has = [_name(row.values()) for row in body if len(row) > 1 and is_extra(list(row.values()))]
        counted = {bool(_CHARGE.search(name)) for name in has}                      # this list has such lines in it
        at, sure, named, reads = self.n, False, 0, []
        for k, values in enumerate(self.lines):
            foot, one, many = self._reads(k, base)
            whole = not self.total and self._adds_up(k)
            pulls = self._reads(k, base, False)[1] if not self.total and (whole or XE._LATEST.search(_name(values))) else one
            reads.append(pulls | set(many))                # Total | =SUM(T[In]) | =C4 shows the last line, which stays one
            if not XE.trimmed(values) or self._is_line(values) and not is_extra(values):
                reads[-1] = set()
                continue
            named += len(one) + len(many)
            if foot or many or whole:
                at, sure = min([at, k, *many, *(pulls if foot or whole else ())]), True
            elif len(one) > 1 and not self._reads_a_line(k) and XE._TOTAL.fullmatch(_name(values).strip()) and not any(is_extra(self.lines[i]) for i in one):
                at, sure = min(at, *one), True            # Total expenses | =B5+B6
            elif is_extra(values) and (bool(_CHARGE.search(_name(values))) not in counted or any(R._is_formula(v) for v in values)) or (
                    one and self.total):
                at = min(at, k)
        for k in range(self.n - 1, -1, -1) if sure else ():
            if k >= at:
                at = min([at, *reads[k]])
        while sure and 0 < at < self.n and self._is_heading(self.lines[at - 1]):
            at -= 1                                       # Expenses, over the lines of the second list
        return at, named, base

    def _is_heading(self, values: list) -> bool:
        row = [v for v in values if v not in (None, "")]
        return len(row) == 1 and isinstance(row[0], str) and not R._is_formula(row[0]) and any(
            not isinstance(v, str) or XE.reads_as_figure(v) for v in self.lines[self.lines.index(values) + 1])

    # ------------------------------------------------------------------ what their formulas read
    def placed(self, k: int, at: int, within: bool) -> None:
        cell = next((self.ws._cells[(at, c)] for c in range(1, self.ws.max_column + 1) if (at, c) in self.ws._cells), None)
        if cell is not None:
            self.new[k] = cell
            if at < self.row_of[self.foot[0]].row if self.foot else within:
                self.above.append(cell)

    def is_read(self, k: int) -> bool:
        """A later line works with line k. To show it is not to count it, when what adds up the list is still to come."""
        return any(k in one or any(m <= k for m in many) for _, one, many in (self._reads(j, self.base, self.total) for j in range(k + 1, self.n)))

    def _choose(self, values: list, k: int) -> None:
        """Were the rows counted from the sheet as it was (plain), or with the new lines already above the total?"""
        old, now = 0, 0
        for v in values:
            for s, c1, r1, _, r2, _ in R.refs(_text(v)) if R._is_formula(v) else ():
                if s is None or s.casefold() == self.ws.title.casefold():
                    for i, r in enumerate(self.foot, 1):
                        old = max(old, i if r1 == r else 0)
                        now = max(now, i if r1 == self.row_of[r].row else 0)
        extra = is_extra(values) or XE._AFTER_TOTAL.search(_name(values)) or XE._TOTAL.fullmatch(_name(values).strip())
        if old > now or (now and not old and not extra) or (not old and not now and self._reads(k, self.base)[1]):
            self.plain = True
        elif now:
            self.plain = False

    def moved(self, k: int):
        """A function (formula, the row it lands in) -> the formula with its references where those cells are now."""
        if self.above and self.plain is None:
            self._choose(self.lines[k], k)

        def one(r: int, at: int) -> int:
            i = r - self.base
            if i == k:
                return at
            if 0 <= i < self.n:
                return self.new[i].row if i in self.new else r
            return self.row_of[r].row if r in self.row_of else r

        def fix(text: str, at: int) -> str:
            rows = [r for s, _, r1, _, r2, _ in R.refs(text) if s is None or R._same(s, self.ws.title) for r in (r1, r2)]
            alone = bool({one(r, at) for r in rows if r} & {c.row for c in self.above})     # it has a new line by itself
            if not self.above and all(self.row_of[r].row == r for r in self.foot) and at == self.base + k:
                return text

            def sub(m):
                if m.group("skip") or not m.group("r1") or not R._same(R._sheet_of(m) or self.ws.title, self.ws.title):
                    return m.group(0)
                r1, r2 = int(m.group("r1")), int(m.group("r2") or 0)
                a, b = r1, r2
                if self.above and self.plain is not False and r2 == self.area.last and self.area.first - 1 <= r1 < r2 and not alone:
                    b = max(c.row for c in self.above)    # all of the list: with its new lines
                elif self.plain or not self.above:
                    a, b = one(r1, at), one(r2, at) if r2 else 0
                head = f"{m.group('sheet') or ''}{m.group('c1')}{m.group('a1')}{a}"
                return head + (f":{m.group('c2')}{m.group('a2')}{b}" if r2 else "")
            return R._REFS.sub(sub, text)
        return fix
