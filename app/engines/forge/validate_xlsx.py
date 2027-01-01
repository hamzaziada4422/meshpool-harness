"""Validate a finished .xlsx against the Excel hard rules X1-X13 (rules.yaml), and measure its anatomy (step 3).

    python -m engines.forge.validate_xlsx model.xlsx [--rules client.yaml] [--recompute recompute.json]
           [--before previous.xlsx] [--no-recalc] [--out report.json] [--text]

The workbook is recalculated headless in LibreOffice first, so every check reads computed values.
Sidecars (written by the engine):
  recompute.json  {"checks": [{"cell": "Outputs!C5", "expected": 1234.5, "label": "2027 revenue"}]}
                  values the engine recomputed independently in code from the same inputs (X7)
Exit code 1 when any error-severity failure remains.
"""
from __future__ import annotations

import copy
import datetime
import json
import os
import re
import sys
import tempfile
import zipfile
from functools import lru_cache
from collections import Counter, defaultdict
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.formula.tokenizer import Token, Tokenizer
from openpyxl.utils.cell import column_index_from_string, get_column_letter, range_boundaries

from .common import evidence_id, load_rules, sha256, summarize
from .common import failure as F
from .ooxml_check import check as ooxml_check
from .plain_budget import adds_days, gives_date, is_check, is_plain_budget, literals, said_in, verdict
from meshpool_harness import xl_cells as XC
from meshpool_harness.core.swallowed import swallowed

RULES = [f"X{i}" for i in range(0, 15)]
CELL_RE = re.compile(r"^\$?([A-Z]{1,3})\$?(\d+)$")
YEAR_RE = re.compile(r"^(fy|cy)?\s*'?(\d{2}|\d{4})\s*([aebfp]|act|actual|est|budget|forecast)?$", re.I)


_NOTES_TAB = re.compile(r"(?i)\bresearch\b|\bnotes?\b|\breadme\b|\bcover\b|\babout\b|\bsources\b")


def _role(name: str, wb, R) -> str:
    for dn in _defined_names(wb):
        if dn[0].lower() == f"_role_{name}".lower():
            return str(dn[1]).strip("\"'").lower()
    if _NOTES_TAB.search(name):         # a research or notes tab documents the inputs; its numbers are evidence quoted
        return "notes"                  # from sources, not inputs ("Assumption research" read as an input tab)
    roles = R["sheet_roles"]
    for role in ("checks", "output", "input", "calc"):
        if re.search(roles[role], name):
            return role
    return "calc"


def _defined_names(wb) -> list[tuple[str, str]]:
    out = []
    try:
        items = wb.defined_names.items()          # openpyxl >= 3.1
    except AttributeError:
        items = [(d.name, d) for d in wb.defined_names.definedName]
    for name, dn in items:
        out.append((name, dn.attr_text))
    for ws in wb.worksheets:
        try:
            for name, dn in ws.defined_names.items():
                out.append((name, dn.attr_text))
        except AttributeError:
            pass
    return out


TABLE_SKIPS = ("X1", "X12")
# "Budget", "Income and expenses", "Bank statement" and "Balance" name a household list as often as a model's tab, so
# alone they decide nothing: a model that has one also has inputs, a forecast or the full name of a statement.
_MODEL_TABS = re.compile(r"(?i)input|assumption|driver|calc|model|forecast|scenario|valuation|dcf|lbo|p&l|"
                         r"pnl|income st|(?:financial|p&l) statement|statements\b|statement of|balance ?sheet|cash ?flow|historical|comps|"
                         r"precedent")


def is_model(sheetnames, roles: dict | None = None) -> bool:
    """A model has model tabs (Inputs, Calc, a forecast, statements) or a checks tab; a list, a table or a simple
    summary (Data, Summary, Price list, Rooms) has none."""
    return any(r == "checks" for r in (roles or {}).values()) or any(_MODEL_TABS.search(str(n)) for n in sheetnames)


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _label(ws, row: int) -> str:
    # openpyxl works out max_column from every cell on each read: asked once per row, a 50k-row data sheet took
    # over ten minutes (Lina's sales export). Read it once per sheet.
    cols = getattr(ws, "_mp_label_cols", None)
    if cols is None:
        cols = min(ws.max_column, 6)
        try:
            ws._mp_label_cols = cols
        except AttributeError:
            pass
    for c in range(1, cols + 1):
        v = ws.cell(row, c).value
        if isinstance(v, str) and v.strip() and not v.startswith("="):
            return v.strip()
    return ""


def _period_header(ws) -> tuple[int | None, list[int], dict]:
    """Header row with >=3 period labels (years like 2024, 2024A, FY25E). Returns (row, period columns, labels)."""
    for r in range(1, min(ws.max_row, 12) + 1):
        cols, labels = [], {}
        for c in range(1, ws.max_column + 1):
            v = ws.cell(r, c).value
            if v is None:
                continue
            s = str(v).strip()
            if isinstance(v, (int, float)) and not isinstance(v, bool) and 1900 <= v <= 2100 and float(v).is_integer():
                cols.append(c)
                labels[c] = s
            elif isinstance(v, str) and YEAR_RE.match(s):
                cols.append(c)
                labels[c] = s
        if len(cols) >= 3:
            return r, cols, labels
    return None, [], {}


@lru_cache(maxsize=4096)
def _items(formula: str) -> tuple:
    """The parts of a formula. Several rules read the same one in a row."""
    return tuple(Tokenizer(formula).items)


# they take a cell for where it stands, not for what it holds, so a formula may name its own cell in them: =SUM(B2:OFFSET(B10,-1,0)) in B10
_PLACES = {"OFFSET(": 1, **dict.fromkeys(("ROW(", "ROWS(", "COLUMN(", "COLUMNS(", "AREAS(", "SHEET(", "ISFORMULA(", "FORMULATEXT(", "_XLFN.SHEET(", "_XLFN.ISFORMULA(", "_XLFN.FORMULATEXT("), 99)}


def _held(toks: list) -> list:
    """The tokens of a formula without the cells that it only takes for their place (_PLACES)."""
    out, inside = [], []
    for t in toks:
        if t.type in (Token.FUNC, Token.PAREN, Token.ARRAY) and t.subtype == Token.OPEN:
            inside.append([_PLACES.get(t.value.upper().rpartition(":")[2], 0), 0])       # B2:OFFSET( is one token
        elif t.subtype == Token.CLOSE and inside:
            inside.pop()
        elif t.type == Token.SEP and inside:
            inside[-1][1] += t.value == ","
        elif t.type == Token.OPERAND and inside and inside[-1][1] < inside[-1][0]:
            continue
        out.append(t)
    return out


def _refs(formula: str, host_sheet: str, names: dict, wb_sheets: set, cap: int = 4000, held: bool = False) -> set[tuple[str, str]]:
    """Cells a formula reads, as (sheet, A1). Defined names are expanded to their destination cells. held: only those whose figure it takes."""
    out = set()
    try:
        toks = _items(formula)
    except Exception:
        return out
    for t in _held(toks) if held else toks:
        if t.type != Token.OPERAND or t.subtype != Token.RANGE:
            continue
        val = t.value
        if val.upper() in names:
            val = names[val.upper()]
            if val is None:
                continue
        sheet, _, rng = val.rpartition("!")
        sheet = sheet.strip("'") if sheet else host_sheet
        rng = rng.replace("$", "")
        if sheet not in wb_sheets:
            continue
        try:
            if ":" in rng:
                c0, r0, c1, r1 = range_boundaries(rng)
                if None in (c0, r0, c1, r1) or (c1 - c0 + 1) * (r1 - r0 + 1) > cap:
                    continue
                for r in range(r0, r1 + 1):
                    for c in range(c0, c1 + 1):
                        out.add((sheet, f"{get_column_letter(c)}{r}"))
            elif CELL_RE.match(rng):
                out.add((sheet, rng))
        except Exception:
            continue
    return out


def _r1c1(formula: str, row: int, col: int) -> str:
    """Relative R1C1 form of a formula: equal strings across a row mean one consistent pattern."""
    try:
        toks = _items(formula)
    except Exception:
        return formula
    out = []
    for t in toks:
        if t.type == Token.OPERAND and t.subtype == Token.RANGE:
            sheet, bang, rng = t.value.rpartition("!")
            parts = []
            for ref in rng.split(":"):
                m = re.match(r"^(\$?)([A-Z]{1,3})?(\$?)(\d+)?$", ref.upper())
                if not m or not (m.group(2) and m.group(4) or ":" in rng and (m.group(2) or m.group(4))):
                    parts.append(ref)
                    continue
                cabs, cl, rabs, rw = m.groups()        # C:C and 2:2 (whole columns / rows) are relative too
                rr = "" if rw is None else f"R{rw}" if rabs else f"R[{int(rw) - row}]"
                if cl is None:
                    cc = ""
                else:
                    c = column_index_from_string(cl)
                    cc = f"C{c}" if cabs else f"C[{c - col}]"
                parts.append(rr + cc)
            out.append(sheet + bang + ":".join(parts))
        else:
            out.append(t.value)
    return "".join(out)


def _by_name(formula: str, row: int, col: int, names: dict) -> list:
    """The pattern of a formula piece by piece, each a pair: (as written, where the named cell lies from here). h_revenue_2027 / h_revenue_2026 in one
    column and h_revenue_2028 / h_revenue_2027 in the next are one formula, and so is a tax rate that has the same name in both."""
    try:
        toks = _items(formula)
    except Exception:
        return [(formula, None)]
    out = []
    for t in toks:
        at = names.get(t.value.lower()) if t.type == Token.OPERAND and t.subtype == Token.RANGE else None
        out.append((_r1c1("=" + t.value, row, col), (at[0], at[1] - row, at[2] - col) if at else None))
    return out


def _named_cells(defined: list) -> dict:
    """{name in small letters: (sheet, row, column)} of the names that stand for one cell. A name two sheets use for themselves is left out."""
    out: dict = {}
    for name, text in defined:
        m = re.fullmatch(r"('(?:[^']|'')+'|[^'!:,()]+)!\$?([A-Z]{1,3})\$?(\d+)", str(text or ""))
        at = (m[1].strip("'").lower(), int(m[3]), column_index_from_string(m[2])) if m else None
        out[name.lower()] = at if out.get(name.lower(), at) == at else None
    return out


def _alike(row: int, cells: dict, names: dict) -> list:
    """The columns of a row in groups of one formula, the largest group first. `cells`: {column: formula}."""
    groups: list = []
    for c, f in cells.items():
        mine = _by_name(f, row, c, names)
        for g in groups:
            if len(g[0]) == len(mine) and all(a[0] == b[0] or a[1] is not None and a[1] == b[1] for a, b in zip(g[0], mine)):
                g[1].append(c)
                break
        else:
            groups.append((mine, [c]))
    return sorted((g[1] for g in groups), key=len, reverse=True)


def _tarjan(graph: dict) -> list[list]:
    index, low, on, stack, sccs, counter = {}, {}, set(), [], [], [0]
    for root in list(graph):
        if root in index:
            continue
        work = [(root, iter(graph.get(root, ())))]
        index[root] = low[root] = counter[0]
        counter[0] += 1
        stack.append(root)
        on.add(root)
        while work:
            v, it = work[-1]
            for w in it:
                if w not in index:
                    index[w] = low[w] = counter[0]
                    counter[0] += 1
                    stack.append(w)
                    on.add(w)
                    work.append((w, iter(graph.get(w, ()))))
                    break
                elif w in on:
                    low[v] = min(low[v], index[w])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[v])
                if low[v] == index[v]:
                    comp = []
                    while True:
                        w = stack.pop()
                        on.discard(w)
                        comp.append(w)
                        if w == v:
                            break
                    if len(comp) > 1 or v in graph.get(v, ()):
                        sccs.append(comp)
    return sccs


def _color(cell) -> str | None:
    try:
        c = cell.font.color
        if c is None:
            return None
        if c.type == "rgb":
            return str(c.rgb).upper()[-6:]
        if c.type == "theme":
            return f"theme:{c.theme}"
    except Exception as _swx:
        swallowed(_swx, "forge.validate_xlsx._color")
    return None


def _blue(col: str | None) -> bool:
    """A clear blue marks an input as well as 0000FF does: a workbook in the person's colours has its own shade."""
    try:
        r, g, b = (int(str(col)[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return False
    return b >= 0xA0 and b - max(r, g) >= 0x40


def _why(e: BaseException) -> str:
    """Why LibreOffice did not recalculate, in a few plain words (the error's own text, cut short)."""
    try:
        from meshpool_harness.office_runtime import is_unavailable, unavailable_reason
        if is_unavailable(e):
            return unavailable_reason() or "LibreOffice is not available"
    except Exception:  # noqa: BLE001, S110 - best-effort, safe to skip
        pass
    t = " ".join(str(e).split())
    return (t[:160] + "...") if len(t) > 160 else (t or type(e).__name__)


def unchecked_list(failures: list) -> list:
    """[(what, why)] of the checks that could not run, each once."""
    out = []
    for f in failures or []:
        u = f.get("unchecked") if f.get("status") == "not_run" else None
        if isinstance(u, dict) and (u.get("what"), u.get("why")) not in out:
            out.append((u.get("what"), u.get("why")))
    return out


def recalc(path: str, out_dir: str, timeout: int = 240) -> str:
    """The recalculated copy, through qa.recalc: one cache key and one recalc-on-load profile for every caller (the
    finish gate, the review digest and this check used to recalculate the same unchanged file under two keys), and one
    deadline for all its attempts."""
    from engines.sheets import qa
    return qa.recalc(path, out_dir, timeout=timeout)


def diff(before: str, after: str) -> list[dict]:
    """Cells whose value or formula changed between two workbooks (X11 before/after report)."""
    a, b = load_workbook(before), load_workbook(after)
    out = []
    for ws in b.worksheets:
        old = a[ws.title] if ws.title in a.sheetnames else None
        for row in ws.iter_rows():
            for c in row:
                ov = old[c.coordinate].value if old is not None else None
                if ov != c.value:
                    out.append({"sheet": ws.title, "cell": c.coordinate, "before": ov, "after": c.value,
                                "overwrote": ov not in (None, "")})
    for name in a.sheetnames:
        if name not in b.sheetnames:
            out.append({"sheet": name, "cell": None, "before": "sheet", "after": None, "overwrote": True})
    return out


def _opens_cleanly(path, failures):
    """X0: the file opens in Office without a repair prompt (schema + cross-part checks, ooxml_check.py)."""
    try:
        r = ooxml_check(path)
    except Exception as e:  # a file we cannot even unzip
        failures.append(F("X0", "package", f"Not a readable Office package: {e}", fix_scope="renderer"))
        return
    for pr in r["problems"][:20]:
        failures.append(F("X0", pr["check"], f"{pr['part']}: {pr['detail']}. Office would offer to repair "
                          "this file.", fix_scope="renderer"))
    if r["schema_validation"] == "not_run":
        failures.append(F("X0", "schema", "The file's format rules were not checked; the check that it opens and "
                          "reads correctly did run.", status="not_run",
                          severity="info", fix_scope="renderer"))


def _formula_at(wb, loc):
    try:
        return wb[loc[0]][loc[1]].value
    except (KeyError, ValueError, TypeError):
        return None


def _master_cells(wb, loc, depth: int = 0) -> set:
    """The (sheet, cell) pairs the master flag's own formula reads (=AND(B5:B12), =AND(Checks!B2:B3)), or an empty
    set when its formula names none (a typed value, a name): the caller then takes every flag but the judgement ones."""
    from openpyxl.utils import range_boundaries, get_column_letter
    sh, coord = loc
    try:
        f = wb[sh][coord].value
    except (KeyError, ValueError):
        return set()
    if not (isinstance(f, str) and f.startswith("=")):
        return set()
    out = set()
    pat = (r"(?<![\w$.'])(?:'((?:[^']|'')+)'!|([A-Za-z_][\w.]*)!)?"
           r"(\$?[A-Z]{1,3}\$?\d+(?::\$?[A-Z]{1,3}\$?\d+)?)(?![\w(!])")
    for q, bare, ref in re.findall(pat, f):
        tab = (q.replace("''", "'") if q else bare) or sh
        try:
            c1, r1, c2, r2 = range_boundaries(ref.replace("$", ""))
        except ValueError:
            continue
        if (c2 - c1 + 1) * (r2 - r1 + 1) > 2000:
            continue
        out |= {(tab, f"{get_column_letter(c)}{r}") for c in range(c1, c2 + 1) for r in range(r1, r2 + 1)}
    out.discard((sh, coord))
    if len(out) == 1 and depth < 3:                 # =Checks!B14: a master that mirrors another one reads what it reads
        nxt = _master_cells(wb, next(iter(out)), depth + 1)
        if nxt:
            return nxt
    return out


def _bare(col, value) -> list:
    """The cells of a column whose figure a reader sees unrounded: five decimals or more, or amounts of a hundred and up with one decimal
    here and two there. Only from three on, so a single figure somebody typed is left alone."""
    got = [(c.coordinate, x) for c in col if c.number_format == "General" and type(x := value(c)) in (int, float)]
    long_ = [at for at, x in got if abs(x - round(x, 4)) > 1e-9 * max(1, abs(x))]
    cents = [at for at, x in got if abs(x) >= 100 and x != int(x) and at not in long_]
    uneven = len({round(x, 1) == round(x, 2) for at, x in got if at in cents}) > 1
    return [at for at, _ in got if at in long_ or at in cents] if len(long_) > 2 or uneven and len(cents) > 2 else []


def validate(path: str, rules: dict | None = None, recompute: dict | None = None, before: str | None = None,
             do_recalc: bool | None = None) -> dict:
    """What the workbook rules say of a file. At the end of a turn the check of the file and the receipt both ask it of the same bytes: the turn's clock
    (end_time.Clock.found) keeps the answer, and the second time only the record of the checks is made (1 Jan 2027: 4 s of 20,000 formulas, 17 of 77,600).
    An answer in which something could not be checked is not kept, so that it is tried again."""
    from meshpool_harness.end_time import NOW
    rules, clock = rules or load_rules(), NOW.get()
    key = None if clock is None or before else ("xlsx", sha256(path), Path(path).name, json.dumps([rules, recompute, do_recalc], sort_keys=True, default=str))
    got = clock.found.get(key) if key else None
    if got is None:
        got = _validate(path, rules, recompute, before, do_recalc)
        if key and got[0]["sha256"] == key[1] and not any(f.get("unchecked") for f in got[0]["failures"]):
            clock.found[key] = copy.deepcopy(got)           # the caller takes findings out of its own
    else:
        got = copy.deepcopy(got)
    res, sums = got
    res["file"] = str(path)
    if sums is not None:
        _record(path, res, *sums)
    return res


def _record(path, res: dict, has_total: bool, has_formula: bool) -> None:
    """The visible-checks recorder: the rules that ran (no-op when idle), and what the closing line may say it checked ("totals" needs one)."""
    try:
        from meshpool_harness import checks

        from .findings import proven
        told, names_ = proven(res["failures"], res["rules"])
        checks.fact("at", True, os.path.abspath(str(path)))      # a working file that is gone at the end is told of by nobody (checks.gone)
        checks.rules_ran("workbook_rules", "workbook rules", told, subject=os.path.basename(str(path)), names=names_,
                         unchecked=unchecked_list(res["failures"]))
        checks.fact("workbook_totals", has_total, os.path.basename(str(path)))
        checks.fact("workbook_formulas", has_formula, os.path.basename(str(path)))
    except Exception:  # noqa: BLE001, S110 - the recorder never changes a validation
        pass


def _validate(path: str, rules: dict, recompute: dict | None, before: str | None, do_recalc: bool | None) -> tuple:
    """(what validate() gives, (the workbook has totals, it has formulas), or None for a file that can't be opened)."""
    R = rules["xlsx"]
    file_sha = sha256(path)
    failures: list[dict] = []
    _opens_cleanly(path, failures)
    try:
        wb = load_workbook(path, data_only=False)
    except Exception as e:                              # a corrupt file is an X0 failure, not a crash
        if not any(f["rule"] == "X0" and f["status"] == "fail" for f in failures):
            failures.append(F("X0", "unreadable", f"The workbook cannot be opened: {type(e).__name__}: {e}",
                              fix_scope="renderer"))
        return {"file": str(path), "sha256": file_sha, "failures": failures, "stats": {}, "evidence": {},
                "rules": {r: "not_run" if st == "pass" else st for r, st in summarize(failures, RULES).items()}}, None
    for ws in wb.worksheets:                             # a formula written out as text (a list of changes) calculates nothing
        for row in ws.iter_rows():
            for c in row:
                if c.data_type == "s" and str(c.value).startswith("="):
                    c.value = "\u200b" + c.value
    sheets = set(wb.sheetnames)
    names_raw = _defined_names(wb)
    named = _named_cells(names_raw)
    names = {}
    for n, dest in names_raw:
        names[n.upper()] = dest if dest and "#REF!" not in str(dest) else None

    # ---------------- recalc
    vals = None
    if do_recalc is None:
        do_recalc = R["recalc"]["enabled"]
    recalc_failed = ""
    if do_recalc:
        try:
            with tempfile.TemporaryDirectory(prefix="recalc_") as tmp:      # read whole: the scratch copy goes at once
                vals = load_workbook(recalc(path, tmp, R["recalc"]["timeout_s"]), data_only=True)
        except Exception as e:
            recalc_failed = _why(e)
            failures.append(F("X5", "recalc", "Not checked: LibreOffice could not recalculate the workbook "
                              f"({recalc_failed}).", fix_scope="renderer", status="not_run"))
    have_values = vals is not None
    if vals is None:
        vals = load_workbook(path, data_only=True)
        failures.append(F("X5", "recalc", "Values are cached values from the file, not a fresh recalculation.",
                          fix_scope="renderer", status="not_run", severity="info"))
        # a workbook written by code (openpyxl) has no cached results: value checks cannot run on it
        fcells = [(ws.title, c.coordinate) for ws in wb.worksheets for row in ws.iter_rows() for c in row
                  if isinstance(c.value, str) and c.value.startswith("=")]
        have_values = not fcells or any(vals[sh][co].value is not None for sh, co in fcells)
    if recalc_failed:                       # meant to run and could not: said as not checked, never a pass
        f = next(x for x in failures if x["rule"] == "X5" and x["status"] == "not_run" and x["severity"] == "error")
        f["unchecked"] = {"what": "the formula results" if not have_values else
                          "a fresh recalculation of the formulas (the values saved in the file were checked)",
                          "why": f"LibreOffice could not recalculate the workbook: {recalc_failed}"}

    def no_values(rule, what):
        failures.append(F(rule, "values_unavailable", f"{what} not checked: the formulas have no values (no "
                          "recalculation and no cached results in the file).", status="not_run", severity="info",
                          fix_scope="renderer"))

    def v(sheet, coord):
        try:
            return vals[sheet][coord].value
        except Exception:
            return None

    def dated(sheet, coord, deep=6) -> bool:
        """The cell is a date: by its format or value, as what a date function gives, or as a dated cell plus or less some days."""
        x = wb[sheet][coord] if sheet in sheets else None
        if x is None or x.value is None or x.is_date or isinstance(v(sheet, coord), datetime.date):
            return x is not None and x.value is not None
        if not (isinstance(x.value, str) and x.value.startswith("=") and deep):
            return False
        return gives_date(x.value) or adds_days(x.value) and all(dated(*d, deep - 1) for d in _refs(x.value, sheet, names, sheets))

    roles = {ws.title: _role(ws.title, wb, R) for ws in wb.worksheets}
    plain_budget = is_plain_budget(wb)
    allowed_lit = {float(x) for x in R["literals"]["allowed"]}
    from engines.sheets.graph import assumed
    belongs = assumed(wb)                       # typed figures that formulas read as assumptions or data, on whatever sheet they stand
    in_colors = {str(c).upper()[-6:] for c in R["formatting"]["input_font_colors"] if c}
    link_colors = {str(c).upper()[-6:] for c in R["formatting"]["link_font_colors"] if c}
    graph: dict = defaultdict(set)
    sheet_stats = {}
    errors_found = []

    for ws in wb.worksheets:
        role = roles[ws.title]
        hdr_row, pcols, plabels = _period_header(ws)
        st = Counter()
        const_cells, literal_cells, inconsistent, style_issues, ext_cells = [], [], [], [], []
        unsourced_rest: list = []
        row_patterns: dict[int, dict[int, str]] = defaultdict(dict)
        row_formats: dict[int, Counter] = defaultdict(Counter)
        hist_cols = [c for c, lab in plabels.items() if re.search(R["historicals"]["header_regex"], lab)]
        src_col = next((c for c in range(1, ws.max_column + 1)
                        if isinstance(ws.cell(hdr_row or 1, c).value, str)
                        and re.search(R["historicals"]["source_column_regex"], ws.cell(hdr_row or 1, c).value)), None)
        merged = list(ws.merged_cells.ranges)
        for row in ws.iter_rows():
            for c in row:
                val = c.value
                if val is None:
                    continue
                is_formula = isinstance(val, str) and val.startswith("=")
                if is_formula:
                    st["formulas"] += 1
                    deps = _refs(val, ws.title, names, sheets)
                    graph[(ws.title, c.coordinate)].update(_refs(val, ws.title, names, sheets, held=True) if "(" in val else deps)
                    if any(d[0] != ws.title for d in deps):
                        st["cross_sheet_formulas"] += 1
                    if "[" in val and re.search(r"\[[^\]]+\.(xls|xlsx|xlsm)\]|\[\d+\]", val):
                        st["external_refs"] += 1
                        ext_cells.append(c.coordinate)
                    bad = [x for x in literals(val, tolerance=True, check=role == "checks" or is_check(val), dated=dated(ws.title, c.coordinate)) if x not in allowed_lit
                           and not said_in(x, f"{_label(ws, c.row)} {ws.cell(hdr_row or 1, c.column).value}")]
                    if bad:
                        literal_cells.append((c.coordinate, val, bad))
                    if c.column in pcols and c.row != hdr_row:
                        row_patterns[c.row][c.column] = _r1c1(val, c.row, c.column)
                    col = _color(c)
                    cross = any(d[0] != ws.title for d in deps)
                    if cross and col not in link_colors and R["formatting"]["link_font_colors"]:
                        style_issues.append((c.coordinate, "link_color"))
                    elif not cross and col in in_colors:
                        style_issues.append((c.coordinate, "formula_styled_as_input"))
                    if c.column in pcols:
                        row_formats[c.row][c.number_format] += 1
                elif _is_num(val):
                    st["constants"] += 1
                    if c.row == hdr_row and c.column in pcols:
                        continue
                    if c.column in pcols:
                        row_formats[c.row][c.number_format] += 1
                    col = _color(c)
                    styled_input = col in in_colors or _blue(col)
                    year = isinstance(val, int) and 1950 <= val <= 2100 and all(ws.cell(q, c.column).value is None for q in range(1, c.row)) and ws.cell(c.row + 1, c.column).value is not None
                    if role in ("calc", "output", "checks") and not styled_input and not year and (ws.title, c.row, c.column) not in belongs:      # `year`: the heading of its column
                        const_cells.append(c.coordinate)
                    if role == "input" and not styled_input:
                        style_issues.append((c.coordinate, "input_not_styled"))
                    if c.column in hist_cols and not c.comment and not (src_col and ws.cell(c.row, src_col).value):
                        st["hist_unsourced"] += 1
                        if st["hist_unsourced"] <= 20:
                            failures.append(F("X4", "historical_unsourced", f"{ws.title}!{c.coordinate}: historical "
                                              "figure has no source reference. Add a cell comment or a Source column.",
                                              sheet=ws.title, cell=c.coordinate))
                        else:
                            unsourced_rest.append(c.coordinate)
                rv = v(ws.title, c.coordinate)
                if XC.is_error(rv):
                    errors_found.append((ws.title, c.coordinate, rv))
                sentence = is_formula and re.match(r'="[^"]{2,}', str(val)) and '"&' in str(val)    # words with a figure in
                if (_is_num(val) or is_formula) and not sentence and any(c.coordinate in mr for mr in merged):    # them: no data
                    style_issues.append((c.coordinate, "merged_data_cell"))

        if unsourced_rest:
            failures.append(F("X4", "historical_unsourced", f"{ws.title}: {len(unsourced_rest)} more historical "
                              f"figures have no source reference: {XC.cell_list(unsourced_rest, 12)}.", sheet=ws.title,
                              cell=unsourced_rest[0], measured=st["hist_unsourced"]))
            failures[-1]["cells"] = unsourced_rest

        # X1 / X9 constants
        numeric = st["formulas"] + st["constants"]
        sheet_stats[ws.title] = {"role": role, "formulas": st["formulas"], "constants": st["constants"],
                                 "formula_share": round(st["formulas"] / numeric, 3) if numeric else None,
                                 "cross_sheet_formulas": st["cross_sheet_formulas"], "period_columns": len(pcols),
                                 "hardcoded_on_calc": len(const_cells), "formula_literals": len(literal_cells),
                                 "merged_ranges": len(merged), "frozen": ws.freeze_panes}
        # a tab that no name calls a calculation and that is mostly typed figures (a trial balance, a budget) is the
        # data itself: "replace each with a formula" had nothing to link to
        if role == "calc" and not re.search(R["sheet_roles"]["calc"], ws.title) and st["constants"] >= 2 * st["formulas"]:
            const_cells = []
        if const_cells:
            rule = "X9" if role == "output" else "X1"
            failures.append(F(rule, "hardcoded_value", f"{ws.title}: {len(const_cells)} typed-in numbers on a{'n' if role == 'output' else ''} {role} "
                              f"sheet ({XC.cell_list(const_cells, 16)}). Replace each with a formula that links to an "
                              "input cell.", sheet=ws.title, cell=const_cells[0], measured=len(const_cells), limit=0))
            failures[-1]["cells"] = list(const_cells)
        copies: dict = {}                       # a formula and its copies are one finding
        for coord, f_, bad in literal_cells:
            copies.setdefault((_r1c1(f_, ws[coord].row, ws[coord].column), *bad), []).append((coord, f_, bad))
        copies = list(copies.values())
        for same in copies[:15]:
            coord, f_, bad = same[0]
            failures.append(F("X2", "formula_literal", f"{ws.title}!{coord}: formula {f_[:60]} contains the number(s) "
                              f"{', '.join(f'{b:g}' for b in bad)}. Move each to a labelled input cell and reference it."
                              + (f" Copied to {XC.cell_list([c for c, _, _ in same[1:]], 12)}." if len(same) > 1 else ""),
                              sheet=ws.title, cell=coord, measured=len(same)))
            failures[-1]["cells"] = [c for c, _, _ in same]
        if len(copies) > 15:
            rest = [c for same in copies[15:] for c, _f, _b in same]
            failures.append(F("X2", "formula_literal", f"{ws.title}: {len(rest)} more formulas contain hardcoded "
                              f"numbers: {XC.cell_list(rest, 16)}.", sheet=ws.title, cell=rest[0],
                              measured=len(literal_cells)))
            failures[-1]["cells"] = rest

        # X8 consistency across periods
        C = R["consistency"]
        for r, pats in row_patterns.items():
            cols = sorted(pats)
            if len(cols) < C["min_run"]:
                continue
            body = cols[1:] if C["allow_first_period_exception"] else cols
            hist = [c for c in body if c in hist_cols]
            fc = [c for c in body if c not in hist]
            common = Counter(pats[c] for c in fc).most_common(1)
            if not common:
                continue
            odd = [c for c in fc if pats[c] != common[0][0]]
            if odd and named and all(isinstance(ws.cell(r, c).value, str) for c in fc):      # names with the year in them differ in every column
                odd = sorted(c for g in _alike(r, {c: ws.cell(r, c).value for c in fc}, named)[1:] for c in g)
            if odd:
                odd_cells = [f"{get_column_letter(c)}{r}" for c in odd]
                cells = ", ".join(odd_cells)
                inconsistent.append(cells)
                failures.append(F("X8", "inconsistent_formula", f"{ws.title} row {r} ({_label(ws, r) or 'unlabelled'}): "
                                  f"{cells} break the row's formula pattern. Use one formula across all forecast periods.",
                                  sheet=ws.title, cell=odd_cells[0], measured=len(odd)))
                failures[-1]["cells"] = odd_cells

        # X10 formatting
        Fm = R["formatting"]
        if Fm["require_frozen_panes"] and role in ("calc", "output", "input") and numeric > 20 and not ws.freeze_panes:
            failures.append(F("X10", "no_frozen_panes", f"{ws.title}: header panes are not frozen.", sheet=ws.title,
                              fix_scope="renderer"))
        for r, fm in row_formats.items():
            if len(fm) > 1:
                failures.append(F("X10", "mixed_number_formats", f"{ws.title} row {r} ({_label(ws, r)}): {len(fm)} number "
                                  f"formats in one row ({', '.join(list(fm)[:3])}).", sheet=ws.title, cell=f"A{r}",
                                  fix_scope="renderer"))
            fmt = fm.most_common(1)[0][0]
            if Fm["require_paren_negatives"] and role in ("calc", "output") and fmt not in ("General", "@") \
                    and "%" not in fmt and not re.search(r";\s*[^;]*\(", fmt) \
                    and not (re.search(r"(?i)\b(?:d{1,4}|m{1,5}|y{2,4})\b", fmt) and not re.search(r"[0#]", fmt)):
                # a date row ('d mmm yyyy') has no negatives to show (0.0.36 e2e: the kit's fiscal year ends)
                failures.append(F("X10", "negatives_format", f"{ws.title} row {r}: number format '{fmt}' does not show "
                                  "negatives in parentheses.", sheet=ws.title, cell=f"A{r}", fix_scope="renderer",
                                  severity="warning"))
            lab = _label(ws, r)
            if lab and not re.search(Fm["unit_regex"], lab) and "%" not in fmt and "$" not in fmt:
                failures.append(F("X10", "no_unit", f"{ws.title} row {r}: label '{lab[:40]}' has no unit. Add the unit, "
                                  "e.g. 'Revenue ($K)'.", sheet=ws.title, cell=f"A{r}", severity="warning"))
        kinds = Counter(k for _, k in style_issues)
        for k, cnt in kinds.items():
            first = next(c for c, kk in style_issues if kk == k)
            msg = {"link_color": "cross-sheet links are not in the link colour",
                   "formula_styled_as_input": "formulas are styled as inputs",
                   "input_not_styled": "input constants are not styled as inputs",
                   "merged_data_cell": "merged cells sit in the data area"}[k]
            these = [c for c, kk in style_issues if kk == k]
            failures.append(F("X10", k, f"{ws.title}: {cnt} cells where {msg}: {XC.cell_list(these, 12)}.",
                              sheet=ws.title, cell=first, measured=cnt, fix_scope="renderer",
                              severity="error" if k in ("merged_data_cell", "input_not_styled") else "warning"))
            failures[-1]["cells"] = these
        raw = [] if ws.sheet_state != "visible" else [c for col in ws.iter_cols() for c in _bare(col, lambda c: v(ws.title, c.coordinate))]
        if raw:
            failures.append(F("X10", "bare_figures", f"{ws.title}: {len(raw)} figures have no number format and show as they were worked out, such as "
                              f"{v(ws.title, raw[0])} in {raw[0]}. Give each the format that fits what it is: an amount, a ratio, a percentage.",
                              sheet=ws.title, cell=raw[0], measured=len(raw), severity="warning"))
            failures[-1]["cells"] = raw

        # X3 plugs, X4 tie-outs
        for r in range(1, ws.max_row + 1):
            lab = _label(ws, r)
            if not lab:
                continue
            if re.search(R["balance"]["plug_label_regex"], lab):
                failures.append(F("X3", "plug_line", f"{ws.title} row {r}: '{lab}' is a balancing plug. Balance the sheet "
                                  "through linked flows instead.", sheet=ws.title, cell=f"A{r}"))
            if re.search(R["historicals"]["tieout_label_regex"], lab) and have_values:
                for c in pcols:
                    if "-" not in str(ws.cell(r, c).value or ""):      # the figure to tie to, not the difference
                        continue
                    x = v(ws.title, f"{get_column_letter(c)}{r}")
                    if _is_num(x) and abs(x) > R["historicals"]["tolerance"]:
                        failures.append(F("X4", "tieout_nonzero", f"{ws.title}!{get_column_letter(c)}{r}: tie-out "
                                          f"'{lab}' is {x:,.4g}, not 0. Fix the historical inputs to match the filing.",
                                          sheet=ws.title, cell=f"{get_column_letter(c)}{r}", measured=x, limit=0))
        if not have_values and any(re.search(R["historicals"]["tieout_label_regex"], _label(ws, r) or "")
                                   for r in range(1, ws.max_row + 1)):
            no_values("X4", f"{ws.title}: tie-outs")
        if st["external_refs"]:
            failures.append(F("X13", "external_ref", f"{ws.title}: {st['external_refs']} formulas point at other "
                              f"workbooks: {XC.cell_list(ext_cells, 12)}.", sheet=ws.title, cell=ext_cells[0]))
            failures[-1]["cells"] = ext_cells

    # X3 balance sheet balances
    B = R["balance"]
    bs_found = False
    for ws in wb.worksheets:
        _, pcols, _ = _period_header(ws)
        rows = {}
        for r in range(1, ws.max_row + 1):
            lab = _label(ws, r)
            for key in ("assets", "liabilities", "equity", "liab_equity"):
                if lab and re.search(B[f"{key}_regex"], lab):
                    rows[key] = r
        if "assets" in rows and ("liab_equity" in rows or {"liabilities", "equity"} <= rows.keys()):
            bs_found = True
            if not have_values:
                no_values("X3", f"{ws.title}: the balance sheet check")
                continue
            for c in pcols:
                L = get_column_letter(c)
                a = v(ws.title, f"{L}{rows['assets']}")
                le = v(ws.title, f"{L}{rows['liab_equity']}") if "liab_equity" in rows else (
                    (v(ws.title, f"{L}{rows['liabilities']}") or 0) + (v(ws.title, f"{L}{rows['equity']}") or 0)
                    if _is_num(v(ws.title, f"{L}{rows['liabilities']}")) and _is_num(v(ws.title, f"{L}{rows['equity']}")) else None)
                if _is_num(a) and _is_num(le) and abs(a - le) > B["tolerance"]:
                    failures.append(F("X3", "bs_imbalance", f"{ws.title}!{L}: assets minus liabilities minus equity is "
                                      f"{a - le:,.4g}, not 0.", sheet=ws.title, cell=f"{L}{rows['assets']}",
                                      measured=a - le, limit=0))

    # X5 errors and names: every error cell, grouped by sheet and error (Edita run: the agent found them one table at
    # a time, because the report listed 25 cells and "N more")
    by_err: dict = {}
    meant = XC.meant_na({(s, a): graph.get((s, a), ()) for s, a, _ in errors_found}, {(s, a) for s, a, _ in errors_found if wb[s][a].value == "#N/A"})
    for sh, coord, e in errors_found:
        if (sh, coord) in meant:
            continue
        by_err.setdefault((sh, e), []).append(coord)
    for (sh, e), cs in by_err.items():
        failures.append(F("X5", "error_value", f"{XC.quote_sheet(sh)}!{XC.cell_list(cs, 16)}: {len(cs)} cell(s) "
                          f"evaluate to {e}. Fix the formula's references or argument order; a cell that reads an "
                          "error shows it too, so fix the first cause.", sheet=sh, cell=cs[0], measured=len(cs)))
        failures[-1]["cells"] = cs
    # X5 formulas that cannot be right whatever the inputs: an "=" pasted inside another formula, brackets or quotes
    # that do not close, a sheet that does not exist (Edita run: one stray "=" broke four tables, found one by one)
    try:
        for g in XC.lint_groups(XC.lint_workbook(wb, cap=5000)):
            sh = XC.quote_sheet(g["sheet"])
            ex = "; ".join(f"{sh}!{c}: {d}: {x}" for c, d, x in g["examples"])
            failures.append(F("X5", f"formula_{g['kind']}", f"{sh}!{XC.cell_list(g['cells'], 16)} ({len(g['cells'])} "
                              f"formula{'s' if len(g['cells']) > 1 else ''}): {XC.KIND_WORDS.get(g['kind'], g['kind'])}. {ex}. Fix it where the formula "
                              "is written; the cells listed together share the cause.", sheet=g["sheet"],
                              cell=g["cells"][0], measured=len(g["cells"])))
            failures[-1]["cells"] = g["cells"]
    except Exception as _swx:  # noqa: BLE001 - the lint never stops the other workbook rules
        swallowed(_swx, "forge.validate_xlsx.lint")
    for n, dest in names_raw:
        # every sheet the destination names ('Q''s'!A1, Model!A1:B2, OFFSET(Model!A1,...), multi-area lists)
        refd = {(q.replace("''", "'") if q else p_) for q, p_ in
                re.findall(r"(?:'((?:[^']|'')+)'|(?<![\w.'])([A-Za-z_][\w.]*))!", str(dest or ""))}
        if dest is None or "#REF!" in str(dest) or refd - sheets:
            failures.append(F("X5", "bad_name", f"Defined name {n} does not resolve ({dest}).", cell=n))
    referenced = set()
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("="):
                    try:
                        for t in _items(c.value):
                            if t.type == Token.OPERAND and t.subtype == Token.RANGE and re.match(r"^[A-Za-z_][\w.]*$", t.value) \
                                    and not CELL_RE.match(t.value.upper()) and t.value.upper() not in names \
                                    and t.value.upper() not in ("TRUE", "FALSE"):
                                referenced.add((ws.title, c.coordinate, t.value))
                    except Exception as _swx:
                        swallowed(_swx, "forge.validate_xlsx.validate")
    for sh, coord, nm in sorted(referenced)[:20]:
        failures.append(F("X5", "undefined_name", f"{sh}!{coord}: formula uses name '{nm}', which is not defined.",
                          sheet=sh, cell=coord))
    rest_by: dict = {}
    for sh, coord, nm in sorted(referenced)[20:]:
        rest_by.setdefault(sh, []).append(coord)
    for sh, cs in rest_by.items():
        failures.append(F("X5", "undefined_name", f"{XC.quote_sheet(sh)}!{XC.cell_list(cs, 12)}: {len(cs)} more "
                          "formulas use names that are not defined.", sheet=sh, cell=cs[0], measured=len(cs)))
        failures[-1]["cells"] = cs

    # X6 circularity
    sccs = _tarjan(graph)
    iterate = bool(getattr(wb.calculation, "iterate", False))
    if do_recalc and not recalc_failed and not iterate:
        # LibreOffice shows Err:522 in a circle. Figures in all its cells, and an =IF(switch=1,...) among them: the switch keeps it open today. Without a
        # function that chooses, the figures are what IFERROR puts over the circle.
        broken = {(s, c) for s, c, _ in errors_found}
        sccs = [comp for comp in sccs if broken & {tuple(k) for k in comp}
                or not any(re.search(r"(?i)(?<![\w.])(?:IFS?|CHOOSE|SWITCH)\(", str(getattr(wb[s][c].value, "text", wb[s][c].value))) for s, c in comp)]
    breaker = any(re.search(R["circularity"]["breaker_name_regex"], n) for n, _ in names_raw)
    for k, comp in enumerate(sccs):
        if k >= 10:                                   # every cycle counted and named, the rest on one line
            rest = [f"{s}!{c}" for cm in sccs[10:] for s, c in sorted(cm)]
            failures.append(F("X6", "circular_reference" if not (iterate and breaker) else "justified_cycle",
                              f"{len(sccs) - 10} more circular references, through {len(rest)} cells: "
                              f"{', '.join(rest[:12])}{' ...' if len(rest) > 12 else ''}.", cell=rest[0],
                              severity="warning" if iterate and breaker else "error"))
            failures[-1]["cells"] = rest
            break
        allc = [f"{s}!{c}" for s, c in sorted(comp)]
        cells = ", ".join(allc[:6]) + (f" and {len(allc) - 6} more cells" if len(allc) > 6 else "")
        if iterate and breaker:
            failures.append(F("X6", "justified_cycle", f"Circular reference through {cells}; iterative calculation and a "
                              "circuit breaker are present. State why it is needed.", severity="warning"))
        else:
            failures.append(F("X6", "circular_reference", f"Circular reference through {cells}. Break it, e.g. compute "
                              "interest on the prior-period balance.", cell=allc[0]))
        failures[-1]["cells"] = allc

    # workbook truth (engines/sheets/truth.py): the headline figures recomputed from the inputs, balance-sheet plugs,
    # check formulas that cannot fail and typed numbers in calculated figures. Nothing here reads a sidecar file.
    truth_compared = 0
    try:
        from engines.sheets import truth as _truth
        tres = _truth.findings(wb, vals if have_values else None, str(path))
        truth_compared = tres["compared"]
        for f in tres["findings"]:
            cell = f["cell"].rpartition("!")
            failures.append(F(f["rule"], f["check"], f["detail"], sheet=cell[0] or None, cell=cell[2],
                              severity=f["severity"]))
    except Exception as _swx:  # noqa: BLE001 - the guard must never stop the other workbook rules
        swallowed(_swx, "forge.validate_xlsx.truth")

    # X7 independent recompute
    if recompute and not have_values:
        no_values("X7", "The independent recompute")
    elif not recompute:
        if not truth_compared:
            failures.append(F("X7", "recompute", "No independent recompute of key outputs was supplied.",
                              status="not_run", fix_scope="renderer"))
    else:
        tol = R["recompute"]["rel_tolerance"]
        for chk in recompute.get("checks", []):
            sh, _, coord = chk["cell"].rpartition("!")
            got = v(sh.strip("'"), coord)
            exp = chk["expected"]
            if not _is_num(got) or abs(got - exp) > tol * max(1.0, abs(exp)):
                failures.append(F("X7", "recompute_mismatch", f"{chk['cell']} ({chk.get('label', '')}): workbook gives "
                                  f"{got}, code recompute gives {exp}. Fix the formula chain.", cell=chk["cell"],
                                  measured=got, limit=exp))

    # X9 chart series in the workbook must reference cells
    with zipfile.ZipFile(path) as z:
        members = z.namelist()
        for mname in members:
            if mname.startswith("xl/charts/chart") and mname.endswith(".xml"):
                x = z.read(mname).decode("utf-8", "replace")
                if "<c:numLit" in x or "<c:strLit" in x:
                    failures.append(F("X9", "chart_literal", f"{mname}: chart holds pasted values, not cell references.",
                                      fix_scope="renderer"))
    # X13 hygiene
    if any(mm.startswith("xl/externalLinks/") for mm in members):
        failures.append(F("X13", "external_link_part", "The workbook contains external link parts.",
                          measured=sum(mm.startswith("xl/externalLinks/") for mm in members), limit=0))
    if any(mm.endswith("vbaProject.bin") for mm in members) and not R["hygiene"]["allow_macros"]:
        failures.append(F("X13", "macros", "The workbook contains a VBA project; remove macros."))

    # X11 before/after
    changes = None
    if before:
        changes = diff(before, path)
        over = [c for c in changes if c["overwrote"]]
        failures.append(F("X11", "diff_report", f"{len(changes)} cells changed; {len(over)} replaced existing values "
                          "(listed in stats.diff).", status="fail" if False else "pass", severity="info"))
    else:
        failures.append(F("X11", "diff_report", "No previous version supplied; before/after diff not produced.",
                          status="not_run", severity="info"))

    # X14 sign convention: a loss or cost held as a positive number must not be added to an income or total
    sg = R["signs"]
    cost_re, not_cost = re.compile(sg["cost_label_regex"]), re.compile(sg["benefit_label_regex"])
    up = {k.upper(): d for k, d in names_raw}

    def target(ref, host):
        """(sheet, cell) a single-cell operand points at (directly or through a defined name), else None."""
        ref = ref.replace("$", "")
        if ":" in ref:
            return None
        sh, bang, coord = ref.rpartition("!")
        sh = sh.strip("'").replace("''", "'") if bang else host
        if CELL_RE.match(coord.upper()):
            return sh, coord.upper()
        d = up.get(coord.upper())                       # a (sheet-qualified) defined name
        if d and "!" in str(d):
            dsh, _, dc = str(d).replace("$", "").rpartition("!")
            if CELL_RE.match(dc.upper()):
                return dsh.strip("'").replace("''", "'"), dc.upper()
        return None
    from engines.sheets.words import kind as kind_of
    sign_hits = []
    if not have_values:
        no_values("X14", "Signs of added costs")
    for ws in wb.worksheets if have_values else []:
        if roles[ws.title] in ("input", "inputs", "cover", "checks"):
            continue
        for row in ws.iter_rows():
            for c in row:
                fx = c.value
                if not (isinstance(fx, str) and fx.startswith("=") and "+" in fx):
                    continue
                if kind_of(_label(ws, c.row)) in ("asset", "nwc", "debt", "net_debt", "cash", "capex", "entry_price"):
                    continue                                    # capex adds to the fixed assets, a drawdown to the loan
                try:
                    toks = _items(fx)
                except Exception:
                    continue
                ops, prev, depth = [], "+", 0
                for t in toks:
                    if t.type in (Token.FUNC, Token.PAREN):
                        depth += 1 if t.subtype == Token.OPEN else -1
                        prev = None
                    elif t.type == Token.OP_IN:
                        prev = t.value
                    elif t.type == Token.OPERAND:
                        if depth == 0 and t.subtype == Token.RANGE:
                            ops.append((prev, t.value))
                        prev = None
                kinds = []
                for sign, ref in ops:
                    tg = target(ref, ws.title)
                    if not tg or tg[0] not in wb.sheetnames:
                        kinds.append((sign, ref, None, None, False))
                        continue
                    lab = _label(wb[tg[0]], int(re.sub(r"\D", "", tg[1])))
                    val = v(tg[0], tg[1])
                    cost = bool(cost_re.search(lab)) and not not_cost.search(lab)
                    kinds.append((sign, ref, lab, val, cost))
                earns = {"revenue", "gross_profit", "ebitda", "ebit", "ebt", "net_income", "cash_flow", "fcf", "cfads"}
                if not any(not k[4] and kind_of(k[2] or "") in earns for k in kinds):
                    continue                                    # nothing earned in it: a sum of costs, money to raise, a loss to cover
                name = _label(ws, c.row).lower()
                if any(not k[4] and k[0] == "+" and len(k[2] or "") > 2 and k[2].lower() in name for k in kinds) and not any(k[4] and k[2].lower() in name for k in kinds):
                    continue                                    # EBITDA to "Adjusted EBITDA": a cost counted in it is added back
                for sign, ref, lab, val, cost in kinds:
                    if cost and sign == "+" and _is_num(val) and val > 0:
                        sign_hits.append((ws.title, c.coordinate,
                                          f"{ws.title}!{c.coordinate} adds '{lab}' ({val:,.4g}, positive) in {fx}"))
    for sh, coord, h in sign_hits[:8]:
        failures.append(F("X14", "sign_convention", f"{h}. A loss or cost must reduce the total: store it as a negative "
                          "number (and say so in its label) or subtract it.", sheet=sh, cell=coord))
    if len(sign_hits) > 8:
        rest = sign_hits[8:]
        failures.append(F("X14", "sign_convention", f"{len(rest)} more formulas add a positive cost: "
                          + "; ".join(f"{XC.quote_sheet(sh)}!{XC.cell_list([c for s_, c, _ in rest if s_ == sh], 8)}"
                                      for sh in dict.fromkeys(s_ for s_, _, _ in rest)) + ".",
                          sheet=rest[0][0], cell=rest[0][1], measured=len(rest)))
        failures[-1]["cells"] = [f"{sh}!{c}" for sh, c, _ in rest]

    # X12 checks sheet and master flag
    chk_sheets = [s for s, r in roles.items() if r == "checks"]
    if not chk_sheets and plain_budget:
        failures.append(F("X12", "not_applicable", "Not run: a budget needs no checks sheet.", status="not_run",
                          severity="info", fix_scope="renderer"))
    elif not chk_sheets:
        failures.append(F("X12", "no_checks_sheet", "No checks sheet. Add one row per integrity check and a master "
                          "flag on the cover sheet.", fix_scope="renderer"))
    else:
        try:                                       # a check that reads only empty cells, or its own tab, checks nothing
            from engines.sheets.qa import hollow_checks
            for h in hollow_checks(wb)[:8]:
                if h["cell"].rpartition("!")[0] in chk_sheets:
                    failures.append(F("X12", h["kind"], h["detail"], sheet=h["cell"].rpartition("!")[0],
                                      cell=h["cell"].rpartition("!")[2]))
        except Exception as _swx:  # noqa: BLE001 - the guard must never stop the other workbook rules
            swallowed(_swx, "forge.validate_xlsx.validate")
        flags = []
        for s in chk_sheets:
            for row in vals[s].iter_rows():
                for c in row:
                    said = verdict(c.value, wb[s][c.coordinate].value)
                    if said is not None:
                        flags.append(((s, c.coordinate), said))
        master = None
        for n, dest in names_raw:
            if n in R["checks"]["master_flag_names"] and dest and "!" in str(dest):
                sh, _, coord = str(dest).rpartition("!")
                master = ((sh.strip("'"), coord.replace("$", "")), v(sh.strip("'"), coord.replace("$", "")))
        if master is not None and not have_values:
            no_values("X12", "The check rows and the master flag")
        elif master is None and not plain_budget:
            failures.append(F("X12", "no_master_flag", f"No master check flag (define one of "
                              f"{', '.join(R['checks']['master_flag_names'])}).", fix_scope="renderer"))
        else:
            # the checks the master itself covers: the cells its formula reads (=AND(B5:B12)), never the judgement
            # flags below it, which are FALSE by design and explained on the Cover (0.0.36: "Master flag is True but
            # the AND of 10 checks is False" on a workbook whose eight checks all held)
            covered = _master_cells(wb, master[0]) if master else set()
            held = {loc for loc, _ in flags}
            for _ in range(2):                       # a master that counts reads the counts, and they read the checks
                if covered and not covered & held:
                    covered = set().union(*(_master_cells(wb, loc) for loc in covered)) or covered
            judged: set = set()
            try:
                from engines.sheets.qa import judgement_rows
                judged = {(s, f"{c_}{r_}") for s in chk_sheets for r_ in judgement_rows(vals[s])
                          for c_ in "ABCDEFGHIJ"}
            except Exception as _swx:  # noqa: BLE001 - the guard must never stop the other workbook rules
                swallowed(_swx, "forge.validate_xlsx.judgement_rows")
            if master and not covered:               # a typed master: only the plain answers are known to be checks
                flags = [(loc, val) for loc, val in flags if verdict(v(*loc)) is not None or loc == master[0]]
            flags = [(loc, val) for loc, val in flags if (loc in covered if covered else loc not in judged)
                     or master and loc == master[0]]
            others = [val for loc, val in flags if not master or loc != master[0]]
            expect = all(others) if others else None
            mv = master[1] if master else expect
            mv_b = mv if isinstance(mv, bool) else (bool(mv) if _is_num(mv) else str(mv).upper() == "TRUE"
                                                    or bool(master and verdict(mv, _formula_at(wb, master[0]))))
            if expect is None and master is None:
                pass                                 # a budget with a checks tab of figures to read
            elif expect is None:
                failures.append(F("X12", "no_check_rows", "The checks sheet has no TRUE/FALSE check cells.",
                                  fix_scope="renderer"))
            elif mv_b != expect:
                failures.append(F("X12", "master_flag_wrong", f"Master flag {master[0][0]}!{master[0][1]} is {mv} but the "
                                  f"AND of {len(others)} checks is {expect}.", cell=master[0][1]))
            elif not expect:
                bad = [loc for loc, val in flags if not (master and loc == master[0]) and not val]
                where = "; ".join(f"{XC.quote_sheet(sh)}!{XC.cell_list([c for s_, c in bad if s_ == sh], 12)}"
                                  for sh in dict.fromkeys(s_ for s_, _ in bad))
                failures.append(F("X12", "checks_failing", f"{len(bad)} integrity check{'s are' if len(bad) != 1 else ' is'} FALSE: {where}.",
                                  sheet=bad[0][0], cell=bad[0][1], measured=len(bad), limit=0))
                failures[-1]["cells"] = [f"{sh}!{c}" for sh, c in bad]

    stats = {"sheets": sheet_stats, "defined_names": len(names_raw), "cycles": len(sccs), "iterative_calc": iterate,
             "balance_sheet_found": bs_found, "errors_after_recalc": len(errors_found),
             "formulas": sum(s["formulas"] for s in sheet_stats.values()),
             "constants": sum(s["constants"] for s in sheet_stats.values()),
             "hardcoded_on_calc_or_output": sum(s["hardcoded_on_calc"] for s in sheet_stats.values()),
             "formula_literals": sum(s["formula_literals"] for s in sheet_stats.values())}
    if changes is not None:
        stats["diff"] = changes[:500]
    if not is_model(wb.sheetnames, roles):
        # A list, table or simple summary is not a model: a Checks tab with a master flag (X12) and "typed numbers
        # on a calc sheet" (X1, the data itself) do not apply, so they are not run or reported. priya018: a room list
        # was reported as failing X1 and X12, and the reply explained "a rule meant for financial models".
        failures = [f for f in failures if f["rule"] not in TABLE_SKIPS]
        failures += [F(r, "not_applicable", "Not run: the workbook is a list or table, not a model.",
                       status="not_run", severity="info", fix_scope="renderer") for r in TABLE_SKIPS]
    rules_status = summarize(failures, RULES)
    digest = rule_digest(failures, rules_status)
    has_total = has_formula = False
    for ws in wb.worksheets:
        for row in ws.iter_rows(max_row=3000):
            for c in row:
                if isinstance(c.value, str):
                    if c.value.startswith("="):
                        has_formula = True
                        has_total = has_total or "SUM(" in c.value.upper() or "SUBTOTAL(" in c.value.upper()
                    elif re.match(r"\s*(?:grand\s+|sub)?totals?\b", c.value, re.I):
                        has_total = True
    return {"file": str(path), "sha256": file_sha, "rules": rules_status, "failures": failures, "digest": digest,
            "stats": stats, "evidence": {k: evidence_id(file_sha, k) for k in stats}}, (has_total, has_formula)


# What is wrong when a rule does not pass, in the words the digest line uses ("X2 fail: a number typed inside a formula: ...")
RULE_TITLES = {"X0": "the file does not open cleanly in Excel",
               "X1": "a number typed on a calculation sheet instead of a formula",
               "X2": "a number typed inside a formula",
               "X3": "the balance sheet does not balance, or has a plug line",
               "X4": "historical figures with no source, or a tie-out that is not zero",
               "X5": "error values, broken formulas or undefined names",
               "X6": "circular references",
               "X7": "key outputs that differ from an independent recompute",
               "X8": "more than one formula pattern across a row's periods",
               "X9": "outputs or charts with pasted values instead of formulas",
               "X10": "formatting: inputs not styled, units or frozen panes missing",
               "X11": "cells changed from the version before",
               "X12": "the integrity rows of the workbook and their master flag",
               "X13": "links to other workbooks, or macros",
               "X14": "costs with a sign that adds to the total"}


def _where(f: dict) -> list[tuple[str, str]]:
    """(sheet, A1) cells a failure names: its `cells` list, else its `cell`."""
    out = []
    for c in (f.get("cells") or ([f["cell"]] if f.get("cell") else [])):
        sh, bang, co = str(c).rpartition("!")
        sh = sh.strip("'").replace("''", "'") if bang else (f.get("sheet") or "")
        co = co.split(",")[0].strip().replace("$", "")
        if XC.is_range(co) and sh:
            out.append((sh, co))
    return out


def rule_digest(failures: list, statuses: dict) -> list[str]:
    """One line per rule that did not pass, most serious first: the rule, what it checks, and every cell it failed on
    as ranges grouped by sheet ("X2 fail: a number typed inside a formula: '3. DCF'!E23; '5. Sensitivities'!E7,
    B8:F13 (71 cells)"). A failure that has no cell (no checks sheet, a chart, a package part) says what it is."""
    out = []
    for rule in sorted((r for r, st in statuses.items() if st in ("fail", "warn")), key=_rule_rank):
        fs = [f for f in failures if f.get("rule") == rule and f.get("status") == "fail"
              and (statuses[rule] == "warn" or f.get("severity") == "error")]
        cells: dict = {}
        for f in fs:
            for sh, co in _where(f):
                lst = cells.setdefault(sh, [])
                if ":" in co:
                    c0, r0, c1, r1 = XC.bounds(co)
                    lst += [f"{XC.col_letter(c)}{r}" for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)]
                else:
                    lst.append(co)
        n = len({(sh, c) for sh, cs in cells.items() for c in cs})
        where = "; ".join(f"{XC.quote_sheet(sh)}!{XC.cell_list(cs, 10)}" for sh, cs in cells.items())
        cellless = [f for f in fs if not _where(f)]
        what = "; ".join(dict.fromkeys(str(f.get("message", "")).split(". ")[0][:120] for f in cellless[:2]))
        line = f"{rule} {statuses[rule]}: {RULE_TITLES.get(rule, rule)}: "
        line += (f"{where} ({n} cell(s))" if where else "") + ("; " if where and what else "") + (what if what else "")
        out.append(line)
    return out


# What breaks the model first: error values and failing checks, then cycles and wrong headline figures. In the
# app (Autodesk DCF, Dec 2026) 22 hard-coded-constant lines filled the 30 the agent saw, so it never learned that 46
# cells were #VALUE! and every check on the Checks tab was FALSE, and it delivered the workbook that way.
RULE_ORDER = ("X5", "X12", "X6", "X14", "X3", "X13", "X7", "X9", "X1", "X2", "X8", "X4", "X10", "X11", "X0")


def _rule_rank(rule) -> float:
    """RULE_ORDER position; the DCF MD rubric's blocking items ("dcf:errors") come right after error values and checks."""
    r = str(rule or "")
    if r.startswith("dcf:"):
        return 1.5
    return RULE_ORDER.index(r) if r in RULE_ORDER else len(RULE_ORDER)


def ranked(fails: list) -> list:
    """Failures in the order to fix them: errors before warnings, content before layout, then by rule (RULE_ORDER),
    taking turns between rules so one rule with fifty findings never hides the others from a capped list."""
    def tier(f):
        return (f.get("severity") != "error", f.get("fix_scope", "content") != "content")
    out = []
    for t in sorted({tier(f) for f in fails}):
        groups: dict = {}
        for f in fails:
            if tier(f) == t:
                groups.setdefault(f.get("rule"), []).append(f)
        order = sorted(groups, key=_rule_rank)
        first = order[:2]                    # the two most serious rules lead with up to five lines each
        for r in first:
            out += groups[r][:5]
            groups[r] = groups[r][5:]
        while any(groups.values()):
            for r in order:
                if groups[r]:
                    out.append(groups[r].pop(0))
    return out


def report_text(res: dict, limit: int = 40) -> str:
    """What is wrong and where, in plain words (engines/forge/findings.py), then what could not be looked at, so a
    recalculation that failed is never left out."""
    from .findings import report
    return report(res, ranked([f for f in res["failures"] if f["status"] == "fail"]), limit)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("xlsx")
    ap.add_argument("--rules")
    ap.add_argument("--recompute")
    ap.add_argument("--before")
    ap.add_argument("--no-recalc", action="store_true")
    ap.add_argument("--out")
    ap.add_argument("--text", action="store_true")
    a = ap.parse_args()
    from .integrity import CUSTOM_RULES_NOTE, load_signed
    res = validate(a.xlsx, load_rules(a.rules), load_signed(a.recompute, a.xlsx), a.before,
                   do_recalc=False if a.no_recalc else None)
    if a.rules:                                  # a lax rules file never reads as meshpool's own check
        res["custom_rules"] = CUSTOM_RULES_NOTE
        res["failures"].append(F("X0", "custom_rules", CUSTOM_RULES_NOTE, fix_scope="renderer"))
        res["rules"]["X0"] = "fail"
        res["verified"] = False
    if a.out:
        Path(a.out).write_text(json.dumps(res, indent=1, default=str))
    print(report_text(res) if a.text or a.out else json.dumps(res, indent=1, default=str))
    sys.exit(1 if any(v == "fail" for v in res["rules"].values()) else 0)
