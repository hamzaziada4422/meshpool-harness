"""Rows added by one edit, in the order they are given.

A row for a list that was there before goes into that list, above its total (xl_edit.add_row). A report written line by
line is another thing: its next heading, its next lines and its next total belong under what was just written. So on a
sheet this edit fills from empty, after a total or an empty row this edit wrote, and from the heading of a new section
on, each row goes at the end, exactly as given. Tax, a budget or a second list go right under the total that was there
(xl_below), and what follows them too."""
from __future__ import annotations

import re

from meshpool_harness import xl_edit as XE
from meshpool_harness import xl_refs as R
from meshpool_harness.xl_below import Below
from meshpool_harness.xl_places import Places

# words that stand where an amount is not known yet: a line of the list, not the heading of a new one
_NO_FIGURE = re.compile(r"(?i)\W*|x|tb[acd]|n/?a|none|nil|free|included|pending|unknown|varies|various|unpaid|paid|غير معروف|لاحقا|مجان\w*")
_YEAR = re.compile(r"(?:19|20)\d\d")


def _blank(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


def _figure(v) -> bool:
    """A number, a date or a formula, also when it comes as text."""
    if isinstance(v, str):
        return R._is_formula(v) or XE.reads_as_figure(v)
    return v is not None and not isinstance(v, bool)


class Rows:
    """The add_row steps of one edit. steps: all its steps; op_of: a step's name, its aliases read."""

    def __init__(self, wb, steps: list, op_of):
        self.held = [ws for ws in wb.worksheets if XE._values_by_row(ws)]     # sheets that held something before
        self.active = wb.active.title
        self.on, self.gap, self.steps, self.op_of = set(), {}, steps, op_of
        self.below, self.plans, self.seen = set(), {}, {}  # sheets whose next row goes under the total, and why
        self.next = None                                  # room made for the lines that follow: (sheet, step, XE.Next)
        self.lines, self.places = {}, Places(wb, steps, op_of)          # the rows of each plan; where each cell is now
        self.at, self.astray = 0, ""                      # the row of the line added last; why that isn't where it was wanted

    def _coming(self, step) -> list:
        """The rows that follow `step` on the same sheet."""
        i = next((i for i, s in enumerate(self.steps) if s is step), len(self.steps))
        name = step.get("sheet") or self.active
        return [s["values"] for s in self.steps[i + 1:] if self.op_of(s) == "add_row" and s.get("values") is not None
                and (s.get("sheet") or self.active) == name]

    def rows_moved(self, ws) -> None:
        """A step put rows in or took rows out: what follows is counted from the sheet as it is after that."""
        self.next = None
        self.plans.pop(id(ws), None)
        self.seen.pop(id(ws), None)

    def _closes(self, ws, rows: dict, full: list, cols) -> bool:
        """The filled rows are only what closes the list over them: its totals, tax and the like, and notes with nothing but notes
        under them. A heading, or a line of the next list, is not."""
        new, total = self.places.view(ws).new, False
        for i, r in enumerate(full):
            if XE._is_total(ws, r, rows[r]):
                total = True
            elif len(rows[r]) == 1:                       # a note: from here on there is nothing else
                return not any(len(rows[n]) > 1 or _figure(*rows[n].values()) for n in full[i:]) and not any(
                    sum(1 for x in cols if (c := ws._cells.get((n, x))) and not _blank(c.value)) > 1 for n in range(full[-1] + 1, ws.max_row + 1) if n not in new)
            elif not (total and any(_figure(v) for v in rows[r].values()) and XE._under_total(ws, r, rows[r])):
                return False
        return True

    def _elsewhere(self, ws, after: int, key: str = "after") -> str:
        """Why the line just added is not where the step's `after` (key: or its `row`) wants it, or "". It goes into its list, above the
        total, whatever `after` says, so that must be a row it stands under anyway, or one that closes the list."""
        view, at, cols = self.places.view(ws), self.at, range(1, ws.max_column + 1)
        for a in {after, view.row(after)} if after in view.new else {max(0, after) and view.row(after)}:
            rows = {r: {x: c.value for x in cols if (c := ws._cells.get((r, x))) and not _blank(c.value)} for r in range(min(a, at) + 1, max(a + 1, at))
                    if a in view.new or r not in view.new}
            full = [r for r in rows if rows[r]]
            if not full or a > at and self._closes(ws, rows, full, cols):
                return ""
        row = max(0, after) + 1
        there = f"in row {row}" if key == "row" else f"under row {after}" if after > 0 else "at the top"
        return (f"add_row puts a line at the end of its list, above the total, so this one would have gone to row {at} of {ws.title}, not {there}. If the end of the list is right, "
                f"leave `{key}` out. For a line {there}: insert_rows{{row: {row}}}, then set_range{{start: \"A{row}\"}}, with the formulas that the lines around it have"
                + (f". A total over rows that end at row {after} does not take the new row in by itself: set_cell its formula too, one row lower than now" if after > 1 else ""))

    def add(self, wb, ws, step: dict) -> str:
        """Add one row; returns what was done, "" when the step has no values at all. astray: see _elsewhere."""
        after, row = step.get("after"), step.get("row")
        key = "row" if after is None and row and row > 0 else "after"
        after = row - 1 if key == "row" else after         # the row it should be: under the one before
        view = self.places.view(ws) if any(ws is w for w in self.held) else self.places.views.get(id(ws))
        past = bool(after is not None and view and after > len(view.rows))
        text = self._put(wb, ws, step)
        self.astray = self._elsewhere(ws, after, key) if text and after is not None and not past else ""       # past everything: the end
        if text and key == "row" and not self.astray and self.at != row:
            text += f" (not row {row}: add_row puts a line at the end of its list)"
        return text

    def _put(self, wb, ws, step: dict) -> str:
        plan = self.plans.get(id(ws))
        if self.next and self.next[0] is step:
            return self._go_on(ws, plan)
        self.places.before(ws)
        probe = next((ws._cells[k] for k in [max(ws._cells, default=None)] if k), None)
        was = probe.row if probe is not None else 0
        text, at, within = self._add(wb, ws, step)
        if at:
            self.at = at
            new = self.plans.get(id(ws))
            first = new is not None and plan is None and new.named and not self.places.view(ws).moved()
            down, n = probe.row - was if probe is not None else 0, 1 + (self.next[1].left if self.next else 0)
            for i in range(n):                            # with the lines there is room for now
                self.places.landed(ws, at + i, down // n, within, new.base if first and not i else 0)
        elif text:
            self.places.skipped(ws)
        return text

    def _add(self, wb, ws, step: dict) -> tuple[str, int, bool]:
        """(what was done, the row, whether it went into the list)"""
        values, key = step.get("values"), id(ws)
        if values is None:
            return "", 0, False
        values, coming = XE.trimmed(values), self._coming(step)
        old = any(ws is w for w in self.held)
        if old and key not in self.plans:
            self.places.view(ws)
            self.lines[key] = [[self.places.formula(v, ws, own=True) if R._is_formula(v) else v for v in r] for r in (values, *coming)]
            self.plans[key] = Below.of(wb, ws, self.lines[key])
        plan, k = self.plans.get(key), self.seen.get(key, 0)
        if old:                                           # what they read on other sheets is found as each row goes in
            values = [self.places.formula(v, ws, own=False) if R._is_formula(v) else v for v in XE.trimmed(self.lines[key][k])]
        self.seen[key] = k + 1
        if not values:                                    # a spacer
            self.gap[key] = self.gap.get(key, 0) + 1
            self.on.add(key)
            self.at = max(XE._values_by_row(ws), default=0) + self.gap[key]
            return f"an empty row left at the end of {ws.title}", 0, False
        moved = plan.moved(k) if plan else None
        if key in self.on or not old or key not in self.below and _new_section(ws, values, coming):
            self.on.add(key)
            text, at = self._at_the_end(ws, values, old, moved)
            if plan:
                plan.placed(k, at, False)
            return text, at, False
        if key not in self.below and plan and k >= plan.at:
            self.below.add(key)
        under = key in self.below
        tab = (XE._table_for(ws, len(values)) or (0, None))[1] if not under else None
        text, at, room = XE.place_row(wb, ws, values, under, moved, [] if under else self._following(ws, step, plan, k))
        if room:
            self.next = (self._after(step), room)
        note = text.startswith("note")
        if at and not under and (XE.is_total_line(ws, values) if not tab else at > XE.table_end(tab) and not note):
            under = True
            (self.below if plan or tab else self.on).add(key)
        if plan:
            plan.placed(k, at, not under and not note)
        if under and any(_figure(v) and not R._is_formula(v) for v in values) and not XE.is_total_line(ws, values) and not (plan and plan.is_read(k)):
            text += " under the total, which does not count it (if it should, put it in a row inserted above the total)" if not plan or plan.total else (
                f" under the {'table' if plan.tab else 'list'}, so what adds that up does not count it (if it should, put it in a row inserted inside)")
        return text, at, not under and not note

    # ------------------------------------------------------------------ many lines for one list
    def _after(self, step):
        i = next((i for i, s in enumerate(self.steps) if s is step), len(self.steps))
        return self.steps[i + 1] if i + 1 < len(self.steps) else None

    def _following(self, ws, step, plan, k: int) -> list:
        """The lines that come straight after this one, up to the first that may go elsewhere."""
        i, out = next((i for i, s in enumerate(self.steps) if s is step), len(self.steps)), []
        lines = self.lines[id(ws)]
        for j, s in enumerate(self.steps[i + 1:], k + 1):
            if self.op_of(s) != "add_row" or s.get("values") is None or (s.get("sheet") or self.active) != ws.title or any(
                    s.get(x) for x in ("cell", "range", "start")) or (
                    plan and j >= plan.at) or not (line := XE.trimmed(lines[j])) or any(R._is_formula(v) and "!" in v for v in line):
                break
            out.append(line)
        return out

    def _go_on(self, ws, plan) -> str:
        step, room = self.next
        key = id(ws)
        k = self.seen[key]
        self.seen[key] = k + 1
        text, self.at = text, at = room.put(ws, self.lines[key][k])
        self.next = (self._after(step), room) if room.left else None
        if plan:
            plan.placed(k, at, True)
        return text

    def _at_the_end(self, ws, values: list, old: bool, moved=None) -> tuple[str, int]:
        filled, gap = XE._values_by_row(ws), self.gap.pop(id(ws), 0)
        last = max(filled, default=0)
        at = last + 1 + gap
        c0 = 1 if _blank(values[0]) else min((c for row in filled.values() for c in row), default=1)
        total = XE.is_total_line(ws, values)
        for j, v in enumerate(values):
            if v is None:
                continue
            cell, _ = XE.one_cell(ws, ws.cell(at, c0 + j).coordinate)
            XE.put(ws, cell, moved(v, at) if moved and R._is_formula(v) else v)
            up = XE.above(ws, cell)
            if up is not None and cell.number_format == "General" and _shown_alike(up, cell, total):
                cell.number_format = up.number_format
                XE.make_room(ws, cell)
        if total:
            XE.embolden(ws, at, range(c0, c0 + len(values)))
        text = f"row {at} added to {ws.title}"
        if old and not gap and not total and last and any(_figure(v) for v in values):
            above = {c: v for c, v in filled[last].items() if c >= c0}
            if XE._is_total(ws, last, above) and not XE._under_total(ws, at, dict(enumerate(values, c0))):
                text += (f" below the total in row {last}, which does not count it (if it belongs in the list, add it "
                         "before the total)")
        return text, at


def _shown_alike(up, cell, total: bool) -> bool:
    """The figure under another is shown the same way: an amount under an amount, a total under what it adds up."""
    from openpyxl.styles.numbers import is_date_format
    a, b = up.value, cell.value
    if isinstance(a, (str, bool)) and not R._is_formula(a) or a is None or up.number_format == "@":
        return False
    if R._is_formula(b):
        return total and not is_date_format(up.number_format)
    return isinstance(b, (int, float)) and not isinstance(b, bool) and "%" not in up.number_format and not is_date_format(up.number_format)


def _new_section(ws, values: list, coming: list) -> bool:
    """The row is the heading of a new list under the one on the sheet, which has its total: words over what the rows
    after it fill with figures (Region | Sales, then North | 10), or a title over such a heading."""
    if XE._table_for(ws, len(values)) or any(isinstance(v, bool) or _figure(v) and not _YEAR.fullmatch(str(v).strip()) for v in values):
        return False
    area = XE._find_list(ws, XE._values_by_row(ws), values)
    if area is None or not area.tail:
        return False
    if XE.repeats_head(ws, area, values):
        return True
    if not coming:
        return False
    if len([v for v in values if not _blank(v)]) == 1 and isinstance(values[0], str) and not _figure(values[0]):
        return len(coming) > 1 and _heading(ws, area, coming[0], coming[1])
    return _heading(ws, area, values, coming[0])


def _heading(ws, area, values: list, after: list) -> bool:
    row = [v for v in values if not _blank(v)]
    years = [str(v).strip() for v in row if _YEAR.fullmatch(str(v).strip())]
    if len(row) < 2 or not isinstance(row[0], str) or any(_figure(v) for v in row if str(v).strip() not in years):
        return False
    if years:
        return len(years) > 1 and all(int(b) - int(a) == 1 for a, b in zip(years, years[1:]))
    small = any(isinstance(v, str) and v.islower() for v in XE._row_values(ws, area.head, range(area.c0, area.c1 + 1)).values()) if area.head else False
    over = [str(v).strip() for v, n in zip(values, after) if not _blank(v) and _figure(n)]
    return bool(over) and all(not _NO_FIGURE.fullmatch(v) and (small or not v.islower()) for v in over)
