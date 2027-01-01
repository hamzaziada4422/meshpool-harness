"""Drop-downs that offer a list which got a new line: =List!$A$2:$A$6 in Out!B1 has to end on row 7, or the new line can't be picked.

grow() is for add_row, which knows the list. inserted() and settle() are for rows that one step inserts right under a list and a later one fills: whether
they are lines of it is known when all steps are done. What a newer Excel keeps of this kind in a place of its own, which openpyxl doesn't read, is done in the
file's own XML when it is saved (newer(), called by xl_carry), by what was noted here."""
from __future__ import annotations

import re
from html import unescape
from typing import NamedTuple
from xml.sax.saxutils import escape

from meshpool_harness import xl_refs as R


class Longer(NamedTuple):
    """A list whose last line was `last` and is `last + by`; counted after the first `moves` of xl_refs.moves."""
    moves: int
    title: str
    starts: frozenset                                 # the rows a range over the whole list may begin on
    cols: dict                                        # {column: how many of the new lines have something there}
    last: int


def _noted(wb) -> list:
    if not hasattr(wb, "_mh_longer"):
        wb._mh_longer = []
    return wb._mh_longer


def _range(text, host: str, title: str):
    """(first row, last row, column, both rows with $) when the text is one range in one column of that sheet, and nothing else."""
    m = R._REFS.fullmatch(str(text or "").strip().removeprefix("=").strip())
    if m is None or m["skip"] or not m["r1"] or not R._same(R._sheet_of(m) or host, title):
        return None
    a, b = int(m["r1"]), int(m["r2"] or m["r1"])
    return (a, b, R._number(m["c1"]), bool(m["a1"] and (m["a2"] or not m["r2"]))) if R._number(m["c2"] or m["c1"]) == R._number(m["c1"]) else None


def _new_end(text: str, host: str, sqref, x: Longer):
    """The text with the new lines in it; "" when it ends on the last line but nobody can tell whether it means the list; None when it has nothing to do with it."""
    got = _range(text, host, x.title)
    if got is None or got[1] != x.last or not x.cols.get(got[2]):
        return None
    first, last, _, fixed = got
    if first not in x.starts or first == last or not fixed and re.search(r"[\s:]", str(sqref)):
        return ""
    return re.sub(rf"{last}(\s*)$", rf"{last + x.cols[got[2]]}\1", text)


def _offer(wb, x: Longer) -> list[str]:
    met = []
    for ws in wb.worksheets:
        for dv in ws.data_validations.dataValidation:
            if dv.type == "list" and isinstance(dv.formula1, str) and (new := _new_end(dv.formula1, ws.title, dv.sqref, x)) is not None:
                met.append((f"{ws.title}!{str(dv.sqref).split()[0]}", dv.formula1, new))
                dv.formula1 = new or dv.formula1
    return _said(met, x)


def _said(met: list, x: Longer) -> list[str]:
    """met: (where the drop-down is, its range, the new range or "")"""
    out = []
    for grew in (True, False):
        them = [(at, text) for at, text, new in met if bool(new) == grew]
        if not them:
            continue
        (at, text), n = them[0], len(them)
        who = f"the drop-down in {at}" + ("" if grew else f" ({text.lstrip('=')[:60]})") + (f" and {n - 1} more" if n > 1 else "")
        what = "it" if max(x.cols.values()) == 1 else "them"
        out.append(f"{who} offer{'s' if n == 1 else ''} {what} too" if grew else
                   f"{who} do{'es' if n == 1 else ''} not offer the new row {x.last + 1} of {x.title}: change the range if it should")
    return out


def grow(wb, ws, last: int, starts, cols: dict) -> list[str]:
    """add_row put lines behind row `last`. Returns what to say."""
    x = Longer(len(R.moves(wb)), ws.title, frozenset(starts), cols, last)
    _noted(wb).append(x)
    return _offer(wb, x)


def inserted(wb, ws, at: int, n: int) -> None:
    """A step put n empty rows in before row `at`."""
    if at > 1:
        _noted(wb).append(Longer(len(R.moves(wb)), ws.title, frozenset(), {0: n}, at - 1))


def _now(wb, x: Longer) -> Longer | None:
    """The same, with its rows where they are after all steps."""
    title, rows, starts = x.title, [x.last], set(x.starts)
    for m in R.moves(wb)[x.moves:]:
        if isinstance(m, R.Moved) and R._same(m.sheet, title) and m.axis == "row":
            to = R.Map("row", m.at, m.n)
            rows, starts = [to.one(r) for r in rows if r], {to.one(r) for r in starts} - {None}
        elif isinstance(m, R.Moved) and R._same(m.sheet, title):
            to = R.Map("col", m.at, m.n)
            x = x._replace(cols={c and to.one(c): n for c, n in x.cols.items()})
        elif m[0] == "rename" and R._same(m[1], title):
            title = m[2]
    return x._replace(title=title, last=rows[0], starts=frozenset(starts), moves=len(R.moves(wb))) if rows and rows[0] and any(w.title == title for w in wb.worksheets) else None


def settle(wb) -> list[str]:
    """After all steps: inserted rows that are lines of the list over them now. Returns what to say."""
    from meshpool_harness import xl_edit as XE
    out, notes = [], [y for x in _noted(wb) if (y := _now(wb, x)) is not None]
    wb._mh_longer = []
    for x in notes:
        if 0 in x.cols:                                   # inserted(): which columns have something, and is it the same list
            ws, n = wb[x.title], x.cols[0]
            cols = {}
            for c in {c for r, c in ws._cells if r == x.last + 1}:
                k = next((k for k in range(n) if getattr(ws._cells.get((x.last + 1 + k, c)), "value", None) in (None, "")), n)
                if k:
                    cols[c] = k
            if not cols:
                continue
            line = [getattr(ws._cells.get((x.last + 1, c)), "value", None) for c in range(min(cols), max(cols) + 1)]
            area = XE.list_with(ws, line, x.last)
            same = area is not None and x.last + 1 <= area.last
            x = x._replace(cols=cols, starts=frozenset(XE._starts(ws, area, range(area.c0, area.c1 + 1))) if same else frozenset())
            out += _offer(wb, x)
        wb._mh_longer.append(x)
    return out


_RULE = re.compile(r"<(?P<p>(?:[\w.-]+:)?)dataValidation(?=[\s>])(?P<at>[^<>]*)>.*?</(?P=p)dataValidation>", re.S)


def newer(wb, title: str, xml: str) -> tuple[str, list[str]]:
    """The same for the drop-downs of Excel 2010 in the XML of sheet `title`: (the XML, what to say)."""
    met: list = []                                    # (the list, where, its range, the new one)

    def rule(m):
        sqref = re.search(r"<(?:[\w.-]+:)?sqref>([^<]*)<", m[0])
        form = re.search(r"<(?:[\w.-]+:)?formula1>\s*<(?:[\w.-]+:)?f>([^<]*)<", m[0])
        if sqref is None or form is None or not re.search(r"""\stype=["']list["']""", m["at"]):
            return m[0]
        was = text = unescape(form[1])
        for x in getattr(wb, "_mh_longer", None) or []:
            if (new := _new_end(text, title, sqref[1], x)) is not None:
                met.append((x, f"{title}!{sqref[1].split()[0]}", text, new))
                text = new or text
        return m[0] if text == was else m[0][:form.start(1)] + escape(text) + m[0][form.end(1):]
    xml = _RULE.sub(rule, xml)
    return xml, [y for x in getattr(wb, "_mh_longer", None) or [] for y in _said([m[1:] for m in met if m[0] is x], x)]
