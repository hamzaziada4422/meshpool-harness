"""The sign of a line in a total. No code knows from a label whether a line is added or taken away: a loan and its interest, a price and its fees and
a provision carried forward are all added. So a fault is only what the workbook itself contradicts:

  the same line is taken away in one column of a total and added in the next, or
  a check of the workbook does not hold, and holds once the line is taken away.

Everything else that may be one (a loss or cost above zero that is added) is a question for whoever builds the file.

    findings(wb, vals, value, names, skip, cost, failed) -> (certain, asked), each [(sheet, cell, words)]"""
from __future__ import annotations

from collections import Counter

from openpyxl.formula.tokenizer import Token
from openpyxl.formula.translate import Translator
from openpyxl.utils.cell import coordinate_from_string, get_column_letter, range_boundaries

from engines.forge.plain_budget import _tokens
from meshpool_harness import xl_cells as XC


def _figure(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _terms(fx: str) -> list[tuple[int, str, str]]:
    """(place, "+" or "-", reference) of what a formula adds and takes away outside every call: no factor, no divisor, no range."""
    toks, out, deep = _tokens(fx), [], 0
    for i, t in enumerate(toks):
        deep += (t.subtype == Token.OPEN) - (t.subtype == Token.CLOSE)
        if deep or t.type != Token.OPERAND or t.subtype != Token.RANGE or ":" in t.value or i + 1 < len(toks) and toks[i + 1].value not in ("+", "-"):
            continue
        before = toks[i - 1].value if i else "+"
        if before in ("+", "-"):
            out.append((i, before, t.value))
    return out


def _cell(ref: str, host: str, names: dict, sheets) -> tuple[str, str] | None:
    """The (sheet, A1) a reference or a defined name points at."""
    for x in (ref, str(names.get(ref.rpartition("!")[2].upper()) or "")):
        sheet, bang, at = x.replace("$", "").rpartition("!")
        try:
            range_boundaries(at)
        except (TypeError, ValueError):
            continue
        sheet = sheet.strip("'").replace("''", "'") if bang else host
        return (sheet, at.upper()) if ":" not in at and sheet in sheets else None
    return None


def _turned(fx: str, at: str, to: str, other: str) -> int | None:
    """The place of the one term that two neighbours treat differently, all else being the same formula. Two terms that change places are a
    difference told the other way round, which is no fault."""
    if {fx.count(x) - other.count(x) for x in "+-"} != {1, -1}:
        return None                                                # the most of them: the same formula, with no term turned round
    mine, theirs = _tokens(Translator(fx, at).translate_formula(to)), _tokens(other)
    if len(mine) != len(theirs):
        return None
    apart = [i for i, (a, b) in enumerate(zip(mine, theirs)) if a.value != b.value]
    return apart[0] + 1 if len(apart) == 1 and {mine[apart[0]].value, theirs[apart[0]].value} == {"+", "-"} \
        and any(i == apart[0] + 1 for i, _, _ in _terms(other)) else None


def findings(wb, vals, value, names: dict, skip, cost, failed: list) -> tuple[list, list]:
    """value(sheet, cell); names: the defined names, in capitals; skip(sheet): its formulas are not looked at; cost(sheet, row): the label of a line
    that is a loss or a cost, or ""; failed: the checks that do not hold."""
    certain, asked, book = [], {}, None
    q = XC.quote_sheet
    for ws in wb.worksheets:
        if skip(ws.title):
            continue
        for row in ws.iter_rows():
            fx = {c.column: c for c in row if isinstance(c.value, str) and c.value.startswith("=") and ("+" in c.value or "-" in c.value)}
            said: dict = {}                                        # {place of a term: {column: its sign}}
            for col in sorted(fx):
                a, b = fx[col], fx.get(col + 1)
                if b is None or (i := _turned(a.value, a.coordinate, b.coordinate, b.value)) is None:
                    continue
                for c in (x for x in fx.values() if len(_terms(x.value)) > 1):
                    said.setdefault(i, {}).update({c.column: (s, ref) for k, s, ref in _terms(c.value) if k == i})
            for by in said.values():
                worth = {c: value(*x) for c, (_, ref) in by.items() if (x := _cell(ref, ws.title, names, wb.sheetnames))}
                for up in (True, False):                           # a line that changes its own sign may well be treated differently
                    same = {c: by[c][0] for c, x in worth.items() if _figure(x) and x and (x > 0) == up}
                    signs = Counter(same.values())
                    if len(signs) == 2:
                        odd = min(signs, key=lambda s: (signs[s], s != "+"))
                        cells = [f"{get_column_letter(c)}{row[0].row}" for c in sorted(same) if same[c] == odd]
                        rest = [f"{get_column_letter(c)}{row[0].row}" for c in sorted(same) if same[c] != odd]
                        what = {True: ("adds", "take it away"), False: ("takes away", "add it")}[odd == "+"]
                        certain.append((ws.title, cells[0], f"{q(ws.title)}!{XC.cell_list(cells, 8)} {what[0]} {by[min(c for c in same if same[c] == odd)][1]}, while the same total "
                                        f"in {XC.cell_list(rest, 8)} {'takes' if odd == '+' else 'adds'} that line {'away' if odd == '+' else 'too'}. Treat it the same way in every column."))
            for c in (x for x in fx.values() if "+" in x.value):
                terms = [(s, ref, x) for _, s, ref in _terms(c.value) if (x := _cell(ref, ws.title, names, wb.sheetnames))]
                lines = [(s, ref, x, cost(x[0], coordinate_from_string(x[1])[1])) for s, ref, x in terms]
                if len(_terms(c.value)) == len(lines) and all(lab for *_, lab in lines) or c.coordinate in {at for sh, at, _ in certain if sh == ws.title}:
                    continue                                       # a sum of costs
                for s, ref, x, lab in lines:
                    if not lab or s != "+" or not _figure(worth := value(*x)) or worth <= 0:
                        continue
                    for check in failed[:8]:                           # does the workbook's own check hold once the line is taken away?
                        if book is None:
                            from engines.forge.check_words import _Book
                            book = _Book(wb, vals)
                        now, here = value(*check), (ws.title, c.coordinate)
                        if _figure(value(*here)) and book.run(check, {}) == book.now(check) != (then := book.run(check, book.after(check, {here: value(*here) - 2 * worth}))) and then is not None:
                            certain.append((*here, f"{q(ws.title)}!{c.coordinate} adds '{lab}' ({worth:,.4g}) in {c.value}, and the check {q(check[0])}!{check[1]} says '{now}'. "
                                            "It holds once the line is taken away: store it below zero, or subtract it."))
                            break
                    else:
                        beside = [n for k in range(1, (wb[x[0]].max_column or 0) + 1) if (at := f"{get_column_letter(k)}{coordinate_from_string(x[1])[1]}") != x[1]
                                  and _figure(n := value(x[0], at)) and n]
                        below = sum(n < 0 for n in beside) > len(beside) / 2
                        if below and not _alike(ws, c):
                            continue                               # a part of a cost is taken back: a booking made twice
                        asked.setdefault((ws.title, c.row, lab), (ws.title, c.coordinate, f"{q(ws.title)}!{c.coordinate} adds '{lab}' ({worth:,.4g}, above zero) in {c.value}"
                                         + (", and the other figures of that line are below zero" if below else "") + ". Is it meant to be added, like the interest on a loan or the "
                                         "fees on a price? Change it only when it should lower the total."))
    return certain, list(asked.values())


def _alike(ws, c) -> bool:
    """The cell beside it holds the same formula: one line over several periods."""
    return any(ws.cell(c.row, k).value == Translator(c.value, c.coordinate).translate_formula(f"{get_column_letter(k)}{c.row}") for k in (c.column - 1, c.column + 1) if k)
