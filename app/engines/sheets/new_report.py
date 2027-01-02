"""A new report arrives: the workbook that the person has is brought up to date, and what changed is listed.

    compare("model.xlsx", fin)                      # what the report prints otherwise, and the empty cells that it fills
    update("model.xlsx", fin, "model 2025.xlsx")    # the same, written into a copy, with a sheet "Changes"

fin: what scanned.read_financials gives. Their labels find the printed ones (own_lines.py); `map` says it where the names differ. A difference within
the rounding of the print, another unit or a cost without brackets is none. A figure that already stands in the year of the report itself is a forecast
or a first count: it is asked about, never replaced. Beside each old figure
stands where it was printed, as the workbook or an older report says it. No column is added: that is rolling a model forward, and it is said."""
from __future__ import annotations

import math
import re
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, PatternFill
from openpyxl.worksheet.hyperlink import Hyperlink

from engines.sheets import builder as B, fill_in as F, own_lines as O, scanned as SN, sourced as S, words as W
from engines.sheets.graph import letters, terms
from engines.sheets.trace import place
from meshpool_harness import fsio

CHANGES = "Changes"
_OURS = re.compile(r"([^\n]+, page \d+: [^\n]+)(?:\nBefore: .*)?")       # the note that update() writes on a figure


def _own(t: F.Template, rep: O.Report, prints: dict | None = None) -> tuple:
    """([(label, year, cell, what stands there)] of the actuals in the workbook, {sheet: the years of its columns}, {(sheet, row): its table},
    questions about columns of another period). prints: the sheets As printed that the file holds. What stands there is a print: nothing is filled in, and a
    figure that has been replaced since is none of the workbook's."""
    b, out, years, tables, asked = t.b, [], {}, {}, []
    for sh in b.sheets:
        if W.budget(sh):
            continue
        found, open_ = O.year_tables(b, sh, rep)
        asked += open_
        for r0, heads, down in found:
            ycol, other = O._years(heads, rep)
            years.setdefault(sh, set()).update(ycol.values())
            asked += O.left_columns(b, sh, heads, down, ycol, other, rep)
            gone = O.replaced(b, sh, prints[sh]) if prints and sh in prints else None
            for r in down:
                if gone is not None and r not in prints[sh]:
                    continue
                row = {c: b.cells.get((sh, r, c)) for c in ycol}
                known = any(x is not None and (x.typed or _taken(b, x) is not None) for x in row.values())
                tables[sh, r] = sh, r0
                for c, y in ycol.items():
                    x, k = row[c], (sh, r, c)
                    if gone is not None and (x is None or (r, c) in gone):
                        continue
                    label = b.row_name(sh, r, c)[0]
                    if label and (x is not None and (x.num or x.f) and not b.is_ratio(x) or x is None and (known or k in t.places) and not isinstance(b.wb[sh]._cells.get((r, c)), F.MergedCell)):
                        out.append((label, y, k, x))
    return out, years, tables, list(dict.fromkeys(asked))


def _taken(b, x) -> float | None:
    """The figure that a cell only takes over from typed ones of other sheets, as the years that an earlier report filled do: ='As printed'!E6*'As printed'!$E$5.
    None for a figure of its own and for what is worked out on the sheet."""
    if not x.f or x.tree is None or not x.refs or any(n[1] == x.sheet or n[2:4] != n[4:6] or (y := b.cells.get(n[1:4])) is None or not y.typed or not y.num for n in x.refs):
        return None

    def value(n) -> float:
        if n[0] == "n":
            return n[1]
        if n[0] == "r":
            return b.cells[n[1:4]].v
        if n[0] == "u" and n[1] in "+-":
            return value(n[2]) * (-1 if n[1] == "-" else 1)
        if n[0] == "o" and n[1] in "+-*/":
            p, q = value(n[2]), value(n[3])
            return p + q if n[1] == "+" else p - q if n[1] == "-" else p * q if n[1] == "*" else p / q
        raise ValueError(n[0])
    try:
        return round(value(x.tree), 9)
    except (ValueError, ZeroDivisionError):
        return None


def compare(workbook, fin, map: dict | None = None, older: tuple = ()) -> dict:
    """{"changes": figures that the report prints otherwise, "fill": empty cells that it fills, "ask": figures that are left as they are and asked
    about, "unmatched": their lines without a printed one, "notes": sentences for the person}. older: reports of earlier years, for the page of an old figure."""
    return _compare(F.Template(workbook), fin, map or {}, older)[0]


def _said_there(b, x) -> str:
    """What the workbook says of where a figure comes from."""
    note = getattr(b.wb[x.sheet]._cells.get((x.r, x.c)), "comment", None)
    if note is not None and (ours := _OURS.fullmatch(str(note.text).strip())):      # the row may still name the report before that one
        return ours[1]
    s = S.source_of(b, x)
    if s is None:
        return ""
    bits = [s.said, *(f"{h} {v}".strip() if re.fullmatch(r"[\d\s.,-]+", v) else v for h, v in s.parts if h != "opens")]
    if s.file and not any(Path(s.file).name in t for t in bits):
        bits.append(Path(s.file).name)
    return ", ".join(t if len(t) <= 120 else t[:119] + "…" for t in {t.casefold(): t for t in bits}.values())


def _printed_before(older: list, r: O.Report, names: list, y: int, v: float, f: float, whole: bool) -> str:
    """The file and page of the older report that prints this very figure for the line and year. f: what a figure of the newest report is multiplied by
    here; whole: it is a count or an amount for each share, which has no unit."""
    for o in older:
        k = f if whole else f * o.scale / r.scale
        for ns in (names, names[-1:]):
            _, xs = O._of_year([o], ns, y)
            if xs and SN.same_print(v, sum(x.line.values[y] for x in xs) * k, (o.step * k * len(xs) + SN._step([v])) / 2, False):
                return f"{o.name}, page {xs[0].line.page}: {' + '.join(x.name for x in xs)}"
    return ""


def _figure(b, x) -> float | None:
    """What stands in a cell of theirs: the figure, the stored result of a formula, or what the sum comes to where the file holds no results."""
    if x is None:
        return None
    if x.num:
        return x.v
    got = O.leaves(b, x.key, {}) if x.f else None
    return sum(s * v for s, _, v in got) if got else None


def _same_kind(t: F.Template, cells: list, lines: dict, r: O.Report, units: dict, tables: dict, sure: set) -> tuple:
    """({table: what a figure of the report is multiplied by there}, questions about the other tables). The figures of an earlier year that both have are
    the proof that a table holds the same company, period and unit as the report. One restated line moves another, and their total stays: so where fewer
    than a third agree, the table is something else until the person says so."""
    pairs, unit, seen = {}, {}, {}
    for label, y, k, x in cells:
        at = tables[k[:2]]
        rep, xs = O._of_year([r], lines[label].made_of, y)
        if rep is None:
            continue
        seen.setdefault(at, xs[0].line.page)
        unit.setdefault(at, units[k])
        v, p = _figure(t.b, x), sum(q.line.values[y] for q in xs)
        if v and p and not any(q.key in ("eps", "shares") for q in xs):
            pairs.setdefault(at, []).append((v, p, xs, y, label, r.scale / units[k][1] / (r.scale / unit[at][1]) if units[k] and unit[at] else 1.0, x.f is not None))

    def agree(ps: list, f: float) -> bool | None:
        """Whether enough figures are the printed ones times f. One of the report's own year may be a forecast, and a sum moves with its parts: these two
        count only when they agree."""
        n, yes = 0, 0
        for v, p, xs, y, _, own, worked in ps:
            now, room = p * f * own, (r.step * f * own * len(xs) + SN._step([v])) / 2
            if max(abs(now), abs(v)) <= 10 * room:             # too small to tell
                continue
            same = SN.same_print(v, now, room, False)
            n, yes = n + (same or not worked and y != max(r.fin.years)), yes + same
        return None if not n else 3 * yes >= n
    out, asked, name = {}, [], Path(t.path).name
    stated = O.called(r.fin.currency, r.scale)
    for at in seen:
        ps, u = pairs.get(at, []), unit[at]
        f = r.scale / u[1] if u else 1.0
        got = agree(ps, f)
        if got or got is None and u:
            out[at] = f
            continue
        if got is None:
            asked.append((at, None))
            continue
        shown = next((x for x in ps if x[3] != max(r.fin.years) and not x[6]), ps[0])
        says = f"{shown[4]} {shown[3]}: {shown[0]:,.10g} here, {shown[1]:,.10g} printed in {stated}, page {shown[2][0].line.page}"
        other = next((g for e in (3, 6, 9, 5, 7) for g in (f * 10.0 ** e, f / 10.0 ** e) if agree(ps, g)), None)
        if other:
            asked.append((at, f"{at[0]} {'says ' + O.called(*u) if u else 'names no unit'}, and its figures are the printed ones only when it is in {O.called(r.fin.currency, r.scale / other)} ({says}), so nothing was "
                              "changed there. Which unit is right? Write it under the title of the sheet and give the report again."))
        elif not u:
            asked.append((at, f"{at[0]} names no unit, and its figures don't tell it ({says}), so nothing was changed there. In which unit is it, and is it the same company and period as {r.name}? Write the unit under the title "
                              "of the sheet and give the report again."))
        elif any(O.same_name(x[4]) in sure for x in ps):
            out[at] = f
        else:
            asked.append((at, f"Hardly any figure that {at[0]} and {r.name} both have agrees ({says}), so nothing was changed there. Is it the same company, the same period and the same kind of accounts? If it is, give the report again "
                              f"with a map of {shown[4]} to {shown[2][0].name}."))
    if any(q is None for _, q in asked):
        if any(unit[at] is None for at in out):                # another table of the file is in the unit of the print
            out.update({at: 1.0 for at, q in asked if q is None})
        else:
            asked.append((None, f"{name} names no unit, and it has no figure for a year of {r.name} that would tell it, so nothing was changed. In which unit is it? Write it under the title of the sheet and give the report again."))
    return out, [q for _, q in asked if q]


def _turned(theirs: dict, xs: list, k: float, step: float) -> bool | None:
    """Whether a line of theirs stands with the other sign than in the print. The same amount in one year proves it; for a total, which may be a loss, two
    years do. None when the years say different things."""
    votes = {q: ((v < 0) != (p < 0), abs(abs(v) - abs(p)) <= (step * k * len(xs) + SN._step([v])) / 2 * 1.001)
             for q, v in theirs.items() if v and (p := sum(x.line.values.get(q, 0) for x in xs) * k)}
    said = [w for w, same in votes.values() if same] or [w for w, _ in votes.values()]
    if len(set(said)) > 1 or any(x.line.total for x in xs) and True in said and len(said) < 2:
        return None
    return bool(said and said[0])


def _compare(t: F.Template, fin, given: dict, older: tuple = ()) -> tuple:
    if not fin.years:
        raise ValueError(f"No statement with years was read in {Path(fin.path).name}, so there is nothing to compare" + SN._why_no_years(fin))
    r, name = O.Report(fin), Path(t.path).name
    last = max(fin.years)
    prints = O.print_sheets(t.b)
    cells, years, tables, columns = _own(t, r, prints)
    found = []                                                 # the restated ones on a sheet As printed
    got = {"changes": [], "fill": [], "ask": [], "unmatched": [], "missing_years": [], "notes": []}
    if r.part:
        got["notes"].append(f"{r.name} covers a part of a year ({r.part}), and the columns of {name} are whole years, so nothing was changed. In which column do its figures belong?")
        return got, None, None, None, None
    units = O.stated(t, [(label, t._what(x or F.Cell(*k, None, None, "General"))["unit"], k[0]) for label, _, k, x in cells])
    units = [prints[k[0]][k[1]].money if k[0] in prints else u for (_, _, k, _), u in zip(cells, units)]
    if ask := O.other_money(t, units, r):
        got["notes"].append(ask)
        return got, None, None, None, None
    units = {k: u for (_, _, k, _), u in zip(cells, units)}
    got["notes"] += columns
    if foreign := {k[0]: units[k][0] for _, _, k, _ in cells if units[k] and units[k][0] and r.fin.currency and units[k][0] != r.fin.currency.upper()}:
        got["notes"].append("; ".join(f"{sh} is in {c}" for sh, c in foreign.items()) + f", and {r.name} in {r.fin.currency}, so those figures were left as they are. At which rate should it be turned over?")
        cells = [x for x in cells if not (units[x[2]] and units[x[2]][0] and units[x[2]][0] != r.fin.currency.upper())]
    lines = {label: O.Own(label, {}, False) for label, *_ in cells}
    unknown = O._match(list(lines.values()), [r], given)
    if unknown:
        got["notes"].append("Not found, so not used: " + "; ".join(unknown) + ".")
    _by_figures(cells, lines, r, units)
    got["notes"] += O.brackets(list(lines.values()))
    sure = {O.same_name(a) for a, b in given.items() if [O.same_name(x) for x in ([b] if isinstance(b, str) else b)] == [O.same_name(a)]}
    factor, asked = _same_kind(t, cells, lines, r, units, tables, sure)
    got["notes"] += asked
    source: dict = {}                                          # (sheet, row) -> the sheets that its figures are taken from
    mine: dict = {}                                            # (sheet, row) -> {year: figure}: the sign and the last place that they use
    for _, y, k, x in cells:
        if x is not None and (v := x.v if x.typed else _taken(t.b, x)) is not None:
            mine.setdefault(k[:2], {})[y] = v
            if not x.typed:
                source.setdefault(k[:2], {}).update(dict.fromkeys(n[1] for n in x.refs))
    older = [o for f in older if f.years and f.currency == fin.currency and not (o := O.Report(f)).part]
    later, met = [], 0                                         # formulas of theirs with a printed line: looked at after the update
    free, empty = [], []                                       # formulas and empty cells of theirs that have no printed line by name
    for label, y, k, x in cells:
        names = lines[label].made_of
        rep, xs = O._of_year([r], names, y)
        if not names and x is not None and x.typed and label not in got["unmatched"] and y in fin.years:
            got["unmatched"].append(label)
        if not names and y in fin.years and tables[k[:2]] in factor and (x is None or x.f and not x.typed):
            (empty if x is None else free).append((label, y, k, r.scale / units[k][1] if units[k] else factor[tables[k[:2]]]))
        if rep is None or tables[k[:2]] not in factor:
            continue
        met += x is not None
        whole = any(p.key in ("eps", "shares") for p in xs)
        f = 1.0 if whole else r.scale / units[k][1] if units[k] else factor[tables[k[:2]]]
        now = round(sum(p.line.values[y] for p in xs) * f, 9)
        theirs = mine.get(k[:2], {})
        room = (r.step * f * len(xs) + SN._step(theirs.values() or [0])) / 2
        turned = _turned(theirs, xs, f, r.step)
        now = -now if turned else now
        row = {"cell": f"{k[0]}!{letters(k[2])}{k[1]}", "line": label, "year": y, "now": now, "file": r.name, "page": xs[0].line.page, "printed": " + ".join(p.name for p in xs)}
        unsure = any(y in p.line.unsure for p in xs)
        if x is None and turned is None:
            got["ask"].append({**row, "why": "its sign in the other years is not the one of the print"})
        elif x is None:
            sign = 1 if any(v and any(p.line.values.get(q) for p in xs) for q, v in theirs.items()) else O._sign(t, k, xs[0], {})
            got["fill"].append({**row, "now": now * sign, "unsure": unsure})
        elif x.f:
            later.append((k, row, room, xs))
        elif not SN.same_print(x.v, now, room, any(p.line.total for p in xs)):
            said, there = _said_there(t.b, x), _printed_before(older, r, [*names, label], y, x.v, f, whole)
            if there and not re.search(re.escape(there.partition(": ")[0]) + r"\b", said):
                said = f"{there}; {said}" if said else there
            row = {**row, "before": x.v, "before_from": said}
            if unsure:
                got["ask"].append({**row, "why": "the print is hard to read"})
            elif turned is None:
                got["ask"].append({**row, "why": "the sign is another one than in the print"})
            elif y == last:
                got["ask"].append({**row, "why": "it stands in the year of the report itself, so it may be a forecast or a first count"})
            elif any(SN.same_print(x.v, now * g, room * max(1.0, g), False) for e in (2, 3, 6, 9) for g in (10.0 ** e, 10.0 ** -e)) and abs(x.v) > 10 * room and abs(now) > 10 * room:
                got["ask"].append({**row, "why": "it is the printed figure in another unit"})
            else:
                got["changes"].append(row)
                if k[0] in prints:
                    found.append((k, y, xs, turned))
    filled = {(x["cell"].rpartition("!")[0], x["line"], x["year"]) for x in got["fill"]}
    twice = [x for x in got["fill"] for sh, _, at in [x["cell"].rpartition("!")] for home in source.get((sh, F.coordinate_to_tuple(at)[0]), ()) if (home, x["line"], x["year"]) in filled]
    if twice:                                                  # one figure stands in one place
        got["fill"] = [x for x in got["fill"] if x not in twice]
        got["notes"].append(f"Left empty, because the other years there are taken from another sheet, which holds the new figure now: {', '.join(x['cell'] for x in twice[:12])}. Copy the formula beside them.")
    moved = [x for x in got["changes"] + got["ask"] if "before" in x]
    paged = {x["cell"]: bool(re.search(r"\.\w+\b.*\bpage \d", x["before_from"], re.I)) for x in moved}
    for x in moved:                                            # the same figure of the same printed line, on a sheet that does name the file and the page
        if not paged[x["cell"]] and (z := next((z for z in moved if paged[z["cell"]] and (z["printed"], z["year"]) == (x["printed"], x["year"])
                                                 and math.isclose(z["before"] * x["now"], x["before"] * z["now"], rel_tol=1e-9)), None)):
            x["before_from"] = "; ".join(w for w in (z["before_from"], x["before_from"]) if w)
    here = lambda x: format(x["before"], ",.10g") + " here" + (f" ({x['before_from']})" if x["before_from"] else "")
    show = lambda x: f"{x['line']} {x['year']}: {here(x) if 'before' in x else 'empty here'}, {x['now']:,.10g} in {x['file']}, page {x['page']} ({x['cell']})"
    n = len(got["changes"])
    if n:
        got["notes"].append(f"{n} figure{'s are' if n != 1 else ' is'} restated: {'; '.join(show(x) for x in got['changes'][:12])}{f'; and {n - 12} more' if n > 12 else ''}.")
    if got["ask"]:
        got["notes"].append("Left as they are: " + "; ".join(f"{show(x)}, {x['why']}" for x in got["ask"][:12]) + ". Should the printed figure replace them? To take it, empty the cell and give the report again.")
    if bare := [f"{x['line']} {x['year']}" for x in moved if not x["before_from"]]:
        got["notes"].append(f"{name} names no source for the figure that it had, so its page is not known: {', '.join(dict.fromkeys(bare))}.")
    if n := len(got["fill"]):
        got["notes"].append(f"{n} empty cell{'s' * (n != 1)} of {', '.join(str(y) for y in sorted({x['year'] for x in got['fill']}))} {'have' if n != 1 else 'has'} a printed figure in the report.")
        if hard := [x for x in got["fill"] if x["unsure"]]:
            got["notes"].append("Hard to read, so to be checked against the page: " + "; ".join(f"{x['line']} {x['year']}, page {x['page']} ({x['cell']})" for x in hard) + ".")
    for sh, ys in years.items():
        gone = [y for y in fin.years if ys and y > max(ys) and not (sh in prints and y in {x["year"] for x in got["fill"]})]      # As printed is a print, not a model
        if gone and any(k[0] == sh and lines[label].made_of and tables[k[:2]] in factor for label, _, k, _ in cells) and not any(c.startswith(f"{sh}, ") for c in columns):
            got["missing_years"] += [y for y in gone if y not in got["missing_years"]]
            got["notes"].append(f"{sh} has no column for {', '.join(str(y) for y in gone)}, so nothing of {'that year' if len(gone) == 1 else 'those years'} was filled. Roll the model forward by a column first, then give the report again.")
    empty = [x for x in empty if not lines[x[0]].near]
    held = _holds(empty, mine, r, [n for ln in lines.values() for n in ln.made_of])
    for label, (p, q) in held.items():
        ys = ", ".join(str(y) for y in dict.fromkeys(y for name, y, *_ in empty if name == label))
        got["notes"].append(f"{label} {ys} stays empty, because nothing is printed under the name. Its {q} figure is the printed one of {p.name}, page {p.line.page}. Is that the same line? A map says it.")
    if rest := [x for x in got["unmatched"] if not lines[x].near and x not in held]:
        bare = list(dict.fromkeys(name for name, *_ in empty if name in rest[:20]))
        got["notes"].append(f"No printed line has the name of: {'; '.join(rest[:20])}. They stay as they are; a map of their names to the printed ones brings them in."
                            + (f" Empty in {', '.join(str(y) for y in sorted({y for name, y, *_ in empty if name in bare}))}: {'; '.join(bare)}." if bare else ""))
    if not (got["changes"] or got["fill"] or got["ask"]):
        if met:
            got["notes"].insert(0, f"{r.name} prints the same figures as {name} for the years that both have.")
        elif not got["notes"]:
            got["notes"].append(f"{name} and {r.name} have no line and year in common, so nothing was compared.")
    for label in {x[0] for x in cells if x[3] is not None and x[3].f}:
        xs = [p for n in lines[label].made_of for p in r.find(n)]
        lines[label].total = bool(xs) and all(p.line.total for p in xs)
    return got, r, later, O.Restated(t, r, found, prints) if found else None, (list(lines.values()), free, empty)


def _holds(empty: list, mine: dict, r: O.Report, used: list) -> dict:
    """{label of a row that stays empty: (the one printed line, used nowhere, that prints the figure which the row has for another year, that year)}"""
    out, taken = {}, {x for n in used for x in r.find(n)}
    for label, _, k, f in empty:
        have = mine.get(k[:2], {})
        room = lambda v: (r.step * f + SN._step([v])) / 2
        ys = [y for y, v in have.items() if abs(v) > 10 * room(v) and any(y in p.line.values for p in r.lines)]
        hit = [p for p in r.lines if not p.line.total and p not in taken and all(SN.same_print(have[y], p.line.values.get(y, 0) * f, room(have[y]), False) for y in ys)]
        if ys and len(hit) == 1:
            out[label] = hit[0], ys[0]
    return out


def _against(b, r: O.Report, got: dict, was, now, later: list, rest: tuple) -> list:
    """What is left open once the figures stand in the workbook: its totals that are not the printed ones, totals that no printed one can be found for,
    and printed lines that none of its lines holds. A total of theirs under another name is the printed one whose figures it had for the other years."""
    lines, free, empty = rest
    new = {x["year"] for x in got["fill"]} | {y for _, y, *_ in empty}
    years = new | {x["year"] for x in got["changes"]}
    moved = {(sh, *F.coordinate_to_tuple(at)) for x in got["fill"] + got["changes"] for sh, _, at in [x["cell"].rpartition("!")]} | {k for _, _, k, _ in empty}
    moved = {x.key for x in b.after(list(moved))}

    def value(wb, k):
        v = wb[k[0]].cell(k[1], k[2]).value if wb is not None and k[0] in wb.sheetnames else None
        return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None
    out, right, lone, rows, wrong, held = [], {}, [], {}, [], []       # held: cells of theirs that came to a printed total

    def check(label, y, k, p, printed, room, name=""):
        v = value(now, k)
        if v is None:
            return
        if SN.same_print(v, printed, room, False):
            right.setdefault(y, set()).update(x.name for q in p if q.line.total for x in q.parts())
            held.append(k)
            return
        wrong.extend((y, q) for q in p if q.line.total)
        before = value(was, k) if y not in new else None
        out.append(f"{label} {y} works out to {v:,.10g} ({k[0]}!{letters(k[2])}{k[1]}) and {printed:,.10g} is printed ({r.name}, page {p[0].line.page}{': ' + name if name else ''})."
                   + (" It was the printed figure before." if before is not None and SN.same_print(before, printed, room, False) else "") + " What is missing?")
    for k, row, room, xs in later:
        check(row["line"], row["year"], k, xs, row["now"], room * 3)
    for label, y, k, f in free:
        if not W.names_check(label):
            rows.setdefault((label, *k[:2]), {})[y] = k, f
    off = {(x.name, y) for y, x in wrong}                     # printed totals that theirs of the same name don't come to
    for (label, sh, r0), at in rows.items():
        room = lambda y: r.step * at[y][1] * 1.5

        ours = [p for p in r.lines if p.line.total and _one_measure(label, p)]          # printed totals with a plain name of the same measure

        def same(wb, pool) -> list:
            have = {y: v for y, (k, _) in at.items() if y not in new and (v := value(wb, k)) is not None}
            if not any(abs(v) > 10 * room(y) for y, v in have.items()):
                return []
            return [p for p in pool if p.line.total and all(y in p.line.values and SN.same_print(v, p.line.values[y] * at[y][1], room(y), False) for y, v in have.items())]
        hits = same(was, ours) or same(now, ours)
        also = [] if hits or not ours else same(was, r.lines) or same(now, r.lines)         # Net income that was the profit from continuing operations all along
        for y, (k, f) in at.items():
            v = value(now, k)
            if k not in moved or v is None:
                continue
            agree = lambda p: y in p.line.values and SN.same_print(v, p.line.values[y] * f, room(y), False)
            if hits and y in hits[-1].line.values:             # the last of them: after the profit from continuing operations comes the profit
                p = hits[-1]
                check(label, y, k, [p], p.line.values[y] * f, room(y), p.name)
                if not agree(p):
                    off.add((p.name, y))
            elif found := [p for p in (also if ours else r.lines) if p.line.total and agree(p)]:
                right.setdefault(y, set()).update(x.name for p in found for x in p.parts())      # a printed total, whatever they call it
                held.append(k)
            elif not ours and any(agree(p) for p in r.lines):
                continue                                       # printed, though as no total
            elif y in new and abs(v) > 10 * room(y) and _adds_up(b, k):
                lone.append((label, k))
    below = lambda k: {x.key for x in b.after([k])}
    lone = [label for label, k in lone if not any(q != k and q in below(k) for q in held)]        # it goes into a total that is the printed one
    used = {id(x) for ln in lines if not ln.total for n in ln.made_of for x in r.find(n)}
    beside = {x.name for p in r.lines if p.line.total and any(id(z) in used for x in p.members for z in x.parts()) for x in p.members}
    # a line counts where a printed total adds it up beside lines that the workbook has, and where no total that agrees holds it: an impairment does,
    # earnings a share, an "of which" and what follows after their last line do not
    if lone or off:                                            # something is missing: so a line counts that no printed total is known to add up, too
        beside |= _in_no_total(r)
    at_ = {x.name: k for k, x in enumerate(r.lines)}
    last = {kind: max((k for k, x in enumerate(r.lines) if x.line.kind == kind and id(x) in used), default=-1) for kind in {x.line.kind for x in r.lines}}
    met = {kind: max((at_[n] for n in {n for n, _ in off} | {n for ns in right.values() for n in ns} if r.lines[at_[n]].line.kind == kind), default=-1) for kind in last}
    for kind, k in last.items():                               # what is printed after the last line and total that they have is none of their statement;
        last[kind] = max(k, met[kind])                         # lines that go into no total which could be set against the print go on to the next printed one
        if k > met[kind] or k >= 0 and lone:
            last[kind] = max(last[kind], next((q for q, x in enumerate(r.lines) if q > k and x.line.kind == kind and x.line.total), k))
    asked = {n for y in sorted(years) for n in O._unused(lines, [r], {y})[0] if n in beside and n not in right.get(y, ()) and at_[n] < last[r.lines[at_[n]].line.kind]}
    if left := [x.name for x in r.lines if x.name in asked]:
        out.append(f"Printed and used in none of the lines: {_first(left)}. Should {'it' if len(left) == 1 else 'they'} go into one?")
    if lone and now is not None:
        out.append(f"No printed total could be found for these, so there was nothing to compare: {_first(lone)}.")
    return list(dict.fromkeys(out))


def _in_no_total(r: O.Report) -> set:
    """The printed lines that stand in no total which was recognised, but for those that are the sum of what stands above them."""
    held, out, run = {id(x) for p in r.lines if p.line.total for x in p.members}, set(), {}
    for x in r.lines:
        sums = run.setdefault(x.line.kind, {})
        mine = {y: v for y, v in x.line.values.items() if v is not None}
        whole = bool(sums) and any(mine.values()) and all(abs(v - sums.get(y, 0)) <= 3 * r.step for y, v in mine.items())
        if not x.line.total and not whole and id(x) not in held:
            out.add(x.name)
        run[x.line.kind] = mine if x.line.total or whole else {y: sums.get(y, 0) + v for y, v in mine.items()}
    return out


def _adds_up(b, k: tuple, seen: tuple = ()) -> bool:
    """Whether a cell of theirs adds figures up, also inside ROUND and IF: a total, and no margin or average."""
    x = b.cells.get(k)
    if x is None or x.tree is None or k in seen:
        return False

    def adds(n) -> bool:
        if n[0] == "f" and n[2] and (n[1].startswith(("ROUND", "IF")) or n[1] == "CHOOSE"):
            return any(adds(a) for a in n[2][n[1] in ("IF", "IFS", "CHOOSE"):1 if n[1].startswith("ROUND") else None])
        if n[0] == "o" and n[1] in "*/" and ("n", 1.0) in (n[2], n[3]):
            return adds(n[2] if n[3] == ("n", 1.0) else n[3])
        parts = [z for _, z in terms(n)]
        if any(z[0] == "r" and z[2:4] != z[4:6] for z in parts) or len([z for z in parts if z[0] != "n"]) > 1:
            return True
        return parts != [n] and any(adds(z) for z in parts) or n[0] == "r" and _adds_up(b, n[1:4], (*seen, k))
    return adds(x.tree)


def _one_measure(label: str, p: O.Printed) -> bool:
    """Whether a total of theirs is called by another plain name of a printed one: EBIT and operating profit. "EBIT before impairment" and "Net income to
    shareholders" say more than the name of the measure, and may be something else though one year was equal."""
    ours, printed = W.one_name(label), W.one_name(p.line.label)
    return bool(W.kind(ours)) and W.kind(ours) == W.kind(printed) and W.plainly(ours) and W.plainly(printed)


def _first(names: list, most: int = 20) -> str:
    names = list(dict.fromkeys(names))
    return "; ".join(names[:most]) + (f"; and {len(names) - most} more" if len(names) > most else "")


def _by_figures(cells: list, lines: dict, r: O.Report, units: dict) -> None:
    """A line that has a printed one's name but for its brackets is that line when it holds the printed figure already."""
    for label, y, k, x in cells:
        ln = lines[label]
        if not ln.made_of and len(ln.near) == 1 and x is not None and x.num:
            p, f = next((p for p in r.find(ln.near[0]) if y in p.line.values), None), r.scale / units[k][1] if units[k] else 1.0
            if p is not None and x.v and SN.same_print(x.v, p.line.values[y] * f, (r.step * f + SN._step([x.v])) / 2, p.line.total):
                ln.made_of = ln.near


def update(workbook, fin, out, map: dict | None = None, older: tuple = ()) -> dict:
    """A copy of the workbook with the restated figures and the new year filled in, a note on each of these cells, and a sheet "Changes". Adds
    "results" to what compare gives: the main results before and now."""
    from engines.sheets.qa import values_or_why
    t = F.Template(workbook)
    got, r, later, below, rest = _compare(t, fin, map or {}, older)
    put = got["changes"] + got["fill"]
    if below:                                                  # the old print stays under its own report, the new one stands below it
        for x in got["changes"]:
            if (k := next((k for k in below.now if x["cell"] == f"{k[0]}!{letters(k[2])}{k[1]}"), None)) is not None:
                x["at"] = "{0}!{2}{1}".format(*below.now[k][:2], letters(below.now[k][2]))
                x["reads"] = below.tokens[k]
        put = [x for x in put if "at" not in x]
        got["notes"] += below.told
        if below.unread:
            got["notes"].append(f"{', '.join(below.unread[:8])} still read{'s' * (len(below.unread) == 1)} the old figures, through a range or a name. Should they read the new ones?")
    if not put and not below:
        if rest and rest[2]:
            got["notes"] += _against(t.b, r, got, None, None, [], rest)
        return {"xlsx": "", **got, "results": []}
    b, out, beside = t.b, Path(out), ""
    was, why = values_or_why(str(workbook))
    clean = O.rebuilds(workbook)
    from_ = lambda x: O.as_words(f"{x['file']}, page {x['page']}: {x['printed']}")
    if clean:
        wb = load_workbook(workbook, keep_vba=str(workbook).lower().endswith("m"))
        wb.template = "template" in F.KINDS.get(out.suffix.lower(), "")
        for x in put:
            sh, _, at = x["cell"].rpartition("!")
            c, look = wb[sh][at], F._beside(b, sh, wb[sh][at].row, wb[sh][at].column)
            if look:
                c._style = wb[sh][look]._style
            c.value = int(x["now"]) if float(x["now"]).is_integer() else x["now"]
            if c.comment is None:
                c.comment = Comment(from_(x) + (f"\nBefore: {x['before']:,.10g}" if "before" in x else ""), "meshpool")
        there = {(sh, *F.coordinate_to_tuple(at)): x for x in put for sh, _, at in [x["cell"].rpartition("!")]}
        for (sh, *at), words in F._beside_them(t, {k: x["now"] for k, x in there.items()}, {x["cell"]: from_(x) for x in put})[0].items():
            c = O.words_in(wb[sh], *at, words)                 # the words beside a figure say where it is from
            if c.hyperlink and not words.startswith(str(b.cells[(sh, *at)].v)):
                c.hyperlink = None
        if below:
            below.write(wb, out.parent)
        wb.calculation.fullCalcOnLoad = True
        fsio.save_office(wb, out)
    else:
        if put:
            done = F.write(workbook, {x["cell"]: x["now"] for x in put}, out, sources={x["cell"]: from_(x) for x in put})
            got["notes"] += [f"{x['cell']} was not filled: {x['why']}." for x in done["not_placed"]]
        if below:
            F._put(out if put else workbook, below.put, out, b, below.like)
        wb = Workbook()
        wb.remove(wb.active)
    if got["fill"]:
        got["notes"] = [n.replace(" a printed figure in the report.", " been filled from the report.") for n in got["notes"]]
    now, why2 = values_or_why(str(out))
    results = _results(b, was, now, {x["cell"] for x in got["changes"] + got["fill"]}, {x["year"] for x in got["fill"]}) if was is not None and now is not None else []
    if was is None or now is None:
        got["notes"].append(f"What the main results do could not be worked out here: {why or why2}")
    ws = wb.create_sheet(O.free(wb.sheetnames, CHANGES))
    _changes(ws, got, results, r, clean, Path(out).parent, Path(workbook).name)
    home = out if clean else O.beside(out, "changes")
    fsio.save_office(wb, home)
    if not clean:
        beside = str(home)
        got["notes"].append(f"{Path(workbook).name} holds charts or other parts that would be damaged if a sheet were added, so the list of changes stands in {home.name}.")
    got["notes"] += _against(b, r, got, was, now, later if now is not None else [], rest)
    if results:
        got["notes"].append("The main results move: " + "; ".join(f"{x['line']}: {x['before']:,.6g} to {x['now']:,.6g}" for x in results[:6]) + (f"; {len(results) - 6} more on the sheet Changes" if len(results) > 6 else "") + ".")
    return {"xlsx": str(out), "beside": beside, **got, "results": results}


def _results(b, was, now, put: set, new: set) -> list:
    """The results that moved: formulas that no other formula reads. Those of the year that has only just been filled had no figure before."""
    out = []
    for x in b.formulas:
        if b.is_read(x.key) or x.where in put:
            continue
        a, z = (w[x.sheet].cell(x.r, x.c).value for w in (was, now))
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (a, z)) or abs(a - z) <= 1e-9 * max(abs(a), abs(z)):
            continue
        name, head = b.said(x)
        if sum(y.f is not None or y.num for y in b.by_sheet[x.sheet][x.r].values()) < 2:
            head = ""                                          # a single result has no year of its own
        if any(y in new for y in W.years(head)):
            continue
        out.append({"cell": x.where, "line": f"{name}, {head}" if head else name or x.where, "before": a, "now": z, "fmt": x.fmt})
    return out


def _changes(ws, got: dict, results: list, r: O.Report, clean: bool, folder: Path, name: str, title: str = "",
             restated: str = "Restated: the report prints another figure for a year that the workbook had") -> None:
    """The sheet Changes: restated figures, the new year, the main results. "Now" is read from the cell itself where the sheet stands in their file."""
    O._Sheets.page(ws)
    B.title(ws, title or f"What {r.name} changed in {name}")
    at = 3

    def table(head: str, rows: list, heads: tuple):
        nonlocal at
        if not rows:
            return
        B.section(ws, at, head, 8)
        B.header(ws, at + 1, heads)
        at += 2
        for x in rows:
            sh, _, cell = x.get("at", x["cell"]).rpartition("!")
            O.words_in(ws, at, 1, x["line"])
            ws.cell(at, 2, f"FY{x['year']}" if "year" in x else "")
            fmt = x.get("fmt") if x.get("fmt") not in (None, "General") else "#,##0;(#,##0)" if all(float(x.get(k, 0)).is_integer() for k in ("before", "now")) else "#,##0.00;(#,##0.00)"
            if "before" in x:
                B.input_cell(ws, f"C{at}", x["before"], fmt).fill = PatternFill()
            if clean and "why" not in x:
                B._f(ws, f"D{at}", f"={x.get('reads') or f'{B._q(sh)}!{cell}'}", fmt)
            else:
                B.input_cell(ws, f"D{at}", x["now"], fmt).fill = PatternFill()
            if "before" in x:
                B._f(ws, f"E{at}", f"=D{at}-C{at}", fmt)
            c = ws.cell(at, 6, f"{cell} on {sh}")
            c.alignment = Alignment(horizontal="left", indent=1)
            if clean:
                c.hyperlink = Hyperlink(ref=c.coordinate, location=place(sh, *F.coordinate_to_tuple(cell)))
                c.font = B.LINK_FONT
            if "file" in x:
                O.words_in(ws, at, 7, f"{x['file']}, page {x['page']}: {x['printed']}").hyperlink = O._relative(path, folder) if Path(path := x.get("path", r.fin.path)).exists() else None
                O.words_in(ws, at, 8, "; ".join(w for w in (x.get("why"), x.get("before_from") or "before" in x and f"{name} names no source") if w))
            at += 1
        at += 1
    table(restated, got["changes"], ("Line", "Year", "Before", "Now", "Change", "Cell", "Printed in", "Source before"))
    table("Asked: left as it was", got["ask"], ("Line", "Year", "Here", "Printed", "Difference", "Cell", "Printed in", "Why it is asked"))
    table("Filled from the report", got["fill"], ("Line", "Year", "", "Now", "", "Cell", "Printed in", ""))
    table("Main results", results, ("Result", "", "Before", "Now", "Change", "Cell", "", ""))
    for c, w in zip("ABCDEFGH", (40, 10, 16, 16, 14, 20, 48, 40)):
        ws.column_dimensions[c].width = w


def bring_in(fins: list, workbook, out, map: dict | None = None) -> dict:
    """The reports in the person's own workbook: one that holds figures for printed years is brought up to date with the newest report, an empty one
    is filled (own_lines.spread)."""
    t, fins = F.Template(workbook), sorted(fins, key=lambda f: -max(f.years, default=0))
    if not fins[0].years:
        raise ValueError("No statement with years was read, so there is nothing to bring in" + SN._why_no_years(fins[0]))
    fins = [f for f in fins if f.years]
    r = O.Report(fins[0])
    given = {O.same_name(k) for k in map or {}}
    cells, _, _, columns = _own(t, r)
    if columns and not cells or any(x is not None and x.typed and (r.find(label) or r.near(label) or O.same_name(label) in given) for label, _, _, x in cells):
        return update(workbook, fins[0], out, map, fins[1:])
    return O.spread(fins, workbook, out, map)
