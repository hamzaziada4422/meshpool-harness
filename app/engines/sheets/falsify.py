"""Falsifiable checks: every integrity check on the Checks tab must be able to fail.

    rows = falsify(path)          # [{row, label, formula, tampered, fails, why}] for each OK / ERROR check

For each check this tampers with one cell the check reads (a named cell or a cell reference in its difference formula):
the cell's computed value is replaced by a different constant, the workbook is recalculated in LibreOffice, and the
check must then read ERROR. A check with nothing to tamper with (a constant), one that compares a cell with itself, or
one whose every precedent can be tampered with and it still reads OK, ties by construction: it proves nothing and
should be removed. The judgement rows (REVIEW / OK advisories) are not integrity checks and are skipped.
"""
from __future__ import annotations

import re
import tempfile
from pathlib import Path

from openpyxl import load_workbook

_REF = re.compile(r"(?:'([^']+)'|([A-Za-z][\w ]*))!\$?([A-Z]{1,3})\$?(\d+)|\b([A-Za-z_][A-Za-z0-9_.]*)\b(?!\s*\()")
_FUNCS = {"IF", "ABS", "ISNUMBER", "SUMPRODUCT", "MAX", "MIN", "AND", "OR", "TRUE", "FALSE", "NOT", "ISERROR",
          "COUNTIF", "SUM", "EXP", "LN", "INDEX", "ROUND"}
_CELL = re.compile(r"^\$?[A-Z]{1,3}\$?\d+$")


def integrity_rows(ws) -> list:
    """(row, label, formula) of each arithmetic check: column C tests B against the tolerance."""
    out = []
    for r in range(4, ws.max_row + 1):
        b, c = ws.cell(r, 2).value, ws.cell(r, 3).value
        if isinstance(b, str) and b.startswith("=") and isinstance(c, str) and f"ABS(B{r})" in c:
            out.append((r, str(ws.cell(r, 1).value or ""), b))
    return out


def precedents(wb, formula: str, sheet: str = "Checks") -> list:
    """The cells a formula reads directly, as (sheet, coordinate), names resolved; ranges are left out."""
    out = []
    for m in _REF.finditer(formula[1:] if formula.startswith("=") else formula):
        q, s, col, row, name = m.groups()
        if col:
            out.append(((q or s).strip(), f"{col}{row}"))
        elif name and name.upper() not in _FUNCS and not _CELL.match(name) and name in wb.defined_names:
            dn = wb.defined_names[name]
            for title, coord in dn.destinations:
                if ":" not in coord:
                    out.append((title, coord.replace("$", "")))
    seen, uniq = set(), []
    for x in out:
        if x not in seen:
            seen.add(x)
            uniq.append(x)
    return uniq


def by_construction(wb, formula: str) -> str:
    """Why a check cannot fail whatever the workbook holds, or "": no cell read; the same cell on both sides; one
    side defined as nothing but the other."""
    pre = precedents(wb, formula)
    if not pre:
        return "it reads no cell: a constant"
    if len(pre) == 2:
        (s1, c1), (s2, c2) = pre
        f1, f2 = wb[s1][c1].value if s1 in wb.sheetnames else None, wb[s2][c2].value if s2 in wb.sheetnames else None
        for f, (so, co) in ((f1, (s2, c2)), (f2, (s1, c1))):
            if isinstance(f, str) and f.strip("= ").replace("$", "") in (co, f"'{so}'!{co}", f"{so}!{co}"):
                return f"one side is defined as the other ({so}!{co})"
    return ""


def _status(path: str, rows: list) -> dict:
    from engines.sheets import qa
    with tempfile.TemporaryDirectory(prefix="falsify_") as out:
        wb = load_workbook(qa.recalc(path, out), data_only=True)
        ws = wb["Checks"]
        return {r: ws.cell(r, 3).value for r in rows}


def falsify(path: str | Path, tries: int = 2) -> list:
    """Each integrity check with whether tampering with one of its precedents makes it fail (see the module text)."""
    from engines.sheets import qa
    path = str(path)
    wb = load_workbook(path)
    rows = integrity_rows(wb["Checks"])
    with tempfile.TemporaryDirectory(prefix="falsify0_") as out:
        vals = load_workbook(qa.recalc(path, out), data_only=True)
    res = []
    for r, label, f in rows:
        rec = {"row": r, "label": label, "formula": f, "tampered": [], "fails": False, "why": by_construction(wb, f)}
        base = vals["Checks"].cell(r, 3).value
        if base != "OK":
            rec["why"] = rec["why"] or f"it does not read OK on the built workbook ({base})"
            res.append(rec)
            continue
        if rec["why"]:
            res.append(rec)
            continue
        for sh, coord in precedents(wb, f)[:tries]:
            v = vals[sh][coord].value if sh in vals.sheetnames else None
            num = isinstance(v, (int, float)) and not isinstance(v, bool)
            # a small change first; an order check (low <= high) only trips on a large one, up or down
            for new in ((v * 1.1 + 1.0, v * 10 + 100.0, -abs(v) * 10 - 100.0) if num else (1.2345,)):
                w2 = load_workbook(path)
                w2[sh][coord].value = new
                with tempfile.TemporaryDirectory(prefix="falsify1_") as d:
                    p2 = str(Path(d) / "t.xlsx")
                    w2.save(p2)
                    st = _status(p2, [r])[r]
                rec["tampered"].append({"cell": f"{sh}!{coord}", "from": v, "to": new, "status": st})
                if st != "OK":
                    rec["fails"] = True
                    break
            if rec["fails"]:
                break
        if not rec["fails"]:
            rec["why"] = "tampering with what it reads left it OK: it ties by construction"
        res.append(rec)
    return res
