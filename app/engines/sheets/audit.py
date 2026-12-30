"""One audit of a workbook file, behind excel_audit: what is wrong, sorted by how much it changes the answer, each with its cell, its reason, its
effect and its repair; then the questions; then what was checked and what was not. The findings are those of the check at the end of a turn (shake.py)
and what the workbook rules prove beside them: error values, circles, a balance that is off, a check that fails. How the file looks comes last, is
measured by the file's own habits and is never counted.

    report(path) -> {"findings", "outputs", "checked", "not_checked", "style", ...}
    words(report) -> the same in plain sentences"""
from __future__ import annotations

import difflib
import re
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from engines.sheets import effect, logic, shake
from engines.sheets import words as W
from engines.sheets.graph import Book, Cell, _far, is_check, verdict, walk
from engines.sheets.logic import show
from meshpool_harness import xl_cells as XC
from meshpool_harness.core.swallowed import swallowed

MOVED = ("check that can never fail", "limit compared the wrong way round")      # the kinds that need the model worked out again
MAX_TEXT = 11_000
IN_FULL = 12                                      # findings told with all their parts; the rest get a line each


# ------------------------------------------------------------------------------------------------ the report
def report(path, input_color: str | None = None, link_color: str | None = None, recalc: bool = True) -> dict:
    p = Path(path)
    out: dict = {"file": p.name, "findings": [], "outputs": [], "checked": [], "not_checked": [], "style": [], "opened": True, "tested": False,
                 "sheets": [], "hidden": [], "formulas": 0, "cells": 0, "also": [], "together": None}
    no = _shut(p)
    seen = None
    if not no:
        try:
            seen = shake.examine(str(p), recalc)
        except Exception as e:  # noqa: BLE001 - a file nobody can load is an answer too
            swallowed(e, "sheets.audit.examine")
            no = "it is damaged or holds something that can't be read here"
    if no:
        out.update(opened=False)
        out["not_checked"].append({"what": "the whole workbook", "why": no})
        return out
    out.update(sheets=[ws.title for ws in seen.wb.worksheets], hidden=[ws.title for ws in seen.wb.worksheets if ws.sheet_state != "visible"], formulas=seen.formulas, cells=seen.cells)
    _Audit(p, seen, out).run(input_color, link_color)
    return out


def _shut(p: Path) -> str:
    """Why a file is no workbook that can be read here, in words; "" when it looks like one."""
    try:
        data = p.read_bytes()
    except OSError:                                                # locked by another program, or still in the cloud
        return "it can't be opened: another program holds it, or it is not on this computer yet"
    if not data:
        return "the file is empty"
    if data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        return "it can't be opened without its password" if "EncryptedPackage".encode("utf-16-le") in data else "it is in the old .xls format, which can't be read here; saved again as .xlsx it can"
    if data[:2] != b"PK":
        return "it is not an Excel workbook, whatever its name says, so it can't be opened as one"
    try:
        with zipfile.ZipFile(p) as z:
            names = set(z.namelist())
            if z.testzip() is not None:
                return "the file is damaged and can't be opened"
    except Exception:  # noqa: BLE001 - whatever the zip reader stumbles over
        return "the file is damaged and can't be opened"
    if "xl/workbook.bin" in names:
        return "it is in the .xlsb format, which can't be read here; saved again as .xlsx it can"
    return "" if any(n.startswith("xl/") for n in names) else "it is not an Excel workbook, whatever its name says, so it can't be opened as one"


class _Audit:
    def __init__(self, p: Path, seen, out: dict):
        self.p, self.seen, self.out, self.found = p, seen, out, list(seen.found)
        self.b, self.m, self.why, self.vals = seen.book, seen.machine, seen.why, seen.vals

    def left(self, what: str, why: str) -> None:
        self.out["not_checked"].append({"what": what, "why": why})

    def run(self, input_color, link_color) -> None:
        out, seen = self.out, self.seen
        self.values()
        if self.b is not None:
            for part in (self.errors, self.rules, self.plugs, self.follow):
                n = list(self.found)
                try:
                    part()
                except Exception as e:  # noqa: BLE001 - one part that stumbles never hides the others
                    swallowed(e, f"sheets.audit.{part.__name__}")
                    self.found = n
                    self.left(_PARTS[part.__name__], "the check stopped with an error")
        self.scope()
        # the largest first; an effect nobody knows before an effect of nothing; what is proved before what is asked
        out["findings"] = sorted(self.found, key=lambda f: (-f["weight"], f["effect"] is not None, f["level"] != "fault"))
        if seen.book is not None:
            out["tested"] = True
            still = seen.machine is None or bool(seen.machine.why)
            out["checked"] = [k for k in dict.fromkeys(logic.KINDS.values()) if not (still and k in MOVED)]
            try:
                out["outputs"] = [{"cell": x.where, "label": effect._label(seen.book, x), "value": x.v} for x in effect.outputs(seen.book, seen.machine)]
                faults = [f for f in out["findings"] if f["level"] == "fault" and f["fix"]]
                if len(faults) > 1:
                    got = effect.combined(seen.book, faults, seen.machine, "the figures were not recalculated" if self.why else "")
                    out["together"] = {k: got[k] for k in ("effect", "why")}
            except Exception as e:  # noqa: BLE001 - the findings stand without it
                swallowed(e, "sheets.audit.outputs")
        try:
            if self.b is not None:
                seen.wb._mh_assumed = self.b.assumed(), self.b.headings()      # what graph.assumed() would work out once more
            if self.b is not None or not seen.formulas:
                out["style"] = _kit().looks(seen.wb, self.vals, input_color, link_color)
        except Exception as e:  # noqa: BLE001 - looks never cost a finding
            swallowed(e, "sheets.audit.looks")

    # ---- what there is to read
    def values(self) -> None:
        """A workbook with too few formulas for the logic of a model still has its error values and its checks."""
        from engines.sheets import qa
        seen = self.seen
        if seen.formulas and seen.vals is None:
            self.vals, self.why = qa.values_or_why(str(self.p)) if seen.recalc else (None, shake.NOT_ASKED)
            if self.vals is None:
                from openpyxl import load_workbook
                self.vals = load_workbook(self.p, data_only=True)
        if self.b is None and seen.formulas:
            b = Book(seen.wb, self.vals)
            self.b = None if b.too_big else b
        if self.why:
            had = any(c.value is not None for ws in seen.wb.worksheets for c in ws._cells.values() if c.data_type == "f" for c in [self.vals[ws.title]._cells.get((c.row, c.column))] if c is not None)
            self.left("the figures", f"they were not recalculated, because {_because(self.why)}. This is not a problem with the workbook. " + ("The findings rest on the figures the file was saved with" if had else
                      "The file holds none of its own, so error values, checks and effects are not known either"))
            self.none = not had

    none = False                                      # True: the file has no figures at all, not even old ones
    flag = None

    def scope(self) -> None:
        seen, out = self.seen, self.out
        if not seen.formulas:
            self.left("the logic", "the workbook has no formulas, so there is nothing that is worked out")
        elif seen.formulas < shake.MIN_FORMULAS:
            self.left("the logic", f"{_n(seen.formulas, 'formula')} make no model that could be tested")
        elif seen.book is None and "too many" in seen.note:
            self.left("the logic, error values and checks", f"the workbook holds too many cells to test ({seen.cells:,})")
        elif seen.note and not (self.why and seen.book is None):
            self.left("part of the logic", seen.note)
        try:
            with zipfile.ZipFile(self.p) as z:
                names = z.namelist()
        except (OSError, zipfile.BadZipFile):
            names = []
        for what, pat in (("macros", r"vbaProject\.bin$"), ("pivot tables", r"^xl/pivotTables/"), ("data connections", r"^xl/connections\.xml$|^xl/queryTables/")):
            if any(re.search(pat, n) for n in names):
                self.left(what, "they are in the file and were not read")
        if self.b is not None:
            out["also"] = (["circular reference"] if self.none else ["error values", "circular reference", "balance sheets that don't balance", "checks that fail"])

    # ---- findings of the audit itself
    def say(self, rule: str, kind: str, cells: list, said: str, why: str, should: str, level: str = "fault", hit: list = (), unknown: str = "") -> None:
        """A finding in the form of logic.say. `hit`: the main results that show nothing usable because of it."""
        x = self.b.cells.get(cells[0]) if cells and isinstance(cells[0], tuple) else None
        cells = list(dict.fromkeys(cells))
        names = [self._at(k) for k in cells]
        where = names[0] if names else ""
        name = self.b.called(x) if x is not None else ""
        head = f"{where}, {name}" if name and name != where else where or self.p.name
        shown = [f"{_name(self.b, y)} shows {y.v}" for y in hit[:3]]
        self.found.append({"rule": rule, "kind": kind, "level": level, "where": where, "said": said, "why": why, "should": should, "message": f"{head}: {said}. {why}. {should}.", "fix": None, "effect": None,
                           "effect_why": "; ".join(shown) + " because of it" if shown else unknown or "no main result shows it", "weight": 1.0 if hit else 0.0, "cells": names})

    def _main(self) -> list:
        if not hasattr(self, "_outs"):
            self._outs = effect.outputs(self.b, self.m) if len(self.b.formulas) >= shake.MIN_FORMULAS else [x for x in self.b.formulas]
        return self._outs

    def _hit(self, keys) -> list:
        """The main results that show an error and rest on one of these cells."""
        seen, todo = set(keys), list(keys)
        while todo:
            for y in self.b.readers(todo.pop()):
                if y.key not in seen:
                    seen.add(y.key)
                    todo.append(y.key)
        return [x for x in self._main() if x.key in seen and XC.is_error(x.v)]

    def errors(self) -> None:
        """The first cell of each chain of error values: what reads it shows the error too and is not told on its own."""
        b = self.b
        bad = {x.key: x for x in b.cells.values() if XC.is_error(x.v)}
        named = {f["where"] for f in self.found}
        groups, unknown, away = defaultdict(list), defaultdict(list), []
        for x in bad.values():
            if any(y.key in bad and y.key != x.key for y in b.reads(x)):
                continue
            if x.f and _outside(x.f):
                away.append(x)
            elif x.where in named or x.f and re.search(r"(?i)\bNA\(\s*\)", x.f) and str(x.v) == "#N/A" or x.key in {y.key for y in b.reads(x)}:
                continue                                             # said already; meant so; a circle, which has a finding of its own
            elif str(x.v) == "#NAME?" and x.f and (fs := XC.unknown_functions(x.f)):
                own = [f for f in XC.own_functions(x.f) if _meant(f)]
                if own:
                    groups[x.sheet, "misspelled", own[0], _shape(x)].append(x)
                else:
                    unknown[", ".join(fs[:3])].append(x)
            else:
                groups[x.sheet, str(x.v), "", _shape(x)].append(x)
        for (_, code, fn, _), xs in groups.items():
            x = xs[0]
            if fn:
                said, why, should = f"{x.f[:80]} shows {x.v}", f"Excel has no function {fn}", f"Write {_meant(fn)}"
            else:
                said, why, should = f"{x.f[:80]} shows {x.v}" if x.f else f"{x.v} is typed here", *self._cause(x)
            self.say("error_value", "error value", [y.key for y in xs], said, why, should, hit=self._hit([y.key for y in xs]))
        for fs, xs in unknown.items():
            self.left(f"{_n(len(xs), 'formula')} with {fs}", f"the program that recalculates here doesn't know {fs}, so {XC.cells_text([(x.sheet, x.at) for x in xs])} and what rests on "
                      f"{'it' if len(xs) == 1 else 'them'} have no figure here. That is no fault of the workbook")
        self.away = {x.key for x in away}
        links = [x for x in b.formulas if _outside(x.f)]
        if links:
            self.left("other workbooks", f"{XC.cells_text([(x.sheet, x.at) for x in links])} {'reads' if len(links) == 1 else 'read'} another file, which was not opened, so those figures were not checked")

    def _cause(self, x: Cell) -> tuple:
        """(why a cell shows its error, what to do), from its formula and the figures it reads."""
        b, code, tree = self.b, str(x.v), x.tree
        if x.f is None:
            return "It is a value and no formula, and every cell that reads it shows the error too", "Put the figure or its formula there"
        gone = [n for n in dict.fromkeys(re.findall(r"'((?:[^']|'')+)'!|(?<![\w.'\]])([^\W\d][\w.]*)!", re.sub(r'"[^"]*"|#REF!', '""', x.f))) for n in [(n[0] or n[1]).replace("''", "'")] if n.lower() not in {s.lower() for s in b.sheets}]
        if gone:
            return f"It names the sheet '{gone[0]}', which is not in the workbook", "Point it at the sheet that holds the figure"
        if "#REF!" in x.f:
            return "It pointed at a cell that has been deleted", "Point it at the cell that holds the figure now"
        reads = b.reads(x)
        if code == "#DIV/0!" and tree is not None:
            for n in walk(tree):
                if n[0] == "o" and n[1] == "/" and n[3][0] == "r" and not n[3][7]:
                    y = b.cells.get(n[3][1:4])
                    if y is None or y.v in (None, "", 0):
                        at = y.where if y is not None else Cell(*n[3][1:4], None, None, "").where
                        return f"It divides by {at}{', ' + b.called(y) if y is not None and b.called(y) != at else ''}, which is {'empty' if y is None or y.v in (None, '') else '0'}", f"Fill in {at}, or divide by the cell that was meant"
            return "It divides by nothing: what stands below the line is 0 or empty", "Point it at the figures it should divide by"
        if code == "#NAME?":
            names = [t for t in re.findall(r"(?<![\w.!'\"$])([^\W\d][\w.]*)(?![\w.(!])", re.sub(r'"[^"]*"', '""', x.f)) if t.upper() not in ("TRUE", "FALSE") and not re.fullmatch(r"[A-Za-z]{1,3}\d+", t) and b.names.definition(t, x.sheet) is None]
            return (f"It uses the name '{names[0]}', which the workbook does not define" if names else "It uses a word that Excel doesn't know as a name or a function"), "Define the name, or point the formula at the cell that was meant"
        if code == "#VALUE!":
            y = next((y for y in reads if isinstance(y.v, str) and not XC.is_error(y.v) and y.v.strip()), None)
            if y is not None:
                return f"It works with {y.where}, which holds the text '{y.v[:30]}' and no number", f"Put a number in {y.where}, or leave that cell out"
        if code == "#N/A":
            n = next((n for n in walk(tree) if n[0] == "f" and n[1] in ("MATCH", "VLOOKUP", "HLOOKUP", "XLOOKUP", "XMATCH", "LOOKUP") and n[2]), None) if tree is not None else None
            y = b.cells.get(n[2][0][1:4]) if n is not None and n[2][0][0] == "r" and not n[2][0][7] else None
            return (f"It looks for {y.where}, '{str(y.v)[:30]}', and does not find it" if y is not None else "It looks something up and does not find it"), "Look for a value the table holds, or add it to the table"
        if code == "#NUM!":
            return "The function finds no number for the figures it reads", "Check the figures it reads: a rate of return needs money going out and coming in, a root no negative figure"
        return "One of its parts can't be worked out", "Check the cells it reads"

    def rules(self) -> None:
        """What the workbook rules prove (office_finish.proved), once: not where a finding names the cell already."""
        from engines.forge.validate_xlsx import validate
        from meshpool_harness.office_finish import proved
        b = self.b
        named = {c for f in self.found for c in f.get("cells") or [f["where"]]}
        got = [f for f in validate(str(self.p), do_recalc=False if self.why else None).get("failures") or [] if f.get("status") == "fail"]
        circles, fails, typed = [], [], []
        for f in got:
            cells = [c for c in (self._key(c, f) for c in f.get("cells") or [f.get("cell")]) if c]
            check, rule = f.get("check"), f["rule"]
            if rule == "X6" and check == "circular_reference":
                circles.append(cells)
            elif rule == "X9" and check != "chart_literal":
                typed.append(cells)
            elif not proved(f) or f.get("severity") != "error" or check in ("bad_name", "error_value", "undefined_name", "custom_rules"):
                continue
            elif rule == "X12" and check == "checks_failing":
                fails += cells
            elif rule == "X0":
                self.say("package", "file that Excel offers to repair", [], f["message"].partition(". Office would")[0].rstrip("."), "Excel offers to repair such a file when it opens it", "Save it again from Excel, or make it again")
            elif self.none and rule in ("X3", "X4", "X7", "X12") or not cells or all(self._at(k) in named for k in cells):
                continue
            elif rule == "X3":
                if any(x["rule"] == "not_equal" and (k := effect._key(b, x["where"])) and (k[0], k[2]) == (cells[0][0], cells[0][2]) for x in self.found):
                    continue
                self.say("balance", "balance sheet that doesn't balance", cells, f"assets and what stands against them are {show(abs(f.get('measured') or 0))} apart", "The two sides of a balance sheet are equal",
                         "Find the line that is missing on one side; it is no figure to type in", unknown="which line is off isn't known, so the effect isn't known either")
            else:
                said, _, rest = f["message"].partition(". ")
                self.say(rule.lower(), {"X4": "total that doesn't tie", "X7": "figure that differs when it is worked out again", "X12": "check that says something else than its rows"}.get(rule, "formula that can't be read"),
                         cells, re.sub(r"^\S+![A-Z]+\d+:?\s*", "", said), rest.strip(". ") or "Its own figures say otherwise", "Correct the formula" if rule != "X4" else "Correct the figures until they tie", unknown="which figure is off isn't known, so the effect isn't known either")
        self.circles(circles)
        self.failing(fails, named)
        self.unlike(typed, named)

    @staticmethod
    def _at(k: tuple) -> str:
        return Cell(*k, None, None, "").where

    def _key(self, c, f) -> tuple | None:
        c = str(c or "")
        if "!" not in c and f.get("sheet"):
            c = f"{f['sheet']}!{c}"
        return effect._key(self.b, c)

    def unlike(self, typed: list, named: set) -> None:
        """One formula along time that is unlike all the others of its line, and figures typed on a sheet of results: asked, where the logic says nothing."""
        from openpyxl.formula.translate import Translator
        b, new, taken = self.b, [], [k for c in named for k in [effect._key(self.b, c)] if k]
        for t in b.tables:
            for ln in t.lines if t.of == "period" else []:
                fs = [x for x in ln.list() if x.tree is not None]
                if len(fs) < 4 or any((k[0], k[2] if t.down else k[1]) == (t.sheet, ln.i) for k in taken):
                    continue
                top, n = Counter(_far(x) for x in fs).most_common(1)[0]
                like = Counter(_written(t, ln, x) for x in fs).most_common(1)[0][0]     # the year after four quarters is a sum and no slip
                odd = [x for x in fs[1:-1] if _far(x) != top and _written(t, ln, x) == like]      # the first and the last period have reasons to differ
                if len(odd) != 1 or n < 3:
                    continue
                x = odd[0]
                y = min((y for y in fs if _far(y) == top), key=lambda y: abs(y.c - x.c) + abs(y.r - x.r))
                self.say("unlike", "formula unlike the rest of its line", [x.key], f"{x.f[:80]} is not the formula of the other periods", f"{y.at} is {y.f[:80]}", "Is this period meant to differ?", "question")
                self.found[-1]["fix"] = {"cell": x.where, "formula": Translator(y.f, y.at).translate_formula(x.at)}
                new.append(self.found[-1])
        if new and self.m is not None:
            effect.attach(b, new, self.m, f"the figures could not be recalculated: {self.why}" if self.why else "")
        for cells in typed:
            cells = [k for k in cells if self._at(k) not in named and k in b.cells]
            if cells:
                self.say("output_typed", "result that is typed", cells, f"{show(b.cells[cells[0]].v)} is typed on a sheet of results", "It stays as it is when the inputs change", "Is it an input, or should it come from the model?", "question",
                         unknown="a question, so nothing was changed")

    def circles(self, circles: list) -> None:
        """Cells that read each other. With iteration on it is a way to work, and a question when the workbook doesn't say so."""
        b, on = self.b, bool(getattr(self.seen.wb.calculation, "iterate", False))
        if not circles or on and any(isinstance(x.v, str) and x.f is None and re.search(r"(?i)iterat|itérat|circular|circulaire|تكرار|دائري", x.v) for x in b.cells.values()):
            return
        same = defaultdict(list)
        for cells in circles:
            same[tuple(sorted(_shape(b.cells[k]) for k in cells if k in b.cells))].append(sorted(cells, key=lambda k: (b.sheets.index(k[0]), k[2], k[1])))
        for group in same.values():
            one = group[0]
            path = ", ".join(self._at(k) for k in one[:5]) + (f" and {len(one) - 5} more" if len(one) > 5 else "")
            said = (f"{path} read each other in a circle" if len(one) > 1 else f"{b.cells[one[0]].f[:70]} reads its own cell") + (f", and so do {len(group) - 1} more groups like it" if len(group) > 1 else "")
            cells = [k for g in group for k in g]
            if on:
                self.say("circle", "circular reference", cells, said, "Iterative calculation is switched on, and nothing in the workbook says why", "Is the circle meant? Then a line that says so helps the next reader", "question", unknown="a question, so nothing was changed")
            else:
                self.say("circle", "circular reference", cells, said, "Iterative calculation is off, so Excel warns about it and shows 0",
                         "Break the circle, for example with interest on the opening balance" if len(one) > 1 else "Take the cell itself out of its formula", hit=self._hit(cells),
                         unknown="the figures in a circle can't be worked out")

    def failing(self, cells: list, named: set) -> None:
        """Checks that say no. One that only sums up others is not told beside them; a limit that is missed is a result, so it is asked."""
        from engines.sheets import qa
        b, wb = self.b, self.seen.wb
        if self.none:
            return
        judged = {s: qa.judgement_rows(wb[s]) for s in b.sheets if qa.CHECK_SHEETS.search(s)}
        keys = dict.fromkeys(k for k in cells if k in b.cells)
        for x in b.formulas:
            if x.sheet in judged and (qa._failing(x.v) or _small(x) and x.v == 0) or is_check(x) and (x.sheet in judged or W._has(b.name(x), W.CHECK)) and verdict(x.v) is False:
                keys[x.key] = None
        flag = _kit()._master_flag(wb, self.vals)              # a master check in the kit's own way: a sum of 1 and 0, or of differences
        if not keys and flag and _kit()._master_passes(flag[1], flag[2]) is False and effect._key(b, flag[0]) in b.cells:
            self.flag = effect._key(b, flag[0])
            keys[self.flag] = None
        keys = [k for k in keys if k[1] not in judged.get(k[0], ()) and self._at(k) not in named and not XC.is_error(b.cells[k].v)]
        bad = set(keys)
        for k in keys:
            x = b.cells[k]
            behind = [y.key for y in b.reads(x) if y.key != k]
            if any(q in bad for q in behind) or x.f is None and any(True for q in keys if q != k):
                continue
            said = f"this check says {str(x.v).upper()}" + (f" ({x.f[:70]})" if x.f else "")
            if x.f is None or _small(x) or k == self.flag or qa._ties(wb, x.f, x.sheet):
                self.say("check_fails", "check that fails", [k], said, "The figures it compares are not equal", "Find the figure that is off; the check itself is right as long as both sides mean the same",
                         unknown="which figure is off isn't known, so the effect isn't known either")
            else:
                self.say("limit_missed", "limit that is missed", [k], said, "The figures miss a limit or a target of the workbook. That is a result and no slip", "Does the reader know?", "question", unknown="nothing is wrong with the figure")

    def plugs(self) -> None:
        if self.none:
            return
        named = {c for f in self.found for c in f.get("cells") or [f["where"]]}
        for line in _kit()._plug_rows(self.seen.wb, self.vals, self.b.sheets):
            where, _, rest = line.partition(": ")
            key = effect._key(self.b, where)
            x = self.b.cells.get(key)
            if x is not None and x.where not in named and not (x.f and _FUNDS.search(self.b.label(x))):       # what the owner pays is the balance of a deal
                self.say("plug", "figure typed to make it fit", [key], f"{show(x.v) if x.f is None else x.f[:70]} stands on a line called '{self.b.label(x)[:50]}'", "A line with that name often makes a check pass and explains nothing",
                         "What is the difference made of?", "question", unknown="a question, so nothing was changed")

    def follow(self) -> None:
        """A check that fails, a balance that is off or an error that is gone once the known repairs are made follows from them, and is said with them."""
        mine = [f for f in self.found if f["rule"] in ("check_fails", "balance", "x4", "x12", "error_value", "circle") and f["level"] == "fault"]
        new = {}
        for f in self.found:
            x = effect._new_cell(self.b, f["fix"])[0] if f["level"] == "fault" and f["fix"] else None
            if x is not None:
                new.setdefault(x.key, x)
        if not mine or not new or self.m is None or self.m.why:
            return
        at = {id(f): [k for k in (effect._key(self.b, c) for c in f["cells"]) if k] for f in mine}
        wanted = {k for ks in at.values() for k in ks}
        for f in mine:                                                # the other side of a balance stands on another line of the same column
            wanted |= {q for k in at[id(f)] for q in self._sides(k)} if f["rule"] == "balance" else set()
        got, lost = self.m.repair(new, sorted(wanted))
        gone = []
        for f in mine:
            keys = at[id(f)]
            if any(k in lost for k in keys):
                continue
            if f["rule"] in ("error_value", "circle"):
                well = all(not XC.is_error(effect._text(got.get(k))) and got.get(k) is not None for k in keys)
            elif f["rule"] == "balance":
                sides = [[got.get(q) for q in self._sides(k)] for k in keys]
                well = all(None not in s and len(s) > 1 and all(isinstance(v, (int, float)) for v in s) and abs(s[0] - sum(s[1:])) < 0.5 for s in sides)
            elif f["rule"] == "x4":
                well = all(isinstance(got.get(k), (int, float)) and abs(got[k]) < 0.5 for k in keys)
            else:
                well = all(shake._says(self.b.cells[k], got.get(k)) is True or verdict(got.get(k)) is True for k in keys)
            if well:
                gone.append(f)
        self.found = [f for f in self.found if f not in gone]
        self.out["follows"] = [f"{f['where']} ({f['kind']})" for f in gone]

    def _sides(self, k: tuple) -> list:
        """The cells of a balance sheet that have to be equal in the column of its assets: the assets first."""
        from engines.forge.validate_xlsx import load_rules
        B, rows = load_rules()["xlsx"]["balance"], {}
        for r in self.b.by_sheet[k[0]]:
            x = self.b.cells.get((k[0], r, k[2]))
            lab = self.b.label(x) if x is not None else ""
            for key in ("liabilities", "equity", "liab_equity"):
                if lab and re.search(B[f"{key}_regex"], lab):
                    rows[key] = r
        return [k, *[(k[0], rows[q], k[2]) for q in (["liab_equity"] if "liab_equity" in rows else ["liabilities", "equity"] if len(rows) == 2 else [])]]


_PARTS = {"errors": "error values", "rules": "circles, balances and checks", "plugs": "lines typed to make a total fit", "follow": "what follows from what"}


_FUNDS = re.compile(r"(?i)\b(?:equity|debt|cash|loan|revolver|overdraft|borrowings?|funding|facility)\b")


def _shape(x: Cell) -> str:
    return _far(x) if x.tree is not None else f"{x.where} {x.f}"


def _written(t, ln, x: Cell) -> tuple:
    """How the heading of a cell is written: 'Q1 2026' and 'Q2 2026' are one way, '2026' is another."""
    h = next((t.heads[i] for i, y in ln.cells.items() if y is x), None)
    return ("", "") if h is None else ((h.period or " ")[0], re.sub(r"[^\W\d]+", "a", re.sub(r"\d+", "0", h.text)))


def _small(x: Cell) -> bool:
    """=IF(B8<0.001,1,0): 1 when a difference is next to nothing. What 1 and 0 mean in any other shape only the master check tells."""
    t = x.tree
    return shake._one_zero(x) and t[2][1] == ("n", 1.0) and t[2][0][0] == "o" and t[2][0][1] in ("<", "<=") and t[2][0][3][0] == "n" and abs(t[2][0][3][1]) < 1


def _outside(f: str) -> bool:
    return bool(re.search(r"\[[^\]]+\.xl\w+\]|\[\d+\][^\[\]!]*!", str(f), re.I))


def _meant(name: str) -> str:
    """The function of Excel that a misspelled one was meant to be; "" when it is an add-in's or a company's own."""
    from openpyxl.utils import FORMULAE
    got = difflib.get_close_matches(name.upper(), [f for f in FORMULAE if abs(len(f) - len(name)) <= 1 and f[:1] == name.upper()[:1]], 1, 0.8)
    return got[0] if got and len(name) > 3 else ""


def _because(why: str) -> str:
    """The reason of a missing recalculation, short: what to install is for the settings, not for an audit."""
    w = re.sub(r"^LibreOffice could not recalculate the workbook:\s*", "", str(why)).strip()
    if re.search(r"(?i)not installed|not found|no libreoffice|unavailable|could not start", w):
        return "LibreOffice could not run on this machine"
    return w[:160].rstrip(". ") if w == shake.NOT_ASKED else "LibreOffice could not run on this machine" if not w else f"LibreOffice could not recalculate it ({w[:120].rstrip('. ')})"


def _name(b: Book, x: Cell) -> str:
    lab = effect._label(b, x)
    return f"{lab} ({x.where})" if lab != x.where else lab


def _n(n: int, word: str) -> str:
    return f"{n:,} {word}{'' if n == 1 else 's'}"


def _kit():
    """The kit's modelaudit.py, which holds what the audit says of looks. It is a script of its own too, so it is loaded from where it stands."""
    name = "engines_office_kits_modelaudit"
    if name not in sys.modules:
        import importlib.util
        spec = importlib.util.spec_from_file_location(name, Path(__file__).parents[1] / "office_kits" / "excel" / "tools" / "modelaudit.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        sys.modules[name] = mod
    return sys.modules[name]


# ------------------------------------------------------------------------------------------------ the same in words
def _groups(found: list) -> list:
    """The same said of several cells of one row is one finding, at the place of its largest."""
    out: dict = {}
    for f in found:
        sheet, _, at = f["where"].rpartition("!")
        # "C2 is =B2*2" of one cell is "D2 is =C2*2" of the next: what is said counts by its rule, its row and its words without cells
        key = (f["rule"], f["level"], sheet, re.sub(r"\D", "", at), re.sub(r"\$?[A-Z]{1,3}\$?\d+|[\d.,]+", "#", f["said"])) if at else (f["rule"], f["level"], f["said"])
        out.setdefault(key, []).append(f)
    return list(out.values())


def _repair(f: dict) -> str:
    fix = f.get("fix")
    if not fix:
        return ""
    v = fix.get("formula", fix.get("value"))
    return f"{'write' if 'formula' in fix else 'type'} {v if isinstance(v, str) else repr(v)} in {fix['cell']}"


def _moves(e: list | None) -> str:
    """'Net 2027 (Summary!B1) goes from -3.75 to 23.47, up by 27.22'; the results that stay are not listed."""
    if e is None:
        return ""
    moved = sorted((x for x in e if x["now"] != x["fixed"]), key=lambda x: -abs(x["fixed"] - x["now"]) / (abs(x["now"]) or 1))
    return "; ".join(f"{x['label']}{'' if x['label'] == x['cell'] else ' (' + x['cell'] + ')'} goes from {show(x['now'])} to {show(x['fixed'])}, {'up' if x['fixed'] > x['now'] else 'down'} by {show(abs(x['fixed'] - x['now']))}" for x in moved[:3]) + (f"; {_n(len(moved) - 3, 'more result')} {'changes' if len(moved) == 4 else 'change'}" if len(moved) > 3 else "")


def _full(k: int, fs: list, alone: bool = False) -> list:
    f = fs[0]
    more = [c for x in fs for c in x.get("cells") or [x["where"]]][1:]
    kind = f" ({f['kind']})" if f.get("kind") else ""
    out = [f"{k}. {f['message'].partition(': ')[0]}: {f['said']}{kind}."]
    if f["level"] == "fault":
        fixes = [t for t in map(_repair, fs) if t]
        same = f"; the same in {', '.join(c.rpartition('!')[2] for c in more[3:11])}{' and more' if len(more) > 11 else ''}" if len(fixes) > 4 else ""
        out.append(f"   Fix: {'; '.join(fixes[:4])}{same}." if fixes else f"   Fix: {f['should'][:1].lower()}{f['should'][1:]}.")
    else:
        out.append(f"   To settle: {f['should']}{'' if f['should'].endswith('?') else '.'}" + (f" If it is a slip: {_repair(f)}." if f.get("fix") else ""))
    if more and not (f["level"] == "fault" and sum(bool(x.get("fix")) for x in fs) > 1):
        out.append(f"   {'All its cells: ' + fs[0]['where'] + ', ' if f['rule'] == 'circle' else 'The same in '}{', '.join(more[:8])}{f' and {len(more) - 8} more' if len(more) > 8 else ''}.")
    out.append(f"   Why: {f['why']}.")
    moves = _moves(f["effect"])
    says = moves or ("the main results stay the same today" if f["effect"] is not None else "")
    out.append(f"   Effect{' of this repair alone' if alone and moves else ''}: {'; '.join(t for t in (says, f['effect_why']) if t)}.")
    return out


def words(got: dict) -> str:
    """The report as text: what is wrong first, then what is asked, what was checked, what was not, and last how the file looks."""
    name = got.get("file") or "the workbook"
    if not got.get("opened", True):
        return f"Nothing was checked in {name}: {got['not_checked'][0]['why']}."
    groups = _groups(got["findings"])
    faults, asked = [g for g in groups if g[0]["level"] == "fault"], [g for g in groups if g[0]["level"] != "fault"]
    counts = " and ".join(t for t in (_n(len(faults), "fault") if faults else "", _n(len(asked), "question") if asked else "") if t)
    whole = got.get("tested", True) and not any(x["what"] == "the figures" for x in got["not_checked"])
    if faults:
        out = [f"{name}: {counts} found." + (" The one that leaves the main results furthest off, once the others are repaired, comes first." if len(faults) > 1 else "")]
    elif whole:
        out = [f"Nothing wrong found in {name}." + (f" {counts} to settle." if asked else "")]
    else:
        out = [f"{name} has no formulas, so there is nothing to work out or to check."] if not got.get("formulas") else [f"No fault found in the parts of {name} that could be checked; what was left out is named below." + (f" {counts} to settle." if asked else "")]
    k = 0
    for title, gs in (("Faults", faults), ("Questions, which may be right as they are", asked)):
        if gs:
            out += ["", title]
            for g in gs:
                k += 1
                out += _full(k, g, gs is faults and len(gs) > 1) if k <= IN_FULL else [f"{k}. {g[0]['message'].partition(': ')[0]}: {g[0]['said'][:140]}." + (f" Fix: {_repair(g[0])}." if g[0].get("fix") else "")]
        if gs is faults and got.get("follows"):
            out.append(f"Gone with these repairs, so not faults of their own: {', '.join(got['follows'][:8])}.")
        both = got.get("together")
        if gs is faults and both and (t := _moves(both["effect"]) or both["why"]):
            out.append(f"All repairs together: {t}.")
    if len("\n".join(out)) > MAX_TEXT - 2500:
        keep, size = [], 0
        for line in out:
            size += len(line) + 1
            if size > MAX_TEXT - 2600:
                break
            keep.append(line)
        last = max((int(m[1]) for m in (re.match(r"(\d+)\. ", x) for x in keep) if m), default=0)
        out = keep + [f"... and {k - last} more, not listed here to keep this readable. Repair these first and run the audit again."]
    hidden = got.get("hidden") or []
    sheets = got.get("sheets") or []
    out += ["", "Checked", f"- {_n(len(sheets), 'sheet')} ({', '.join(sheets[:12])}{' and more' if len(sheets) > 12 else ''}), {_n(got.get('formulas', 0), 'formula')} in {_n(got.get('cells', 0), 'filled cell')}"]
    if hidden:
        out.append(f"- hidden {'sheet' if len(hidden) == 1 else 'sheets'} read too: {', '.join(hidden[:12])}{' and more' if len(hidden) > 12 else ''}")
    kinds = list(dict.fromkeys([*got["checked"], *got.get("also", [])]))
    if kinds:
        out.append(f"- looked for: {', '.join(kinds)}")
    if got["not_checked"]:
        out += ["", "Not checked", *[f"- {x['what']}: {x['why']}." for x in got["not_checked"]]]
    if got["style"]:
        out += ["", "Looks, a matter of taste and nothing to repair", *[f"- {x}" for x in got["style"][:8]]]
    return "\n".join(out)


__all__ = ["report", "words"]
