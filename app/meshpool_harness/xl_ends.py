"""Where a list begins and ends, read from what its totals add up and not from what they are called: a total that stands
on top of the list, a total below it after an empty row, and a running balance, where one total is carried on into the
lines after it."""
from __future__ import annotations

import re

from meshpool_harness import xl_edit as XE
from meshpool_harness import xl_refs as R


def _text(v) -> str:
    v = getattr(v, "text", v)
    return v if R._is_formula(v) else ""


def _adds_below(ws, row: int, v, least: int = 2) -> tuple[int, int] | None:
    """(first, last) of the rows below `row` that a formula adds up: =SUM(B3:B9), =B3+B4."""
    text = _text(v)
    if not text or not (XE._SUMMARY.search(text) or "+" in text or least < 2):
        return None
    refs = [(r1, r2) for s, c1, r1, c2, r2, _ in R.refs(text) if s is None or R._same(s, ws.title)]
    spans = [(r1, r2) for r1, r2 in refs if r2 and row < r1 <= r2]
    if XE._SUMMARY.search(text) and spans:
        return max(spans, key=lambda r: r[1] - r[0])
    ones = sorted(r1 for r1, r2 in refs if not r2)
    if len(ones) >= least and ones[0] > row and ones == list(range(ones[0], ones[-1] + 1)) and re.fullmatch(r"=[\s+$A-Za-z\d]+", text):
        return ones[0], ones[-1]
    return None


def under_top_total(ws, run: list, rows: dict) -> list:
    """The rows of a block without a total that stands on its list: Total | =SUM(B3:B9) right over Item | Cost."""
    def ends(r):                                          # the list's last line: nothing, or its other total, follows
        n = run.index(r) + 1 if r in run else 0
        return n and (n == len(run) or XE._is_total(ws, run[n], rows[run[n]]))
    at = 0
    for i, k in enumerate(run[:-1]):
        for c, v in rows[k].items():
            got = _adds_below(ws, k, v, 1 if XE.is_total_name(rows[k]) else 2)
            if not got or got[0] not in run:
                continue
            heads = [r for r in run[i + 1:run.index(got[0]) + 1] if len(rows[r]) > 1 and not XE._has_figure(rows[r])]
            if heads:
                at = max(at, run.index(heads[-1]))
            elif ends(got[1]) and not _text(rows[run[i + 1]].get(c)):         # not a column worked out in every line
                at = max(at, run.index(got[0]))
    return run[at:]


def carried_on(ws, row: int, rows: dict, total: int) -> bool:
    """The line takes the total up and adds every line after it: Closing Feb | =B4+B5 after Closing Jan in row 4."""
    between = {k for k in rows if total <= k < row}
    for c, v in rows[row].items():
        text, L = _text(v), XE._letter(c)
        if not text:
            continue
        got = {r for s, c1, r1, c2, r2, _ in R.refs(text) if s is None and c1 == L and c2 in (None, L)
               for r in (range(r1, r2 + 1) if r2 and r2 < row else (r1,))} & set(rows)
        if got != between or len(between) < 2:
            continue
        if re.fullmatch(rf"=\s*SUM\(\s*\$?{L}\$?\d+\s*:\s*\$?{L}\$?\d+\s*\)\s*", text, re.I) or (
                "+" in text and re.fullmatch(rf"=[\s+]*\$?{L}\$?{total}(?:\s*[+-]\s*\$?{L}\$?\d+)+\s*", text, re.I)):
            return True
    return False


def runs_on(ws, run: list, rows: dict, total: int) -> int:
    """The last line of run that carries `total` on, when neither is called a total: a cash book, month after month.
    0 when there is none. The same formulas under a Subtotal are its shipping and its Total."""
    end = total
    for r in run if not XE.is_total_name(rows[total]) else ():
        if r > end and not XE.is_total_name(rows[r]) and carried_on(ws, r, rows, end):
            end = r
    return end if end > total else 0


def foot_total(ws, run: list, rows: dict, first: int, last: int, over: int) -> int:
    """The row of a block after an empty row that adds up all of the list first..last above it: then the block is the
    foot of that list, whatever its lines are called. 0 when it is not, or when the block has a total of lines of its own."""
    at = 0
    for r in run:
        got = XE._adds_up(ws, r, rows[r])
        if not got:
            continue
        if not at and last <= got[1] < run[0] and (got[0] <= first + 1 or over and over < got[0] <= over + 2):
            at = r
        elif run[0] <= got[0] and (not at or got[0] < at):
            return 0
    return at


def leave_out(ws, filled: dict, area, at: int, down: int) -> list[str]:
    """What to say of a figure that may be the list's total and does not count the row put in at `at` (what was there is
    `down` rows lower now): All together | =B2 for the only line there was, or Total | 150, typed, on top of the list."""
    said, span, order = [], range(area.c0, area.c1 + 1), sorted(filled)
    for n, r in enumerate(order[1:], 1):
        up = order[n - 1]
        for c in span if up in (area.first, area.last) or n < 5 else ():
            now = ws._cells.get((r + down if r >= at else r, c))
            v = _text(getattr(now, "value", None)).replace("$", "").replace(" ", "").upper()
            before = filled[order[n - 2]].get(c) if n > 1 else None
            if v == f"={XE._letter(c)}{up}" and XE._has_figure({c: filled[up].get(c, "")}) and (
                    before is None or not XE._has_figure({c: before})):
                said.append(f"{now.coordinate} ({v}) reads only the line above it, so it does not count the new row")
    for r in order[:12]:                                  # the first rows: what stands on top of a list
        head = next((k for k in order if k > r and len(filled[k]) > 1 and not XE._has_figure(filled[k])), at)
        for c, v in filled[r].items() if r < head < at else ():
            lines = [x for k in order if head < k < at and isinstance(x := filled[k].get(c), (int, float))]
            if c in span and len(lines) > (not XE.is_total_name(filled[r])) and isinstance(v, (int, float)) and abs(sum(lines) - v) < .005:
                said.append(f"the total in {XE._letter(c)}{r} is a typed number, so it does not count the new row: make it a formula")
    return said[:2]
