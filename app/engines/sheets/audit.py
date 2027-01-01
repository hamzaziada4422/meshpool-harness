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
from collections import defaultdict
from pathlib import Path

from engines.sheets import effect, graph, logic, shake
from engines.sheets import words as W
from engines.sheets.graph import Book, Cell, _far, _neat, cells_in, is_check, once, terms, verdict, walk
from engines.sheets.logic import show
from meshpool_harness import xl_cells as XC
from meshpool_harness import xl_functions
from meshpool_harness.core.swallowed import swallowed

MOVED = ("check that can never fail", "limit compared the wrong way round")      # the kinds that need the model worked out again
# what is held against what, with the kinds that rest on it. A list of the slips that were looked for reads as if none of them could be in the file (31 Dec 2026)
COMPARED = (("each formula with those beside it in its row and column", ("reference slipped one cell", "typed over a formula")),
            ("each total and range with the lines beside it", ("total that skips a line", "range too short or too long")),
            ("each opening balance with the closing one before it", ("balance that doesn't roll forward",)),
            ("the cases of a table with each other", ("case that goes against its name",)),
            ("the headings of the periods that meet in a formula", ("wrong period",)),
            ("the stored figures with the file worked out again", ("error values",)),
            ("the checks of the file with what they say when a figure is moved", ("check that can never fail",)))
BLIND = ("- what no comparison shows: an assumption that is too high or too low, one figure typed in another unit than its label says, and a cell that holds another thing than "
         "its label says. Read the inputs once against where they come from.")
MAX_TEXT = 11_000
IN_FULL = 12                                      # findings told with all their parts; the rest get a line each


# ------------------------------------------------------------------------------------------------ the report
@once()
def report(path, input_color: str | None = None, link_color: str | None = None, recalc: bool = True) -> dict:
    p = Path(path)
    out: dict = {"file": p.name, "findings": [], "outputs": [], "checked": [], "not_checked": [], "style": [], "opened": True, "tested": False,
                 "sheets": [], "hidden": [], "formulas": 0, "cells": 0, "also": [], "together": None}
    no = _shut(p)
    seen = None
    if not no and (n := cells_in(p)) > graph.MAX_CELLS:
        return _huge(p, out, n)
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


_FORMATTED = "empty but formatted"


def _huge(p: Path, out: dict, n: int) -> dict:
    """The report on a workbook with too many cells to open here: the error values it was saved with, and that the rest was not tested."""
    from meshpool_harness.xl_values import saved_errors
    out.update(cells=n)
    why = f"the workbook holds too many cells to test ({n:,})"
    if only := graph.formatted_in(p):
        why = f"the workbook holds {n:,} cells, {only[1]:,} of them {_FORMATTED}; without that formatting it could be tested"
    out["not_checked"].append({"what": "the figures, the logic and the checks", "why": why})
    for sheet, at, value, k in saved_errors(p):
        said, why = f"it shows {value}" + (f", and {k - 1} more cells of this sheet show an error" if k > 1 else ""), "The file was saved with it"
        out["findings"].append({"rule": "error_value", "kind": "error value", "level": "fault", "where": f"{sheet}!{at}", "said": said, "why": why, "should": "Correct the formula or the figure behind it",
                                "message": f"{sheet}!{at}: {said}. {why}. Correct the formula or the figure behind it.", "fix": None, "effect": None, "effect_why": "the workbook was not worked out", "weight": 0.0, "cells": [f"{sheet}!{at}"]})
    return out


_OF_THE_GATE = frozenset(("error_value", "package", "balance", "limit_missed", "output_typed", "x0", "x3", "x4", "x12"))      # its own rules say these


@once()
def points(path, rules: list | None = None, seconds: float | None = None, errors: dict | None = None) -> tuple:
    """(findings, what could not be tested, what follows from them) for the finish gate (office_finish): the same list as report() gives, but for what the
    rules of the gate say of a file themselves. `rules`: what validate_xlsx found in this very file, for a caller that has run it. `seconds`: what the look may take (shake.examine).
    `errors` is filled with the error values, for a gate whose own rules tell too much of them: "told" (the findings), "unknown" (functions that this LibreOffice
    doesn't have, though the file is right) and "bare" (one lacks its prefix)."""
    seen = shake.examine(str(path), seconds=seconds)
    if seen.wb is None:
        return seen.found, seen.note, []
    out: dict = {"file": Path(path).name, "not_checked": [], "follows": []}
    one = _Audit(Path(path), seen, out, rules)
    one.look()
    if errors is not None and one.b is not None and not one.none:
        errors.update(told=[f for f in one.found if f["rule"] == "error_value"], unknown=out.get("unknown") or [], bare=bool(out.get("bare")))
    return [f for f in one.found if f["rule"] not in _OF_THE_GATE], seen.note, out["follows"]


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
    def __init__(self, p: Path, seen, out: dict, broken: list | None = None):
        self.p, self.seen, self.out, self.found, self.broken = p, seen, out, list(seen.found), broken
        self.b, self.m, self.why, self.vals = seen.book, seen.machine, seen.why, seen.vals

    def left(self, what: str, why: str) -> None:
        self.out["not_checked"].append({"what": what, "why": why})

    def run(self, input_color, link_color) -> None:
        out, seen = self.out, self.seen
        self.look()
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

    def look(self) -> None:
        self.values()
        if self.b is not None or not self.seen.formulas:
            for part in (self.errors, self.rules, self.plugs, self.cells_as_text, self.whole_shares, self.proved, self.follow, self.typed_totals, self.typed_balances, self.words) if self.b is not None else (self.cells_as_text, self.typed_totals, self.typed_balances):
                n = list(self.found)
                try:
                    part()
                except Exception as e:  # noqa: BLE001 - one part that stumbles never hides the others
                    swallowed(e, f"sheets.audit.{part.__name__}")
                    self.found = n
                    self.left(_PARTS[part.__name__], "the check stopped with an error")
        for f in self.found:
            if f["level"] != "fault":
                _only_asks(f)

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
            from engines.sheets import expert
            try:
                bare = [x.where for _, xs in expert.no_source(self.b, seen.wb, black=True) for x in xs[:1]]
            except Exception as e:  # noqa: BLE001 - a question nobody could ask costs no finding
                swallowed(e, "sheets.audit.sources")
                bare = []
            if bare:
                n = len(bare)
                self.left("where the typed figures come from", f"{_n(n, 'input')} {'names' if n == 1 else 'name'} no source or reason beside {'it' if n == 1 else 'them'}: " + ", ".join(bare[:8]) + (f" and {n - 8} more" if n > 8 else ""))
            out["also"] = (["circular reference"] if self.none else ["error values", "circular reference", "balance sheets that don't balance", "checks that fail"])

    def words(self) -> None:
        """A typed figure beside words quoted for it that give another one. Either may be the slip, so it is a question."""
        from engines.sheets import sourced
        for x in self.b.cells.values():
            if x.typed and x.num and (said := sourced.unlike_its_words(self.b, x))[0]:
                self.say("unlike_its_words", "figure unlike the words quoted for it", [x.key], f"{show(x.v)} is typed, and the words in {said[1]} say {said[0]}", "One of the two is another figure",
                         "Which is right?", "question", unknown="a question, so nothing was changed")

    # ---- findings of the audit itself
    def say(self, rule: str, kind: str, cells: list, said: str, why: str, should: str, level: str = "fault", hit: list = (), unknown: str = "", name: str = "") -> None:
        """A finding in the form of logic.say. `hit`: the main results that show nothing usable because of it."""
        x = self.b.cells.get(cells[0]) if self.b is not None and cells and isinstance(cells[0], tuple) else None
        cells = list(dict.fromkeys(cells))
        names = [self._at(k) for k in cells]
        where = names[0] if names else ""
        name = (self.b.called(x) if x is not None else "") or name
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
        typed = {(x.sheet, x.at): x.where for x in bad.values() if x.f is None and x.v == "#N/A"}
        named |= {typed[at] for at in XC.meant_na({(x.sheet, x.at): [(y.sheet, y.at) for y in b.reads(x)] for x in bad.values()} if typed else {}, set(typed))}
        for x in bad.values():
            if any(y.key in bad and y.key != x.key for y in b.reads(x)):
                continue
            if x.f and _outside(x.f):
                away.append(x)
            elif x.where in named or x.f and re.search(r"(?i)\bNA\(\s*\)", x.f) and str(x.v) == "#N/A" or x.key in {y.key for y in b.reads(x)}:
                continue                                             # said already; meant so; a circle, which has a finding of its own
            elif str(x.v) == "#NAME?" and x.f and (fs := XC.unknown_functions(x.f)):
                bare = [f for f in XC.own_functions(x.f) if xl_functions.prefix(f)]
                own = [f for f in XC.own_functions(x.f) if _meant(f)]
                if bare:
                    groups[x.sheet, "bare", bare[0], _shape(x)].append(x)
                elif own:
                    groups[x.sheet, "misspelled", own[0], _shape(x)].append(x)
                else:
                    unknown[", ".join(fs[:3])].append(x)
            else:
                groups[x.sheet, str(x.v), "", _shape(x)].append(x)
        for (_, code, fn, _), xs in groups.items():
            x, fix = xs[0], ""
            if code == "bare":
                pre, fix = xl_functions.prefix(fn), xl_functions.prefixed(x.f)
                said, why = f"{_neat(x.f)} shows {x.v}", f"{fn} stands in the file without the {pre} that Excel keeps before it, so Excel shows {x.v} too"
                should = f"Write it to the file as {fix}" if fix else f"Write it to the file as {pre}{fn}(...), with _xlpm. before each name that it defines"
            elif fn:
                said, why, should = f"{_neat(x.f)} shows {x.v}", f"Excel has no function {fn}", f"Write {_meant(fn)}"
            else:
                said, why, should = f"{_neat(x.f)} shows {x.v}" if x.f else f"{x.v} is typed here", *self._cause(x)
            self.say("error_value", "error value", [y.key for y in xs], said, why, should, hit=self._hit([y.key for y in xs]))
            self.out["bare"] = self.out.get("bare") or code == "bare"
        self.out["unknown"] = [fs for fs, xs in unknown.items() if not all(XC.own_functions(x.f) for x in xs)]      # an add-in's function may be a made-up one: the gate asks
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
        rate = next((n for n in walk(tree) if n[0] == "f" and n[1] in ("IRR", "XIRR", "MIRR", "RATE") and n[2]), None) if tree is not None else None
        if rate is not None and code in ("#N/A", "#NUM!", "#VALUE!", "#DIV/0!"):
            ys = [y.v for m in rate[2] if m[0] == "r" for y in b.inside(m) if y.num]
            one = "every amount it reads is above 0" if ys and min(ys) >= 0 else "every amount it reads is below 0" if ys and max(ys) <= 0 else ""
            one = one if all(m[0] in "rn" for m in rate[2]) else ""        # -E7 is a payment the other way: what the cells hold isn't what the function reads
            return f"{rate[1]} finds no rate for the amounts it reads" + (f": {one}" if one else ""), "A rate of return needs money going out and money coming in; check the signs and the range"
        if code == "#N/A":
            n = next((n for n in walk(tree) if n[0] == "f" and n[1] in ("MATCH", "VLOOKUP", "HLOOKUP", "XLOOKUP", "XMATCH", "LOOKUP") and n[2]), None) if tree is not None else None
            if n is None:
                return "Nothing in its formula looks a value up, so a function in it finds no answer for the figures it reads", "Check the figures it reads"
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
        got = self.broken if self.broken is not None and not self.why else validate(str(self.p), do_recalc=False if self.why else None).get("failures") or []
        got = [f for f in got if f.get("status") == "fail" and f.get("rule") != "X7"]      # X7 rests on what the engine worked out beside the file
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
            elif self.none and rule in ("X3", "X4", "X12") or not cells or all(self._at(k) in named for k in cells):
                continue
            elif rule == "X3":
                if any(x["rule"] == "not_equal" and (k := effect._key(b, x["where"])) and (k[0], k[2]) == (cells[0][0], cells[0][2]) for x in self.found):
                    continue
                self.say("balance", "balance sheet that doesn't balance", cells, f"assets and what stands against them are {show(abs(m))} apart" if (m := f.get("measured")) else "assets are not equal to what stands against them", "The two sides of a balance sheet are equal",
                         "Find the line that is missing on one side; it is no figure to type in", unknown="which line is off isn't known, so the effect isn't known either")
            elif check == "formula_text_reference":
                self.as_text(cells, "fault", "Make it a formula that reads that cell", "no figure stands there, so the effect isn't known")
            else:
                said, _, rest = f["message"].partition(". ")
                self.say(rule.lower(), {"X4": "total that doesn't tie", "X12": "check that says something else than its rows"}.get(rule, "formula that can't be read"),
                         cells, _PLACES.sub("", said), rest.strip(". ") or "Its own figures say otherwise", "Correct the formula" if rule != "X4" else "Correct the figures until they tie", unknown="which figure is off isn't known, so the effect isn't known either")
        self.circles(circles)
        self.failing(fails, named)
        self.typed_results(typed, named)

    @staticmethod
    def _at(k: tuple) -> str:
        return Cell(*k, None, None, "").where

    def _key(self, c, f) -> tuple | None:
        c = str(c or "")
        if "!" not in c and f.get("sheet"):
            c = f"{f['sheet']}!{c}"
        return effect._key(self.b, c)

    def typed_results(self, typed: list, named: set) -> None:
        """Figures typed on a sheet of results: asked. A formula unlike the rest of its line is the business of the reader (logic.odd_one), which knows the
        reasons a line may have; a second look here asked about them all over again."""
        b = self.b
        for cells in typed:
            cells = [k for k in cells if self._at(k) not in named and k in b.cells]
            if cells:
                self.say("output_typed", "result that is typed", cells, f"{show(b.cells[cells[0]].v)} is typed on a sheet of results", "It stays as it is when the inputs change", "Is it an input, or should it come from the model?", "question",
                         unknown="a question, so nothing was changed")

    def circles(self, circles: list) -> None:
        """Cells that read each other. With iteration on it is a way to work, and a question when the workbook doesn't say so."""
        b, on = self.b, bool(getattr(self.seen.wb.calculation, "iterate", False))
        told = {k for f in self.found for k in f.get("ring") or ()}
        if self.m is not None and self.m.at:
            circles = [g for g in circles if not set(g) <= set(self.m.opened)]      # a switch keeps it open
        circles = [g for g in circles if not told & set(g)]              # the logic has named it, with its cause where that is known
        if not circles or on and any(isinstance(x.v, str) and x.f is None and re.search(r"(?i)iterat|itérat|circular|circulaire|تكرار|دائري", x.v) for x in b.cells.values()):
            return
        same = defaultdict(list)
        for cells in circles:
            same[tuple(sorted(_shape(b.cells[k]) for k in cells if k in b.cells))].append(sorted(cells, key=lambda k: (b.sheets.index(k[0]), k[2], k[1])))
        for group in same.values():
            one = group[0]
            path = ", ".join(self._at(k) for k in one[:5]) + (f" and {len(one) - 5} more" if len(one) > 5 else "")
            said = (f"{path} read each other in a circle" if len(one) > 1 else f"{_neat(b.cells[one[0]].f)} reads its own cell") + (f", and so do {len(group) - 1} more groups like it" if len(group) > 1 else "")
            cells = [k for g in group for k in g]
            if on:
                self.say("circle", "circular reference", cells, said, "Iterative calculation is switched on, and nothing in the workbook says why", "Is the circle meant? Then a line that says so helps the next reader", "question", unknown="a question, so nothing was changed")
            else:
                self.say("circle", "circular reference", cells, said, "Iterative calculation is off, so Excel can't work it out and warns when the file opens",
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
        off = self._gaps(judged)
        keys.update(dict.fromkeys(off))
        flag = _kit()._master_flag(wb, self.vals, named=True)  # a master check in the kit's own way: a sum of 1 and 0, or of differences
        if not keys and flag and _kit()._master_passes(flag[1], flag[2]) is False and effect._key(b, flag[0]) in b.cells and not self._counts(effect._key(b, flag[0])):
            self.flag = effect._key(b, flag[0])
            keys[self.flag] = None
        keys = [k for k in keys if k[1] not in judged.get(k[0], ()) and self._at(k) not in named and not XC.is_error(b.cells[k].v) and not _nil(b.cells[k]) and not shake.passes(b, b.cells[k])]
        bad = set(keys)
        for k in keys:
            x = b.cells[k]
            if why := self._owned(x):
                shown = f"this check shows a difference of {show(abs(x.v))}" if k in off else f"this check says {str(x.v).upper()}"
                self.say("check_fails", "check that fails", [k], shown, f"The workbook says why: {why}", "Does the reader know?", "question", unknown="the workbook reports it itself")
                continue
            behind = [y.key for y in b.reads(x) if y.key != k]
            if any(q in bad for q in behind) or x.f is None and any(True for q in keys if q != k):
                continue
            if k in off:
                self.say("check_fails", "check that fails", [k], f"this check shows a difference of {show(abs(x.v))} ({_neat(x.f)})", "It is 0 when both sides agree" + ("" if off[k] else ", and nothing here says whether this one has to be"),
                         "Find the figure that is off; the check itself is right as long as both sides mean the same", "fault" if off[k] else "question", unknown="which figure is off isn't known, so the effect isn't known either")
                continue
            said = f"this check says {str(x.v).upper()}" + (f" ({_neat(x.f)})" if x.f else "")
            if x.f is None or _small(x) or k == self.flag or qa._ties(wb, x.f, x.sheet):
                self.say("check_fails", "check that fails", [k], said, "The figures it compares are not equal", "Find the figure that is off; the check itself is right as long as both sides mean the same",
                         unknown="which figure is off isn't known, so the effect isn't known either")
            else:
                self.say("limit_missed", "limit that is missed", [k], said, "The figures miss a limit or a target of the workbook. That is a result and no slip", "Does the reader know?", "question", unknown="nothing is wrong with the figure")

    def _owned(self, x: Cell) -> str:
        """What the workbook itself says of a check that fails: a comment on a cell of its row, or words typed to the right of it in a column that has none
        beside a check that holds. A column with words in every row describes the checks and explains none of them."""
        b, row = self.b, self.b.by_sheet[x.sheet][x.r]
        ws = self.seen.wb[x.sheet]
        note = next((" ".join(str(c.comment.text).split()) for y in row.values() if (c := ws.cell(y.r, y.c)).comment is not None and str(c.comment.text or "").strip()), "")
        for c, y in sorted(row.items()) if not note else ():
            if c > x.c and y.f is None and isinstance(y.v, str) and len(y.v.split()) >= 3 and any(
                    c not in q and (z := q.get(x.c)) is not None and z.tree is not None and shake._bare_shape(z) == shake._bare_shape(x) for q in b.by_sheet[x.sheet].values()):
                note = y.v.strip()
                break
        if not note and x.num:                    # on another sheet or row: the figure itself, and for one of two digits the name of its row too
            n = abs(x.v)
            as_said = {f"{n:{f}}" for f in (",.0f", ".0f", ",.1f", ".1f", ",.2f", ".2f") if abs(float(f"{n:{f[-3:]}}") - n) < 1e-9}
            rx = re.compile(r"(?<![\d.,])(?:" + "|".join(map(re.escape, sorted(as_said) or ["$^"])) + r")(?![\d]|[.,]\d)")
            sure, name = len(re.sub(r"\D", "", f"{n:.2f}").strip("0")) > 2, W.norm(b.name(x)).strip()
            note = next((y.v.strip() for y in b.cells.values() if y.f is None and isinstance(y.v, str) and len(y.v.split()) >= 5 and rx.search(y.v)
                         and (sure or name and name in W.norm(y.v))), "")
        return f"'{note[:120]}'" if note else ""

    def _counts(self, k: tuple) -> bool:
        """How many checks fail, or how many pass: =COUNTIF(E2:E9,"look") is 0 when all is well, and a sum of eight 1s is 8."""
        x = self.b.source(self.b.cells[k])
        if x.tree is None:
            return isinstance(x.v, (int, float)) and not isinstance(x.v, bool)
        return any(n[0] == "f" and str(n[1]).startswith("COUNT") for n in walk(x.tree)) or any(shake._one_zero(y) for y in self.b.reads(x)) and any(n[0] == "f" and n[1] in ("SUM", "SUMPRODUCT") for n in walk(x.tree))

    def _gaps(self, judged: dict) -> dict:
        """{a check that shows a difference which is not 0: whether it is sure to be meant as 0}, but for one under "headroom" or "above the minimum"."""
        b, out = self.b, {}
        for x in b.formulas:
            if not (shake.is_gap(b, x) or shake.met(b, x)) or is_check(x) or shake._one_zero(x) or W.limit(b.name(x)) or W._has(b.name(x), _ROOM):
                continue
            sides = [y for y in b.reads(x) if y.num]
            if abs(x.v) <= max(0.011, 1e-6 * max((abs(y.v) for y in sides), default=0)) or len(sides) == 2 and logic.other_time(b, *sides):
                continue
            line = [y for y in b.by_sheet[x.sheet][x.r].values() if y.key != x.key and y.num and shake.is_gap(b, y)]
            out[x.key] = shake.is_gap(b, x) and bool(x.sheet in judged or shake.meant_nil(b, x) or W._has(b.name(x), _EVEN) or any(abs(y.v) <= 0.011 for y in line))
        return out

    def cells_as_text(self) -> None:
        """A column of Valuation!$B$4 as text under a heading that doesn't say whether the cells are listed or their figures belong there."""
        unsure: dict = {}
        XC.text_refs(self.seen.wb, unsure)
        for sh, at in unsure.items():
            self.as_text([(sh, r, c) for r, c in at], "question", "Is it a list of cells, or do the figures belong there?", "a question, so nothing was changed")

    def as_text(self, cells: list, level: str, should: str, unknown: str) -> None:
        sh, r, c = cells[0]
        self.say("text_reference", "reference that stands as text", cells, as_text(len(cells), self.seen.wb[sh].cell(r, c).value), "The reader sees those words and no figure", should, level, unknown=unknown)

    def typed_totals(self) -> None:
        """Typed totals that are not the sum of their lines, one question for a sheet. Nothing typed shows what was meant, so it is never a fault."""
        from engines.sheets.typed_totals import figure, unexplained
        named = {c for f in self.found for c in f.get("cells") or [f["where"]]}
        for sheet, all_ in unexplained(self.seen.wb).items():
            if not (got := [x for x in all_ if self._at((sheet, *x[:2])) not in named]):
                continue
            (_, _, name, total, run), *more = got
            more = [(self._at((sheet, r, c)).rpartition("!")[2], t, x) for r, c, _, t, x in more]
            said = f"it says {figure(total)}, and the lines above it add up to {figure(run)}, a difference of {figure(abs(total - run))}"
            said += "".join(f"; {at} says {figure(t)}, its lines {figure(x)}" for at, t, x in more[:3]) + (f"; {len(more) - 3} more on this sheet" if len(more) > 3 else "")
            self.ask_typed("sum_typed", "typed total unlike its lines", [(sheet, r, c) for r, c, *_ in got], name, said, [("", total, run), *more])

    def typed_balances(self) -> None:
        """A typed balance sheet whose two sides differ: in a workbook without formulas what the rules of the gate say, and where the column may show a part a question."""
        from engines.forge.common import load_rules
        from engines.sheets import truth
        from engines.sheets.typed_totals import figure
        named = {c for f in self.found for c in f.get("cells") or [f["where"]]}
        for ws in self.seen.wb.worksheets:
            rows = truth._bs_rows(ws, load_rules()["xlsx"]["balance"])
            if "assets" not in rows or "liab_equity" not in rows and not {"liabilities", "equity"} <= rows.keys():
                continue
            off, asked, _ = truth.off_balance(ws, lambda at, w=ws: self.vals[w.title][at].value if self.vals is not None else w[at].value, rows, lambda a: max(0.01, 1e-7 * abs(a)))
            for c, a, both in [*(off if not self.seen.formulas else []), *asked]:
                keys = [(ws.title, rows[k], c) for k in ("assets", "liab_equity") if k in rows]
                if {self._at(k) for k in keys} & named:
                    continue
                name, said = str(ws.cell(rows["assets"], 1).value or "Total assets").strip(), f"it says {figure(a)}, and liabilities plus equity are {figure(both)}, a difference of {figure(abs(a - both))}"
                if (c, a, both) in asked:
                    self.ask_typed("sides_not_equal", "two sides of a balance sheet apart", keys, name, said, [("", a, both)])
                else:
                    self.say("balance", "balance that is off", keys, said, "Assets and what finances them have to be equal", "Find the line that is missing or wrong", name=f"'{name}'")

    def ask_typed(self, rule: str, kind: str, keys: list, name: str, said: str, sums: list) -> None:
        """`sums`: (the cell, "" for the first, its figure, the one it is set against), for the sentence in another language (filereply.odd)."""
        self.say(rule, kind, keys, said, "Nothing in the figures explains it", "", "question", name=f"'{name[:50]}'")
        self.found[-1]["sums"] = sums

    def plugs(self) -> None:
        if self.none:
            return
        named = {c for f in self.found for c in f.get("cells") or [f["where"]]}
        for line in _kit()._plug_rows(self.seen.wb, self.vals, self.b.sheets):
            where, _, rest = line.partition(": ")
            key = effect._key(self.b, where)
            x = self.b.cells.get(key)
            if x is not None and x.where not in named and not self._only_compared(x) and not (x.f and _FUNDS.search(self.b.label(x))):       # what the owner pays is the balance of a deal
                self.say("plug", "figure typed to make it fit", [key], f"{show(x.v) if x.f is None else _neat(x.f)} stands on a line called '{self.b.label(x)[:50]}'", "A line with that name often makes a check pass and explains nothing",
                         "What is the difference made of?", "question", unknown="a question, so nothing was changed")

    def _only_compared(self, x: Cell) -> bool:
        """A tolerance: every formula that reads it holds another figure against it, so it is in no total and makes nothing fit."""
        ys = self.b.readers(x.key) if x.typed else []
        return bool(ys) and all(y.tree is not None and sum(n[0] == "r" and n[1:4] == x.key for n in walk(y.tree))
                                == sum(m[0] == "r" and m[1:4] == x.key for n in walk(y.tree) if n[0] == "o" and n[1] in ("<", "<=", ">", ">=") for m in n[2:4]) for y in ys)

    def whole_shares(self) -> None:
        """A coupon of 4.75 among 3.6% and 5.25%, and the yield worked out from it is an error that goes with 4.75%: the file proves which share is meant,
        and the typed figure is the slip, not the error."""
        errs = [k for f in self.found if f["rule"] == "error_value" and not f["fix"] for k in (effect._key(self.b, c) for c in f.get("cells") or [f["where"]]) if k]
        for f in self.found if errs and self.m is not None and not self.m.why else ():
            x = self.b.cells.get(effect._key(self.b, f["where"])) if f["rule"] in ("percent", "scale") and f["level"] == "question" and not f["fix"] else None
            if x is None or not x.typed:
                continue
            near = [y.v for d in (-3, -2, -1, 1, 2, 3) for k in ((x.sheet, x.r + d, x.c), (x.sheet, x.r, x.c + d)) if (y := self.b.cells.get(k)) is not None and y.typed and y.num and 0 < y.v < 1]
            fix = {"cell": x.where, "value": float(f"{x.v / 100:.12g}")}
            if not near or not min(near) / 2 <= x.v / 100 <= max(near) * 2 or min(near) / 2 <= x.v / 10 <= max(near) * 2:
                continue
            got, lost = self.m.repair({x.key: effect._new_cell(self.b, fix)[0]}, errs)
            if lost or any(got.get(k) is None or XC.is_error(effect._text(got.get(k))) for k in errs):
                continue
            should = f"Write {x.v:g}%, which is {x.v / 100:g}: with it the error in {self.b.cells[errs[0]].at} is gone"
            f.update(level="fault", kind="percentage typed as a whole number", fix=fix, message=f["message"].replace(f["should"], should), should=should)
            effect.attach(self.b, [f], self.m)

    def proved(self) -> None:
        """A formula unlike its row is only asked about. A check that fails, and that holds as soon as this one formula is worked out like its row, proves it wrong. It has to
        read that very cell: a check of what comes out at the end may only expect the same in every period, where one was meant to differ."""
        asked = [(f, x) for f in self.found if f["rule"] == "odd_one" and f["level"] == "question" and f["where"] in self.seen.undo
                 for x in [effect._new_cell(self.b, {"cell": f["where"], "formula": self.seen.undo[f["where"]]})[0]] if x is not None]
        fails = [(c, k) for c in self.found if c["rule"] == "check_fails" and c["level"] == "fault" for k in [effect._key(self.b, c["where"])] if k]
        if not asked or not fails or self.m is None or self.m.why:
            return
        got = {id(f): self.m.repair({x.key: x}, [k for _, k in fails]) for f, x in asked}
        for c, k in fails:
            does = [(f, x) for f, x in asked if x.key in self._checked(k) and k not in got[id(f)][1] and self._holds(k, got[id(f)][0].get(k))]
            if len(does) != 1 or does[0][0]["level"] == "fault":
                continue
            f, x = does[0]
            f.update(level="fault", fix={"cell": f["where"], "formula": x.f}, should="Use the formula of its row", why=f"{f['why']}, and the check {c['where']} holds once this one is worked out the same way")
            f["message"] = f"{_head(f)}: {f['said']}. {f['why']}. {f['should']}."
            effect.attach(self.b, [f], self.m)

    def _checked(self, k: tuple) -> set:
        """The cells that a check reads, by itself or through a line beside it on its sheet."""
        near = self.b.reads(self.b.cells[k])
        return {z.key for y in near for z in [y, *(self.b.reads(y) if y.sheet == k[0] else ())]}

    def _holds(self, k: tuple, v) -> bool:
        """Does the check k hold when it shows v?"""
        x = self.b.cells[k]
        if shake.is_gap(self.b, x) or shake.met(self.b, x):
            return isinstance(v, (int, float)) and abs(v) <= max(0.011, 1e-6 * max((abs(y.v) for y in self.b.reads(x) if y.num), default=0))
        return shake._says(x, v) is True or verdict(v) is True

    def follow(self) -> None:
        """A check that fails, a balance that is off or an error that is gone once the known repairs are made follows from them, and is said with them."""
        mine = [f for f in self.found if f["rule"] in ("check_fails", "balance", "not_equal", "x4", "x12", "error_value", "circle", "circular") and f["level"] == "fault"]
        new = {}
        for f in self.found:
            x = effect._new_cell(self.b, f["fix"])[0] if f["level"] == "fault" and f["fix"] else None
            if x is not None:
                new.setdefault(x.key, x)
        if not mine or not new or self.m is None or self.m.why:
            return
        mine = [f for f in mine if not f["fix"]]
        at = {id(f): [*(f.get("pair") or f.get("ring") or [k for k in (effect._key(self.b, c) for c in f.get("cells") or [f["where"]]) if k])] for f in mine}
        wanted = {k for ks in at.values() for k in ks}
        for f in mine:                                                # the other side of a balance stands on another line of the same column
            wanted |= {q for k in at[id(f)] for q in self._sides(k)} if f["rule"] == "balance" else set()
        got, lost = self.m.repair(new, sorted(wanted))
        gone = []
        for f in mine:
            keys = at[id(f)]
            if any(k in lost for k in keys):
                continue
            if f["rule"] == "not_equal":
                u, v = (got.get(k) for k in keys) if len(keys) == 2 else (None, None)
                well = all(isinstance(q, (int, float)) for q in (u, v)) and abs(u - v) <= max(0.01, 1e-3 * abs(u))
            elif f["rule"] in ("error_value", "circle", "circular"):
                well = all(not XC.is_error(effect._text(got.get(k))) and got.get(k) is not None for k in keys)
            elif f["rule"] == "balance":
                sides = [[got.get(q) for q in self._sides(k)] for k in keys]
                well = all(None not in s and len(s) > 1 and all(isinstance(v, (int, float)) for v in s) and abs(s[0] - sum(s[1:])) < 0.5 for s in sides)
            elif f["rule"] == "x4":
                well = all(isinstance(got.get(k), (int, float)) and abs(got[k]) < 0.5 for k in keys)
            else:
                well = all(self._holds(k, got.get(k)) for k in keys)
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


def _only_asks(f: dict) -> None:
    """A question names the cell and what is unusual about it: no repair, and no figure that "would be" right, because nothing proves one (31 Dec 2026: "Write
    =E3+E4" about the eliminations of a right consolidation, which would have turned a profit of 4,200 into a loss)."""
    if not f["should"].endswith("?"):
        head, f["should"] = _head(f), "Is that meant?"
        f["message"] = f"{head}: {f['said']}. {f['why']}."
    f.update(fix=None, effect=None, effect_why="")


def as_text(n: int, first) -> str:
    return f"{'it holds' if n == 1 else f'it and {n - 1} more hold'} the name of a cell as text, '{str(first).strip()}'"


# the cells a rule names first: 'My plan'!B4:B5, D7 (3 formulas):
_PLACES = re.compile(r"^(?:'(?:[^']|'')+'|[^\s!]+)![A-Z]+\d+(?::[A-Z]+\d+)?(?:, [A-Z]+\d+(?::[A-Z]+\d+)?)*(?: and \d+ more cell\(s\))?(?: \(\d+ formulas?\))?:?\s*")
_PARTS = {"errors": "error values", "rules": "circles, balances and checks", "plugs": "lines typed to make a total fit", "cells_as_text": "references that stand as text", "typed_totals": "typed totals", "typed_balances": "typed balance sheets", "whole_shares": "percentages behind an error", "proved": "what makes a check fail", "follow": "what follows from what"}


_ROOM = W._phrases("headroom|cushion|surplus|above|below|over|under|margin|spare|left|marge|excedent|فائض|هامش")
_EVEN = W._phrases("balance|balanced|difference|zero|0|tie|equal|against|less|versus|agree|ecart|egal|equilibre|فرق|توازن|صفر")
_FUNDS = re.compile(r"(?i)\b(?:equity|debt|cash|loan|revolver|overdraft|borrowings?|funding|facility)\b")


def _shape(x: Cell) -> str:
    return _far(x) if x.tree is not None else f"{x.where} {x.f}"


def _small(x: Cell) -> bool:
    """=IF(B8<0.001,1,0): 1 when a difference is next to nothing. What 1 and 0 mean in any other shape only the master check tells."""
    t = x.tree
    return shake._one_zero(x) and t[2][1] == ("n", 1.0) and t[2][0][0] == "o" and t[2][0][1] in ("<", "<=") and t[2][0][3][0] == "n" and abs(t[2][0][3][1]) < 1


def _nil(x: Cell) -> bool:
    """=ROUND(C44-C45,2) that is 0: the two sides agree, and no 0 for "no" as in =IF(C44=C45,1,0)."""
    t = x.tree
    while t is not None and t[0] == "f" and t[1] in ("ROUND", "ABS") and t[2]:
        t = t[2][0]
    return t is not None and x.num and abs(x.v) <= 0.011 and {s > 0 for s, n in terms(t) if any(m[0] == "r" for m in walk(n))} == {True, False}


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


_VALUE = W._phrases("value|price|worth|valeur|prix|cours|قيمة|سعر")
_MOVE = W._phrases("change|difference|variance|upside|downside|gain|loss|dilution|accretion|impact|effect|variation|ecart|perte|فرق|تغير|خسارة|أثر")      # these can be below nought


def _worth(o: dict) -> str:
    return f"{o['label']} ({o['cell']}), {o['value']:,.4g}," if o["label"] != o["cell"] else f"{o['cell']}, {o['value']:,.4g},"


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


def _head(f: dict) -> str:
    """The cell and its name, which may hold a colon itself: "Checks!B2, 'Check: paid equals contract'"."""
    head, _, rest = f["message"].partition(f": {f['said']}")
    return head if rest else f["message"].partition(": ")[0]


def _plain(v) -> str:
    """A value as somebody types it: 40, and not 40.0."""
    return repr(int(v)) if isinstance(v, float) and v.is_integer() and abs(v) < 1e15 else repr(v)


def _repair(f: dict) -> str:
    fix = f.get("fix")
    if not fix:
        return ""
    v = fix.get("formula", fix.get("value"))
    return f"{'write' if 'formula' in fix else 'type'} {v if isinstance(v, str) else _plain(v)} in {fix['cell']}"


def _moves(e: list | None) -> str:
    """'Net 2027 (Summary!B1) goes from -3.75 to 23.47, up by 27.22'. What moves comes first, the answer of the workbook at its head; when the answer
    stays, that is said last."""
    if e is None:
        return ""
    moved = sorted((x for x in e if x["now"] != x["fixed"]), key=lambda x: (not x.get("main"), -abs(x["fixed"] - x["now"]) / (abs(x["now"]) or 1)))
    clear = [x for x in moved if not x.get("blown")]
    moved = clear or moved                                         # a result that another slip still puts far off says nothing of this one
    if not moved:
        return ""
    still = next((x for x in e if x.get("main") and x["now"] == x["fixed"]), None)
    out = [f"{_result(x)} goes from {(t := _two(x))[0]} to {t[1]}, {'up' if x['fixed'] > x['now'] else 'down'} by {_by(x)}" for x in moved[:3]]
    if len(moved) > 3:
        out.append(f"{_n(len(moved) - 3, 'more result')} {'changes' if len(moved) == 4 else 'change'}")
    return "; ".join(out + ([f"{_result(still)} stays at {_shown(still['now'], still)}"] if still else []))


def _result(x: dict) -> str:
    return x["label"] if x["label"] == x["cell"] else f"{x['label']} ({x['cell']})"


def _shown(v: float, x: dict, digits: int = 4) -> str:
    """A figure of a result the way its cell shows it: 0.183 of a percentage is 18.3%."""
    if digits > 4:
        return f"{v * 100:,.{digits}g}%" if x.get("pct") else f"{v:,.{digits}g}"
    return f"{v * 100:,.4g}%" if x.get("pct") and abs(v) < 100 else f"{v * 100:,.0f}%" if x.get("pct") else show(v)


def _two(x: dict) -> tuple:
    """The figure now and with the repair, with as many digits as it takes to tell them apart."""
    for digits in (4, 6, 9, 12):
        two = _shown(x["now"], x, digits), _shown(x["fixed"], x, digits)
        if two[0] != two[1]:
            break
    return two


def _by(x: dict) -> str:
    d = abs(x["fixed"] - x["now"])
    return f"{d * 100:,.4g} {'point' if abs(d * 100 - 1) < 1e-9 else 'points'}" if x.get("pct") else show(d)


def _full(k: int, fs: list, alone: bool = False) -> list:
    f = fs[0]
    more = [c for x in fs for c in x.get("cells") or [x["where"]]][1:]
    kind = f" ({f['kind']})" if f.get("kind") else ""
    out = [f"{k}. {_head(f)}: {f['said']}{kind}."]
    if f["level"] == "fault":
        fixes = [t for t in map(_repair, fs) if t]
        same = f"; the same in {', '.join(c.rpartition('!')[2] for c in more[3:11])}{' and more' if len(more) > 11 else ''}" if len(fixes) > 4 else ""
        out.append(f"   Fix: {'; '.join(fixes[:4])}{same}." if fixes else f"   Fix: {f['should'][:1].lower()}{f['should'][1:]}.")
    if more and not (f["level"] == "fault" and sum(bool(x.get("fix")) for x in fs) > 1):
        out.append(f"   {'All its cells: ' + fs[0]['where'] + ', ' if f['rule'] == 'circle' else 'The same in '}{', '.join(more[:8])}{f' and {len(more) - 8} more' if len(more) > 8 else ''}.")
    out.append(f"   Why: {f['why']}.")
    if f["level"] != "fault":
        return out + ([f"   To settle: {f['should']}"] if f["should"].endswith("?") and f["should"] != "Is that meant?" else [])
    moves = _moves(f["effect"])
    says = moves or ("the main results stay the same today" if f["effect"] is not None else "")
    out.append(f"   Effect{' of this repair alone' if alone and moves else ''}: {'; '.join(t for t in (says, f['effect_why']) if t)}.")
    return out


def _too_large(why: str) -> str:
    return shake.SHORT if shake.SHORT in why else why if _FORMATTED in why else "the workbook holds too many cells"


def words(got: dict) -> str:
    """The report as text: what is wrong first, then what is asked, what was checked, what was not, and last how the file looks."""
    name = got.get("file") or "the workbook"
    if not got.get("opened", True):
        return f"Nothing was checked in {name}: {got['not_checked'][0]['why']}."
    groups = _groups(got["findings"])
    faults, asked = [g for g in groups if g[0]["level"] == "fault"], [g for g in groups if g[0]["level"] != "fault"]
    counts = " and ".join(t for t in (_n(len(faults), "fault") if faults else "", _n(len(asked), "question") if asked else "") if t)
    whole = got.get("tested", True) and not any(x["what"] == "the figures" for x in got["not_checked"])
    part = next((x for x in got["not_checked"] if "too many cells" in x["why"] or _FORMATTED in x["why"] or shake.SHORT in x["why"]), None)
    if part:                                      # said first: what follows holds for the rest alone
        out = [f"Checked in part: {part['what']} in {name} {'were' if ' and ' in part['what'] else 'was'} not tested, because {_too_large(part['why'])}. " + (f"{counts} found in the rest." if counts else "No fault found in the rest.")]
    elif faults:
        out = [f"{name}: {counts} found." + (" The one that leaves the main results furthest off, once the others are repaired, comes first." if len(faults) > 1 else "")]
    elif whole:
        low = next((o for o in got.get("outputs") or [] if isinstance(o["value"], (int, float)) and o["value"] < 0 and W.kind(o["label"]) == "per_share" and W._has(o["label"], _VALUE) and not W._has(o["label"], _MOVE)), None)
        out = [(f"No slip was proved in {name}, but {_worth(low)} is below nought. A share can't be worth less than nothing, so look at what it is worked out from." if low else f"Nothing wrong found in {name} by the comparisons listed below.")
               + (f" {counts} to settle." if asked else "")]
    else:
        out = [f"{name} has no formulas, so there is nothing to work out or to check." if not asked else f"{name} has no formulas, so nothing was worked out. {counts} to settle."] if not got.get("formulas") else [f"No fault found in the parts of {name} that could be checked; what was left out is named below." + (f" {counts} to settle." if asked else "")]
    k = 0
    for title, gs in (("Faults", faults), ("Questions, which may be right as they are", asked)):
        if gs:
            out += ["", title]
            for g in gs:
                k += 1
                out += _full(k, g, gs is faults and len(gs) > 1) if k <= IN_FULL else [f"{k}. {_head(g[0])}: {g[0]['said'][:140]}." + (f" Fix: {_repair(g[0])}." if g[0].get("fix") else "")]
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
    out += ["", "Checked", "- the error values that the file was saved with" if not sheets else f"- {_n(len(sheets), 'sheet')} ({', '.join(sheets[:12])}{' and more' if len(sheets) > 12 else ''}), {_n(got.get('formulas', 0), 'formula')} in {_n(got.get('cells', 0), 'filled cell')}"]
    if hidden:
        out.append(f"- hidden {'sheet' if len(hidden) == 1 else 'sheets'} read too: {', '.join(hidden[:12])}{' and more' if len(hidden) > 12 else ''}")
    done = [t for t, need in COMPARED if any(k in got["checked"] or k in got.get("also", []) for k in need)]
    if done:
        out.append(f"- compared: {'; '.join(done)}")
    left = [f"- {x['what']}: {x['why']}." for x in got["not_checked"]]
    if done:
        left.append(BLIND)
    if left:
        out += ["", "Not checked", *left]
    if got["style"]:
        out += ["", "Looks, a matter of taste and nothing to repair", *[f"- {x}" for x in got["style"][:8]]]
    return "\n".join(out)


__all__ = ["report", "words"]
