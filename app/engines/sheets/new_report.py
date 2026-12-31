"""A new report arrives: the workbook that the person has is brought up to date, and what changed is listed.

    compare("model.xlsx", fin)                      # what the report prints otherwise, and the empty cells that it fills
    update("model.xlsx", fin, "model 2025.xlsx")    # the same, written into a copy, with a sheet "Changes"

fin: what scanned.read_financials gives. Their labels find the printed ones (own_lines.py); `map` says it where the names differ. A difference within
the rounding of the print, another unit or a cost without brackets is none. A figure that already stands in the year of the report itself is a forecast
or a first count: it is asked about, never replaced. No column is added: that is rolling a model forward, and it is said."""
from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, PatternFill

from engines.sheets import builder as B, fill_in as F, own_lines as O, scanned as SN, sourced as S, words as W
from engines.sheets.graph import letters
from engines.sheets.trace import place
from meshpool_harness import fsio

CHANGES = "Changes"


def _own(t: F.Template, last: int) -> tuple:
    """([(label, year, cell, what stands there)], {sheet: the years of its columns}) of the actuals in the workbook."""
    b, out, years = t.b, [], {}
    for sh in b.sheets:
        if W.budget(sh):
            continue
        rows = O._headings(b, sh)
        for r0, heads in rows.items():
            ycol = {c: y for c, y in O._years(heads, last).items() if not heads[c].case}
            years.setdefault(sh, set()).update(ycol.values())
            end = min((r for r in rows if r > r0), default=10 ** 9)
            for r in range(r0 + 1, min(end, max(b.by_sheet[sh], default=0) + 1)):
                row = {c: b.cells.get((sh, r, c)) for c in ycol}
                known = any(x is not None and x.typed for x in row.values())
                for c, y in ycol.items():
                    x, k = row[c], (sh, r, c)
                    label = b.row_name(sh, r, c)[0]
                    if label and (x is not None and x.num and not b.is_ratio(x) or x is None and (known or k in t.places) and not isinstance(b.wb[sh]._cells.get((r, c)), F.MergedCell)):
                        out.append((label, y, k, x))
    return out, years


def compare(workbook, fin, map: dict | None = None) -> dict:
    """{"changes": figures that the report prints otherwise, "fill": empty cells that it fills, "ask": figures that are left as they are and asked
    about, "unmatched": their lines without a printed one, "notes": sentences for the person}."""
    return _compare(F.Template(workbook), fin, map or {})[0]


def _compare(t: F.Template, fin, given: dict) -> tuple:
    r, name = O.Report(fin), Path(t.path).name
    if not fin.years:
        raise ValueError(f"No statement with years was read in {r.name}, so there is nothing to compare.")
    last = max(fin.years)
    cells, years = _own(t, last)
    got = {"changes": [], "fill": [], "ask": [], "unmatched": [], "missing_years": [], "notes": []}
    units = [(t._what(x or F.Cell(*k, None, None, "General"))["unit"], k[0]) for _, _, k, x in cells]
    said, ask = O.stated(t, units, [r])
    if ask:
        got["notes"].append(ask)
        return got, None, None
    k_ = r.scale / said[1] if said else 1.0
    lines = {label: O.Own(label, {}, False) for label, *_ in cells}
    unknown = O._match(list(lines.values()), [r], given)
    if unknown:
        got["notes"].append("Not found, so not used: " + "; ".join(unknown) + ".")
    _by_figures(cells, lines, r, k_)
    got["notes"] += O.brackets(list(lines.values()))
    mine: dict = {}                                            # (sheet, row) -> {year: figure}: the sign and the last place that they use
    for _, y, k, x in cells:
        if x is not None and x.typed:
            mine.setdefault(k[:2], {})[y] = x.v
    later = []                                                 # formulas of theirs with a printed line: looked at after the update
    for label, y, k, x in cells:
        names = lines[label].made_of
        rep, xs = O._of_year([r], names, y)
        if not names and x is not None and x.typed and label not in got["unmatched"] and y in fin.years:
            got["unmatched"].append(label)
        if rep is None:
            continue
        whole = any(p.key in ("eps", "shares") for p in xs)
        now = round(sum(p.line.values[y] for p in xs) * (1.0 if whole else k_), 9)
        room = (r.step * (1.0 if whole else k_) * len(xs) + SN._step(mine.get(k[:2], {}).values() or [0])) / 2
        others = [(v, sum(p.line.values.get(q, 0) for p in xs)) for q, v in mine.get(k[:2], {}).items()]
        turned = any(a and b and (a < 0) != (b < 0) for a, b in others) and not any(p.line.total for p in xs)
        now = -now if turned else now
        row = {"cell": f"{k[0]}!{letters(k[2])}{k[1]}", "line": label, "year": y, "now": now, "file": r.name, "page": xs[0].line.page, "printed": " + ".join(p.name for p in xs)}
        unsure = any(y in p.line.unsure for p in xs)
        if x is None:
            sign = 1 if others else O._sign(t, k, xs[0], {})
            got["fill"].append({**row, "now": now * sign, "unsure": unsure})
        elif x.f:
            later.append((k, row, room))
        elif not SN.same_print(x.v, now, room, any(p.line.total for p in xs)):
            before = S.source_of(t.b, x)
            row = {**row, "before": x.v, "before_from": before.said if before else ""}
            if unsure:
                got["ask"].append({**row, "why": "the print is hard to read"})
            elif y == last:
                got["ask"].append({**row, "why": "it stands in the year of the report itself, so it may be a forecast or a first count"})
            else:
                got["changes"].append(row)
    show = lambda x: f"{x['line']} {x['year']}: {x['before']:,.10g} here, {x['now']:,.10g} in {x['file']}, page {x['page']} ({x['cell']})"
    n = len(got["changes"])
    if n:
        got["notes"].append(f"{n} figure{'s are' if n != 1 else ' is'} restated: {'; '.join(show(x) for x in got['changes'][:12])}{f'; and {n - 12} more' if n > 12 else ''}.")
    if got["ask"]:
        got["notes"].append("Left as they are: " + "; ".join(f"{show(x)}, {x['why']}" for x in got["ask"][:12]) + ". Should the printed figure replace them?")
    if n := len(got["fill"]):
        got["notes"].append(f"{n} empty cell{'s' * (n != 1)} of {', '.join(str(y) for y in sorted({x['year'] for x in got['fill']}))} {'have' if n != 1 else 'has'} a printed figure in the report.")
        if hard := [x for x in got["fill"] if x["unsure"]]:
            got["notes"].append("Hard to read, so to be checked against the page: " + "; ".join(f"{x['line']} {x['year']}, page {x['page']} ({x['cell']})" for x in hard) + ".")
    for sh, ys in years.items():
        gone = [y for y in fin.years if ys and y > max(ys)]
        if gone and any(k[0] == sh and lines[label].made_of for label, _, k, _ in cells):
            got["missing_years"] += [y for y in gone if y not in got["missing_years"]]
            got["notes"].append(f"{sh} has no column for {', '.join(str(y) for y in gone)}, so nothing of {'that year' if len(gone) == 1 else 'those years'} was filled. Roll the model forward by a column first, then give the report again.")
    if got["unmatched"]:
        got["notes"].append(f"No printed line has the name of: {'; '.join(got['unmatched'][:20])}. They stay as they are; a map of their names to the printed ones brings them in.")
    if not (got["changes"] or got["fill"] or got["ask"]):
        got["notes"].insert(0, f"{r.name} prints the same figures as {name} for the years that both have.")
    return got, r, later


def _by_figures(cells: list, lines: dict, r: O.Report, k: float) -> None:
    """A line that has a printed one's name but for its brackets is that line when it holds the printed figure already."""
    for label, y, _, x in cells:
        ln = lines[label]
        if not ln.made_of and len(ln.near) == 1 and x is not None and x.num:
            p = next((p for p in r.find(ln.near[0]) if y in p.line.values), None)
            if p is not None and x.v and SN.same_print(x.v, p.line.values[y] * k, (r.step * k + SN._step([x.v])) / 2, p.line.total):
                ln.made_of = ln.near


def update(workbook, fin, out, map: dict | None = None) -> dict:
    """A copy of the workbook with the restated figures and the new year filled in, a note on each of these cells, and a sheet "Changes". Adds
    "results" to what compare gives: the main results before and now."""
    from engines.sheets.qa import values_or_why
    t = F.Template(workbook)
    got, r, later = _compare(t, fin, map or {})
    put = got["changes"] + got["fill"]
    if not put:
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
        wb.calculation.fullCalcOnLoad = True
        fsio.save_office(wb, out)
    else:
        done = F.write(workbook, {x["cell"]: x["now"] for x in put}, out, sources={x["cell"]: from_(x) for x in put})
        got["notes"] += [f"{x['cell']} was not filled: {x['why']}." for x in done["not_placed"]]
        wb = Workbook()
        wb.remove(wb.active)
    if got["fill"]:
        got["notes"] = [n.replace(" a printed figure in the report.", " been filled from the report.") for n in got["notes"]]
    now, why2 = values_or_why(str(out))
    results = _results(b, was, now, {x["cell"] for x in put}, {x["year"] for x in got["fill"]}) if was is not None and now is not None else []
    if was is None or now is None:
        got["notes"].append(f"What the main results do could not be worked out here: {why or why2}")
    ws = wb.create_sheet(O.free(wb.sheetnames, CHANGES))
    _changes(ws, got, results, r, clean, Path(out).parent, Path(workbook).name)
    home = out if clean else O.beside(out, "changes")
    fsio.save_office(wb, home)
    if not clean:
        beside = str(home)
        got["notes"].append(f"{Path(workbook).name} holds charts or other parts that would be damaged if a sheet were added, so the list of changes stands in {home.name}.")
    for k, row, room in later if now is not None else ():      # their totals against the printed ones
        v = now[k[0]].cell(k[1], k[2]).value
        if isinstance(v, (int, float)) and not SN.same_print(v, row["now"], room * 3, False):
            got["notes"].append(f"{row['line']} {row['year']} works out to {v:,.10g} ({row['cell']}) and {row['now']:,.10g} is printed ({row['file']}, page {row['page']}). What is missing?")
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


def _changes(ws, got: dict, results: list, r: O.Report, clean: bool, folder: Path, name: str) -> None:
    """The sheet Changes: restated figures, the new year, the main results. "Now" is read from the cell itself where the sheet stands in their file."""
    O._Sheets.page(ws)
    B.title(ws, f"What {r.name} changed in {name}")
    at = 3

    def table(head: str, rows: list, heads: tuple):
        nonlocal at
        if not rows:
            return
        B.section(ws, at, head, 8)
        B.header(ws, at + 1, heads)
        at += 2
        for x in rows:
            sh, _, cell = x["cell"].rpartition("!")
            O.words_in(ws, at, 1, x["line"])
            ws.cell(at, 2, f"FY{x['year']}" if "year" in x else "")
            fmt = x.get("fmt") if x.get("fmt") not in (None, "General") else "#,##0;(#,##0)" if all(float(x.get(k, 0)).is_integer() for k in ("before", "now")) else "#,##0.00;(#,##0.00)"
            if "before" in x:
                B.input_cell(ws, f"C{at}", x["before"], fmt).fill = PatternFill()
            if clean and "why" not in x:
                B._f(ws, f"D{at}", f"={B._q(sh)}!{cell}", fmt)
            else:
                B.input_cell(ws, f"D{at}", x["now"], fmt).fill = PatternFill()
            if "before" in x:
                B._f(ws, f"E{at}", f"=D{at}-C{at}", fmt)
            c = ws.cell(at, 6, f"{cell} on {sh}")
            c.alignment = Alignment(horizontal="left", indent=1)
            if clean:
                c.hyperlink = O.Hyperlink(ref=c.coordinate, location=place(sh, *F.coordinate_to_tuple(cell)))
                c.font = B.LINK_FONT
            if "file" in x:
                O.words_in(ws, at, 7, f"{x['file']}, page {x['page']}: {x['printed']}").hyperlink = O._relative(r.fin.path, folder) if Path(r.fin.path).exists() else None
                O.words_in(ws, at, 8, x.get("why") or x.get("before_from") or "")
            at += 1
        at += 1
    table("Restated: the report prints another figure for a year that the workbook had", got["changes"], ("Line", "Year", "Before", "Now", "Change", "Cell", "Printed in", "Source before"))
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
    given = {O.SC.fold(k) for k in map or {}}
    if any(x is not None and x.typed and (r.find(label) or O.SC.fold(label) in given) for label, _, _, x in _own(t, max(fins[0].years))[0]):
        return update(workbook, fins[0], out, map)
    return O.spread(fins, workbook, out, map)
